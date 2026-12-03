"""Paso determinístico antes de la IA: detectar datos con reglas y reducir el texto.

1. `datos_deterministicos`: lo que tiene formato fijo se saca con expresiones regulares
   (número y fecha del encabezado, título, expedientes, NIT, CCTR, rangos en MHz, montos,
   frases de firmeza, actos citados en la parte resolutiva), cada dato con su página.
2. `reducir`: se arma un texto más corto conservando la numeración ORIGINAL de páginas,
   para que el verificador siga comprobando las citas contra el PDF real:
   - páginas completas: encabezado (1-2), toda la parte resolutiva (desde RESUELVE hasta
     "comuníquese / notifíquese / cúmplase"), firmas y expediente, constancias y soportes,
     y páginas de anexos con frecuencias, montos u obligaciones;
   - considerandos: resumen extractivo, es decir, solo las oraciones LITERALES que contienen
     datos clave (actos, expedientes, MHz, firmeza, montos, solicitudes). No se parafrasea:
     cualquier frase que la IA cite sigue existiendo tal cual en el PDF;
   - el resto se marca como omitido, con su rango de páginas.

Se usa un resumen por reglas y no un resumidor genérico (LexRank, TextRank) porque en textos
jurídicos los datos importantes son números, fechas y referencias, que esos métodos suelen
descartar por no ser "oraciones centrales".
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from src.pdf_texto import DocumentoPDF

MESES = "enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|setiembre|octubre|noviembre|diciembre"
RE_ENCABEZADO = re.compile(
    rf"RESOLUCI[ÓO]N\s+(?:N[ÚU]MERO|No\.?|N°|Nº)?\s*([0-9][0-9.\s]{{0,8}}[0-9]|[0-9])\s+DE[L]?\s+"
    rf"(\d{{1,2}})?\s*(?:DE\s+)?({MESES})?\s*(?:DE[L]?\s+)?(\d{{4}})", re.I)
RE_TITULO = re.compile(r"((?:Por (?:la|medio de la) cual)[^\n].{20,600}?)(?:\n\s*\n|EL (?:MINISTR|VICEMINISTR|DIRECT|SUBDIRECT)|LA (?:MINISTR|VICEMINISTR|DIRECT|SUBDIRECT))",
                       re.I | re.S)
RE_EXPEDIENTE = re.compile(r"expediente[s]?\s*(?:No\.?|n[úu]mero|c[óo]digo|con c[óo]digo)?\s*[:.]?\s*(\d{4,9})", re.I)
RE_NIT = re.compile(r"NIT\.?\s*(?:No\.?|n[úu]mero)?\s*[:.]?\s*(\d{3}\.?\d{3}\.?\d{3}\s*-?\s*\d?)", re.I)
RE_CCTR = re.compile(r"(?:CCTR|cuadro de caracter[íi]sticas t[ée]cnicas de la red)\D{0,40}?(\d{4,6})", re.I)
RE_MHZ = re.compile(r"(\d{3,4}(?:[.,]\d+)?)\s*MHz\s*(?:a|al|hasta|-|–|y)\s*(\d{3,4}(?:[.,]\d+)?)\s*MHz", re.I)
RE_MONTO = re.compile(r"\$\s?\d{1,3}(?:[.,]\d{3}){2,}(?:[.,]\d{1,2})?")
RE_FIRMEZA = re.compile(r"[^.\n]{0,160}(?:quedando en firme|qued[óo] en firme|qued[óo] ejecutoriad|cobr[óo] firmeza|"
                        r"constancia de ejecutoria|fecha de ejecutoria)[^.\n]{0,160}", re.I)
RE_ACTO = re.compile(r"Resoluci[óo]n(?:es)?\s+(?:MinTIC\s+)?(?:N[úu]mero|No\.?|N°)?\s*(\d{2,6})\s+de(?:l)?\s+"
                     rf"(?:\d{{1,2}}\s+de\s+(?:{MESES})\s+de\s+)?(\d{{4}})", re.I)
RE_RESUELVE = re.compile(r"\bR\s?E\s?S\s?U\s?E\s?L\s?V\s?E\s?:?")
RE_CIERRE = re.compile(r"(COMUN[ÍI]QUESE|NOTIF[ÍI]QUESE|PUBL[ÍI]QUESE)[^\n]{0,40}(C[ÚU]MPLASE)?", re.I)

# oraciones de los considerandos que se conservan en el resumen extractivo
CLAVES_CONSIDERANDOS = re.compile(
    r"MHz|expediente|en firme|ejecutori|firmeza|CCTR|\$\s?\d|recurso de reposici|solicit|otorg|renov|"
    r"cesi[óo]n|devoluci|modific|revoc|refarming|reorganiz|obligaci[óo]n|localidad|segmento|frecuencia|"
    r"estaci[óo]n|\bEB\b|actualizaci[óo]n tecnol|cobertura|vereda|corregimiento|centro poblado|carretera|"
    r"sede|proyecto|anexo|tabla|plazo|contraprestaci|pecuniari|garant|\(\d+\)|"
    r"Resoluci[óo]n\s+(?:N[úu]mero|No\.?)?\s*\d{2,6}\s+de", re.I)
# línea de tabla con datos (código, cantidad, MHz, monto) aunque no forme oración
LINEA_TABLA = re.compile(r"^\s*(?:\d{1,4}\s+\S|.*\b\d{4,9}\b.*(?:MHz|\$)|.*expediente\s*\d)", re.I)
CLAVES_ANEXO = re.compile(r"MHz|\$\s?\d|obligaci|localidad|sede|carretera|estaci[óo]n|total|cantidad|plazo", re.I)
MAX_PAGINAS_ANEXO = 15
MAX_ORACIONES_PAGINA = 15
MIN_PAGINAS_REDUCIR = 13  # los documentos cortos van completos: reducirlos casi no ahorra
PROPORCION_PAGINA_COMPLETA = 0.85  # si el 85 % de las oraciones son clave, la página va completa


@dataclass
class Reduccion:
    texto: str
    paginas_completas: list[int] = field(default_factory=list)
    paginas_extracto: list[int] = field(default_factory=list)
    paginas_omitidas: list[int] = field(default_factory=list)
    caracteres_original: int = 0

    @property
    def caracteres(self) -> int:
        return len(self.texto)

    @property
    def proporcion(self) -> float:
        return self.caracteres / self.caracteres_original if self.caracteres_original else 1.0


def _oraciones(texto: str) -> list[str]:
    plano = re.sub(r"[ \t]+", " ", texto)
    plano = re.sub(r"(?<![.:;\-])\n(?!\s*\n)", " ", plano)  # une líneas partidas dentro de una oración
    return [o.strip() for o in re.split(r"(?<=[.;:])\s+(?=[A-ZÁÉÍÓÚÑ0-9“\"(])", plano) if o.strip()]


def _limites_acto(doc: DocumentoPDF) -> tuple[int | None, int]:
    """(página de RESUELVE, última página del acto) con índices desde 1, sin contar soportes."""
    etiquetas = doc.etiquetas or [None] * doc.n_paginas
    propias = [i for i, e in enumerate(etiquetas, 1) if e is None] or list(range(1, doc.n_paginas + 1))
    if not propias:
        return None, 0
    resuelve = next((i for i in propias if RE_RESUELVE.search(doc.paginas[i - 1])), None)
    fin = propias[-1]
    if resuelve:
        cierre = next((i for i in propias if i >= resuelve and RE_CIERRE.search(doc.paginas[i - 1])), None)
        if cierre:
            fin = min(cierre + 1, propias[-1])  # firmas y expediente suelen ir justo después
    return resuelve, fin


def datos_deterministicos(doc: DocumentoPDF) -> dict:
    """Datos de formato fijo con su página. No decide nada: la IA y el verificador los confirman."""
    resuelve, fin = _limites_acto(doc)
    datos: dict[str, list] = {k: [] for k in ("encabezado", "titulo", "expedientes", "nit", "cctr", "rangos_mhz",
                                              "montos_resolutiva", "firmeza", "actos_citados_resolutiva")}
    vistos = set()

    def agregar(clave, valor, pagina):
        if (clave, valor) not in vistos:
            vistos.add((clave, valor))
            datos[clave].append((valor, pagina))

    for n, texto in enumerate(doc.paginas, 1):
        if n <= 2 and not datos["encabezado"]:
            m = RE_ENCABEZADO.search(texto)
            if m:
                agregar("encabezado", re.sub(r"\s+", " ", m.group(0)).strip(), n)
            t = RE_TITULO.search(texto)
            if t:
                agregar("titulo", re.sub(r"\s+", " ", t.group(1)).strip()[:500], n)
        for m in RE_EXPEDIENTE.finditer(texto):
            agregar("expedientes", m.group(1), n)
        for m in RE_NIT.finditer(texto):
            agregar("nit", re.sub(r"\s", "", m.group(1)), n)
        for m in RE_CCTR.finditer(texto):
            agregar("cctr", m.group(1), n)
        for m in RE_FIRMEZA.finditer(texto):
            agregar("firmeza", re.sub(r"\s+", " ", m.group(0)).strip(), n)
        en_resolutiva = resuelve is not None and n >= resuelve
        if en_resolutiva or (doc.etiquetas and doc.etiquetas[n - 1]):
            for m in RE_MHZ.finditer(texto):
                agregar("rangos_mhz", f"{m.group(1)}–{m.group(2)} MHz", n)
        if en_resolutiva and n <= fin:
            for m in RE_MONTO.finditer(texto):
                agregar("montos_resolutiva", m.group(0), n)
            for m in RE_ACTO.finditer(texto):
                agregar("actos_citados_resolutiva", f"{m.group(1)}/{m.group(2)}", n)
    return datos


def bloque_datos(datos: dict) -> str:
    """Texto para la IA con los datos detectados por reglas."""
    nombres = {
        "encabezado": "Encabezado", "titulo": "Título", "expedientes": "Expedientes mencionados",
        "nit": "NIT", "cctr": "CCTR", "rangos_mhz": "Rangos en MHz (parte resolutiva y soportes)",
        "montos_resolutiva": "Montos en la parte resolutiva", "firmeza": "Frases de firmeza o ejecutoria",
        "actos_citados_resolutiva": "Actos citados en la parte resolutiva",
    }
    lineas = []
    for clave, nombre in nombres.items():
        valores = datos.get(clave) or []
        if valores:
            muestra = "; ".join(f"{v} (p. {p})" for v, p in valores[:25])
            extra = f" … y {len(valores) - 25} más" if len(valores) > 25 else ""
            lineas.append(f"- {nombre}: {muestra}{extra}")
    if not lineas:
        return ""
    return ("DATOS DETECTADOS POR REGLAS (sin IA). Son una ayuda: confírmalos en el texto y cítalos del documento. "
            "Si el documento dice otra cosa, prevalece el documento. Que un dato aparezca aquí no significa que "
            "pertenezca a este acto (puede ser un antecedente citado).\n" + "\n".join(lineas) + "\n\n")


def reducir(doc: DocumentoPDF) -> Reduccion:
    etiquetas = doc.etiquetas or [None] * doc.n_paginas
    if doc.n_paginas < MIN_PAGINAS_REDUCIR:
        return Reduccion(doc.texto_marcado(), list(range(1, doc.n_paginas + 1)), [], [], len(doc.texto_marcado()))
    resuelve, fin = _limites_acto(doc)
    completas: set[int] = {1, 2, fin, fin - 1} if doc.n_paginas > 1 else {1}
    if resuelve:
        completas |= set(range(resuelve, fin + 1))
    else:  # sin RESUELVE identificable (OCR deficiente, contrato): no se arriesga, va completo
        completas |= set(range(1, doc.n_paginas + 1))
    for n, texto in enumerate(doc.paginas, 1):
        if etiquetas[n - 1] or RE_FIRMEZA.search(texto) or RE_EXPEDIENTE.search(texto) and n > fin:
            completas.add(n)
    # anexos del propio PDF después del cierre del acto: páginas con datos, hasta un máximo
    anexos = [n for n in range(fin + 1, doc.n_paginas + 1) if not etiquetas[n - 1]]
    con_datos = [n for n in anexos if CLAVES_ANEXO.search(doc.paginas[n - 1])]
    completas |= set(con_datos[:MAX_PAGINAS_ANEXO])
    completas = {n for n in completas if 1 <= n <= doc.n_paginas}

    partes, extracto, omitidas = [], [], []
    pendientes_omitidas: list[int] = []

    def volcar_omitidas():
        if pendientes_omitidas:
            a, b = pendientes_omitidas[0], pendientes_omitidas[-1]
            partes.append(f"<<<PÁGINA{'S' if a != b else ''} {a}{'-' + str(b) if a != b else ''} OMITIDA{'S' if a != b else ''}: "
                          "sin datos clave según las reglas>>>")
            omitidas.extend(pendientes_omitidas)
            pendientes_omitidas.clear()

    for n, texto in enumerate(doc.paginas, 1):
        etiqueta = etiquetas[n - 1]
        if n in completas:
            volcar_omitidas()
            partes.append(f"<<<PÁGINA {n}{' — SOPORTE ' + etiqueta if etiqueta else ''}>>>\n{texto.strip()}")
            continue
        es_considerando = resuelve is not None and n < resuelve
        oraciones = _oraciones(texto) if es_considerando else []
        claves = [o for o in oraciones if CLAVES_CONSIDERANDOS.search(o)]
        tabla = [l.strip() for l in texto.splitlines() if es_considerando and LINEA_TABLA.match(l)
                 and not any(l.strip() in o for o in claves)]
        if oraciones and len(claves) / len(oraciones) >= PROPORCION_PAGINA_COMPLETA:
            volcar_omitidas()
            partes.append(f"<<<PÁGINA {n}>>>\n{texto.strip()}")
            completas.add(n)
            continue
        claves = claves[:MAX_ORACIONES_PAGINA] + tabla[:20]
        if claves:
            volcar_omitidas()
            extracto.append(n)
            partes.append(f"<<<PÁGINA {n} — EXTRACTO LITERAL (solo oraciones con datos clave)>>>\n"
                          + "\n".join(claves))
        else:
            pendientes_omitidas.append(n)
    volcar_omitidas()
    texto = "\n".join(partes)
    return Reduccion(texto, sorted(completas), extracto, omitidas, len(doc.texto_marcado()))
