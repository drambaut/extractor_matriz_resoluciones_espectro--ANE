"""Transcripción (OCR) de PDF escaneados.

Motores:
- "macos": OCR nativo de macOS (Vision) vía ocrmac. Es local, gratis, rápido y no tiene
  el filtro de "recitación" de Gemini. Solo funciona en Mac.
- "gemini": la IA transcribe el PDF. Funciona en cualquier equipo, pero gasta cuota y a
  veces se niega a reproducir textos publicados (finish_reason=RECITATION).

OCR_MOTOR en .env: auto (por defecto: macos si está disponible, si no gemini), macos o gemini.
"""
from __future__ import annotations

import io
import os
import re
import sys
from pathlib import Path
from typing import Callable

import pymupdf
from google.genai import types

from src.llm import generar_texto
from src.pdf_texto import partir_pdf

PAGINAS_POR_LOTE_GEMINI = 4
DPI_OCR = 300

INSTRUCCION_OCR = """Transcribe LITERALMENTE todo el texto de este PDF escaneado de {n} página(s).
- Antes del texto de cada página escribe una línea con <<<PÁGINA k>>>, con k de 1 a {n} en orden.
- No corrijas, no resumas, no completes ni omitas nada. Conserva números, fechas y mayúsculas tal como se ven.
- Si una página contiene dos hojas escaneadas lado a lado, transcribe primero la izquierda y luego la derecha.
- Tablas: una fila por línea, con las celdas separadas por " | ".
- Si algo no se puede leer, escribe [ilegible]. No escribas nada más aparte de la transcripción."""


def macos_disponible() -> bool:
    if sys.platform != "darwin":
        return False
    try:
        import ocrmac  # noqa: F401
    except ImportError:
        return False
    return True


def motor_ocr() -> str:
    motor = os.getenv("OCR_MOTOR", "auto").lower()
    if motor == "auto":
        return "macos" if macos_disponible() else "gemini"
    return motor


def _ordenar_lineas(lineas: list, dos_hojas: bool) -> str:
    """Ordena las líneas de Vision (bbox normalizado, origen abajo-izquierda) en orden de lectura."""
    def clave(linea):
        x, y, _, h = linea[2]
        columna = int(x >= 0.5) if dos_hojas else 0
        return (columna, -round(y + h, 3), x)
    return "\n".join(linea[0] for linea in sorted(lineas, key=clave))


def transcribir_macos(ruta: Path, log: Callable[[str], None] = print) -> list[str]:
    from ocrmac import ocrmac
    from PIL import Image

    paginas = []
    with pymupdf.open(ruta) as pdf:
        log(f"  transcribiendo {len(pdf)} páginas con OCR de macOS…")
        for pagina in pdf:
            imagen = Image.open(io.BytesIO(pagina.get_pixmap(dpi=DPI_OCR).tobytes("png")))
            lineas = ocrmac.OCR(imagen, language_preference=["es-ES"], recognition_level="accurate").recognize()
            # escaneo apaisado = normalmente dos hojas lado a lado
            paginas.append(_ordenar_lineas(lineas, dos_hojas=imagen.width > imagen.height))
    return paginas


def transcribir_gemini(ruta: Path, n_paginas: int, log: Callable[[str], None] = print) -> list[str]:
    paginas = []
    for desde in range(0, n_paginas, PAGINAS_POR_LOTE_GEMINI):
        hasta = min(desde + PAGINAS_POR_LOTE_GEMINI, n_paginas)
        log(f"  transcribiendo páginas {desde + 1}-{hasta} de {n_paginas} con Gemini…")
        n = hasta - desde
        texto, _ = generar_texto(
            [types.Part.from_bytes(data=partir_pdf(ruta, desde, hasta), mime_type="application/pdf"),
             INSTRUCCION_OCR.format(n=n)],
            log=log,
        )
        partes = re.split(r"<<<\s*P[ÁA]GINA\s*(\d+)\s*>>>", texto)
        por_pagina = {int(k): t.strip() for k, t in zip(partes[1::2], partes[2::2])}
        if not por_pagina:  # el modelo no puso marcas: todo el lote queda en su primera página
            por_pagina = {1: texto.strip()}
        paginas += [por_pagina.get(k, "") for k in range(1, n + 1)]
    return paginas
