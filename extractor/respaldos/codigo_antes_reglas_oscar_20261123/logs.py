"""Registros de la herramienta en CSV fijos (salidas/logs/), uno por tipo, no uno por corrida.

- revision.csv: cada dato con su cita literal, página y resultado de la verificación,
  más los valores calculados y la regla aplicada.
- resumen.csv: un renglón por PDF procesado (modelo, tokens, campos por revisar,
  si se escribió en la matriz o por qué no).
- bloqueados.csv: documentos que no se procesan ni se escriben en la matriz (escaneos
  ilegibles) y la razón.
- cierres_propuestos.csv: filas hechas a mano en la matriz a las que un acto nuevo
  les cerraría el estado (fin_estado_exclusivo). La herramienta no las modifica.
- complementos_propuestos.csv: actos que ya están en la matriz base; campo por campo,
  lo que el documento completaría o contradice. Se decide en revisión documental.

Cada corrida reemplaza los renglones de los actos que reprocesa y conserva el resto.
Separador ";" y UTF-8 con BOM para que Excel en español los abra bien.
"""
from __future__ import annotations

import csv
from datetime import date, datetime
from pathlib import Path

from src.config import LOGS_DIR
from src.escritor_matriz import ResultadoEscritura
from src.registros import Registros, notas_calculadas

COLUMNAS_REVISION = ["id_acto", "archivo", "ambito", "campo", "valor", "verificacion", "detalle",
                     "pagina", "ubicacion", "cita", "procesado"]
COLUMNAS_RESUMEN = ["archivo", "carpeta", "paginas", "escaneado", "id_acto", "accion_acto", "filas_01", "filas_02",
                    "campos_revisar", "avisos", "modelo", "segundos", "tokens_entrada", "tokens_salida",
                    "escritura_matriz", "destino", "error", "procesado"]
COLUMNAS_COMPLEMENTOS = ["id_acto", "hoja", "id_base", "campo", "valor_base", "valor_documento", "tipo", "archivo",
                         "decision", "procesado"]
COLUMNAS_CIERRES = ["id_registro", "id_acto", "fin_estado_exclusivo", "estado", "motivo", "procesado"]
# Un documento bloqueado conserva su ruta de revisión manual y el resultado de esa revisión.
COLUMNAS_BLOQUEADOS = ["archivo", "carpeta", "razon", "ruta_revision_manual", "resultado_revision", "procesado"]


def _texto(valor) -> str:
    if valor is None:
        return ""
    if isinstance(valor, (date, datetime)):
        return valor.isoformat()
    return str(valor)


def actualizar_csv(nombre: str, columnas: list[str], filas: list[dict], clave: str) -> Path:
    """Reemplaza los renglones cuya `clave` aparece en `filas` y conserva los demás."""
    ruta = LOGS_DIR / nombre
    ruta.parent.mkdir(parents=True, exist_ok=True)
    nuevas_claves = {_texto(f.get(clave)) for f in filas}
    existentes = []
    if ruta.exists():
        with ruta.open(encoding="utf-8-sig", newline="") as archivo:
            existentes = [f for f in csv.DictReader(archivo, delimiter=";") if f.get(clave) not in nuevas_claves]
    with ruta.open("w", encoding="utf-8-sig", newline="") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=columnas, delimiter=";", extrasaction="ignore")
        escritor.writeheader()
        escritor.writerows(existentes)
        escritor.writerows({c: _texto(f.get(c)) for c in columnas} for f in filas)
    return ruta


def registrar_corrida(registros: list[Registros], resumen: list[dict],
                      escritura: ResultadoEscritura | None) -> None:
    ahora = datetime.now().isoformat(timespec="seconds")
    orden = {"revisar": 0, "aviso": 1, "ok": 2}
    revision = []
    for reg in registros:
        filas = sorted(reg.revision + notas_calculadas(reg), key=lambda f: orden[f["verificacion"]])
        revision += [{**f, "procesado": ahora} for f in filas]
    actualizar_csv("revision.csv", COLUMNAS_REVISION, revision, "id_acto")

    for r in resumen:
        r["procesado"] = ahora
        if escritura and r.get("id_acto") and not str(r.get("escritura_matriz", "")).startswith(("omitido", "unido")):
            r["escritura_matriz"] = (f"omitido: {escritura.actos_omitidos[r['id_acto']]}"
                                     if r["id_acto"] in escritura.actos_omitidos else "escrito")
    actualizar_csv("resumen.csv", COLUMNAS_RESUMEN, resumen, "archivo")

    # bloqueados: se agregan los nuevos y se quitan los que esta vez sí se procesaron
    bloqueados = [{"archivo": r["archivo"], "carpeta": r.get("carpeta"), "razon": r["bloqueado"],
                   "ruta_revision_manual": f"{r.get('carpeta')}/{r['archivo']}: OCR manual o contraste visual; "
                                           "identificar el acto por su contenido, no por el nombre del archivo",
                   "resultado_revision": "Pendiente", "procesado": ahora}
                  for r in resumen if r.get("bloqueado")]
    procesados = {r["archivo"] for r in resumen if not r.get("bloqueado")}
    ruta = LOGS_DIR / "bloqueados.csv"
    if ruta.exists() and procesados:
        with ruta.open(encoding="utf-8-sig", newline="") as archivo:
            quedan = [f for f in csv.DictReader(archivo, delimiter=";") if f["archivo"] not in procesados]
        with ruta.open("w", encoding="utf-8-sig", newline="") as archivo:
            escritor = csv.DictWriter(archivo, fieldnames=COLUMNAS_BLOQUEADOS, delimiter=";", restval="",
                                      extrasaction="ignore")
            escritor.writeheader()
            escritor.writerows(quedan)
    if bloqueados or not ruta.exists():
        actualizar_csv("bloqueados.csv", COLUMNAS_BLOQUEADOS, bloqueados, "archivo")

    if escritura:
        cierres = ([{**c, "estado": "pendiente: fila hecha a mano, decidir en revisión"} for c in escritura.cierres_pendientes]
                   + [{**c, "estado": "aplicado en la copia (fila de la herramienta)"} for c in escritura.cierres_aplicados])
        actualizar_csv("cierres_propuestos.csv", COLUMNAS_CIERRES, [{**c, "procesado": ahora} for c in cierres],
                       "id_registro")
        if escritura.complementos:
            actualizar_csv("complementos_propuestos.csv", COLUMNAS_COMPLEMENTOS,
                           [{**c, "decision": "Pendiente", "procesado": ahora} for c in escritura.complementos],
                           "id_acto")
