"""Escribe los registros en una COPIA de la matriz, sin dañar nada más del archivo.

Edita directamente el XML de las hojas 01_Ingreso y 02_Obligaciones_Hacer dentro
del .xlsx (con lxml). El resto del archivo se copia byte por byte: hojas,
fórmulas, listas desplegables, validaciones y metadatos de SharePoint quedan
intactos. Las celdas conservan el formato que ya tienen en la matriz.

Reglas:
- La matriz original no se toca: la primera vez se crea la copia. El original
  queda como referencia para comparar lo que hizo la persona con lo que hizo la IA.
- Se llenan las filas preformateadas vacías (la matriz trae 500 por hoja).
- Filas protegidas: todas las que trae la matriz base (v3 revisada por el equipo),
  tengan o no la marca de extracción automática. Nunca se vacían, reemplazan ni
  cierran. Un acto que ya está en la base no se vuelve a escribir: lo que el
  documento aporte se devuelve como complemento propuesto (CSV) para revisión
  documental, sin sobrescribir correcciones.
- Las filas que escribió la herramienta en corridas anteriores sobre la copia sí
  se reemplazan al reprocesar el acto: no se duplican.
- Filas hechas a mano en la copia después de la base: tampoco se tocan.
- Cierres de estado (fin_estado_exclusivo) propuestos por actos nuevos: se
  aplican solo a filas de la herramienta no protegidas; los demás se devuelven
  para el registro (CSV).
- Excel recalcula las fórmulas (03_Base_Calculada, controles) al abrir la copia.
"""
from __future__ import annotations

import re
from copy import deepcopy
import shutil
import unicodedata
import zipfile
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path, PurePosixPath

from lxml import etree

from src.matriz import HOJA_INGRESO, HOJA_OBLIGACIONES, Matriz
from src.registros import MARCA_AUTOMATICA, Registros

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
M = "{%s}" % NS["m"]
EPOCA_EXCEL = date(1899, 12, 30)


class ErrorMatriz(RuntimeError):
    pass


@dataclass
class ResultadoEscritura:
    ruta: Path
    actos_escritos: list[str] = field(default_factory=list)
    actos_omitidos: dict[str, str] = field(default_factory=dict)  # id_acto -> motivo
    filas_01: int = 0
    filas_02: int = 0
    cierres_aplicados: list[dict] = field(default_factory=list)
    cierres_pendientes: list[dict] = field(default_factory=list)  # filas hechas a mano: solo propuesta
    actos_retirados: list[str] = field(default_factory=list)  # filas de la IA quitadas por documento bloqueado
    complementos: list[dict] = field(default_factory=list)  # datos que un acto de la base podría completar


def _letra(indice: int) -> str:
    letras = ""
    indice += 1
    while indice:
        indice, resto = divmod(indice - 1, 26)
        letras = chr(65 + resto) + letras
    return letras


def _rutas_hojas(z: zipfile.ZipFile) -> dict[str, str]:
    libro = etree.fromstring(z.read("xl/workbook.xml"))
    rels = etree.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    destino = {r.get("Id"): r.get("Target") for r in rels}
    rutas = {}
    for hoja in libro.find("m:sheets", NS):
        objetivo = destino[hoja.get(f"{{{NS_R}}}id")]
        rutas[hoja.get("name")] = objetivo.lstrip("/") if objetivo.startswith("/") else str(PurePosixPath("xl") / objetivo)
    return rutas


def _textos_compartidos(z: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in z.namelist():
        return []
    raiz = etree.fromstring(z.read("xl/sharedStrings.xml"))
    return ["".join(si.itertext()) for si in raiz.findall("m:si", NS)]


class _Hoja:
    """Acceso a las celdas de una hoja por fila y columna (letra)."""

    def __init__(self, xml: bytes, columnas: list[str], compartidos: list[str]):
        self.raiz = etree.fromstring(xml)
        self.columnas = columnas
        self.compartidos = compartidos
        self.filas: dict[int, etree._Element] = {
            int(f.get("r")): f for f in self.raiz.find("m:sheetData", NS).findall("m:row", NS)
        }

    def celda(self, fila: int, columna: str) -> etree._Element:
        letra = _letra(self.columnas.index(columna))
        ref = f"{letra}{fila}"
        nodo_fila = self.filas[fila]
        existente = nodo_fila.find(f"m:c[@r='{ref}']", NS)
        if existente is not None:
            return existente
        # la fila no traía esa celda: se crea en orden, con el estilo de la fila 2
        nueva = etree.SubElement(nodo_fila, f"{M}c", r=ref)
        modelo = self.filas[2].find(f"m:c[@r='{letra}2']", NS)
        if modelo is not None and modelo.get("s"):
            nueva.set("s", modelo.get("s"))
        celdas = sorted(nodo_fila.findall("m:c", NS), key=lambda c: _col_num(c.get("r")))
        for c in celdas:
            nodo_fila.remove(c)
        nodo_fila.extend(celdas)
        return nueva

    def leer(self, fila: int, columna: str):
        c = self.celda(fila, columna)
        tipo = c.get("t")
        if tipo == "inlineStr":
            return "".join(c.find("m:is", NS).itertext())
        v = c.find("m:v", NS)
        if v is None or v.text is None:
            return None
        if tipo == "s":
            return self.compartidos[int(v.text)]
        return v.text

    def escribir(self, fila: int, columna: str, valor) -> None:
        c = self.celda(fila, columna)
        for hijo in list(c):
            c.remove(hijo)
        c.attrib.pop("t", None)
        if valor is None or valor == "":
            return
        if isinstance(valor, bool):
            valor = str(valor)
        if isinstance(valor, date):
            etree.SubElement(c, f"{M}v").text = str((valor - EPOCA_EXCEL).days)
        elif isinstance(valor, (int, float)):
            etree.SubElement(c, f"{M}v").text = repr(float(valor)) if isinstance(valor, float) and not valor.is_integer() \
                else str(int(valor))
        else:
            c.set("t", "inlineStr")
            t = etree.SubElement(etree.SubElement(c, f"{M}is"), f"{M}t")
            t.text = str(valor)
            t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")

    def vaciar(self, fila: int) -> None:
        for columna in self.columnas:
            self.escribir(fila, columna, None)

    def filas_con_dato(self) -> list[int]:
        return [n for n in sorted(self.filas) if n >= 2 and self.leer(n, self.columnas[0]) not in (None, "")]

    def filas_libres(self) -> list[int]:
        return [n for n in sorted(self.filas) if n >= 2 and self.leer(n, self.columnas[0]) in (None, "")]

    def ampliar(self, hasta: int) -> None:
        """Agrega filas preformateadas hasta la fila `hasta`, copiando la última (estilos y fórmulas).

        Solo para hojas cuyas fórmulas propias dependen de su fila (02_Obligaciones_Hacer): las referencias
        relativas a la última fila pasan a la fila nueva y los rangos fijos de la hoja ($A$2:$A$<última>) se
        extienden en todas las filas. También se extienden las validaciones y la dimensión de la hoja.
        """
        ultima = max(self.filas)
        if hasta <= ultima:
            return
        rango_viejo = re.compile(rf"(\$[A-Z]+\$2:\$[A-Z]+\$){ultima}(?!\d)")
        for fila in self.filas.values():  # rangos fijos de esta misma hoja (sin nombre de hoja delante)
            for f in fila.iter(f"{M}f"):
                if f.text:
                    f.text = re.sub(r"(?<![!'])" + rango_viejo.pattern, rf"\g<1>{hasta}", f.text)
        modelo = self.filas[ultima]
        datos = self.raiz.find("m:sheetData", NS)
        refs = re.compile(rf"(?<![\$A-Za-z!'])([A-Z]{{1,3}}){ultima}(?!\d)")
        for n in range(ultima + 1, hasta + 1):
            nueva = deepcopy(modelo)
            nueva.set("r", str(n))
            for c in nueva.findall("m:c", NS):
                c.set("r", re.sub(r"\d+$", str(n), c.get("r")))
                # la última fila puede traer datos: se deja solo el formato y la fórmula
                for hijo in list(c):
                    if hijo.tag != f"{M}f":
                        c.remove(hijo)
                c.attrib.pop("t", None)
                f = c.find("m:f", NS)
                if f is not None and f.text:
                    f.text = refs.sub(rf"\g<1>{n}", f.text)
            datos.append(nueva)
            self.filas[n] = nueva
        dim = self.raiz.find("m:dimension", NS)
        if dim is not None:
            dim.set("ref", re.sub(rf"(\D){ultima}$", rf"\g<1>{hasta}", dim.get("ref")))
        for dv in self.raiz.iter(f"{M}dataValidation"):
            dv.set("sqref", re.sub(rf"(:[A-Z]+){ultima}\b", rf"\g<1>{hasta}", dv.get("sqref")))

    def xml(self) -> bytes:
        return etree.tostring(self.raiz, xml_declaration=True, encoding="UTF-8", standalone=True)


def _col_num(ref: str) -> int:
    letras = re.match(r"[A-Z]+", ref).group(0)
    n = 0
    for ch in letras:
        n = n * 26 + ord(ch) - 64
    return n


def _nfc(texto: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", texto)).strip()


def _es_automatica(observaciones) -> bool:
    return MARCA_AUTOMATICA in str(observaciones or "")


def _recalcular_al_abrir(xml: bytes) -> bytes:
    raiz = etree.fromstring(xml)
    calc = raiz.find("m:calcPr", NS)
    if calc is None:
        calc = etree.SubElement(raiz, f"{M}calcPr")
    calc.set("fullCalcOnLoad", "1")
    return etree.tostring(raiz, xml_declaration=True, encoding="UTF-8", standalone=True)


def _vacio(valor) -> bool:
    return valor is None or (isinstance(valor, str) and not valor.strip())


def _igual(a, b) -> bool:
    if isinstance(a, date) or isinstance(b, date):
        return str(a)[:10] == str(b)[:10]
    try:
        return abs(float(a) - float(b)) < 0.01
    except (TypeError, ValueError):
        return _clave_texto(a) == _clave_texto(b)


def _clave_texto(v) -> str:
    """Texto sin tildes, puntuación ni mayúsculas: 'S.A. - COMCEL' y 'S.A. COMCEL' no son una discrepancia."""
    sin_tildes = "".join(c for c in unicodedata.normalize("NFKD", str(v)) if not unicodedata.combining(c))
    return re.sub(r"[\W_]+", "", sin_tildes).lower()


def proponer_complementos(reg: Registros, base_01: list[dict], base_02: list[dict]) -> list[dict]:
    """Compara un acto ya registrado en la base con lo extraído del documento.

    No escribe nada: devuelve, campo por campo, lo que la base tiene vacío y el documento
    trae (complemento) y lo que difiere (discrepancia, a decidir contra la fuente). Las filas
    se emparejan por bloque de frecuencias; si no hay bloque, por permiso.
    """
    from src.registros import tramos
    propuestas = []
    omitir = {"id_registro", "id_acto", "id_obligacion", "observaciones", "estado_revision", "responsable_revision",
              "id_segmento", "pagina_soporte", "pagina_articulo", "archivo_pdf", "archivo_soporte"}

    def comparar(hoja, id_base, base, nueva):
        for col, valor in nueva.items():
            if col in omitir or _vacio(valor):
                continue
            actual = base.get(col)
            if _vacio(actual):
                tipo = "complemento: la base está vacía"
            elif not _igual(actual, valor):
                tipo = "discrepancia: decidir contra la fuente (no se sobrescribe)"
            else:
                continue
            propuestas.append({"id_acto": reg.id_acto, "hoja": hoja, "id_base": id_base, "campo": col,
                               "valor_base": actual, "valor_documento": valor, "tipo": tipo, "archivo": reg.archivo})

    filas_base = [f for f in base_01 if f.get("id_acto") == reg.id_acto]
    for fila in reg.ingreso:
        v = fila.valores
        par = (next((b for b in filas_base if v.get("inferior_1_mhz") is not None and tramos(b) == tramos(v)), None)
               or next((b for b in filas_base if b.get("inferior_1_mhz") is None and v.get("inferior_1_mhz") is None
                        and str(b.get("expediente") or "") == str(v.get("expediente") or "")), None))
        if par is None:
            propuestas.append({"id_acto": reg.id_acto, "hoja": HOJA_INGRESO, "id_base": None, "campo": "(fila)",
                               "valor_base": None, "valor_documento": f"{v.get('expediente')} {tramos(v)}",
                               "tipo": "fila sin par en la base: posible bloque o permiso no registrado",
                               "archivo": reg.archivo})
        else:
            comparar(HOJA_INGRESO, par.get("id_registro"), par, v)
    obl_base = [o for o in base_02 if o.get("id_acto") == reg.id_acto]
    for obl in reg.obligaciones:
        v = obl.valores
        par = next((o for o in obl_base if o.get("tipo_obligacion") == v.get("tipo_obligacion")
                    and o.get("objeto_obligacion") == v.get("objeto_obligacion")
                    and o.get("unidad") == v.get("unidad")), None)
        if par is None:
            propuestas.append({"id_acto": reg.id_acto, "hoja": HOJA_OBLIGACIONES, "id_base": None, "campo": "(fila)",
                               "valor_base": None,
                               "valor_documento": f"{v.get('tipo_obligacion')} / {v.get('objeto_obligacion')}: "
                                                  f"{str(v.get('descripcion_obligacion') or '')[:200]}",
                               "tipo": "obligación sin par en la base: verificar si falta registrarla",
                               "archivo": reg.archivo})
        else:
            comparar(HOJA_OBLIGACIONES, par.get("id_obligacion"), par, v)
    return propuestas


def escribir_en_matriz(registros: list[Registros], matriz: Matriz, origen: Path, destino: Path,
                       cierres: list[dict] | None = None, respetar_manuales: bool = True,
                       archivos_bloqueados: list[str] | None = None) -> ResultadoEscritura:
    bloqueo = destino.parent / f"~${destino.name}"
    if bloqueo.exists():
        raise ErrorMatriz(f"La copia de la matriz está abierta en Excel ({destino.name}). Ciérrala y vuelve a correr.")
    if not destino.exists():
        shutil.copy2(origen, destino)

    with zipfile.ZipFile(destino) as z:
        rutas = _rutas_hojas(z)
        compartidos = _textos_compartidos(z)
        h01 = _Hoja(z.read(rutas[HOJA_INGRESO]), matriz.columnas_ingreso, compartidos)
        h02 = _Hoja(z.read(rutas[HOJA_OBLIGACIONES]), matriz.columnas_obligaciones, compartidos)
        libro_xml = z.read("xl/workbook.xml")

    resultado = ResultadoEscritura(destino)
    obs_01, obs_02 = "observaciones", "observaciones"

    # 0. filas protegidas: los actos de la v3 y los que Oscar corrigió en su revisión (ver
    #    matriz.actos_protegidos). Las filas de la herramienta que nadie tocó se regeneran.
    from src.matriz import actos_protegidos
    from src.config import MATRIZ_PATH
    protegidos = actos_protegidos() if Path(origen).resolve() == MATRIZ_PATH.resolve() else None
    base_01 = [dict(f) for f in matriz.registro]
    base_02 = [dict(o) for o in matriz.registro_obligaciones]
    if protegidos is not None:
        base_01 = [f for f in base_01 if f.get("id_acto") in protegidos]
        base_02 = [o for o in base_02 if o.get("id_acto") in protegidos]
    protegidas_01 = {str(f.get("id_registro")) for f in base_01}
    protegidas_02 = {str(o.get("id_obligacion")) for o in base_02}
    actos_base = {f.get("id_acto") for f in base_01} | {o.get("id_acto") for o in base_02}

    def protegida(hoja, n) -> bool:
        clave = str(hoja.leer(n, hoja.columnas[0]))
        return clave in (protegidas_01 if hoja is h01 else protegidas_02)

    from src.config import ACTOS_REGENERAR  # solo para la prueba contra la revisión de Oscar

    def reemplazable(hoja, n, obs) -> bool:
        if hoja.leer(n, "id_acto") in ACTOS_REGENERAR:
            return True
        return not protegida(hoja, n) and (not respetar_manuales or _es_automatica(hoja.leer(n, obs)))

    # 1. qué actos se escriben: los de la base no se tocan (se proponen complementos);
    #    los hechos a mano en la copia tampoco
    a_mano = ({h01.leer(n, "id_acto") for n in h01.filas_con_dato()
               if not protegida(h01, n) and not _es_automatica(h01.leer(n, obs_01))
               and h01.leer(n, "id_acto") not in ACTOS_REGENERAR}
              if respetar_manuales else set())
    actos = []
    for reg in registros:
        if reg.id_acto in actos_base:
            resultado.actos_omitidos[reg.id_acto] = ("ya está en la matriz base: no se sobrescribe; "
                                                     "complementos propuestos en complementos_propuestos.csv")
            resultado.complementos += proponer_complementos(reg, base_01, base_02)
        elif reg.id_acto in a_mano:
            resultado.actos_omitidos[reg.id_acto] = "ya está registrado a mano en la copia; no se modifica"
        else:
            actos.append(reg)
    ids = {r.id_acto for r in actos}

    # 2. se vacían las filas de la herramienta que ya había en la copia para esos actos
    for hoja, obs in ((h01, obs_01), (h02, obs_02)):
        for n in hoja.filas_con_dato():
            if hoja.leer(n, "id_acto") in ids and reemplazable(hoja, n, obs):
                hoja.vaciar(n)

    # 2a. un id nuevo no puede repetir uno existente (p. ej. otro archivo del mismo acto)
    for hoja, filas in ((h01, [f for r in actos for f in r.ingreso]), (h02, [f for r in actos for f in r.obligaciones])):
        ocupados = {str(hoja.leer(n, hoja.columnas[0])) for n in hoja.filas_con_dato()}
        for f in filas:
            if str(f.valores.get(hoja.columnas[0])) in ocupados:
                raise ErrorMatriz(f"El identificador {f.valores.get(hoja.columnas[0])} ya existe en la copia. "
                                  "No se escribe para no duplicar ni pisar un registro.")

    # 2b. documentos bloqueados (escaneos ilegibles): no pueden quedar filas de la IA hechas con ellos
    bloqueados = {_nfc(a) for a in archivos_bloqueados or []}
    if bloqueados:
        ids_bloqueados = set()
        for n in h01.filas_con_dato():
            archivo = _nfc(str(h01.leer(n, "archivo_pdf") or "").split(";")[0].strip())
            if archivo in bloqueados and reemplazable(h01, n, obs_01):
                ids_bloqueados.add(h01.leer(n, "id_acto"))
                h01.vaciar(n)
        for n in h02.filas_con_dato():
            if h02.leer(n, "id_acto") in ids_bloqueados and reemplazable(h02, n, obs_02):
                h02.vaciar(n)
        resultado.actos_retirados = sorted(ids_bloqueados)

    # 3. se escriben las filas nuevas en las filas preformateadas libres
    for hoja, filas, columnas, nombre in (
        (h01, [f for r in actos for f in r.ingreso], matriz.columnas_ingreso, HOJA_INGRESO),
        (h02, [f for r in actos for f in r.obligaciones], matriz.columnas_obligaciones, HOJA_OBLIGACIONES),
    ):
        libres = hoja.filas_libres()
        if len(filas) > len(libres) and nombre == HOJA_OBLIGACIONES:
            # la hoja 02 se amplía sola de 500 en 500 filas (ninguna otra hoja suma rangos fijos de la 02)
            faltan = len(filas) - len(libres)
            hoja.ampliar(max(hoja.filas) + 500 * (faltan // 500 + 1))
            libres = hoja.filas_libres()
        if len(filas) > len(libres):
            raise ErrorMatriz(f"{nombre} no tiene filas libres suficientes ({len(libres)} libres, "
                              f"{len(filas)} por escribir). Hay que ampliar la matriz.")
        formatos = matriz.formatos.get(nombre, {})
        for n, fila in zip(libres, filas):
            for col in columnas:
                valor = fila.valores.get(col)
                if formatos.get(col) == "@" and valor is not None and not isinstance(valor, str):
                    valor = str(valor)
                hoja.escribir(n, col, valor)
    resultado.actos_escritos = sorted(ids)
    resultado.filas_01 = sum(len(r.ingreso) for r in actos)
    resultado.filas_02 = sum(len(r.obligaciones) for r in actos)

    # 4. cierres de estado de filas existentes
    por_registro = {h01.leer(n, "id_registro"): n for n in h01.filas_con_dato()}
    for cierre in cierres or []:
        n = por_registro.get(cierre["id_registro"])
        if n is None or h01.leer(n, "fin_estado_exclusivo"):
            continue
        if reemplazable(h01, n, obs_01) and _es_automatica(h01.leer(n, obs_01)):
            h01.escribir(n, "fin_estado_exclusivo", cierre["fin_estado_exclusivo"])
            resultado.cierres_aplicados.append(cierre)
        else:
            resultado.cierres_pendientes.append(cierre)

    # 5. se reescribe el .xlsx copiando todo lo demás tal cual
    nuevos = {rutas[HOJA_INGRESO]: h01.xml(), rutas[HOJA_OBLIGACIONES]: h02.xml(),
              "xl/workbook.xml": _recalcular_al_abrir(libro_xml)}
    temporal = destino.with_suffix(".tmp.xlsx")
    with zipfile.ZipFile(destino) as viejo, zipfile.ZipFile(temporal, "w") as nuevo:
        for info in viejo.infolist():
            nuevo.writestr(info, nuevos.get(info.filename, viejo.read(info.filename)))
    temporal.replace(destino)
    return resultado
