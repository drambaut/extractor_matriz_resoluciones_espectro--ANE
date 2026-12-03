"""Lectura de PDF: texto por página y detección de escaneados."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

import pymupdf

# Una página con menos caracteres que esto se considera imagen (escaneada).
MIN_CHARS_PAGINA = 50


@dataclass
class DocumentoPDF:
    ruta: Path
    md5: str
    paginas: list[str]  # índice 0 = página 1
    transcrito: bool = False  # True: las páginas vienen de la transcripción (OCR) de un escaneado
    etiquetas: list | None = None  # por página: None (acto) o "constancia de firmeza: archivo.pdf, p. 1" (soporte)

    @property
    def n_paginas(self) -> int:
        return len(self.paginas)

    @property
    def paginas_sin_texto(self) -> int:
        return sum(1 for p in self.paginas if len(p.strip()) < MIN_CHARS_PAGINA)

    @property
    def escaneado(self) -> bool:
        return self.transcrito or (self.n_paginas > 0 and self.paginas_sin_texto / self.n_paginas > 0.5)

    def texto_marcado(self) -> str:
        """Texto completo con marcas de página que el modelo usa para citar."""
        etiquetas = self.etiquetas or [None] * self.n_paginas
        return "\n".join(
            f"<<<PÁGINA {i}{' — SOPORTE ' + e if e else ''}>>>\n{texto.strip()}"
            for i, (texto, e) in enumerate(zip(self.paginas, etiquetas), 1)
        )


def leer_pdf(ruta: str | Path) -> DocumentoPDF:
    ruta = Path(ruta)
    datos = ruta.read_bytes()
    if not datos:
        raise ValueError(f"El archivo está vacío (0 bytes): {ruta}")
    md5 = hashlib.md5(datos).hexdigest()
    with pymupdf.open(stream=datos, filetype="pdf") as doc:
        paginas = [pagina.get_text("text") for pagina in doc]
    return DocumentoPDF(ruta=ruta, md5=md5, paginas=paginas)


def partir_pdf(ruta: Path, desde: int, hasta: int) -> bytes:
    """Bytes de un PDF con las páginas [desde, hasta) (índices desde 0)."""
    with pymupdf.open(ruta) as origen, pymupdf.open() as parte:
        parte.insert_pdf(origen, from_page=desde, to_page=hasta - 1)
        return parte.tobytes()
