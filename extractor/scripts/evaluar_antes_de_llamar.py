"""Mide las revisiones previas a la llamada (src/antes_de_llamar.py) contra lo que Gemini ya respondió.

No llama a Gemini ni escribe en la matriz: usa las respuestas guardadas en salidas/json/ y el OCR guardado.

Mide:
1. Resolución general: la regla frente a `acto_general_subasta` de Gemini (aciertos, falsas alarmas, omisiones).
2. Encabezado anclado de la p. 1 frente al número y año de Gemini, y frente al nombre del archivo.
3. Cuántas llamadas del historial se habrían evitado y por qué motivo.

Uso: .venv/bin/python -W ignore scripts/evaluar_antes_de_llamar.py
"""
from __future__ import annotations

import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.antes_de_llamar import acto_del_nombre, archivos_v3, encabezado_anclado, es_resolucion_general, plano  # noqa: E402
from src.config import CACHE_DIR, LOGS_DIR  # noqa: E402
from src.extractor import _leer  # noqa: E402


def main() -> None:
    respuestas = sorted(CACHE_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime)
    por_md5: dict[str, dict] = {}
    llamadas = Counter()
    for r in respuestas:
        j = json.loads(r.read_text(encoding="utf-8"))
        if "extraccion" not in j:
            continue
        llamadas[j["md5"]] += 1
        por_md5[j["md5"]] = j  # la más reciente

    filas, gen, enc = [], Counter(), Counter()
    for md5, j in por_md5.items():
        ruta = Path(j["archivo"])
        if not ruta.exists():
            continue
        try:
            doc = _leer(ruta, False, lambda _: None)
        except Exception:
            continue
        e = j["extraccion"]
        g_general = bool(e.get("acto_general_subasta"))
        regla_general = es_resolucion_general(ruta, doc.paginas)
        gen[(bool(regla_general), g_general)] += 1

        num = re.sub(r"\D", "", str((e.get("numero_acto") or {}).get("valor") or "")).lstrip("0")
        anio = str((e.get("fecha_acto") or {}).get("valor") or "")[:4]
        gemini = (num, anio) if num and anio else None
        anclado, nombre = encabezado_anclado(doc.paginas), acto_del_nombre(ruta.name)
        if anclado is None:
            enc["encabezado no visto"] += 1
        elif gemini and anclado == gemini:
            enc["encabezado = Gemini"] += 1
        else:
            enc["encabezado distinto de Gemini"] += 1
        if anclado and nombre and anclado == nombre:
            enc["nombre y encabezado coinciden"] += 1
            enc["... y además = Gemini" if gemini == anclado else "... pero Gemini dice otro"] += 1
        filas.append({"archivo": ruta.name, "carpeta": ruta.parent.name, "gemini_general": g_general,
                      "regla_general": regla_general or "", "gemini_acto": "/".join(gemini) if gemini else "",
                      "encabezado_p1": "/".join(anclado) if anclado else "", "nombre_archivo": "/".join(nombre) if nombre else "",
                      "en_v3": plano(ruta.name) in archivos_v3(), "llamadas": llamadas[md5]})

    salida = LOGS_DIR / "evaluacion_antes_de_llamar.csv"
    with salida.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0]), delimiter=";")
        w.writeheader()
        w.writerows(filas)

    print(f"Documentos con respuesta guardada y PDF disponible: {len(filas)}")
    print("\n1. Resolución general (regla frente a Gemini)")
    print(f"   aciertos: {gen[(True, True)]} · falsas alarmas: {gen[(True, False)]} · omisiones: {gen[(False, True)]} · "
          f"no general en ambos: {gen[(False, False)]}")
    for x in filas:
        if bool(x["regla_general"]) != x["gemini_general"]:
            print(f"   - {'falsa alarma' if x['regla_general'] else 'omisión'}: {x['archivo']}")
    print("\n2. Encabezado anclado de la p. 1")
    for k, v in enc.items():
        print(f"   {k}: {v}")
    print("\n3. Llamadas del historial")
    total = sum(x["llamadas"] for x in filas)
    repetidas = sum(x["llamadas"] - 1 for x in filas)
    generales = sum(x["llamadas"] for x in filas if x["regla_general"])
    v3 = sum(x["llamadas"] for x in filas if x["en_v3"] and not x["regla_general"])
    print(f"   llamadas: {total} · repetidas sobre el mismo PDF (versiones de instrucciones): {repetidas}")
    print(f"   en resoluciones generales que la regla detecta: {generales}")
    print(f"   en actos que ya estaban en la v3 (mismo archivo): {v3}")
    print(f"\nDetalle: {salida}")


if __name__ == "__main__":
    main()
