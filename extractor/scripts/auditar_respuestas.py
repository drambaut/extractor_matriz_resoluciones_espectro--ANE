"""Auditoría de compatibilidad de las respuestas de Gemini guardadas en salidas/json/ (SOLO LECTURA).

No llama a Gemini, no ejecuta OCR, no escribe en salidas/ ni en las matrices, y no modifica
ni borra los resultados guardados. Solo lee los PDF de Datos/, las transcripciones OCR ya
guardadas, las respuestas y la matriz base v3, y escribe el informe en ../Auditoria_respuestas_ED08/.

Para cada respuesta comprueba:
  1. Correspondencia con el PDF: md5 completo (con soportes), nombre, páginas, escaneado.
  2. Integridad: estructura y esquema actual (campos que faltan).
  3. Evidencias: el verificador ACTUAL sobre el texto del PDF (citas que no aparecen,
     valores fuera de su cita, identificación del acto).
  4. Reglas actuales: construcción de registros con las reglas vigentes; comparación con la
     v3 revisada cuando el acto está en ella.
  5. Condiciones de extracción: versión de instrucciones, si es anterior a las reglas de
     Oscar (sección H, 19/11/2026), y si el texto reducido que se envió coincide con el actual.

Uso: .venv/bin/python scripts/auditar_respuestas.py
"""
from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
import re
import sys
import unicodedata
import warnings
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from src import soportes as _soportes  # noqa: E402
from src.config import CACHE_DIR, DATOS_DIR, MATRIZ_PATH  # noqa: E402
from src.esquema import CAMPOS_ACTO, CAMPOS_OBLIGACION, CAMPOS_PERMISO, CAMPOS_SEGMENTO, ExtraccionActo  # noqa: E402
from src.extractor import _instrucciones  # noqa: E402
from src.matriz import cargar_matriz  # noqa: E402
from src.pdf_texto import DocumentoPDF, leer_pdf  # noqa: E402
from src.preproceso import reducir  # noqa: E402
from src.registros import construir_registros  # noqa: E402
from src.verificador import verificar  # noqa: E402

_esp = importlib.util.spec_from_file_location("evaluar", RAIZ / "scripts" / "evaluar.py")
evaluar = importlib.util.module_from_spec(_esp)
_esp.loader.exec_module(evaluar)

SALIDA = RAIZ.parent / "Auditoria_respuestas_ED08"
VERSION_ACTUAL = _instrucciones()[1]
REGLAS_H = "2026-11-19T10:45:49"  # convenciones_matriz.md con la sección H de Oscar
CAMBIO_TEXTO = "2026-11-19T15:40:09"  # última modificación de preproceso.py / armado del texto enviado
# campos que la v3 permite comparar antes del encadenamiento (los demás dependen del lote)
CAMPOS_V3 = ["tipo_acto", "numero_acto", "fecha_acto", "accion_acto", "aspecto_afectado", "expediente", "operador",
             "nit", "banda", "duplexacion", "fecha_ejecutoria", "referencia_cctr", "inicio_permiso", "fin_permiso",
             "contraprestacion_total_cop", "contraprestacion_pecuniaria_cop", "obligaciones_hacer_cop"]
# campos que solo Gemini puede corregir con las reglas H (Python no los recalcula después)
CAMPOS_SOLO_PROMPT_H = {
    "expediente": "H.23 expediente por bloque",
    "situacion": "H.24 bloque citado no es asignado",
    "naturaleza": "H.26 naturaleza de la obligación",
    "descripcion_obligacion": "H.32 rótulo de versiones",
    "acto_general_subasta": "H.31 resolución general de subasta",
}
MESES = {m: i for i, m in enumerate(["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
                                       "septiembre", "octubre", "noviembre", "diciembre"], 1)}


def fecha_del_nombre(nombre: str) -> str | None:
    """'Res 1187 del 28 de junio de 2016' -> '2016-06-28' (solo si el nombre trae día, mes y año)."""
    m = re.search(r"(\d{1,2})\s+de\s+([a-záéíóú]+)\s+(?:de[l]?\s+)?(\d{4})", nombre.lower())
    if not m or m.group(2) not in MESES:
        return None
    return f"{m.group(3)}-{MESES[m.group(2)]:02d}-{int(m.group(1)):02d}"


RE_SUBASTA = re.compile(r"subasta|proceso de selecci[oó]n objetiva|apertura del proceso|pliego", re.I)

_soportes.tipo_soporte = lru_cache(maxsize=None)(_soportes.tipo_soporte)  # solo en esta corrida


def _nfc(s) -> str:
    return unicodedata.normalize("NFC", str(s or ""))


def _md5(datos: bytes) -> str:
    return hashlib.md5(datos).hexdigest()


# ------------------------------------------------------------------ índice de PDF por md5

def indice_pdf():
    pdfs = sorted(p for p in DATOS_DIR.rglob("*") if p.is_file() and p.suffix.lower() == ".pdf")
    md5_de = {}
    for p in pdfs:
        datos = p.read_bytes()
        if datos:
            md5_de[p] = _md5(datos)
    por_md5 = defaultdict(list)
    for p, h in md5_de.items():
        por_md5[h].append((p, ()))
    # combinaciones acto + soportes, con el mismo agrupamiento que el lote, en cada nivel de carpeta
    carpetas = {DATOS_DIR}
    for p in md5_de:
        carpetas.update(a for a in p.parents if DATOS_DIR in a.parents or a == DATOS_DIR)
    for carpeta in sorted(carpetas):
        miembros = [p for p in md5_de if carpeta in p.parents]
        if not miembros:
            continue
        grupo = _soportes.agrupar(miembros)
        for acto, sops in grupo.principales.items():
            if sops and all(s.ruta in md5_de for s in sops):
                h = _md5("".join([md5_de[acto]] + [md5_de[s.ruta] for s in sops]).encode())
                clave = (acto, tuple((s.ruta, s.tipo) for s in sops))
                if clave not in [(a, tuple((s.ruta, s.tipo) for s in ss)) for a, ss in por_md5[h]]:
                    por_md5[h].append((acto, tuple(sops)))
    por_nombre = defaultdict(list)
    for p in md5_de:
        por_nombre[_nfc(p.name)].append(p)
    return md5_de, por_md5, por_nombre


@lru_cache(maxsize=None)
def ocr_guardado(md5: str, n_paginas: int):
    carpeta = CACHE_DIR / "ocr"
    for ruta in sorted(carpeta.glob(f"*__{md5[:8]}.json")) if carpeta.exists() else []:
        try:
            d = json.loads(ruta.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if isinstance(d.get("paginas"), list) and len(d["paginas"]) == n_paginas:
            return d["paginas"]
    return None


def cargar(p: Path) -> tuple[DocumentoPDF, bool]:
    """Documento como lo vio el extractor (texto o transcripción guardada). (doc, ocr_faltante)."""
    doc = leer_pdf(p)
    if doc.escaneado:
        paginas = ocr_guardado(doc.md5, doc.n_paginas)
        if paginas is None:
            return doc, True
        return DocumentoPDF(p, doc.md5, paginas, transcrito=True), False
    return doc, False


def unir(acto: Path, sops) -> tuple[DocumentoPDF, bool]:
    doc, faltante = cargar(acto)
    if not sops:
        return doc, faltante
    paginas, etiquetas, huellas, transcrito = list(doc.paginas), [None] * doc.n_paginas, [doc.md5], doc.transcrito
    for s in sops:
        sd, f = cargar(s.ruta)
        faltante = faltante or f
        paginas += sd.paginas
        etiquetas += [f"{s.tipo}: {s.ruta.name}, p. {k}" for k in range(1, sd.n_paginas + 1)]
        huellas.append(sd.md5)
        transcrito = transcrito or sd.transcrito
    return DocumentoPDF(acto, _md5("".join(huellas).encode()), paginas, transcrito=transcrito,
                        etiquetas=etiquetas), faltante


# ------------------------------------------------------------------ revisión de una respuesta

def campos_con_valor(e: dict) -> list[tuple[str, str]]:
    salida = [("acto", c) for c in CAMPOS_ACTO if (e.get(c) or {}).get("valor") not in (None, "")]
    for i, p in enumerate(e.get("permisos") or [], 1):
        salida += [(f"permiso {i}", c) for c in CAMPOS_PERMISO if (p.get(c) or {}).get("valor") not in (None, "")]
        for j, s in enumerate(p.get("segmentos") or [], 1):
            salida += [(f"permiso {i} · segmento {j}", c) for c in CAMPOS_SEGMENTO
                       if (s.get(c) or {}).get("valor") not in (None, "")]
    for i, o in enumerate(e.get("obligaciones") or [], 1):
        salida += [(f"obligación {i}", c) for c in CAMPOS_OBLIGACION if (o.get(c) or {}).get("valor") not in (None, "")]
    return salida


def faltantes_esquema(e: dict) -> list[str]:
    from src.esquema import Obligacion, PermisoAfectado, Segmento
    falt = Counter()
    for k in set(ExtraccionActo.model_fields) - set(e):
        falt[f"acto.{k}"] += 1
    for p in e.get("permisos") or []:
        for k in set(PermisoAfectado.model_fields) - set(p):
            falt[f"permiso.{k}"] += 1
        for s in p.get("segmentos") or []:
            for k in set(Segmento.model_fields) - set(s):
                falt[f"segmento.{k}"] += 1
    for o in e.get("obligaciones") or []:
        for k in set(Obligacion.model_fields) - set(o):
            falt[f"obligacion.{k}"] += 1
    return [f"{k}×{n}" if n > 1 else k for k, n in sorted(falt.items())]


def comparar_v3(registros, filas_v3: list[dict]) -> tuple[int, int, list[str]]:
    pares, sin_v3, sobrantes = evaluar._emparejar(filas_v3, registros.ingreso)
    comparados = iguales = 0
    difieren = Counter()
    for m, x in pares:
        for c in CAMPOS_V3:
            a, b = evaluar._comparable(c, m.get(c)), evaluar._comparable(c, x.valores.get(c))
            if a is None and b is None:
                continue
            comparados += 1
            if a is not None and b is not None and evaluar._iguales(a, b):
                iguales += 1
            else:
                difieren[c] += 1
    notas = [f"{c}×{n}" for c, n in difieren.most_common()]
    if sin_v3:
        notas.append(f"filas v3 sin pareja×{len(sin_v3)}")
    if sobrantes:
        notas.append(f"filas extraídas sin pareja en v3×{len(sobrantes)}")
    return comparados, iguales, notas


def auditar(ruta_json: Path, indice, matriz, v3_por_acto) -> dict:
    md5_de, por_md5, por_nombre = indice
    fila = {"respuesta": ruta_json.name}
    try:
        d = json.loads(ruta_json.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        return {**fila, "categoria": "incompatible", "razones": f"JSON ilegible ({type(exc).__name__})",
                "revision": "automática"}
    e = d.get("extraccion") or {}
    fila.update({
        "version": d.get("version_instrucciones"), "procesado": d.get("procesado"),
        "modelo": (d.get("llm") or {}).get("modelo"), "archivo": _nfc(d.get("nombre_archivo")),
        "md5": d.get("md5"), "soportes": len(d.get("soportes") or []),
        "antes_reglas_H": (d.get("procesado") or "") < REGLAS_H,
        "tokens": sum(((d.get("llm") or {}).get(k) or 0) for k in ("tokens_entrada", "tokens_salida", "tokens_razonamiento")),
    })
    razones, humanas, parciales = [], [], []

    # 1. correspondencia con el PDF
    candidatos = por_md5.get(d.get("md5"), [])
    nombre = _nfc(d.get("nombre_archivo"))
    elegido = next((c for c in candidatos if _nfc(c[0].name) == nombre), candidatos[0] if candidatos else None)
    if elegido is None:
        fila["pdf"] = ""
        mismos = por_nombre.get(nombre, [])
        razones.append("ningún PDF de Datos/ tiene este contenido (md5)"
                       + (f"; existe un PDF con el mismo nombre pero otro contenido" if mismos else ""))
        if mismos:
            humanas.append("PDF con el mismo nombre y contenido distinto: confirmar si se reemplazó el archivo")
        fila.update(categoria="incompatible", razones="; ".join(razones), revision="humana" if humanas else "automática",
                    motivo_revision="; ".join(humanas))
        return fila
    acto, sops = elegido
    fila["pdf"] = str(acto.relative_to(DATOS_DIR))
    if _nfc(acto.name) != nombre:
        humanas.append(f"mismo contenido con otro nombre ({acto.name})")
    doc, ocr_faltante = unir(acto, sops)
    fila["nombre_coincide"] = _nfc(acto.name) == nombre
    fila["paginas_coinciden"] = d.get("paginas") == doc.n_paginas
    fila["escaneado"] = doc.escaneado
    if not fila["paginas_coinciden"]:
        razones.append(f"páginas distintas ({d.get('paginas')} guardadas, {doc.n_paginas} en el PDF)")
    if ocr_faltante:
        humanas.append("escaneado sin transcripción guardada: las citas no se pueden comprobar sin OCR")

    # 2. integridad
    estructura_actual = isinstance(e.get("permisos"), list)
    fila["estructura"] = "actual" if estructura_actual else "anterior (sin lista de permisos)"
    faltan = faltantes_esquema(e) if estructura_actual else ["estructura plana: datos del permiso en el acto"]
    fila["campos_faltantes"] = ", ".join(faltan)
    try:
        ExtraccionActo.model_validate(e)
        fila["esquema_actual"] = True
    except Exception:
        fila["esquema_actual"] = False
    if not estructura_actual:
        razones.append("estructura de un esquema abandonado (sin permisos ni bloques)")
        fila.update(categoria="incompatible", razones="; ".join(razones), revision="automática")
        return fila
    sin_naturaleza = sum(1 for o in e.get("obligaciones") or [] if "naturaleza" not in o)
    fila["obligaciones"] = len(e.get("obligaciones") or [])
    fila["obligaciones_sin_naturaleza"] = sin_naturaleza
    if "acto_general_subasta" not in e:
        titulo = ((e.get("titulo_acto") or {}).get("valor") or "")
        if RE_SUBASTA.search(titulo):
            humanas.append("falta la marca de resolución general de subasta y el título habla de subasta/proceso")
        parciales.append("sin marca acto_general_subasta (se asumiría individual)")
    if sin_naturaleza:
        parciales.append(f"{sin_naturaleza} obligación(es) sin naturaleza (H.26)")

    # 3. evidencias con el verificador actual
    try:
        ver = verificar(e, doc, matriz)
    except Exception as exc:
        razones.append(f"el verificador actual no puede leerla ({type(exc).__name__}: {exc})")
        fila.update(categoria="incompatible", razones="; ".join(razones), revision="automática")
        return fila
    con_valor = campos_con_valor(e)
    no_aparece = [(h.ambito, h.campo) for h in ver.hallazgos if h.mensaje == "La cita no aparece en el documento"]
    sin_cita = [(h.ambito, h.campo) for h in ver.hallazgos if h.mensaje == "El valor no trae cita de respaldo"]
    fuera_cita = [(h.ambito, h.campo) for h in ver.hallazgos
                  if h.nivel == "revisar" and ("no aparece en la cita" in h.mensaje or "no coincide con la cita" in h.mensaje)]
    conteo = ver.conteo()
    fila.update({"campos_con_valor": len(con_valor), "citas_no_encontradas": len(no_aparece),
                 "sin_cita": len(sin_cita), "valor_fuera_de_cita": len(fuera_cita),
                 "campos_revisar": conteo["revisar"], "avisos": conteo["aviso"]})
    proporcion_no = (len(no_aparece) / len(con_valor)) if con_valor and not ocr_faltante else 0
    fila["proporcion_citas_no_encontradas"] = round(proporcion_no, 3)
    ident = {c: ver.estado("acto", c) for c in ("tipo_acto", "numero_acto", "fecha_acto", "accion_acto")}
    fila["identificacion"] = " ".join(f"{c.split('_')[0]}={v}" for c, v in ident.items())
    archivo_aviso = [h.mensaje for h in ver.hallazgos if h.ambito == "acto" and "nombre del archivo" in h.mensaje]
    if archivo_aviso:
        humanas.append("número/año del acto no coincide con el nombre del archivo (H.30: confirmar el acto)")
    notas = []
    if not ocr_faltante:
        texto = " ".join(doc.paginas)
        if ("acto", "numero_acto") in no_aparece:
            # en escaneados el número suele venir en un sello separado: la cita no es literal pero el valor sí está
            num = re.sub(r"\D", "", str((e.get("numero_acto") or {}).get("valor") or "")).lstrip("0")
            if num and re.search(rf"(?<!\d)0*{num}(?!\d)", texto):
                notas.append("cita del número no literal; el número sí aparece en el PDF")
                if not re.search(rf"(?<!\d)0*{num}(?!\d)", acto.stem):
                    humanas.append("número del acto: cita no literal y distinto del nombre del archivo")
            else:
                razones.append("el número del acto no aparece en el PDF")
        if ("acto", "fecha_acto") in no_aparece:
            valor = str((e.get("fecha_acto") or {}).get("valor") or "")
            del_nombre = fecha_del_nombre(acto.stem)
            if del_nombre and del_nombre == valor:
                notas.append("cita de la fecha no literal; coincide con el nombre del archivo")
            else:
                humanas.append(f"fecha del acto {valor or 'vacía'}: cita no literal"
                               + (f" y el nombre del archivo dice {del_nombre}" if del_nombre else ""))
        if proporcion_no >= 0.5:
            razones.append(f"{proporcion_no:.0%} de las citas no aparecen en el PDF")
    fila["notas"] = "; ".join(notas)

    # 4. reglas actuales: registros y comparación con la v3
    try:
        registros = construir_registros({**d, "_doc": doc}, ver, matriz.registro)
        fila.update(id_acto=registros.id_acto, filas_01=len(registros.ingreso), filas_02=len(registros.obligaciones))
    except Exception as exc:
        registros = None
        razones.append(f"las reglas actuales no pueden construir sus filas ({type(exc).__name__}: {exc})")
    fila["en_v3"] = bool(registros and registros.id_acto in v3_por_acto)
    if registros and fila["en_v3"]:
        comparados, iguales, notas = comparar_v3(registros, v3_por_acto[registros.id_acto])
        fila.update(v3_comparados=comparados, v3_iguales=iguales,
                    v3_coincidencia=round(iguales / comparados, 3) if comparados else "",
                    v3_diferencias=", ".join(notas))

    # 5. condiciones de extracción
    if d.get("version_instrucciones") != VERSION_ACTUAL:
        parciales.append(f"instrucciones anteriores (p{d.get('version_instrucciones')}, sin reglas H de Oscar)")
    elif fila["antes_reglas_H"]:
        parciales.append("generada antes de las reglas H")
    if d.get("reduccion"):
        try:
            r = reducir(doc)
            actual = {"proporcion": round(r.proporcion, 3), "completas": r.paginas_completas,
                      "extracto": r.paginas_extracto, "omitidas": r.paginas_omitidas}
            fila["texto_enviado"] = "igual al actual" if actual == d["reduccion"] else "distinto del actual"
        except Exception as exc:
            fila["texto_enviado"] = f"no comparable ({type(exc).__name__})"
        if not fila["texto_enviado"].startswith("igual al actual"):
            parciales.append("el texto reducido enviado difiere del que se enviaría hoy")
    else:
        fila["texto_enviado"] = "texto completo (sin reducción)"
    condicion = ""
    if d.get("version_instrucciones") == VERSION_ACTUAL and (d.get("procesado") or "") < CAMBIO_TEXTO:
        fila["texto_enviado"] += "; anterior al último cambio del armado (bloque de pistas no verificable)"
        condicion = ("texto completo, sin reducción ni pistas" if not d.get("reduccion")
                     else "texto reducido igual; bloque de pistas por reglas no verificable")
    fila["condicion_no_verificada"] = condicion

    # clasificación
    if razones:
        categoria = "incompatible"
    elif parciales:
        categoria = "parcialmente reutilizable"
    else:
        categoria = "compatible"
    # campos que requieren revisión o re-extracción en una parcial
    if categoria == "parcialmente reutilizable":
        afectados = set()
        if d.get("version_instrucciones") != VERSION_ACTUAL or fila["antes_reglas_H"]:
            afectados |= {"expediente (H.23)", "situación de bloques (H.24)", "naturaleza de obligaciones (H.26)",
                          "rótulo de versiones (H.32)", "marca de subasta general (H.31)"}
        fila["campos_a_revisar"] = "; ".join(sorted(afectados))
    fila.update(categoria=categoria, razones="; ".join(razones + parciales),
                revision="humana" if humanas else "automática", motivo_revision="; ".join(humanas))
    return fila


def main() -> None:
    SALIDA.mkdir(exist_ok=True)
    print("Indexando PDF de Datos/ (md5, actos y soportes)…")
    indice = indice_pdf()
    matriz = cargar_matriz()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        import openpyxl
        wb = openpyxl.load_workbook(MATRIZ_PATH, read_only=True, data_only=True)
    v3_por_acto = defaultdict(list)
    for f in evaluar._leer_hoja(wb["01_Ingreso"]):
        v3_por_acto[f["id_acto"]].append(f)

    filas = []
    respuestas = sorted(CACHE_DIR.glob("*.json"))
    for n, ruta in enumerate(respuestas, 1):
        print(f"[{n}/{len(respuestas)}] {ruta.name[:90]}")
        filas.append(auditar(ruta, indice, matriz, v3_por_acto))

    # por documento: ¿tiene alguna respuesta compatible?
    por_doc = defaultdict(list)
    for f in filas:
        por_doc[f.get("pdf") or f"(sin PDF) {f.get('archivo')}"].append(f)
    orden = {"compatible": 0, "parcialmente reutilizable": 1, "incompatible": 2}
    for doc, fs in por_doc.items():
        nivel = min(orden[f["categoria"]] for f in fs)  # la mejor categoría; entre iguales, la más reciente
        mejor = max((f for f in fs if orden[f["categoria"]] == nivel), key=lambda f: f.get("procesado") or "")
        for f in fs:
            f["respuestas_del_documento"] = len(fs)
            f["mejor_del_documento"] = mejor["categoria"]
            f["redundante"] = f is not mejor and orden[mejor["categoria"]] <= orden[f["categoria"]]

    columnas = ["categoria", "revision", "motivo_revision", "razones", "campos_a_revisar", "notas",
                "condicion_no_verificada", "archivo", "pdf", "respuesta",
                "version", "procesado", "modelo", "antes_reglas_H", "texto_enviado", "estructura", "esquema_actual",
                "campos_faltantes", "nombre_coincide", "paginas_coinciden", "escaneado", "soportes", "campos_con_valor",
                "citas_no_encontradas", "proporcion_citas_no_encontradas", "sin_cita", "valor_fuera_de_cita",
                "campos_revisar", "avisos", "identificacion", "obligaciones", "obligaciones_sin_naturaleza", "id_acto",
                "filas_01", "filas_02", "en_v3", "v3_comparados", "v3_iguales", "v3_coincidencia", "v3_diferencias",
                "respuestas_del_documento", "mejor_del_documento", "redundante", "tokens", "md5"]
    with (SALIDA / "auditoria_respuestas.csv").open("w", encoding="utf-8-sig", newline="") as archivo:
        w = csv.DictWriter(archivo, fieldnames=columnas, delimiter=";", extrasaction="ignore")
        w.writeheader()
        for f in sorted(filas, key=lambda f: (orden[f["categoria"]], f.get("pdf") or "", f.get("procesado") or "")):
            w.writerow({c: f.get(c, "") for c in columnas})
    (SALIDA / "auditoria_respuestas.json").write_text(json.dumps(filas, ensure_ascii=False, indent=1, default=str),
                                                      encoding="utf-8")
    c = Counter(f["categoria"] for f in filas)
    print(f"\n{len(filas)} respuestas: {dict(c)}")
    print(f"Documentos: {len(por_doc)}; mejor respuesta por documento: "
          f"{dict(Counter(fs[0]['mejor_del_documento'] for fs in por_doc.values()))}")
    print(f"Informe: {SALIDA}")


if __name__ == "__main__":
    main()
