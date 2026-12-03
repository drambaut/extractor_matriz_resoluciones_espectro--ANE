"""Mide si la transcripción (OCR) de un escaneado es legible.

Se cuenta qué proporción de las palabras transcritas existen en un vocabulario de
referencia (src/vocabulario_es.txt: palabras de las ~140 resoluciones del repositorio
que sí tienen texto). En los escaneos legibles da 80–90 %; en escaneos de muy baja
resolución (p. ej. dos hojas por página a ~75 ppp) da 10–12 %, y lo que se le pase a
la IA sería ruido: inventaría datos.

Por debajo del umbral, el documento no se manda a la IA y se reporta como ilegible.
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from pathlib import Path

UMBRAL_LEGIBILIDAD = 0.5


@lru_cache
def _vocabulario() -> frozenset[str]:
    ruta = Path(__file__).with_name("vocabulario_es.txt")
    return frozenset(ruta.read_text(encoding="utf-8").split())


def _palabras(texto: str) -> list[str]:
    texto = unicodedata.normalize("NFKD", texto.lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.findall(r"[a-zñ]{4,}", texto)


def legibilidad(paginas: list[str]) -> float:
    """Proporción de palabras reconocibles (0 a 1)."""
    palabras = _palabras(" ".join(paginas))
    if not palabras:
        return 0.0
    vocabulario = _vocabulario()
    return sum(p in vocabulario for p in palabras) / len(palabras)


class DocumentoIlegible(RuntimeError):
    pass
