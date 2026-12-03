"""Mide la precisión de la herramienta contra los registros llenados a mano en la matriz.

Busca en Datos/ los PDF citados en 01_Ingreso (columna archivo_pdf), los procesa
(con caché), los encadena entre sí y con el resto de la matriz, y compara
FILA POR FILA. Las filas se emparejan por permiso y bloque de frecuencias.

La métrica clave es "errores sin marca": valores distintos a los de la matriz
que la herramienta NO marcó para revisión.

Uso:
    .venv/bin/python scripts/evaluar.py                  # todos los actos de la matriz con PDF ubicable
    .venv/bin/python scripts/evaluar.py --max 5          # solo los primeros 5 (prueba rápida)
    .venv/bin/python scripts/evaluar.py --solo-cache     # no llama a la IA; evalúa lo ya procesado
    .venv/bin/python scripts/evaluar.py --acto RES-MINTIC-2024-02449   # un solo acto (se puede repetir)
"""
from __future__ import annotations

import argparse
import re
import sys
import unicodedata
import warnings
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import openpyxl  # noqa: E402

from src.config import DATOS_DIR, MATRIZ_PATH  # noqa: E402
from src.encadenador import encadenar  # noqa: E402
from src.extractor import ruta_cache  # noqa: E402
from src.logs import actualizar_csv  # noqa: E402
from src.matriz import cargar_matriz  # noqa: E402
from src.pdf_texto import leer_pdf  # noqa: E402
from src.proceso import procesar_documento  # noqa: E402
from src.registros import tramos  # noqa: E402
from src.verificador import a_numero, digitos, normalizar  # noqa: E402

CAMPOS_FILA = [
    "tipo_acto", "numero_acto", "fecha_acto", "accion_acto", "aspecto_afectado", "id_acto_relacionado",
    "expediente", "id_permiso", "operador", "razon_social", "nit", "banda", "duplexacion", "id_segmento",
    "fecha_ejecutoria", "referencia_cctr", "inicio_permiso", "fin_permiso", "inicio_estado", "fin_estado_exclusivo",
]
CAMPOS_ACTO_UNICO = ["contraprestacion_total_cop", "contraprestacion_pecuniaria_cop", "obligaciones_hacer_cop"]


def _nombre(n: str) -> str:
    n = unicodedata.normalize("NFC", n).lower()
    n = re.sub(r"\(\d+\)(?=\.pdf$)", "", n)
    return re.sub(r"\s+", " ", n).strip()


def _leer_hoja(ws) -> list[dict]:
    filas = list(ws.iter_rows(values_only=True))
    return [dict(zip(filas[0], f)) for f in filas[1:] if f[0]]


def _comparable(campo: str, valor):
    if valor in (None, ""):
        return None
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    if campo in ("numero_acto", "expediente", "nit"):
        return digitos(str(valor)).lstrip("0")
    if campo == "referencia_cctr":
        grupos = re.findall(r"\d+", str(valor))
        return grupos[0] if grupos else str(valor)
    if campo.endswith("_cop") or campo.endswith("_mhz") or campo == "cantidad_comprometida":
        n = a_numero(valor)
        return round(n, 2) if n is not None else str(valor)
    return re.sub(r"\s+", " ", re.sub(r"[^\w ]", "", normalizar(str(valor)))).strip()


def _iguales(a, b) -> bool:
    if isinstance(a, float) and isinstance(b, float):
        return abs(a - b) <= 1
    return a == b


def _clave(fila: dict) -> tuple:
    return (digitos(fila.get("expediente")) or fila.get("operador"), tramos(fila))


def _emparejar(manuales: list[dict], extraidas: list) -> tuple[list, list, list]:
    """Empareja filas por (permiso, bloque); devuelve pares, manuales sin pareja y extraídas sin pareja."""
    libres = list(extraidas)
    pares, sin_pareja = [], []
    for m in manuales:
        x = next((x for x in libres if _clave(x.valores) == _clave(m)), None)
        if x is None:  # respaldo: mismo bloque aunque cambie el expediente
            x = next((x for x in libres if tramos(x.valores) == tramos(m)), None)
        if x is None:
            sin_pareja.append(m)
        else:
            libres.remove(x)
            pares.append((m, x))
    return pares, sin_pareja, libres


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--max", type=int, default=None)
    parser.add_argument("--solo-cache", action="store_true")
    parser.add_argument("--acto", action="append", help="id_acto de la matriz a evaluar (se puede repetir)")
    args = parser.parse_args()

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = openpyxl.load_workbook(MATRIZ_PATH, read_only=True, data_only=True)
    manual = defaultdict(list)
    for f in _leer_hoja(wb["01_Ingreso"]):
        manual[f["id_acto"]].append(f)
    manual_obl = defaultdict(list)
    for f in _leer_hoja(wb["02_Obligaciones_Hacer"]):
        manual_obl[f["id_acto"]].append(f)

    indice = defaultdict(list)
    for p in DATOS_DIR.rglob("*"):
        if p.is_file() and p.suffix.lower() == ".pdf":
            indice[_nombre(p.name)].append(p)

    pdfs, sin_pdf = {}, []
    for id_acto, filas in manual.items():
        candidatos = indice.get(_nombre(filas[0]["archivo_pdf"] or ""), [])
        if candidatos:
            pdfs.setdefault(candidatos[0], id_acto)
        else:
            sin_pdf.append(f"{id_acto} ({filas[0]['archivo_pdf']})")
    lista = [(p, i) for p, i in pdfs.items() if not args.acto or i in args.acto][: args.max]
    if args.acto and not lista:
        sys.exit(f"No se encontró en Datos/ el PDF de {', '.join(args.acto)}")

    lote, modelos, avisos_archivo = [], {}, []
    for n, (pdf, id_esperado) in enumerate(lista, 1):
        print(f"[{n}/{len(lista)}] {pdf.name}")
        if args.solo_cache and not ruta_cache(leer_pdf(pdf)).exists():
            print("  sin resultado guardado: se omite")
            continue
        doc = procesar_documento(pdf)
        if not doc.registros:
            continue
        if doc.registros.id_acto not in manual:
            avisos_archivo.append(f"{pdf.name}: la matriz lo asocia a {id_esperado} pero el PDF contiene {doc.registros.id_acto}")
            print(f"  ⚠ el PDF contiene {doc.registros.id_acto}, no {id_esperado}")
            continue
        lote.append(doc.registros)
        modelos[doc.registros.id_acto] = doc.resumen.get("modelo")
    encadenar(lote, cargar_matriz().registro, cargar_matriz().registro_obligaciones)  # el lote reemplaza sus propios actos en el registro

    detalle = []

    def anotar(id_acto, archivo, fila_id, campo, m, x, estado):
        mc, xc = _comparable(campo, m), _comparable(campo, x)
        if mc is None and xc is None:
            return
        resultado = ("solo en extracción" if mc is None else "falta en extracción" if xc is None
                     else "igual" if _iguales(mc, xc) else "distinto")
        detalle.append({"id_acto": id_acto, "archivo": archivo, "fila": fila_id, "campo": campo,
                        "matriz_manual": m, "extraccion": x, "resultado": resultado,
                        "verificacion": estado, "modelo": modelos.get(id_acto)})

    for reg in lote:
        filas_m = manual[reg.id_acto]
        pares, faltantes, sobrantes = _emparejar(filas_m, reg.ingreso)
        anotar(reg.id_acto, reg.archivo, "acto", "cantidad de filas 01", len(filas_m), len(reg.ingreso), "ok")
        for m, x in pares:
            for campo in CAMPOS_FILA:
                anotar(reg.id_acto, reg.archivo, m["id_registro"], campo, m.get(campo), x.valores.get(campo),
                       x.estados.get(campo, "ok"))
        for m in faltantes:
            anotar(reg.id_acto, reg.archivo, m["id_registro"], "fila (permiso + bloque)",
                   f"{m.get('id_permiso')} {tramos(m)}", None, "ok")
        for x in sobrantes:
            anotar(reg.id_acto, reg.archivo, x.valores["id_registro"], "fila (permiso + bloque)",
                   None, f"{x.valores.get('id_permiso')} {tramos(x.valores)}", "ok")
        for campo in CAMPOS_ACTO_UNICO:
            anotar(reg.id_acto, reg.archivo, "acto", campo, filas_m[0].get(campo),
                   reg.ingreso[0].valores.get(campo) if reg.ingreso else None,
                   reg.ingreso[0].estados.get(campo, "ok") if reg.ingreso else "ok")
        anotar(reg.id_acto, reg.archivo, "acto", "cantidad de obligaciones",
               len(manual_obl.get(reg.id_acto, [])), len(reg.obligaciones), "ok")

    if not detalle:
        sys.exit("No hubo documentos evaluados.")

    print("\n== PRECISIÓN POR CAMPO (contra la matriz llenada a mano)")
    print(f"   {'campo':30} {'igual':>6} {'distinto':>9} {'falta':>6} {'extra':>6}   errores sin marca")
    por_campo = defaultdict(lambda: defaultdict(int))
    for d in detalle:
        por_campo[d["campo"]][d["resultado"]] += 1
        if d["resultado"] in ("distinto", "solo en extracción") and d["verificacion"] == "ok":
            por_campo[d["campo"]]["sin_marca"] += 1
    for campo, c in por_campo.items():
        print(f"   {campo:30} {c['igual']:6} {c['distinto']:9} {c['falta en extracción']:6} "
              f"{c['solo en extracción']:6}   {c['sin_marca'] or ''}")
    total = sum(c["igual"] + c["distinto"] for c in por_campo.values())
    iguales = sum(c["igual"] for c in por_campo.values())
    sin_marca = sum(c["sin_marca"] for c in por_campo.values())
    print(f"\n   Coincidencia donde ambos tienen dato: {iguales}/{total} ({iguales / max(total, 1):.0%})")
    print(f"   Diferencias que la herramienta NO marcó: {sin_marca}  ← revisar estas en el Excel")
    for a in avisos_archivo:
        print(f"   ⚠ {a}")
    if sin_pdf and not args.acto:
        print(f"   PDF no ubicados en Datos/: {', '.join(sin_pdf)}")

    orden = {"distinto": 0, "falta en extracción": 1, "solo en extracción": 2, "igual": 3}
    detalle.sort(key=lambda d: (orden[d["resultado"]], d["id_acto"]))
    salida = actualizar_csv("evaluacion.csv", list(detalle[0]), detalle, "id_acto")
    print(f"\nDetalle: {salida}")


if __name__ == "__main__":
    main()
