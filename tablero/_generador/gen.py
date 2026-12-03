"""Genera el proyecto Power BI (PBIP: informe PBIR + modelo TMDL) del Tablero ED08."""
import json, uuid, hashlib, shutil, pathlib, sys

HERE = pathlib.Path(__file__).parent
OUT = pathlib.Path(sys.argv[1])
NAME = "Tablero_ED08"
RECTS = {p: json.loads((HERE / "out" / f"rects_{p}.json").read_text()) for p in ["p1", "p2", "p3", "p4", "p5", "p6", "p7", "p8"]}

def gid(*k):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "ed08/" + "/".join(k)))

def vname(*k):
    return hashlib.sha1("/".join(k).encode()).hexdigest()[:20]

def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, (dict, list)):
        content = json.dumps(content, ensure_ascii=False, indent=2)
    path.write_text(content, encoding="utf-8")

# ---------------------------------------------------------------- colores
ANE, ANE_DARK, ANE2, GOV, ACCENT = "#005a70", "#00445a", "#0b7d97", "#0943b5", "#f6b800"
INK, INK2, INK3, GRID = "#1f2d3d", "#52667a", "#7b8a99", "#edf0f3"
OK, WARN, BAD, NEUTRAL = "#2f855a", "#b7791f", "#c0392b", "#9fb3c8"
GRUPOS = [("CLARO", "#0083a3"), ("TIGO", "#c98a00"), ("MOVISTAR", "#3366cc"),
          ("WOM", "#d4572a"), ("UT TIGO-MOVISTAR", "#13a3a3"), ("Otros", "#9aa5b1")]
PART1, PART2, PART3 = "#0083a3", "#c98a00", "#c5ccd3"

# ======================================================================
#  MODELO SEMÁNTICO (TMDL)
# ======================================================================
def m_block(code):
    """Indenta una expresión M para la propiedad source de una partición."""
    return "\n".join("\t\t\t\t" + ln if ln.strip() else "" for ln in code.strip("\n").split("\n"))

def column(table, name, dtype, fmt=None, hidden=False, sort_by=None, summarize="none"):
    s = f"\tcolumn {name}\n\t\tdataType: {dtype}\n"
    if fmt:
        s += f"\t\tformatString: {fmt}\n"
    if hidden:
        s += "\t\tisHidden\n"
    s += f"\t\tlineageTag: {gid('col', table, name)}\n\t\tsummarizeBy: {summarize}\n\t\tsourceColumn: {name}\n"
    if sort_by:
        s += f"\t\tsortByColumn: {sort_by}\n"
    s += "\n\t\tannotation SummarizationSetBy = Automatic\n\n"
    return s

def table_m(name, cols, mcode, hidden=False):
    s = f"table {name}\n"
    if hidden:
        s += "\tisHidden\n"
    s += f"\tlineageTag: {gid('table', name)}\n\n"
    for c in cols:
        s += column(name, *c[:2], **(c[2] if len(c) > 2 else {}))
    s += f"\tpartition {name} = m\n\t\tmode: import\n\t\tsource =\n{m_block(mcode)}\n\n"
    s += "\tannotation PBI_ResultType = Table\n"
    return s

TXT, INT, DBL, DT = "string", "int64", "double", "dateTime"
N0 = {"fmt": "#,0"}
CLEAN = '''    Vacios = Table.ReplaceValue({src}, "", null, Replacer.ReplaceValue, Table.ColumnNames({src})),'''

M_INGRESO = '''
let
    Origen = Excel.Workbook(File.Contents(RutaMatriz), true, true),
    Hoja = Origen{[Item="01_Ingreso",Kind="Sheet"]}[Data],
    Columnas = Table.SelectColumns(Hoja, {"id_registro","id_acto","tipo_acto","numero_acto","fecha_acto","accion_acto","operador","banda","duplexacion","inferior_1_mhz","superior_1_mhz","inferior_2_mhz","superior_2_mhz","estado_revision","aspecto_afectado","contraprestacion_total_cop","contraprestacion_pecuniaria_cop","obligaciones_hacer_cop"}, MissingField.UseNull),
    Vacios = Table.ReplaceValue(Columnas, "", null, Replacer.ReplaceValue, Table.ColumnNames(Columnas)),
    ConDatos = Table.SelectRows(Vacios, each [id_registro] <> null),
    Tipos = Table.TransformColumnTypes(ConDatos, {{"id_registro", type text}, {"id_acto", type text}, {"tipo_acto", type text}, {"numero_acto", type text}, {"fecha_acto", type date}, {"accion_acto", type text}, {"operador", type text}, {"banda", type text}, {"duplexacion", type text}, {"inferior_1_mhz", type number}, {"superior_1_mhz", type number}, {"inferior_2_mhz", type number}, {"superior_2_mhz", type number}, {"estado_revision", type text}, {"aspecto_afectado", type text}, {"contraprestacion_total_cop", type number}, {"contraprestacion_pecuniaria_cop", type number}, {"obligaciones_hacer_cop", type number}}, "en-US"),
    Limpio = Table.TransformColumns(Tipos, {{"id_registro", Text.Trim, type text}, {"id_acto", Text.Trim, type text}, {"operador", each if _ = null then null else Text.Upper(Text.Trim(_)), type text}, {"banda", each if _ = null then null else Text.Trim(_), type text}})
in
    Limpio
'''
COLS_INGRESO = [("id_registro", TXT), ("id_acto", TXT), ("tipo_acto", TXT), ("numero_acto", TXT),
                ("fecha_acto", DT, {"fmt": "dd/mm/yyyy"}), ("accion_acto", TXT), ("operador", TXT), ("banda", TXT),
                ("duplexacion", TXT), ("inferior_1_mhz", DBL), ("superior_1_mhz", DBL), ("inferior_2_mhz", DBL),
                ("superior_2_mhz", DBL), ("estado_revision", TXT), ("aspecto_afectado", TXT),
                ("contraprestacion_total_cop", DBL, N0), ("contraprestacion_pecuniaria_cop", DBL, N0),
                ("obligaciones_hacer_cop", DBL, N0)]

M_ACTOS = '''
let
    Agrupado = Table.Group(Ingreso, {"id_acto"}, {{"Filas", each _, type table}}),
    Datos = Table.AddColumn(Agrupado, "Datos", each
        let
            f = [Filas],
            p = Table.First(f),
            bandas = List.RemoveNulls(f[banda]),
            total = List.Max(f[contraprestacion_total_cop]),
            pec0 = List.Max(f[contraprestacion_pecuniaria_cop]),
            obl0 = List.Max(f[obligaciones_hacer_cop]),
            pec = if pec0 = null then 0 else pec0,
            obl = if obl0 = null then 0 else obl0,
            otorgaRenueva = List.Contains({"Otorga", "Renueva"}, p[accion_acto]),
            conValor = otorgaRenueva and total <> null and total > 0,
            anio = if p[fecha_acto] = null then null else Date.Year(p[fecha_acto]),
            tipo = if p[tipo_acto] = "Resolución" then "Res. " else if p[tipo_acto] = null then "" else p[tipo_acto] & " ",
            numero = if p[numero_acto] = null then "s/n" else p[numero_acto]
        in
            [
                tipo_acto = p[tipo_acto],
                numero_acto = p[numero_acto],
                fecha_acto = p[fecha_acto],
                anio_acto = anio,
                anio_texto = if anio = null then "Sin fecha" else Text.From(anio),
                acto = tipo & numero & (if anio = null then "" else "/" & Text.From(anio)),
                accion_acto = p[accion_acto],
                aspecto_afectado = p[aspecto_afectado],
                estado_revision = p[estado_revision],
                operador = p[operador],
                banda = if List.IsEmpty(bandas) then null else List.First(bandas),
                registros = Table.RowCount(f),
                contra_total_cop = if conValor then total else null,
                contra_pecuniaria_cop = if conValor then pec else null,
                contra_obligaciones_cop = if conValor then obl else null,
                contra_por_desagregar_cop = if conValor then List.Max({0, total - pec - obl}) else null
            ]),
    SinFilas = Table.RemoveColumns(Datos, {"Filas"}),
    Expandido = Table.ExpandRecordColumn(SinFilas, "Datos", {"tipo_acto","numero_acto","fecha_acto","anio_acto","anio_texto","acto","accion_acto","aspecto_afectado","estado_revision","operador","banda","registros","contra_total_cop","contra_pecuniaria_cop","contra_obligaciones_cop","contra_por_desagregar_cop"}),
    Tipos = Table.TransformColumnTypes(Expandido, {{"id_acto", type text}, {"tipo_acto", type text}, {"numero_acto", type text}, {"fecha_acto", type date}, {"anio_acto", Int64.Type}, {"anio_texto", type text}, {"acto", type text}, {"accion_acto", type text}, {"aspecto_afectado", type text}, {"estado_revision", type text}, {"operador", type text}, {"banda", type text}, {"registros", Int64.Type}, {"contra_total_cop", type number}, {"contra_pecuniaria_cop", type number}, {"contra_obligaciones_cop", type number}, {"contra_por_desagregar_cop", type number}})
in
    Tipos
'''
COLS_ACTOS = [("id_acto", TXT), ("tipo_acto", TXT), ("numero_acto", TXT), ("fecha_acto", DT, {"fmt": "dd/mm/yyyy"}),
              ("anio_acto", INT, {"fmt": "0"}), ("anio_texto", TXT), ("acto", TXT), ("accion_acto", TXT),
              ("aspecto_afectado", TXT), ("estado_revision", TXT), ("operador", TXT), ("banda", TXT),
              ("registros", INT, {"fmt": "0"}), ("contra_total_cop", DBL, N0), ("contra_pecuniaria_cop", DBL, N0),
              ("contra_obligaciones_cop", DBL, N0), ("contra_por_desagregar_cop", DBL, N0)]

M_OBLIG = '''
let
    Origen = Excel.Workbook(File.Contents(RutaMatriz), true, true),
    Hoja = Origen{[Item="02_Obligaciones_Hacer",Kind="Sheet"]}[Data],
    Columnas = Table.SelectColumns(Hoja, {"id_obligacion","id_acto","tipo_obligacion","objeto_obligacion","cantidad_comprometida","unidad","valor_obligacion_cop"}, MissingField.UseNull),
    Vacios = Table.ReplaceValue(Columnas, "", null, Replacer.ReplaceValue, Table.ColumnNames(Columnas)),
    ConDatos = Table.SelectRows(Vacios, each [id_obligacion] <> null),
    Tipos = Table.TransformColumnTypes(ConDatos, {{"id_obligacion", type text}, {"id_acto", type text}, {"tipo_obligacion", type text}, {"objeto_obligacion", type text}, {"cantidad_comprometida", type number}, {"unidad", type text}, {"valor_obligacion_cop", type number}}, "en-US"),
    Limpio = Table.TransformColumns(Tipos, {{"id_acto", Text.Trim, type text}})
in
    Limpio
'''
COLS_OBLIG = [("id_obligacion", TXT), ("id_acto", TXT), ("tipo_obligacion", TXT), ("objeto_obligacion", TXT),
              ("cantidad_comprometida", DBL, N0), ("unidad", TXT), ("valor_obligacion_cop", DBL, N0)]

M_BASE = '''
let
    Origen = Excel.Workbook(File.Contents(RutaMatriz), true, true),
    Hoja = Origen{[Item="03_Base_Calculada",Kind="Sheet"]}[Data],
    Columnas = Table.SelectColumns(Hoja, {"id_registro","id_acto","id_permiso","id_segmento","numero_acto","fecha_acto","accion_acto","operador","banda","duplexacion","inferior_1_mhz","superior_1_mhz","inferior_2_mhz","superior_2_mhz","inicio_permiso","fin_permiso","inicio_estado","fin_efectivo_exclusivo","archivo_pdf","pagina_soporte","estado_revision","aspecto_afectado","tratamiento_permiso","control_registro","vigente_consulta","control_contraprestacion","mhz_segmento","mhz_vigentes","ambito_geografico","territorios_incluidos","territorios_excluidos"}, MissingField.UseNull),
    Vacios = Table.ReplaceValue(Columnas, "", null, Replacer.ReplaceValue, Table.ColumnNames(Columnas)),
    ConDatos = Table.SelectRows(Vacios, each [id_registro] <> null),
    Tipos = Table.TransformColumnTypes(ConDatos, {{"id_registro", type text}, {"id_acto", type text}, {"id_permiso", type text}, {"id_segmento", type text}, {"numero_acto", type text}, {"fecha_acto", type date}, {"accion_acto", type text}, {"operador", type text}, {"banda", type text}, {"duplexacion", type text}, {"inferior_1_mhz", type number}, {"superior_1_mhz", type number}, {"inferior_2_mhz", type number}, {"superior_2_mhz", type number}, {"inicio_permiso", type date}, {"fin_permiso", type date}, {"inicio_estado", type date}, {"fin_efectivo_exclusivo", type date}, {"archivo_pdf", type text}, {"pagina_soporte", type text}, {"estado_revision", type text}, {"aspecto_afectado", type text}, {"tratamiento_permiso", type text}, {"control_registro", type text}, {"vigente_consulta", type text}, {"control_contraprestacion", type text}, {"mhz_segmento", type number}, {"mhz_vigentes", type number}, {"ambito_geografico", type text}, {"territorios_incluidos", type text}, {"territorios_excluidos", type text}}, "en-US"),
    Limpio = Table.TransformColumns(Tipos, {{"id_registro", Text.Trim, type text}, {"operador", each if _ = null then null else Text.Upper(Text.Trim(_)), type text}, {"banda", each if _ = null then null else (if Text.StartsWith(Text.Trim(_), "AWS") then "AWS" else Text.Trim(_)), type text}}),
    Grupos = {"CLARO", "TIGO", "MOVISTAR", "WOM", "UT TIGO-MOVISTAR"},
    Colores = {"#0083a3", "#c98a00", "#3366cc", "#d4572a", "#13a3a3"},
    ConGrupo = Table.AddColumn(Limpio, "grupo", each if List.Contains(Grupos, [operador]) then [operador] else "Otros", type text),
    ConOrden = Table.AddColumn(ConGrupo, "orden_grupo", each let i = List.PositionOf(Grupos, [operador]) in if i < 0 then 6 else i + 1, Int64.Type),
    ConColor = Table.AddColumn(ConOrden, "color", each let i = List.PositionOf(Grupos, [operador]) in if i < 0 then "#9aa5b1" else Colores{i}, type text),
    Num = (n) => if n = null then "" else Number.ToText(n, "0.###", "es-CO"),
    Frecuencias = Table.AddColumn(ConColor, "frecuencias", each if [inferior_1_mhz] = null then null else Num([inferior_1_mhz]) & "–" & Num([superior_1_mhz]) & (if [inferior_2_mhz] = null then "" else " / " & Num([inferior_2_mhz]) & "–" & Num([superior_2_mhz])), type text),
    Acto = Table.AddColumn(Frecuencias, "acto", each (if [numero_acto] = null then "s/n" else "Res. " & [numero_acto]) & (if [fecha_acto] = null then "" else "/" & Text.From(Date.Year([fecha_acto]))), type text),
    FinTexto = Table.AddColumn(Acto, "fin_estado", each if [fin_efectivo_exclusivo] = null or Date.Year([fin_efectivo_exclusivo]) >= 9999 then null else [fin_efectivo_exclusivo], type date)
in
    FinTexto
'''
COLS_BASE = [("id_registro", TXT), ("id_acto", TXT), ("id_permiso", TXT), ("id_segmento", TXT), ("numero_acto", TXT),
             ("fecha_acto", DT, {"fmt": "dd/mm/yyyy"}), ("accion_acto", TXT), ("operador", TXT), ("banda", TXT),
             ("duplexacion", TXT), ("inferior_1_mhz", DBL), ("superior_1_mhz", DBL), ("inferior_2_mhz", DBL),
             ("superior_2_mhz", DBL), ("inicio_permiso", DT, {"fmt": "dd/mm/yyyy"}), ("fin_permiso", DT, {"fmt": "dd/mm/yyyy"}),
             ("inicio_estado", DT, {"fmt": "dd/mm/yyyy"}), ("fin_efectivo_exclusivo", DT, {"fmt": "dd/mm/yyyy", "hidden": True}),
             ("archivo_pdf", TXT), ("pagina_soporte", TXT), ("estado_revision", TXT), ("aspecto_afectado", TXT),
             ("tratamiento_permiso", TXT), ("control_registro", TXT), ("vigente_consulta", TXT),
             ("control_contraprestacion", TXT), ("mhz_segmento", DBL, {"fmt": "#,0.0"}), ("mhz_vigentes", DBL, {"fmt": "#,0.0"}),
             ("ambito_geografico", TXT), ("territorios_incluidos", TXT), ("territorios_excluidos", TXT),
             ("grupo", TXT, {"sort_by": "orden_grupo"}), ("orden_grupo", INT, {"hidden": True, "fmt": "0"}),
             ("color", TXT, {"hidden": True}), ("frecuencias", TXT), ("acto", TXT), ("fin_estado", DT, {"fmt": "dd/mm/yyyy"})]

M_PLAN = '''
let
    Origen = Excel.Workbook(File.Contents(RutaMatriz), true, true),
    Hoja = Origen{[Item="12_Espectro_Disponible",Kind="Sheet"]}[Data],
    Columnas = Table.SelectColumns(Hoja, {"banda","duplexacion","inferior_1_mhz","superior_1_mhz","inferior_2_mhz","superior_2_mhz","inicio_aplicacion","fin_aplicacion_exclusivo","mhz_segmento","id_segmento_plan","condicion_uso","estado_revision"}, MissingField.UseNull),
    Plan = Table.SelectRows(Columnas, each [id_segmento_plan] <> null and Text.StartsWith(Text.From([id_segmento_plan]), "PLAN-")),
    Vacios = Table.ReplaceValue(Plan, "", null, Replacer.ReplaceValue, Table.ColumnNames(Plan)),
    Tipos = Table.TransformColumnTypes(Vacios, {{"banda", type text}, {"duplexacion", type text}, {"inferior_1_mhz", type number}, {"superior_1_mhz", type number}, {"inferior_2_mhz", type number}, {"superior_2_mhz", type number}, {"inicio_aplicacion", type date}, {"fin_aplicacion_exclusivo", type date}, {"mhz_segmento", type number}, {"id_segmento_plan", type text}, {"condicion_uso", type text}, {"estado_revision", type text}}, "en-US"),
    Banda = Table.TransformColumns(Tipos, {{"banda", each if _ = null then null else (if Text.StartsWith(Text.Trim(_), "AWS") then "AWS" else Text.Trim(_)), type text}})
in
    Banda
'''
COLS_PLAN = [("banda", TXT), ("duplexacion", TXT), ("inferior_1_mhz", DBL), ("superior_1_mhz", DBL), ("inferior_2_mhz", DBL),
             ("superior_2_mhz", DBL), ("inicio_aplicacion", DT, {"fmt": "dd/mm/yyyy"}),
             ("fin_aplicacion_exclusivo", DT, {"fmt": "dd/mm/yyyy"}), ("mhz_segmento", DBL, {"fmt": "#,0.0"}),
             ("id_segmento_plan", TXT), ("condicion_uso", TXT), ("estado_revision", TXT)]

M_BANDA_ESP = '''
let
    Lista = List.Distinct(List.RemoveNulls(List.Combine({BaseCalculada[banda], Plan[banda]})), Comparer.OrdinalIgnoreCase),
    Tabla = Table.FromList(Lista, Splitter.SplitByNothing(), {"banda"}),
    Orden = {"700 MHz", "850 MHz", "900 MHz", "AWS", "1900 MHz", "2500 MHz", "3500 MHz"},
    ConOrden = Table.AddColumn(Tabla, "orden", each let i = List.PositionOf(Orden, [banda]) in if i < 0 then 99 else i + 1, Int64.Type),
    Tipos = Table.TransformColumnTypes(ConOrden, {{"banda", type text}})
in
    Tipos
'''
COLS_BANDA_ESP = [("banda", TXT, {"sort_by": "orden"}), ("orden", INT, {"hidden": True, "fmt": "0"})]

M_TOPES = '''
let
    Origen = Excel.Workbook(File.Contents(RutaMatriz), true, true),
    Hoja = Origen{[Item="09_Reglas_Topes",Kind="Sheet"]}[Data],
    Columnas = Table.SelectColumns(Hoja, {"id_regla","acto_fuente","fecha_acto","categoria_historica","tope_MHz","frecuencia_min_MHz","frecuencia_max_MHz","inicio_aplicacion","fin_aplicacion_exclusiva","estado_revision","control_regla"}, MissingField.UseNull),
    ConDatos = Table.SelectRows(Columnas, each [id_regla] <> null and Text.StartsWith(Text.From([id_regla]), "TOPE")),
    Tipos = Table.TransformColumnTypes(ConDatos, {{"id_regla", type text}, {"acto_fuente", type text}, {"fecha_acto", type date}, {"categoria_historica", type text}, {"tope_MHz", type number}, {"frecuencia_min_MHz", type number}, {"frecuencia_max_MHz", type number}, {"inicio_aplicacion", type date}, {"fin_aplicacion_exclusiva", type date}, {"estado_revision", type text}, {"control_regla", type text}}, "en-US"),
    Vigencia = Table.AddColumn(Tipos, "fecha_vigencia", each if [inicio_aplicacion] <> null then [inicio_aplicacion] else [fecha_acto], type date),
    Ranura = Table.AddColumn(Vigencia, "ranura", each let c = Text.Trim([categoria_historica]), d = Text.Start(c, 1) in if List.Contains({"1", "2", "3"}, d) then Number.From(d) else 0, Int64.Type)
in
    Ranura
'''
COLS_TOPES = [("id_regla", TXT), ("acto_fuente", TXT), ("fecha_acto", DT, {"fmt": "dd/mm/yyyy"}), ("categoria_historica", TXT),
              ("tope_MHz", DBL, N0), ("frecuencia_min_MHz", DBL, N0), ("frecuencia_max_MHz", DBL, N0),
              ("inicio_aplicacion", DT, {"fmt": "dd/mm/yyyy"}), ("fin_aplicacion_exclusiva", DT, {"fmt": "dd/mm/yyyy"}),
              ("estado_revision", TXT), ("control_regla", TXT), ("fecha_vigencia", DT, {"fmt": "dd/mm/yyyy"}),
              ("ranura", INT, {"fmt": "0"})]

M_CORTES = '''
let
    Hoy = Date.From(DateTime.LocalNow()),
    Anios = {1994 .. Date.Year(Hoy) - 1},
    Cierres = List.Transform(Anios, each [fecha = #date(_, 12, 31), etiqueta = "31/12/" & Text.From(_)]),
    Filas = List.Combine({{[fecha = Hoy, etiqueta = "Hoy · " & Date.ToText(Hoy, "dd/MM/yyyy")]}, List.Reverse(Cierres)}),
    Tabla = Table.FromRecords(Filas),
    Orden = Table.AddIndexColumn(Tabla, "orden", 1, 1, Int64.Type),
    Tipos = Table.TransformColumnTypes(Orden, {{"fecha", type date}, {"etiqueta", type text}})
in
    Tipos
'''
COLS_CORTES = [("fecha", DT, {"fmt": "dd/mm/yyyy"}), ("etiqueta", TXT, {"sort_by": "orden"}), ("orden", INT, {"hidden": True, "fmt": "0"})]

M_ANIOS = '''
let
    Hoy = Date.From(DateTime.LocalNow()),
    Lista = {1994 .. Date.Year(Hoy)},
    Tabla = Table.FromList(Lista, Splitter.SplitByNothing(), {"anio"}),
    Tipo = Table.TransformColumnTypes(Tabla, {{"anio", Int64.Type}}),
    Texto = Table.AddColumn(Tipo, "anio_texto", each Text.From([anio]), type text),
    Corte = Table.AddColumn(Texto, "fecha_corte", each if [anio] = Date.Year(Hoy) then Hoy else #date([anio], 12, 31), type date)
in
    Corte
'''
COLS_ANIOS = [("anio", INT, {"fmt": "0"}), ("anio_texto", TXT, {"sort_by": "anio"}), ("fecha_corte", DT, {"fmt": "dd/mm/yyyy"})]

M_ESTADO_CORTE = '''
let
    Tabla = #table(type table [estado = text, orden = Int64.Type], {{"Vigente al corte", 1}, {"Aún no inicia", 2}, {"Terminado o reemplazado", 3}, {"Vigencia por verificar (sin inicio)", 4}})
in
    Tabla
'''
COLS_ESTADO_CORTE = [("estado", TXT, {"sort_by": "orden"}), ("orden", INT, {"hidden": True, "fmt": "0"})]

M_SUBASTAS = '''
let
    Origen = Excel.Workbook(File.Contents(RutaMatriz), true, true),
    Hoja = Origen{[Item="05_SubastasEspectro",Kind="Sheet"]}[Data],
    Columnas = Table.SelectColumns(Hoja, {"Año de Subasta","Banda","Proveedor","Valor de Licencia [COP]","Bloque [MHz]","Duplexación","id_adjudicacion","id_subasta"}, MissingField.UseNull),
    Nombres = Table.RenameColumns(Columnas, {{"Año de Subasta","anio"},{"Banda","banda_original"},{"Proveedor","proveedor"},{"Valor de Licencia [COP]","valor_cop"},{"Bloque [MHz]","mhz"},{"Duplexación","duplexacion"}}),
    Vacios = Table.ReplaceValue(Nombres, "", null, Replacer.ReplaceValue, Table.ColumnNames(Nombres)),
    ConDatos = Table.SelectRows(Vacios, each [anio] <> null),
    Tipos = Table.TransformColumnTypes(ConDatos, {{"anio", Int64.Type}, {"banda_original", type text}, {"proveedor", type text}, {"valor_cop", type number}, {"mhz", type number}, {"duplexacion", type text}, {"id_adjudicacion", type text}, {"id_subasta", type text}}, "en-US"),
    Banda = Table.AddColumn(Tipos, "banda", each let b = if [banda_original] = null then null else Text.Trim([banda_original]) in if b <> null and Text.StartsWith(b, "AWS") then "AWS" else b, type text),
    Reglas = {{"UT Tigo-Movistar", "UT TIGO-MOVISTAR"}, {"Tigo-ETB", "UT TIGO-ETB"}, {"(Claro)", "CLARO"}, {"(Tigo)", "TIGO"}, {"(Movistar)", "MOVISTAR"}, {"(WOM)", "WOM"}, {"Avantel", "AVANTEL"}, {"DirecTV", "DIRECTV"}, {"Telecall", "TELECALL"}, {"UNE EPM", "UNE EPM"}},
    Operador = Table.AddColumn(Banda, "operador", (r) => let p = if r[proveedor] = null then "" else r[proveedor], m = List.Select(Reglas, each Text.Contains(p, _{0}, Comparer.OrdinalIgnoreCase)) in if List.IsEmpty(m) then Text.Upper(Text.Trim(p)) else m{0}{1}, type text),
    AnioTexto = Table.AddColumn(Operador, "anio_texto", each Text.From([anio]), type text)
in
    AnioTexto
'''
COLS_SUBASTAS = [("anio", INT, {"fmt": "0"}), ("banda_original", TXT, {"hidden": True}), ("proveedor", TXT),
                 ("valor_cop", DBL, N0), ("mhz", DBL, N0), ("duplexacion", TXT), ("id_adjudicacion", TXT),
                 ("id_subasta", TXT), ("banda", TXT), ("operador", TXT), ("anio_texto", TXT)]

M_OPERADORES = '''
let
    Lista = List.Distinct(List.RemoveNulls(List.Combine({Actos[operador], Subastas[operador]})), Comparer.OrdinalIgnoreCase),
    Tabla = Table.FromList(Lista, Splitter.SplitByNothing(), {"operador"}),
    Grupos = {"CLARO", "TIGO", "MOVISTAR", "WOM", "UT TIGO-MOVISTAR"},
    Colores = {"#0083a3", "#c98a00", "#3366cc", "#d4572a", "#13a3a3"},
    ConGrupo = Table.AddColumn(Tabla, "grupo", each if List.Contains(Grupos, [operador]) then [operador] else "Otros", type text),
    ConOrden = Table.AddColumn(ConGrupo, "orden_grupo", each let i = List.PositionOf(Grupos, [operador]) in if i < 0 then 6 else i + 1, Int64.Type),
    ConColor = Table.AddColumn(ConOrden, "color", each let i = List.PositionOf(Grupos, [operador]) in if i < 0 then "#9aa5b1" else Colores{i}, type text),
    Tipos = Table.TransformColumnTypes(ConColor, {{"operador", type text}})
in
    Tipos
'''
COLS_OPERADORES = [("operador", TXT), ("grupo", TXT, {"sort_by": "orden_grupo"}),
                   ("orden_grupo", INT, {"hidden": True, "fmt": "0"}), ("color", TXT, {"hidden": True})]

M_BANDAS = '''
let
    Lista = List.Distinct(List.RemoveNulls(List.Combine({Actos[banda], Subastas[banda]})), Comparer.OrdinalIgnoreCase),
    Tabla = Table.FromList(Lista, Splitter.SplitByNothing(), {"banda"}),
    Orden = {"700 MHz", "850 MHz", "900 MHz", "1900 MHz", "AWS", "2500 MHz", "3500 MHz"},
    ConOrden = Table.AddColumn(Tabla, "orden", each let i = List.PositionOf(Orden, [banda]) in if i < 0 then 99 else i + 1, Int64.Type),
    Tipos = Table.TransformColumnTypes(ConOrden, {{"banda", type text}})
in
    Tipos
'''
COLS_BANDAS = [("banda", TXT, {"sort_by": "orden"}), ("orden", INT, {"hidden": True, "fmt": "0"})]

def m_hoja_resumen(hoja, primera, columnas, nombres, hasta=None):
    # Hoja del resumen v5 cuyo encabezado empieza en la fila donde la primera columna dice `primera`.
    lista = ", ".join(f"Table.Column(Enc, Cols{{{i}}})" for i in columnas)
    nombres_m = ", ".join(f'"{n}"' for n in nombres)
    corte = (f'    Hasta = let pos = List.PositionOf(Table.Column(Nombres, "{nombres[0]}"), "{hasta}") in if pos < 0 then Nombres else Table.FirstN(Nombres, pos),\n'
             if hasta else "    Hasta = Nombres,\n")
    return f'''
let
    Origen = Excel.Workbook(File.Contents(RutaResumen), false, true),
    Hoja = Origen{{[Item="{hoja}",Kind="Sheet"]}}[Data],
    Desde = Table.Skip(Hoja, each [Column1] <> "{primera}"),
    Enc = Table.PromoteHeaders(Desde, [PromoteAllScalars=true]),
    Cols = Table.ColumnNames(Enc),
    Nombres = Table.FromColumns({{{lista}}}, {{{nombres_m}}}),
{corte}    ConDatos = Table.SelectRows(Hasta, each Record.Field(_, "{nombres[0]}") <> null and Text.Trim(Text.From(Record.Field(_, "{nombres[0]}"))) <> ""),
    Indice = Table.AddIndexColumn(ConDatos, "orden", 1, 1, Int64.Type)
in
    Indice
'''

M_INDICADORES = '''
let
    Origen = Excel.Workbook(File.Contents(RutaResumen), true, true),
    Hoja = Origen{[Item="7_Indicadores",Kind="Sheet"]}[Data],
    Cols = Table.ColumnNames(Hoja),
    Nombres = Table.FromColumns({Table.Column(Hoja, Cols{0}), Table.Column(Hoja, Cols{1})}, {"indicador", "valor"}),
    ConDatos = Table.SelectRows(Nombres, each [indicador] <> null),
    Tipos = Table.TransformColumns(ConDatos, {{"indicador", each Text.Trim(Text.From(_)), type text}, {"valor", each try Number.From(_) otherwise null, type nullable number}})
in
    Tipos
'''
COLS_INDICADORES = [("indicador", TXT), ("valor", DBL, N0)]

M_REGLAS_V5 = m_hoja_resumen("2_Reglas_incorporadas", "Solicitud", [0, 2], ["solicitud", "casos"]).replace(
    "    Indice =", '    Texto = Table.TransformColumns(ConDatos, {{"solicitud", each Text.From(_), type text}, {"casos", each if _ = null then "—" else Text.From(_), type text}}),\n    Indice =').replace(
    "Table.AddIndexColumn(ConDatos,", "Table.AddIndexColumn(Texto,")
COLS_REGLAS_V5 = [("solicitud", TXT, {"sort_by": "orden"}), ("casos", TXT), ("orden", INT, {"hidden": True, "fmt": "0"})]

M_CONTRASTE = m_hoja_resumen("3_Contraste_revision", "Campo", [0, 1, 2, 3], ["campo", "comparaciones", "iguales_antes", "iguales_ahora"], hasta="TOTAL").replace(
    "    Indice =", '    Tipos = Table.TransformColumns(ConDatos, {{"campo", each Text.From(_), type text}, {"comparaciones", each try Number.From(_) otherwise null, type nullable number}, {"iguales_antes", each try Number.From(_) otherwise null, type nullable number}, {"iguales_ahora", each try Number.From(_) otherwise null, type nullable number}}),\n    Indice =').replace(
    "Table.AddIndexColumn(ConDatos,", "Table.AddIndexColumn(Tipos,")
COLS_CONTRASTE = [("campo", TXT, {"sort_by": "orden"}), ("comparaciones", DBL, N0), ("iguales_antes", DBL, N0),
                  ("iguales_ahora", DBL, N0), ("orden", INT, {"hidden": True, "fmt": "0"})]

M_EXTRACCION05 = m_hoja_resumen("5_Extraccion_05", "Subcarpeta", [0, 1, 2, 8], ["subcarpeta", "archivo", "id_acto", "resultado"]).replace(
    "    Indice =", '''    Texto = Table.TransformColumns(ConDatos, {{"subcarpeta", each Text.From(_), type text}, {"archivo", each Text.From(_), type text}, {"id_acto", each if _ = null then null else Text.From(_), type text}, {"resultado", each if _ = null then "" else Text.From(_), type text}}),
    Categoria = Table.AddColumn(Texto, "categoria", each let r = [resultado] in if Text.StartsWith(r, "Escrito") then "Escrito en la v5" else if Text.StartsWith(r, "Resolución general") then "Resolución general (hoja 04)" else if Text.StartsWith(r, "Pendiente") then "Pendiente (Gemini)" else if Text.StartsWith(r, "Bloqueado") then "Bloqueado" else if Text.Contains(r, "ya está") then "Ya en la base" else "Extraído", type text),
    Indice =''').replace("Table.AddIndexColumn(ConDatos,", "Table.AddIndexColumn(Categoria,")
COLS_EXTRACCION05 = [("subcarpeta", TXT), ("archivo", TXT), ("id_acto", TXT), ("resultado", TXT), ("categoria", TXT),
                     ("orden", INT, {"hidden": True, "fmt": "0"})]

M_BLOQ_V5 = m_hoja_resumen("6_Bloqueados_pendientes", "Carpeta", [0, 1, 2], ["carpeta", "archivo", "razon"]).replace(
    "    Indice =", '''    Texto = Table.TransformColumns(ConDatos, {{"carpeta", each Text.From(_), type text}, {"archivo", each Text.From(_), type text}, {"razon", each if _ = null then "" else Text.From(_), type text}}),
    Tipo = Table.AddColumn(Texto, "tipo", each let r = [razon] in if Text.StartsWith(r, "Escaneo ilegible") then "Escaneo ilegible" else if Text.Contains(r, "dañado") or Text.Contains(r, "vacío") or Text.Contains(r, "no abre") then "PDF dañado o vacío" else if Text.StartsWith(r, "Resolución general") then "Resolución general (hoja 04)" else if Text.StartsWith(r, "Pendiente") then "Pendiente (Gemini)" else "Otro", type text),
    Indice =''').replace("Table.AddIndexColumn(ConDatos,", "Table.AddIndexColumn(Tipo,")
COLS_BLOQ_V5 = [("carpeta", TXT), ("archivo", TXT), ("razon", TXT), ("tipo", TXT), ("orden", INT, {"hidden": True, "fmt": "0"})]

TABLES = [
    ("Ingreso", COLS_INGRESO, M_INGRESO),
    ("Actos", COLS_ACTOS, M_ACTOS),
    ("Obligaciones", COLS_OBLIG, M_OBLIG),
    ("BaseCalculada", COLS_BASE, M_BASE),
    ("Subastas", COLS_SUBASTAS, M_SUBASTAS),
    ("Operadores", COLS_OPERADORES, M_OPERADORES),
    ("Bandas", COLS_BANDAS, M_BANDAS),
    ("Plan", COLS_PLAN, M_PLAN),
    ("BandaEspectro", COLS_BANDA_ESP, M_BANDA_ESP),
    ("ReglasTopes", COLS_TOPES, M_TOPES),
    ("Cortes", COLS_CORTES, M_CORTES),
    ("Anios", COLS_ANIOS, M_ANIOS),
    ("EstadoCorte", COLS_ESTADO_CORTE, M_ESTADO_CORTE),
    ("Indicadores", COLS_INDICADORES, M_INDICADORES),
    ("ReglasRevision", COLS_REGLAS_V5, M_REGLAS_V5),
    ("Contraste", COLS_CONTRASTE, M_CONTRASTE),
    ("Extraccion05", COLS_EXTRACCION05, M_EXTRACCION05),
    ("BloqueadosV5", COLS_BLOQ_V5, M_BLOQ_V5),
]

def bill(expr):
    return f'"$" & FORMAT(DIVIDE({expr}, 1E12), "#,0.00") & " billones"'

def ind(clave):
    return f'CALCULATE(SUM(Indicadores[valor]), Indicadores[indicador] = "{clave}")'

# Estado vigente en la fecha d: tiene inicio acreditado y no ha terminado (fin efectivo exclusivo)
VIG_CORTE = ('BaseCalculada[tratamiento_permiso] = "Estado" && NOT ISBLANK(BaseCalculada[inicio_estado]) '
             '&& BaseCalculada[inicio_estado] <= d && (ISBLANK(BaseCalculada[fin_efectivo_exclusivo]) '
             '|| BaseCalculada[fin_efectivo_exclusivo] > d)')
BLOQUE = ("BaseCalculada[operador], BaseCalculada[banda], BaseCalculada[inferior_1_mhz], "
          "BaseCalculada[superior_1_mhz], BaseCalculada[inferior_2_mhz]")

def mhz(cond, corte="[Fecha de corte]"):
    # MHz de los bloques que cumplen `cond`; un mismo bloque en dos territorios (o dos filas) se cuenta una vez
    return (f"VAR d = {corte} VAR V = FILTER(BaseCalculada, {cond}) "
            f"RETURN SUMX(SUMMARIZE(V, {BLOQUE}), CALCULATE(MAX(BaseCalculada[mhz_segmento]))) + 0")

def bloques(cond, con_corte=True):
    pre = "VAR d = [Fecha de corte] " if con_corte else ""
    return f"{pre}RETURN COUNTROWS(SUMMARIZE(FILTER(BaseCalculada, {cond}), {BLOQUE})) + 0" if con_corte else \
           f"COUNTROWS(SUMMARIZE(FILTER(BaseCalculada, {cond}), {BLOQUE})) + 0"

def regla(k, columna, agg="MAX"):
    # valor de la regla de topes aplicable al corte para la categoría k (1 bajas, 2 medias/altas, 3 medias altas)
    return (f"CALCULATE({agg}({columna}), FILTER(ALL(ReglasTopes), ReglasTopes[fecha_vigencia] = [Fecha regla aplicable] "
            f"&& ReglasTopes[ranura] = {k}))")

def mhz_cat(k):
    lo, hi = regla(k, "ReglasTopes[frecuencia_min_MHz]"), regla(k, "ReglasTopes[frecuencia_max_MHz]")
    return (f"VAR lo = {lo} VAR hi = {hi} RETURN IF(ISBLANK(lo), BLANK(), "
            + mhz(VIG_CORTE + " && BaseCalculada[inferior_1_mhz] >= lo && BaseCalculada[inferior_1_mhz] < hi").replace("RETURN", "RETURN", 1)
            + ")")

MEASURES = [
    # (nombre, DAX, formato, carpeta)
    ("Total actos", "COUNTROWS(Actos)", "#,0", "Resumen"),
    ("Total registros", "COUNTROWS(Ingreso)", "#,0", "Resumen"),
    ("Total obligaciones", "COUNTROWS(Obligaciones)", "#,0", "Resumen"),
    ("Valor subastas texto", bill("SUM(Subastas[valor_cop])"), None, "Resumen"),
    ("Rango años subasta", 'FORMAT(MIN(Subastas[anio]), "0") & " – " & FORMAT(MAX(Subastas[anio]), "0") & " · COP"', None, "Resumen"),
    ("Actos validados", 'CALCULATE(COUNTROWS(Actos), Actos[estado_revision] = "Validado") + 0', "#,0", "Resumen"),
    ("Actos validados texto", 'FORMAT([Actos validados], "#,0") & " de " & FORMAT([Total actos], "#,0")', None, "Resumen"),
    ("Actos en revisión texto", 'FORMAT([Total actos] - [Actos validados], "#,0") & " en revisión u observados"', None, "Resumen"),
    ("Color operador", 'SELECTEDVALUE(Operadores[color], "#9aa5b1")', None, "Colores"),

    ("Subastas registradas", "DISTINCTCOUNT(Subastas[id_subasta]) + 0", "#,0", "Subastas"),
    ("Años subasta texto", 'CONCATENATEX(VALUES(Subastas[anio]), FORMAT(Subastas[anio], "0"), ", ", Subastas[anio], ASC)', None, "Subastas"),
    ("Adjudicaciones", "COUNTROWS(Subastas)", "#,0", "Subastas"),
    ("MHz adjudicados", "SUM(Subastas[mhz])", "#,0", "Subastas"),
    ("MHz adjudicados texto", 'FORMAT(SUM(Subastas[mhz]), "#,0") & " MHz"', None, "Subastas"),
    ("Valor licencias (mm)", "DIVIDE(SUM(Subastas[valor_cop]), 1E9)", "#,0.0", "Subastas"),
    ("Valor licencias texto", bill("SUM(Subastas[valor_cop])"), None, "Subastas"),

    ("Contraprestación (mm)", "DIVIDE(SUM(Actos[contra_total_cop]), 1E9)", "#,0.0", "Contraprestación"),
    ("Pecuniaria (mm)", "DIVIDE(SUM(Actos[contra_pecuniaria_cop]), 1E9)", "#,0.0", "Contraprestación"),
    ("Obligaciones de hacer (mm)", "DIVIDE(SUM(Actos[contra_obligaciones_cop]), 1E9)", "#,0.0", "Contraprestación"),
    ("Por desagregar (mm)", "DIVIDE(SUM(Actos[contra_por_desagregar_cop]), 1E9)", "#,0.0", "Contraprestación"),
    ("Contraprestación texto", bill("SUM(Actos[contra_total_cop])"), None, "Contraprestación"),
    ("Pecuniaria texto", bill("SUM(Actos[contra_pecuniaria_cop])"), None, "Contraprestación"),
    ("Obligaciones de hacer texto", bill("SUM(Actos[contra_obligaciones_cop])"), None, "Contraprestación"),
    ("Por desagregar texto", bill("SUM(Actos[contra_por_desagregar_cop])"), None, "Contraprestación"),
    ("Contraprestación componentes", "SUM(Actos[contra_pecuniaria_cop]) + SUM(Actos[contra_obligaciones_cop]) + SUM(Actos[contra_por_desagregar_cop])", "#,0", "Contraprestación"),
    ("Actos con contraprestación texto", 'FORMAT(CALCULATE(COUNTROWS(Actos), NOT ISBLANK(Actos[contra_total_cop])) + 0, "#,0") & " actos que otorgan o renuevan"', None, "Contraprestación"),
    ("Pecuniaria % texto", 'FORMAT(DIVIDE(SUM(Actos[contra_pecuniaria_cop]), [Contraprestación componentes], 0), "0.0 %") & " del total"', None, "Contraprestación"),
    ("Obligaciones de hacer % texto", 'FORMAT(DIVIDE(SUM(Actos[contra_obligaciones_cop]), [Contraprestación componentes], 0), "0.0 %") & " del total"', None, "Contraprestación"),
    ("Actos incompletos texto", 'FORMAT(CALCULATE(COUNTROWS(Actos), Actos[contra_por_desagregar_cop] > 1) + 0, "#,0") & " actos con registro económico incompleto"', None, "Contraprestación"),

    # ------------------------------------------------ Calidad del dato (resumen v5)
    ("Coincidencia ahora", ind("contraste_iguales_ahora") + " / " + ind("contraste_campos"), "0 %", "Calidad del dato"),
    ("Coincidencia ahora texto", 'FORMAT([Coincidencia ahora], "0 %")', None, "Calidad del dato"),
    ("Coincidencia antes texto", '"Antes: " & FORMAT(DIVIDE(' + ind("contraste_iguales_antes") + ", " + ind("contraste_campos") + '), "0 %") & " · actos que corrigió"', None, "Calidad del dato"),
    ("Actos protegidos", ind("actos_protegidos"), "#,0", "Calidad del dato"),
    ("Campos regenerados", ind("campos_cambiados"), "#,0", "Calidad del dato"),
    ("Documentos 05 extraídos", ind("docs_05_extraidos"), "#,0", "Calidad del dato"),
    ("Documentos 05 texto", '"de " & FORMAT(' + ind("docs_05_total") + ', "#,0") & " · " & FORMAT(' + ind("docs_05_pendientes") + ', "#,0") & " pendientes"', None, "Calidad del dato"),
    ("Documentos bloqueados", ind("bloqueados_lote"), "#,0", "Calidad del dato"),
    ("Documentos 05", "COUNTROWS(Extraccion05)", "#,0", "Calidad del dato"),
    ("Iguales antes %", "DIVIDE(SUM(Contraste[iguales_antes]), SUM(Contraste[comparaciones]))", "0 %", "Calidad del dato"),
    ("Iguales ahora %", "DIVIDE(SUM(Contraste[iguales_ahora]), SUM(Contraste[comparaciones]))", "0 %", "Calidad del dato"),
    ("Registros base calculada", "COUNTROWS(BaseCalculada)", "#,0", "Calidad del dato"),
    ("Documentos no procesados", "COUNTROWS(BloqueadosV5)", "#,0", "Calidad del dato"),
    ("Color destino", f'SWITCH(SELECTEDVALUE(Extraccion05[categoria]), "Bloqueado", "{BAD}", "Pendiente (Gemini)", "{WARN}", "Resolución general (hoja 04)", "{NEUTRAL}", "{ANE}")', None, "Colores"),
    ("Color control", f'SWITCH(SELECTEDVALUE(BaseCalculada[control_registro]), "OK", "{OK}", "Antecedente sin tenencia", "{NEUTRAL}", "Intervalos solapados", "{BAD}", "Faltan datos de espectro", "{BAD}", "{WARN}")', None, "Colores"),
    ("Color vigencia", f'SWITCH(SELECTEDVALUE(BaseCalculada[vigente_consulta]), "Sí", "{OK}", "No", "{ANE}", "Por verificar", "{WARN}", "No aplica", "{NEUTRAL}", "{ANE}")', None, "Colores"),

    # ------------------------------------------------ Espectro al corte
    ("Fecha de corte", "VAR s = SELECTEDVALUE(Cortes[fecha]) RETURN IF(ISBLANK(s), TODAY(), s)", "dd/mm/yyyy", "Espectro al corte"),
    ("MHz vigentes", mhz(VIG_CORTE), "#,0.#", "Espectro al corte"),
    ("MHz vigentes texto", 'FORMAT([MHz vigentes], "#,0.#") & " MHz"', None, "Espectro al corte"),
    ("MHz validados", mhz(VIG_CORTE + ' && BaseCalculada[estado_revision] = "Validado"'), "#,0.#", "Espectro al corte"),
    ("MHz validados texto", 'FORMAT([MHz validados], "#,0.#") & " MHz"', None, "Espectro al corte"),
    ("Bloques vigentes", bloques(VIG_CORTE), "#,0", "Espectro al corte"),
    ("Bloques validados", bloques(VIG_CORTE + ' && BaseCalculada[estado_revision] = "Validado"'), "#,0", "Espectro al corte"),
    ("Bloques por verificar", bloques('BaseCalculada[tratamiento_permiso] = "Estado" && ISBLANK(BaseCalculada[inicio_estado])', con_corte=False), "#,0", "Espectro al corte"),
    ("MHz canalizados", "VAR d = [Fecha de corte] RETURN SUMX(FILTER(Plan, Plan[condicion_uso] = \"Habilitado IMT\" && NOT ISBLANK(Plan[inicio_aplicacion]) && Plan[inicio_aplicacion] <= d && (ISBLANK(Plan[fin_aplicacion_exclusivo]) || Plan[fin_aplicacion_exclusivo] > d)), Plan[mhz_segmento]) + 0", "#,0.#", "Espectro al corte"),
    ("MHz canalizados texto", 'FORMAT([MHz canalizados], "#,0.#") & " MHz"', None, "Espectro al corte"),
    ("MHz sin asignar", "IF([MHz canalizados] > 0, MAX(0, [MHz canalizados] - [MHz vigentes]))", "#,0.#", "Espectro al corte"),
    ("MHz sin asignar texto", 'FORMAT([MHz sin asignar], "#,0.#") & " MHz"', None, "Espectro al corte"),
    ("Próximo vencimiento", "VAR d = [Fecha de corte] RETURN MINX(FILTER(BaseCalculada, " + VIG_CORTE + " && NOT ISBLANK(BaseCalculada[fin_permiso]) && BaseCalculada[fin_permiso] > d), BaseCalculada[fin_permiso])", "dd/mm/yyyy", "Espectro al corte"),
    ("Próximo vencimiento texto", 'IF(ISBLANK([Próximo vencimiento]), "Sin fecha registrada", FORMAT([Próximo vencimiento], "dd mmm yyyy"))', None, "Espectro al corte"),
    ("Próximo vencimiento detalle", "VAR d = [Fecha de corte] VAR f = [Próximo vencimiento] RETURN IF(ISBLANK(f), \"Fin del permiso pendiente de cómputo\", CONCATENATEX(DISTINCT(SELECTCOLUMNS(FILTER(BaseCalculada, " + VIG_CORTE + " && BaseCalculada[fin_permiso] = f), \"t\", BaseCalculada[operador] & \" · \" & BaseCalculada[banda])), [t], \", \"))", None, "Espectro al corte"),
    ("Estados al corte", "VAR d = [Fecha de corte] VAR E = FILTER(BaseCalculada, BaseCalculada[tratamiento_permiso] = \"Estado\") RETURN SWITCH(SELECTEDVALUE(EstadoCorte[estado]), "
        "\"Vigente al corte\", COUNTROWS(FILTER(E, NOT ISBLANK(BaseCalculada[inicio_estado]) && BaseCalculada[inicio_estado] <= d && (ISBLANK(BaseCalculada[fin_efectivo_exclusivo]) || BaseCalculada[fin_efectivo_exclusivo] > d))), "
        "\"Aún no inicia\", COUNTROWS(FILTER(E, NOT ISBLANK(BaseCalculada[inicio_estado]) && BaseCalculada[inicio_estado] > d)), "
        "\"Terminado o reemplazado\", COUNTROWS(FILTER(E, NOT ISBLANK(BaseCalculada[inicio_estado]) && BaseCalculada[inicio_estado] <= d && NOT ISBLANK(BaseCalculada[fin_efectivo_exclusivo]) && BaseCalculada[fin_efectivo_exclusivo] <= d)), "
        "\"Vigencia por verificar (sin inicio)\", COUNTROWS(FILTER(E, ISBLANK(BaseCalculada[inicio_estado]))))", "#,0", "Espectro al corte"),
    ("Color estado corte", f'SWITCH(SELECTEDVALUE(EstadoCorte[estado]), "Vigente al corte", "{OK}", "Aún no inicia", "{ANE2}", "Terminado o reemplazado", "{NEUTRAL}", "{WARN}")', None, "Colores"),
    ("Color operador estado", 'SELECTEDVALUE(BaseCalculada[color], "#9aa5b1")', None, "Colores"),
    ("MHz del bloque al corte", "VAR d = [Fecha de corte] RETURN IF(COUNTROWS(FILTER(BaseCalculada, " + VIG_CORTE + ")) > 0, MAX(BaseCalculada[mhz_segmento]))", "#,0.#", "Espectro al corte"),
    ("Estado por verificar", 'IF(COUNTROWS(FILTER(BaseCalculada, BaseCalculada[tratamiento_permiso] = "Estado" && ISBLANK(BaseCalculada[inicio_estado]))) > 0, MAX(BaseCalculada[mhz_segmento]))', "#,0.#", "Espectro al corte"),

    # ------------------------------------------------ Topes
    ("Fecha regla aplicable", "VAR d = [Fecha de corte] RETURN MAXX(FILTER(ALL(ReglasTopes), ReglasTopes[fecha_vigencia] <= d), ReglasTopes[fecha_vigencia])", "dd/mm/yyyy", "Topes"),
    ("Regla aplicable", "VAR f = [Fecha regla aplicable] RETURN IF(ISBLANK(f), \"Sin regla al corte\", CONCATENATEX(DISTINCT(SELECTCOLUMNS(FILTER(ALL(ReglasTopes), ReglasTopes[fecha_vigencia] = f), \"a\", ReglasTopes[acto_fuente])), [a], \", \"))", None, "Topes"),
    ("Tope cat 1", regla(1, "ReglasTopes[tope_MHz]"), "#,0", "Topes"),
    ("MHz cat 1", mhz_cat(1), "#,0.#", "Topes"),
    ("Tope cat 1 (operador)", "IF([MHz vigentes] > 0, [Tope cat 1])", "#,0", "Topes"),
    ("Margen cat 1", "IF([MHz vigentes] > 0 && NOT ISBLANK([Tope cat 1]), [Tope cat 1] - [MHz cat 1])", "#,0.#", "Topes"),
    ("Categoría 1 texto", "VAR c = " + regla(1, "ReglasTopes[categoria_historica]", "MAX") + " RETURN IF(ISBLANK(c), \"Sin categoría 1 en la regla aplicable\", c & \" · tope \" & FORMAT([Tope cat 1], \"#,0\") & \" MHz · \" & FORMAT(" + regla(1, "ReglasTopes[frecuencia_min_MHz]") + ", \"#,0\") & \"–\" & FORMAT(" + regla(1, "ReglasTopes[frecuencia_max_MHz]") + ", \"#,0\") & \" MHz\")", None, "Topes"),
    ("Tope cat 2", regla(2, "ReglasTopes[tope_MHz]"), "#,0", "Topes"),
    ("MHz cat 2", mhz_cat(2), "#,0.#", "Topes"),
    ("Tope cat 2 (operador)", "IF([MHz vigentes] > 0, [Tope cat 2])", "#,0", "Topes"),
    ("Margen cat 2", "IF([MHz vigentes] > 0 && NOT ISBLANK([Tope cat 2]), [Tope cat 2] - [MHz cat 2])", "#,0.#", "Topes"),
    ("Categoría 2 texto", "VAR c = " + regla(2, "ReglasTopes[categoria_historica]", "MAX") + " RETURN IF(ISBLANK(c), \"Sin categoría 2 en la regla aplicable\", c & \" · tope \" & FORMAT([Tope cat 2], \"#,0\") & \" MHz · \" & FORMAT(" + regla(2, "ReglasTopes[frecuencia_min_MHz]") + ", \"#,0\") & \"–\" & FORMAT(" + regla(2, "ReglasTopes[frecuencia_max_MHz]") + ", \"#,0\") & \" MHz\")", None, "Topes"),
    ("Tope cat 3", regla(3, "ReglasTopes[tope_MHz]"), "#,0", "Topes"),
    ("MHz cat 3", mhz_cat(3), "#,0.#", "Topes"),
    ("Tope cat 3 (operador)", "IF([MHz vigentes] > 0, [Tope cat 3])", "#,0", "Topes"),
    ("Margen cat 3", "IF([MHz vigentes] > 0 && NOT ISBLANK([Tope cat 3]), [Tope cat 3] - [MHz cat 3])", "#,0.#", "Topes"),
    ("Categoría 3 texto", "VAR c = " + regla(3, "ReglasTopes[categoria_historica]", "MAX") + " RETURN IF(ISBLANK(c), \"Sin categoría 3 en la regla aplicable\", c & \" · tope \" & FORMAT([Tope cat 3], \"#,0\") & \" MHz · \" & FORMAT(" + regla(3, "ReglasTopes[frecuencia_min_MHz]") + ", \"#,0\") & \"–\" & FORMAT(" + regla(3, "ReglasTopes[frecuencia_max_MHz]") + ", \"#,0\") & \" MHz\")", None, "Topes"),
    ("Ocupación máxima", "MAXX(VALUES(BaseCalculada[operador]), MAX(MAX(DIVIDE([MHz cat 1], [Tope cat 1]), DIVIDE([MHz cat 2], [Tope cat 2])), DIVIDE([MHz cat 3], [Tope cat 3])))", "0 %", "Topes"),
    ("Ocupación máxima texto", 'IF(ISBLANK([Ocupación máxima]), "Sin regla aplicable", FORMAT([Ocupación máxima], "0 %"))', None, "Topes"),
    ("Ocupación máxima detalle", "VAR m = [Ocupación máxima] RETURN IF(ISBLANK(m), \" \", CONCATENATEX(FILTER(VALUES(BaseCalculada[operador]), MAX(MAX(DIVIDE([MHz cat 1], [Tope cat 1]), DIVIDE([MHz cat 2], [Tope cat 2])), DIVIDE([MHz cat 3], [Tope cat 3])) = m), BaseCalculada[operador], \", \"))", None, "Topes"),
    ("Operadores en tope", "COUNTROWS(FILTER(VALUES(BaseCalculada[operador]), [MHz cat 1] >= [Tope cat 1] && NOT ISBLANK([Tope cat 1]) && [MHz cat 1] > 0 || [MHz cat 2] >= [Tope cat 2] && NOT ISBLANK([Tope cat 2]) && [MHz cat 2] > 0 || [MHz cat 3] >= [Tope cat 3] && NOT ISBLANK([Tope cat 3]) && [MHz cat 3] > 0)) + 0", "#,0", "Topes"),

    # ------------------------------------------------ Línea de tiempo
    ("MHz vigentes al cierre", mhz(VIG_CORTE, corte="MAX(Anios[fecha_corte])"), "#,0.#", "Línea de tiempo"),
    ("Permisos", "DISTINCTCOUNT(BaseCalculada[id_permiso])", "#,0", "Línea de tiempo"),
    ("Actos en el historial", "DISTINCTCOUNT(BaseCalculada[id_acto])", "#,0", "Línea de tiempo"),
    ("Periodo del historial", 'IF(ISBLANK(MIN(BaseCalculada[fecha_acto])), " ", "Del " & FORMAT(MIN(BaseCalculada[fecha_acto]), "dd/mm/yyyy") & " al " & FORMAT(MAX(BaseCalculada[fecha_acto]), "dd/mm/yyyy"))', None, "Línea de tiempo"),
    ("Estados registrados", 'CALCULATE(COUNTROWS(BaseCalculada), BaseCalculada[tratamiento_permiso] = "Estado") + 0', "#,0", "Línea de tiempo"),
    ("Antecedentes y cierres", 'CALCULATE(COUNTROWS(BaseCalculada), BaseCalculada[tratamiento_permiso] IN {"Antecedente", "Cierre"}) + 0', "#,0", "Línea de tiempo"),
    ("Registros del historial", "COUNTROWS(BaseCalculada)", "#,0", "Línea de tiempo"),
]

def tmdl_name(n):
    return n if n.replace("_", "").isalnum() and " " not in n else "'" + n.replace("'", "''") + "'"

def measures_table():
    s = f"table Medidas\n\tlineageTag: {gid('table', 'Medidas')}\n\n"
    for name, dax, fmt, folder in MEASURES:
        s += f"\tmeasure {tmdl_name(name)} = {dax}\n"
        if fmt:
            s += f"\t\tformatString: {fmt}\n"
        s += f"\t\tdisplayFolder: {folder}\n\t\tlineageTag: {gid('measure', name)}\n\n"
    s += (f"\tcolumn Columna\n\t\tdataType: int64\n\t\tisHidden\n\t\tformatString: 0\n\t\tlineageTag: {gid('col','Medidas','Columna')}\n"
          "\t\tsummarizeBy: none\n\t\tisNameInferred\n\t\tsourceColumn: [Columna]\n\n\t\tannotation SummarizationSetBy = Automatic\n\n")
    s += "\tpartition Medidas = calculated\n\t\tmode: import\n\t\tsource = ROW(\"Columna\", 1)\n\n"
    return s

RELS = [("Ingreso", "id_acto", "Actos", "id_acto"),
        ("Obligaciones", "id_acto", "Actos", "id_acto"),
        ("BaseCalculada", "id_registro", "Ingreso", "id_registro"),
        ("Actos", "operador", "Operadores", "operador"),
        ("Actos", "banda", "Bandas", "banda"),
        ("Subastas", "operador", "Operadores", "operador"),
        ("Subastas", "banda", "Bandas", "banda"),
        ("BaseCalculada", "banda", "BandaEspectro", "banda"),
        ("Plan", "banda", "BandaEspectro", "banda")]

def build_model(root):
    d = root / "definition"
    write(root / "definition.pbism", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/semanticModel/definitionProperties/1.0.0/schema.json",
        "version": "4.2", "settings": {}})
    write(root / ".platform", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
        "metadata": {"type": "SemanticModel", "displayName": NAME},
        "config": {"version": "2.0", "logicalId": gid("logical", "model")}})
    write(d / "database.tmdl", "database\n\tcompatibilityLevel: 1600\n\n")
    names = [t[0] for t in TABLES] + ["Medidas"]
    model = ("model Model\n\tculture: es-CO\n\tdefaultPowerBIDataSourceVersion: powerBI_V3\n"
             "\tdiscourageImplicitMeasures\n\tsourceQueryCulture: es-CO\n\tdataAccessOptions\n"
             "\t\tlegacyRedirects\n\t\treturnErrorValuesAsNull\n\n"
             "annotation __PBI_TimeIntelligenceEnabled = 0\n\n"
             + "".join(f"ref table {n}\n" for n in names) + "\n")
    write(d / "model.tmdl", model)
    expr = ""
    for pname, default in [("RutaMatriz", r"C:\ED08\MatrizCampos_ED08_v5.xlsx"),
                           ("RutaResumen", r"C:\ED08\Resumen_procesamiento_ED08_v5.xlsx")]:
        expr += (f'expression {pname} = "{default}" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]\n'
                 f"\tlineageTag: {gid('expr', pname)}\n\n\tannotation PBI_ResultType = Text\n\n")
    write(d / "expressions.tmdl", expr)
    for name, cols, m in TABLES:
        write(d / "tables" / f"{name}.tmdl", table_m(name, cols, m))
    write(d / "tables" / "Medidas.tmdl", measures_table())
    rel = ""
    for ft, fc, tt, tc in RELS:
        rel += f"relationship {gid('rel', ft, fc, tt)}\n\tfromColumn: {ft}.{fc}\n\ttoColumn: {tt}.{tc}\n\n"
    write(d / "relationships.tmdl", rel)

# ======================================================================
#  INFORME (PBIR)
# ======================================================================
SCH = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition"

def L(v):
    if isinstance(v, bool):
        return {"expr": {"Literal": {"Value": "true" if v else "false"}}}
    if isinstance(v, (int, float)):
        return {"expr": {"Literal": {"Value": f"{v}D"}}}
    return {"expr": {"Literal": {"Value": "'" + str(v).replace("'", "''") + "'"}}}

def C(hexc):
    return {"solid": {"color": L(hexc)}}

def col(entity, prop):
    return {"Column": {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}}

def mea(prop, entity="Medidas"):
    return {"Measure": {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}}

def proj(field, display=None):
    kind = "Column" if "Column" in field else "Measure"
    ent = field[kind]["Expression"]["SourceRef"]["Entity"]
    prop = field[kind]["Property"]
    p = {"field": field, "queryRef": f"{ent}.{prop}", "nativeQueryRef": prop}
    if display:
        p["displayName"] = display
    return p

def qref(field):
    kind = "Column" if "Column" in field else "Measure"
    return f"{field[kind]['Expression']['SourceRef']['Entity']}.{field[kind]['Property']}"

def obj(**props):
    return [{"properties": props}]

CONTAINER = {
    "background": obj(show=L(False)),
    "border": obj(show=L(False)),
    "title": obj(show=L(False)),
    "dropShadow": obj(show=L(False)),
}

def fill_measure(measure):
    return {"properties": {"fill": {"solid": {"color": {"expr": mea(measure)}}}},
            "selector": {"data": [{"dataViewWildcard": {"matchingOption": 1}}]}}

def fill_value(entity, prop, value, color):
    return {"properties": {"fill": C(color)},
            "selector": {"data": [{"scopeId": {"Comparison": {"ComparisonKind": 0, "Left": col(entity, prop),
                                                              "Right": {"Literal": {"Value": "'" + value + "'"}}}}}]}}

def fill_series_measure(measure, color):
    return {"properties": {"fill": C(color)}, "selector": {"metadata": f"Medidas.{measure}"}}

def fill_default(color):
    return {"properties": {"fill": C(color)}}

FONT = "'Segoe UI'"
FONT_B = "'Segoe UI Semibold'"

def bar_objects(fills, labels=True, value_axis=False, legend=False, label_width=None):
    o = {
        "categoryAxis": obj(showAxisTitle=L(False), fontSize=L(8.5), labelColor=C(INK2), fontFamily=L(FONT),
                            **({"maxMarginFactor": {"expr": {"Literal": {"Value": f"{label_width}L"}}}} if label_width else {})),
        "valueAxis": obj(show=L(value_axis), showAxisTitle=L(False), gridlineShow=L(value_axis),
                         gridlineColor=C(GRID), fontSize=L(8), labelColor=C(INK3)),
        "labels": obj(show=L(labels), fontSize=L(8.5), color=C(INK), labelDisplayUnits=L(1), fontFamily=L(FONT_B)),
        "legend": obj(show=L(legend), position=L("Top"), fontSize=L(8.5), labelColor=C(INK2), showTitle=L(False)),
        "dataPoint": fills,
    }
    return o

def chart(vtype, category, values, fills, series=None, sort=None, labels=True, value_axis=False, legend=False,
          label_width=None, tooltips=None):
    qs = {"Category": {"projections": [proj(category)]},
          "Y": {"projections": [proj(v[0], v[1] if len(v) > 1 else None) for v in values]}}
    if series:
        qs["Series"] = {"projections": [proj(series)]}
    q = {"queryState": qs}
    if sort:
        q["sortDefinition"] = {"sort": [{"field": sort[0], "direction": sort[1]}], "isDefaultSort": False}
    return {"visualType": vtype, "query": q,
            "objects": bar_objects(fills, labels, value_axis, legend, label_width),
            "visualContainerObjects": CONTAINER, "drillFilterOtherVisuals": True}

def combo(category, columns, lines, fills, sort=None):
    q = {"queryState": {"Category": {"projections": [proj(category)]},
                        "Y": {"projections": [proj(v[0], v[1]) for v in columns]},
                        "Y2": {"projections": [proj(v[0], v[1]) for v in lines]}}}
    if sort:
        q["sortDefinition"] = {"sort": [{"field": sort[0], "direction": sort[1]}], "isDefaultSort": False}
    o = bar_objects(fills, labels=True, value_axis=False, legend=True)
    o["lineStyles"] = obj(strokeWidth=L(2), showMarker=L(False))
    return {"visualType": "lineClusteredColumnComboChart", "query": q, "objects": o,
            "visualContainerObjects": CONTAINER, "drillFilterOtherVisuals": True}

def area(category, measure, series, fills):
    return {"visualType": "stackedAreaChart",
            "query": {"queryState": {"Category": {"projections": [proj(category)]},
                                     "Series": {"projections": [proj(series)]},
                                     "Y": {"projections": [proj(mea(measure), "MHz")]}},
                      "sortDefinition": {"sort": [{"field": category, "direction": "Ascending"}], "isDefaultSort": False}},
            "objects": bar_objects(fills, labels=False, value_axis=True, legend=True),
            "visualContainerObjects": CONTAINER, "drillFilterOtherVisuals": True}

def number_card(measure, size=22, color=INK):
    return {"visualType": "multiRowCard",
            "query": {"queryState": {"Values": {"projections": [proj(mea(measure))]}}},
            "objects": {
                "dataLabels": obj(fontSize=L(size), color=C(color), fontFamily=L(FONT_B)),
                "categoryLabels": obj(show=L(False)),
                "card": obj(barShow=L(False)),
                "cardTitle": obj(show=L(False)),
            },
            "visualContainerObjects": CONTAINER, "drillFilterOtherVisuals": True}

def text_card(measure):
    return number_card(measure, size=8, color=INK3)

def slicer(field, mode="Dropdown", single=False):
    return {"visualType": "slicer",
            "query": {"queryState": {"Values": {"projections": [proj(field)]}}},
            "objects": {
                "data": obj(mode=L(mode)),
                "header": obj(show=L(False)),
                "items": obj(fontSize=L(9), fontColor=C(INK), fontFamily=L(FONT)),
                "selection": obj(selectAllCheckboxEnabled=L(not single), singleSelect=L(single)),
            },
            "visualContainerObjects": CONTAINER, "drillFilterOtherVisuals": True}

def table(fields, sort=None, totals=True):
    q = {"queryState": {"Values": {"projections": [proj(f[0], f[1]) for f in fields]}}}
    if sort:
        q["sortDefinition"] = {"sort": [{"field": sort[0], "direction": sort[1]}], "isDefaultSort": False}
    return {"visualType": "tableEx", "query": q,
            "objects": {
                "columnHeaders": obj(fontColor=C(INK), backColor=C("#ffffff"), fontFamily=L(FONT_B), fontSize=L(8.5), wordWrap=L(False)),
                "values": obj(fontColorPrimary=C(INK), fontColorSecondary=C(INK), backColorPrimary=C("#ffffff"),
                              backColorSecondary=C("#fafbfc"), fontSize=L(8.5), fontFamily=L(FONT), wordWrap=L(False)),
                "grid": obj(gridVertical=L(False), gridHorizontal=L(True), gridHorizontalColor=C(GRID), rowPadding=L(2)),
                "total": obj(totals=L(totals), fontFamily=L(FONT_B), fontSize=L(8.5), fontColor=C(INK)),
            },
            "visualContainerObjects": CONTAINER, "drillFilterOtherVisuals": True}

def donut(category, measure, fills):
    return {"visualType": "donutChart",
            "query": {"queryState": {"Category": {"projections": [proj(category)]},
                                     "Y": {"projections": [proj(mea(measure))]}}},
            "objects": {
                "legend": obj(show=L(True), position=L("Right"), fontSize=L(9), labelColor=C(INK2), showTitle=L(False)),
                "labels": obj(show=L(True), labelStyle=L("Data value, percent of total"), fontSize=L(8.5), color=C(INK)),
                "dataPoint": fills,
            },
            "visualContainerObjects": CONTAINER, "drillFilterOtherVisuals": True}

# ---------------------------------------------------------------- campos
OPER = col("Operadores", "operador")
GRUPO = col("Operadores", "grupo")
BANDA = col("Bandas", "banda")
ANIO_ACTO = col("Actos", "anio_acto")
ANIO_SUB = col("Subastas", "anio")
GRUPO_FILLS = [fill_value("Operadores", "grupo", g, c) for g, c in GRUPOS]
OPER_E = col("BaseCalculada", "operador")
GRUPO_E = col("BaseCalculada", "grupo")
BANDA_E = col("BandaEspectro", "banda")
CORTE = col("Cortes", "etiqueta")
GRUPO_E_FILLS = [fill_value("BaseCalculada", "grupo", g, c) for g, c in GRUPOS]
B = "BaseCalculada"

def pad(r, dx=0, dy=0, dw=0, dh=0):
    x, y, w, h = r
    return [x + dx, y + dy, w + dw, h + dh]

def kpi_rect(r):   # número de la tarjeta
    x, y, w, h = r
    return [x - 8, y - 12, w + 12, 50]

def em_rect(r):    # descripción dinámica bajo el rótulo
    x, y, w, h = r
    return [x - 8, y - 9, w + 12, 30]

SLICERS_E = lambda p, third, single=True: [
    (pad(RECTS[p]["slicer0"], 0, -2, 0, 4), slicer(OPER_E)),
    (pad(RECTS[p]["slicer1"], 0, -2, 0, 4), slicer(BANDA_E)),
    (pad(RECTS[p]["slicer2"], 0, -2, 0, 4), slicer(third, single=single)),
]

SLICERS = lambda p, third: [
    (pad(RECTS[p]["slicer0"], 0, -2, 0, 4), slicer(OPER)),
    (pad(RECTS[p]["slicer1"], 0, -2, 0, 4), slicer(BANDA)),
    (pad(RECTS[p]["slicer2"], 0, -4, 0, 12), slicer(third, "Between")),
]

def build_pages():
    R = RECTS
    pages = []
    # ---------------- Página 1
    p = "p1"
    v = [
        (kpi_rect(R[p]["p1-num0"]), number_card("Total actos")),
        (kpi_rect(R[p]["p1-num1"]), number_card("Total registros")),
        (kpi_rect(R[p]["p1-num2"]), number_card("Total obligaciones")),
        (kpi_rect(R[p]["p1-num3"]), number_card("Valor subastas texto")),
        (em_rect(R[p]["p1-em3"]), text_card("Rango años subasta")),
        (kpi_rect(R[p]["p1-num4"]), number_card("Actos validados texto")),
        (em_rect(R[p]["p1-em4"]), text_card("Actos en revisión texto")),
        (pad(R[p]["c-anio"], -6, -4, 10, 8), chart("columnChart", col("Actos", "anio_texto"), [(mea("Total actos"), "Actos")],
                                                     GRUPO_FILLS, series=GRUPO, sort=(col("Actos", "anio_texto"), "Ascending"),
                                                     labels=False, value_axis=True, legend=True)),
        (pad(R[p]["c-op"], -6, -4, 10, 8), chart("clusteredBarChart", OPER, [(mea("Total actos"), "Actos")],
                                                   [fill_measure("Color operador")], sort=(mea("Total actos"), "Descending"))),
        (pad(R[p]["c-accion"], -6, -4, 10, 8), chart("clusteredBarChart", col("Actos", "accion_acto"), [(mea("Total actos"), "Actos")],
                                                       [fill_default(ANE)], sort=(mea("Total actos"), "Descending"))),
        (pad(R[p]["c-aspecto"], -6, -4, 10, 8), chart("clusteredBarChart", col("Actos", "aspecto_afectado"), [(mea("Total actos"), "Actos")],
                                                        [fill_default(ANE)], sort=(mea("Total actos"), "Descending"), label_width=45)),
        (pad(R[p]["c-estado"], -6, -4, 10, 8), donut(col("Actos", "estado_revision"), "Total actos",
                                                       [fill_value("Actos", "estado_revision", "Validado", OK),
                                                        fill_value("Actos", "estado_revision", "Observado", WARN),
                                                        fill_value("Actos", "estado_revision", "En revisión", NEUTRAL)])),
    ] + SLICERS(p, ANIO_ACTO)
    pages.append(("resumen", "Resumen", "fondo_resumen.png", v))

    # ---------------- Página 2
    p = "p2"
    v = [
        (kpi_rect(R[p]["p2-num0"]), number_card("Subastas registradas")),
        (em_rect(R[p]["p2-em0"]), text_card("Años subasta texto")),
        (kpi_rect(R[p]["p2-num1"]), number_card("Adjudicaciones")),
        (kpi_rect(R[p]["p2-num2"]), number_card("MHz adjudicados texto")),
        (kpi_rect(R[p]["p2-num3"]), number_card("Valor licencias texto")),
        (pad(R[p]["c-subval"], -6, -4, 10, 8), chart("columnChart", col("Subastas", "anio_texto"), [(mea("Valor licencias (mm)"), "Miles de millones COP")],
                                                       GRUPO_FILLS, series=GRUPO, sort=(col("Subastas", "anio_texto"), "Ascending"),
                                                       labels=False, value_axis=True, legend=True)),
        (pad(R[p]["t-sub"], -6, -2, 10, 6), table([
            (col("Subastas", "id_adjudicacion"), "Adjudicación"), (col("Subastas", "anio_texto"), "Año"),
            (col("Subastas", "banda"), "Banda"), (col("Subastas", "operador"), "Operador"),
            (mea("MHz adjudicados"), "MHz"), (col("Subastas", "duplexacion"), "Dúplex"),
            (mea("Valor licencias (mm)"), "Valor")], sort=(col("Subastas", "id_adjudicacion"), "Ascending"))),
        (pad(R[p]["c-banda"], -6, -4, 10, 8), chart("clusteredBarChart", BANDA, [(mea("MHz adjudicados"), "MHz adjudicados")],
                                                      [fill_default(ANE)], sort=(BANDA, "Ascending"))),
        (pad(R[p]["c-subop"], -6, -4, 10, 8), chart("clusteredBarChart", OPER, [(mea("Valor licencias (mm)"), "Miles de millones COP")],
                                                      [fill_measure("Color operador")], sort=(mea("Valor licencias (mm)"), "Descending"))),
    ] + SLICERS(p, ANIO_SUB)
    pages.append(("subastas", "Espectro y subastas", "fondo_subastas.png", v))

    # ---------------- Página 3
    p = "p3"
    v = [
        (kpi_rect(R[p]["p3-num0"]), number_card("Contraprestación texto")),
        (em_rect(R[p]["p3-em0"]), text_card("Actos con contraprestación texto")),
        (kpi_rect(R[p]["p3-num1"]), number_card("Pecuniaria texto")),
        (em_rect(R[p]["p3-em1"]), text_card("Pecuniaria % texto")),
        (kpi_rect(R[p]["p3-num2"]), number_card("Obligaciones de hacer texto")),
        (em_rect(R[p]["p3-em2"]), text_card("Obligaciones de hacer % texto")),
        (kpi_rect(R[p]["p3-num3"]), number_card("Por desagregar texto")),
        (em_rect(R[p]["p3-em3"]), text_card("Actos incompletos texto")),
        (pad(R[p]["c-contra"], -6, -4, 10, 8), chart("barChart", OPER,
                                                       [(mea("Pecuniaria (mm)"), "Pecuniaria"), (mea("Obligaciones de hacer (mm)"), "Obligaciones de hacer"),
                                                        (mea("Por desagregar (mm)"), "Por desagregar")],
                                                       [fill_series_measure("Pecuniaria (mm)", PART1),
                                                        fill_series_measure("Obligaciones de hacer (mm)", PART2),
                                                        fill_series_measure("Por desagregar (mm)", PART3)],
                                                       sort=(mea("Pecuniaria (mm)"), "Descending"), labels=False, legend=True)),
        (pad(R[p]["c-obltipo"], -6, -4, 10, 8), chart("clusteredBarChart", col("Obligaciones", "tipo_obligacion"),
                                                        [(mea("Total obligaciones"), "Obligaciones")], [fill_default(ANE)],
                                                        sort=(mea("Total obligaciones"), "Descending"), label_width=45)),
        (pad(R[p]["t-contra"], -6, -2, 10, 6), table([
            (col("Actos", "acto"), "Acto"), (col("Actos", "operador"), "Operador"), (col("Actos", "accion_acto"), "Acción"),
            (col("Actos", "banda"), "Banda"), (mea("Contraprestación (mm)"), "Total"), (mea("Pecuniaria (mm)"), "Pecuniaria"),
            (mea("Obligaciones de hacer (mm)"), "Oblig. de hacer")], sort=(mea("Contraprestación (mm)"), "Descending"))),
        (pad(R[p]["c-oblop"], -6, -4, 10, 8), chart("clusteredBarChart", OPER, [(mea("Total obligaciones"), "Obligaciones")],
                                                      [fill_default(ANE)], sort=(mea("Total obligaciones"), "Descending"))),
    ] + SLICERS(p, ANIO_ACTO)
    pages.append(("contraprestacion", "Contraprestación y obligaciones", "fondo_contraprestacion.png", v))

    # ---------------- Página 4 · Calidad del dato (resumen v5)
    p = "p4"
    v = [
        (kpi_rect(R[p]["p4-num0"]), number_card("Coincidencia ahora texto")),
        (em_rect(R[p]["p4-em0"]), text_card("Coincidencia antes texto")),
        (kpi_rect(R[p]["p4-num1"]), number_card("Actos protegidos")),
        (kpi_rect(R[p]["p4-num2"]), number_card("Campos regenerados")),
        (kpi_rect(R[p]["p4-num3"]), number_card("Documentos 05 extraídos")),
        (em_rect(R[p]["p4-em3"]), text_card("Documentos 05 texto")),
        (kpi_rect(R[p]["p4-num4"]), number_card("Documentos bloqueados")),
        (pad(R[p]["c-destino"], -6, -4, 10, 8), chart("clusteredBarChart", col("Extraccion05", "categoria"),
                                                        [(mea("Documentos 05"), "Documentos")], [fill_measure("Color destino")],
                                                        sort=(mea("Documentos 05"), "Descending"), label_width=50)),
        (pad(R[p]["c-control"], -6, -4, 10, 8), chart("clusteredBarChart", col(B, "control_registro"),
                                                        [(mea("Registros base calculada"), "Registros")], [fill_measure("Color control")],
                                                        sort=(mea("Registros base calculada"), "Descending"), label_width=50)),
        ([R[p]["c-revdoc"][0] - 6, R[p]["c-revdoc"][1] - 4, R[p]["c-revdoc"][2] + 10, 262],
         chart("clusteredBarChart", col("Contraste", "campo"), [(mea("Iguales antes %"), "v4 entregada"), (mea("Iguales ahora %"), "Extractor actual")],
               [fill_series_measure("Iguales antes %", "#c5ccd3"), fill_series_measure("Iguales ahora %", ANE)],
               sort=(col("Contraste", "campo"), "Ascending"), labels=False, legend=True, label_width=45)),
        (pad(R[p]["l-bloq"], -6, -2, 10, 6), table([
            (col("BloqueadosV5", "tipo"), "Tipo"), (col("BloqueadosV5", "archivo"), "Documento"),
            (mea("Documentos no procesados"), "N.º")], sort=(col("BloqueadosV5", "tipo"), "Ascending"))),
        (pad(R[p]["c-vig"], -6, -4, 10, 8), chart("clusteredBarChart", col(B, "vigente_consulta"),
                                                    [(mea("Registros base calculada"), "Registros")], [fill_measure("Color vigencia")],
                                                    sort=(mea("Registros base calculada"), "Descending"))),
        (pad(R[p]["l-ctl"], -6, -2, 10, 6), table([(col("ReglasRevision", "solicitud"), "Solicitud de la revisión"),
                                                    (col("ReglasRevision", "casos"), "Casos")],
                                                   sort=(col("ReglasRevision", "solicitud"), "Ascending"), totals=False)),
    ] + SLICERS(p, ANIO_ACTO)
    pages.append(("calidad", "Calidad del dato", "fondo_calidad.png", v))

    # ---------------- Página 5 · Espectro por banda (vistas 1, 2 y 6 de la propuesta)
    p = "p5"
    v = [
        (kpi_rect(R[p]["p5-num0"]), number_card("MHz vigentes texto")),
        (kpi_rect(R[p]["p5-num1"]), number_card("MHz validados texto")),
        (kpi_rect(R[p]["p5-num2"]), number_card("MHz canalizados texto")),
        (kpi_rect(R[p]["p5-num3"]), number_card("MHz sin asignar texto")),
        (kpi_rect(R[p]["p5-num4"]), number_card("Próximo vencimiento texto")),
        (em_rect(R[p]["p5-em4"]), text_card("Próximo vencimiento detalle")),
        (pad(R[p]["c-asigcan"], -6, -4, 10, 8), chart("clusteredColumnChart", BANDA_E,
                                                        [(mea("MHz vigentes"), "Registrado vigente"), (mea("MHz canalizados"), "Canalizado IMT")],
                                                        [fill_series_measure("MHz vigentes", ANE), fill_series_measure("MHz canalizados", "#c5ccd3")],
                                                        sort=(BANDA_E, "Ascending"), legend=True)),
        (pad(R[p]["c-mhzop"], -6, -4, 10, 8), chart("clusteredBarChart", OPER_E, [(mea("MHz vigentes"), "MHz")],
                                                      [fill_measure("Color operador estado")], sort=(mea("MHz vigentes"), "Descending"))),
        (pad(R[p]["c-bandaop"], -6, -4, 10, 8), chart("barChart", BANDA_E, [(mea("MHz vigentes"), "MHz")], GRUPO_E_FILLS,
                                                        series=GRUPO_E, sort=(BANDA_E, "Ascending"), labels=False, value_axis=True, legend=True)),
        (pad(R[p]["c-estcorte"], -6, -4, 10, 8), chart("clusteredBarChart", col("EstadoCorte", "estado"), [(mea("Estados al corte"), "Registros")],
                                                         [fill_measure("Color estado corte")], sort=(col("EstadoCorte", "estado"), "Ascending"), label_width=50)),
    ] + SLICERS_E(p, CORTE)
    pages.append(("espectro_banda", "Espectro por banda", "fondo_espectro_banda.png", v))

    # ---------------- Página 6 · Bloques (vista 3)
    p = "p6"
    v = [
        (kpi_rect(R[p]["p6-num0"]), number_card("Bloques vigentes")),
        (kpi_rect(R[p]["p6-num1"]), number_card("MHz vigentes texto")),
        (kpi_rect(R[p]["p6-num2"]), number_card("Bloques por verificar")),
        (kpi_rect(R[p]["p6-num3"]), number_card("Bloques validados")),
        (pad(R[p]["t-bloq"], -6, -2, 10, 6), table([
            (col(B, "banda"), "Banda"), (col(B, "operador"), "Titular"), (col(B, "frecuencias"), "Frecuencias (MHz)"),
            (mea("MHz del bloque al corte"), "MHz"), (col(B, "ambito_geografico"), "Ámbito"),
            (col(B, "territorios_incluidos"), "Territorio"), (col(B, "id_permiso"), "Permiso"), (col(B, "acto"), "Acto"),
            (col(B, "inicio_estado"), "Desde"), (col(B, "fin_estado"), "Hasta"), (col(B, "archivo_pdf"), "Archivo"),
            (col(B, "pagina_soporte"), "Página"), (col(B, "estado_revision"), "Revisión")],
            sort=(col(B, "banda"), "Ascending"), totals=False)),
        (pad(R[p]["c-bloqbanda"], -6, -4, 10, 8), chart("barChart", BANDA_E, [(mea("Bloques vigentes"), "Bloques")], GRUPO_E_FILLS,
                                                          series=GRUPO_E, sort=(BANDA_E, "Ascending"), labels=False, value_axis=True, legend=True)),
        (pad(R[p]["t-sinfecha"], -6, -2, 10, 6), table([
            (col(B, "banda"), "Banda"), (col(B, "operador"), "Titular"), (col(B, "frecuencias"), "Frecuencias"),
            (col(B, "acto"), "Acto"), (mea("Estado por verificar"), "MHz")], sort=(col(B, "banda"), "Ascending"), totals=False)),
    ] + SLICERS_E(p, CORTE)
    pages.append(("bloques", "Bloques", "fondo_bloques.png", v))

    # ---------------- Página 7 · Operadores y topes (vista 4)
    p = "p7"
    v = [
        (kpi_rect(R[p]["p7-num0"]), number_card("Regla aplicable", size=16)),
        (kpi_rect(R[p]["p7-num1"]), number_card("Operadores en tope")),
        (kpi_rect(R[p]["p7-num2"]), number_card("Ocupación máxima texto")),
        (em_rect(R[p]["p7-em2"]), text_card("Ocupación máxima detalle")),
        (kpi_rect(R[p]["p7-num3"]), number_card("MHz vigentes texto")),
    ]
    for k in (1, 2, 3):
        v += [
            (em_rect(R[p][f"s-tope{k}"]), text_card(f"Categoría {k} texto")),
            (pad(R[p][f"c-tope{k}"], -6, -4, 10, 8), combo(OPER_E, [(mea(f"MHz cat {k}"), "MHz asignados")],
                                                          [(mea(f"Tope cat {k} (operador)"), "Tope")],
                                                          [fill_series_measure(f"MHz cat {k}", ANE),
                                                           fill_series_measure(f"Tope cat {k} (operador)", ACCENT)],
                                                          sort=(mea(f"MHz cat {k}"), "Descending"))),
        ]
    v += [
        (pad(R[p]["t-topes"], -6, -2, 10, 6), table(
            [(OPER_E, "Operador")] + [(mea(m.format(k=k)), t.format(k=k)) for k in (1, 2, 3)
                                      for m, t in (("MHz cat {k}", "Cat. {k} · MHz"), ("Tope cat {k} (operador)", "Cat. {k} · tope"),
                                                   ("Margen cat {k}", "Cat. {k} · margen"))],
            sort=(OPER_E, "Ascending"), totals=False)),
    ] + SLICERS_E(p, CORTE)
    pages.append(("topes", "Operadores y topes", "fondo_topes.png", v))

    # ---------------- Página 8 · Línea de tiempo (vista 7)
    p = "p8"
    v = [
        (kpi_rect(R[p]["p8-num0"]), number_card("Permisos")),
        (kpi_rect(R[p]["p8-num1"]), number_card("Actos en el historial")),
        (em_rect(R[p]["p8-em1"]), text_card("Periodo del historial")),
        (kpi_rect(R[p]["p8-num2"]), number_card("Estados registrados")),
        (kpi_rect(R[p]["p8-num3"]), number_card("Antecedentes y cierres")),
        (pad(R[p]["c-evol"], -6, -4, 10, 8), area(col("Anios", "anio_texto"), "MHz vigentes al cierre", GRUPO_E, GRUPO_E_FILLS)),
        (pad(R[p]["t-hist"], -6, -2, 10, 6), table([
            (col(B, "fecha_acto"), "Fecha"), (col(B, "acto"), "Acto"), (col(B, "accion_acto"), "Acción"),
            (col(B, "aspecto_afectado"), "Aspecto"), (col(B, "id_permiso"), "Permiso"), (col(B, "operador"), "Titular"),
            (col(B, "banda"), "Banda"), (col(B, "frecuencias"), "Frecuencias"), (col(B, "inicio_estado"), "Desde"),
            (col(B, "fin_estado"), "Hasta"), (col(B, "tratamiento_permiso"), "Tratamiento"),
            (col(B, "archivo_pdf"), "Archivo"), (col(B, "pagina_soporte"), "Página"), (mea("Registros del historial"), "Filas")],
            sort=(col(B, "fecha_acto"), "Ascending"), totals=False)),
    ] + SLICERS_E(p, col(B, "id_permiso"), single=False)
    pages.append(("linea_tiempo", "Línea de tiempo", "fondo_linea_tiempo.png", v))

    # orden de las pestañas: lo actual y lo de la propuesta, sin repetir información
    orden = ["resumen", "espectro_banda", "bloques", "topes", "subastas", "contraprestacion", "linea_tiempo", "calidad"]
    pages.sort(key=lambda pg: orden.index(pg[0]))
    return pages

IMAGES = {"fondo_resumen.png": "p1", "fondo_subastas.png": "p2",
          "fondo_contraprestacion.png": "p3", "fondo_calidad.png": "p4",
          "fondo_espectro_banda.png": "p5", "fondo_bloques.png": "p6",
          "fondo_topes.png": "p7", "fondo_linea_tiempo.png": "p8"}
THEME_FILE = "Tema_ANE_ED08.json"

THEME = {
    "name": "ANE ED08",
    "dataColors": [ANE, "#0083a3", "#c98a00", "#3366cc", "#d4572a", "#13a3a3", "#9aa5b1", ANE2, ACCENT, OK, WARN, BAD],
    "background": "#FFFFFF", "foreground": INK, "tableAccent": ANE,
    "good": OK, "neutral": WARN, "bad": BAD, "maximum": ANE, "center": "#9fb3c8", "minimum": "#e6f2f5",
    "textClasses": {
        "callout": {"fontSize": 22, "fontFace": "Segoe UI Semibold", "color": INK},
        "title": {"fontSize": 11, "fontFace": "Segoe UI Semibold", "color": INK},
        "header": {"fontSize": 10, "fontFace": "Segoe UI Semibold", "color": INK},
        "label": {"fontSize": 9, "fontFace": "Segoe UI", "color": INK2},
    },
    "visualStyles": {
        "*": {"*": {
            "background": [{"show": False}],
            "border": [{"show": False}],
            "dropShadow": [{"show": False}],
            "title": [{"show": False}],
        }},
        "page": {"*": {"outspace": [{"color": {"solid": {"color": "#e9ecef"}}}],
                       "background": [{"transparency": 0}]}},
        "tableEx": {"*": {
            "columnHeaders": [{"fontColor": {"solid": {"color": INK}}, "backColor": {"solid": {"color": "#ffffff"}}, "fontFamily": "Segoe UI Semibold"}],
            "values": [{"backColorSecondary": {"solid": {"color": "#fafbfc"}}}],
            "grid": [{"gridVertical": False, "gridHorizontalColor": {"solid": {"color": GRID}}}],
        }},
    },
}

BASE_THEME = {"name": "CY24SU10", "dataColors": THEME["dataColors"], "background": "#FFFFFF",
              "foreground": "#252423", "tableAccent": "#118DFF"}

def build_report(root, pages):
    d = root / "definition"
    write(root / "definition.pbir", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definitionProperties/2.0.0/schema.json",
        "version": "4.0",
        "datasetReference": {"byPath": {"path": f"../{NAME}.SemanticModel"}}})
    write(root / ".platform", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
        "metadata": {"type": "Report", "displayName": NAME},
        "config": {"version": "2.0", "logicalId": gid("logical", "report")}})
    write(d / "version.json", {"$schema": f"{SCH}/versionMetadata/1.0.0/schema.json", "version": "2.0.0"})
    items = [{"name": THEME_FILE, "path": THEME_FILE, "type": "CustomTheme"}]
    items += [{"name": n, "path": n, "type": "Image"} for n in IMAGES]
    write(d / "report.json", {
        "$schema": f"{SCH}/report/1.0.0/schema.json",
        "themeCollection": {
            "baseTheme": {"name": "CY24SU10", "reportVersionAtImport": "5.59", "type": "SharedResources"},
            "customTheme": {"name": THEME_FILE, "reportVersionAtImport": "5.59", "type": "RegisteredResources"}},
        "layoutOptimization": "None",
        "resourcePackages": [
            {"name": "SharedResources", "type": "SharedResources",
             "items": [{"name": "CY24SU10", "path": "BaseThemes/CY24SU10.json", "type": "BaseTheme"}]},
            {"name": "RegisteredResources", "type": "RegisteredResources", "items": items}],
        "settings": {"useStylableVisualContainerHeader": True, "defaultDrillFilterOtherVisuals": True,
                     "allowChangeFilterTypes": True, "useEnhancedTooltips": True, "useDefaultAggregateDisplayName": True}})
    write(root / "StaticResources" / "SharedResources" / "BaseThemes" / "CY24SU10.json", BASE_THEME)
    write(root / "StaticResources" / "RegisteredResources" / THEME_FILE, THEME)
    for img, p in IMAGES.items():
        dst = root / "StaticResources" / "RegisteredResources" / img
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(HERE / "out" / f"fondo_{p}.png", dst)
    write(d / "pages" / "pages.json", {"$schema": f"{SCH}/pagesMetadata/1.0.0/schema.json",
                                        "pageOrder": [pg[0] for pg in pages], "activePageName": pages[0][0]})
    for pname, display, img, visuals in pages:
        pd = d / "pages" / pname
        write(pd / "page.json", {
            "$schema": f"{SCH}/page/1.0.0/schema.json",
            "name": pname, "displayName": display, "displayOption": "FitToPage", "height": 720, "width": 1280,
            "objects": {
                "background": [{"properties": {
                    "image": {"image": {"name": L(img),
                                        "url": {"expr": {"ResourcePackageItem": {"PackageName": "RegisteredResources", "PackageType": 1, "ItemName": img}}},
                                        "scaling": L("Fit")}},
                    "transparency": L(0)}}],
                "outspace": [{"properties": {"color": C("#e9ecef")}}],
            }})
        for i, (rect, vis) in enumerate(visuals):
            vn = vname(pname, str(i), vis["visualType"])
            x, y, w, h = rect
            write(pd / "visuals" / vn / "visual.json", {
                "$schema": f"{SCH}/visualContainer/1.0.0/schema.json",
                "name": vn,
                "position": {"x": x, "y": y, "z": (i + 1) * 1000, "width": w, "height": h, "tabOrder": (i + 1) * 1000},
                "visual": vis})

def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    write(OUT / f"{NAME}.pbip", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/pbip/pbipProperties/1.0.0/schema.json",
        "version": "1.0", "artifacts": [{"report": {"path": f"{NAME}.Report"}}],
        "settings": {"enableAutoRecovery": True}})
    write(OUT / ".gitignore", "**/.pbi/localSettings.json\n**/.pbi/cache.abf\n")
    build_model(OUT / f"{NAME}.SemanticModel")
    pages = build_pages()
    build_report(OUT / f"{NAME}.Report", pages)
    shutil.copy(OUT / f"{NAME}.Report" / "StaticResources" / "RegisteredResources" / THEME_FILE, OUT / THEME_FILE)
    n = sum(len(p[3]) for p in pages)
    print("ok", OUT, "visuales:", n, "medidas:", len(MEASURES))

main()
