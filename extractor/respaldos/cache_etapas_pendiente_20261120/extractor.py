"""Orquesta la extracción de un PDF: texto (o transcripción) -> IA -> resultado guardado por etapas.

- PDF con texto: se envía el texto con marcas de página.
- PDF escaneado: primero se transcribe página por página (OCR) y esa transcripción se
  guarda. La extracción y la verificación de citas se hacen sobre ella, igual que con un
  PDF de texto.

Cada etapa se guarda en salidas/cache/ con la huella de lo que la determina (src/cache_etapas.py):
lectura y OCR por PDF; candidatos, contexto y extracción de Gemini por acto (con sus soportes).
La respuesta de Gemini se reutiliza solo si el texto enviado, las instrucciones, el esquema,
los parámetros y los modelos son los mismos. La caché anterior (salidas/json/) solo se lee:
sus resultados se migran cuando se puede comprobar que corresponden a las mismas condiciones.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import math
import re
import time
import unicodedata
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Callable

import pymupdf

from src import cache_etapas as ce
from src import preproceso
from src.config import CACHE_DIR, GEMINI_MODELOS, PROMPTS_DIR, REDUCIR_TEXTO
from src.esquema import ExtraccionActo
from src.legibilidad import UMBRAL_LEGIBILIDAD, DocumentoIlegible, legibilidad
from src.llm import ErrorLLM, generar_json, generar_texto
from src.matriz import Matriz, cargar_matriz, separaciones_texto
from src.ocr import (DPI_OCR, INSTRUCCION_OCR, PAGINAS_POR_LOTE_GEMINI, _ordenar_lineas, macos_disponible,
                     motor_ocr, transcribir_gemini, transcribir_macos)
from src.pdf_texto import DocumentoPDF, leer_pdf
from src.preproceso import Reduccion, bloque_datos, datos_deterministicos, reducir
from src.soportes import Soporte


class SinResultadoGuardado(RuntimeError):
    """Modo sin IA: el documento necesita una llamada a Gemini cuyo resultado no está guardado."""


def construir_instrucciones(matriz: Matriz) -> str:
    plantilla = (PROMPTS_DIR / "extraccion_acto.md").read_text(encoding="utf-8")
    guia = "\n".join(f"- **{titulo}:** {texto}" for titulo, texto in matriz.guia)
    diccionario = "\n".join(
        f"- `{d['campo']}` ({d['hoja']}): {d['que_es']}. Regla: {d['reglas_diligenciamiento']}"
        for d in matriz.diccionario
    )
    catalogos = "\n".join(f"- `{campo}`: {' | '.join(valores)}" for campo, valores in matriz.catalogos.items())
    convenciones = (PROMPTS_DIR / "convenciones_matriz.md").read_text(encoding="utf-8").split("\n", 1)[1]
    return (
        plantilla.replace("{{GUIA}}", guia)
        .replace("{{DICCIONARIO}}", diccionario)
        .replace("{{CATALOGOS}}", catalogos)
        .replace("{{SEPARACIONES}}", separaciones_texto(matriz))
        .replace("{{CONVENCIONES}}", convenciones.replace("\n## ", "\n### "))
    )


@lru_cache
def _instrucciones() -> tuple[str, str]:
    texto = construir_instrucciones(cargar_matriz())
    return texto, hashlib.md5(texto.encode()).hexdigest()[:6]


def _nombre_base(doc: DocumentoPDF) -> str:
    # NFC: en macOS la misma ruta puede llegar con los acentos codificados distinto (NFC/NFD)
    return re.sub(r"[^\w\-]+", "_", unicodedata.normalize("NFC", doc.ruta.stem)).strip("_")[:80]


def ruta_cache(doc: DocumentoPDF, solo_version_actual: bool = False) -> Path:
    """Archivo de la caché ANTERIOR (salidas/json/) para este documento. Solo se usa para leer y migrar."""
    sufijo = f"__{doc.md5[:8]}__p{_instrucciones()[1]}.json"
    if CACHE_DIR.exists():
        actual = next(CACHE_DIR.glob(f"*{sufijo}"), None)
        if actual:
            return actual
        anteriores = sorted(CACHE_DIR.glob(f"*__{doc.md5[:8]}__p*.json"), key=lambda p: p.stat().st_mtime)
        if anteriores and not solo_version_actual:
            return anteriores[-1]
    return CACHE_DIR / f"{_nombre_base(doc)}{sufijo}"


def _ruta_ocr(doc: DocumentoPDF) -> Path:
    return CACHE_DIR / "ocr" / f"{_nombre_base(doc)}__{doc.md5[:8]}.json"


# ------------------------------------------------------------------ huellas de código y parámetros

@lru_cache
def _huella_lectura() -> str:
    return ce.huella_codigo(leer_pdf, {"pymupdf": pymupdf.__version__})


@lru_cache
def _huella_ocr(motor: str) -> str:
    macos = ce.huella_codigo(transcribir_macos, _ordenar_lineas, {"motor": "macos", "dpi": DPI_OCR})
    if motor == "macos":
        return macos
    # Gemini; si se niega a transcribir (RECITATION) se usa el OCR de macOS
    return ce.huella_codigo(transcribir_gemini, generar_texto, {"motor": motor, "instruccion": INSTRUCCION_OCR,
                            "paginas_por_lote": PAGINAS_POR_LOTE_GEMINI, "modelos": GEMINI_MODELOS, "respaldo": macos})


@lru_cache
def _huella_esquema() -> str:
    return ce.huella(ExtraccionActo.model_json_schema())


# Condiciones con que se generó la caché anterior (salidas/json/). Se fijaron al crear la caché por
# etapas (20/11/2026): sus respuestas se migran solo si estas condiciones se siguen cumpliendo.
LEGADO = {
    # última modificación de preproceso.py y del armado del texto enviado antes de esta caché
    "desde": "2026-11-19T15:40:09",
    "preproceso": "PENDIENTE",
    "contenido": "PENDIENTE",
    # OCR de macOS: ocr.py no cambia desde el 19/10/2026 13:04:01
    "ocr_desde": "2026-10-19T13:04:01",
    "ocr_macos": "PENDIENTE",
}


# ------------------------------------------------------------------ lectura y OCR (por PDF)

_MEMO: dict[tuple, tuple[str, DocumentoPDF]] = {}  # dentro de una corrida: (ruta, tamaño, fecha) -> (sha, doc)
_SHA: dict[tuple, str] = {}


def _clave_memo(ruta: Path) -> tuple:
    estado = ruta.stat()
    return str(ruta.resolve()), estado.st_size, estado.st_mtime_ns


def _sha256(ruta: Path) -> str:
    clave = _clave_memo(ruta)
    if clave not in _SHA:
        _SHA[clave] = ce.sha256_bytes(ruta.read_bytes())
    return _SHA[clave]


def _meta_pdf(ruta: Path, sha: str) -> dict:
    return {"archivo": unicodedata.normalize("NFC", ruta.name), "ruta": ce.ruta_relativa(ruta), "sha256": sha}


def _lectura(ruta: Path, sha: str, forzar: bool) -> DocumentoPDF:
    dependencias = {"pdf_sha256": sha, "codigo": _huella_lectura()}
    destino = ce.carpeta_pdf(sha) / "lectura.json"
    if not forzar:
        inicio = time.time()
        rec = ce.leer_entrada(destino, "lectura", dependencias)
        if rec.valido:
            ce.METRICAS.evento("lectura", "recuperada", ruta.name, time.time() - inicio)
            return DocumentoPDF(ruta, rec.resultado["md5"], rec.resultado["paginas"])
        if rec.motivo:
            ce.METRICAS.evento("lectura", "invalidada", ruta.name, motivo=rec.motivo)
    inicio = time.time()
    doc = leer_pdf(ruta)
    segundos = time.time() - inicio
    ce.METRICAS.evento("lectura", "ejecutada", ruta.name, segundos)
    ce.guardar_entrada(destino, "lectura", dependencias, {"md5": doc.md5, "paginas": doc.paginas},
                       _meta_pdf(ruta, sha), segundos)
    return doc


def _ocr_legado(doc: DocumentoPDF, motor: str) -> tuple[list[str], dict] | None:
    """Transcripción de la caché anterior, si se puede comprobar que es del mismo PDF y del mismo OCR."""
    if motor != "macos" or _huella_ocr("macos") != LEGADO["ocr_macos"]:
        return None
    carpeta = CACHE_DIR / "ocr"
    if not carpeta.exists():
        return None
    candidatos = sorted(carpeta.glob(f"*__{doc.md5[:8]}.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for ruta in candidatos:
        try:
            datos = json.loads(ruta.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        paginas = datos.get("paginas")
        if (datos.get("motor") != motor or not isinstance(paginas, list) or len(paginas) != doc.n_paginas
                or not all(isinstance(p, str) for p in paginas)
                or datetime.fromtimestamp(ruta.stat().st_mtime) < datetime.fromisoformat(LEGADO["ocr_desde"])):
            continue
        return paginas, {"tipo": "migrado", "desde": f"json/ocr/{ruta.name}",
                         "sha256_archivo_anterior": ce.sha256_bytes(ruta.read_bytes())}
    return None


def transcribir(doc: DocumentoPDF, forzar: bool = False, log: Callable[[str], None] = print,
                sin_ia: bool = False) -> DocumentoPDF:
    """Devuelve el documento con las páginas transcritas (con caché)."""
    sha = _sha256(doc.ruta)
    motor = motor_ocr()
    dependencias = {"pdf_sha256": sha, "motor": motor, "codigo": _huella_ocr(motor)}
    destino = ce.carpeta_pdf(sha) / "ocr.json"
    lotes = math.ceil(doc.n_paginas / PAGINAS_POR_LOTE_GEMINI)
    if not forzar:
        inicio = time.time()
        rec = ce.leer_entrada(destino, "ocr", dependencias)
        if rec.valido:
            ce.METRICAS.evento("ocr", "recuperada", doc.ruta.name, time.time() - inicio,
                               llamadas=lotes if rec.resultado["motor"] == "gemini" else 0)
            return DocumentoPDF(doc.ruta, doc.md5, rec.resultado["paginas"], transcrito=True)
        if rec.motivo:
            ce.METRICAS.evento("ocr", "invalidada", doc.ruta.name, motivo=rec.motivo)
        legado = _ocr_legado(doc, motor)
        if legado:
            paginas, origen = legado
            ce.guardar_entrada(destino, "ocr", dependencias, {"motor": motor, "paginas": paginas},
                               _meta_pdf(doc.ruta, sha), 0.0, origen=origen)
            ce.METRICAS.evento("ocr", "migrada", doc.ruta.name)
            return DocumentoPDF(doc.ruta, doc.md5, paginas, transcrito=True)

    if sin_ia and motor == "gemini":
        raise SinResultadoGuardado("la transcripción con Gemini de este escaneado no está guardada")
    inicio = time.time()
    motor_usado = motor
    if motor == "gemini":
        try:
            paginas = transcribir_gemini(doc.ruta, doc.n_paginas, log=log)
        except ErrorLLM as exc:
            if "RECITATION" not in str(exc) or not macos_disponible():
                raise
            log("  Gemini se negó a transcribir (RECITATION); se usa el OCR de macOS")
            motor_usado, paginas = "macos", transcribir_macos(doc.ruta, log=log)
    else:
        paginas = transcribir_macos(doc.ruta, log=log)
    segundos = time.time() - inicio
    ce.METRICAS.evento("ocr", "ejecutada", doc.ruta.name, segundos, llamadas=lotes if motor == "gemini" else 0)
    ce.guardar_entrada(destino, "ocr", dependencias, {"motor": motor_usado, "paginas": paginas},
                       _meta_pdf(doc.ruta, sha), segundos)
    return DocumentoPDF(doc.ruta, doc.md5, paginas, transcrito=True)


def _leer(ruta: Path, forzar: bool, log: Callable[[str], None], sin_ia: bool = False) -> DocumentoPDF:
    clave = _clave_memo(ruta)
    if not forzar and clave in _MEMO:
        return dataclasses.replace(_MEMO[clave][1], ruta=ruta)
    datos = ruta.read_bytes()
    if not datos:
        leer_pdf(ruta)  # lanza el error de siempre: archivo vacío
    sha = ce.sha256_bytes(datos)
    _SHA[clave] = sha
    previo = ce.INDICE.registrar(ruta, sha)
    if previo:
        ce.METRICAS.evento("lectura", "invalidada", ruta.name,
                           motivo=f"el PDF cambió de contenido (antes {previo[:12]}…, ahora {sha[:12]}…): "
                                  "sus resultados anteriores ya no se usan")
    doc = _lectura(ruta, sha, forzar)
    if doc.escaneado:
        doc = transcribir(doc, forzar=forzar, log=log, sin_ia=sin_ia)
    _MEMO[clave] = (sha, doc)
    return doc


def _unir_soportes(doc: DocumentoPDF, soportes: list[Soporte], forzar: bool, log, sin_ia: bool = False) -> DocumentoPDF:
    """Agrega las páginas de los soportes después de las del acto, con su etiqueta."""
    paginas, etiquetas, huellas, transcrito = list(doc.paginas), [None] * doc.n_paginas, [doc.md5], doc.transcrito
    for s in soportes:
        sd = _leer(s.ruta, forzar, log, sin_ia)
        log(f"  + soporte ({s.tipo}): {s.ruta.name}, {sd.n_paginas} páginas")
        paginas += sd.paginas
        etiquetas += [f"{s.tipo}: {s.ruta.name}, p. {k}" for k in range(1, sd.n_paginas + 1)]
        huellas.append(sd.md5)
        transcrito = transcrito or sd.transcrito
    md5 = hashlib.md5("".join(huellas).encode()).hexdigest()
    return DocumentoPDF(doc.ruta, md5, paginas, transcrito=transcrito, etiquetas=etiquetas)


INSTRUCCION_SOPORTES = (
    "Las páginas marcadas SOPORTE pertenecen al expediente de este mismo acto (constancia de firmeza, "
    "anexo técnico). No son un acto distinto: úsalas para completar los datos del acto (por ejemplo "
    "fecha_ejecutoria desde la constancia, o los rangos de frecuencia del anexo técnico) y cítalas con "
    "su número de página como cualquier otra.\n\n"
)


def defecto_archivo(ruta: str | Path) -> str | None:
    """Archivo vacío, truncado o que no abre: no se puede leer, hay que pedirlo de nuevo."""
    ruta = Path(ruta)
    tam = ruta.stat().st_size
    if tam == 0:
        return "Archivo vacío (0 bytes) en la fuente. Solicitar el documento de nuevo; no se envió a la IA."
    try:
        with pymupdf.open(ruta) as d:
            paginas = d.page_count
    except Exception as exc:
        return f"El PDF no abre ({type(exc).__name__}). Solicitar el documento de nuevo; no se envió a la IA."
    if paginas == 0:
        cortado = f" Pesa exactamente {tam // 1048576} MiB: probable descarga cortada." if tam % 1048576 == 0 else ""
        return f"PDF dañado: no tiene páginas legibles.{cortado} Solicitar el documento de nuevo; no se envió a la IA."
    return None


def motivo_bloqueo(ruta: str | Path, sin_ia: bool = False) -> str | None:
    """Razón por la que el documento no se procesa (archivo dañado o escaneo ilegible), o None. No gasta cuota."""
    defecto = defecto_archivo(ruta)
    if defecto:
        return defecto
    doc = _leer(Path(ruta), False, lambda _: None, sin_ia)
    if doc.transcrito:
        nivel = legibilidad(doc.paginas)
        if nivel < UMBRAL_LEGIBILIDAD:
            return (f"Escaneo ilegible: solo {nivel:.0%} de las palabras transcritas son reconocibles "
                    f"(umbral {UMBRAL_LEGIBILIDAD:.0%}). Requiere un mejor escaneo o captura manual; no se envió a la IA.")
    return None


# ------------------------------------------------------------------ etapas de la unidad (acto + soportes)

def _componer_contenido(doc: DocumentoPDF, soportes: list[Soporte] | None, reduccion: Reduccion | None,
                        previos: str) -> str:
    """Texto exacto que se envía a Gemini junto con las instrucciones."""
    origen = "transcripción de PDF escaneado" if doc.transcrito else "texto"
    texto = reduccion.texto if reduccion else doc.texto_marcado()
    aviso_reduccion = ("Algunas páginas van como EXTRACTO LITERAL (solo oraciones con datos clave) u OMITIDAS; "
                       "la numeración de páginas es la del PDF original. Si un dato necesario parece estar en una "
                       "página omitida, indícalo en `dudas`.\n\n") if reduccion and reduccion.paginas_omitidas else ""
    return (f"Archivo: {doc.ruta.name}\nPáginas: {doc.n_paginas}\nOrigen del texto: {origen}\n\n"
            f"{INSTRUCCION_SOPORTES if soportes else ''}{aviso_reduccion}{previos}{texto}")


@dataclasses.dataclass
class _Unidad:
    doc: DocumentoPDF
    soportes: list[Soporte]
    carpeta: Path
    meta: dict
    texto: str  # huella del texto (páginas, etiquetas de soportes, transcrito)
    reduccion: dict | None  # resumen de la reducción, igual al que guardaba la caché anterior
    contenido: str | None
    contenido_sha: str
    contexto: str  # huella del resultado de la etapa contexto


_MEMO_UNIDAD: dict[str, _Unidad] = {}


def _resumen_reduccion(red: dict) -> dict:
    return {"proporcion": round(red["proporcion"], 3), "completas": red["paginas_completas"],
            "extracto": red["paginas_extracto"], "omitidas": red["paginas_omitidas"]}


def _candidatos(doc: DocumentoPDF, carpeta: Path, meta: dict, texto: str, forzar: bool):
    """(datos detectados por reglas, resumen de la reducción, Reduccion o None si se recuperó, huella)."""
    dependencias = {"texto": texto, "codigo": ce.huella_codigo(preproceso)}
    destino = carpeta / "candidatos.json"
    if not forzar:
        inicio = time.time()
        rec = ce.leer_entrada(destino, "candidatos", dependencias)
        if rec.valido:
            ce.METRICAS.evento("candidatos", "recuperada", meta["archivo"], time.time() - inicio)
            return rec.resultado["datos"], rec.resultado["reduccion"], None, rec.huella_resultado
        if rec.motivo:
            ce.METRICAS.evento("candidatos", "invalidada", meta["archivo"], motivo=rec.motivo)
    inicio = time.time()
    reduccion = reducir(doc)
    datos = datos_deterministicos(doc)
    segundos = time.time() - inicio
    resumen = {"paginas_completas": reduccion.paginas_completas, "paginas_extracto": reduccion.paginas_extracto,
               "paginas_omitidas": reduccion.paginas_omitidas, "caracteres_original": reduccion.caracteres_original,
               "caracteres": reduccion.caracteres, "proporcion": reduccion.proporcion}
    ce.METRICAS.evento("candidatos", "ejecutada", meta["archivo"], segundos)
    resultado = {"datos": datos, "reduccion": resumen}
    huella = ce.guardar_entrada(destino, "candidatos", dependencias, resultado, meta, segundos) or ce.huella(resultado)
    return datos, resumen, reduccion, huella


def _preparar_unidad(ruta: Path, soportes: list[Soporte] | None, forzar: bool, log: Callable[[str], None],
                     sin_ia: bool = False) -> _Unidad:
    """Lectura (con soportes), candidatos y contexto. Todo local: no llama a Gemini."""
    soportes = soportes or []
    doc = _leer(ruta, forzar, log, sin_ia)
    if soportes:
        doc = _unir_soportes(doc, soportes, forzar, log, sin_ia)
    sha_acto = _sha256(ruta)
    shas = [(_sha256(s.ruta), s.tipo) for s in soportes]
    unidad = ce.id_unidad(sha_acto, shas)
    if not forzar and unidad in _MEMO_UNIDAD:
        previa = _MEMO_UNIDAD[unidad]
        if previa.doc.ruta.name == doc.ruta.name:
            return dataclasses.replace(previa, doc=doc, soportes=soportes)
    carpeta = ce.carpeta_unidad(unidad)
    meta = {**_meta_pdf(ruta, sha_acto), "unidad": unidad,
            "soportes": [{"archivo": s.ruta.name, "tipo": s.tipo, "sha256": h} for s, (h, _) in zip(soportes, shas)]}
    texto = ce.huella({"paginas": doc.paginas, "etiquetas": doc.etiquetas, "transcrito": doc.transcrito})

    reduccion_resumen, reduccion, datos, base = None, None, None, texto
    if REDUCIR_TEXTO:
        datos, red, reduccion, base = _candidatos(doc, carpeta, meta, texto, forzar)
        reduccion_resumen = _resumen_reduccion(red)

    dependencias = {"candidatos": base, "archivo": doc.ruta.name, "paginas": doc.n_paginas,
                    "transcrito": doc.transcrito, "soportes": bool(soportes), "reducir_texto": REDUCIR_TEXTO,
                    "codigo": ce.huella_codigo(_componer_contenido, INSTRUCCION_SOPORTES)}
    destino = carpeta / "contexto.json"
    contenido = None
    rec = ce.leer_entrada(destino, "contexto", dependencias) if not forzar else ce.Recuperado()
    if rec.valido:
        ce.METRICAS.evento("contexto", "recuperada", meta["archivo"])
        contenido, huella = rec.resultado["contenido"], rec.huella_resultado
    else:
        if rec.motivo:
            ce.METRICAS.evento("contexto", "invalidada", meta["archivo"], motivo=rec.motivo)
        inicio = time.time()
        if REDUCIR_TEXTO and reduccion is None:  # candidatos recuperados: el texto reducido se vuelve a armar
            reduccion = reducir(doc)
        previos = bloque_datos(datos) if REDUCIR_TEXTO else ""
        contenido = _componer_contenido(doc, soportes, reduccion if REDUCIR_TEXTO else None, previos)
        segundos = time.time() - inicio
        ce.METRICAS.evento("contexto", "ejecutada", meta["archivo"], segundos)
        resultado = {"contenido": contenido, "contenido_sha256": ce.sha256_bytes(contenido.encode("utf-8"))}
        huella = ce.guardar_entrada(destino, "contexto", dependencias, resultado, meta, segundos) or ce.huella(resultado)
    unidad_lista = _Unidad(doc, soportes, carpeta, meta, texto, reduccion_resumen, contenido,
                           ce.sha256_bytes(contenido.encode("utf-8")), huella)
    _MEMO_UNIDAD[unidad] = unidad_lista
    return unidad_lista


def _dependencias_extraccion(u: _Unidad) -> dict:
    instrucciones, _ = _instrucciones()
    return {"contexto": u.contenido_sha, "instrucciones": ce.guardar_instrucciones(instrucciones),
            "esquema": _huella_esquema(), "parametros": ce.huella_codigo(generar_json), "modelos": list(GEMINI_MODELOS)}


def _extraccion_legada(u: _Unidad) -> tuple[dict | None, dict | str]:
    """Respuesta de la caché anterior si se puede comprobar que se obtuvo en las mismas condiciones."""
    doc = u.doc
    if not CACHE_DIR.exists():
        return None, "sin resultado en la caché anterior"
    candidatos = sorted(CACHE_DIR.glob(f"*__{doc.md5[:8]}__p*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not candidatos:
        return None, "sin resultado en la caché anterior"
    _, version = _instrucciones()
    reglas_iguales = (ce.huella_codigo(preproceso) == LEGADO["preproceso"]
                      and ce.huella_codigo(_componer_contenido, INSTRUCCION_SOPORTES) == LEGADO["contenido"])
    soportes = [{"archivo": unicodedata.normalize("NFC", s.ruta.name), "tipo": s.tipo} for s in u.soportes]
    razones = []
    for ruta in candidatos:
        try:
            d = json.loads(ruta.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            razones.append(f"{ruta.name}: ilegible")
            continue
        problemas = []
        if d.get("md5") != doc.md5:
            problemas.append("otro contenido")
        if d.get("version_instrucciones") != version:
            problemas.append(f"instrucciones anteriores (p{d.get('version_instrucciones')})")
        if unicodedata.normalize("NFC", d.get("nombre_archivo") or "") != unicodedata.normalize("NFC", doc.ruta.name):
            problemas.append("otro nombre de archivo")
        if [{"archivo": unicodedata.normalize("NFC", s.get("archivo", "")), "tipo": s.get("tipo")}
                for s in d.get("soportes") or []] != soportes:
            problemas.append("otros soportes")
        if d.get("paginas") != doc.n_paginas or d.get("escaneado") != doc.escaneado:
            problemas.append("otra lectura del PDF")
        if d.get("reduccion") != u.reduccion:
            problemas.append("otro texto reducido")
        if (d.get("procesado") or "") < LEGADO["desde"]:
            problemas.append("generada antes del último cambio del texto enviado (19/11/2026 15:40)")
        if not reglas_iguales:
            problemas.append("las reglas que arman el texto enviado cambiaron")
        if (d.get("llm") or {}).get("modelo") not in GEMINI_MODELOS:
            problemas.append("modelo fuera de la lista actual")
        try:
            ExtraccionActo.model_validate(d.get("extraccion"))
        except Exception:
            problemas.append("no cumple el esquema actual")
        if not problemas:
            return d, {"tipo": "migrado", "desde": f"json/{ruta.name}",
                       "sha256_archivo_anterior": ce.sha256_bytes(ruta.read_bytes())}
        razones.append(f"{ruta.name}: {', '.join(problemas)}")
    return None, "; ".join(razones)


def _anterior(u: _Unidad, destino: Path) -> tuple[dict | None, str | None]:
    """Respuesta guardada con otras condiciones (la más reciente): para informar y para --reusar-extraccion-anterior."""
    entradas = []
    for ruta in u.carpeta.glob("extraccion__*.json"):
        if ruta == destino:
            continue
        entrada, problema = ce.leer_entrada_cruda(ruta)
        if entrada and not problema:
            entradas.append(entrada)
    if not entradas:
        return None, None
    entrada = max(entradas, key=lambda e: e.get("generado", ""))
    cambios = ce.cambios_dependencias(entrada.get("dependencias") or {}, _dependencias_extraccion(u))
    return ce.desde_json(entrada["resultado"]), "cambió: " + ", ".join(cambios)


def _buscar_extraccion(u: _Unidad, reusar_anterior: bool, registrar: bool):
    """(resultado o None, acción, motivo, huella). No llama a Gemini."""
    dependencias = _dependencias_extraccion(u)
    destino = u.carpeta / f"extraccion__{ce.huella(dependencias)[:16]}.json"
    inicio = time.time()
    rec = ce.leer_entrada(destino, "extraccion", dependencias)
    if rec.valido:
        return rec.resultado, "recuperada", None, rec.huella_resultado, time.time() - inicio
    anterior, motivo = _anterior(u, destino)
    motivo = rec.motivo or motivo
    legado, origen = _extraccion_legada(u)
    if legado is not None:
        huella = None
        if registrar:
            huella = ce.guardar_entrada(destino, "extraccion", dependencias, legado, u.meta, 0.0, origen=origen)
        return legado, "migrada", motivo, huella or ce.huella(legado), 0.0
    if not motivo:
        motivo = (f"caché anterior no verificable: {origen}" if origen != "sin resultado en la caché anterior"
                  else "sin extracción guardada")
    if reusar_anterior:
        if anterior is None:  # como hacía la caché anterior: la respuesta más reciente del mismo contenido
            previas = sorted(CACHE_DIR.glob(f"*__{u.doc.md5[:8]}__p*.json"), key=lambda p: p.stat().st_mtime) \
                if CACHE_DIR.exists() else []
            for ruta in reversed(previas):
                try:
                    d = json.loads(ruta.read_text(encoding="utf-8"))
                except (json.JSONDecodeError, OSError):
                    continue
                if d.get("md5") == u.doc.md5:
                    anterior = d
                    break
        if anterior is not None:
            return anterior, "reutilizada_anterior", motivo, ce.huella(anterior), 0.0
    return None, None, motivo, None, 0.0


def _tokens(meta: dict | None) -> int:
    meta = meta or {}
    return sum(meta.get(k) or 0 for k in ("tokens_entrada", "tokens_salida", "tokens_razonamiento"))


def extraccion_disponible(ruta: str | Path, soportes: list[Soporte] | None = None, reusar_anterior: bool = False,
                          sin_ia: bool = False) -> tuple[bool, str | None]:
    """¿Se puede reconstruir el documento sin llamar a Gemini? (disponible, motivo si no). No gasta cuota."""
    try:
        u = _preparar_unidad(Path(ruta), soportes, False, lambda _: None, sin_ia)
    except SinResultadoGuardado as exc:
        return False, str(exc)
    resultado, _, motivo, _, _ = _buscar_extraccion(u, reusar_anterior, registrar=False)
    return resultado is not None, motivo


def hay_resultado_guardado(ruta: str | Path, soportes: list[Soporte] | None = None) -> bool:
    """True si el documento (con sus soportes) tiene una respuesta de la IA válida guardada: no gasta cuota."""
    return extraccion_disponible(ruta, soportes)[0]


def extraer_documento(ruta: str | Path, forzar: bool = False, log: Callable[[str], None] = print,
                      soportes: list[Soporte] | None = None, sin_ia: bool = False,
                      reusar_anterior: bool = False) -> dict:
    doc = _leer(Path(ruta), forzar, log, sin_ia)
    motivo = motivo_bloqueo(ruta, sin_ia) if doc.transcrito else None
    if motivo:
        raise DocumentoIlegible(motivo)
    u = _preparar_unidad(Path(ruta), soportes, forzar, log, sin_ia)
    doc = u.doc

    if not forzar:
        resultado, accion, motivo, huella, segundos = _buscar_extraccion(u, reusar_anterior, registrar=True)
        if resultado is not None:
            if accion == "recuperada":
                log(f"  (usando resultado guardado: {u.carpeta.name[:12]}…/extraccion)")
            elif accion == "migrada":
                log("  (usando resultado de la caché anterior, verificado y migrado)")
            else:
                log(f"  (usando un resultado guardado con condiciones distintas, por --reusar-extraccion-anterior: {motivo})")
            if motivo and accion != "recuperada":
                ce.METRICAS.evento("extraccion", "invalidada", doc.ruta.name, motivo=motivo)
            ce.METRICAS.evento("extraccion", accion, doc.ruta.name, segundos, tokens=_tokens(resultado.get("llm")),
                               llamadas=1)
            return {**resultado, "_doc": doc, "_cache": _info_cache(u, huella)}
        ce.METRICAS.evento("extraccion", "invalidada" if motivo != "sin extracción guardada" else "sin_resultado",
                           doc.ruta.name, motivo=motivo)
        if sin_ia:
            raise SinResultadoGuardado(motivo)
    elif sin_ia:
        raise SinResultadoGuardado("se pidió volver a extraer")

    instrucciones, huella_instr = _instrucciones()
    dependencias = _dependencias_extraccion(u)
    origen = "transcripción de PDF escaneado" if doc.transcrito else "texto"
    if u.reduccion and (u.reduccion["omitidas"] or u.reduccion["extracto"]):
        log(f"  texto reducido al {u.reduccion['proporcion']:.0%}: {len(u.reduccion['completas'])} páginas completas, "
            f"{len(u.reduccion['extracto'])} en extracto, {len(u.reduccion['omitidas'])} omitidas")

    log(f"  enviando a Gemini ({origen}, {doc.n_paginas} páginas)…")
    inicio = time.time()
    try:
        extraccion, meta = generar_json([u.contenido], instrucciones, ExtraccionActo, log=log)
    except Exception as exc:
        ce.METRICAS.evento("extraccion", "error", doc.ruta.name, time.time() - inicio,
                           motivo=f"{type(exc).__name__}: {exc}"[:300])
        raise
    segundos = time.time() - inicio
    log(f"  respuesta de {meta['modelo']} en {meta['segundos']} s")

    resultado = {
        "archivo": str(doc.ruta),
        "nombre_archivo": doc.ruta.name,
        "md5": doc.md5,
        "paginas": doc.n_paginas,
        "escaneado": doc.escaneado,
        "procesado": datetime.now().isoformat(timespec="seconds"),
        "version_instrucciones": huella_instr,
        "soportes": [{"archivo": s.ruta.name, "tipo": s.tipo} for s in soportes or []],
        "etiquetas_paginas": doc.etiquetas,
        "llm": meta,
        "reduccion": u.reduccion,
        "extraccion": extraccion.model_dump(),
    }
    destino = u.carpeta / f"extraccion__{ce.huella(dependencias)[:16]}.json"
    huella = ce.guardar_entrada(destino, "extraccion", dependencias, resultado, u.meta, segundos)
    ce.METRICAS.evento("extraccion", "ejecutada", doc.ruta.name, segundos, tokens=_tokens(meta), llamadas=1)
    return {**resultado, "_doc": doc, "_cache": _info_cache(u, huella or ce.huella(resultado))}


def _info_cache(u: _Unidad, huella_extraccion: str) -> dict:
    """Lo que necesitan las etapas siguientes (verificación y registros) para su huella."""
    return {"carpeta": str(u.carpeta), "documento": u.meta, "texto": u.texto, "extraccion": huella_extraccion}
