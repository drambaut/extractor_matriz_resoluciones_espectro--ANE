"""Extrae todos los PDF de una carpeta (recursivo) y genera un solo Excel.

Las filas se escriben en la copia de la matriz (entrega/MatrizCampos_ED08_v5.xlsx)
y el detalle queda en salidas/logs/*.csv.

Uso:
    .venv/bin/python scripts/extraer_lote.py                                  # carpeta del piloto
    .venv/bin/python scripts/extraer_lote.py "../Datos/09_2023_Subasta_5G"
    .venv/bin/python scripts/extraer_lote.py "<carpeta>" --forzar
    .venv/bin/python scripts/extraer_lote.py --solo-guardados   # escribe solo lo ya procesado, sin gastar cuota
    .venv/bin/python scripts/extraer_lote.py --max-nuevos 17    # procesa a lo sumo 17 documentos nuevos (el resto, otro día)
    .venv/bin/python scripts/extraer_lote.py --rehacer 02449 05572   # vuelve a extraer esos actos con las reglas actuales
    .venv/bin/python scripts/extraer_lote.py "<carpeta>" --incluir-actos-v3   # también actos ya consolidados en la v3

Antes de cada llamada nueva se revisa, sin costo, si la respuesta se descartaría (resolución general,
otro archivo de un acto ya registrado, acto de la v3): ese documento queda "en espera" con su motivo.

Al final, los actos del lote se encadenan entre sí y con las filas ya
registradas en la matriz (id_segmento, fechas heredadas, cierres de estados).
Los PDF idénticos (mismo contenido) se procesan una sola vez. Las constancias de
ejecutoria y los anexos técnicos no son actos: se leen junto con su acto. Los resultados de
la IA quedan guardados en salidas/json/, así que volver a correr el lote no
repite llamadas salvo con --forzar.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.antes_de_llamar import motivo_espera  # noqa: E402
from src.config import DATOS_DIR, LOGS_DIR, MATRIZ_PATH  # noqa: E402
from src.extractor import _leer, hay_resultado_guardado, motivo_bloqueo  # noqa: E402
from src.matriz import HOJA_INGRESO, _filas_por_id  # noqa: E402
from src.llm import MENSAJE_SIN_CUOTA  # noqa: E402
from src.proceso import guardar_en_matriz, procesar_documento  # noqa: E402
from src.soportes import agrupar  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("carpeta", type=Path, nargs="?", default=DATOS_DIR / "10_2024_2025_Otros")
    parser.add_argument("--forzar", action="store_true")
    parser.add_argument("--rehacer", nargs="+", default=[], metavar="NUMERO",
                        help="números de acto a extraer de nuevo con las reglas actuales (p. ej. 02449 05572)")
    parser.add_argument("--max-nuevos", type=int, default=None,
                        help="máximo de documentos nuevos (que llaman a la IA) en esta corrida; el resto queda pendiente")
    parser.add_argument("--solo-guardados", action="store_true",
                        help="no llama a la IA: escribe solo los documentos con resultado guardado")
    parser.add_argument("--incluir-actos-v3", action="store_true",
                        help="llama a la IA también para actos que ya están en la v3 de Oscar (solo dan complementos)")
    args = parser.parse_args()

    pdfs = sorted(p for p in args.carpeta.rglob("*") if p.is_file() and p.suffix.lower() == ".pdf")
    if not pdfs:
        sys.exit(f"No hay PDF en {args.carpeta}")

    # 1. duplicados idénticos: se procesan una sola vez
    vistos: dict[str, Path] = {}
    unicos, resumen = [], []
    for pdf in pdfs:
        datos = pdf.read_bytes()
        if not datos:  # vacío: no es duplicado de nada; se bloquea más adelante con su razón
            unicos.append(pdf)
            continue
        md5 = hashlib.md5(datos).hexdigest()
        if md5 in vistos:
            resumen.append({"archivo": pdf.name, "carpeta": str(pdf.parent),
                            "escritura_matriz": f"omitido: duplicado idéntico de {vistos[md5]}"})
        else:
            vistos[md5] = pdf
            unicos.append(pdf)

    # 2. constancias y anexos se unen a su acto
    grupo = agrupar(unicos)
    for s in grupo.sin_acto:
        print(f"Soporte sin acto identificado (se procesa aparte): {s.ruta.name}")
        grupo.principales[s.ruta] = []

    registros, nuevos, sin_cuota, en_espera = [], 0, False, []
    # actos ya registrados: no se gasta una segunda lectura en otro archivo del mismo acto (src/antes_de_llamar.py)
    registrados = {str(f.get("id_acto")) for f in _filas_por_id(MATRIZ_PATH, HOJA_INGRESO).values() if f.get("id_acto")}
    actos = sorted(grupo.principales)
    for n, pdf in enumerate(actos, 1):
        print(f"[{n}/{len(actos)}] {pdf.relative_to(args.carpeta)}")
        soportes = grupo.principales[pdf]
        motivo = motivo_bloqueo(pdf)
        if motivo:  # escaneo ilegible: no va a la IA ni a la matriz
            print(f"  BLOQUEADO: {motivo}")
            resumen.append({"archivo": pdf.name, "carpeta": str(pdf.parent), "bloqueado": motivo})
            continue
        rehacer = any(n.lstrip("0") in [x.lstrip("0") for x in re.findall(r"\d+", pdf.stem)] for n in args.rehacer)
        forzar = args.forzar or rehacer
        es_nuevo = forzar or not hay_resultado_guardado(pdf, soportes)
        if es_nuevo and not forzar:
            # revisiones sin costo antes de gastar una llamada cuya respuesta se descartaría
            espera = motivo_espera(pdf, _leer(pdf, False, lambda _: None).paginas,
                                   registrados | {r.id_acto for r in registros}, args.incluir_actos_v3)
            if espera:
                print(f"  EN ESPERA (no se llama a la IA): {espera}")
                resumen.append({"archivo": pdf.name, "carpeta": str(pdf.parent), "escritura_matriz": f"en espera: {espera}"})
                en_espera.append(pdf.name)
                continue
        if es_nuevo:
            limite = 0 if args.solo_guardados else args.max_nuevos
            if sin_cuota or (limite is not None and nuevos >= limite):
                motivo = "sin cuota de la IA" if sin_cuota else "límite de documentos nuevos de esta corrida"
                print(f"  queda pendiente para otra corrida ({motivo})")
                resumen.append({"archivo": pdf.name, "carpeta": str(pdf.parent),
                                "escritura_matriz": f"pendiente: {motivo}"})
                continue
        doc = procesar_documento(pdf, forzar=forzar, soportes=soportes)
        if es_nuevo and doc.registros:
            nuevos += 1  # solo cuentan los procesados con éxito
        if MENSAJE_SIN_CUOTA in str(doc.resumen.get("error", "")):
            sin_cuota = True  # no tiene sentido seguir llamando: el resto queda pendiente
        resumen.append(doc.resumen)
        if doc.registros:
            registros.append(doc.registros)
            print(f"  {doc.registros.id_acto}: {doc.resumen['filas_01']} filas 01, {doc.resumen['filas_02']} obligaciones, "
                  f"{doc.resumen['campos_revisar']} por revisar")
            resumen += [{"archivo": s.ruta.name, "carpeta": str(s.ruta.parent), "id_acto": doc.registros.id_acto,
                         "escritura_matriz": f"unido a {doc.registros.id_acto} ({s.tipo})"} for s in soportes]

    # al final: encadena los actos del lote entre sí y con la matriz, escribe en la copia y actualiza los CSV
    escritura = guardar_en_matriz(registros, resumen)
    errores = sum(1 for r in resumen if r.get("error"))
    bloqueados = [r["archivo"] for r in resumen if r.get("bloqueado")]
    print(f"\nListo: {len(registros)} actos procesados, {errores} con error, {len(bloqueados)} bloqueados.")
    for b in bloqueados:
        print(f"  bloqueado (no va a la matriz): {b}")
    if en_espera:
        print(f"{len(en_espera)} documentos en espera sin gastar cuota (ver resumen.csv); se procesan con --forzar"
              " o, si son actos de la v3, con --incluir-actos-v3.")
    if escritura:
        print(f"Escrito en la matriz: {escritura.filas_01} filas en 01_Ingreso y {escritura.filas_02} en "
              f"02_Obligaciones_Hacer → {escritura.ruta}")
        for acto, motivo in escritura.actos_omitidos.items():
            print(f"  no escrito {acto}: {motivo}")
        if escritura.cierres_pendientes:
            print(f"  {len(escritura.cierres_pendientes)} cierres propuestos para filas hechas a mano "
                  "(ver cierres_propuestos.csv)")
        for acto in escritura.actos_retirados:
            print(f"  retirado de la copia {acto}: venía de un documento bloqueado")
    print(f"Registro: {LOGS_DIR}/revision.csv, resumen.csv, cierres_propuestos.csv, bloqueados.csv")


if __name__ == "__main__":
    main()
