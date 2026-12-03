"""Rutas y parámetros del extractor ED08 (se leen de .env cuando existen)."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parents[1]
load_dotenv(RAIZ / ".env")

PROYECTO = RAIZ.parent
# Matriz base: la versión consolidada y revisada por el equipo (v3 de Oscar). Solo se lee.
MATRIZ_PATH = Path(os.getenv("MATRIZ_PATH", PROYECTO / "MatrizCampos_ED08_v3.xlsx"))
DATOS_DIR = Path(os.getenv("DATOS_DIR", PROYECTO / "Datos"))
SALIDAS_DIR = Path(os.getenv("SALIDAS_DIR", RAIZ / "salidas"))
CACHE_DIR = SALIDAS_DIR / "json"
LOGS_DIR = SALIDAS_DIR / "logs"
# Copia de trabajo donde escribe la herramienta. Las filas que ya trae la base quedan
# protegidas: nunca se vacían ni se reemplazan (ver escritor_matriz.py).
MATRIZ_COPIA_PATH = Path(os.getenv("MATRIZ_COPIA_PATH", PROYECTO / "MatrizCampos_ED08_v4.xlsx"))
PROMPTS_DIR = RAIZ / "prompts"
# Paso determinístico antes de la IA: datos detectados por reglas + texto reducido (src/preproceso.py).
REDUCIR_TEXTO = os.getenv("REDUCIR_TEXTO", "1") == "1"

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY_E2E") or os.getenv("GEMINI_API_KEY")
GEMINI_MODELOS = [
    m.strip()
    for m in os.getenv(
        "GEMINI_MODELOS_E2E",
        os.getenv("GEMINI_MODELOS", "gemini-3-flash-preview,gemini-3.8-flash,gemini-3.7-flash,gemini-3.5-flash"),
    ).split(",")
    if m.strip()
]
