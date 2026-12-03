"""Caché por etapas en archivos JSON (salidas/cache/).

Cada etapa guarda su resultado con la huella de lo que realmente lo determina. Si esa huella
cambia, la etapa se vuelve a ejecutar; si no, se recupera. Así se puede ajustar una regla y
volver a correr sin repetir lo costoso (OCR, Gemini) que sigue siendo válido.

Etapas y dependencias (ver `dependencias` en cada archivo):

    por PDF (salidas/cache/pdf/<sha[:2]>/<sha256 del PDF>/)
      lectura.json      texto por página (PyMuPDF)       ← bytes del PDF, código de leer_pdf, versión PyMuPDF
      ocr.json          transcripción de un escaneado     ← bytes del PDF, motor, código y parámetros del OCR
    por unidad = acto + sus soportes (salidas/cache/unidades/<u[:2]>/<u>/)
      candidatos.json   datos por reglas + texto reducido ← texto de la unidad, código de preproceso.py
      contexto.json     lo que se envía a Gemini          ← candidatos, nombre, soportes, código que lo compone
      extraccion__<clave>.json  respuesta de Gemini       ← contexto exacto, instrucciones, esquema, parámetros, modelos
      verificacion.json controles automáticos             ← extracción, texto, nombre, catálogos/dúplex, verificador.py
      registros.json    filas ED08 del acto               ← verificación, texto, registro de la v3, registros.py

El encadenamiento, la escritura de la matriz y los CSV no se guardan: dependen del lote completo
y de la matriz, y se recalculan en cada corrida (son rápidos).

Las huellas se calculan sobre el contenido (bytes del PDF, texto, código fuente, parámetros),
no sobre números de versión. Los archivos se escriben de forma atómica (temporal + reemplazo):
una interrupción nunca deja un resultado a medias que se tome por válido. Un archivo ilegible,
incompleto, alterado o con dependencias distintas se informa y se recalcula.

La caché anterior (salidas/json/) no se modifica: solo se lee para migrar lo verificable.
"""
from __future__ import annotations

import csv
import hashlib
import inspect
import json
import os
import time
import unicodedata
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path

from src.config import DATOS_DIR, LOGS_DIR, SALIDAS_DIR

CACHE_ETAPAS_DIR = SALIDAS_DIR / "cache"
FORMATO = 1  # estructura de los archivos de esta caché (no de las reglas)
ETAPAS = ("lectura", "ocr", "candidatos", "contexto", "extraccion", "verificacion", "registros")


# ------------------------------------------------------------------ serialización con tipos
# JSON no distingue fecha/texto ni tupla/lista. Los registros usan fechas y tuplas (tramos FDD),
# así que se marcan para recuperarlos idénticos a como se calcularon.

class NoSerializable(TypeError):
    pass


def a_json(valor, estricto: bool = True):
    if valor is None or isinstance(valor, (bool, int, float, str)):
        return valor
    if isinstance(valor, datetime):
        return {"§datetime": valor.isoformat()}
    if isinstance(valor, date):
        return {"§date": valor.isoformat()}
    if isinstance(valor, tuple):
        return {"§tuple": [a_json(v, estricto) for v in valor]}
    if isinstance(valor, (set, frozenset)):
        elementos = [a_json(v, estricto) for v in valor]
        return {"§set": sorted(elementos, key=lambda e: json.dumps(e, sort_keys=True, ensure_ascii=False))}
    if isinstance(valor, list):
        return [a_json(v, estricto) for v in valor]
    if isinstance(valor, dict):
        if all(isinstance(k, str) and not k.startswith("§") for k in valor):
            return {k: a_json(v, estricto) for k, v in valor.items()}
        return {"§dict": [[a_json(k, estricto), a_json(v, estricto)] for k, v in valor.items()]}
    if isinstance(valor, Path):
        return {"§path": str(valor)}
    if not estricto:  # solo para huellas: un tipo raro igual da una huella estable
        return {"§repr": f"{type(valor).__name__}:{valor!r}"}
    raise NoSerializable(f"tipo no guardable en caché: {type(valor).__name__}")


def desde_json(valor):
    if isinstance(valor, list):
        return [desde_json(v) for v in valor]
    if isinstance(valor, dict):
        if len(valor) == 1:
            (clave, contenido), = valor.items()
            if clave == "§date":
                return date.fromisoformat(contenido)
            if clave == "§datetime":
                return datetime.fromisoformat(contenido)
            if clave == "§tuple":
                return tuple(desde_json(v) for v in contenido)
            if clave == "§set":
                return {desde_json(v) for v in contenido}
            if clave == "§dict":
                return {desde_json(k): desde_json(v) for k, v in contenido}
            if clave == "§path":
                return Path(contenido)
        return {k: desde_json(v) for k, v in valor.items()}
    return valor


# ------------------------------------------------------------------ huellas

def sha256_bytes(datos: bytes) -> str:
    return hashlib.sha256(datos).hexdigest()


def _huella_json(valor_json) -> str:
    texto = json.dumps(valor_json, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return sha256_bytes(texto.encode("utf-8"))


def huella(valor) -> str:
    """Huella de un valor de Python (texto, listas, diccionarios, fechas, tuplas…)."""
    return _huella_json(a_json(valor, estricto=False))


def huella_codigo(*partes) -> str:
    """Huella del código y los parámetros que determinan un resultado.

    Acepta archivos (Path), módulos, funciones o clases (se toma su código fuente) y valores
    (parámetros, textos de instrucciones). Cualquier cambio en ellos cambia la huella.
    """
    trozos = []
    for p in partes:
        if isinstance(p, Path):
            trozos.append(p.read_bytes())
        elif inspect.ismodule(p):
            trozos.append(Path(p.__file__).read_bytes())
        elif inspect.isfunction(p) or inspect.isclass(p) or inspect.ismethod(p):
            trozos.append(inspect.getsource(p).encode("utf-8"))
        else:
            trozos.append(json.dumps(a_json(p, estricto=False), sort_keys=True, ensure_ascii=False).encode("utf-8"))
    return sha256_bytes(b"\x00".join(trozos))


# ------------------------------------------------------------------ rutas

def _nfc(texto: str) -> str:
    return unicodedata.normalize("NFC", texto)


def ruta_relativa(ruta: Path) -> str:
    try:
        return _nfc(str(Path(ruta).resolve().relative_to(DATOS_DIR.resolve())))
    except ValueError:
        return _nfc(str(ruta))


def carpeta_pdf(sha: str) -> Path:
    return CACHE_ETAPAS_DIR / "pdf" / sha[:2] / sha


def carpeta_unidad(unidad: str) -> Path:
    return CACHE_ETAPAS_DIR / "unidades" / unidad[:2] / unidad


def id_unidad(sha_acto: str, soportes: list[tuple[str, str]]) -> str:
    """La unidad es el acto más sus soportes (constancias, anexos), identificada por contenido."""
    return huella({"acto": sha_acto, "soportes": [list(s) for s in soportes]})


# ------------------------------------------------------------------ escritura y lectura

def escribir_atomico(ruta: Path, datos: dict) -> None:
    """Escribe un temporal en la misma carpeta y lo reemplaza de una vez (os.replace es atómico)."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_name(f".{ruta.name}.{os.getpid()}.tmp")
    try:
        with open(temporal, "w", encoding="utf-8") as archivo:
            json.dump(datos, archivo, ensure_ascii=False, indent=1)
            archivo.flush()
            os.fsync(archivo.fileno())
        os.replace(temporal, ruta)
    finally:
        if temporal.exists():
            temporal.unlink()


def guardar_entrada(ruta: Path, etapa: str, dependencias: dict, resultado, documento: dict,
                    segundos: float, origen: dict | None = None) -> str | None:
    """Guarda un resultado válido. Devuelve su huella, o None si no se pudo serializar."""
    try:
        resultado_json = a_json(resultado)
    except NoSerializable as exc:
        METRICAS.evento(etapa, "no_guardada", documento.get("archivo"), motivo=str(exc))
        return None
    deps_json = a_json(dependencias, estricto=False)
    entrada = {
        "formato": FORMATO,
        "etapa": etapa,
        "documento": documento,
        "clave": _huella_json(deps_json),
        "dependencias": deps_json,
        "estado": "completo",
        "generado": datetime.now().isoformat(timespec="seconds"),
        "segundos": round(segundos, 3),
        "origen": origen or {"tipo": "ejecutado"},
        "huella_resultado": _huella_json(resultado_json),
        "resultado": resultado_json,
    }
    escribir_atomico(ruta, entrada)
    return entrada["huella_resultado"]


class Recuperado:
    """Resultado de buscar una etapa en la caché."""

    def __init__(self, resultado=None, huella_resultado: str | None = None, motivo: str | None = None,
                 entrada: dict | None = None):
        self.resultado = resultado
        self.huella_resultado = huella_resultado
        self.motivo = motivo  # por qué no sirve (None si sirve o si no había nada)
        self.entrada = entrada

    @property
    def valido(self) -> bool:
        return self.huella_resultado is not None


def leer_entrada_cruda(ruta: Path) -> tuple[dict | None, str | None]:
    """(entrada, problema) sin comparar dependencias: detecta archivos corruptos o incompletos."""
    if not ruta.exists():
        return None, None
    try:
        entrada = json.loads(ruta.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError, OSError) as exc:
        return None, f"archivo corrupto ({type(exc).__name__})"
    if not isinstance(entrada, dict) or entrada.get("formato") != FORMATO:
        return None, "formato de caché distinto"
    if entrada.get("estado") != "completo" or "resultado" not in entrada or "huella_resultado" not in entrada:
        return None, "resultado incompleto"
    if _huella_json(entrada["resultado"]) != entrada["huella_resultado"]:
        return None, "contenido alterado o incompleto (su huella no coincide)"
    return entrada, None


def cambios_dependencias(anteriores: dict, actuales: dict) -> list[str]:
    actuales = a_json(actuales, estricto=False)
    return sorted(k for k in set(anteriores) | set(actuales) if anteriores.get(k) != actuales.get(k))


def leer_entrada(ruta: Path, etapa: str, dependencias: dict) -> Recuperado:
    entrada, problema = leer_entrada_cruda(ruta)
    if problema:
        return Recuperado(motivo=problema)
    if entrada is None:
        return Recuperado()
    if entrada.get("etapa") != etapa:
        return Recuperado(motivo=f"el archivo es de otra etapa ({entrada.get('etapa')})")
    clave = _huella_json(a_json(dependencias, estricto=False))
    if entrada.get("clave") != clave:
        cambios = cambios_dependencias(entrada.get("dependencias") or {}, dependencias)
        return Recuperado(motivo="cambió: " + (", ".join(cambios) or "dependencias"), entrada=entrada)
    try:
        resultado = desde_json(entrada["resultado"])
    except (ValueError, TypeError) as exc:
        return Recuperado(motivo=f"resultado ilegible ({type(exc).__name__})")
    return Recuperado(resultado, entrada["huella_resultado"], entrada=entrada)


def limpiar_temporales() -> int:
    """Borra temporales de corridas interrumpidas (nunca son resultados válidos)."""
    if not CACHE_ETAPAS_DIR.exists():
        return 0
    n = 0
    for tmp in CACHE_ETAPAS_DIR.rglob(".*.tmp"):
        try:
            tmp.unlink()
            n += 1
        except OSError:
            pass
    return n


def guardar_instrucciones(texto: str) -> str:
    """Guarda las instrucciones de Gemini una sola vez por versión; devuelve su sha256."""
    sha = sha256_bytes(texto.encode("utf-8"))
    ruta = CACHE_ETAPAS_DIR / "instrucciones" / f"{sha}.md"
    if not ruta.exists():
        ruta.parent.mkdir(parents=True, exist_ok=True)
        temporal = ruta.with_name(f".{ruta.name}.{os.getpid()}.tmp")
        temporal.write_text(texto, encoding="utf-8")
        os.replace(temporal, ruta)
    return sha


def extracciones_guardadas() -> list[dict]:
    """Respuestas de Gemini guardadas en esta caché, con la misma forma que las de salidas/json/."""
    salida = []
    for ruta in sorted((CACHE_ETAPAS_DIR / "unidades").glob("*/*/extraccion__*.json")):
        entrada, problema = leer_entrada_cruda(ruta)
        if entrada and not problema:
            salida.append(desde_json(entrada["resultado"]))
    return salida


# ------------------------------------------------------------------ índice de rutas
# Para informar cuándo un PDF con la misma ruta cambió de contenido: sus resultados anteriores
# quedan en la caché (están bajo la huella del contenido viejo) pero ya no se usan.

class _Indice:
    def __init__(self):
        self.ruta = CACHE_ETAPAS_DIR / "indice_rutas.json"
        self._datos: dict | None = None
        self._cambiado = False

    def _cargar(self) -> dict:
        if self._datos is None:
            try:
                self._datos = json.loads(self.ruta.read_text(encoding="utf-8")) if self.ruta.exists() else {}
            except (json.JSONDecodeError, OSError):
                self._datos = {}
        return self._datos

    def registrar(self, ruta: Path, sha: str) -> str | None:
        """Anota el contenido actual de la ruta; devuelve el sha anterior si cambió."""
        datos = self._cargar()
        clave = ruta_relativa(ruta)
        previo = (datos.get(clave) or {}).get("sha256")
        if previo != sha:
            datos[clave] = {"sha256": sha, "visto": datetime.now().isoformat(timespec="seconds")}
            self._cambiado = True
        return previo if previo and previo != sha else None

    def guardar(self) -> None:
        if self._cambiado and self._datos is not None:
            escribir_atomico(self.ruta, self._datos)
            self._cambiado = False


INDICE = _Indice()


# ------------------------------------------------------------------ métricas

ACCIONES_REUTILIZA = ("recuperada", "migrada", "reutilizada_anterior")


class Metricas:
    def __init__(self):
        self.reiniciar()

    def reiniciar(self) -> None:
        self.inicio = time.time()
        self.eventos: list[dict] = []
        self.temporales_eliminados = 0

    def evento(self, etapa: str, accion: str, archivo: str | None, segundos: float = 0.0,
               motivo: str | None = None, tokens: int | None = None, llamadas: int = 0) -> None:
        self.eventos.append({"etapa": etapa, "accion": accion, "archivo": archivo, "segundos": round(segundos, 3),
                             "motivo": motivo, "tokens": tokens, "llamadas": llamadas})

    def resumen(self, documentos: list[dict] | None = None) -> dict:
        por_etapa = defaultdict(Counter)
        tiempo = defaultdict(lambda: defaultdict(float))
        for e in self.eventos:
            por_etapa[e["etapa"]][e["accion"]] += 1
            tiempo[e["etapa"]][e["accion"]] += e["segundos"]
        extr = [e for e in self.eventos if e["etapa"] == "extraccion"]
        ocr = [e for e in self.eventos if e["etapa"] == "ocr"]
        llamadas_hechas = sum(e["llamadas"] for e in self.eventos if e["accion"] == "ejecutada")
        llamadas_evitadas = sum(e["llamadas"] for e in self.eventos if e["accion"] in ACCIONES_REUTILIZA)
        documentos = documentos or []
        estado_docs = Counter()
        for d in documentos:
            if d.get("bloqueado"):
                estado_docs["bloqueados"] += 1
            elif d.get("error"):
                estado_docs["con error"] += 1
            elif str(d.get("escritura_matriz", "")).startswith("pendiente"):
                estado_docs["pendientes"] += 1
            elif d.get("id_acto") and not str(d.get("escritura_matriz", "")).startswith("unido"):
                estado_docs["procesados"] += 1
        return {
            "inicio": datetime.fromtimestamp(self.inicio).isoformat(timespec="seconds"),
            "duracion_s": round(time.time() - self.inicio, 1),
            "documentos": dict(estado_docs),
            "documentos_con_extraccion_reutilizada": sum(1 for e in extr if e["accion"] in ACCIONES_REUTILIZA),
            "documentos_con_extraccion_nueva": sum(1 for e in extr if e["accion"] == "ejecutada"),
            "etapas_ejecutadas": sum(c["ejecutada"] for c in por_etapa.values()),
            "etapas_recuperadas": sum(sum(c[a] for a in ACCIONES_REUTILIZA) for c in por_etapa.values()),
            "llamadas_gemini_hechas": llamadas_hechas,
            "llamadas_gemini_evitadas": llamadas_evitadas,
            "tokens_consumidos": sum(e["tokens"] or 0 for e in extr if e["accion"] == "ejecutada"),
            "tokens_evitados_estimados": sum(e["tokens"] or 0 for e in extr if e["accion"] in ACCIONES_REUTILIZA),
            "ocr_ejecutados": sum(1 for e in ocr if e["accion"] == "ejecutada"),
            "por_etapa": {k: dict(v) for k, v in por_etapa.items()},
            "segundos_por_etapa": {k: {a: round(s, 2) for a, s in v.items()} for k, v in tiempo.items()},
            "invalidaciones": [{k: e[k] for k in ("etapa", "archivo", "motivo")}
                               for e in self.eventos if e["accion"] in ("invalidada", "no_verificable")],
            "errores": [{k: e[k] for k in ("etapa", "archivo", "motivo")} for e in self.eventos if e["accion"] == "error"],
            "temporales_eliminados": self.temporales_eliminados,
            "pendientes": [{"archivo": d.get("archivo"), "motivo": d.get("escritura_matriz") or d.get("error")
                            or d.get("bloqueado")} for d in documentos
                           if d.get("error") or d.get("bloqueado")
                           or str(d.get("escritura_matriz", "")).startswith("pendiente")],
        }

    def texto(self, resumen: dict) -> str:
        lineas = [
            "\n== EFICIENCIA DE LA CACHÉ",
            f"   documentos: {resumen['documentos']}",
            f"   extracción reutilizada en {resumen['documentos_con_extraccion_reutilizada']} documentos; "
            f"nueva en {resumen['documentos_con_extraccion_nueva']}",
            f"   etapas ejecutadas {resumen['etapas_ejecutadas']}, recuperadas {resumen['etapas_recuperadas']}",
            f"   llamadas a Gemini: {resumen['llamadas_gemini_hechas']} hechas, {resumen['llamadas_gemini_evitadas']} evitadas",
            f"   tokens consumidos {resumen['tokens_consumidos']:,}; evitados (estimado) "
            f"{resumen['tokens_evitados_estimados']:,}".replace(",", "."),
        ]
        for etapa in ETAPAS:
            if etapa in resumen["por_etapa"]:
                cuenta = ", ".join(f"{a} {n}" for a, n in sorted(resumen["por_etapa"][etapa].items()))
                seg = resumen["segundos_por_etapa"].get(etapa, {})
                lineas.append(f"   {etapa:13} {cuenta} | {seg.get('ejecutada', 0):.1f} s ejecutando, "
                              f"{sum(v for a, v in seg.items() if a in ACCIONES_REUTILIZA):.1f} s recuperando")
        motivos = Counter((i["etapa"], i["motivo"]) for i in resumen["invalidaciones"])
        if motivos:
            lineas.append("   invalidaciones:")
            lineas += [f"     {n} × {etapa}: {motivo}" for (etapa, motivo), n in motivos.most_common(12)]
        lineas.append(f"   duración total {resumen['duracion_s']} s")
        return "\n".join(lineas)

    def guardar(self, resumen: dict, extra: dict | None = None) -> Path:
        """Detalle de la corrida en salidas/logs/cache/ y un renglón en eficiencia_cache.csv."""
        sello = datetime.now().strftime("%Y%m%d_%H%M%S")
        ruta = LOGS_DIR / "cache" / f"corrida_{sello}.json"
        escribir_atomico(ruta, {**(extra or {}), **resumen, "eventos": self.eventos})
        csv_ruta = LOGS_DIR / "eficiencia_cache.csv"
        columnas = ["inicio", "duracion_s", "procesados", "pendientes", "con_error", "bloqueados",
                    "extraccion_reutilizada", "extraccion_nueva", "etapas_ejecutadas", "etapas_recuperadas",
                    "llamadas_gemini_hechas", "llamadas_gemini_evitadas", "tokens_consumidos",
                    "tokens_evitados_estimados", "invalidaciones", "carpeta", "opciones", "detalle"]
        fila = {
            "inicio": resumen["inicio"], "duracion_s": resumen["duracion_s"],
            "procesados": resumen["documentos"].get("procesados", 0),
            "pendientes": resumen["documentos"].get("pendientes", 0),
            "con_error": resumen["documentos"].get("con error", 0),
            "bloqueados": resumen["documentos"].get("bloqueados", 0),
            "extraccion_reutilizada": resumen["documentos_con_extraccion_reutilizada"],
            "extraccion_nueva": resumen["documentos_con_extraccion_nueva"],
            "etapas_ejecutadas": resumen["etapas_ejecutadas"], "etapas_recuperadas": resumen["etapas_recuperadas"],
            "llamadas_gemini_hechas": resumen["llamadas_gemini_hechas"],
            "llamadas_gemini_evitadas": resumen["llamadas_gemini_evitadas"],
            "tokens_consumidos": resumen["tokens_consumidos"],
            "tokens_evitados_estimados": resumen["tokens_evitados_estimados"],
            "invalidaciones": len(resumen["invalidaciones"]),
            "carpeta": (extra or {}).get("carpeta", ""), "opciones": (extra or {}).get("opciones", ""),
            "detalle": ruta.name,
        }
        nuevo = not csv_ruta.exists()
        csv_ruta.parent.mkdir(parents=True, exist_ok=True)
        with csv_ruta.open("a", encoding="utf-8-sig" if nuevo else "utf-8", newline="") as archivo:
            escritor = csv.DictWriter(archivo, fieldnames=columnas, delimiter=";")
            if nuevo:
                escritor.writeheader()
            escritor.writerow(fila)
        return ruta


METRICAS = Metricas()
