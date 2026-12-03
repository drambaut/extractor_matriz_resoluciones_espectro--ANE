"""Verificaciones automáticas sobre lo que propone la IA.

Las reglas NO extraen datos: comprueban que cada valor
  1) tiene una cita que existe de verdad en el PDF (en la página indicada),
  2) aparece dentro de su cita,
  3) tiene un formato válido y pertenece al catálogo de la matriz,
  4) es coherente con los demás (FDD con dos tramos, MHz dentro de la banda,
     total = pecuniaria + obligaciones, fechas en orden, número vs. nombre del archivo…),
  5) no deja por fuera rangos de frecuencia de la parte resolutiva.

Además hace correcciones seguras y las deja anotadas: normalizar un valor de
catálogo, corregir la página de una cita y re-emparejar tramos FDD según la
separación dúplex de la banda (hoja 06).

Niveles: "ok", "aviso" (probablemente bien, conviene mirar) y "revisar" (no
se pudo confirmar: una persona debe contrastarlo con el PDF).
"""
from __future__ import annotations

import copy
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date

from src.esquema import CAMPOS_ACTO, CAMPOS_OBLIGACION, CAMPOS_PERMISO, CAMPOS_SEGMENTO
from src.matriz import Matriz
from src.pdf_texto import DocumentoPDF

ORDEN_NIVEL = {"ok": 0, "aviso": 1, "revisar": 2}

CAMPOS_NUMERO = {
    "inferior_1_mhz", "superior_1_mhz", "inferior_2_mhz", "superior_2_mhz", "mhz_declarados",
    "contraprestacion_total_cop", "contraprestacion_pecuniaria_cop", "obligaciones_hacer_cop",
    "cantidad_comprometida", "valor_obligacion_cop",
}
CAMPOS_FECHA = {"fecha_acto", "fecha_ejecutoria", "fecha_efectos", "inicio_permiso", "fin_permiso"}
CAMPOS_CODIGO = {"numero_acto", "expediente", "nit", "referencia_cctr", "acto_relacionado"}
CAMPOS_TEXTO = {"razon_social"}
CAMPOS_OBLIGATORIOS_ACTO = {"tipo_acto", "numero_acto", "fecha_acto", "accion_acto", "aspecto_afectado"}
ACCIONES_CON_VALORES = {"Otorga", "Renueva"}

# Límites aproximados de cada banda IMT en Colombia (MHz), para detectar rangos mal leídos.
RANGOS_BANDA = {
    "700 MHz": (698, 806),
    "850 MHz": (824, 894),
    "1900 MHz": (1850, 1990),
    "AWS": (1710, 2200),
    "2500 MHz": (2500, 2690),
    "3500 MHz": (3300, 3800),
}

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]

# Palabras del título -> acción esperada (en orden de prioridad).
TITULO_ACCION = [
    ("recurso de reposicion", "Resuelve recurso"),
    ("revoca", "Otro"),
    ("cesion", "Cede"),
    ("devolucion", "Devuelve"),
    ("renueva", "Renueva"),
    ("otorga", "Otorga"),
    ("modific", "Modifica"),
    ("reorganiz", "Modifica"),
]

# Fragmento de la razón social -> sigla esperada en `operador` (el primero que aparezca).
RAZON_OPERADOR = [
    ("union temporal colombia movil - etb", "UT TIGO-ETB"),
    ("union temporal colombia movil-etb", "UT TIGO-ETB"),
    ("union temporal", "UT TIGO-MOVISTAR"),
    ("comcel", "CLARO"),
    ("comunicacion celular", "CLARO"),
    ("colombia telecomunicaciones", "MOVISTAR"),
    ("telefonica", "MOVISTAR"),
    ("colombia movil", "TIGO"),
    ("partners telecom", "WOM"),
    ("avantel", "AVANTEL"),
    ("directv", "DIRECTV"),
    ("une epm", "UNE"),
    ("telecall", "TELECALL"),
]

# Un número seguido de una unidad de tiempo es un plazo, no una cantidad comprometida
# ("40 días hábiles" del refarming de 05297/2024).
PLAZO_TEXTO = r"(?:dias?|semanas?|mes(?:es)?|anos?|horas?)"
NATURALEZAS_SIN_VALOR = {"reconocimiento", "cumplimiento", "modalidad_sujeta_a_aprobacion", "historica_revocada",
                         "tecnica_administrativa"}

LIMITES = ("inferior_1_mhz", "superior_1_mhz", "inferior_2_mhz", "superior_2_mhz")

# Objeto de la obligación -> unidades coherentes (convención F.20)
UNIDAD_POR_OBJETO = [
    ("Localidad", ("Localidades",)),
    ("Sede educativa", ("Sedes",)),
    ("Carretera", ("Secciones de carretera", "km")),
    ("Estación base", ("Estaciones",)),
    ("Enlace", ("Enlaces",)),
]


@dataclass
class Hallazgo:
    nivel: str
    ambito: str  # "acto", "permiso 1", "permiso 1 · segmento 2", "obligación 3"
    campo: str
    mensaje: str


@dataclass
class Verificacion:
    extraccion: dict  # copia con correcciones (catálogo normalizado, página corregida, FDD re-emparejado)
    hallazgos: list[Hallazgo] = field(default_factory=list)

    def agregar(self, nivel: str, ambito: str, campo: str, mensaje: str) -> None:
        self.hallazgos.append(Hallazgo(nivel, ambito, campo, mensaje))

    def estado(self, ambito: str, campo: str) -> str:
        niveles = [h.nivel for h in self.hallazgos if h.ambito == ambito and h.campo == campo]
        return max(niveles, key=ORDEN_NIVEL.get, default="ok")

    def conteo(self) -> dict[str, int]:
        claves = {}
        for h in self.hallazgos:
            claves[(h.ambito, h.campo)] = max(claves.get((h.ambito, h.campo), "ok"), h.nivel, key=ORDEN_NIVEL.get)
        return {n: sum(1 for v in claves.values() if v == n) for n in ("aviso", "revisar")}


# ---------------------------------------------------------------- utilidades

def normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFKC", texto).replace("­", "")
    texto = re.sub(r"-\s*\n\s*", "", texto)  # palabras partidas al final de línea
    texto = "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")
    texto = texto.lower()
    texto = re.sub(r"[“”«»\"]", '"', texto)
    texto = re.sub(r"[‘’´`]", "'", texto)
    texto = re.sub(r"[–—]", "-", texto)
    return re.sub(r"\s+", " ", texto).strip()


def a_numero(valor) -> float | None:
    if valor is None:
        return None
    if isinstance(valor, (int, float)):
        return float(valor)
    texto = str(valor).strip().replace(" ", "").replace("$", "")
    try:
        return float(texto)
    except ValueError:
        pass
    try:  # formato colombiano 1.234.567,89
        return float(texto.replace(".", "").replace(",", "."))
    except ValueError:
        return None


_UNIDADES = {"un": 1, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7,
             "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15,
             "dieciseis": 16, "diecisiete": 17, "dieciocho": 18, "diecinueve": 19, "veinte": 20, "veintiun": 21,
             "veintiuno": 21, "veintiuna": 21, "veintidos": 22, "veintitres": 23, "veinticuatro": 24,
             "veinticinco": 25, "veintiseis": 26, "veintisiete": 27, "veintiocho": 28, "veintinueve": 29}
_DECENAS = {"treinta": 30, "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "setenta": 70, "ochenta": 80,
            "noventa": 90}
_CENTENAS = {"cien": 100, "ciento": 100, "doscientos": 200, "doscientas": 200, "trescientos": 300,
             "trescientas": 300, "cuatrocientos": 400, "cuatrocientas": 400, "quinientos": 500, "quinientas": 500}


def _numeros_en_letras(texto: str) -> set[float]:
    """Cantidades escritas en letras ('doce localidades', 'ciento veinte sedes'), hasta 599."""
    palabras = re.findall(r"[a-z]+", normalizar(texto))
    hallados, i = set(), 0
    while i < len(palabras):
        total, j = 0, i
        if palabras[j] in _CENTENAS:
            total += _CENTENAS[palabras[j]]; j += 1
        if j < len(palabras) and palabras[j] in _DECENAS:
            total += _DECENAS[palabras[j]]; j += 1
            if j + 1 < len(palabras) and palabras[j] == "y" and palabras[j + 1] in _UNIDADES:
                total += _UNIDADES[palabras[j + 1]]; j += 2
        elif j < len(palabras) and palabras[j] in _UNIDADES:
            total += _UNIDADES[palabras[j]]; j += 1
        if j > i:
            hallados.add(float(total)); i = j
        else:
            i += 1
    return hallados


def numeros_en_texto(texto: str) -> set[float]:
    candidatos = _numeros_en_letras(texto)
    for token in re.findall(r"\d[\d.,]*", texto):
        token = token.rstrip(".,")
        variantes = {
            re.sub(r"[.,]", "", token),
            token.replace(".", "").replace(",", "."),
            token.replace(",", ""),
            token,
        }
        for v in variantes:
            try:
                candidatos.add(float(v))
            except ValueError:
                pass
    return candidatos


def a_fecha(valor) -> date | None:
    if isinstance(valor, date):
        return valor
    try:
        return date.fromisoformat(str(valor)[:10])
    except (TypeError, ValueError):
        return None


def digitos(texto) -> str:
    return re.sub(r"\D", "", str(texto or ""))


def _sin_separadores(texto: str) -> str:
    return re.sub(r"(?<=\d)\s*[.,\-\s]\s*(?=\d)", "", texto)


def _vacio(dato: dict) -> bool:
    return dato.get("valor") in (None, "")


# ------------------------------------------------------------- verificación

class _Verificador:
    def __init__(self, extraccion: dict, doc: DocumentoPDF, matriz: Matriz):
        self.v = Verificacion(copy.deepcopy(extraccion))
        self.doc = doc
        self.matriz = matriz
        self.paginas = [normalizar(p) for p in doc.paginas]
        self.texto_total = " ".join(self.paginas)
        self.sin_texto = doc.escaneado and not doc.transcrito
        self._fdd_pareado = False

    # --- cita -------------------------------------------------------------
    def _verificar_cita(self, ambito: str, campo: str, dato: dict) -> None:
        if self.sin_texto:
            return  # se avisa una sola vez a nivel de documento
        cita = dato.get("cita")
        if not cita:
            if campo == "duplexacion" and dato.get("valor") == "FDD" and self._fdd_pareado:
                self.v.agregar("aviso", ambito, campo, "FDD deducido de los dos tramos pareados (sin cita propia)")
            else:
                self.v.agregar("revisar", ambito, campo, "El valor no trae cita de respaldo")
            return
        cita_n = normalizar(cita)
        pagina = dato.get("pagina")
        if pagina and 1 <= pagina <= len(self.paginas) and cita_n in self.paginas[pagina - 1]:
            return
        encontradas = [i for i, p in enumerate(self.paginas, 1) if cita_n in p]
        if encontradas:
            self.v.agregar("aviso", ambito, campo, f"Cita encontrada en p. {encontradas[0]}, no en p. {pagina}; se corrige")
            dato["pagina"] = encontradas[0]
            return
        fragmentos = [f.strip() for f in re.split(r"\.\.\.|…|\[\.\.\.\]", cita_n) if len(f.strip()) >= 15]
        if len(fragmentos) > 1 and all(f in self.texto_total for f in fragmentos):
            self.v.agregar("aviso", ambito, campo, "Cita formada por fragmentos unidos (no literal continua)")
            return
        palabras = [w for w in re.findall(r"\w+", cita_n) if len(w) >= 3]
        alcance = self.paginas[pagina - 1] if pagina and 1 <= pagina <= len(self.paginas) else self.texto_total
        if palabras:
            presentes = set(re.findall(r"\w+", alcance))
            cobertura = sum(w in presentes for w in palabras) / len(palabras)
            if cobertura >= 0.9:
                self.v.agregar("aviso", ambito, campo, f"Cita aproximada, no literal ({cobertura:.0%} de las palabras)")
                return
        self.v.agregar("revisar", ambito, campo, "La cita no aparece en el documento")

    # --- valor dentro de la cita / formato ---------------------------------
    def _verificar_valor(self, ambito: str, campo: str, dato: dict) -> None:
        valor = dato.get("valor")
        cita = normalizar(dato.get("cita") or "")

        if campo in self.matriz.catalogos:
            opciones = self.matriz.catalogos[campo]
            if valor not in opciones:
                equivalente = next((o for o in opciones if normalizar(o) == normalizar(valor)), None)
                if equivalente:
                    dato["valor"] = equivalente
                else:
                    self.v.agregar("revisar", ambito, campo, f"'{valor}' no está en el catálogo de {campo}")
            return  # los valores de catálogo están normalizados: no se buscan literalmente

        if campo in CAMPOS_NUMERO:
            numero = a_numero(valor)
            if numero is None:
                self.v.agregar("revisar", ambito, campo, f"'{valor}' no es un número válido")
            elif cita and not any(abs(numero - c) < 0.01 for c in numeros_en_texto(dato.get("cita") or "")):
                nivel = "aviso" if campo == "mhz_declarados" else "revisar"  # dato auxiliar, no va a la matriz
                self.v.agregar(nivel, ambito, campo, f"El número {valor} no aparece en la cita")
        elif campo in CAMPOS_FECHA:
            fecha = a_fecha(valor)
            if fecha is None:
                self.v.agregar("revisar", ambito, campo, f"'{valor}' no es una fecha AAAA-MM-DD válida")
            elif cita and not self._fecha_en_cita(fecha, cita):
                self.v.agregar("revisar", ambito, campo, f"La fecha {valor} no coincide con la cita")
        elif campo in CAMPOS_CODIGO:
            if campo == "nit" and not re.fullmatch(r"\d{3}\.\d{3}\.\d{3}-\d", str(valor)):
                self.v.agregar("aviso", ambito, campo, f"NIT con formato inusual o sin dígito de verificación: '{valor}'")
            grupos = re.findall(r"\d+", str(valor))
            clave = (grupos[0].lstrip("0") if campo in ("numero_acto", "referencia_cctr", "acto_relacionado") and grupos
                     else digitos(valor))
            if cita and clave and clave not in _sin_separadores(cita):
                self.v.agregar("revisar", ambito, campo, f"'{valor}' no aparece en la cita")
        elif campo in CAMPOS_TEXTO:
            if cita and normalizar(valor) not in cita:
                self.v.agregar("aviso", ambito, campo, "El texto no aparece literal en la cita")

    @staticmethod
    def _fecha_en_cita(fecha: date, cita: str) -> bool:
        if str(fecha.year) not in cita:
            return False
        mes_ok = (re.search(rf"\b{MESES[fecha.month - 1][:3]}", cita)  # "julio" o abreviado "jul"
                  or re.search(rf"[/\-.]0?{fecha.month}[/\-.]", cita))
        dia_ok = re.search(rf"(?<!\d)0?{fecha.day}(?!\d)", cita) or (fecha.day == 1 and "primero" in cita)
        return bool(mes_ok and dia_ok)

    def _verificar_campo(self, ambito: str, campo: str, dato: dict) -> None:
        if _vacio(dato):
            return
        self._verificar_cita(ambito, campo, dato)
        self._verificar_valor(ambito, campo, dato)

    # --- documento ---------------------------------------------------------
    def ejecutar(self) -> Verificacion:
        e = self.v.extraccion
        if self.sin_texto:
            self.v.agregar("aviso", "acto", "documento",
                           "PDF escaneado: las citas no se pueden comprobar automáticamente; contrastar todos los campos")
        elif self.doc.transcrito:
            self.v.agregar("aviso", "acto", "documento",
                           "PDF escaneado: las citas se verificaron contra la transcripción automática (OCR), "
                           "no contra la imagen; confirmar números y fechas en el PDF")

        for campo in CAMPOS_ACTO:
            self._verificar_campo("acto", campo, e[campo])
        for campo in CAMPOS_OBLIGATORIOS_ACTO:
            if _vacio(e[campo]):
                self.v.agregar("revisar", "acto", campo, "Campo obligatorio vacío")
        if not e["permisos"]:
            self.v.agregar("revisar", "acto", "permisos", "No se identificó ningún permiso afectado")

        self._coherencia_acto(e)
        for i, permiso in enumerate(e["permisos"], 1):
            self._verificar_permiso(f"permiso {i}", permiso, e)
        self._completitud_rangos(e)
        for i, obl in enumerate(e["obligaciones"], 1):
            ambito = f"obligación {i}"
            for campo in CAMPOS_OBLIGACION:
                self._verificar_campo(ambito, campo, obl[campo])
            if not _vacio(obl["cantidad_comprometida"]) and _vacio(obl["unidad"]):
                self.v.agregar("revisar", ambito, "unidad", "Hay cantidad pero no unidad")
            objeto, unidad = obl["objeto_obligacion"].get("valor"), obl["unidad"].get("valor")
            esperadas = next((u for clave, u in UNIDAD_POR_OBJETO if objeto and objeto.startswith(clave)), None)
            if objeto == "Localidad" and unidad == "Estaciones":
                # convención v3 (01212/03315): EB para centros poblados; los objetivos van en la descripción
                self.v.agregar("aviso", ambito, "unidad",
                               "Localidad medida en Estaciones: válido solo si el acto cuenta EB; "
                               "describir los objetivos geográficos")
            elif unidad and esperadas and unidad not in esperadas:
                self.v.agregar("revisar", ambito, "unidad",
                               f"La unidad '{unidad}' no corresponde al objeto '{objeto}' (se espera {' o '.join(esperadas)})")
            self._obligacion_revision_v3(ambito, obl)
        # fecha_efectos solo se usa para el inicio de un estado de espectro: si el acto no deja bloques
        # vigentes, una diferencia en ese dato no afecta la matriz y queda como aviso
        if not any(s["situacion"] == "vigente_tras_acto" for p in e["permisos"] for s in p["segmentos"]):
            for h in self.v.hallazgos:
                if h.campo == "fecha_efectos" and h.nivel == "revisar":
                    h.nivel = "aviso"
        return self.v

    def _obligacion_revision_v3(self, ambito: str, obl: dict) -> None:
        """Reglas del correo de revisión v3: plazos ≠ cantidades; garantías y modalidades sin valor OH."""
        cantidad = obl["cantidad_comprometida"]
        n = a_numero(cantidad.get("valor"))
        if n is not None:
            cita = normalizar(cantidad.get("cita") or "")
            numero = f"{n:g}"
            if re.search(rf"(?<![\d.,]){re.escape(numero)}\)?\s*(?:\([^)]*\)\s*)?{PLAZO_TEXTO}\b", cita):
                # corrección segura: el valor se retira y queda la explicación
                cantidad["valor"] = None
                self.v.agregar("revisar", ambito, "cantidad_comprometida",
                               f"{numero} es un plazo según la cita, no una cantidad comprometida: se deja vacía. "
                               "Registrar el plazo en plazo_segun_acto")
            elif obl["unidad"].get("valor") in (None, "Otra"):
                self.v.agregar("aviso", ambito, "unidad",
                               "Cantidad con unidad 'Otra' o vacía: confirmar que la fuente la mide así "
                               "(localidades, estaciones, sedes, secciones o km)")
        if n == 1 and obl.get("naturaleza") == "tecnica_administrativa":
            # convención v3: cantidad 1 = un entregable (plan, informe); no acredita ejecución
            for h in self.v.hallazgos:
                if h.ambito == ambito and h.campo == "cantidad_comprometida" and "no aparece en la cita" in h.mensaje:
                    h.nivel = "aviso"
                    h.mensaje = "Cantidad 1 = un entregable (convención v3); no acredita ejecución"
        elif n == 1 and obl["unidad"].get("valor") in ("Localidades", "Estaciones", "Sedes"):
            # fila por localidad o sede: la cita nombra el sitio y la cantidad 1 queda implícita
            for h in self.v.hallazgos:
                if h.ambito == ambito and h.campo == "cantidad_comprometida" and "no aparece en la cita" in h.mensaje:
                    h.nivel = "aviso"
                    h.mensaje = "Cantidad 1 = el sitio que nombra la cita (fila por localidad o sede)"
        descripcion = normalizar(obl["descripcion_obligacion"].get("valor") or "")
        valor = a_numero(obl["valor_obligacion_cop"].get("valor"))
        if valor is not None and re.search(r"\bgarantia|poliza|\bamparo", descripcion):
            self.v.agregar("revisar", ambito, "valor_obligacion_cop",
                           "Valor en una obligación sobre garantías: una garantía no es un valor remuneratorio de OH")
        naturaleza = obl.get("naturaleza")
        if valor is not None and naturaleza in NATURALEZAS_SIN_VALOR:
            self.v.agregar("aviso", ambito, "valor_obligacion_cop",
                           f"Valor en una fila de naturaleza '{naturaleza}': no es un compromiso nuevo; no sumar "
                           "con la contraprestación ni con otras versiones")

    def _coherencia_acto(self, e: dict) -> None:
        nombre = self.doc.ruta.name
        numero = digitos(e["numero_acto"].get("valor")).lstrip("0")
        if numero and numero not in [n.lstrip("0") for n in re.findall(r"\d+", nombre)]:
            self.v.agregar("aviso", "acto", "numero_acto",
                           f"El número {e['numero_acto']['valor']} no coincide con el nombre del archivo")
        fecha_acto = a_fecha(e["fecha_acto"].get("valor"))
        anios = [int(a) for a in re.findall(r"(?<!\d)((?:19|20)\d\d)(?!\d)", nombre)]
        if fecha_acto and anios and fecha_acto.year not in anios:
            self.v.agregar("aviso", "acto", "fecha_acto", f"El año {fecha_acto.year} no coincide con el nombre del archivo")

        titulo = normalizar(e["titulo_acto"].get("valor") or "")
        accion = e["accion_acto"].get("valor")
        esperada = next((a for clave, a in TITULO_ACCION if clave in titulo), None)
        if titulo and accion and esperada and esperada != accion:
            self.v.agregar("aviso", "acto", "accion_acto",
                           f"El título sugiere '{esperada}' pero se clasificó como '{accion}'")

        total = a_numero(e["contraprestacion_total_cop"].get("valor"))
        pecuniaria = a_numero(e["contraprestacion_pecuniaria_cop"].get("valor"))
        hacer = a_numero(e["obligaciones_hacer_cop"].get("valor"))
        if None not in (total, pecuniaria, hacer) and abs(total - (pecuniaria + hacer)) > 1:
            self.v.agregar("revisar", "acto", "contraprestacion_total_cop",
                           f"Total ({total:,.2f}) ≠ pecuniaria + obligaciones de hacer ({pecuniaria + hacer:,.2f})")
        elif total is not None and (pecuniaria is None or hacer is None):
            self.v.agregar("aviso", "acto", "contraprestacion_total_cop", "Hay total pero falta algún componente")
        for c in ("contraprestacion_total_cop", "contraprestacion_pecuniaria_cop", "obligaciones_hacer_cop"):
            if a_numero(e[c].get("valor")) == 0:
                self.v.agregar("aviso", "acto", c, "Valor cero: solo se registra si el acto lo acredita expresamente; "
                                                   "un dato desconocido se deja vacío")
        if accion and accion not in ACCIONES_CON_VALORES:
            for c in ("contraprestacion_total_cop", "contraprestacion_pecuniaria_cop", "obligaciones_hacer_cop"):
                if not _vacio(e[c]):
                    self.v.agregar("aviso", "acto", c,
                                   f"Valor económico en un acto '{accion}': confirmar que ESTE acto lo fija y no solo lo cita")

        segmentos = [s for p in e["permisos"] for s in p["segmentos"]]
        vigentes = [s for s in segmentos if s["situacion"] == "vigente_tras_acto"]
        if accion in ("Otorga", "Renueva", "Cede") and not vigentes:
            self.v.agregar("revisar", "acto", "segmentos", f"Acto '{accion}' sin bloques de frecuencia vigentes")
        if accion == "Devuelve" and not any(s["situacion"] == "devuelto" for s in segmentos):
            self.v.agregar("revisar", "acto", "segmentos", "Devolución sin bloque devuelto identificado")

    def _verificar_permiso(self, ambito: str, p: dict, e: dict) -> None:
        for campo in CAMPOS_PERMISO:
            self._verificar_campo(ambito, campo, p[campo])
        if _vacio(p["operador"]):
            self.v.agregar("revisar", ambito, "operador", "Campo obligatorio vacío")
        for campo in ("razon_social", "nit", "expediente"):
            if _vacio(p[campo]):
                self.v.agregar("aviso", ambito, campo, "Campo vacío")

        razon = normalizar(p["razon_social"].get("valor") or "")
        operador = p["operador"].get("valor")
        esperado = next((sigla for clave, sigla in RAZON_OPERADOR if clave in razon), None)
        if razon and operador and esperado and esperado != operador:
            self.v.agregar("revisar", ambito, "operador",
                           f"La razón social sugiere '{esperado}' pero el operador es '{operador}'")
        expediente = p["expediente"].get("valor")
        if expediente and not re.fullmatch(r"\d+", str(expediente).replace(".", "").strip()):
            self.v.agregar("revisar", ambito, "expediente",
                           f"Expediente con formato inusual o varios expedientes: '{expediente}'")

        inicio, fin = a_fecha(p["inicio_permiso"].get("valor")), a_fecha(p["fin_permiso"].get("valor"))
        if inicio and fin and fin <= inicio:
            self.v.agregar("revisar", ambito, "fin_permiso", "fin_permiso no es posterior a inicio_permiso")
        ejecutoria, fecha_acto = a_fecha(p["fecha_ejecutoria"].get("valor")), a_fecha(e["fecha_acto"].get("valor"))
        if ejecutoria and fecha_acto and ejecutoria < fecha_acto:
            self.v.agregar("revisar", ambito, "fecha_ejecutoria", "La ejecutoria es anterior a la expedición del acto")
        elif ejecutoria and fecha_acto and ejecutoria == fecha_acto:
            self.v.agregar("revisar", ambito, "fecha_ejecutoria",
                           "La ejecutoria coincide con la expedición: confirmar que no se sustituyó por la fecha de "
                           "expedición o firma")
        if e["accion_acto"].get("valor") == "Renueva" and not (inicio or fin or not _vacio(p["duracion_permiso"])):
            self.v.agregar("aviso", ambito, "duracion_permiso", "Renovación sin vigencia ni duración identificada")

        self._emparejar_fdd(ambito, p)
        for j, seg in enumerate(p["segmentos"], 1):
            self._verificar_segmento(f"{ambito} · segmento {j}", seg)

    # --- FDD ---------------------------------------------------------------
    def _emparejar_fdd(self, ambito: str, p: dict) -> None:
        """Re-empareja tramos FDD por la separación dúplex de la banda (convención B.5)."""
        grupos: dict[tuple, list[dict]] = {}
        for seg in p["segmentos"]:
            banda = seg["banda"].get("valor")
            if banda in self.matriz.separacion_duplex and seg["duplexacion"].get("valor") in ("FDD", None):
                grupos.setdefault((seg["situacion"], banda), []).append(seg)

        vacio = {"valor": None, "cita": None, "pagina": None, "ubicacion": None}
        nuevos_por_grupo = {}
        for (situacion, banda), segs in grupos.items():
            separaciones = self.matriz.separacion_duplex[banda]

            def bien_pareado(s):
                i1, s1, i2, s2 = (a_numero(s[c].get("valor")) for c in LIMITES)
                return None not in (i1, s1, i2, s2) and any(
                    abs((i2 - i1) - g) < 0.01 and abs((s2 - s1) - g) < 0.01 for g in separaciones)

            if all(bien_pareado(s) for s in segs):
                continue
            tramos = []  # (inferior Campo, superior Campo)
            for s in segs:
                for t in ("1", "2"):
                    if not _vacio(s[f"inferior_{t}_mhz"]) and not _vacio(s[f"superior_{t}_mhz"]):
                        tramos.append((s[f"inferior_{t}_mhz"], s[f"superior_{t}_mhz"]))
            if any(a_numero(i["valor"]) is None or a_numero(s["valor"]) is None for i, s in tramos):
                continue  # valores no numéricos: lo marcará la verificación del segmento
            tramos.sort(key=lambda t: a_numero(t[0]["valor"]))
            usados, nuevos = set(), []
            for i, (inf, sup) in enumerate(tramos):
                if i in usados:
                    continue
                a, b = a_numero(inf["valor"]), a_numero(sup["valor"])
                pareja = next((j for j, (i2, s2) in enumerate(tramos) if j not in usados and j != i and any(
                    abs(a_numero(i2["valor"]) - a - g) < 0.01 and abs(a_numero(s2["valor"]) - b - g) < 0.01
                    for g in separaciones)), None)
                usados.add(i)
                base = copy.deepcopy(segs[0])
                base["inferior_1_mhz"], base["superior_1_mhz"] = inf, sup
                if pareja is not None:
                    usados.add(pareja)
                    base["inferior_2_mhz"], base["superior_2_mhz"] = tramos[pareja]
                    if _vacio(base["duplexacion"]):
                        base["duplexacion"] = {**vacio, "valor": "FDD"}
                else:
                    base["inferior_2_mhz"], base["superior_2_mhz"] = dict(vacio), dict(vacio)
                base["mhz_declarados"] = dict(vacio)
                nuevos.append(base)
            nuevos_por_grupo[(situacion, banda)] = nuevos

        if nuevos_por_grupo:
            resto = [s for s in p["segmentos"] if (s["situacion"], s["banda"].get("valor")) not in nuevos_por_grupo]
            p["segmentos"] = resto + [s for v in nuevos_por_grupo.values() for s in v]
            bandas = ", ".join(sorted({b for _, b in nuevos_por_grupo}))
            self.v.agregar("aviso", ambito, "segmentos",
                           f"Tramos FDD re-emparejados por la separación dúplex de la banda (hoja 06): {bandas}")

    def _completitud_rangos(self, e: dict) -> None:
        """Detecta omisiones: rangos 'X MHz a Y MHz' de la parte resolutiva que no quedaron en ningún segmento."""
        if self.sin_texto:
            return
        texto = " ".join(self.doc.paginas)
        inicio = texto.find("RESUELVE")  # en mayúsculas: el título suele decir "se resuelve" en minúsculas
        if inicio < 0:
            return
        resolutiva = normalizar(texto[inicio:])
        patron = r"(\d{3,4}(?:[.,]\d+)?)\s*mhz\s*(?:a|al|hasta|-)\s*(\d{3,4}(?:[.,]\d+)?)\s*mhz"
        en_pdf = {(a_numero(a), a_numero(b)) for a, b in re.findall(patron, resolutiva)}
        extraidos = set()
        for p in e["permisos"]:
            for seg in p["segmentos"]:
                for t in ("1", "2"):
                    inf = a_numero(seg[f"inferior_{t}_mhz"].get("valor"))
                    sup = a_numero(seg[f"superior_{t}_mhz"].get("valor"))
                    if inf is not None and sup is not None:
                        extraidos.add((inf, sup))
        faltantes = sorted(r for r in en_pdf if None not in r and r not in extraidos)
        if faltantes:
            rangos = ", ".join(f"{a:g}-{b:g}" for a, b in faltantes)
            self.v.agregar("revisar", "acto", "segmentos",
                           f"Rangos en la parte resolutiva que no se extrajeron: {rangos} MHz")

    def _verificar_segmento(self, ambito: str, seg: dict) -> None:
        self._fdd_pareado = not _vacio(seg["inferior_2_mhz"]) and not _vacio(seg["superior_2_mhz"])
        if seg["situacion"] not in ("vigente_tras_acto", "devuelto", "mencionado"):
            self.v.agregar("aviso", ambito, "situacion", f"Situación desconocida: '{seg['situacion']}'")
        for campo in CAMPOS_SEGMENTO:
            self._verificar_campo(ambito, campo, seg[campo])
        if seg["situacion"] == "mencionado":
            return

        lim = {c: a_numero(seg[c].get("valor")) for c in LIMITES}
        dup = seg["duplexacion"].get("valor")
        banda = seg["banda"].get("valor")
        if lim["inferior_1_mhz"] is None or lim["superior_1_mhz"] is None:
            self.v.agregar("revisar", ambito, "inferior_1_mhz", "Faltan los límites del primer tramo")
        for t in ("1", "2"):
            inf, sup = lim[f"inferior_{t}_mhz"], lim[f"superior_{t}_mhz"]
            if inf is not None and sup is not None and inf >= sup:
                self.v.agregar("revisar", ambito, f"superior_{t}_mhz", f"Tramo {t}: el límite inferior no es menor que el superior")
        tiene_tramo_2 = lim["inferior_2_mhz"] is not None or lim["superior_2_mhz"] is not None
        if dup == "FDD" and not tiene_tramo_2:
            self.v.agregar("revisar", ambito, "inferior_2_mhz", "FDD sin el segundo tramo pareado")
        if dup == "TDD" and tiene_tramo_2:
            self.v.agregar("revisar", ambito, "inferior_2_mhz", "TDD no debe tener segundo tramo")
        if banda in RANGOS_BANDA:
            bajo, alto = RANGOS_BANDA[banda]
            fuera = [v for v in lim.values() if v is not None and not (bajo - 1 <= v <= alto + 1)]
            if fuera:
                self.v.agregar("revisar", ambito, "banda", f"Frecuencias {fuera} fuera del rango de {banda} ({bajo}-{alto} MHz)")

        anchos = [
            lim[f"superior_{t}_mhz"] - lim[f"inferior_{t}_mhz"]
            for t in ("1", "2")
            if lim[f"inferior_{t}_mhz"] is not None and lim[f"superior_{t}_mhz"] is not None
        ]
        declarados = a_numero(seg["mhz_declarados"].get("valor"))
        if declarados and anchos and not any(abs(declarados - x) < 0.01 for x in (sum(anchos), anchos[0])):
            self.v.agregar("aviso", ambito, "mhz_declarados",
                           f"El acto dice {declarados:g} MHz pero los rangos suman {sum(anchos):g} MHz")


def verificar(extraccion: dict, doc: DocumentoPDF, matriz: Matriz) -> Verificacion:
    return _Verificador(extraccion, doc, matriz).ejecutar()
