"""Revisiones baratas ANTES de gastar una llamada a Gemini (23/11/2026).

Principio del extractor: Gemini lee e interpreta cada acto UNA vez; Python verifica y calcula.
Este módulo evita llamadas cuya respuesta se descartaría después:

- resolución general de subasta: va a la hoja 04, que el extractor no llena;
- otro archivo de un acto ya registrado en la matriz (mismo número y año en el nombre del archivo
  Y en el encabezado de la p. 1);
- acto que ya está en la v3 consolidada por Oscar (mismo nombre de archivo): la respuesta solo
  alimentaría complementos_propuestos.csv. Se procesa igual con --incluir-actos-v3.

Nada se descarta en silencio: el documento queda "en espera" en el resumen, con el motivo, y se
procesa con --forzar o con la opción correspondiente. Medición sobre las respuestas guardadas:
scripts/evaluar_antes_de_llamar.py (no gasta cuota).
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from src.preproceso import MESES

# encabezado ANCLADO: al inicio de la p. 1, antes del título "Por la cual …" (así no se toma un acto citado)
_ENCABEZADO = re.compile(
    rf"resoluci[oó]n\s*(?:n[uú]mero|no\.?|n[°º.]|nro\.?)?\s*:?\s*([0-9][0-9.\s]{{0,8}}[0-9]|[0-9])\s*\(?\s*del?\s+"
    rf"(?:\d{{1,2}}\s*(?:de\s+)?(?:{MESES})?\s*(?:de[l]?\s+)?)?((?:19|20)\d\d)", re.I)
_TITULO = re.compile(r"por\s+(?:la|medio\s+de\s+la)\s+cual", re.I)
# un acto que nombra a un proveedor (NIT, razón social) es individual aunque esté en una carpeta "resolución general"
_PROVEEDOR = re.compile(r"\bnit\b|identificad[ao]s?\s+con|a\s+la\s+(?:empresa|sociedad)|\bs\.?\s?a\.?\s?s\b|"
                        r"\bs\.\s?a\.|\be\.?\s?s\.?\s?p\b|\bproveedor(?:es)?\s+[A-ZÁÉÍÓÚ]", re.I)


def plano(texto: str) -> str:
    t = "".join(c for c in unicodedata.normalize("NFKD", texto or "") if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", t).lower()


def acto_del_nombre(nombre: str) -> tuple[str, str] | None:
    """('2912', '2012') desde 'Resolucion 2912 del 30 de noviembre de 2012.pdf', o None si es ambiguo."""
    stem = Path(nombre).stem
    anios = re.findall(r"(?<!\d)((?:19|20)\d\d)(?!\d)", stem)
    numeros = [n for n in re.findall(r"(?<!\d)(\d{2,6})(?!\d)", stem) if n not in anios]
    if len(set(anios)) == 1 and len({n.lstrip("0") for n in numeros}) == 1:
        return numeros[0].lstrip("0"), anios[0]
    return None


def encabezado_anclado(paginas: list[str]) -> tuple[str, str] | None:
    """(número, año) del encabezado al inicio de la p. 1, antes del título; None si no se ve con claridad."""
    if not paginas:
        return None
    texto = re.sub(r"\s+", " ", paginas[0])
    t = _TITULO.search(texto)
    zona = texto[: t.start()] if t else texto[:500]
    m = _ENCABEZADO.search(zona)
    if not m:
        return None
    numero = re.sub(r"\D", "", m.group(1)).lstrip("0")
    return (numero, m.group(2)) if numero else None


def titulo_p1(paginas: list[str]) -> str:
    texto = re.sub(r"\s+", " ", paginas[0] if paginas else "")
    t = _TITULO.search(texto)
    return texto[t.start(): t.start() + 400] if t else ""


def es_resolucion_general(ruta: Path, paginas: list[str]) -> str | None:
    """Motivo si el documento es una resolución general de subasta; None si no o si hay duda."""
    titulo = titulo_p1(paginas)[:300]
    if titulo and _PROVEEDOR.search(titulo):
        return None  # nombra a un proveedor: acto individual
    if "resolucion general" in plano(str(ruta)):
        return "la carpeta o el archivo dice 'resolución general' y el título no nombra a un proveedor"
    # No se usa el título leído en el texto: las adjudicaciones de 2020 citan en la p. 1 el título de la
    # resolución general 3078 y la regla las confundía (5 falsas alarmas medidas). Sin carpeta, decide Gemini.
    return None


@lru_cache
def archivos_v3() -> frozenset[str]:
    """Nombres de archivo (archivo_pdf) de las filas de la v3 consolidada por Oscar."""
    from src.config import MATRIZ_V3_PATH
    from src.matriz import HOJA_INGRESO, _filas_por_id
    if not MATRIZ_V3_PATH.exists():
        return frozenset()
    return frozenset(plano(Path(str(f.get("archivo_pdf"))).name) for f in _filas_por_id(MATRIZ_V3_PATH, HOJA_INGRESO).values()
                     if f.get("archivo_pdf"))


def motivo_espera(ruta: Path, paginas: list[str], actos_registrados: set[str], incluir_v3: bool = False) -> str | None:
    """Por qué NO conviene gastar una llamada en este documento ahora, o None si hay que llamar."""
    from src.matriz import id_acto_desde_texto
    general = es_resolucion_general(ruta, paginas)
    if general:
        return f"resolución general de subasta ({general}): va a la hoja 04, que el extractor no llena"
    if not incluir_v3 and plano(ruta.name) in archivos_v3():
        return "acto ya consolidado por Oscar en la v3 (mismo archivo): la respuesta no se escribiría en la matriz"
    nombre, encabezado = acto_del_nombre(ruta.name), encabezado_anclado(paginas)
    if nombre and encabezado and nombre == encabezado:
        id_acto = id_acto_desde_texto(*nombre)
        if id_acto in actos_registrados:
            return (f"{id_acto} ya está registrado en la matriz desde otro archivo (el nombre y el encabezado de la "
                    "p. 1 coinciden): sería una segunda lectura del mismo acto")
    return None
