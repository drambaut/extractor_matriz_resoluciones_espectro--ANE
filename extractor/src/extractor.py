"""Orquesta la extracción de un PDF: texto (o transcripción) -> IA -> JSON en caché.

- PDF con texto: se envía el texto con marcas de página.
- PDF escaneado: primero la IA lo transcribe página por página (OCR) y esa
  transcripción se guarda. La extracción y la verificación de citas se hacen
  sobre ella, igual que con un PDF de texto.

La caché incluye una huella de las instrucciones: si cambian el prompt o los
catálogos/diccionario de la matriz, los documentos se vuelven a extraer.
La verificación no se guarda: se recalcula siempre.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Callable

from src.config import CACHE_DIR, CACHE_DIR_LOCAL, ENVIAR_PISTAS_REGLAS, LLM_PROVEEDOR, PREFERIR_LOCAL, PROMPTS_DIR, REDUCIR_TEXTO
from src.esquema import ExtraccionActo
from src.legibilidad import UMBRAL_LEGIBILIDAD, DocumentoIlegible, legibilidad
from src.llm import ErrorLLM, generar_json
from src.matriz import Matriz, cargar_matriz, separaciones_texto
from src.ocr import macos_disponible, motor_ocr, transcribir_gemini, transcribir_macos
from src.pdf_texto import DocumentoPDF, leer_pdf
from src.preproceso import bloque_datos, datos_deterministicos, reducir
from src.soportes import Soporte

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
    """Archivo del resultado guardado, buscado por la huella del contenido (no por el nombre).

    Prefiere el de la versión actual de las instrucciones; si no existe, reutiliza el de una
    versión anterior (para no gastar cuota cada vez que se ajusta una regla). Para aplicar las
    reglas nuevas a un acto concreto se reprocesa con --rehacer / --forzar.
    """
    sufijo = f"__{doc.md5[:8]}__p{_instrucciones()[1]}.json"
    # Las respuestas del modelo local van en otra carpeta. Al leer se prefiere la de Gemini (salvo PREFERIR_LOCAL,
    # que es solo para medir el modelo local); al escribir, cada proveedor escribe en la suya.
    destino = (CACHE_DIR_LOCAL if LLM_PROVEEDOR == "local" else CACHE_DIR) / f"{_nombre_base(doc)}{sufijo}"
    if solo_version_actual:
        return next(destino.parent.glob(f"*{sufijo}"), destino) if destino.parent.exists() else destino
    # primero el proveedor preferido (en cualquier versión de las instrucciones) y solo después el otro:
    # una respuesta de Gemini de una versión anterior vale más que una del modelo local de la versión actual
    orden = [CACHE_DIR_LOCAL, CACHE_DIR] if PREFERIR_LOCAL else [CACHE_DIR, CACHE_DIR_LOCAL]
    for carpeta in orden:
        if not carpeta.exists():
            continue
        actual = next(carpeta.glob(f"*{sufijo}"), None)
        if actual:
            return actual
        anteriores = sorted(carpeta.glob(f"*__{doc.md5[:8]}__p*.json"), key=lambda p: p.stat().st_mtime)
        if anteriores:
            return anteriores[-1]
    return destino


def _ruta_ocr(doc: DocumentoPDF) -> Path:
    return CACHE_DIR / "ocr" / f"{_nombre_base(doc)}__{doc.md5[:8]}.json"


def transcribir(doc: DocumentoPDF, forzar: bool = False, log: Callable[[str], None] = print) -> DocumentoPDF:
    """Devuelve el documento con las páginas transcritas (con caché)."""
    cache = _ruta_ocr(doc)
    if cache.exists() and not forzar:
        datos = json.loads(cache.read_text(encoding="utf-8"))
        return DocumentoPDF(doc.ruta, doc.md5, datos["paginas"], transcrito=True)

    motor = motor_ocr()
    if motor == "gemini":
        try:
            paginas = transcribir_gemini(doc.ruta, doc.n_paginas, log=log)
        except ErrorLLM as exc:
            if "RECITATION" not in str(exc) or not macos_disponible():
                raise
            log("  Gemini se negó a transcribir (RECITATION); se usa el OCR de macOS")
            motor, paginas = "macos", transcribir_macos(doc.ruta, log=log)
    else:
        paginas = transcribir_macos(doc.ruta, log=log)

    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"archivo": str(doc.ruta), "motor": motor, "paginas": paginas},
                                ensure_ascii=False, indent=1), encoding="utf-8")
    return DocumentoPDF(doc.ruta, doc.md5, paginas, transcrito=True)


def _leer(ruta: Path, forzar: bool, log: Callable[[str], None]) -> DocumentoPDF:
    doc = leer_pdf(ruta)
    return transcribir(doc, forzar=forzar, log=log) if doc.escaneado else doc


def _unir_soportes(doc: DocumentoPDF, soportes: list[Soporte], forzar: bool, log) -> DocumentoPDF:
    """Agrega las páginas de los soportes después de las del acto, con su etiqueta."""
    paginas, etiquetas, huellas, transcrito = list(doc.paginas), [None] * doc.n_paginas, [doc.md5], doc.transcrito
    for s in soportes:
        sd = _leer(s.ruta, forzar, log)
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
        import pymupdf
        with pymupdf.open(ruta) as d:
            paginas = d.page_count
    except Exception as exc:
        return f"El PDF no abre ({type(exc).__name__}). Solicitar el documento de nuevo; no se envió a la IA."
    if paginas == 0:
        cortado = f" Pesa exactamente {tam // 1048576} MiB: probable descarga cortada." if tam % 1048576 == 0 else ""
        return f"PDF dañado: no tiene páginas legibles.{cortado} Solicitar el documento de nuevo; no se envió a la IA."
    return None


def motivo_bloqueo(ruta: str | Path) -> str | None:
    """Razón por la que el documento no se procesa (archivo dañado o escaneo ilegible), o None. No gasta cuota."""
    defecto = defecto_archivo(ruta)
    if defecto:
        return defecto
    doc = _leer(Path(ruta), False, lambda _: None)
    if doc.transcrito:
        nivel = legibilidad(doc.paginas)
        if nivel < UMBRAL_LEGIBILIDAD:
            return (f"Escaneo ilegible: solo {nivel:.0%} de las palabras transcritas son reconocibles "
                    f"(umbral {UMBRAL_LEGIBILIDAD:.0%}). Requiere un mejor escaneo o captura manual; no se envió a la IA.")
    return None


def hay_resultado_guardado(ruta: str | Path, soportes: list[Soporte] | None = None) -> bool:
    """True si el documento (con sus soportes) ya tiene respuesta de la IA guardada: no gasta cuota."""
    doc = _leer(Path(ruta), False, lambda _: None)
    if soportes:
        doc = _unir_soportes(doc, soportes, False, lambda _: None)
    return ruta_cache(doc).exists()


def extraer_documento(ruta: str | Path, forzar: bool = False, log: Callable[[str], None] = print,
                      soportes: list[Soporte] | None = None) -> dict:
    doc = _leer(Path(ruta), forzar, log)
    motivo = motivo_bloqueo(ruta) if doc.transcrito else None
    if motivo:
        raise DocumentoIlegible(motivo)
    if soportes:
        doc = _unir_soportes(doc, soportes, forzar, log)

    cache = ruta_cache(doc)
    if cache.exists() and not forzar:
        version = "" if cache == ruta_cache(doc, solo_version_actual=True) else ", de una versión anterior de las reglas"
        log(f"  (usando resultado guardado{version}: {cache.name})")
        resultado = json.loads(cache.read_text(encoding="utf-8"))
        resultado["_doc"] = doc
        return resultado

    instrucciones, huella = _instrucciones()
    origen = "transcripción de PDF escaneado" if doc.transcrito else "texto"
    texto, reduccion, previos = doc.texto_marcado(), None, ""
    if REDUCIR_TEXTO:
        reduccion = reducir(doc)
        texto = reduccion.texto
        previos = bloque_datos(datos_deterministicos(doc)) if ENVIAR_PISTAS_REGLAS else ""
        if reduccion.paginas_omitidas or reduccion.paginas_extracto:
            log(f"  texto reducido al {reduccion.proporcion:.0%}: {len(reduccion.paginas_completas)} páginas completas, "
                f"{len(reduccion.paginas_extracto)} en extracto, {len(reduccion.paginas_omitidas)} omitidas")
    aviso_reduccion = ("Algunas páginas van como EXTRACTO LITERAL (solo oraciones con datos clave) u OMITIDAS; "
                       "la numeración de páginas es la del PDF original. Si un dato necesario parece estar en una "
                       "página omitida, indícalo en `dudas`.\n\n") if reduccion and reduccion.paginas_omitidas else ""
    contenido = [f"Archivo: {doc.ruta.name}\nPáginas: {doc.n_paginas}\nOrigen del texto: {origen}\n\n"
                 f"{INSTRUCCION_SOPORTES if soportes else ''}{aviso_reduccion}{previos}{texto}"]

    log(f"  enviando a Gemini ({origen}, {doc.n_paginas} páginas)…")
    extraccion, meta = generar_json(contenido, instrucciones, ExtraccionActo, log=log)
    log(f"  respuesta de {meta['modelo']} en {meta['segundos']} s")

    resultado = {
        "archivo": str(doc.ruta),
        "nombre_archivo": doc.ruta.name,
        "md5": doc.md5,
        "paginas": doc.n_paginas,
        "escaneado": doc.escaneado,
        "procesado": datetime.now().isoformat(timespec="seconds"),
        "version_instrucciones": huella,
        "soportes": [{"archivo": s.ruta.name, "tipo": s.tipo} for s in soportes or []],
        "etiquetas_paginas": doc.etiquetas,
        "llm": meta,
        "reduccion": ({"proporcion": round(reduccion.proporcion, 3), "completas": reduccion.paginas_completas,
                       "extracto": reduccion.paginas_extracto, "omitidas": reduccion.paginas_omitidas}
                      if reduccion else None),
        "extraccion": extraccion.model_dump(),
    }
    cache = ruta_cache(doc, solo_version_actual=True)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(resultado, ensure_ascii=False, indent=1), encoding="utf-8")
    resultado["_doc"] = doc
    return resultado
