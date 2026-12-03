"""Reglas de la revisión de Oscar a la v4 (correo del 23/11/2026; sección I de las convenciones).

Todo es determinístico: se aplica sobre las respuestas ya guardadas de la IA, sin gastar cuota.

En registros.py (un documento a la vez):
- constancias(): constancias de firmeza que trae el PDF y a qué acto pertenecen (I.37).
- territorio_por_texto(): ámbito territorial de un bloque cuando la IA no lo trae (I.35).

En el encadenador (con todos los actos):
- aplicar_revision(): permiso por autorización de origen (I.34), bloques heredados por remisión en
  prórrogas (I.38), inicio de la autorización vs. período de la prórroga (I.36), constancias de otro
  acto (I.37) y cierre por vencimiento expreso.
- territorios_disjuntos(): para no avisar solapamientos entre territorios distintos.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta

from src.matriz import id_acto_desde_texto
from src.verificador import a_fecha

# ----------------------------------------------------------------------------- utilidades


def _plano(texto: str) -> str:
    """Minúsculas, sin tildes y con espacios simples (el OCR mezcla 'Antióquia', 'Antioquia')."""
    t = "".join(c for c in unicodedata.normalize("NFKD", texto or "") if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", t).lower()


DEPARTAMENTOS = {
    "amazonas": "Amazonas", "antioquia": "Antioquia", "arauca": "Arauca", "atlantico": "Atlántico",
    "bolivar": "Bolívar", "boyaca": "Boyacá", "caldas": "Caldas", "caqueta": "Caquetá", "casanare": "Casanare",
    "cauca": "Cauca", "cesar": "Cesar", "choco": "Chocó", "cordoba": "Córdoba", "cundinamarca": "Cundinamarca",
    "guainia": "Guainía", "guaviare": "Guaviare", "huila": "Huila", "la guajira": "La Guajira",
    "magdalena": "Magdalena", "meta": "Meta", "narino": "Nariño", "norte de santander": "Norte de Santander",
    "putumayo": "Putumayo", "quindio": "Quindío", "risaralda": "Risaralda", "san andres": "San Andrés",
    "santander": "Santander", "sucre": "Sucre", "tolima": "Tolima", "valle del cauca": "Valle del Cauca",
    "vaupes": "Vaupés", "vichada": "Vichada",
}

# ----------------------------------------------------------------------------- constancias (I.37)

_CONSTANCIA = re.compile(
    r"constancia\s+de\s+(?:firmeza|ejecutoria).{0,700}?resolucion\s*(?:n\s*[°ºo.]*|numero|no\.?)?\s*0*(\d{2,5})"
    r"\s*(?:del?|de\s+fecha)\s*(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(\d{4}).{0,700}?"
    r"(?:qued(?:ando|o)\s+en\s+firme|quedo\s+ejecutoriad[ao]|ejecutoriad[ao])\s+el\s+dia\s*(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(\d{4})"
)


def constancias(paginas: list[str]) -> list[dict]:
    """[{id_acto, firmeza, pagina}] de cada constancia de firmeza del PDF (de este acto o de otro)."""
    encontradas = []
    for n, pagina in enumerate(paginas or [], 1):
        for m in _CONSTANCIA.finditer(_plano(pagina)):
            num, d1, m1, a1, d2, m2, a2 = m.groups()
            try:
                firmeza = date(int(a2), int(m2), int(d2))
            except ValueError:
                continue
            id_acto = id_acto_desde_texto(num, a1)
            if id_acto and not any(c["id_acto"] == id_acto for c in encontradas):
                encontradas.append({"id_acto": id_acto, "firmeza": firmeza, "pagina": n})
    return encontradas


# ----------------------------------------------------------------------------- período escrito (I.36)

MESES = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7, "agosto": 8,
         "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12}
_FECHA = r"(\d{1,2})\s+de\s+([a-z]+)\s+(?:de|del)\s+(\d{4})"


def _fecha_es(d, mes, a) -> date | None:
    try:
        return date(int(a), MESES[mes], int(d))
    except (KeyError, ValueError):
        return None


def periodo_de_texto(texto: str | None) -> tuple[date | None, date | None]:
    """('entre el 16 de diciembre de 2012 y el 28 de febrero de 2013') -> (inicio, fin); ('hasta el 30 de junio de 2013') -> (None, fin)."""
    t = _plano(texto or "")
    m = re.search(rf"(?:entre\s+el|del|desde\s+el)\s+{_FECHA}\s+(?:y\s+el|al|hasta\s+el)\s+{_FECHA}", t)
    if m:
        return _fecha_es(*m.groups()[:3]), _fecha_es(*m.groups()[3:])
    m = re.search(rf"hasta\s+el\s+{_FECHA}", t)
    if m:
        return None, _fecha_es(*m.groups())
    return None, None


def fin_por_duracion(inicio, duracion: str | None) -> date | None:
    """Fin inclusivo de 'por el término de cuatro (4) meses' desde el inicio: inicio + N meses − 1 día."""
    inicio = a_fecha(inicio)
    m = re.search(r"\((\d{1,2})\)\s*(mes(?:es)?|anos?|años?)", _plano(duracion or "").replace("ñ", "n"))
    if not inicio or not m:
        return None
    n = int(m.group(1)) * (1 if m.group(2).startswith("mes") else 12)
    mes = inicio.month - 1 + n
    anio, mes = inicio.year + mes // 12, mes % 12 + 1
    import calendar
    dia = min(inicio.day, calendar.monthrange(anio, mes)[1])
    return date(anio, mes, dia) - timedelta(days=1)


# ----------------------------------------------------------------------------- territorio (I.35)

AMBITOS = ("Nacional", "Nacional con exclusiones", "Departamental", "Municipal")


MUNICIPIOS_TILDE = {  # el OCR y el texto plano pierden las tildes; se escriben como los escribe la revisión
    "jamundi": "Jamundí", "bogota": "Bogotá", "chia": "Chía", "sopo": "Sopó", "sibate": "Sibaté",
    "arbelaez": "Arbeláez", "gutierrez": "Gutiérrez", "choachi": "Choachí", "medellin": "Medellín",
    "popayan": "Popayán", "ibague": "Ibagué", "cucuta": "Cúcuta", "monteria": "Montería", "quibdo": "Quibdó",
}


def limpiar_municipio(p: str) -> str:
    """Nombre de municipio leído del acto: sin letras sueltas del OCR ('i Candelaria') y con tildes."""
    p = re.sub(r"\s+", " ", p).strip(" .:")
    p = re.sub(r"^(?:[a-zA-Z]|[a-z]{1,2}\.)\s+(?=[A-ZÁÉÍÓÚa-záéíóú]{3,})", "", p)  # 'i Candelaria' -> 'Candelaria'
    palabras = []
    for w in p.split(" "):
        clave = _plano(w).strip("(),")
        nuevo = MUNICIPIOS_TILDE.get(clave)
        palabras.append(w.replace(w.strip("(),"), nuevo) if nuevo else w)
    p = " ".join(palabras)
    return p[:1].upper() + p[1:]


def _lista_municipios(texto: str) -> list[str]:
    partes = re.split(r",|;|\s+y\s+", texto)
    salida = []
    for p in partes:
        p = re.sub(r"\s+", " ", p).strip(" .:")
        if 2 < len(p) < 40 and not re.search(r"\d", p):
            salida.append(limpiar_municipio(p))
    return salida


def territorio_por_remision(paginas: list[str]) -> list[str] | None:
    """Departamentos citados cuando el acto excluye 'los municipios de X y Y señalados en el artículo 1' de otro acto.

    El acto no repite la lista: hay que tomarla del acto al que remite (convención I.35, remisión).
    """
    plano = re.sub(r"['’`]", "", _plano(" ".join(paginas or [])).replace("у", "y"))  # OCR: 'y' cirílica, "c'auca"
    for m in re.finditer(r"excepto.{0,90}?senalad[oa]s\s+en\s+(?:el\s+)?\S{0,4}[rn]ticulo", plano):  # OCR: 'lanticulo'
        deps = [v for k, v in DEPARTAMENTOS.items() if re.search(rf"\b{k}\b", m.group(0))]
        if k := [d for d in deps if not (d == "Cauca" and "Valle del Cauca" in deps)]:
            return k
    return None


def _resolutiva(paginas: list[str]) -> str:
    """Texto desde 'RESUELVE' (si no aparece, todo el documento)."""
    texto = " ".join(paginas or [])
    m = re.search(r"(?i)R\s*E\s*S\s*U\s*E\s*L\s*V\s*E", texto)
    return texto[m.start():] if m else texto


def territorio_por_texto(paginas: list[str], seg: dict, otros_inicios: tuple = ()) -> tuple[str, str, str | None, str] | None:
    """(ambito, incluidos, excluidos, regla) para un bloque, leído del texto del acto, o None.

    Conservador: si el texto no lo dice con una fórmula reconocible, devuelve None (pendiente).
    """
    pagina = (seg.get("inferior_1_mhz") or {}).get("pagina")
    valor = (seg.get("inferior_1_mhz") or {}).get("valor")
    candidatas = ([pagina] if pagina and 0 < pagina <= len(paginas or []) else []) + list(range(1, len(paginas or []) + 1))
    for pagina in dict.fromkeys(candidatas) if valor else []:
        texto = re.sub(r"\s+", " ", paginas[pagina - 1])
        numero = str(valor).split(".")[0]
        # el número como inicio de un rango ('1885 MHz a', '1865 a 1867,5'), no un número de página o de oficio
        m = re.search(rf"(?<![\d.,]){re.escape(numero[:1])}\.?{re.escape(numero[1:])}(?:[.,]\d+)?(?=\s*(?:mhz|a\s*\S?\d|-|–))",
                      texto, re.I)
        if m:
            # hacia adelante (en el acto el territorio va después del par de rangos), hasta el inicio de otro bloque
            ventana = _plano(texto[m.end(): m.end() + 260])
            cortes = [ventana.find(str(x).split(".")[0]) for x in otros_inicios if x is not None]
            cortes = [c for c in cortes if c > 45]  # lo que va pegado al rango es su par FDD, no otro bloque
            if cortes:
                ventana = ventana[: min(cortes)]
            exc = re.search(r"(?:cobertura|nivel|area)\s+nacional[^.]{0,20}?con\s+excepcion\s+del?\s+departamento\s+de(?:l)?\s+([a-z ]{4,25})", ventana)
            if exc:
                nombre = next((v for k, v in DEPARTAMENTOS.items() if exc.group(1).strip().startswith(k)), None)
                if nombre:
                    return ("Nacional con exclusiones", "Colombia", nombre,
                            f"Ámbito leído junto al rango en la p. {pagina}: 'cobertura nacional con excepción de {nombre}'")
            dep = re.search(r"departamento\s+de(?:l)?\s+([a-z ]{4,25})", ventana)
            if dep:
                nombre = next((v for k, v in DEPARTAMENTOS.items() if dep.group(1).strip().startswith(k)), None)
                if nombre:
                    return ("Departamental", nombre, f"No aplica: autorización limitada a {nombre}",
                            f"Ámbito leído junto al rango en la p. {pagina}: 'departamento de {nombre}'")
            if re.search(r"resto\s+del\s+pais", ventana):
                return ("Nacional con exclusiones", "Colombia", None,
                        f"Ámbito leído junto al rango en la p. {pagina}: 'resto del país'")
            if re.search(r"(?:ciudad|distrito\s+capital)\s+de\s+bogota", ventana):
                return ("Municipal", "Bogotá D.C.", "No aplica: autorización limitada a Bogotá D.C.",
                        f"Ámbito leído junto al rango en la p. {pagina}: 'ciudad de Bogotá'")
    resol = re.sub(r"\s+", " ", _resolutiva(paginas))
    m = re.search(r"(?i)(?:a\s+nivel\s+nacional|en\s+todo\s+el\s+territorio\s+nacional)[^.]{0,40}?"
                  r"(?:excepto|salvo|con\s+excepci[oó]n\s+de)\s+(?:en\s+)?(?:los\s+(?:siguientes\s+)?municipios"
                  r"(?:\s+de[l]?(?:\s+[A-ZÁÉÍÓÚa-záéíóúñ]+){0,4})?\s*:?)?\s*([^.]{5,600})", resol)
    if m:
        lista = _lista_municipios(m.group(1))
        if lista:
            return ("Nacional con exclusiones", "Colombia", "; ".join(lista),
                    "Ámbito leído en la parte resolutiva: 'a nivel nacional excepto …'")
    plano = _plano(resol)
    nacional = re.search(r"(?:a|de|con)\s+(?:nivel|cobertura|ambito)\s+nacional|en\s+todo\s+el\s+territorio\s+nacional", plano)
    otros = re.search(r"excepto|excepcion|salvo|departamento\s+de|resto\s+del\s+pais|ciudad\s+de\s+bogota|municipios?\s+de", plano)
    if nacional and not otros:
        frase = plano[nacional.start(): nacional.end()]
        return ("Nacional", "Colombia", None, f"Ámbito leído en la parte resolutiva: '{frase}', sin exclusiones")
    return None


def territorios_disjuntos(a: dict, b: dict) -> bool:
    """True si dos estados aplican en territorios que no se cruzan (no hay solapamiento real)."""
    def conjunto(v):
        amb = v.get("ambito_geografico")
        inc = {_plano(x).strip() for x in str(v.get("territorios_incluidos") or "").split(";") if x.strip()}
        exc = {_plano(x).strip() for x in str(v.get("territorios_excluidos") or "").split(";")
               if x.strip() and not x.strip().lower().startswith("no aplica")}
        return amb, inc, exc
    (aa, ai, ae), (ba, bi, be) = conjunto(a), conjunto(b)
    if not aa or not ba:
        return False  # ámbito pendiente: no se descarta el solapamiento
    locales = ("Departamental", "Municipal")
    if aa in locales and ba in locales:
        return not (ai & bi)
    if aa in locales and ba == "Nacional con exclusiones":
        return bool(ai) and ai <= be
    if ba in locales and aa == "Nacional con exclusiones":
        return bool(bi) and bi <= ae
    return False


# ----------------------------------------------------------------------------- encadenamiento (I.34, I.36, I.38)

CAMPOS_BLOQUE = ["banda", "duplexacion", "inferior_1_mhz", "superior_1_mhz", "inferior_2_mhz", "superior_2_mhz"]
CAMPOS_TERRITORIO = ["ambito_geografico", "territorios_incluidos", "territorios_excluidos"]
ASPECTOS_PRORROGA = {"Plazo", "Varios cambios del permiso"}


def _tramos(v: dict) -> tuple:
    from src.registros import tramos
    return tramos(v)


def _anotar(fila, texto: str) -> None:
    fila.valores["observaciones"] = f"{fila.valores.get('observaciones') or ''} {texto}".strip()


def _rango_mezclado(t: tuple, bloques: list[dict]) -> bool:
    """Rango leído con error que mezcla límites de bloques distintos del acto prorrogado (0691/2011: 1945–1967,5,
    hecho con el tramo alto de un bloque y el del otro). Un rango nuevo de verdad no se toca."""
    if t[0] is None or t[1] is None or t[2] is not None:
        return False
    tramos_rel = {x for f in bloques for x in (_tramos(f)[:2], _tramos(f)[2:])}
    limites = {x for f in bloques for x in _tramos(f) if x is not None}
    return (t[0], t[1]) not in tramos_rel and t[0] in limites and t[1] in limites


def aplicar_revision(lote: list, registro: tuple[dict, ...]) -> None:
    """Aplica las reglas I.34–I.38 sobre las filas del lote (en su lugar). Las filas de la base no se tocan."""
    from src.registros import Fila

    actos_lote = {r.id_acto for r in lote}
    filas_acto: dict[str, list[dict]] = {}
    for f in registro:
        if f.get("id_acto") not in actos_lote:
            filas_acto.setdefault(f.get("id_acto"), []).append(f)
    for reg in lote:
        filas_acto.setdefault(reg.id_acto, []).extend(f.valores for f in reg.ingreso)

    def accion(acto):
        return next((f.get("accion_acto") for f in filas_acto.get(acto, []) if f.get("accion_acto")), None)

    def relacionado(acto):
        return next((f.get("id_acto_relacionado") for f in filas_acto.get(acto, []) if f.get("id_acto_relacionado")), None)

    def raiz(acto, vistos=None):
        vistos = vistos or set()
        if acto is None or acto in vistos or acto not in filas_acto:
            return None
        vistos.add(acto)
        if accion(acto) == "Otorga":
            return acto
        return raiz(relacionado(acto), vistos)

    def estados(acto):
        return [f for f in filas_acto.get(acto, []) if f.get("inferior_1_mhz") is not None
                and f.get("aspecto_afectado") not in ("Sin cambio del permiso", "Cierre del permiso")]

    # --- I.34: permiso por autorización de origen, cuando la base ya distingue autorizaciones del expediente
    sufijos: dict[str, set[str]] = {}
    for f in registro:
        m = re.match(r"PER-(\d+)-(\d{4})-(\d{5})$", str(f.get("id_permiso") or ""))
        if m:
            sufijos.setdefault(m.group(1), set()).add(f"RES-MINTIC-{m.group(2)}-{m.group(3)}")
    raices_exp: dict[str, set[str]] = {}
    for acto, filas in filas_acto.items():
        r = raiz(acto)
        for f in filas:
            if f.get("expediente") and r:
                raices_exp.setdefault(str(f["expediente"]), set()).add(r)

    for reg in lote:
        r = raiz(reg.id_acto)
        for fila in reg.ingreso:
            exp = str(fila.valores.get("expediente") or "")
            if not exp:
                continue
            if r and r in sufijos.get(exp, set()):
                anio, num = r.split("-")[2], r.split("-")[3]
                fila.calculado("id_permiso", f"PER-{exp}-{anio}-{num}",
                               f"Autorización de origen {r}: el expediente {exp} tiene varias autorizaciones (convención I.34)")
            elif len(raices_exp.get(exp, set())) > 1 and not sufijos.get(exp):
                fila.estados.setdefault("id_permiso", "aviso")
                _anotar(fila, f"[AVISO id_permiso: el expediente {exp} tiene varias autorizaciones de origen "
                              f"({', '.join(sorted(raices_exp[exp]))}); confirmar a cuál pertenece este registro.]")

    # --- I.38 y I.36: prórrogas que remiten al acto original; período vs. inicio de la autorización
    def cronologico(r):
        fechas = [a_fecha(f.valores.get("fecha_acto")) for f in r.ingreso if f.valores.get("fecha_acto")]
        return min(fechas) if fechas else date.max

    for reg in sorted(lote, key=cronologico):
        acc = accion(reg.id_acto)
        rel, r = relacionado(reg.id_acto), raiz(reg.id_acto)
        if acc not in ("Renueva", "Modifica") or not rel or r is None or r == reg.id_acto:
            continue
        fuente = estados(rel) or estados(r)
        if not fuente:
            continue
        unicos, vistos = [], set()
        for f in fuente:
            if _tramos(f) not in vistos:
                vistos.add(_tramos(f))
                unicos.append(f)
        nuevas = []
        for fila in reg.ingreso:
            v = fila.valores
            prorroga = fila.meta.get("aspecto") in ASPECTOS_PRORROGA or acc == "Renueva"
            if v.get("inferior_1_mhz") is None and prorroga and fila.meta.get("permiso"):
                # sin rangos propios: hereda los bloques del acto que prorroga
                for k, f in enumerate(unicos):
                    nueva = Fila(dict(v), dict(fila.estados), dict(fila.notas), dict(fila.meta))
                    regla = (f"Bloque heredado por remisión de {f.get('id_acto')} ({f.get('id_registro')}): la prórroga "
                             "mantiene las condiciones del acto original (convención I.38)")
                    for c in CAMPOS_BLOQUE:
                        nueva.calculado(c, f.get(c), regla)
                    propio = getattr(reg, "territorio_acto", None)
                    if propio and len(unicos) == 1:
                        ambito, incluidos, excluidos, regla_t = propio
                        nueva.calculado("ambito_geografico", ambito, regla_t)
                        nueva.calculado("territorios_incluidos", incluidos, regla_t)
                        if excluidos:
                            nueva.calculado("territorios_excluidos", excluidos, regla_t)
                    elif getattr(reg, "territorio_remision", None) and f.get("territorios_excluidos"):
                        # 'excepto los municipios de X y Y señalados en el artículo 1': la lista es la del acto
                        # al que remite, sin los departamentos que esta prórroga ya no menciona
                        citados = set(reg.territorio_remision)
                        excl = [x.strip() for x in str(f["territorios_excluidos"]).split(";") if x.strip()
                                and not (x.strip() in DEPARTAMENTOS.values() and x.strip() not in citados)]
                        regla_t = (f"Exclusiones por remisión al artículo 1 de {f.get('id_acto')}: el acto cita los municipios "
                                   f"de {' y '.join(reg.territorio_remision)} sin repetirlos (convención I.35)")
                        nueva.calculado("ambito_geografico", f.get("ambito_geografico") or "Nacional con exclusiones", regla_t)
                        nueva.calculado("territorios_incluidos", f.get("territorios_incluidos") or "Colombia", regla_t)
                        nueva.calculado("territorios_excluidos", "; ".join(excl), regla_t)
                    elif not any(nueva.valores.get(c) for c in CAMPOS_TERRITORIO) and len(unicos) > 1:
                        for c in CAMPOS_TERRITORIO:
                            if f.get(c):
                                nueva.calculado(c, f.get(c), regla)
                    if k > 0:
                        for c in ("contraprestacion_total_cop", "contraprestacion_pecuniaria_cop", "obligaciones_hacer_cop"):
                            nueva.valores[c] = None
                    nueva.meta.update({"estado": True, "tramos": _tramos(f)})
                    nuevas.append(nueva)
                continue
            if v.get("inferior_1_mhz") is not None and prorroga:
                # I.38: bloque incompleto que coincide en el primer tramo con el del acto original
                par = next((f for f in unicos if _tramos(f)[:2] == _tramos(v)[:2] and _tramos(f) != _tramos(v)), None)
                if par and (v.get("inferior_2_mhz") is None or fila.estados.get("superior_2_mhz") == "revisar"
                            or fila.estados.get("inferior_2_mhz") == "revisar"):
                    regla = (f"Par FDD completado por remisión a {par.get('id_acto')} ({par.get('id_registro')}): "
                             "la prórroga mantiene el bloque (convención I.38)")
                    for c in ("inferior_2_mhz", "superior_2_mhz"):
                        fila.calculado(c, par.get(c), regla)
                    fila.meta["tramos"] = _tramos(fila.valores)
                elif _rango_mezclado(_tramos(v), unicos):
                    # rango leído con error que no corresponde a ningún bloque del acto prorrogado
                    original = " / ".join(f"{x:g}" for x in _tramos(v) if x is not None)
                    fila.estados["inferior_1_mhz"] = "revisar"
                    _anotar(fila, f"[REVISAR bloque {original}: no coincide con ningún bloque de {rel}, que esta "
                                  "prórroga mantiene; posible lectura con error. No se suma como espectro.]")
                    fila.meta["aspecto"] = "Sin cambio del permiso"
                    fila.calculado("aspecto_afectado", "Sin cambio del permiso",
                                   "Bloque que no corresponde al acto prorrogado: antecedente, sin estado")
                    for c in CAMPOS_BLOQUE + CAMPOS_TERRITORIO + ["id_segmento", "inicio_estado", "inicio_permiso",
                                                                 "fin_permiso", "fin_estado_exclusivo"]:
                        fila.valores[c] = None
                    fila.calculado("accion_acto", "Otro", "Registro conservado como antecedente de la corrección")
                    fila.meta["estado"] = False
            nuevas.append(fila)
        reg.ingreso[:] = nuevas
        # I.36: el inicio del permiso es el de la autorización original; el período va en el estado
        #       solo en prórrogas cortas de un permiso temporal; una renovación por un plazo nuevo (10 o 20 años)
        #       conserva la convención de la v3: inicio_permiso = inicio del nuevo período
        inicio_origen = next((a_fecha(f.get("inicio_permiso")) for f in filas_acto.get(r, []) if f.get("inicio_permiso")), None)
        raiz_temporal = any("temporal" in _plano(str(f.get("observaciones") or "")) for f in filas_acto.get(r, [])) or any(
            a_fecha(f.get("inicio_permiso")) and a_fecha(f.get("fin_permiso"))
            and (a_fecha(f.get("fin_permiso")) - a_fecha(f.get("inicio_permiso"))).days <= 400 for f in filas_acto.get(r, []))
        for fila in reg.ingreso:
            v = fila.valores
            ip, fp = fila.meta.get("periodo", (None, None))
            ti, tf = periodo_de_texto(fila.meta.get("duracion"))
            ip, fp = a_fecha(ip) or ti, a_fecha(fp) or tf
            corta = not (ip and fp) or (fp - ip).days <= 400
            if not (raiz_temporal and corta):
                continue
            if v.get("inferior_1_mhz") is None or fila.meta.get("aspecto") == "Sin cambio del permiso":
                continue
            fila.meta["prorroga"] = True  # el control de "bloque sin cambio" no aplica a una prórroga
            inicio_p, fin_p = fila.meta.get("periodo", (None, None))
            texto_i, texto_f = periodo_de_texto(fila.meta.get("duracion"))
            inicio_p, fin_p = a_fecha(inicio_p) or texto_i, a_fecha(fin_p) or texto_f
            inicio_periodo = a_fecha(inicio_p) or a_fecha(fila.meta.get("fecha_efectos"))
            if inicio_periodo is None:
                # "prorroga hasta …": el período empieza el día siguiente al fin del período anterior del mismo permiso
                previos = [a_fecha(f.get("fin_permiso")) for a, fs in filas_acto.items() if a != reg.id_acto for f in fs
                           if f.get("id_permiso") == v.get("id_permiso") and f.get("inferior_1_mhz") is not None
                           and a_fecha(f.get("fin_permiso")) and a_fecha(f.get("fecha_acto"))
                           and a_fecha(f.get("fecha_acto")) < (a_fecha(v.get("fecha_acto")) or date.max)]
                if previos:
                    inicio_periodo = max(previos) + timedelta(days=1)
                    fila.calculado("inicio_estado", inicio_periodo,
                                   "Prórroga 'hasta …': inicia el día siguiente al fin del período anterior del permiso (convención I.36)")
                    inicio_periodo = None
            if inicio_periodo:
                fila.calculado("inicio_estado", inicio_periodo,
                               "Inicio del período de la prórroga según el acto (convención I.36)")
            if a_fecha(fin_p):
                fila.calculado("fin_permiso", a_fecha(fin_p), "Fin del período expresamente señalado (convención I.36)")
            if inicio_origen:
                fila.calculado("inicio_permiso", inicio_origen,
                               f"Inicio de la autorización original {r}; el período de la prórroga va en inicio_estado (convención I.36)")
            else:
                if True:  # siempre se anota: así el encadenador no lo hereda de otro permiso
                    fila.calculado("inicio_permiso", None,
                                   f"Se deja vacío: el inicio de la autorización original {r} no está acreditado (convención I.36)")
        for k, fila in enumerate(reg.ingreso, 1):
            fila.valores["id_registro"] = re.sub(r"-\d+$", f"-{k:02d}", fila.valores["id_registro"])

    # --- I.37: constancias de un acto incluidas en el PDF de otro
    por_acto = {r.id_acto: r for r in lote}
    for reg in lote:
        for c in getattr(reg, "constancias", []):
            if c["id_acto"] == reg.id_acto:
                continue
            destino = por_acto.get(c["id_acto"])
            texto = (f"El PDF de {reg.id_acto} (p. {c['pagina']}) incluye la constancia de firmeza de {c['id_acto']}: "
                     f"en firme el {c['firmeza'].isoformat()}.")
            if reg.ingreso:
                _anotar(reg.ingreso[0], texto)
            if destino is None:
                continue
            for fila in destino.ingreso:
                if not fila.valores.get("fecha_ejecutoria") and fila.meta.get("permiso"):
                    fila.calculado("fecha_ejecutoria", c["firmeza"],
                                   f"Constancia incluida en el PDF de {reg.id_acto}, p. {c['pagina']} (convención I.37)")
                    fila.estados["fecha_ejecutoria"] = "revisar"


def cerrar_por_vencimiento(fila, hoy: date | None = None) -> None:
    """Estado sin sucesor cuyo permiso tiene fin expreso ya cumplido: se cierra el día siguiente (fin inclusivo)."""
    v = fila.valores
    fin = a_fecha(v.get("fin_permiso"))
    hoy = hoy or date.today()
    if (v.get("fin_estado_exclusivo") or v.get("inferior_1_mhz") is None or not v.get("inicio_estado")
            or fin is None or fin >= hoy or fila.notas.get("fin_permiso", "").startswith("Heredado")):
        return
    duracion = _plano(str(fila.meta.get("duracion") or "") + " " + str(v.get("observaciones") or ""))
    if "ocurra primero" in duracion:
        return  # el fin depende de otra condición: no se infiere
    fila.calculado("fin_estado_exclusivo", fin + timedelta(days=1),
                   "Fin inclusivo del permiso: el estado termina el día siguiente al fin expreso (revisión 23/11/2026)")


# ----------------------------------------------------------------------------- valores por artículo y adición territorial (I.39, I.40)

_UNIDADES = {
    "cero": 0, "un": 1, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7,
    "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15,
    "dieciseis": 16, "diecisiete": 17, "dieciocho": 18, "diecinueve": 19, "veinte": 20, "veintiun": 21,
    "veintiuno": 21, "veintidos": 22, "veintitres": 23, "veinticuatro": 24, "veinticinco": 25, "veintiseis": 26,
    "veintisiete": 27, "veintiocho": 28, "veintinueve": 29, "treinta": 30, "cuarenta": 40, "cincuenta": 50,
    "sesenta": 60, "setenta": 70, "ochenta": 80, "noventa": 90, "cien": 100, "ciento": 100, "doscientos": 200,
    "trescientos": 300, "cuatrocientos": 400, "quinientos": 500, "seiscientos": 600, "setecientos": 700,
    "ochocientos": 800, "novecientos": 900,
}


def numero_en_letras(texto: str) -> int | None:
    """'ciento treinta y nueve millones doscientos setenta y tres mil quinientos veinte' -> 139273520."""
    total, grupo, visto = 0, 0, False
    for w in _plano(texto).replace("-", " ").split():
        if w == "y":
            continue
        if w in _UNIDADES:
            grupo += _UNIDADES[w]
            visto = True
        elif w == "mil":
            grupo = (grupo or 1) * 1000
            visto = True
        elif w in ("millon", "millones"):
            total += (grupo or 1) * 1_000_000
            grupo = 0
            visto = True
        else:
            return None
    # 'mil' multiplica solo lo que va después de los millones
    return total + grupo if visto else None


def valores_por_articulo(paginas: list[str]) -> list[dict]:
    """Valores del espectro que la parte resolutiva fija por artículo: 'será de <letras> pesos ($cifra)'."""
    salida = []
    for m in re.finditer(r"sera\s+de\s+([a-z ]{8,200}?)\s+pesos\s*(?:m\s*/?\s*cte\.?\s*)?\(\s*\$\s*([\d'’.,\s]{5,20})\)",
                         _plano(_resolutiva(paginas))):
        cifra = int(re.sub(r"\D", "", m.group(2)) or 0) or None
        letras = numero_en_letras(m.group(1))
        salida.append({"letras": letras, "cifra": cifra, "valor": letras or cifra, "texto": m.group(0)[:160]})
    return salida


def adicion_territorial(paginas: list[str]) -> dict | None:
    """'adicionar al permiso … el uso del mismo en la ciudad de X, por el periodo comprendido entre … y …'."""
    plano = _plano(_resolutiva(paginas))
    m = re.search(r"adicionar\s+al\s+permiso.{0,400}?el\s+uso\s+del\s+mismo\s+en\s+(?:la\s+|el\s+)?"
                  r"(ciudad\s+de\s+bogota|distrito\s+capital|departamento\s+del?\s+[a-z ]{4,25}?|municipio\s+de\s+[a-z ]{3,25}?)"
                  r"\s*,?\s*(por\s+el\s+periodo\s+comprendido\s+entre.{10,80}?\d{4}.{0,40}?\d{4})", plano)
    if not m:
        return None
    inicio, fin = periodo_de_texto(m.group(2))
    lugar = m.group(1)
    if "bogota" in lugar or "distrito capital" in lugar:
        territorio = ("Municipal", "Bogotá D.C.", "No aplica: autorización limitada a Bogotá D.C.")
    elif lugar.startswith("departamento"):
        nombre = next((v for k, v in DEPARTAMENTOS.items() if re.sub(r"departamento\s+del?\s+", "", lugar).startswith(k)), None)
        if not nombre:
            return None
        territorio = ("Departamental", nombre, f"No aplica: autorización limitada a {nombre}")
    else:
        nombre = limpiar_municipio(re.sub(r"municipio\s+de\s+", "", lugar).title())
        territorio = ("Municipal", nombre, f"No aplica: autorización limitada a {nombre}")
    return {"territorio": territorio, "inicio": inicio, "fin": fin, "texto": m.group(0)[:200]}


def aplicar_valores_y_adiciones(lote: list) -> None:
    """I.39: acto con varios valores por artículo y sin total consolidado -> un total, una vez por acto.
    I.40: acto que prorroga y además adiciona el uso del mismo bloque en otro territorio -> una fila por efecto."""
    from src.registros import Fila

    for reg in lote:
        if not reg.ingreso:
            continue
        valores = getattr(reg, "valores_articulos", None) or []
        primera = reg.ingreso[0]
        if len(valores) >= 2 and all(v["valor"] for v in valores) and primera.valores.get("contraprestacion_total_cop") is None \
                and primera.meta.get("permiso"):
            total = sum(v["valor"] for v in valores)
            partes = " + ".join(f"{v['valor']:,}".replace(",", ".") for v in valores)
            nota = f"Suma de los valores que el acto fija por artículo ({partes}); el acto no trae total consolidado (convención I.39)"
            distintos = [v for v in valores if v["letras"] and v["cifra"] and v["letras"] != v["cifra"]]
            if distintos:
                nota += ". El acto se contradice entre letras y números: " + "; ".join(
                    f"en letras {v['letras']:,} y en números {v['cifra']:,}".replace(",", ".") for v in distintos) + \
                    "; se toma el valor en letras"
            for c in ("contraprestacion_total_cop", "contraprestacion_pecuniaria_cop"):
                primera.calculado(c, total, nota)
                primera.estados[c] = "revisar"
            primera.calculado("obligaciones_hacer_cop", 0, "Total = pecuniaria: obligaciones de hacer en 0 (convención I.39)")

        adicion = getattr(reg, "adicion_territorial", None)
        if not adicion or not adicion["inicio"]:
            continue
        ambito, incluidos, excluidos = adicion["territorio"]
        bloques = [f for f in reg.ingreso if f.valores.get("inferior_1_mhz") is not None
                   and f.valores.get("territorios_incluidos") != incluidos]
        if not bloques or any(f.valores.get("territorios_incluidos") == incluidos for f in reg.ingreso):
            continue
        regla = (f"Adición del mismo bloque en {incluidos} por el período "
                 f"{adicion['inicio'].isoformat()} a {adicion['fin'].isoformat() if adicion['fin'] else '?'}: "
                 "el acto tiene dos efectos y cada uno va en su fila (convención I.40)")
        nuevas = []
        for f in bloques:
            n = Fila(dict(f.valores), dict(f.estados), dict(f.notas), dict(f.meta))
            n.calculado("ambito_geografico", ambito, regla)
            n.calculado("territorios_incluidos", incluidos, regla)
            n.calculado("territorios_excluidos", excluidos, regla)
            n.calculado("inicio_estado", adicion["inicio"], regla)
            n.calculado("inicio_permiso", adicion["inicio"], regla)
            if adicion["fin"]:
                n.calculado("fin_permiso", adicion["fin"], regla)
            for c in ("contraprestacion_total_cop", "contraprestacion_pecuniaria_cop", "obligaciones_hacer_cop",
                      "fin_estado_exclusivo"):
                n.valores[c] = None
                n.notas.pop(c, None)
            n.valores["observaciones"] = (f"{reg.id_acto}, efecto 2: {regla}. Valor económico ya incluido en el total "
                                          f"de la primera fila del acto; no repetir. {MARCA_ADICION}")
            n.meta.update({"prorroga": True, "periodo": (adicion["inicio"], adicion["fin"]), "adicion": True})
            nuevas.append(n)
        reg.ingreso.extend(nuevas)
        for k, fila in enumerate(reg.ingreso, 1):
            fila.valores["id_registro"] = re.sub(r"-\d+$", f"-{k:02d}", fila.valores["id_registro"])


MARCA_ADICION = "[Extracción automática: fila creada por la regla I.40]"
