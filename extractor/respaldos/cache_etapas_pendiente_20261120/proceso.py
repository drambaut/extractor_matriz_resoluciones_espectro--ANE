"""Proceso completo: extracción -> verificación -> registros -> encadenamiento -> matriz + CSV.

La verificación y los registros de cada acto se guardan en la caché por etapas (src/cache_etapas.py)
con la huella de lo que los determina; el encadenamiento y la escritura se recalculan siempre.
"""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path
from typing import Callable

from src import cache_etapas as ce
from src import esquema as _esquema
from src import matriz as _matriz
from src import registros as _registros
from src import verificador as _verificador
from src.config import DATOS_DIR, MATRIZ_COPIA_PATH, MATRIZ_PATH
from src.encadenador import encadenar
from src.escritor_matriz import ErrorMatriz, escribir_en_matriz
from src.extractor import SinResultadoGuardado, extraer_documento
from src.matriz import Matriz, cargar_matriz
from src.registros import Fila, Registros, construir_registros
from src.legibilidad import DocumentoIlegible
from src.logs import registrar_corrida
from src.soportes import Soporte
from src.verificador import Hallazgo, Verificacion, verificar


@dataclass
class ResultadoDocumento:
    ruta: Path
    resumen: dict
    resultado: dict | None = None
    verificacion: Verificacion | None = None
    registros: Registros | None = None


def _carpeta_relativa(ruta: Path) -> str:
    try:
        return str(ruta.parent.resolve().relative_to(DATOS_DIR.resolve()))
    except ValueError:
        return str(ruta.parent)


_HUELLAS_MATRIZ: dict[int, tuple] = {}


def _huella_por_objeto(obj, calcular) -> str:
    """La matriz se carga una vez por corrida (lru_cache): su huella se calcula una sola vez."""
    previo = _HUELLAS_MATRIZ.get(id(obj))
    if previo is None or previo[0] is not obj:
        previo = (obj, calcular())
        _HUELLAS_MATRIZ[id(obj)] = previo
    return previo[1]


@lru_cache
def _codigo_verificacion() -> str:
    return ce.huella_codigo(_verificador, _esquema)


@lru_cache
def _codigo_registros() -> str:
    return ce.huella_codigo(_registros, _verificador, _matriz)


def _verificar(resultado: dict, matriz: Matriz, forzar: bool) -> Verificacion:
    """Etapa verificación: controles automáticos sobre la extracción (con caché)."""
    info, doc = resultado["_cache"], resultado["_doc"]
    dependencias = {
        "extraccion": ce.huella(resultado["extraccion"]), "texto": info["texto"], "archivo": doc.ruta.name,
        "escaneado": doc.escaneado,
        "matriz": _huella_por_objeto(matriz, lambda: ce.huella({"catalogos": matriz.catalogos,
                                                                 "separacion_duplex": matriz.separacion_duplex})),
        "codigo": _codigo_verificacion(),
    }
    destino = Path(info["carpeta"]) / "verificacion.json"
    if not forzar:
        inicio = time.time()
        rec = ce.leer_entrada(destino, "verificacion", dependencias)
        if rec.valido:
            ce.METRICAS.evento("verificacion", "recuperada", doc.ruta.name, time.time() - inicio)
            info["verificacion"] = rec.huella_resultado
            return Verificacion(rec.resultado["extraccion"], [Hallazgo(**h) for h in rec.resultado["hallazgos"]])
        if rec.motivo:
            ce.METRICAS.evento("verificacion", "invalidada", doc.ruta.name, motivo=rec.motivo)
    inicio = time.time()
    ver = verificar(resultado["extraccion"], doc, matriz)
    segundos = time.time() - inicio
    ce.METRICAS.evento("verificacion", "ejecutada", doc.ruta.name, segundos)
    # se guarda antes de construir los registros: así queda la salida propia de esta etapa
    salida = {"extraccion": ver.extraccion, "hallazgos": [asdict(h) for h in ver.hallazgos]}
    info["verificacion"] = (ce.guardar_entrada(destino, "verificacion", dependencias, salida, info["documento"], segundos)
                            or ce.huella(salida))
    return ver


def _construir_registros(resultado: dict, ver: Verificacion, registro: tuple[dict, ...], forzar: bool) -> Registros:
    """Etapa registros: filas ED08 del acto, antes del encadenamiento con el lote y la matriz (con caché)."""
    info, doc = resultado["_cache"], resultado["_doc"]
    dependencias = {
        "verificacion": info["verificacion"], "texto": info["texto"],
        "documento": ce.huella({k: resultado.get(k) for k in ("nombre_archivo", "soportes", "etiquetas_paginas")}),
        "registro_base": _huella_por_objeto(registro, lambda: ce.huella(registro)),
        "codigo": _codigo_registros(),
    }
    destino = Path(info["carpeta"]) / "registros.json"
    if not forzar:
        inicio = time.time()
        rec = ce.leer_entrada(destino, "registros", dependencias)
        if rec.valido:
            ce.METRICAS.evento("registros", "recuperada", doc.ruta.name, time.time() - inicio)
            r = rec.resultado
            return Registros(r["id_acto"], r["archivo"], [Fila(**f) for f in r["ingreso"]],
                             [Fila(**f) for f in r["obligaciones"]], r["revision"], r["acto_general"])
        if rec.motivo:
            ce.METRICAS.evento("registros", "invalidada", doc.ruta.name, motivo=rec.motivo)
    inicio = time.time()
    registros = construir_registros(resultado, ver, registro)
    segundos = time.time() - inicio
    ce.METRICAS.evento("registros", "ejecutada", doc.ruta.name, segundos)
    # se guarda antes del encadenamiento, que modifica las filas según el lote y la matriz
    ce.guardar_entrada(destino, "registros", dependencias, asdict(registros), info["documento"], segundos)
    return registros


def procesar_documento(ruta: str | Path, forzar: bool = False, log: Callable[[str], None] = print,
                       soportes: list[Soporte] | None = None, sin_ia: bool = False,
                       reusar_anterior: bool = False) -> ResultadoDocumento:
    """sin_ia: no llama a Gemini (modo --solo-guardados). reusar_anterior: acepta una respuesta guardada
    con otras condiciones (instrucciones, texto enviado o modelos distintos), avisándolo."""
    ruta = Path(ruta)
    resumen = {"archivo": ruta.name, "carpeta": _carpeta_relativa(ruta)}
    try:
        resultado = extraer_documento(ruta, forzar=forzar, log=log, soportes=soportes, sin_ia=sin_ia,
                                      reusar_anterior=reusar_anterior)
        matriz = cargar_matriz()
        ver = _verificar(resultado, matriz, forzar)
        registros = _construir_registros(resultado, ver, matriz.registro, forzar)
    except DocumentoIlegible as exc:  # escaneo de mala calidad: se bloquea, no va a la matriz
        resumen["bloqueado"] = str(exc)
        log(f"  BLOQUEADO: {exc}")
        return ResultadoDocumento(ruta, resumen)
    except SinResultadoGuardado as exc:  # modo sin IA: queda pendiente, no es un error
        resumen["escritura_matriz"] = f"pendiente: no reconstruible sin la IA ({exc})"
        log(f"  queda pendiente: no reconstruible sin la IA ({exc})")
        return ResultadoDocumento(ruta, resumen)
    except Exception as exc:  # un documento con problemas no detiene el lote
        resumen["error"] = f"{type(exc).__name__}: {exc}"
        ce.METRICAS.evento("documento", "error", ruta.name, motivo=resumen["error"][:300])
        log(f"  ERROR: {resumen['error']}")
        return ResultadoDocumento(ruta, resumen)

    conteo = ver.conteo()
    resumen.update({
        "paginas": resultado["paginas"],
        "escaneado": "Sí" if resultado["escaneado"] else "No",
        "id_acto": registros.id_acto,
        "accion_acto": ver.extraccion["accion_acto"].get("valor"),
        "filas_01": len(registros.ingreso),
        "filas_02": len(registros.obligaciones),
        "campos_revisar": conteo["revisar"],
        "avisos": conteo["aviso"],
        **{k: resultado["llm"].get(k) for k in ("modelo", "segundos", "tokens_entrada", "tokens_salida")},
    })
    return ResultadoDocumento(ruta, resumen, resultado, ver, registros)


def _depurar_lote(registros: list[Registros], resumen: list[dict], log: Callable[[str], None]) -> list[Registros]:
    """Antes de escribir: un acto una sola vez y las resoluciones generales fuera de 01.

    - Dos archivos distintos con el mismo acto (copias en dos subcarpetas, escaneo y digital):
      se conserva el que tiene menos campos por revisar; el otro queda en el resumen.
    - Resolución general de apertura o modificación de subasta: no es una asignación
      individual; su destino es 04_Actos_Subastas (captura documental).
    """
    por_archivo = {r.get("archivo"): r for r in resumen if r.get("id_acto")}
    elegidos: dict[str, Registros] = {}
    for reg in registros:
        nombre = reg.archivo.split(";")[0].strip()
        if reg.acto_general:
            fila = por_archivo.get(nombre, {})
            fila["escritura_matriz"] = "omitido: resolución general de subasta; destino 04_Actos_Subastas (revisión documental)"
            fila["destino"] = "04_Actos_Subastas"
            log(f"  {reg.id_acto}: resolución general de subasta → 04_Actos_Subastas (no se escribe en 01)")
            continue
        previo = elegidos.get(reg.id_acto)
        if previo is None:
            elegidos[reg.id_acto] = reg
            continue
        r_prev = por_archivo.get(previo.archivo.split(";")[0].strip(), {})
        r_nuevo = por_archivo.get(nombre, {})
        conservar, descartar = ((reg, previo) if (r_nuevo.get("campos_revisar") or 0) < (r_prev.get("campos_revisar") or 0)
                                else (previo, reg))
        elegidos[reg.id_acto] = conservar
        fila = por_archivo.get(descartar.archivo.split(";")[0].strip(), {})
        fila["escritura_matriz"] = f"omitido: mismo acto {reg.id_acto} que {conservar.archivo.split(';')[0]}"
        log(f"  {reg.id_acto}: duplicado en {descartar.archivo.split(';')[0]}; se conserva {conservar.archivo.split(';')[0]}")
    return list(elegidos.values())


def guardar_en_matriz(registros: list[Registros], resumen: list[dict], log: Callable[[str], None] = print):
    """Encadena los actos, los escribe en la copia de la matriz y actualiza los CSV de registro."""
    registros = _depurar_lote(registros, resumen, log)
    matriz = cargar_matriz()
    # el encadenamiento usa lo que ya hay en la copia (incluidas corridas anteriores) o, si no existe, el original
    referencia = cargar_matriz(MATRIZ_COPIA_PATH) if MATRIZ_COPIA_PATH.exists() else matriz
    cierres = encadenar(registros, referencia.registro, referencia.registro_obligaciones, referencia.actos_generales)
    escritura = None
    try:
        bloqueados = [r["archivo"] for r in resumen if r.get("bloqueado")]
        escritura = escribir_en_matriz(registros, matriz, MATRIZ_PATH, MATRIZ_COPIA_PATH, cierres,
                                       archivos_bloqueados=bloqueados)
    except ErrorMatriz as exc:
        log(f"\nNO SE ESCRIBIÓ EN LA MATRIZ: {exc}")
    registrar_corrida(registros, resumen, escritura)
    return escritura
