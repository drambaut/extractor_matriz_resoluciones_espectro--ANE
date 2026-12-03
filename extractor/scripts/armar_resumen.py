"""Arma Resumen_procesamiento_ED08_v4.xlsx con lo que pidió el revisor (correo del 19/11/2026):

1. Resumen del procesamiento.
2. Relación de documentos bloqueados o pendientes.

Ambos separados en extracción realizada, controles automáticos y revisión documental.
Lee la v3 (base), la v4 (salida) y los registros de salidas/logs. No modifica las matrices.

Uso: .venv/bin/python scripts/armar_resumen.py
"""
import collections
import csv
import json
import re
import unicodedata
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

P = Path(__file__).resolve().parents[2]
LOGS = P / "extractor/salidas/logs"
SALIDA = P / "Resumen_procesamiento_ED08_v4.xlsx"
LOTE = ("06_2014_2018_Otros", "07_2019_Subasta_IMT")
RELACIONES = ("modifica", "renueva", "resuelve recurso", "cede", "devuelve", "revoca", "aclara", "permiso original")


def nfc(s):
    return unicodedata.normalize("NFC", str(s or ""))


def leer_csv(nombre):
    with open(LOGS / nombre, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f, delimiter=";"))


def ruta_lote(carpeta):
    return nfc(carpeta).replace("../Datos/", "")


def del_lote(carpeta):
    return ruta_lote(carpeta).startswith(LOTE)


def carpeta_corta(carpeta):
    partes = ruta_lote(carpeta).split("/")
    return "/".join(partes[:3]) if partes[0].startswith("07_") else "/".join(partes[:2])


def filas(wb, hoja):
    rows = list(wb[hoja].iter_rows(values_only=True))
    return list(rows[0]), [dict(zip(rows[0], r)) for r in rows[1:] if r[0]]


v3 = openpyxl.load_workbook(P / "MatrizCampos_ED08_v3.xlsx", read_only=True, data_only=True)
v4 = openpyxl.load_workbook(P / "MatrizCampos_ED08_v4.xlsx", read_only=True, data_only=True)

# ---------- matriz: integridad de la v3 y filas nuevas ----------
integridad, nuevas = [], {}
for hoja in ("01_Ingreso", "02_Obligaciones_Hacer", "04_Actos_Subastas"):
    h3, f3 = filas(v3, hoja)
    h4, f4 = filas(v4, hoja)
    k3, k4 = {r[h3[0]]: r for r in f3}, {r[h4[0]]: r for r in f4}
    modificadas = sum(1 for k, r in k3.items() if k in k4 and any(k4[k].get(c) != r.get(c) for c in h3))
    faltantes = sum(1 for k in k3 if k not in k4)
    integridad.append((hoja, len(f3), len(f4), len(f4) - len(f3), faltantes, modificadas))
    nuevas[hoja] = [r for r in f4 if r[h4[0]] not in k3]
n01, n02 = nuevas["01_Ingreso"], nuevas["02_Obligaciones_Hacer"]
ids_matriz = {r["id_acto"] for r in filas(v4, "01_Ingreso")[1]} | {r["id_acto_general"] for r in filas(v4, "04_Actos_Subastas")[1]}

# ---------- documentos del lote ----------
bloqueados = [b for b in leer_csv("bloqueados.csv") if del_lote(b["carpeta"])]
nombres_bloq = {nfc(b["archivo"]) for b in bloqueados}
procesados = [r for r in leer_csv("resumen.csv") if del_lote(r["carpeta"]) and nfc(r["archivo"]) not in nombres_bloq]


def destino(r):
    e = r["escritura_matriz"]
    if e.startswith("escrito"):
        return "escrito"
    if "ya está en la matriz" in e:
        return "v3"
    if "mismo acto" in e or "duplicado" in e:
        return "copia"
    if "resolución general" in e:
        return "general"
    return "otro"


COLS = ("escrito", "v3", "copia", "general", "bloq")
tabla_ext = collections.OrderedDict()
for r in procesados:
    d = tabla_ext.setdefault(carpeta_corta(r["carpeta"]), collections.Counter())
    d[destino(r)] += 1
    if destino(r) == "escrito":
        d["f01"] += int(r["filas_01"] or 0)
        d["f02"] += int(r["filas_02"] or 0)
for b in bloqueados:
    tabla_ext.setdefault(carpeta_corta(b["carpeta"]), collections.Counter())["bloq"] += 1
assert not any(d["otro"] for d in tabla_ext.values()), "documento con destino no clasificado"


def notas(lista, patron):
    return sum(1 for r in lista if re.search(patron, str(r.get("observaciones") or "")))


def con_destino(clave):
    return sum(1 for r in procesados if destino(r) == clave)


cierres = leer_csv("cierres_propuestos.csv")
complementos = leer_csv("complementos_propuestos.csv")

# ---------- reglas de la revisión de la v3 aplicadas durante la extracción ----------
reglas = [
    ("El expediente se asigna por bloque, no por resolución",
     "Si el bloque o su acto relacionado ya está en otro permiso, la fila se marca y no se reasigna sola.",
     notas(n01, r"REVISAR expediente"), "Filas de 01 con «[REVISAR expediente»"),
    ("Un bloque reproducido no suma MHz (tampoco cambios económicos, de garantía o cobertura)",
     "El bloque repetido queda como «Sin cambio del permiso», sin inicio de estado.",
     notas(n01, r"Bloque citado sin modificación"), "Filas de 01 con «Bloque citado sin modificación»"),
    ("Los plazos no son cantidades",
     "Si la cantidad va seguida de días, meses o años en su cita, se deja vacía.",
     notas(n02, r"es un plazo según la cita"), "Control activo; sin casos en este lote"),
    ("Los PDF 0597/0598 de 2014 tienen nombres cruzados: prima el contenido",
     "El acto se identifica por el encabezado del documento, no por el nombre del archivo.",
     2, "Resoluciones 0597 y 0598 de 2014 (ya en la v3)"),
    ("Los documentos rechazados por OCR conservan ruta de revisión manual",
     "Escaneos con menos del 50 % de palabras legibles no se envían a la IA; quedan con su ruta.",
     sum(1 for b in bloqueados if "ilegible" in b["razon"]), "Hoja 5_Bloqueados_pendientes, tipo «Escaneo ilegible»"),
    ("Sin duplicados: 01 actos particulares, 02 obligaciones, 04 actos generales",
     "Copias del mismo acto descartadas; resoluciones generales de subasta a la hoja 04.",
     con_destino("copia") + con_destino("general"),
     f"{con_destino('copia')} copias + {con_destino('general')} actos generales (3078 y 3121 de 2019)"),
    ("Reconstruir la secuencia histórica sin sumar versiones sustituidas",
     "Avisos de solapamiento con estados abiertos; cierres sobre filas de la v3 solo propuestos.",
     notas(n01, r"AVISO solapamiento") + len(cierres),
     f"{notas(n01, r'AVISO solapamiento')} avisos de solapamiento + {len(cierres)} cierres propuestos"),
    ("No sustituir ejecutoria ni fecha efectiva por la de expedición. Vacío no es cero",
     "Fecha efectiva igual a la expedición se descarta; firmeza sin constancia queda vacía.",
     notas(n01, r"Fecha efectiva pendiente") + notas(n01, r"Firmeza pendiente"),
     f"{notas(n01, r'Fecha efectiva pendiente')} fechas efectivas + {notas(n01, r'Firmeza pendiente')} firmezas vacías"),
    ("Garantías y modalidades no son OH valoradas; valores una vez por acto; distinguir compromiso, "
     "reconocimiento, pago y cumplimiento",
     "Cada obligación lleva su naturaleza; se retiran valores repetidos del acto o de un pago.",
     notas(n02, r"Naturaleza:") + notas(n02, r"Calculado: Se retira"),
     f"{notas(n02, r'Naturaleza:')} obligaciones con naturaleza anotada + {notas(n02, r'Calculado: Se retira')} valores retirados"),
    ("No sobrescribir las correcciones de la v3",
     "Las filas de la v3 están protegidas; los actos ya registrados solo generan propuestas.",
     sum(x[4] + x[5] for x in integridad), "Filas de la v3 faltantes o modificadas en la v4"),
    ("Mantener marcados los pendientes de la v3",
     "Sus filas no se tocan; las alertas de la hoja 03 siguen activas (ver hoja 3_Controles_automaticos).",
     None, "Alertas de control_registro y control_contraprestacion en filas de la v3"),
]

# ---------- controles automáticos de la matriz (fórmulas; requiere la v4 guardada en Excel) ----------
SIGNIFICADO = {
    "OK": ("Estado de espectro completo y sin conflictos", "Sin acción"),
    "Antecedente sin tenencia": ("Fila que no crea estado de espectro (recurso, modificación de cobertura, antecedente); "
                                 "no suma MHz", "Informativo"),
    "Cierre: actualizar intervalo anterior": ("Fila de cierre: el estado anterior debe tener su fin actualizado", "Revisión documental"),
    "Definir aspecto afectado": ("Aspecto afectado pendiente", "Revisión documental"),
    "Faltan datos de espectro": ("Estado sin id_permiso, id_segmento, operador o banda", "Revisión documental"),
    "Revisar rangos": ("MHz no calculables o tramos incoherentes con la duplexación", "Revisión documental"),
    "Falta inicio estado": ("Estado sin fecha de inicio efectivo (no se infiere de la expedición)", "Revisión documental"),
    "Revisar fechas": ("Fin anterior al inicio o inicio anterior al permiso", "Revisión documental"),
    "Intervalos solapados": ("Dos estados del mismo bloque vigentes al mismo tiempo: falta un cierre o sobra un estado",
                             "Revisión documental"),
    "Sin valores en esta fila": ("La fila no lleva valores económicos (se registran una vez por acto)", "Informativo"),
    "Completar tres valores numéricos": ("Total, pecuniaria y obligaciones de hacer no están los tres", "Revisión documental"),
    "Valores repetidos por acto": ("El acto tiene valores económicos en más de una fila", "Revisión documental"),
    "Diferencia por revisar": ("Total distinto de pecuniaria + obligaciones de hacer", "Revisión documental"),
}
h03, b03_v4 = filas(v4, "03_Base_Calculada")
_, b03_v3 = filas(v3, "03_Base_Calculada")
ids_01_v3 = {r["id_registro"] for r in filas(v3, "01_Ingreso")[1]}
assert len(b03_v4) == len(filas(v4, "01_Ingreso")[1]), (
    "La hoja 03 de la v4 no está recalculada: abrir MatrizCampos_ED08_v4.xlsx en Excel, guardar y volver a correr")
previo_v3 = {r["id_registro"]: r for r in b03_v3}
controles_matriz = []  # (hoja, columna, resultado, filas v3, filas nuevas)
for col in ("control_registro", "control_contraprestacion"):
    c3 = collections.Counter(r[col] for r in b03_v4 if r["id_registro"] in ids_01_v3)
    cn = collections.Counter(r[col] for r in b03_v4 if r["id_registro"] not in ids_01_v3)
    for v in sorted(set(c3) | set(cn), key=lambda v: -(c3[v] + cn[v])):
        controles_matriz.append(("03_Base_Calculada", col, v, c3[v], cn[v]))
for hoja, col in (("02_Obligaciones_Hacer", "control_obligacion"), ("04_Actos_Subastas", "control_acto_general")):
    k3 = {r[filas(v3, hoja)[0][0]] for r in filas(v3, hoja)[1]}
    hh, ff = filas(v4, hoja)
    c3 = collections.Counter(r[col] for r in ff if r[hh[0]] in k3)
    cn = collections.Counter(r[col] for r in ff if r[hh[0]] not in k3)
    for v in sorted(set(c3) | set(cn), key=lambda v: -(c3[v] + cn[v])):
        controles_matriz.append((hoja, col, v, c3[v], cn[v]))
otros_controles = []
for hoja in ("05_SubastasEspectro", "06_TopesEspectro", "09_Reglas_Topes", "10_Consulta_Topes", "12_Espectro_Disponible", "Temporal"):
    hh = filas(v4, hoja)[0]
    for col in [c for c in hh if c and "control" in str(c).lower()]:
        a = collections.Counter(r.get(col) for r in filas(v3, hoja)[1])
        b = collections.Counter(r.get(col) for r in filas(v4, hoja)[1])
        otros_controles.append((hoja, col, "Igual que en la v3" if a == b else "Cambió respecto a la v3",
                                "; ".join(f"{k}: {n}" for k, n in b.most_common() if k)))

# filas de la v3 cuyo control cambió por las filas nuevas
def _tramos(r):
    return [(r["inferior_1_mhz"], r["superior_1_mhz"]), (r["inferior_2_mhz"], r["superior_2_mhz"])]


def _cruzan(a, b):
    return any(x[0] is not None and y[0] is not None and x[0] < y[1] and y[0] < x[1] for x in _tramos(a) for y in _tramos(b))


COL_FIN = next(c for c in h03 if c and "fin_efectivo" in str(c))
v3_afectadas = []
for r in b03_v4:
    antes = previo_v3.get(r["id_registro"])
    if not antes or antes["control_registro"] == r["control_registro"]:
        continue
    causas = [o["id_registro"] for o in b03_v4
              if o["id_registro"] not in ids_01_v3 and o["tratamiento_permiso"] == "Estado" and o["inicio_estado"]
              and (o["id_segmento"] == r["id_segmento"] or (o["banda"] == r["banda"] and _cruzan(o, r)))
              and o["inicio_estado"] < (r[COL_FIN] or o["inicio_estado"]) and r["inicio_estado"] < (o[COL_FIN] or r["inicio_estado"])]
    v3_afectadas.append((r["id_registro"], r["id_acto"], antes["control_registro"], r["control_registro"], ", ".join(causas)))

# ---------- revisión documental ----------
def con_hallazgo(lista):
    return sum(1 for r in lista if re.search(r"REVISAR|AVISO solapamiento", str(r.get("observaciones") or "")))


def rango(hoja):
    """Filas de Excel que ocupan las filas nuevas (van a continuación de las de la v3)."""
    k3 = {r[0] for r in v3[hoja].iter_rows(min_row=2, values_only=True) if r[0]}
    pos = [i for i, r in enumerate(v4[hoja].iter_rows(values_only=True), 1) if i > 1 and r[0] and r[0] not in k3]
    assert pos == list(range(pos[0], pos[-1] + 1)), "las filas nuevas no son contiguas"
    return f"{pos[0]} a {pos[-1]}"


revision = [
    ("Filas nuevas de 01_Ingreso con hallazgo", con_hallazgo(n01),
     f"v4, hoja 01_Ingreso, filas {rango('01_Ingreso')}: observaciones que contienen «REVISAR» o «AVISO solapamiento»"),
    ("Filas nuevas de 02_Obligaciones_Hacer con hallazgo", con_hallazgo(n02),
     f"v4, hoja 02_Obligaciones_Hacer, filas {rango('02_Obligaciones_Hacer')}: observaciones que contienen «REVISAR»"),
    ("Diferencias entre el documento y actos ya revisados en la v3 (no aplicadas)", len(complementos),
     "Propuestas de complemento; la v3 no se modificó"),
    ("Cierres de estados propuestos sobre filas de la v3 (no aplicados)", len(cierres), "La v3 no se modificó"),
    ("Documentos bloqueados", len(bloqueados), "Hoja 5_Bloqueados_pendientes"),
]

# ---------- actos citados que no están en las carpetas ----------
cache = {}
for f in (P / "extractor/salidas/json").glob("*.json"):
    d = json.loads(f.read_text())
    k = nfc(d.get("nombre_archivo") or Path(d.get("archivo", "")).name)
    if k not in cache or d.get("procesado", "") > cache[k].get("procesado", ""):
        cache[k] = d
nombres_datos = [nfc(x.name) for x in (P / "Datos").rglob("*.pdf")]
por_solicitar = {}
for r in procesados:
    d = cache.get(nfc(r["archivo"]))
    for rel in (d or {}).get("extraccion", {}).get("actos_relacionados") or []:
        num, anio = re.sub(r"\D", "", str(rel.get("numero_acto") or "")), str(rel.get("anio") or "")
        if not num or not re.fullmatch(r"\d{4}", anio) or int(anio) < 2014:
            continue  # anteriores a 2014: carpetas históricas, fuera de este lote
        if not str(rel.get("relacion", "")).startswith(RELACIONES):
            continue
        ida = f"RES-MINTIC-{anio}-{int(num):05d}"
        if ida in ids_matriz:
            continue
        patron = re.compile(rf"(?<!\d)0*{int(num)}(?!\d)")
        if any(patron.search(n) and anio in n for n in nombres_bloq):
            continue  # ya figura como bloqueado
        x = por_solicitar.setdefault(ida, {"num": num, "anio": anio, "rel": rel["relacion"], "por": set()})
        x["por"].add(r["id_acto"])
revision.append(("Actos citados que no están en las carpetas (solicitar)", len(por_solicitar), "Hoja 5_Bloqueados_pendientes"))
for hoja, col, v, n3, nn in controles_matriz:
    if nn and SIGNIFICADO.get(v, ("", "Revisión documental"))[1] == "Revisión documental":
        revision.append((f"Filas nuevas con «{v}» ({col})", nn,
                         f"v4, hoja {hoja}, columna {col}" + (f", filas {rango('01_Ingreso')}" if hoja == "03_Base_Calculada" else "")))
for reg, acto, antes, ahora, causas in v3_afectadas:
    revision.append((f"Fila de la v3 {reg} ({acto}) pasó de «{antes}» a «{ahora}»", 1,
                     f"Se cruza con la fila nueva {causas or 'por identificar'}: definir el cierre del estado anterior"))
_c3 = {(col, v): n3 for hoja, col, v, n3, nn in controles_matriz if hoja == "03_Base_Calculada"}
revision.append(("Pendientes heredados de la v3 que siguen marcados",
                 _c3.get(("control_registro", "Falta inicio estado"), 0) + _c3.get(("control_registro", "Intervalos solapados"), 0)
                 + _c3.get(("control_contraprestacion", "Completar tres valores numéricos"), 0),
                 f"v4, hoja 03_Base_Calculada, filas de la v3: {_c3.get(('control_registro', 'Falta inicio estado'), 0)} sin inicio "
                 f"efectivo, {_c3.get(('control_registro', 'Intervalos solapados'), 0)} con solapamiento (4 de la v3 + las que "
                 f"cambiaron arriba) y {_c3.get(('control_contraprestacion', 'Completar tres valores numéricos'), 0)} con "
                 "componentes económicos incompletos"))

# ================= libro =================
wb = openpyxl.Workbook()
B = Font(bold=True)
TIT = Font(bold=True, size=14)
SEC = Font(bold=True, size=12, color="FFFFFF")
F_SEC = PatternFill("solid", fgColor="005A70")
F_ENC = PatternFill("solid", fgColor="D9E1F2")
F_TOT = PatternFill("solid", fgColor="EEF3F8")
W = Alignment(wrap_text=True, vertical="top")
LINEA = Border(bottom=Side(style="thin", color="D9E2EC"))


def enc(ws, f, vals):
    for j, v in enumerate(vals, 1):
        c = ws.cell(f, j, v)
        c.font, c.fill, c.alignment = B, F_ENC, W


def fila(ws, f, vals, negrita=False, fondo=None):
    for j, v in enumerate(vals, 1):
        c = ws.cell(f, j, v)
        c.alignment, c.border = W, LINEA
        if negrita:
            c.font = B
        if fondo:
            c.fill = fondo


def seccion(ws, f, texto, ancho):
    ws.cell(f, 1, texto).font = SEC
    for j in range(1, ancho + 1):
        ws.cell(f, j).fill = F_SEC


# --- Hoja 1: resumen del procesamiento ---
tot = collections.Counter()
for d in tabla_ext.values():
    tot.update({k: d[k] for k in COLS + ("f01", "f02")})
    tot["docs"] += sum(d[k] for k in COLS)
cn03 = {(col, v): nn for hoja, col, v, n3, nn in controles_matriz if hoja == "03_Base_Calculada"}
alertas_nuevas = sum(nn for hoja, col, v, n3, nn in controles_matriz
                     if hoja == "03_Base_Calculada" and SIGNIFICADO.get(v, ("", "Revisión documental"))[1] == "Revisión documental")
ws = wb.active
ws.title = "1_Resumen_procesamiento"
ws.column_dimensions["A"].width = 62
ws.column_dimensions["B"].width = 12
ws.column_dimensions["C"].width = 30
ws.cell(1, 1, "Resumen del procesamiento · ED08 · carpetas 07_2019_Subasta_IMT y 06_2014_2018_Otros").font = TIT
ws.cell(2, 1, "Base: MatrizCampos_ED08_v3.xlsx (19/11/2026). Matriz consolidada: MatrizCampos_ED08_v4.xlsx. Corte: 20/11/2026.")
enc(ws, 4, ["Concepto", "Cantidad", "Detalle en la hoja"])
resumen_filas = [
    ("Documentos de las dos carpetas", tot["docs"], "2_Extraccion_realizada"),
    ("Documentos escritos como filas nuevas", tot["escrito"], "2_Extraccion_realizada"),
    ("Documentos ya registrados en la v3 (no se sobrescriben)", tot["v3"], "2_Extraccion_realizada"),
    ("Copias del mismo acto descartadas", tot["copia"], "2_Extraccion_realizada"),
    ("Actos generales de subasta (hoja 04)", tot["general"], "2_Extraccion_realizada"),
    ("Documentos bloqueados", tot["bloq"], "5_Bloqueados_pendientes"),
    ("Filas nuevas en 01_Ingreso", tot["f01"], "2_Extraccion_realizada"),
    ("Filas nuevas en 02_Obligaciones_Hacer", tot["f02"], "2_Extraccion_realizada"),
    ("Filas de la v3 faltantes o modificadas en la v4", sum(x[4] + x[5] for x in integridad), "2_Extraccion_realizada"),
    ("Filas nuevas con control_registro OK", cn03.get(("control_registro", "OK"), 0), "3_Controles_automaticos"),
    ("Filas nuevas de antecedente (no suman MHz)", cn03.get(("control_registro", "Antecedente sin tenencia"), 0),
     "3_Controles_automaticos"),
    ("Alertas de control en filas nuevas (hoja 03)", alertas_nuevas, "3_Controles_automaticos"),
    ("Filas de la v3 cuyo control cambió por las filas nuevas", len(v3_afectadas), "3_Controles_automaticos"),
    ("Filas nuevas con hallazgo de verificación de la extracción", con_hallazgo(n01) + con_hallazgo(n02), "4_Revision_documental"),
    ("Documentos bloqueados o pendientes de solicitar", len(bloqueados) + len(por_solicitar), "5_Bloqueados_pendientes"),
]
for i, (c, n, h) in enumerate(resumen_filas, 5):
    fila(ws, i, [c, n, h])

# --- Hoja 2: extracción realizada ---
ws = wb.create_sheet("2_Extraccion_realizada")
for j, a in enumerate((52, 12, 40, 40, 11, 12, 11, 11, 11), 1):
    ws.column_dimensions[get_column_letter(j)].width = a
seccion(ws, 1, "Documentos procesados por carpeta", 9)
enc(ws, 2, ["Carpeta", "Documentos", "Escritos (filas nuevas)", "Ya en la v3", "Copias descartadas",
            "Actos generales (04)", "Bloqueados", "Filas 01 nuevas", "Filas 02 nuevas"])
f = 3
for c, d in tabla_ext.items():
    fila(ws, f, [c, sum(d[k] for k in COLS)] + [d[k] for k in COLS] + [d["f01"], d["f02"]])
    f += 1
fila(ws, f, ["TOTAL", tot["docs"]] + [tot[k] for k in COLS] + [tot["f01"], tot["f02"]], negrita=True, fondo=F_TOT)
f += 2
seccion(ws, f, "Matriz consolidada", 9)
f += 1
enc(ws, f, ["Hoja de la matriz", "Filas v3", "Filas v4", "Filas nuevas", "v3 faltantes", "v3 modificadas"])
f += 1
for hoja, a, b, n, falt, mod in integridad:
    fila(ws, f, [hoja, a, b, n, falt, mod])
    f += 1
ws.cell(f, 1, f"Las filas nuevas van a continuación de las de la v3 (01_Ingreso filas {rango('01_Ingreso')}; "
              f"02_Obligaciones_Hacer filas {rango('02_Obligaciones_Hacer')}) y quedan con estado_revision «En revisión».")
f += 2
seccion(ws, f, "Reglas de la revisión de la v3 aplicadas durante la extracción", 9)
f += 1
enc(ws, f, ["Regla", "Casos", "Cómo se aplica", "Qué se contó"])
f += 1
for regla, como, casos, que in reglas:
    fila(ws, f, [regla, casos if casos is not None else "—", como, que])
    f += 1

# --- Hoja 3: controles automáticos de la matriz ---
ws = wb.create_sheet("3_Controles_automaticos")
for j, a in enumerate((24, 26, 36, 11, 11, 11, 58, 20), 1):
    ws.column_dimensions[get_column_letter(j)].width = a
ws.cell(1, 1, "Resultado de las fórmulas de control de la matriz v4 (recalculada en Excel), separando filas de la v3 y filas nuevas.")
enc(ws, 3, ["Hoja", "Control", "Resultado", "Filas v3", "Filas nuevas", "Total", "Qué significa", "Tratamiento"])
f = 4
OK_POR_CONTROL = {
    "control_registro": "Estado de espectro completo y sin conflictos",
    "control_contraprestacion": "Total = pecuniaria + obligaciones de hacer, una vez por acto",
    "control_obligacion": "Clave, acto existente, tipo, objeto, descripción, soporte, cantidad/unidad y valor válidos",
    "control_acto_general": "Acto general de subasta completo",
}
for hoja, col, v, n3, nn in controles_matriz:
    sig, trat = SIGNIFICADO.get(v, ("", "Revisión documental" if v != "OK" else "Sin acción"))
    if v == "OK":
        sig = OK_POR_CONTROL.get(col, sig)
    fila(ws, f, [hoja, col, v, n3, nn, n3 + nn, sig, trat])
    f += 1
f += 1
seccion(ws, f, "Filas de la v3 cuyo control cambió por las filas nuevas", 8)
f += 1
enc(ws, f, ["Fila v3", "Acto", "Control en la v3", "", "", "", "Control en la v4 / fila nueva con la que se cruza", ""])
f += 1
for reg, acto, antes, ahora, causas in v3_afectadas:
    fila(ws, f, [reg, acto, antes, "", "", "", f"{ahora}: se cruza con {causas or 'por identificar'}", ""])
    f += 1
f += 1
seccion(ws, f, "Controles de otras hojas", 8)
f += 1
enc(ws, f, ["Hoja", "Control", "Comparación con la v3", "", "", "", "Resultados en la v4", ""])
f += 1
for hoja, col, comp, res in otros_controles:
    fila(ws, f, [hoja, col, comp, "", "", "", res, ""])
    f += 1
ws.freeze_panes = "A4"

# --- Hoja 4: revisión documental ---
ws = wb.create_sheet("4_Revision_documental")
for j, a in enumerate((70, 9, 90), 1):
    ws.column_dimensions[get_column_letter(j)].width = a
enc(ws, 1, ["Pendiente de decisión contra la fuente", "Casos", "Dónde verificarlo"])
for i, (tema, casos, donde) in enumerate(revision, 2):
    fila(ws, i, [tema, casos, donde])
ws.freeze_panes = "A2"

# --- Hoja 5: documentos bloqueados o pendientes ---
ws = wb.create_sheet("5_Bloqueados_pendientes")
encab = ["N°", "Documento", "Carpeta o referencia", "Tipo", "Extracción realizada", "Control automático",
         "Revisión documental", "Estado"]
enc(ws, 1, encab)
datos = []
for b in bloqueados:
    razon = b["razon"]
    if "vacío" in razon:
        tipo, control = "PDF vacío", "Archivo de 0 bytes en la fuente"
    elif "dañado" in razon:
        tipo = "PDF dañado"
        m = re.search(r"Pesa exactamente (\d+ MiB)", razon)
        control = f"Sin páginas legibles; pesa exactamente {m.group(1)} (descarga cortada)" if m else "Sin páginas legibles"
    else:
        tipo = "Escaneo ilegible"
        m = re.search(r"solo (\d+%)", razon)
        control = f"OCR: {m.group(1)} de palabras reconocibles (umbral 50 %)" if m else razon
    accion = ("Solicitar el documento de nuevo" if tipo != "Escaneo ilegible"
              else f"Mejor escaneo o captura manual desde {ruta_lote(b.get('ruta_revision_manual') or b['carpeta'])}")
    datos.append([nfc(b["archivo"]), carpeta_corta(b["carpeta"]), "Bloqueado: " + tipo,
                  "No (no se envió a la IA)", control, accion, b.get("resultado_revision") or "Pendiente"])
for ida, x in sorted(por_solicitar.items()):
    datos.append([f"Resolución {int(x['num']):04d} de {x['anio']}", "Citada por " + ", ".join(sorted(x["por"])),
                  "Pendiente: citado y no disponible", "No (no está en las carpetas)",
                  f"Detectado como acto relacionado ({x['rel']}) sin registro en la matriz",
                  "Solicitar el documento", "Pendiente"])
for i, d in enumerate(datos, 1):
    fila(ws, i + 1, [i] + d)
for j, a in enumerate((5, 40, 40, 30, 22, 46, 46, 11), 1):
    ws.column_dimensions[get_column_letter(j)].width = a
ws.freeze_panes = "A2"
ws.auto_filter.ref = f"A1:{get_column_letter(len(encab))}{len(datos) + 1}"

wb.save(SALIDA)
print("guardado", SALIDA)
print("documentos", tot["docs"], {k: tot[k] for k in COLS}, "filas", tot["f01"], tot["f02"])
print("bloqueados", len(bloqueados), "por solicitar", len(por_solicitar))
for c in controles_matriz:
    print(f"  {c[0][:3]} {c[1]:26} {str(c[2])[:38]:38} v3={c[3]:4} nuevas={c[4]:4}")
print("v3 afectadas", v3_afectadas)
for r in revision:
    print(f"  {r[1]:>4}  {r[0]}")
