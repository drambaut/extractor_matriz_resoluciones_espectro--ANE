"""Cliente de Gemini con reintentos y modelos de respaldo (salida JSON o texto)."""
from __future__ import annotations

import re
import time
from typing import Callable

import httpx
from google import genai
from google.genai import errors, types
from pydantic import BaseModel

from src.config import GEMINI_API_KEY, GEMINI_MODELOS, LLM_PROVEEDOR, OLLAMA_CTX, OLLAMA_MODELO, OLLAMA_URL

CODIGOS_TEMPORALES = {429, 500, 502, 503, 504}


ESPERA_MAXIMA_POR_MINUTO = 90  # s; si Google pide esperar más, es el límite diario
MENSAJE_SIN_CUOTA = "Cuota diaria de Gemini agotada en todos los modelos"


class ErrorLLM(RuntimeError):
    pass


def _segundos_reintento(texto: str) -> float | None:
    """Segundos que Google pide esperar ('retry in 12h57m3.7s' o "retryDelay': '37s'")."""
    m = re.search(r"retryDelay'?:\s*'?([\d.]+)s", texto)
    if m:
        return float(m.group(1))
    m = re.search(r"retry in ((?:\d+h)?(?:\d+m)?(?:[\d.]+s)?)", texto)
    if not m or not m.group(1):
        return None
    partes = {unidad: numero for numero, unidad in re.findall(r"([\d.]+)([hms])", m.group(1))}
    return float(partes.get("h", 0)) * 3600 + float(partes.get("m", 0)) * 60 + float(partes.get("s", 0))


def _cliente() -> genai.Client:
    if not GEMINI_API_KEY:
        raise ErrorLLM("No se encontró GEMINI_API_KEY. Configúrala en extractor/.env")
    # Sin tiempo máximo una llamada colgada detiene el lote por horas; 15 min cubre las respuestas lentas (~8 min).
    return genai.Client(api_key=GEMINI_API_KEY, http_options=types.HttpOptions(timeout=TIEMPO_MAXIMO_MS))


TIEMPO_MAXIMO_MS = 4 * 60 * 1000  # 24/11: con Google saturado las llamadas quedaban colgadas 15 min; las normales tardan < 90 s
_AGOTADOS_HOY: set[str] = set()  # modelos con la cuota diaria agotada en esta ejecución: no se vuelven a probar


def _llamar(
    contenido: list,
    config: types.GenerateContentConfig,
    modelos: list[str] | None,
    intentos_por_modelo: int,
    log: Callable[[str], None],
):
    """Prueba los modelos en orden; devuelve (respuesta, metadatos)."""
    cliente = _cliente()
    errores, cuota_diaria = [], []
    lista = modelos or GEMINI_MODELOS
    for modelo in lista:
        if modelo in _AGOTADOS_HOY:
            cuota_diaria.append("?")
            continue
        espera, esperas_por_minuto, intento = 10, 0, 0
        while intento < intentos_por_modelo:
            intento += 1
            inicio = time.time()
            try:
                resp = cliente.models.generate_content(model=modelo, contents=contenido, config=config)
            except errors.APIError as exc:
                codigo = getattr(exc, "code", None)
                errores.append(f"{modelo}: {codigo}")
                if codigo == 429:
                    segundos = _segundos_reintento(str(exc))
                    if segundos is not None and segundos <= ESPERA_MAXIMA_POR_MINUTO and esperas_por_minuto < 3:
                        # límite por minuto: se libera en segundos, se espera y se reintenta el mismo modelo
                        esperas_por_minuto += 1
                        intento -= 1
                        log(f"  {modelo}: límite por minuto, espero {segundos:.0f}s y reintento")
                        time.sleep(segundos + 2)
                        continue
                    if segundos is not None and segundos > ESPERA_MAXIMA_POR_MINUTO or re.search(r"per ?day", str(exc), re.I):
                        horas = f"{segundos / 3600:.1f} h" if segundos else "?"
                        cuota_diaria.append(horas)
                        _AGOTADOS_HOY.add(modelo)
                        siguiente = "se prueba otro modelo" if len(lista) > 1 else "no se usa modelo de respaldo"
                        log(f"  {modelo}: cuota diaria agotada (se restablece en ~{horas}); {siguiente}")
                        log(f"    detalle de la cuota: {re.sub(chr(10), ' ', str(exc))[:400]}")
                        break
                if codigo in CODIGOS_TEMPORALES and intento < intentos_por_modelo:
                    log(f"  {modelo}: error {codigo} (intento {intento}/{intentos_por_modelo}), reintento en {espera}s")
                    time.sleep(espera)
                    espera = min(espera * 2, 90)
                    continue
                if codigo in CODIGOS_TEMPORALES or codigo == 404:
                    log(f"  {modelo}: no disponible ({codigo}), se prueba otro modelo")
                    break
                raise ErrorLLM(f"Gemini rechazó la solicitud ({modelo}): {exc}") from exc
            except (httpx.TransportError, ConnectionError) as exc:  # red caída, DNS, timeout
                errores.append(f"{modelo}: red")
                if intento < intentos_por_modelo:
                    log(f"  error de conexión ({type(exc).__name__}), reintento en {espera}s")
                    time.sleep(espera)
                    espera = min(espera * 2, 90)
                    continue
                raise ErrorLLM(f"Sin conexión con Gemini: {exc}") from exc

            candidato = resp.candidates[0] if resp.candidates else None
            fin = str(getattr(candidato, "finish_reason", ""))
            if "MAX_TOKENS" in fin:
                raise ErrorLLM(f"La respuesta de {modelo} se cortó por longitud (MAX_TOKENS).")
            uso = resp.usage_metadata
            meta = {
                "modelo": modelo,
                "segundos": round(time.time() - inicio, 1),
                "tokens_entrada": getattr(uso, "prompt_token_count", None),
                "tokens_salida": getattr(uso, "candidates_token_count", None),
                "tokens_razonamiento": getattr(uso, "thoughts_token_count", None),
                "finish_reason": fin,
            }
            return resp, meta
    if len(cuota_diaria) == len(lista):
        raise ErrorLLM(
            f"{MENSAJE_SIN_CUOTA} (nivel gratuito). Se restablece en ~{cuota_diaria[0]}. "
            "Para procesar el volumen del proyecto hay que activar la facturación en el proyecto de Google de la clave."
        )
    raise ErrorLLM("Ningún modelo respondió: " + "; ".join(errores))


def _generar_json_local(contenido: list, instrucciones: str, esquema: type[BaseModel],
                        log: Callable[[str], None]) -> tuple[BaseModel, dict]:
    """Misma tarea con el modelo local (Ollama): salida forzada al esquema JSON, temperatura 0, sin cuota."""
    texto = "\n".join(str(c) for c in contenido)
    # ~3,5 caracteres por token en español; Ollama recorta en silencio lo que no cabe, así que se avisa antes
    estimado = (len(instrucciones) + len(texto)) / 3.5
    if estimado > OLLAMA_CTX * 0.92:
        raise ErrorLLM(f"Documento demasiado largo para el modelo local (~{estimado:,.0f} tokens; caben {OLLAMA_CTX:,}). "
                       "Queda para Gemini.")
    cuerpo = {"model": OLLAMA_MODELO, "stream": False, "think": False, "keep_alive": "30m",
              "messages": [{"role": "system", "content": instrucciones}, {"role": "user", "content": texto}],
              "format": esquema.model_json_schema(),
              "options": {"num_ctx": OLLAMA_CTX, "temperature": 0, "num_predict": 12000}}
    inicio, espera = time.time(), 15
    for intento in range(1, 5):
        try:
            r = httpx.post(f"{OLLAMA_URL}/api/chat", json=cuerpo, timeout=httpx.Timeout(3600, connect=30))
            r.raise_for_status()
            break
        except (httpx.TransportError, httpx.HTTPStatusError) as exc:
            if intento == 4:
                raise ErrorLLM(f"El modelo local no respondió: {exc}") from exc
            log(f"  modelo local: {type(exc).__name__}, reintento en {espera}s")
            time.sleep(espera)
            espera *= 2
    datos = r.json()
    meta = {"modelo": f"local:{OLLAMA_MODELO}", "segundos": round(time.time() - inicio, 1),
            "tokens_entrada": datos.get("prompt_eval_count"), "tokens_salida": datos.get("eval_count"),
            "tokens_razonamiento": 0, "finish_reason": datos.get("done_reason")}
    if datos.get("done_reason") == "length":
        raise ErrorLLM("La respuesta del modelo local se cortó por longitud.")
    contenido_json = (datos.get("message") or {}).get("content") or ""
    if not contenido_json.strip():
        raise ErrorLLM("El modelo local devolvió una respuesta vacía.")
    return esquema.model_validate_json(contenido_json), meta


def generar_json(
    contenido: list,
    instrucciones: str,
    esquema: type[BaseModel],
    modelos: list[str] | None = None,
    intentos_por_modelo: int | None = None,
    log: Callable[[str], None] = print,
) -> tuple[BaseModel, dict]:
    """Devuelve (objeto validado con el esquema, metadatos de la llamada)."""
    if LLM_PROVEEDOR == "local":
        return _generar_json_local(contenido, instrucciones, esquema, log)
    if intentos_por_modelo is None:
        # con un solo modelo no hay respaldo: ante saturación (503) se insiste más, con espera creciente
        # 24/11/2026: Gemini saturado (503) durante horas; con 2 intentos por modelo se perdían documentos.
        # 4 intentos con espera creciente (10, 20, 40 s) por modelo: unos 5 min de paciencia antes de dejarlo
        # para la siguiente ronda. Un 503 no gasta cuota.
        intentos_por_modelo = 5 if len(modelos or GEMINI_MODELOS) == 1 else 4
    config = types.GenerateContentConfig(
        system_instruction=instrucciones,
        response_mime_type="application/json",
        response_schema=esquema,
        max_output_tokens=32768,
    )
    resp, meta = _llamar(contenido, config, modelos, intentos_por_modelo, log)
    resultado = resp.parsed if isinstance(resp.parsed, esquema) else None
    if resultado is None:
        if not resp.text:
            raise ErrorLLM(f"{meta['modelo']} devolvió una respuesta vacía (finish_reason={meta['finish_reason']}).")
        resultado = esquema.model_validate_json(resp.text)
    return resultado, meta


def generar_texto(
    contenido: list,
    modelos: list[str] | None = None,
    intentos_por_modelo: int = 2,
    log: Callable[[str], None] = print,
) -> tuple[str, dict]:
    config = types.GenerateContentConfig(max_output_tokens=32768)
    resp, meta = _llamar(contenido, config, modelos, intentos_por_modelo, log)
    if not resp.text:
        raise ErrorLLM(f"{meta['modelo']} devolvió una respuesta vacía (finish_reason={meta['finish_reason']}).")
    return resp.text, meta
