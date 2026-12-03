#!/usr/bin/env python3
"""Agrega al tablero corregido las vistas de la propuesta de Oscar (sección 5 de ED08_Proyecto_y_tableros_v6).

- Parte del proyecto corregido a mano (no lo regenera): solo quita lo acordado y agrega lo nuevo.
- Fondo de cada vista: el boceto de Oscar, con sus cifras de ejemplo, etiquetas de estado y marcadores
  borrados. Encima van los visuales de Power BI, en la misma posición.
- Solo datos reales de la matriz (hojas 01, 02, 03, 05 y 09). No se usa la hoja 11 (ejemplo sin
  verificar), la hoja 12 (datos de prueba) ni el MAEER: lo que depende de ellos se omite.

Uso: python vistas_oscar.py <proyecto_origen> <proyecto_salida> <pdf_oscar>
"""
import json
import pathlib
import re
import shutil
import sys
import uuid

import fitz
from PIL import Image, ImageDraw, ImageFont

SRC, OUT, PDF = map(pathlib.Path, sys.argv[1:4])
NAME = "Tablero_ED08"
W, H = 1280, 745                       # lienzo de las vistas de Oscar (misma proporción que su boceto)
X0, Y0, ANCHO_PDF = 32.625, 94.125, 698.25
SC = W / ANCHO_PDF
FD = "/Applications/Microsoft PowerPoint.app/Contents/Resources/DFonts/"
NS = uuid.UUID("6f1d2c3b-7a8e-4f00-9a11-0e0d0c0b0a09")
SCH = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition"


def gid(*k):
    return str(uuid.uuid5(NS, "|".join(k)))


def vname(*k):
    return uuid.uuid5(NS, "v|" + "|".join(k)).hex[:20]


# colores del boceto de Oscar
NAVY, BLUE, GREY, LIGHT, MID, PALE = "#0b1f45", "#1f5fbf", "#5e6b82", "#f4f7fa", "#5c8ad5", "#c8d7ef"
LINE, BROWN, CHIP = "#123a79", "#8a5a00", "#123b7a"
OPC = [("CLARO", "#8ed5cc"), ("UT TIGO-MOVISTAR", "#d2b0eb"), ("MOVISTAR", "#f3d089"), ("WOM", "#9ebaf1"),
       ("TELECALL", "#b4dda1"), ("TIGO", "#f2b5b5")]
OTROS, PORVER, SINB = "#a9b3c4", "#fff1d6", "#e3e8ed"


# ======================================================================
#  FONDOS (boceto de Oscar sin las cifras de ejemplo)
# ======================================================================
def fondo(indice, borrar, textos=(), cuadros=(), auto_borrar=None):
    doc = fitz.open(PDF)
    pag = doc[indice]
    clip = fitz.Rect(X0, Y0, X0 + ANCHO_PDF, Y0 + H / SC)
    pix = pag.get_pixmap(matrix=fitz.Matrix(2 * SC, 2 * SC), clip=clip, alpha=False)
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples).resize((2 * W, 2 * H))
    ref = img.copy()
    dr = ImageDraw.Draw(img)

    def color(c):
        if isinstance(c, tuple):
            return ref.getpixel((int(c[0] * 2), int(c[1] * 2)))
        return c

    # barra de navegación: no hay vista de Planeación (necesita la canalización, que es dato de prueba)
    dr.rectangle([770 * 2, 6 * 2, 872 * 2, 38 * 2], fill=color((765, 22)))
    for x0, y0, x1, y1, c in borrar:
        dr.rectangle([x0 * 2, y0 * 2, x1 * 2, y1 * 2], fill=color(c))
    if auto_borrar:
        for x0, y0, x1, y1, (sx, sy) in auto_borrar:
            dr.rectangle([x0 * 2, y0 * 2, x1 * 2, y1 * 2], fill=ref.getpixel((int(sx * 2), int(sy * 2))))
    for x0, y0, x1, y1, fill, borde, punteado in cuadros:
        dr.rectangle([x0 * 2, y0 * 2, x1 * 2, y1 * 2], fill=fill, outline=None)
        if borde:
            if punteado:
                for xx in range(int(x0 * 2), int(x1 * 2), 8):
                    dr.line([xx, y0 * 2, min(xx + 4, x1 * 2), y0 * 2], fill=borde, width=2)
                    dr.line([xx, y1 * 2, min(xx + 4, x1 * 2), y1 * 2], fill=borde, width=2)
                for yy in range(int(y0 * 2), int(y1 * 2), 8):
                    dr.line([x0 * 2, yy, x0 * 2, min(yy + 4, y1 * 2)], fill=borde, width=2)
                    dr.line([x1 * 2, yy, x1 * 2, min(yy + 4, y1 * 2)], fill=borde, width=2)
            else:
                dr.rectangle([x0 * 2, y0 * 2, x1 * 2, y1 * 2], outline=borde, width=2)
    for x, y, txt, size, col, negrita in textos:
        f = ImageFont.truetype(FD + ("Calibrib.ttf" if negrita else "Calibri.ttf"), int(round(size * 2)))
        dr.text((x * 2, y * 2), txt, fill=col, font=f)
    return img


def leyenda_bloques(y1, y2):
    """Leyenda de colores de la vista de Bloques, con los titulares que hay en la matriz."""
    f = ImageFont.truetype(FD + "Calibri.ttf", 30)
    cuadros, textos = [], []
    fila1 = [("Claro", OPC[0][1]), ("UT Tigo-Movistar", OPC[1][1]), ("Movistar", OPC[2][1]), ("WOM", OPC[3][1]),
             ("Telecall", OPC[4][1]), ("Tigo", OPC[5][1]), ("Otros titulares", OTROS)]
    fila2 = [("Vigencia por verificar (sin fecha de inicio)", PORVER, "#e89f45"),
             ("Sin bloque registrado vigente al corte", SINB, None)]
    x = 44
    for t, c in fila1:
        cuadros.append((x, y1 + 1, x + 18, y1 + 17, c, None, False))
        textos.append((x + 24, y1 - 1, t, 15.1, NAVY, False))
        x += 24 + f.getlength(t) / 2 + 26
    x = 44
    for t, c, b in fila2:
        cuadros.append((x, y2 + 1, x + 18, y2 + 17, c, b, bool(b)))
        textos.append((x + 24, y2 - 1, t, 15.1, NAVY, False))
        x += 24 + f.getlength(t) / 2 + 34
    return cuadros, textos


# ======================================================================
#  MODELO (TMDL): quitar lo acordado y agregar tablas y medidas nuevas
# ======================================================================
def leer(p):
    return p.read_text(encoding="utf-8-sig")


def escribir(p, s):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(s, encoding="utf-8")


def tmdl_name(n):
    return "'" + n.replace("'", "''") + "'" if re.search(r"[^A-Za-z0-9_]", n) else n


def columna(tabla, n, tipo, fmt=None, hidden=False, sort_by=None):
    s = f"\tcolumn {tmdl_name(n)}\n\t\tdataType: {tipo}\n"
    if fmt:
        s += f"\t\tformatString: {fmt}\n"
    if hidden:
        s += "\t\tisHidden\n"
    s += f"\t\tlineageTag: {gid(tabla, n)}\n\t\tsummarizeBy: none\n\t\tsourceColumn: {n}\n"
    if sort_by:
        s += f"\t\tsortByColumn: {sort_by}\n"
    s += "\n\t\tannotation SummarizationSetBy = Automatic\n\n"
    return s


def tabla_m(nombre, cols, m, hidden=False):
    s = f"table {tmdl_name(nombre)}\n"
    if hidden:
        s += "\tisHidden\n"
    s += f"\tlineageTag: {gid('tabla', nombre)}\n\n"
    for c in cols:
        s += columna(nombre, *c)
    s += f"\tpartition {tmdl_name(nombre)} = m\n\t\tmode: import\n\t\tsource =\n"
    s += "\n".join("\t\t\t\t" + ln for ln in m.strip("\n").split("\n")) + "\n\n"
    s += "\tannotation PBI_ResultType = Table\n\n"
    return s


TXT, INT, DBL, DT = "string", "int64", "double", "dateTime"

# franjas: cada banda se dibuja en 120 posiciones (ascendente | hueco | descendente, o TDD completo),
# proporcionales al rango de los bloques REGISTRADOS en la matriz (no hay canalización verificada)
M_FRANJA = r'''
let
    Fuente = Table.SelectRows(BaseCalculada, each [tratamiento_permiso] = "Estado" and [inferior_1_mhz] <> null and [banda] <> null),
    Orden = {"700 MHz", "850 MHz", "900 MHz", "1900 MHz", "AWS", "2500 MHz", "3500 MHz"},
    Bandas = List.Sort(List.Distinct(Fuente[banda]), (a, b) => Value.Compare(List.PositionOf(Orden, a), List.PositionOf(Orden, b))),
    Rango = (t as table, lo as text, hi as text) => if Table.RowCount(t) = 0 then null else [lo = List.Min(Table.Column(t, lo)), hi = List.Max(Table.Column(t, hi))],
    Secciones = (b) =>
        let
            f = Table.SelectRows(Fuente, each [banda] = b and [duplexacion] = "FDD"),
            f2 = Table.SelectRows(f, each [inferior_2_mhz] <> null),
            t = Table.SelectRows(Fuente, each [banda] = b and [duplexacion] = "TDD"),
            asc = Rango(f, "inferior_1_mhz", "superior_1_mhz"),
            des = Rango(f2, "inferior_2_mhz", "superior_2_mhz"),
            tdd = Rango(t, "inferior_1_mhz", "superior_1_mhz"),
            plan =
                if asc <> null and tdd <> null then {{"asc", 43, asc}, {"gap", 5, null}, {"tdd", 24, tdd}, {"gap", 5, null}, {"desc", 43, des}}
                else if asc <> null then {{"asc", 56, asc}, {"gap", 8, null}, {"desc", 56, des}}
                else {{"tdd", 120, tdd}}
        in
            List.RemoveNulls(List.Transform(plan, each if _{0} <> "gap" and _{2} = null then null else _)),
    Filas = List.Combine(List.Transform(Bandas, (b) =>
        let
            ob = List.PositionOf(Orden, b) + 1,
            secs = Secciones(b),
            pares = List.Zip({secs, List.Transform(List.Positions(secs), each List.Accumulate(List.FirstN(secs, _), 0, (s, x) => s + x{1}))})
        in
            List.Combine(List.Transform(pares, (par) =>
                let s = par{0}, base = par{1}, n = s{1}, r = s{2} in
                List.Transform({1 .. n}, (k) =>
                    let
                        lo = if r = null then null else r[lo] + (k - 1) * (r[hi] - r[lo]) / n,
                        hi = if r = null then null else r[lo] + k * (r[hi] - r[lo]) / n
                    in
                        [banda = b, orden_banda = ob, seccion = s{0}, pos = base + k, p_global = ob * 1000 + base + k,
                         f_lo = lo, f_hi = hi, f_mid = if lo = null then null else (lo + hi) / 2]))))),
    Tabla = Table.FromRecords(Filas, type table [banda = text, orden_banda = Int64.Type, seccion = text, pos = Int64.Type,
                                                 p_global = Int64.Type, f_lo = number, f_hi = number, f_mid = number])
in
    Tabla
'''
COLS_FRANJA = [("banda", TXT), ("orden_banda", INT, "0", True), ("seccion", TXT), ("pos", INT, "0"),
               ("p_global", INT, "0"), ("f_lo", DBL, "0.###"), ("f_hi", DBL, "0.###"), ("f_mid", DBL, "0.###")]

M_FRANJA_SECCION = r'''
let
    Fuente = Table.SelectRows(Franja, each [seccion] <> "gap"),
    Grupos = Table.Group(Fuente, {"banda", "seccion"}, {{"lo", each List.Min([f_lo]), type number}, {"hi", each List.Max([f_hi]), type number}}),
    Num = (n) => Number.ToText(n, "0.###", "es-CO"),
    TieneTdd = (b) => Table.RowCount(Table.SelectRows(Grupos, each [banda] = b and [seccion] = "tdd")) > 0,
    TieneFdd = (b) => Table.RowCount(Table.SelectRows(Grupos, each [banda] = b and [seccion] = "asc")) > 0,
    Etiqueta = Table.AddColumn(Grupos, "etiqueta", each
        let r = Num([lo]) & "–" & Num([hi]) in
        if [seccion] = "tdd" then (if TieneFdd([banda]) then "TDD " & r else "TDD · " & r & " MHz")
        else if TieneTdd([banda]) then (if [seccion] = "asc" then "FDD ↑ " & r else "FDD ↓ " & r)
        else (if [seccion] = "asc" then "Ascendente · " else "Descendente · ") & r & " MHz", type text)
in
    Etiqueta
'''
COLS_FRANJA_SECCION = [("banda", TXT), ("seccion", TXT), ("lo", DBL, "0.###"), ("hi", DBL, "0.###"), ("etiqueta", TXT)]

M_BANDA_MODO = r'''
let
    Fuente = Table.SelectRows(BaseCalculada, each [tratamiento_permiso] = "Estado" and [banda] <> null and [duplexacion] <> null),
    Pares = Table.Distinct(Table.SelectColumns(Fuente, {"banda", "duplexacion"})),
    Modo = Table.RenameColumns(Pares, {{"duplexacion", "modo"}}),
    Orden = {"700 MHz", "850 MHz", "900 MHz", "AWS", "1900 MHz", "2500 MHz", "3500 MHz"},
    ConOrden = Table.AddColumn(Modo, "orden", each (let i = List.PositionOf(Orden, [banda]) in if i < 0 then 99 else i + 1) * 10 + (if [modo] = "FDD" then 1 else 2), Int64.Type)
in
    ConOrden
'''
COLS_BANDA_MODO = [("banda", TXT, None, False, "orden"), ("modo", TXT), ("orden", INT, "0", True)]


def m_opcat(k):
    return r'''
let
    Fuente = Table.SelectRows(BaseCalculada, each [tratamiento_permiso] = "Estado" and [operador] <> null),
    Ops = Table.Distinct(Table.SelectColumns(Fuente, {"operador"}))
in
    Ops
'''


COLS_OPCAT = [("operador", TXT)]

# hitos de la línea de tiempo: actos de la matriz (por acción), reglas de topes (09) y subastas (05).
# Las coordenadas x (año) e y (fila del boceto) son las del dibujo de Oscar.
M_HITOS = r'''
let
    Base = Table.SelectRows(BaseCalculada, each [id_acto] <> null and [fecha_acto] <> null),
    Ordenada = Table.Sort(Base, {{"id_acto", Order.Ascending}, {"id_registro", Order.Ascending}}),
    PorActo = Table.Group(Ordenada, {"id_acto"}, {{"fila", each Table.First(_), type record},
                                                  {"sin_inicio", each List.AllTrue(List.Transform([inicio_estado], (x) => x = null)), type logical}}),
    Campos = Table.ExpandRecordColumn(PorActo, "fila", {"id_registro", "numero_acto", "fecha_acto", "accion_acto", "aspecto_afectado", "operador", "razon_social",
                                                         "banda", "frecuencias", "fin_permiso", "inicio_estado", "fecha_ejecutoria", "pagina_soporte",
                                                         "referencia_cctr", "estado_revision", "id_acto_relacionado", "acto"}),
    Titulares = Table.Distinct(Table.SelectColumns(Table.SelectRows(Campos, each [razon_social] <> null), {"id_acto", "razon_social"}), {"id_acto"}),
    ConAntes = Table.NestedJoin(Campos, {"id_acto_relacionado"}, Titulares, {"id_acto"}, "rel", JoinKind.LeftOuter),
    Antes = Table.ExpandTableColumn(ConAntes, "rel", {"razon_social"}, {"titular_antes"}),
    Tipo = Table.AddColumn(Antes, "tipo", each
        if List.Contains({"Otorga", "Temporal"}, [accion_acto]) then "Asignación y subastas"
        else if [accion_acto] = "Renueva" then "Renovación"
        else if [accion_acto] = "Modifica" then "Modificación"
        else if [accion_acto] = "Cede" then "Cesión"
        else if List.Contains({"Devuelve", "Termina"}, [accion_acto]) then "Devolución y terminación"
        else "Recursos y otros", type text),
    Actos = Table.AddColumn(Table.AddColumn(Tipo, "anio", each Date.Year([fecha_acto]), Int64.Type), "capa", each "acto", type text),
    Fila = [#"Normas y topes" = 202, #"Asignación y subastas" = 284, #"Renovación" = 319, #"Modificación" = 356,
            #"Cesión" = 393, #"Devolución y terminación" = 430, #"Reorganización" = 467, #"Recursos y otros" = 504],
    Conteos = Table.Group(Actos, {"tipo", "anio"}, {{"n", each Table.RowCount(_), Int64.Type}}),
    ConIndice = Table.AddIndexColumn(Conteos, "k", 1, 1, Int64.Type),
    Etiquetas = Table.AddColumn(ConIndice, "etiqueta", each Text.From([n]) & Text.Repeat(Character.FromNumber(8203), [k]), type text),
    ActosJ = Table.NestedJoin(Actos, {"tipo", "anio"}, Etiquetas, {"tipo", "anio"}, "et", JoinKind.LeftOuter),
    ActosEt = Table.ExpandTableColumn(ActosJ, "et", {"etiqueta"}),
    Normas = Table.Distinct(Table.SelectColumns(Table.SelectRows(ReglasTopes, each [fecha_acto] <> null), {"acto_fuente", "fecha_acto"})),
    NormasH = Table.FromRecords(List.Transform(Table.ToRecords(Normas), (r) =>
        [tipo = "Normas y topes", anio = Date.Year(r[fecha_acto]), capa = "norma", fecha_acto = r[fecha_acto],
         etiqueta = "D. " & Text.BeforeDelimiter(Text.AfterDelimiter(r[acto_fuente], " "), "/") & Text.Repeat(Character.FromNumber(8204), Date.Year(r[fecha_acto]) - 1990)])),
    Subs = List.Sort(List.Distinct(List.RemoveNulls(Subastas[anio]))),
    SubsH = Table.FromRecords(List.Transform(Subs, (a) =>
        [tipo = "Asignación y subastas", anio = a, capa = "subasta", fecha_acto = null, etiqueta = "S" & Text.End(Text.From(a), 2)])),
    Todo = Table.Combine({ActosEt, NormasH, SubsH}),
    ConY = Table.AddColumn(Todo, "y", each - (Record.Field(Fila, [tipo]) - (if [capa] = "subasta" then 17 else 0)), type number),
    ConOrdenTipo = Table.AddColumn(ConY, "orden_tipo", each List.PositionOf(Record.FieldNames(Fila), [tipo]) + 1, Int64.Type),
    Tipos = Table.TransformColumnTypes(ConOrdenTipo, {{"anio", Int64.Type}, {"fecha_acto", type date}, {"fin_permiso", type date},
                                                      {"inicio_estado", type date}, {"fecha_ejecutoria", type date}, {"sin_inicio", type logical}})
in
    Tipos
'''
COLS_HITOS = [("tipo", TXT, None, False, "orden_tipo"), ("orden_tipo", INT, "0", True), ("anio", INT, "0"), ("capa", TXT),
              ("etiqueta", TXT), ("y", DBL, "0"), ("id_acto", TXT), ("id_registro", TXT), ("numero_acto", TXT),
              ("acto", TXT), ("fecha_acto", DT, "dd/mm/yyyy"), ("accion_acto", TXT), ("aspecto_afectado", TXT),
              ("operador", TXT), ("razon_social", TXT), ("titular_antes", TXT), ("banda", TXT), ("frecuencias", TXT),
              ("fin_permiso", DT, "dd/mm/yyyy"), ("inicio_estado", DT, "dd/mm/yyyy"), ("fecha_ejecutoria", DT, "dd/mm/yyyy"),
              ("pagina_soporte", TXT), ("referencia_cctr", TXT), ("estado_revision", TXT), ("sin_inicio", "boolean")]

NUEVAS_TABLAS = [("Franja", COLS_FRANJA, M_FRANJA, True), ("FranjaSeccion", COLS_FRANJA_SECCION, M_FRANJA_SECCION, True),
                 ("BandaModo", COLS_BANDA_MODO, M_BANDA_MODO, False),
                 ("OpCat1", COLS_OPCAT, m_opcat(1), True), ("OpCat2", COLS_OPCAT, m_opcat(2), True),
                 ("OpCat3", COLS_OPCAT, m_opcat(3), True), ("Hitos", COLS_HITOS, M_HITOS, False)]

# ---------------------------------------------------------------- DAX
VIG = ('BaseCalculada[tratamiento_permiso] = "Estado" && NOT ISBLANK(BaseCalculada[inicio_estado]) && '
       'BaseCalculada[inicio_estado] <= d && (ISBLANK(BaseCalculada[fin_efectivo_exclusivo]) || BaseCalculada[fin_efectivo_exclusivo] > d)')


def fecha_es(e):
    """Fecha en español corto: 28 feb 2026."""
    return (f'IF(ISBLANK({e}), BLANK(), DAY({e}) & " " & SWITCH(MONTH({e}), 1, "ene", 2, "feb", 3, "mar", 4, "abr", 5, "may", '
            f'6, "jun", 7, "jul", 8, "ago", 9, "sep", 10, "oct", 11, "nov", "dic") & " " & YEAR({e}))')


COLOR_OP = "SWITCH(op, " + ", ".join(f'"{o}", "{c}"' for o, c in OPC) + f', "{OTROS}")'

SEL_BLOQUE = ('VAR sec = SELECTEDVALUE(Franja[seccion]) VAR f = SELECTEDVALUE(Franja[f_mid]) VAR b = SELECTEDVALUE(Franja[banda]) '
              'VAR d = [Fecha de corte] '
              'VAR R = FILTER(ALLSELECTED(BaseCalculada), BaseCalculada[tratamiento_permiso] = "Estado" && BaseCalculada[banda] = b && '
              'SWITCH(sec, "asc", BaseCalculada[duplexacion] = "FDD" && BaseCalculada[inferior_1_mhz] <= f && BaseCalculada[superior_1_mhz] > f, '
              '"desc", BaseCalculada[duplexacion] = "FDD" && BaseCalculada[inferior_2_mhz] <= f && BaseCalculada[superior_2_mhz] > f, '
              '"tdd", BaseCalculada[duplexacion] = "TDD" && BaseCalculada[inferior_1_mhz] <= f && BaseCalculada[superior_1_mhz] > f, FALSE())) '
              'VAR V = FILTER(R, NOT ISBLANK(BaseCalculada[inicio_estado]) && BaseCalculada[inicio_estado] <= d && '
              '(ISBLANK(BaseCalculada[fin_efectivo_exclusivo]) || BaseCalculada[fin_efectivo_exclusivo] > d)) '
              'VAR P = FILTER(R, ISBLANK(BaseCalculada[inicio_estado]) && (ISBLANK(BaseCalculada[fin_efectivo_exclusivo]) || '
              'BaseCalculada[fin_efectivo_exclusivo] > d)) ')


def cat_lohi(k):
    base = f'FILTER(ALL(ReglasTopes), ReglasTopes[fecha_vigencia] = [Fecha regla aplicable] && ReglasTopes[ranura] = {k})'
    return (f'VAR lo = CALCULATE(MAX(ReglasTopes[frecuencia_min_MHz]), {base}) '
            f'VAR hi = CALCULATE(MAX(ReglasTopes[frecuencia_max_MHz]), {base}) '
            f'VAR nom = CALCULATE(MAX(ReglasTopes[categoria_historica]), {base}) ')


RANGO_GHZ = ('IF(ISBLANK(lo), BLANK(), IF(lo = 0, "< " & FORMAT(hi / 1000, "0") & " GHz", '
             'FORMAT(lo / 1000, "0") & "–" & FORMAT(hi / 1000, "0") & " GHz"))')
NOMBRE_CAT = 'IF(ISBLANK(nom), BLANK(), IF(CONTAINSSTRING(nom, ". "), MID(nom, SEARCH(". ", nom) + 2, 100), nom))'

SEL_CAT = ('VAR cat = SWITCH(TRUE(), ISFILTERED(OpCat1[operador]) && HASONEVALUE(OpCat1[operador]), 1, '
           'ISFILTERED(OpCat2[operador]) && HASONEVALUE(OpCat2[operador]), 2, ISFILTERED(OpCat3[operador]) && HASONEVALUE(OpCat3[operador]), 3, BLANK()) '
           'VAR op = SWITCH(cat, 1, SELECTEDVALUE(OpCat1[operador]), 2, SELECTEDVALUE(OpCat2[operador]), 3, SELECTEDVALUE(OpCat3[operador])) ')


def mhz_cat_op(expr_op):
    return (f'SWITCH(cat, 1, CALCULATE([MHz cat 1], TREATAS({{{expr_op}}}, BaseCalculada[operador])), '
            f'2, CALCULATE([MHz cat 2], TREATAS({{{expr_op}}}, BaseCalculada[operador])), '
            f'3, CALCULATE([MHz cat 3], TREATAS({{{expr_op}}}, BaseCalculada[operador])))')


HITO1 = 'VAR n = COUNTROWS(FILTER(Hitos, Hitos[capa] = "acto")) VAR sel = ISFILTERED(Hitos[etiqueta]) '

MEDIDAS = [
    # ---- comunes
    ("Corte texto", fecha_es("[Fecha de corte]")),
    # ---- Inicio
    ("Inicio subtítulo", '"Corte " & [Corte texto] & " · registros de la matriz con fecha acreditada (03_Base_Calculada)"'),
    ("Inicio vencimiento detalle", '"próximo vencimiento · " & [Próximo vencimiento detalle]'),
    ("Banda seleccionada", "IF(HASONEVALUE(BandaEspectro[banda]), VALUES(BandaEspectro[banda]))"),
    ("Modo banda seleccionada", 'VAR b = [Banda seleccionada] RETURN IF(ISBLANK(b), BLANK(), CONCATENATEX(DISTINCT(SELECTCOLUMNS('
     'FILTER(ALL(BaseCalculada), BaseCalculada[banda] = b && BaseCalculada[tratamiento_permiso] = "Estado" && NOT ISBLANK(BaseCalculada[duplexacion])), '
     '"m", BaseCalculada[duplexacion])), [m], " + "))'),
    ("Inicio resumen título", 'VAR b = [Banda seleccionada] RETURN IF(ISBLANK(b), "Resumen · seleccione una banda en la distribución por banda", '
     '"Resumen · " & b & " · " & [Modo banda seleccionada] & " · corte " & [Corte texto])'),
    ("Inicio resumen MHz", 'IF(ISBLANK([Banda seleccionada]), BLANK(), [MHz vigentes texto])'),
    ("Inicio resumen detalle", 'IF(ISBLANK([Banda seleccionada]), BLANK(), "registrados vigentes · " & FORMAT([Bloques vigentes] + 0, "0") & " bloques")'),
    ("Inicio bloques título", 'IF(ISBLANK([Banda seleccionada]), BLANK(), "Bloques al corte")'),
    ("Franja visible inicio", 'IF(NOT ISBLANK([Banda seleccionada]), 1)'),
    ("Franja mínimo", 'VAR v = MIN(Franja[f_lo]) RETURN IF(ISBLANK([Banda seleccionada]) || ISBLANK(v), BLANK(), FORMAT(v, "0.###"))'),
    ("Franja máximo", 'VAR v = MAX(Franja[f_hi]) RETURN IF(ISBLANK([Banda seleccionada]) || ISBLANK(v), BLANK(), FORMAT(v, "0.###"))'),
    ("Corte se conserva", '"El corte " & [Corte texto] & " se conserva al abrir el detalle"'),
    # ---- franjas
    ("Franja valor", "1"),
    ("Color franja", SEL_BLOQUE + 'VAR op = MAXX(TOPN(1, V, BaseCalculada[inicio_estado], DESC), BaseCalculada[operador]) '
     f'RETURN IF(sec = "gap", "#ffffff", IF(NOT ISBLANK(op), {COLOR_OP}, IF(COUNTROWS(P) > 0, "{PORVER}", "{SINB}")))'),
    ("Color franja fondo gris", f'IF(SELECTEDVALUE(Franja[seccion]) = "gap", "{LIGHT}", [Color franja])'),
    ("Sección etiqueta", 'SELECTEDVALUE(FranjaSeccion[etiqueta])'),
    # ---- ficha del bloque
    ("Sel registro", SEL_BLOQUE + 'VAR r1 = MAXX(TOPN(1, V, BaseCalculada[inicio_estado], DESC), BaseCalculada[id_registro]) '
     'VAR r2 = MAXX(TOPN(1, P, BaseCalculada[fecha_acto], DESC), BaseCalculada[id_registro]) '
     'RETURN IF(ISBLANK(sec) || sec = "gap", BLANK(), IF(NOT ISBLANK(r1), r1, r2))'),
    ("Ficha titular", 'VAR r = [Sel registro] VAR t = LOOKUPVALUE(BaseCalculada[razon_social], BaseCalculada[id_registro], r) '
     'RETURN IF(ISBLANK(r), "Seleccione un tramo en las franjas", IF(ISBLANK(t), LOOKUPVALUE(BaseCalculada[operador], BaseCalculada[id_registro], r), t))'),
    ("Ficha línea", 'VAR r = [Sel registro] RETURN IF(ISBLANK(r), BLANK(), LOOKUPVALUE(BaseCalculada[banda], BaseCalculada[id_registro], r) & " · " & '
     'LOOKUPVALUE(BaseCalculada[duplexacion], BaseCalculada[id_registro], r) & " · " & LOOKUPVALUE(BaseCalculada[frecuencias], BaseCalculada[id_registro], r) & " MHz")'),
    ("Ficha acto vigente", 'VAR r = [Sel registro] RETURN IF(ISBLANK(r), BLANK(), LOOKUPVALUE(BaseCalculada[acto], BaseCalculada[id_registro], r) & " · " & '
     'LOWER(LOOKUPVALUE(BaseCalculada[accion_acto], BaseCalculada[id_registro], r)))'),
    ("Ficha acto original", 'VAR r = [Sel registro] VAR p = LOOKUPVALUE(BaseCalculada[id_permiso], BaseCalculada[id_registro], r) '
     'VAR o = TOPN(1, FILTER(ALL(BaseCalculada), BaseCalculada[id_permiso] = p && BaseCalculada[accion_acto] = "Otorga"), BaseCalculada[fecha_acto], ASC) '
     'VAR a = MAXX(o, BaseCalculada[acto]) VAR f = MAXX(o, BaseCalculada[fecha_acto]) '
     f'RETURN IF(ISBLANK(r), BLANK(), IF(ISBLANK(a), "Otorgamiento no registrado en la matriz", a & " · " & {fecha_es("f")}))'),
    ("Ficha fecha efectiva", 'VAR r = [Sel registro] VAR f = LOOKUPVALUE(BaseCalculada[inicio_estado], BaseCalculada[id_registro], r) '
     f'RETURN IF(ISBLANK(r), BLANK(), IF(ISBLANK(f), "Por verificar", {fecha_es("f")}))'),
    ("Ficha vencimiento", 'VAR r = [Sel registro] VAR f = LOOKUPVALUE(BaseCalculada[fin_permiso], BaseCalculada[id_registro], r) '
     f'RETURN IF(ISBLANK(r), BLANK(), IF(ISBLANK(f), "Por verificar", {fecha_es("f")}))'),
    ("Ficha expediente", 'VAR r = [Sel registro] VAR e = LOOKUPVALUE(BaseCalculada[expediente], BaseCalculada[id_registro], r) '
     'RETURN IF(ISBLANK(r), BLANK(), IF(ISBLANK(e), "Sin expediente en la matriz", e))'),
    ("Ficha obligación", 'VAR r = [Sel registro] VAR p = LOOKUPVALUE(BaseCalculada[id_permiso], BaseCalculada[id_registro], r) '
     'VAR A = CALCULATETABLE(VALUES(BaseCalculada[id_acto]), ALL(BaseCalculada), BaseCalculada[id_permiso] = p) '
     'VAR O = FILTER(ALL(Obligaciones), Obligaciones[id_acto] IN A && NOT ISBLANK(Obligaciones[cantidad_comprometida]) && '
     'Obligaciones[unidad] IN {"Localidades", "Estaciones", "Sedes", "Secciones de carretera"}) '
     'RETURN IF(ISBLANK(r), BLANK(), IF(COUNTROWS(O) = 0, "Sin obligaciones con cantidad en la matriz", '
     'CONCATENATEX(SUMMARIZE(O, Obligaciones[unidad], "q", SUM(Obligaciones[cantidad_comprometida])), FORMAT([q], "#,0") & " " & LOWER(Obligaciones[unidad]), ", ") & " comprometidas"))'),
    ("Ficha revisión", 'VAR r = [Sel registro] VAR c = LOOKUPVALUE(BaseCalculada[referencia_cctr], BaseCalculada[id_registro], r) '
     'RETURN IF(ISBLANK(r), BLANK(), LOOKUPVALUE(BaseCalculada[estado_revision], BaseCalculada[id_registro], r) & IF(ISBLANK(c), "", " · CCTR " & c))'),
    ("Ficha historial", 'VAR p = LOOKUPVALUE(BaseCalculada[id_permiso], BaseCalculada[id_registro], [Sel registro]) '
     'RETURN IF(NOT ISBLANK(p) && SELECTEDVALUE(BaseCalculada[id_permiso]) = p, 1)'),
    # ---- Bandas IMT
    ("Asignados banda", 'CALCULATE([MHz vigentes], TREATAS(VALUES(BandaModo[banda]), BaseCalculada[banda]), TREATAS(VALUES(BandaModo[modo]), BaseCalculada[duplexacion]))'),
    ("Bandas selección texto", 'IF(HASONEVALUE(BandaModo[banda]) && HASONEVALUE(BandaModo[modo]) && ISFILTERED(BandaModo[banda]), '
     'SELECTEDVALUE(BandaModo[banda]) & " " & SELECTEDVALUE(BandaModo[modo]) & " seleccionada: el detalle se abre con el mismo corte (" & [Corte texto] & ")", '
     '"Seleccione una banda en la tabla: el detalle se abre con el mismo corte (" & [Corte texto] & ")")'),
    ("Bandas botón", 'IF(HASONEVALUE(BandaModo[banda]) && ISFILTERED(BandaModo[banda]), "Ver bloques de " & SELECTEDVALUE(BandaModo[banda]) & " →", "Ver bloques por banda →")'),
    # ---- Operadores y topes
] + [m for k in (1, 2, 3) for m in [
    (f"Cat {k} título", cat_lohi(k) + f'RETURN IF(ISBLANK(nom), "Sin categoría {k} en la regla aplicable", {NOMBRE_CAT})'),
    (f"Cat {k} subtítulo", cat_lohi(k) + f'RETURN IF(ISBLANK(lo), BLANK(), {RANGO_GHZ} & " · tope " & FORMAT([Tope cat {k}], "#,0") & " MHz")'),
    (f"MHz cat {k} (op)", f"CALCULATE([MHz cat {k}], TREATAS(VALUES(OpCat{k}[operador]), BaseCalculada[operador]))"),
    (f"Tope cat {k} (op)", f"IF([MHz cat {k} (op)] > 0, [Tope cat {k}])"),
]] + [
    ("Topes detalle título", SEL_CAT +
     'VAR lo = SWITCH(cat, 1, CALCULATE(MAX(ReglasTopes[frecuencia_min_MHz]), FILTER(ALL(ReglasTopes), ReglasTopes[fecha_vigencia] = [Fecha regla aplicable] && ReglasTopes[ranura] = 1)), '
     '2, CALCULATE(MAX(ReglasTopes[frecuencia_min_MHz]), FILTER(ALL(ReglasTopes), ReglasTopes[fecha_vigencia] = [Fecha regla aplicable] && ReglasTopes[ranura] = 2)), '
     '3, CALCULATE(MAX(ReglasTopes[frecuencia_min_MHz]), FILTER(ALL(ReglasTopes), ReglasTopes[fecha_vigencia] = [Fecha regla aplicable] && ReglasTopes[ranura] = 3))) '
     'VAR hi = SWITCH(cat, 1, CALCULATE(MAX(ReglasTopes[frecuencia_max_MHz]), FILTER(ALL(ReglasTopes), ReglasTopes[fecha_vigencia] = [Fecha regla aplicable] && ReglasTopes[ranura] = 1)), '
     '2, CALCULATE(MAX(ReglasTopes[frecuencia_max_MHz]), FILTER(ALL(ReglasTopes), ReglasTopes[fecha_vigencia] = [Fecha regla aplicable] && ReglasTopes[ranura] = 2)), '
     '3, CALCULATE(MAX(ReglasTopes[frecuencia_max_MHz]), FILTER(ALL(ReglasTopes), ReglasTopes[fecha_vigencia] = [Fecha regla aplicable] && ReglasTopes[ranura] = 3))) '
     'VAR nom = SWITCH(cat, 1, [Cat 1 título], 2, [Cat 2 título], 3, [Cat 3 título]) '
     f'RETURN IF(ISBLANK(cat), "Detalle · seleccione un operador en una de las gráficas", "Detalle · " & op & " · " & nom & " (" & {RANGO_GHZ} & ") · corte " & [Corte texto])'),
    ("Topes detalle MHz", SEL_CAT + f'VAR m = {mhz_cat_op("op")} RETURN IF(ISBLANK(cat), BLANK(), FORMAT(m + 0, "#,0.#") & " MHz")'),
    ("Topes detalle desglose", SEL_CAT +
     'VAR lo = CALCULATE(MAX(ReglasTopes[frecuencia_min_MHz]), FILTER(ALL(ReglasTopes), ReglasTopes[fecha_vigencia] = [Fecha regla aplicable] && ReglasTopes[ranura] = cat)) '
     'VAR hi = CALCULATE(MAX(ReglasTopes[frecuencia_max_MHz]), FILTER(ALL(ReglasTopes), ReglasTopes[fecha_vigencia] = [Fecha regla aplicable] && ReglasTopes[ranura] = cat)) '
     f'VAR d = [Fecha de corte] VAR V = FILTER(ALL(BaseCalculada), {VIG} && BaseCalculada[operador] = op && BaseCalculada[inferior_1_mhz] >= lo && BaseCalculada[inferior_1_mhz] < hi) '
     'VAR B = SUMMARIZE(V, BaseCalculada[banda], BaseCalculada[inferior_1_mhz], BaseCalculada[superior_1_mhz], BaseCalculada[inferior_2_mhz], "m", MAX(BaseCalculada[mhz_segmento])) '
     'VAR PB = GROUPBY(B, BaseCalculada[banda], "t", SUMX(CURRENTGROUP(), [m])) '
     'RETURN IF(ISBLANK(cat), BLANK(), IF(COUNTROWS(PB) = 0, "Sin bloques vigentes en la categoría", CONCATENATEX(PB, BaseCalculada[banda] & ": " & FORMAT([t], "#,0.#"), " + ")))'),
    ("Topes detalle tope", SEL_CAT + 'VAR t = SWITCH(cat, 1, [Tope cat 1], 2, [Tope cat 2], 3, [Tope cat 3]) RETURN IF(ISBLANK(cat), BLANK(), FORMAT(t, "#,0") & " MHz")'),
    ("Topes detalle regla", SEL_CAT + 'RETURN IF(ISBLANK(cat), BLANK(), "tope · " & [Regla aplicable])'),
    ("Topes detalle margen", SEL_CAT + f'VAR m = {mhz_cat_op("op")} VAR t = SWITCH(cat, 1, [Tope cat 1], 2, [Tope cat 2], 3, [Tope cat 3]) '
     'RETURN IF(ISBLANK(cat), BLANK(), FORMAT(t - m, "#,0.#") & " MHz")'),
    ("Topes botón", SEL_CAT + f'VAR m = {mhz_cat_op("op")} RETURN IF(ISBLANK(cat), "Ver bloques y actos →", "Ver actos que suman " & FORMAT(m + 0, "#,0.#") & " MHz →")'),
    # ---- Línea de tiempo
    ("Hito x", "MIN(Hitos[anio])"),
    ("Hito x número", "MIN(Hitos[anio]) - 0.3"),
    ("Hito x nombre", "MIN(Hitos[anio]) - 0.6"),
    ("Hito y", "MIN(Hitos[y])"),
    ("Hito y nombre", "MIN(Hitos[y]) + 15"),
    ("Hito tamaño", "1"),
    ("Línea subtítulo", 'VAR A = FILTER(ALL(Hitos), Hitos[capa] = "acto") RETURN COUNTROWS(A) & " actos de la matriz (" & MINX(A, Hitos[anio]) & "–" & MAXX(A, Hitos[anio]) & ") e hitos de proceso"'),
] + [(f"Sin fecha · {t}", f'VAR A = FILTER(ALLSELECTED(Hitos), Hitos[capa] = "acto" && Hitos[tipo] = "{t}") VAR s = COUNTROWS(FILTER(A, Hitos[sin_inicio])) '
      f'RETURN IF(COUNTROWS(A) = 0, BLANK(), FORMAT(s + 0, "0") & " de " & COUNTROWS(A))')
     for t in ("Asignación y subastas", "Renovación", "Modificación", "Cesión", "Devolución y terminación", "Recursos y otros")] + [
    ("Hito título", HITO1 + 'VAR capa = SELECTEDVALUE(Hitos[capa]) VAR t = SELECTEDVALUE(Hitos[tipo]) VAR a = SELECTEDVALUE(Hitos[anio]) '
     'VAR num = SELECTEDVALUE(Hitos[numero_acto]) VAR f = SELECTEDVALUE(Hitos[fecha_acto]) '
     'RETURN IF(NOT sel, "Hito seleccionado · elija un círculo en la línea de tiempo", '
     'IF(capa = "norma" || capa = "subasta", "Hito seleccionado · " & t & " · " & SUBSTITUTE(SUBSTITUTE(SELECTEDVALUE(Hitos[etiqueta]), UNICHAR(8203), ""), UNICHAR(8204), "") & " · " & a, '
     f'IF(n = 1, "Hito seleccionado · " & t & " · Res. MinTIC " & num & " del " & {fecha_es("f")}, t & " · " & a & " · " & n & " actos")))'),
    ("Hito chip", HITO1 + 'RETURN IF(sel && n = 1, SELECTEDVALUE(Hitos[id_registro]) & " · " & LOWER(SELECTEDVALUE(Hitos[estado_revision])), BLANK())'),
    ("Hito cambio 1", HITO1 + 'RETURN IF(NOT sel || n = 0, BLANK(), IF(n = 1, "•  " & SELECTEDVALUE(Hitos[aspecto_afectado]) & IF(ISBLANK(SELECTEDVALUE(Hitos[accion_acto])), "", " (" & LOWER(SELECTEDVALUE(Hitos[accion_acto])) & ")"), '
     '"•  " & CONCATENATEX(TOPN(4, FILTER(Hitos, Hitos[capa] = "acto"), Hitos[fecha_acto], ASC), Hitos[acto], ", ") & IF(n > 4, " …", "")))'),
    ("Hito cambio 2", HITO1 + 'VAR fr = SELECTEDVALUE(Hitos[frecuencias]) RETURN IF(NOT sel || n <> 1, BLANK(), IF(ISBLANK(fr), "•  Sin bloque de frecuencias en el registro", '
     '"•  Bloque " & fr & " MHz · " & SELECTEDVALUE(Hitos[banda])))'),
    ("Hito cambio 3", HITO1 + 'VAR f = SELECTEDVALUE(Hitos[fin_permiso]) RETURN IF(NOT sel || n <> 1, BLANK(), "•  " & IF(ISBLANK(f), "Fin del permiso por verificar", '
     f'"Vigencia del permiso hasta " & {fecha_es("f")}))'),
    ("Hito antes", HITO1 + 'RETURN IF(sel && n = 1 && SELECTEDVALUE(Hitos[accion_acto]) = "Cede", COALESCE(SELECTEDVALUE(Hitos[titular_antes]), "No registrado en la matriz"), "—")'),
    ("Hito después", HITO1 + 'RETURN IF(sel && n = 1 && SELECTEDVALUE(Hitos[accion_acto]) = "Cede", COALESCE(SELECTEDVALUE(Hitos[razon_social]), SELECTEDVALUE(Hitos[operador])), "—")'),
    ("Hito respaldo", HITO1 + 'VAR c = SELECTEDVALUE(Hitos[referencia_cctr]) VAR p = SELECTEDVALUE(Hitos[pagina_soporte]) '
     'RETURN IF(sel && n = 1, SELECTEDVALUE(Hitos[acto]) & IF(ISBLANK(p), "", " · " & p) & IF(ISBLANK(c), "", " · CCTR " & c), BLANK())'),
    ("Hito fechas", HITO1 + 'VAR e = SELECTEDVALUE(Hitos[inicio_estado]) VAR j = SELECTEDVALUE(Hitos[fecha_ejecutoria]) '
     f'RETURN IF(sel && n = 1, "Fecha efectiva y ejecutoria: " & IF(ISBLANK(e) && ISBLANK(j), "por verificar", '
     f'IF(ISBLANK(e), "efectiva por verificar", "efectiva " & {fecha_es("e")}) & " · " & IF(ISBLANK(j), "ejecutoria por verificar", "ejecutoria " & {fecha_es("j")})), BLANK())'),
]

QUITAR_TABLAS = ["Indicadores", "ReglasRevision", "Contraste", "Extraccion05", "BloqueadosV5", "Plan"]
QUITAR_MEDIDAS = ["Coincidencia ahora", "Coincidencia ahora texto", "Coincidencia antes texto", "Actos protegidos",
                  "Campos regenerados", "Documentos 05 extraídos", "Documentos 05 texto", "Documentos bloqueados",
                  "Documentos 05", "Iguales antes %", "Iguales ahora %", "Registros base calculada",
                  "Documentos no procesados", "Color destino", "Color control", "Color vigencia",
                  "MHz canalizados", "MHz canalizados texto", "MHz sin asignar", "MHz sin asignar texto"]
NUEVAS_COLS_BASE = ["razon_social", "expediente", "referencia_cctr", "fecha_ejecutoria", "id_acto_relacionado"]


def editar_modelo(sm):
    d = sm / "definition"
    for t in QUITAR_TABLAS:
        (d / "tables" / f"{t}.tmdl").unlink(missing_ok=True)
    # cultura: metadatos de Q&A que nombran tablas y medidas que ya no existen (Power BI los regenera)
    shutil.rmtree(d / "cultures", ignore_errors=True)
    model = leer(d / "model.tmdl")
    model = re.sub(r"\nref table (" + "|".join(QUITAR_TABLAS) + r")\b", "", model)
    model = re.sub(r"\nref cultureInfo [^\n]+", "", model)
    orden = json.loads(re.search(r"annotation PBI_QueryOrder = (\[.*?\])", model).group(1))
    orden = [x for x in orden if x not in QUITAR_TABLAS + ["RutaResumen"]] + [t[0] for t in NUEVAS_TABLAS]
    model = re.sub(r"annotation PBI_QueryOrder = \[.*?\]", "annotation PBI_QueryOrder = " + json.dumps(orden, ensure_ascii=False), model)
    model = model.replace("ref table Medidas", "\n".join(f"ref table {tmdl_name(t[0])}" for t in NUEVAS_TABLAS) + "\nref table Medidas")
    escribir(d / "model.tmdl", model)
    # parámetro del resumen v5
    ex = leer(d / "expressions.tmdl")
    ex = re.sub(r"expression RutaResumen = .*?(?=\nexpression |\Z)", "", ex, flags=re.S).rstrip() + "\n"
    escribir(d / "expressions.tmdl", ex)
    # relaciones: fuera la de Plan; nueva Franja → BandaEspectro
    rel = leer(d / "relationships.tmdl")
    bloques = re.split(r"\n(?=relationship )", rel.strip())
    bloques = [b for b in bloques if "Plan." not in b]
    bloques.append(f"relationship {gid('rel', 'Franja', 'BandaEspectro')}\n\tfromColumn: Franja.banda\n\ttoColumn: BandaEspectro.banda")
    escribir(d / "relationships.tmdl", "\n\n".join(bloques) + "\n")
    # BandaEspectro ya no lee Plan
    be = leer(d / "tables" / "BandaEspectro.tmdl")
    be = be.replace("List.Combine({BaseCalculada[banda], Plan[banda]})", "BaseCalculada[banda]")
    escribir(d / "tables" / "BandaEspectro.tmdl", be)
    # BaseCalculada: columnas para la ficha del bloque y los hitos
    bc = leer(d / "tables" / "BaseCalculada.tmdl")
    lista = '"ambito_geografico","territorios_incluidos","territorios_excluidos"'
    bc = bc.replace(lista, lista + "," + ",".join(f'"{c}"' for c in NUEVAS_COLS_BASE), 1)
    tipos = '{"territorios_excluidos", type text}'
    bc = bc.replace(tipos, tipos + ", " + ", ".join(f'{{"{c}", type date}}' if c == "fecha_ejecutoria" else f'{{"{c}", type text}}'
                                                      for c in NUEVAS_COLS_BASE), 1)
    cols = "".join(columna("BaseCalculada", c, DT if c == "fecha_ejecutoria" else TXT,
                           "dd/mm/yyyy" if c == "fecha_ejecutoria" else None) for c in NUEVAS_COLS_BASE)
    bc = bc.replace("\tpartition BaseCalculada = m", cols + "\tpartition BaseCalculada = m", 1)
    escribir(d / "tables" / "BaseCalculada.tmdl", bc)
    # tablas nuevas
    for nombre, cols, m, oculta in NUEVAS_TABLAS:
        escribir(d / "tables" / f"{nombre}.tmdl", tabla_m(nombre, [c if len(c) > 2 else (*c,) for c in cols], m, oculta))
    # medidas: quitar las del resumen v5 y de la canalización de prueba; agregar las nuevas
    med = leer(d / "tables" / "Medidas.tmdl")
    partes = re.split(r"\n(?=\tmeasure |\tcolumn |\tpartition )", med)
    cabeza, resto = partes[0], partes[1:]

    def nombre_medida(b):
        m = re.match(r"\tmeasure '((?:[^']|'')+)'|\tmeasure (\S+)", b)
        return (m.group(1) or m.group(2)).replace("''", "'") if m else None

    resto = [b for b in resto if nombre_medida(b) not in QUITAR_MEDIDAS]
    resto = [b.replace("estados + COUNTROWS(Plan)", "estados") for b in resto]
    nuevas = "".join(f"\tmeasure {tmdl_name(n)} = {e}\n\t\tlineageTag: {gid('medida', n)}\n\t\tdisplayFolder: Vistas de la propuesta\n\n"
                     for n, e in MEDIDAS)
    i = next(i for i, b in enumerate(resto) if not b.startswith("\tmeasure "))
    resto = resto[:i] + [nuevas.rstrip("\n") + "\n"] + resto[i:]
    escribir(d / "tables" / "Medidas.tmdl", "\n".join([cabeza] + resto))
    # comprobación: nada debe seguir nombrando lo quitado
    todo = "".join(leer(p) for p in d.rglob("*.tmdl"))
    for t in QUITAR_TABLAS:
        assert not re.search(rf"(?<![A-Za-z]){t}\[", todo), f"queda referencia a {t}"
    assert "RutaResumen" not in todo


# ======================================================================
#  INFORME (PBIR)
# ======================================================================
def L(v):
    if isinstance(v, bool):
        return {"expr": {"Literal": {"Value": "true" if v else "false"}}}
    if isinstance(v, (int, float)):
        return {"expr": {"Literal": {"Value": f"{v}D"}}}
    return {"expr": {"Literal": {"Value": "'" + str(v).replace("'", "''") + "'"}}}


def C(h):
    return {"solid": {"color": L(h)}}


def col(e, p):
    return {"Column": {"Expression": {"SourceRef": {"Entity": e}}, "Property": p}}


def mea(p, e="Medidas"):
    return {"Measure": {"Expression": {"SourceRef": {"Entity": e}}, "Property": p}}


def proj(field, display=None):
    kind = "Column" if "Column" in field else "Measure"
    ent, prop = field[kind]["Expression"]["SourceRef"]["Entity"], field[kind]["Property"]
    p = {"field": field, "queryRef": f"{ent}.{prop}", "nativeQueryRef": prop}
    if display:
        p["displayName"] = display
    return p


def obj(**props):
    return [{"properties": props}]


CONT = {"background": obj(show=L(False)), "border": obj(show=L(False)), "title": obj(show=L(False)),
        "dropShadow": obj(show=L(False)), "visualHeader": obj(show=L(False))}
CAL = "'Calibri'"


def fill_measure(m):
    return {"properties": {"fill": {"solid": {"color": {"expr": mea(m)}}}},
            "selector": {"data": [{"dataViewWildcard": {"matchingOption": 1}}]}}


def fill_default(c):
    return {"properties": {"fill": C(c)}}


def fill_value(e, p, v, c):
    return {"properties": {"fill": C(c)},
            "selector": {"data": [{"scopeId": {"Comparison": {"ComparisonKind": 0, "Left": col(e, p),
                                                              "Right": {"Literal": {"Value": "'" + v + "'"}}}}}]}}


def fill_series(m, c):
    return {"properties": {"fill": C(c)}, "selector": {"metadata": f"Medidas.{m}"}}


def texto(m, size, color=NAVY, negrita=False):
    o = {"dataLabels": obj(fontSize=L(size), color=C(color), fontFamily=L(CAL), **({"bold": L(True)} if negrita else {})),
         "categoryLabels": obj(show=L(False)), "card": obj(barShow=L(False)), "cardTitle": obj(show=L(False))}
    return {"visualType": "multiRowCard", "query": {"queryState": {"Values": {"projections": [proj(mea(m))]}}},
            "objects": o, "visualContainerObjects": CONT, "drillFilterOtherVisuals": True}


def slicer(field, single=True, sync=None):
    v = {"visualType": "slicer", "query": {"queryState": {"Values": {"projections": [proj(field)]}}},
         "objects": {"data": obj(mode=L("Dropdown")), "header": obj(show=L(False)),
                     "items": obj(fontSize=L(12), fontColor=C(NAVY), fontFamily=L(CAL)),
                     "selection": obj(selectAllCheckboxEnabled=L(not single), singleSelect=L(single))},
         "visualContainerObjects": CONT, "drillFilterOtherVisuals": True}
    if sync:
        v["syncGroup"] = {"groupName": sync, "fieldChanges": True, "filterChanges": True}
    return v


def boton(pagina):
    return {"visualType": "actionButton",
            "objects": {"icon": obj(shapeType=L("blank")), "fill": obj(show=L(False)), "outline": obj(show=L(False)),
                        "text": obj(show=L(False))},
            "visualContainerObjects": {**CONT, "visualLink": obj(show=L(True), type=L("PageNavigation"), navigationSection=L(pagina))},
            "drillFilterOtherVisuals": True}


def ejes(cat=True, cat_size=11, valor=False):
    return {"categoryAxis": obj(show=L(cat), showAxisTitle=L(False), fontSize=L(cat_size), labelColor=C(GREY), fontFamily=L(CAL)),
            "valueAxis": obj(show=L(valor), showAxisTitle=L(False), gridlineShow=L(False))}


def columnas(cat, m, fills, sort=None, labels=True, label_color=GREY, size=10.5):
    q = {"queryState": {"Category": {"projections": [proj(cat)]}, "Y": {"projections": [proj(mea(m), "MHz")]}}}
    if sort:
        q["sortDefinition"] = {"sort": [{"field": sort[0], "direction": sort[1]}], "isDefaultSort": False}
    o = {**ejes(cat_size=size), "labels": obj(show=L(labels), fontSize=L(size), color=C(label_color), fontFamily=L(CAL), labelDisplayUnits=L(1)),
         "legend": obj(show=L(False)), "dataPoint": fills}
    return {"visualType": "clusteredColumnChart", "query": q, "objects": o, "visualContainerObjects": CONT, "drillFilterOtherVisuals": True}


def barras(cat, m, fills, sort=None, label_color=NAVY, size=11):
    v = columnas(cat, m, fills, sort, True, label_color, size)
    v["visualType"] = "clusteredBarChart"
    v["objects"]["labels"] = obj(show=L(True), fontSize=L(size), color=C(label_color), fontFamily=L(CAL), labelDisplayUnits=L(1), bold=L(True))
    return v


def franja(filtro_banda=None, gris=False):
    """Franja de bloques: 120 columnas sin separación, color por titular al corte."""
    q = {"queryState": {"Category": {"projections": [proj(col("Franja", "p_global"))]},
                        "Y": {"projections": [proj(mea("Franja valor"), "Franja")]}},
         "sortDefinition": {"sort": [{"field": col("Franja", "p_global"), "direction": "Ascending"}], "isDefaultSort": False}}
    o = {"categoryAxis": obj(show=L(False), axisType=L("Scalar"), innerPadding=L(0)),
         "valueAxis": obj(show=L(False), gridlineShow=L(False), start=L(0), end=L(1)),
         "labels": obj(show=L(False)), "legend": obj(show=L(False)),
         "dataPoint": [fill_measure("Color franja fondo gris" if gris else "Color franja")]}
    v = {"visualType": "clusteredColumnChart", "query": q, "objects": o, "visualContainerObjects": CONT, "drillFilterOtherVisuals": True}
    return v


def filtro_cat(entidad, prop, valor):
    return {"name": gid("f", entidad, prop, valor)[:20].replace("-", ""), "field": col(entidad, prop), "type": "Categorical",
            "filter": {"Version": 2, "From": [{"Name": "t", "Entity": entidad, "Type": 0}],
                       "Where": [{"Condition": {"In": {"Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "t"}}, "Property": prop}}],
                                                        "Values": [[{"Literal": {"Value": "'" + valor + "'"}}]]}}}]}}


def filtro_medida(m, minimo=0):
    return {"name": gid("fm", m)[:20].replace("-", ""), "field": mea(m), "type": "Advanced",
            "filter": {"Version": 2, "From": [{"Name": "m", "Entity": "Medidas", "Type": 0}],
                       "Where": [{"Condition": {"Comparison": {"ComparisonKind": 1, "Left": {"Measure": {"Expression": {"SourceRef": {"Source": "m"}}, "Property": m}},
                                                               "Right": {"Literal": {"Value": f"{minimo}D"}}}}}]}}


def combo_tope(k):
    cat = col(f"OpCat{k}", "operador")
    q = {"queryState": {"Category": {"projections": [proj(cat, "Operador")]},
                        "Y": {"projections": [proj(mea(f"MHz cat {k} (op)"), "MHz asignados")]},
                        "Y2": {"projections": [proj(mea(f"Tope cat {k} (op)"), "Tope vigente")]}},
         "sortDefinition": {"sort": [{"field": mea(f"MHz cat {k} (op)"), "direction": "Descending"}], "isDefaultSort": False}}
    o = {**ejes(cat_size=11), "labels": obj(show=L(True), fontSize=L(11), color=C(GREY), fontFamily=L(CAL), labelDisplayUnits=L(1)),
         "legend": obj(show=L(False)), "valueAxis": obj(show=L(False), secShow=L(False), gridlineShow=L(False), start=L(0)),
         "lineStyles": obj(strokeWidth=L(3), showMarker=L(False)),
         "dataPoint": [fill_series(f"MHz cat {k} (op)", PALE), fill_series(f"Tope cat {k} (op)", LINE)]}
    return {"visualType": "lineClusteredColumnComboChart", "query": q, "objects": o, "visualContainerObjects": CONT, "drillFilterOtherVisuals": True}


def tabla(campos, sort=None, header_bg="#e2ebf7", size=12, totals=False):
    q = {"queryState": {"Values": {"projections": [proj(f, d) for f, d in campos]}}}
    if sort:
        q["sortDefinition"] = {"sort": [{"field": sort[0], "direction": sort[1]}], "isDefaultSort": False}
    return {"visualType": "tableEx", "query": q,
            "objects": {"columnHeaders": obj(fontColor=C(NAVY), backColor=C(header_bg), fontFamily=L(CAL), fontSize=L(size), bold=L(True),
                                             autoSizeColumnWidth=L(True), columnAdjustment=L("growToFit")),
                        "values": obj(fontColorPrimary=C(NAVY), fontColorSecondary=C(NAVY), backColorPrimary=C("#ffffff"),
                                      backColorSecondary=C("#ffffff"), fontSize=L(size), fontFamily=L(CAL)),
                        "grid": obj(gridVertical=L(False), gridHorizontal=L(True), gridHorizontalColor=C("#e3e8ed"), rowPadding=L(6)),
                        "total": obj(totals=L(totals), fontFamily=L(CAL), fontSize=L(size), fontColor=C(NAVY))},
            "visualContainerObjects": CONT, "drillFilterOtherVisuals": True}


def dispersion(x, y, capas, etiquetas=False, color_label="#ffffff", size_label=9.5, filtros_capa=None, colores=None):
    q = {"queryState": {"Category": {"projections": [proj(col("Hitos", "etiqueta"))]},
                        "Series": {"projections": [proj(col("Hitos", "capa"))]},
                        "X": {"projections": [proj(mea(x))]}, "Y": {"projections": [proj(mea(y))]},
                        "Size": {"projections": [proj(mea("Hito tamaño"))]}}}
    x_min = 1994 + (232 - 257.5) / 25.578
    x_max = 1994 + (1100 - 257.5) / 25.578
    o = {"categoryAxis": obj(show=L(False), start=L(round(x_min, 3)), end=L(round(x_max, 3)), gridlineShow=L(False)),
         "valueAxis": obj(show=L(False), start=L(-530), end=L(-165), gridlineShow=L(False)),
         "categoryLabels": obj(show=L(etiquetas), color=C(color_label), fontSize=L(size_label), fontFamily=L(CAL), bold=L(True)),
         "legend": obj(show=L(False)), "bubbles": obj(bubbleSize=L(-12)),
         "dataPoint": [fill_value("Hitos", "capa", c, h) for c, h in (colores or capas)]}
    return {"visualType": "scatterChart", "query": q, "objects": o, "visualContainerObjects": CONT, "drillFilterOtherVisuals": True}


NAV = {"inicio": (118, 186), "bandas_imt": (215, 318), "bloques_franjas": (345, 425), "topes_oscar": (460, 620),
       "subastas": (655, 742), "linea_hitos": (905, 1048)}


def navegacion(actual):
    return [((x0, 6, x1 - x0, 32), boton(p), None) for p, (x0, x1) in NAV.items() if p != actual]


def R(x0, y0, x1, y1):
    return (x0, y0, x1 - x0, y1 - y0)


# ---------------------------------------------------------------- páginas
def pagina_inicio():
    bg = (12, 400)
    borrar = [
        (26, 98, 640, 121, bg), (684, 52, 952, 116, bg), (975, 82, 1249, 110, LIGHT),
        (42, 138, 312, 183, LIGHT), (45, 209, 238, 235, LIGHT),
        (334, 128, 946, 247, bg),
        (976, 138, 1248, 183, LIGHT), (976, 183, 1250, 207, LIGHT), (978, 209, 1222, 235, LIGHT),
        (44, 301, 240, 329, "#ffffff"), (628, 272, 728, 299, "#ffffff"), (38, 330, 752, 484, "#ffffff"), (630, 300, 752, 336, "#ffffff"),
        (796, 301, 1100, 329, "#ffffff"), (792, 333, 1248, 460, "#ffffff"), (796, 463, 1140, 486, "#ffffff"),
        (158, 519, 220, 550, LIGHT), (255, 519, 700, 552, LIGHT),
        (52, 574, 380, 703, "#ffffff"), (400, 569, 760, 592, LIGHT), (398, 598, 905, 632, LIGHT),
        (384, 632, 918, 653, LIGHT), (400, 661, 664, 689, LIGHT), (1206, 576, 1240, 611, LIGHT),
        (921, 621, 1205, 664, LIGHT), (921, 667, 1245, 692, LIGHT),
    ]
    img = fondo(22, borrar)
    banda = col("BandaEspectro", "banda")
    v = [
        (R(26, 98, 760, 121), texto("Inicio subtítulo", 11.5, GREY), None),
        (R(972, 80, 1251, 111), slicer(col("Cortes", "etiqueta"), sync="FechaCorte"), None),
        (R(40, 136, 316, 186), texto("MHz vigentes texto", 25, BLUE, True), None),
        (R(974, 136, 1250, 184), texto("Próximo vencimiento texto", 22, NAVY, True), None),
        (R(974, 182, 1252, 208), texto("Inicio vencimiento detalle", 11.5), None),
        (R(40, 330, 752, 486), columnas(banda, "MHz vigentes", [fill_default(MID)], sort=(banda, "Ascending")), None),
        (R(792, 333, 1248, 465), barras(col("BaseCalculada", "operador"), "MHz vigentes", [fill_default(MID)],
                                         sort=(mea("MHz vigentes"), "Descending")), None),
        (R(256, 517, 1240, 553), texto("Inicio resumen título", 15.5, NAVY, True), None),
        (R(56, 576, 380, 626), texto("Inicio resumen MHz", 25, BLUE, True), None),
        (R(56, 624, 380, 650), texto("Inicio resumen detalle", 12.5), None),
        (R(400, 568, 900, 593), texto("Inicio bloques título", 11.5, GREY, True), None),
        (R(403, 600, 898, 630), franja(gris=True), [filtro_medida("Franja visible inicio")]),
        (R(394, 631, 520, 653), texto("Franja mínimo", 9.5, GREY), None),
        (R(862, 631, 960, 653), texto("Franja máximo", 9.5, GREY), None),
        (R(920, 666, 1250, 692), texto("Corte se conserva", 10.5, GREY), None),
        (R(923, 574, 1201, 611), boton("bloques_franjas"), None),
    ] + navegacion("inicio")
    return "inicio", "Inicio", img, v, []


def pagina_bandas():
    bg = (12, 400)
    borrar = [(24, 56, 520, 125, bg), (558, 82, 755, 110, "#ffffff"), (776, 52, 1015, 116, bg), (1033, 82, 1249, 110, LIGHT),
              (20, 127, 1258, 224, bg), (27, 234, 1253, 619, "#ffffff"), (40, 646, 700, 681, LIGHT),
              (712, 649, 958, 677, BLUE), (974, 641, 1250, 686, LIGHT), (24, 696, 1100, 720, bg)]
    textos = [(26, 60, "Bandas IMT · asignado", 26.2, NAVY, True),
              (26, 99, "Comparación entre bandas en un mismo corte", 15.2, GREY, False)]
    img = fondo(23, borrar, textos)
    v = [
        (R(556, 80, 757, 112), slicer(col("BandaModo", "modo"), single=False), None),
        (R(1031, 80, 1251, 111), slicer(col("Cortes", "etiqueta"), sync="FechaCorte"), None),
        (R(30, 238, 1250, 616), tabla([(col("BandaModo", "banda"), "Banda"), (col("BandaModo", "modo"), "Modo"),
                                       (mea("Asignados banda"), "Asignados (MHz)"), (mea("Corte texto"), "Corte")],
                                      sort=(col("BandaModo", "banda"), "Ascending"), size=13, totals=True), None),
        (R(46, 648, 700, 680), texto("Bandas selección texto", 13.5, NAVY, True), None),
        (R(712, 647, 960, 679), texto("Bandas botón", 11.5, "#ffffff", True), None),
        (R(706, 644, 963, 681), boton("bloques_franjas"), None),
    ] + navegacion("bandas_imt")
    return "bandas_imt", "Bandas IMT", img, v, []


FILAS_BLOQUES = [  # banda, y de la franja, color del fondo de la fila, secciones (x0, x1)
    ("700 MHz", 190, LIGHT), ("850 MHz", 279, "#ffffff"), ("1900 MHz", 349, "#ffffff"),
    ("AWS", 419, "#ffffff"), ("2500 MHz", 489, LIGHT), ("3500 MHz", 560, "#ffffff")]
SECCIONES_X = {"asc2": (165, 483), "desc2": (521, 839), "asc3": (165, 407), "tdd3": (433, 571), "desc3": (597, 839), "tdd1": (165, 839)}


def pagina_bloques():
    borrar = [(558, 82, 710, 110, "#ffffff"), (730, 82, 880, 110, "#ffffff"), (902, 82, 1059, 110, "#ffffff"),
              (1080, 82, 1249, 110, LIGHT),
              (150, 142, 848, 242, LIGHT), (150, 247, 848, 307, "#ffffff"), (150, 317, 848, 377, "#ffffff"),
              (150, 387, 848, 447, "#ffffff"), (150, 460, 848, 523, LIGHT), (150, 527, 848, 599, "#ffffff"),
              (40, 601, 852, 662, "#ffffff"), (40, 663, 852, 692, "#ffffff"),
              (890, 145, 928, 178, LIGHT), (888, 181, 1249, 264, LIGHT), (1006, 276, 1249, 483, LIGHT),
              (888, 516, 1249, 612, LIGHT), (893, 626, 1240, 670, LIGHT)]
    cuadros, textos = leyenda_bloques(609, 636)
    img = fondo(24, borrar, textos, cuadros)
    v = [
        (R(556, 80, 712, 112), slicer(col("BandaEspectro", "banda"), single=False), None),
        (R(728, 80, 882, 112), slicer(col("BaseCalculada", "operador"), single=False), None),
        (R(900, 80, 1061, 112), slicer(col("BaseCalculada", "duplexacion"), single=False), None),
        (R(1078, 80, 1251, 111), slicer(col("Cortes", "etiqueta"), sync="FechaCorte"), None),
    ]
    franjas = []
    for banda, y, fondo_fila in FILAS_BLOQUES:
        vis = franja(gris=fondo_fila == LIGHT)
        franjas.append(len(v))
        v.append((R(165, y, 839, y + 18), vis, [filtro_cat("Franja", "banda", banda)]))
        for sec, (x0, x1) in (("asc", SECCIONES_X["asc2"]), ("desc", SECCIONES_X["desc2"])) if banda not in ("2500 MHz", "3500 MHz") else \
                ((("asc", SECCIONES_X["asc3"]), ("tdd", SECCIONES_X["tdd3"]), ("desc", SECCIONES_X["desc3"])) if banda == "2500 MHz"
                 else (("tdd", SECCIONES_X["tdd1"]),)):
            v.append((R(x0 - 4, y - 26, x1, y - 3), texto("Sección etiqueta", 10.5, GREY),
                      [filtro_cat("FranjaSeccion", "banda", banda), filtro_cat("FranjaSeccion", "seccion", sec)]))
    v += [
        (R(926, 182, 1250, 236), texto("Ficha titular", 13.5, NAVY, True), None),
        (R(892, 236, 1250, 264), texto("Ficha línea", 12.5), None),
    ]
    for i, m in enumerate(["Ficha acto vigente", "Ficha acto original", "Ficha fecha efectiva", "Ficha vencimiento",
                           "Ficha expediente", "Ficha obligación", "Ficha revisión"]):
        y = 277 + i * 29.8
        v.append((R(1006, y, 1250, y + 26), texto(m, 11.5, NAVY, True), None))
    v += [
        (R(900, 516, 1248, 614), tabla([(col("BaseCalculada", "fecha_acto"), "Fecha"), (col("BaseCalculada", "acto"), "Acto"),
                                        (col("BaseCalculada", "accion_acto"), "Acción")],
                                       sort=(col("BaseCalculada", "fecha_acto"), "Ascending"), header_bg=LIGHT, size=11),
         [filtro_medida("Ficha historial")]),
        (R(896, 675, 1193, 712), boton("linea_hitos"), None),
    ] + navegacion("bloques_franjas")
    interacciones = [(a, b) for a in franjas for b in franjas if a != b]
    return "bloques_franjas", "Bloques", img, v, interacciones


def pagina_topes():
    bg = (12, 400)
    borrar = [(465, 82, 636, 110, LIGHT), (657, 82, 802, 110, "#ffffff"), (822, 82, 1045, 110, "#ffffff"),
              (1059, 52, 1258, 118, bg)]
    for x in (26, 443, 858):
        borrar += [(x + 12, 140, x + 392, 200, "#ffffff"), (x + 10, 200, x + 392, 470, "#ffffff")]
    borrar += [(78, 484, 400, 509, bg), (455, 482, 740, 511, bg), (795, 482, 1080, 511, bg),
               (40, 528, 900, 562, LIGHT), (50, 578, 321, 658, "#ffffff"), (351, 578, 622, 658, "#ffffff"),
               (652, 578, 923, 620, "#ffffff"), (942, 568, 1234, 668, LIGHT),
               (896, 679, 1189, 707, BLUE), (1206, 676, 1240, 711, LIGHT)]
    textos = [(82, 487, "Tope vigente (09_Reglas_Topes)", 15.1, NAVY, False)]
    img = fondo(25, borrar, textos)
    v = [
        (R(463, 80, 638, 111), slicer(col("Cortes", "etiqueta"), sync="FechaCorte"), None),
        (R(655, 80, 804, 112), slicer(col("BaseCalculada", "operador"), single=False), None),
        (R(826, 84, 1046, 110), texto("Regla aplicable", 12.5), None),
    ]
    for k, x in zip((1, 2, 3), (26, 443, 858)):
        v += [(R(x + 14, 140, x + 390, 172), texto(f"Cat {k} título", 14.5, NAVY, True), None),
              (R(x + 14, 172, x + 390, 199), texto(f"Cat {k} subtítulo", 11.5, GREY), None),
              (R(x + 12, 205, x + 390, 468), combo_tope(k), None)]
    v += [
        (R(46, 528, 1240, 562), texto("Topes detalle título", 15.5, NAVY, True), None),
        (R(54, 578, 322, 620), texto("Topes detalle MHz", 21, NAVY, True), None),
        (R(54, 622, 322, 650), texto("Topes detalle desglose", 11.5, GREY), None),
        (R(355, 578, 623, 620), texto("Topes detalle tope", 21, NAVY, True), None),
        (R(355, 622, 623, 650), texto("Topes detalle regla", 11.5, GREY), None),
        (R(656, 578, 924, 620), texto("Topes detalle margen", 21, NAVY, True), None),
        (R(894, 677, 1192, 709), texto("Topes botón", 11.5, "#ffffff", True), None),
        (R(890, 674, 1194, 711), boton("bloques_franjas"), None),
    ] + navegacion("topes_oscar")
    return "topes_oscar", "Operadores y topes", img, v, []


def pagina_linea():
    bg = (12, 400)
    e = json.loads((HERE_DATOS / "elementos.json").read_text())["29"]
    auto = []
    for d in e["draws"]:  # círculos y rombos del ejemplo
        x0, y0, x1, y1 = d["r"]
        if 165 < y0 < 525 and 240 < x0 < 1092 and (x1 - x0) < 40 and (y1 - y0) < 40:
            auto.append((x0 - 2, y0 - 2, x1 + 2, y1 + 2, (205, (y0 + y1) / 2)))
    for s in e["spans"]:
        x0, y0, x1, y1 = s["r"]
        if 170 < y0 < 525 and x0 > 255 and not re.fullmatch(r"(19|20)\d\d", s["t"].strip()) and s["t"].strip() != "Sin fecha efectiva":
            auto.append((x0 - 2, y0 - 1, x1 + 2, y1 + 1, (1102 if x0 > 1095 else 205, (y0 + y1) / 2)))
    borrar = [(26, 98, 640, 121, bg), (458, 52, 852, 118, bg), (862, 82, 1045, 110, "#ffffff"), (1059, 52, 1258, 118, bg),
              (40, 551, 832, 586, LIGHT), (842, 559, 1066, 577, "#e2ebf7"), (42, 619, 452, 690, LIGHT),
              (466, 662, 623, 699, "#ffffff"), (685, 654, 868, 699, "#ffffff"), (876, 622, 1182, 672, LIGHT),
              (876, 675, 1222, 713, LIGHT)]
    borrar.append((210, 378, 242, 410, (205, 393)))  # marcador «1» del ejemplo
    img = fondo(28, borrar, auto_borrar=auto)
    capas = [("acto", NAVY), ("subasta", "#9ebaf1"), ("norma", NAVY)]
    v = [
        (R(26, 98, 760, 121), texto("Línea subtítulo", 11.5, GREY), None),
        (R(860, 80, 1047, 112), slicer(col("Hitos", "tipo"), single=False), None),
        (R(232, 165, 1100, 530), dispersion("Hito x", "Hito y", capas), None),
        (R(232, 165, 1100, 530), dispersion("Hito x número", "Hito y", capas, etiquetas=True, color_label="#ffffff",
                                            colores=[("acto", NAVY), ("subasta", "#9ebaf1"), ("norma", NAVY)]),
         [filtro_cat("Hitos", "capa", "acto")]),
        (R(232, 165, 1100, 530), dispersion("Hito x nombre", "Hito y nombre", capas, etiquetas=True, color_label=NAVY, size_label=9,
                                            colores=[("acto", "#ffffff"), ("subasta", "#ffffff"), ("norma", "#f7f8fb")]),
         [{**filtro_cat("Hitos", "capa", "norma"), "filter": {
             "Version": 2, "From": [{"Name": "t", "Entity": "Hitos", "Type": 0}],
             "Where": [{"Condition": {"In": {"Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "t"}}, "Property": "capa"}}],
                                              "Values": [[{"Literal": {"Value": "'norma'"}}], [{"Literal": {"Value": "'subasta'"}}]]}}}]}}]),
    ]
    for t, y in (("Asignación y subastas", 267), ("Renovación", 319), ("Modificación", 356), ("Cesión", 393),
                 ("Devolución y terminación", 430), ("Recursos y otros", 504)):
        v.append((R(1138, y - 11, 1240, y + 12), texto(f"Sin fecha · {t}", 10.5, BROWN, True), None))
    v += [
        (R(46, 552, 834, 586), texto("Hito título", 15.5, NAVY, True), None),
        (R(842, 556, 1068, 581), texto("Hito chip", 10.5, CHIP, True), None),
        (R(43, 618, 455, 642), texto("Hito cambio 1", 11.5), None),
        (R(43, 640, 455, 664), texto("Hito cambio 2", 11.5), None),
        (R(43, 662, 455, 686), texto("Hito cambio 3", 11.5), None),
        (R(468, 662, 622, 698), texto("Hito antes", 11), None),
        (R(687, 655, 868, 698), texto("Hito después", 10.5, NAVY, True), None),
        (R(876, 621, 1182, 646), texto("Hito respaldo", 11.5, NAVY, True), None),
        (R(876, 646, 1182, 672), texto("Hito fechas", 11.5), None),
    ] + navegacion("linea_hitos")
    return "linea_hitos", "Línea de tiempo", img, v, []


HERE_DATOS = pathlib.Path(sys.argv[4]) if len(sys.argv) > 4 else pathlib.Path(".")
QUITAR_PAGINAS = ["calidad", "espectro_banda", "bloques", "topes", "linea_tiempo"]
QUITAR_FONDOS = ["fondo_calidad.png", "fondo_espectro_banda.png", "fondo_bloques.png", "fondo_topes.png", "fondo_linea_tiempo.png"]
ORDEN = ["resumen", "inicio", "bandas_imt", "bloques_franjas", "topes_oscar", "subastas", "linea_hitos", "contraprestacion"]


def editar_informe(rep):
    d = rep / "definition"
    for p in QUITAR_PAGINAS:
        shutil.rmtree(d / "pages" / p, ignore_errors=True)
    res = rep / "StaticResources" / "RegisteredResources"
    for f in QUITAR_FONDOS:
        (res / f).unlink(missing_ok=True)
    paginas = [pagina_inicio(), pagina_bandas(), pagina_bloques(), pagina_topes(), pagina_linea()]
    nuevos = []
    for pname, display, img, visuales, inter in paginas:
        archivo = f"fondo_{pname}.png"
        img.save(res / archivo, optimize=True)
        nuevos.append(archivo)
        pd = d / "pages" / pname
        nombres = []
        for i, (rect, vis, filtros) in enumerate(visuales):
            vn = vname(pname, str(i), vis["visualType"])
            nombres.append(vn)
            x, y, w, h = rect
            cont = {"$schema": f"{SCH}/visualContainer/1.0.0/schema.json", "name": vn,
                    "position": {"x": round(x, 1), "y": round(y, 1), "z": (i + 1) * 1000, "width": round(w, 1), "height": round(h, 1),
                                 "tabOrder": (i + 1) * 1000},
                    "visual": vis}
            if filtros:
                cont["filterConfig"] = {"filters": filtros}
            escribir(pd / "visuals" / vn / "visual.json", json.dumps(cont, ensure_ascii=False, indent=2))
        page = {"$schema": f"{SCH}/page/1.0.0/schema.json", "name": pname, "displayName": display,
                "displayOption": "FitToPage", "height": H, "width": W,
                "objects": {"background": [{"properties": {
                    "image": {"image": {"name": L(archivo),
                                        "url": {"expr": {"ResourcePackageItem": {"PackageName": "RegisteredResources", "PackageType": 1, "ItemName": archivo}}},
                                        "scaling": L("Fit")}},
                    "transparency": L(0)}}],
                    "outspace": [{"properties": {"color": C("#e9ecef")}}]}}
        if inter:
            page["visualInteractions"] = [{"source": nombres[a], "target": nombres[b], "type": "NoFilter"} for a, b in inter]
        escribir(pd / "page.json", json.dumps(page, ensure_ascii=False, indent=2))
    # orden de páginas
    pj = json.loads(leer(d / "pages" / "pages.json"))
    pj["pageOrder"] = ORDEN
    pj["activePageName"] = "inicio"
    escribir(d / "pages" / "pages.json", json.dumps(pj, ensure_ascii=False, indent=2))
    # recursos registrados
    rj = json.loads(leer(d / "report.json"))
    for pkg in rj.get("resourcePackages", []):
        if pkg.get("name") == "RegisteredResources":
            pkg["items"] = [it for it in pkg["items"] if it.get("name") not in QUITAR_FONDOS]
            pkg["items"] += [{"name": n, "path": n, "type": "Image"} for n in nuevos]
    escribir(d / "report.json", json.dumps(rj, ensure_ascii=False, indent=2))


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    shutil.copytree(SRC, OUT, ignore=shutil.ignore_patterns(".DS_Store", "__pycache__", "cache.abf", "localSettings.json"))
    editar_modelo(OUT / f"{NAME}.SemanticModel")
    editar_informe(OUT / f"{NAME}.Report")
    shutil.copy(__file__, OUT / "_generador" / "vistas_oscar.py")
    print("ok", OUT, "medidas nuevas:", len(MEDIDAS))


if __name__ == "__main__":
    main()
