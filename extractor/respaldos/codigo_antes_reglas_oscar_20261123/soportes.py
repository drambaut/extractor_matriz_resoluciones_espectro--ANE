"""Reconoce los PDF de soporte (constancias de ejecutoria, anexos técnicos) y los une a su acto.

Un soporte no es un acto: es parte del expediente de otro acto (00_Guia, "Entradas":
constancias, anexos técnicos…). Por eso no genera filas propias: se lee junto con
el acto principal y sus datos (firmeza, rangos) quedan en las filas de ese acto.

Un PDF es soporte si el NOMBRE lo dice (constancia, ejecutoria, anexo) Y el
CONTENIDO lo confirma (no tiene parte resolutiva o empieza como constancia/anexo).

Se asigna a su acto:
1. por el número del acto en el nombre del archivo ("Constancia… 02658 de 2024" → 02658);
2. si el nombre no trae número, por la carpeta: la única resolución de la misma carpeta.
Si no se puede determinar, no se adivina: se procesa aparte y se informa.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from src.pdf_texto import leer_pdf
from src.verificador import normalizar

PATRON_NOMBRE = re.compile(r"(?i)constancia|ejecutoria|anexo")
TIPOS = [("constancia", "constancia de firmeza"), ("ejecutoria", "constancia de firmeza"), ("anexo", "anexo técnico")]


@dataclass
class Soporte:
    ruta: Path
    tipo: str  # "constancia de firmeza" | "anexo técnico"


@dataclass
class Agrupacion:
    principales: dict[Path, list[Soporte]] = field(default_factory=dict)
    sin_acto: list[Soporte] = field(default_factory=list)  # soportes cuyo acto no se encontró


def tipo_soporte(ruta: Path) -> str | None:
    """Tipo de soporte, o None si el PDF es un acto."""
    if not PATRON_NOMBRE.search(ruta.stem):
        return None
    try:
        doc = leer_pdf(ruta)
    except ValueError:
        return None
    texto = " ".join(doc.paginas)
    inicio = normalizar(" ".join(doc.paginas[:2]))[:3000]
    if inicio:  # con texto: el contenido debe confirmarlo
        # un acto tiene parte resolutiva ("RESUELVE" en mayúsculas; los títulos citados dicen "se resuelve")
        es_acto = "RESUELVE" in texto
        parece_soporte = inicio.startswith(("constancia", "anexo")) or re.search(
            r"hace constar|quedando en firme|constancia de (firmeza|ejecutoria)", inicio)
        if es_acto and not parece_soporte:
            return None
    nombre = ruta.stem.lower()
    return next(t for clave, t in TIPOS if clave in nombre)


def _numeros_acto(nombre: str) -> set[str]:
    """Números de acto en un nombre de archivo, sin años ni frecuencias ('1900 MHz')."""
    sin_mhz = re.sub(r"(?i)\d+\s*mhz", " ", nombre)
    return {n.lstrip("0") for n in re.findall(r"(?<!\d)(\d{3,5})(?!\d)", sin_mhz)
            if not re.fullmatch(r"(19|20)\d\d", n)}


def agrupar(pdfs: list[Path]) -> Agrupacion:
    """Separa actos y soportes, y asigna cada soporte a su acto."""
    soportes, actos = [], []
    for pdf in pdfs:
        tipo = tipo_soporte(pdf)
        (soportes.append(Soporte(pdf, tipo)) if tipo else actos.append(pdf))

    grupo = Agrupacion({a: [] for a in actos})
    for s in soportes:
        numeros = _numeros_acto(s.ruta.stem)
        candidatos = [a for a in actos if numeros & _numeros_acto(a.stem)] if numeros else []
        if not candidatos and not numeros:
            candidatos = [a for a in actos if a.parent == s.ruta.parent]
        if len(candidatos) > 1:  # preferir el de la misma carpeta
            misma = [a for a in candidatos if a.parent == s.ruta.parent]
            candidatos = misma or candidatos
        if len(candidatos) == 1:
            grupo.principales[candidatos[0]].append(s)
        else:
            grupo.sin_acto.append(s)
    return grupo


def mismo_archivo(a: Path, b: Path) -> bool:
    """Compara archivos, no textos: en macOS los acentos de una ruta pueden venir codificados distinto (NFC/NFD)."""
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def soportes_de(pdf: Path, alcance: Path) -> list[Soporte]:
    """Soportes de `pdf` dentro de `alcance` (búsqueda recursiva), para procesar un solo acto."""
    pdfs = sorted(p for p in alcance.rglob("*") if p.is_file() and p.suffix.lower() == ".pdf")
    propio = next((p for p in pdfs if mismo_archivo(p, pdf)), None)
    if propio is None:
        pdfs.append(pdf)
        propio = pdf
    return agrupar(pdfs).principales.get(propio, [])


def acto_de(soporte: Path, alcance: Path) -> Path | None:
    """Acto al que pertenece un PDF de soporte, dentro de `alcance`."""
    pdfs = sorted(p for p in alcance.rglob("*") if p.is_file() and p.suffix.lower() == ".pdf")
    return next((a for a, ss in agrupar(pdfs).principales.items()
                 if any(mismo_archivo(s.ruta, soporte) for s in ss)), None)
