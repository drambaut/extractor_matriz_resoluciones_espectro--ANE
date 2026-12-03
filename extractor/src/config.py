"""Rutas y parámetros del extractor ED08 (se leen de .env cuando existen)."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parents[1]
load_dotenv(RAIZ / ".env")

PROYECTO = RAIZ.parent
# Matriz base: la versión revisada por Oscar (v4 revisada, 23/11/2026). Solo se lee.
MATRIZ_PATH = Path(os.getenv("MATRIZ_PATH", PROYECTO / "matrices_base" / "MatrizCampos_ED08_v4_compartida_26nov.xlsx"))  # 26/11: versión compartida de Oscar con 02, 04 y 05
# Versiones anteriores, solo para decidir qué filas de la base están protegidas:
# - todo lo que venía en la v3 (consolidada por Oscar el 19/11);
# - todo acto que Oscar corrigió en la revisión (sus filas difieren de la v4 que se le entregó).
# Las filas de la herramienta que Oscar no tocó se regeneran con las reglas nuevas.
MATRIZ_V3_PATH = Path(os.getenv("MATRIZ_V3_PATH", PROYECTO / "matrices_base" / "MatrizCampos_ED08_v3.xlsx"))
MATRIZ_ENTREGADA_PATH = Path(os.getenv("MATRIZ_ENTREGADA_PATH", PROYECTO / "matrices_base" / "MatrizCampos_ED08_v4.xlsx"))
# Actos que se regeneran aunque estén protegidos (solo para la prueba contra la revisión de Oscar).
ACTOS_REGENERAR = {a.strip() for a in os.getenv("ACTOS_REGENERAR", "").split(",") if a.strip()}
DATOS_DIR = Path(os.getenv("DATOS_DIR", PROYECTO / "Datos"))
SALIDAS_DIR = Path(os.getenv("SALIDAS_DIR", RAIZ / "salidas"))
CACHE_DIR = SALIDAS_DIR / "json"
# Modelo local (Ollama) como alternativa a Gemini: LLM_PROVEEDOR=local. Sus respuestas se guardan aparte
# (json_local) y nunca reemplazan las de Gemini: al reconstruir la matriz se prefiere la de Gemini si existe.
LLM_PROVEEDOR = os.getenv("LLM_PROVEEDOR", "gemini").strip().lower()
CACHE_DIR_LOCAL = SALIDAS_DIR / "json_local"
PREFERIR_LOCAL = os.getenv("PREFERIR_LOCAL", "0") == "1"  # solo para medir el modelo local contra la revisión
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_MODELO = os.getenv("OLLAMA_MODELO", "qwen3:8b")
OLLAMA_CTX = int(os.getenv("OLLAMA_CTX", "32768"))
LOGS_DIR = SALIDAS_DIR / "logs"
# Copia de trabajo donde escribe la herramienta. Las filas que ya trae la base quedan
# protegidas: nunca se vacían ni se reemplazan (ver escritor_matriz.py).
MATRIZ_COPIA_PATH = Path(os.getenv("MATRIZ_COPIA_PATH", PROYECTO / "entrega" / "MatrizCampos_ED08_v5.xlsx"))
PROMPTS_DIR = RAIZ / "prompts"
# Paso determinístico antes de la IA: datos detectados por reglas + texto reducido (src/preproceso.py).
REDUCIR_TEXTO = os.getenv("REDUCIR_TEXTO", "1") == "1"
# Pistas de las reglas de Python antes de Gemini ("DATOS DETECTADOS POR REGLAS"). Apagadas desde el 23/11/2026:
# Gemini vuelve a extraer esos datos con su cita, y la regla del encabezado se equivocó en 59 de 62 discrepancias
# (tomaba actos citados). Pesan ~1 % de la entrada. Se encienden con ENVIAR_PISTAS_REGLAS=1.
ENVIAR_PISTAS_REGLAS = os.getenv("ENVIAR_PISTAS_REGLAS", "0") == "1"

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY_E2E") or os.getenv("GEMINI_API_KEY")
GEMINI_MODELOS = [
    m.strip()
    for m in os.getenv(
        "GEMINI_MODELOS_E2E",
        os.getenv("GEMINI_MODELOS", "gemini-3-flash-preview,gemini-3.8-flash,gemini-3.7-flash,gemini-3.5-flash"),
    ).split(",")
    if m.strip()
]
