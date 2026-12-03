"""Cuenta los documentos que todavía necesitan una llamada a la IA (sin gastar cuota).

No cuenta: los ya leídos, los dañados o ilegibles, los soportes (constancias y anexos, que van con su acto)
ni los que quedan en espera (resolución general, acto de la v3, otro archivo de un acto ya registrado).

Uso: .venv/bin/python -W ignore scripts/contar_pendientes.py [--total]
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.antes_de_llamar import motivo_espera  # noqa: E402
from src.config import DATOS_DIR, MATRIZ_PATH  # noqa: E402
from src.extractor import _leer, hay_resultado_guardado, motivo_bloqueo  # noqa: E402
from src.matriz import HOJA_INGRESO, _filas_por_id  # noqa: E402
from src.soportes import agrupar  # noqa: E402


def pendientes(carpeta: Path, registrados: set[str]) -> int:
    vistos, unicos = set(), []
    for p in sorted(x for x in carpeta.rglob("*") if x.is_file() and x.suffix.lower() == ".pdf"):
        datos = p.read_bytes()
        if not datos:
            continue
        m = hashlib.md5(datos).hexdigest()
        if m not in vistos:
            vistos.add(m)
            unicos.append(p)
    grupo = agrupar(unicos)
    for s in grupo.sin_acto:
        grupo.principales[s.ruta] = []
    n = 0
    for pdf, soportes in grupo.principales.items():
        if motivo_bloqueo(pdf) or hay_resultado_guardado(pdf, soportes):
            continue
        if motivo_espera(pdf, _leer(pdf, False, lambda _: None).paginas, registrados):
            continue
        n += 1
    return n


def main() -> None:
    registrados = {str(f.get("id_acto")) for f in _filas_por_id(MATRIZ_PATH, HOJA_INGRESO).values() if f.get("id_acto")}
    total = 0
    for carpeta in sorted(p for p in DATOS_DIR.iterdir() if p.is_dir()):
        n = pendientes(carpeta, registrados)
        total += n
        if "--total" not in sys.argv and n:
            print(f"{carpeta.name:35} {n}")
    print(total if "--total" in sys.argv else f"TOTAL {total}")


if __name__ == "__main__":
    main()
