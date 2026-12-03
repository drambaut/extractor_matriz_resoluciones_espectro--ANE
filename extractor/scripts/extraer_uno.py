"""Extrae UN acto administrativo y muestra el resultado en consola.

El acto se encadena con las filas ya registradas en la matriz (id_segmento,
fechas heredadas, cierres de estados) y se escribe en la copia de la matriz
(entrega/MatrizCampos_ED08_v5.xlsx). El detalle queda en salidas/logs/*.csv.

Uso:
    .venv/bin/python scripts/extraer_uno.py "../Datos/10_2024_2025_Otros/06_DEV_2025/Resolución MinTIC 03675 del 2025.pdf"
    .venv/bin/python scripts/extraer_uno.py "<pdf>" --forzar   # vuelve a llamar a la IA aunque exista resultado guardado
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.config import DATOS_DIR, LOGS_DIR  # noqa: E402
from src.proceso import guardar_en_matriz, procesar_documento  # noqa: E402
from src.soportes import acto_de, soportes_de, tipo_soporte  # noqa: E402

MARCA = {"ok": "✓", "aviso": "⚠", "revisar": "✗"}
COLUMNAS_FILA = ["id_registro", "id_permiso", "id_segmento", "operador", "banda", "inferior_1_mhz", "superior_1_mhz",
                 "inferior_2_mhz", "superior_2_mhz", "inicio_permiso", "fin_permiso", "inicio_estado",
                 "fin_estado_exclusivo", "id_acto_relacionado"]


def _corto(valor, n: int = 48) -> str:
    texto = "—" if valor in (None, "") else str(valor)
    return texto if len(texto) <= n else texto[: n - 1] + "…"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--forzar", action="store_true", help="ignorar el resultado guardado y llamar de nuevo a la IA")
    args = parser.parse_args()

    if not args.pdf.exists():
        sys.exit(f"No existe el archivo: {args.pdf}")
    # los soportes se buscan en la carpeta del periodo (p. ej. Datos/10_2024_2025_Otros)
    ruta = args.pdf.resolve()
    datos = DATOS_DIR.resolve()
    alcance = datos / ruta.relative_to(datos).parts[0] if ruta.is_relative_to(datos) else ruta.parent
    if tipo_soporte(ruta):
        acto = acto_de(ruta, alcance)
        sys.exit(f"Este PDF es un soporte ({tipo_soporte(ruta)}), no un acto. "
                 + (f"Se procesa junto con su acto:\n  {acto}" if acto else "No se encontró su acto en la carpeta."))
    soportes = soportes_de(ruta, alcance)
    print(f"\nProcesando {args.pdf.name}")
    doc = procesar_documento(ruta, forzar=args.forzar, soportes=soportes)
    if doc.registros is None:
        sys.exit(1)
    escritura = guardar_en_matriz([doc.registros], [doc.resumen])

    r, ver, e = doc.resumen, doc.verificacion, doc.verificacion.extraccion
    print(f"\n{r['paginas']} páginas | {'ESCANEADO' if r['escaneado'] == 'Sí' else 'con texto'} | "
          f"modelo {r['modelo']} | {r['segundos']} s | tokens {r['tokens_entrada']} → {r['tokens_salida']}")
    print(f"\n== ACTO {doc.registros.id_acto}")
    print(f"   {_corto(e['titulo_acto'].get('valor'), 110)}\n")
    for campo, dato in e.items():
        if isinstance(dato, dict) and "cita" in dato and campo != "titulo_acto" and dato.get("valor") not in (None, ""):
            print(f"   {MARCA[ver.estado('acto', campo)]} {campo:32} {_corto(dato.get('valor')):50} p.{dato.get('pagina') or '-'}")

    for i, p in enumerate(e["permisos"], 1):
        ambito = f"permiso {i}"
        print(f"\n== PERMISO {i}")
        for campo, dato in p.items():
            if isinstance(dato, dict) and dato.get("valor") not in (None, ""):
                print(f"   {MARCA[ver.estado(ambito, campo)]} {campo:32} {_corto(dato.get('valor')):50} p.{dato.get('pagina') or '-'}")
        for j, s in enumerate(p["segmentos"], 1):
            rango = f"{s['inferior_1_mhz'].get('valor')}-{s['superior_1_mhz'].get('valor')}"
            if s["inferior_2_mhz"].get("valor"):
                rango += f" / {s['inferior_2_mhz'].get('valor')}-{s['superior_2_mhz'].get('valor')}"
            peor = max((ver.estado(f"{ambito} · segmento {j}", c) for c in s if c != "situacion"),
                       key={"ok": 0, "aviso": 1, "revisar": 2}.get)
            print(f"   {MARCA[peor]} bloque {j}: {s['situacion']:18} {s['banda'].get('valor') or '?':9} "
                  f"{s['duplexacion'].get('valor') or '?':4} {rango}")

    print(f"\n== OBLIGACIONES ({len(e['obligaciones'])})")
    for i, o in enumerate(e["obligaciones"], 1):
        print(f"   {i}. {_corto(o['tipo_obligacion'].get('valor'), 25)} | {_corto(o['objeto_obligacion'].get('valor'), 22)} | "
              f"{o['cantidad_comprometida'].get('valor') or '—'} {o['unidad'].get('valor') or ''}")

    print(f"\n== FILAS PARA 01_Ingreso ({len(doc.registros.ingreso)})   [⚠ = calculado por regla o encadenamiento]")
    for f in doc.registros.ingreso:
        partes = []
        for c in COLUMNAS_FILA:
            valor = f.valores.get(c)
            if valor not in (None, ""):
                marca = MARCA.get(f.estados.get(c), "") if c in f.estados else ""
                partes.append(f"{c}={valor}{marca}")
        print("   " + " | ".join(partes))
    if escritura and (escritura.cierres_aplicados or escritura.cierres_pendientes):
        print("\n== CIERRES DE ESTADO DE FILAS QUE YA ESTABAN EN LA MATRIZ")
        for c in escritura.cierres_aplicados:
            print(f"   aplicado   {c['id_registro']}: fin_estado_exclusivo = {c['fin_estado_exclusivo']}")
        for c in escritura.cierres_pendientes:
            print(f"   propuesto  {c['id_registro']} (hecha a mano, no se modifica): {c['fin_estado_exclusivo']}")

    hallazgos = [h for h in ver.hallazgos if h.nivel != "ok"]
    print(f"\n== VERIFICACIÓN: {r['campos_revisar']} campos por revisar, {r['avisos']} avisos")
    for h in sorted(hallazgos, key=lambda h: h.nivel != "revisar"):
        print(f"   {MARCA[h.nivel]} [{h.ambito}] {h.campo}: {h.mensaje}")
    if e["dudas"]:
        print("\n== DUDAS DE LA IA")
        for d in e["dudas"]:
            print(f"   - {d}")

    if escritura:
        if escritura.actos_omitidos:
            for acto, motivo in escritura.actos_omitidos.items():
                print(f"\nNO ESCRITO {acto}: {motivo}")
        else:
            print(f"\nEscrito en la matriz: {escritura.filas_01} filas en 01_Ingreso y "
                  f"{escritura.filas_02} en 02_Obligaciones_Hacer → {escritura.ruta}")
    print(f"Registro: {LOGS_DIR}/revision.csv, resumen.csv, cierres_propuestos.csv\n")


if __name__ == "__main__":
    main()
