#!/bin/bash
# Extrae todo lo pendiente con Gemini, rotando claves, sin supervisión (versión 2, 24/11/2026 16:35).
#   - Solo entra a las carpetas que tienen pendientes (contar_pendientes.py).
#   - Se salta las claves que ya se agotaron hoy (según este mismo registro).
#   - Cada documento queda guardado apenas se lee: se puede cortar y volver a lanzar sin perder nada.
#   - Si todas las claves están agotadas, espera 1 hora y reintenta (la cuota gratuita se renueva una vez al día).
#   - Mientras corre NO toca la matriz v5 (escribe en una copia temporal). Al final cerrar_todo.sh reconstruye la v5,
#     repite la prueba contra Oscar, arma el resumen y recalcula en Excel.
# Claves: extractor/.claves_rotacion (una por línea: NOMBRE=clave, en orden de uso) y, al final, las del .env.
# Registro en vivo: salidas/logs/todo_el_dia.log
cd "$(dirname "$0")/.."
PY=.venv/bin/python
LOG=salidas/logs/todo_el_dia.log
COPIA=salidas/v5_temporal_durante_extraccion.xlsx
HORAS_MAXIMAS=${HORAS_MAXIMAS:-40}

nombres_claves() {
  [ -f .claves_rotacion ] && grep -oE '^[A-Za-z0-9_]+=' .claves_rotacion | tr -d '='
  echo "env_e2e"; echo "env_principal"
}
valor_clave() {
  case "$1" in
    env_e2e) grep '^GEMINI_API_KEY_E2E=' .env | cut -d= -f2- ;;
    env_principal) echo "" ;;
    *) grep "^$1=" .claves_rotacion | head -1 | cut -d= -f2- ;;
  esac
}
agotada_hoy() { grep -q "^$(date '+%d/%m') [0-9:]* $1 sin cuota$" $LOG; }
carpetas_pendientes() { $PY -W ignore scripts/contar_pendientes.py 2>/dev/null | grep -v '^TOTAL' | awk '{print $1}'; }
pendientes() { $PY -W ignore scripts/contar_pendientes.py --total 2>/dev/null | tail -1; }

echo "$(date '+%d/%m %H:%M') INICIO v2 · pendientes: $(pendientes)" >> $LOG
fin=$(( $(date +%s) + HORAS_MAXIMAS*3600 ))
while [ "$(pendientes)" -gt 0 ] && [ "$(date +%s)" -lt $fin ]; do
  antes=$(ls salidas/json/*.json | wc -l)
  for nombre in $(nombres_claves); do
    agotada_hoy "$nombre" && continue
    clave="$(valor_clave "$nombre")"
    echo "$(date '+%d/%m %H:%M') clave: $nombre" >> $LOG
    sin_cuota=0
    for carpeta in $(carpetas_pendientes); do
      GEMINI_API_KEY_E2E="$clave" MATRIZ_COPIA_PATH="$COPIA" $PY -u -W ignore scripts/extraer_lote.py "../Datos/$carpeta" 2>&1 \
        | grep --line-buffered -E "^\[|respuesta de|ERROR|EN ESPERA|pendiente|^Listo" | sed -u "s/^/  [$carpeta] /" >> $LOG
      if tail -400 $LOG | grep -q "\[$carpeta\].*sin cuota de la IA\|\[$carpeta\].*Cuota diaria de Gemini agotada"; then
        sin_cuota=1; break
      fi
    done
    if [ $sin_cuota -eq 1 ]; then
      echo "$(date '+%d/%m %H:%M') $nombre sin cuota" >> $LOG
    fi
    [ "$(pendientes)" -eq 0 ] && break
  done
  p=$(pendientes)
  # una vuelta completa sin ninguna lectura nueva: claves agotadas o Google caído; se espera en vez de girar en vacío
  if [ "$p" -gt 0 ] && [ "$(ls salidas/json/*.json | wc -l)" -eq "$antes" ]; then
    echo "$(date '+%d/%m %H:%M') todas las claves sin cuota (o sin respuesta) · pendientes: $p · espero 1 hora" >> $LOG
    sleep 3600
  fi
done
echo "$(date '+%d/%m %H:%M') EXTRACCIÓN TERMINADA · pendientes: $(pendientes). Reconstruyo la v5:" >> $LOG
rm -f "$COPIA"
bash scripts/cerrar_todo.sh >> $LOG 2>&1
echo "$(date '+%d/%m %H:%M') TODO TERMINADO" >> $LOG
