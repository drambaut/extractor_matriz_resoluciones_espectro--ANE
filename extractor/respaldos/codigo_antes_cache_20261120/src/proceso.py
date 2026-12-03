"""Proceso completo: extracción -> verificación -> registros -> encadenamiento -> matriz + CSV."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from src.config import DATOS_DIR, MATRIZ_COPIA_PATH, MATRIZ_PATH
from src.encadenador import encadenar
from src.escritor_matriz import ErrorMatriz, escribir_en_matriz
from src.extractor import extraer_documento
from src.matriz import cargar_matriz
from src.registros import Registros, construir_registros
from src.legibilidad import DocumentoIlegible
from src.logs import registrar_corrida
from src.soportes import Soporte
from src.verificador import Verificacion, verificar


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


def procesar_documento(ruta: str | Path, forzar: bool = False, log: Callable[[str], None] = print,
                       soportes: list[Soporte] | None = None) -> ResultadoDocumento:
    ruta = Path(ruta)
    resumen = {"archivo": ruta.name, "carpeta": _carpeta_relativa(ruta)}
    try:
        resultado = extraer_documento(ruta, forzar=forzar, log=log, soportes=soportes)
        ver = verificar(resultado["extraccion"], resultado["_doc"], cargar_matriz())
        registros = construir_registros(resultado, ver, cargar_matriz().registro)
    except DocumentoIlegible as exc:  # escaneo de mala calidad: se bloquea, no va a la matriz
        resumen["bloqueado"] = str(exc)
        log(f"  BLOQUEADO: {exc}")
        return ResultadoDocumento(ruta, resumen)
    except Exception as exc:  # un documento con problemas no detiene el lote
        resumen["error"] = f"{type(exc).__name__}: {exc}"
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
