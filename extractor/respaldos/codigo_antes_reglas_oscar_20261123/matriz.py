"""Lee de la matriz oficial todo lo que el extractor necesita.

- Catálogos (07), diccionario de campos (08) y guía (00): alimentan el prompt.
- Formatos de celda de 01 y 02: el Excel de salida usa los mismos.
- Separación dúplex por banda (06): para emparejar tramos FDD.
- Filas ya registradas en 01: para reutilizar id_segmento y encadenar estados.

Si el equipo cambia algo en el Excel oficial, el extractor lo toma solo.
"""
from __future__ import annotations

import re
import warnings
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path

import openpyxl

from src.config import MATRIZ_PATH

# campo de la matriz -> encabezado de la columna en 07_Catalogos
COLUMNAS_CATALOGO = {
    "tipo_acto": "tipo_acto",
    "operador": "operador_sigla",
    "banda": "banda_normalizada",
    "duplexacion": "canalizacion",
    "accion_acto": "accion_acto",
    "aspecto_afectado": "aspecto_afectado",
    "tipo_obligacion": "tipo_obligacion_hacer",
    "objeto_obligacion": "objeto_obligacion",
    "unidad": "unidad_obligacion",
}

HOJA_INGRESO = "01_Ingreso"
HOJA_OBLIGACIONES = "02_Obligaciones_Hacer"


@dataclass(frozen=True)
class Matriz:
    catalogos: dict[str, list[str]]
    diccionario: list[dict]
    guia: list[tuple[str, str]]
    columnas_ingreso: list[str]
    columnas_obligaciones: list[str]
    formatos: dict[str, dict[str, str]]  # hoja -> columna -> number_format
    separacion_duplex: dict[str, set[float]]  # banda normalizada -> separaciones FDD (MHz)
    registro: tuple[dict, ...]  # filas existentes de 01_Ingreso
    registro_obligaciones: tuple[dict, ...] = ()  # filas existentes de 02_Obligaciones_Hacer
    actos_generales: frozenset = frozenset()  # id_acto_general de 04_Actos_Subastas


def _abrir(ruta: Path, valores: bool):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # validaciones de datos no soportadas por openpyxl
        return openpyxl.load_workbook(ruta, read_only=True, data_only=valores)


def _banda_normalizada(nombre: str, bandas: list[str]) -> str | None:
    nombre = str(nombre or "").strip()
    if not nombre:
        return None
    if nombre.upper().startswith("AWS"):
        return "AWS"
    return next((b for b in bandas if b.split()[0] == nombre.split()[0]), None)


@lru_cache
def cargar_matriz(ruta: Path = MATRIZ_PATH) -> Matriz:
    wb = _abrir(ruta, valores=True)

    filas = list(wb["07_Catalogos"].iter_rows(values_only=True))
    fila_enc = next(i for i, f in enumerate(filas) if "operador_sigla" in f)
    encabezados = filas[fila_enc]
    catalogos = {}
    for campo, encabezado in COLUMNAS_CATALOGO.items():
        col = encabezados.index(encabezado)
        catalogos[campo] = [
            str(f[col]).strip() for f in filas[fila_enc + 1 :] if col < len(f) and f[col] is not None
        ]

    filas = list(wb["08_Matriz_Campos"].iter_rows(values_only=True))
    enc = [str(c) for c in filas[0]]
    diccionario = [dict(zip(enc, f)) for f in filas[1:] if f[0] and f[1] in (HOJA_INGRESO, HOJA_OBLIGACIONES)]

    guia = [
        (str(f[0]), str(f[1]))
        for f in wb["00_Guia"].iter_rows(values_only=True)
        if f[0] and f[1] and str(f[0]).startswith(("Paso", "Contexto", "Qué son"))
    ]

    separacion: dict[str, set[float]] = {}
    filas = list(wb["06_TopesEspectro"].iter_rows(values_only=True))
    enc = [str(c) for c in filas[0]]
    i_nombre, i_dif, i_tipo = enc.index("Nombre de la Banda"), enc.index(
        "Diferencia entre parte baja y parte alta [MHz]"), enc.index("Tipo de Canalización")
    for f in filas[1:]:
        banda = _banda_normalizada(f[i_nombre], catalogos["banda"])
        if banda and f[i_tipo] == "FDD" and f[i_dif]:
            separacion.setdefault(banda, set()).add(float(f[i_dif]))

    filas = list(wb[HOJA_INGRESO].iter_rows(values_only=True))
    columnas_ingreso = [c for c in filas[0] if c]
    registro = tuple(
        {k: (v.date() if isinstance(v, datetime) else v) for k, v in zip(columnas_ingreso, f)}
        for f in filas[1:]
        if f[0]
    )
    filas_obl = list(wb[HOJA_OBLIGACIONES].iter_rows(values_only=True))
    columnas_obligaciones = [c for c in filas_obl[0] if c and c != "control_obligacion"]  # M es fórmula
    registro_obligaciones = tuple(dict(zip(filas_obl[0], f)) for f in filas_obl[1:] if f[0])
    actos_generales = frozenset(f[0] for f in list(wb["04_Actos_Subastas"].iter_rows(values_only=True))[1:]
                                if f and f[0]) if "04_Actos_Subastas" in wb.sheetnames else frozenset()
    wb.close()

    # formatos de celda (fila 2 de cada hoja), en una lectura sin valores calculados
    wb = _abrir(ruta, valores=False)
    formatos = {}
    for hoja, columnas in ((HOJA_INGRESO, columnas_ingreso), (HOJA_OBLIGACIONES, columnas_obligaciones)):
        fila2 = next(wb[hoja].iter_rows(min_row=2, max_row=2))
        formatos[hoja] = {
            col: celda.number_format for col, celda in zip(columnas, fila2) if celda.number_format != "General"
        }
    wb.close()

    return Matriz(catalogos, diccionario, guia, columnas_ingreso, columnas_obligaciones,
                  formatos, separacion, registro, registro_obligaciones, actos_generales)


def separaciones_texto(matriz: Matriz) -> str:
    return ", ".join(f"{b} → +{', +'.join(f'{s:g}' for s in sorted(v))} MHz" for b, v in matriz.separacion_duplex.items())


def id_acto_desde_texto(numero: str | None, anio: str | None) -> str | None:
    """'598', '2014' -> 'RES-MINTIC-2014-00598'."""
    num = re.sub(r"\D", "", numero or "").lstrip("0")
    anio = re.sub(r"\D", "", anio or "")
    return f"RES-MINTIC-{anio}-{num.zfill(5)}" if num and len(anio) == 4 else None
