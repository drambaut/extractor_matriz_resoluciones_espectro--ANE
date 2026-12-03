"""Contraste con la revisión de Oscar (23/11/2026). No llama a la IA.

Regenera, con las respuestas ya guardadas y las reglas actuales, los actos que Oscar corrigió a mano
(familia del expediente 11083), en una copia de prueba aparte, y compara campo por campo:
- la v4 que se le entregó (extractor anterior) contra su revisión;
- la regeneración (extractor actual) contra su revisión.

La 02261/2011 no se regenera: está en la carpeta 04 (sin procesar) y se toma de la base, como en la revisión.

Uso: .venv/bin/python scripts/probar_revision_oscar.py
Salidas: salidas/prueba_revision_oscar.xlsx y salidas/logs/contraste_revision_oscar.csv
"""
from __future__ import annotations

import csv
import datetime
import os
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PROYECTO = RAIZ.parent
ACTOS = ["RES-MINTIC-2010-02573", "RES-MINTIC-2011-00691", "RES-MINTIC-2011-01574", "RES-MINTIC-2012-01204",
         "RES-MINTIC-2012-01939", "RES-MINTIC-2012-02912", "RES-MINTIC-2013-00329"]
CARPETA = PROYECTO / "Datos/06_2014_2018_Otros/06_REN_2019/CLARO"
CAMPOS = ["id_permiso", "id_segmento", "accion_acto", "id_acto_relacionado", "banda", "duplexacion", "inferior_1_mhz",
          "superior_1_mhz", "inferior_2_mhz", "superior_2_mhz", "inicio_permiso", "fin_permiso", "inicio_estado",
          "fin_estado_exclusivo", "aspecto_afectado", "fecha_ejecutoria", "contraprestacion_total_cop",
          "contraprestacion_pecuniaria_cop", "obligaciones_hacer_cop", "ambito_geografico", "territorios_incluidos",
          "territorios_excluidos"]
PRUEBA = RAIZ / "salidas/prueba_revision_oscar.xlsx"
SALIDA = RAIZ / "salidas/logs/contraste_revision_oscar.csv"


def _cargar(ruta: Path) -> dict[str, list[dict]]:
    import openpyxl
    wb = openpyxl.load_workbook(ruta, read_only=True, data_only=True)
    filas = list(wb["01_Ingreso"].iter_rows(values_only=True))
    wb.close()
    salida: dict[str, list[dict]] = {}
    for f in filas[1:]:
        if f[0] and f[1] in ACTOS:
            salida.setdefault(f[1], []).append(dict(zip(filas[0], f)))
    return salida


def _n(v):
    if isinstance(v, datetime.datetime):
        v = v.date()
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return None if v in (None, "") else str(v).strip()


def _tramos(r):
    return tuple(_n(r.get(c)) for c in ("inferior_1_mhz", "superior_1_mhz", "inferior_2_mhz", "superior_2_mhz"))


def comparar(referencia, generado) -> list[dict]:
    filas = []
    for acto in ACTOS:
        disponibles = list(generado.get(acto, []))
        for r in referencia.get(acto, []):
            g = (next((x for x in disponibles if _tramos(x) == _tramos(r)), None)
                 or next((x for x in disponibles if x["id_registro"] == r["id_registro"]), None))
            if g:
                disponibles.remove(g)
            for c in CAMPOS:
                filas.append({"id_acto": acto, "id_registro_oscar": r["id_registro"], "campo": c,
                              "valor_oscar": _n(r.get(c)), "valor_extractor": _n(g.get(c)) if g else "(sin fila)",
                              "igual": bool(g) and _n(g.get(c)) == _n(r.get(c))})
    return filas


def main() -> None:
    PRUEBA.unlink(missing_ok=True)
    entorno = {**os.environ, "ACTOS_REGENERAR": ",".join(ACTOS), "MATRIZ_COPIA_PATH": str(PRUEBA)}
    subprocess.run([sys.executable, str(RAIZ / "scripts/extraer_lote.py"), str(CARPETA), "--solo-guardados"],
                   cwd=RAIZ, env=entorno, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    sys.path.insert(0, str(RAIZ))
    from src.config import MATRIZ_ENTREGADA_PATH, MATRIZ_PATH
    oscar = _cargar(MATRIZ_PATH)
    antes, ahora = comparar(oscar, _cargar(MATRIZ_ENTREGADA_PATH)), comparar(oscar, _cargar(PRUEBA))
    with SALIDA.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, ["id_acto", "id_registro_oscar", "campo", "valor_oscar", "valor_v4_entregada",
                               "igual_v4_entregada", "valor_extractor_actual", "igual_extractor_actual"], delimiter=";")
        w.writeheader()
        for a, b in zip(antes, ahora):
            w.writerow({"id_acto": a["id_acto"], "id_registro_oscar": a["id_registro_oscar"], "campo": a["campo"],
                        "valor_oscar": a["valor_oscar"], "valor_v4_entregada": a["valor_extractor"],
                        "igual_v4_entregada": "Sí" if a["igual"] else "No", "valor_extractor_actual": b["valor_extractor"],
                        "igual_extractor_actual": "Sí" if b["igual"] else "No"})
    for nombre, filas in (("v4 entregada", antes), ("extractor actual", ahora)):
        ok = sum(f["igual"] for f in filas)
        print(f"{nombre}: {ok}/{len(filas)} campos iguales a la revisión de Oscar ({ok / len(filas):.0%})")
    print(f"Detalle: {SALIDA}")


if __name__ == "__main__":
    main()
