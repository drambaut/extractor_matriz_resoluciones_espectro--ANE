"""Arma Resumen_procesamiento_ED08_v5.xlsx para la entrega a Oscar (respuesta a su correo del 23/11/2026).

Hojas:
1. Resumen: qué se entrega y cifras clave.
2. Reglas_incorporadas: cada solicitud del correo, cómo quedó en el extractor y cuántos casos tocó.
3. Contraste_revision: la regeneración de los actos que Oscar corrigió, campo por campo (antes / ahora).
4. Cambios_filas_regeneradas: lo que cambió en las filas de la herramienta que Oscar no había tocado.
5. Extraccion_05: documentos de la carpeta 05_2013_Subasta_4G y su resultado.
6. Bloqueados_pendientes: documentos que no se procesaron y por qué.

Lee la base (v4 revisada), la v5 y los registros de salidas/. No modifica las matrices.
Uso: .venv/bin/python scripts/armar_resumen_v5.py   (antes: scripts/probar_revision_oscar.py)
"""
from __future__ import annotations

import collections
import csv
import datetime
import json
import re
import sys
import unicodedata
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
from src.config import MATRIZ_COPIA_PATH, MATRIZ_PATH  # noqa: E402
from src.matriz import actos_protegidos  # noqa: E402

P = RAIZ.parent
LOGS = RAIZ / "salidas/logs"
SALIDA = P / "Resumen_procesamiento_ED08_v5.xlsx"
LOTE = ("05_2013_Subasta_4G", "06_2014_2018_Otros", "07_2019_Subasta_IMT")
HUELLA_ACTUAL = None  # se calcula abajo


def nfc(s):
    return unicodedata.normalize("NFC", str(s or ""))


def leer_csv(nombre):
    ruta = LOGS / nombre
    if not ruta.exists():
        return []
    with ruta.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f, delimiter=";"))


def filas(ruta, hoja):
    wb = openpyxl.load_workbook(ruta, read_only=True, data_only=True)
    rows = list(wb[hoja].iter_rows(values_only=True))
    wb.close()
    return [c for c in rows[0]], {r[0]: dict(zip(rows[0], r)) for r in rows[1:] if r[0]}


def n(v):
    if isinstance(v, datetime.datetime):
        v = v.date()
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return None if v in (None, "") else str(v).strip()


protegidos = actos_protegidos()
h01, base01 = filas(MATRIZ_PATH, "01_Ingreso")
_, v501 = filas(MATRIZ_COPIA_PATH, "01_Ingreso")
_, base02 = filas(MATRIZ_PATH, "02_Obligaciones_Hacer")
h02, v502 = filas(MATRIZ_COPIA_PATH, "02_Obligaciones_Hacer")

# ---------------- integridad y cambios ----------------
integridad = []
for hoja, b, v in (("01_Ingreso", base01, v501), ("02_Obligaciones_Hacer", base02, v502)):
    prot_alteradas = sum(1 for k, r in b.items() if r["id_acto"] in protegidos
                         and (k not in v or any(n(r[c]) != n(v[k].get(c)) for c in r if c)))
    faltan = sorted({r["id_acto"] for r in b.values()} - {r["id_acto"] for r in v.values()})
    nuevas = [k for k in v if k not in b]
    integridad.append((hoja, len(b), len(v), len(nuevas), prot_alteradas, len(faltan)))

revision = leer_csv("revision.csv")
regla_de = {(r["ambito"], r["campo"]): r["detalle"].replace("Calculado: ", "") for r in revision
            if r["detalle"].startswith("Calculado:")}
cambios = []
for k, r in v501.items():
    if r["id_acto"] in protegidos or k not in base01:
        continue
    for c in h01:
        if c and c != "observaciones" and n(base01[k].get(c)) != n(r.get(c)):
            cambios.append((k, r["id_acto"], c, n(base01[k].get(c)), n(r.get(c)), regla_de.get((k, c), "")))
nuevas01 = [r for k, r in v501.items() if k not in base01]
nuevas02 = [r for k, r in v502.items() if k not in base02]

# ---------------- reglas incorporadas ----------------
def casos(patron):
    return sum(1 for r in revision if re.search(patron, r["detalle"]))


reglas = [
    ("Reconstruir las relaciones entre actos y permisos sin asociarlos solo por expediente",
     "I.34: el permiso se identifica por la autorización de origen (PER-11083-2010-02573, PER-11083-2011-02261) "
     "siguiendo la cadena de actos relacionados hasta el otorgamiento. Si un expediente tiene varias autorizaciones "
     "sin esquema definido, se avisa.", casos(r"Autorización de origen|I\.34")),
    ("Prórrogas que remiten al acto original",
     "I.38: si la prórroga no repite los rangos, hereda los bloques del acto que prorroga; si trae un par FDD "
     "incompleto, lo completa; si trae un rango mezclado (0691/2011), queda como antecedente sin MHz.",
     casos(r"remisión|I\.38")),
    ("Distinguir expedición, ejecutoria y período expresamente señalado",
     "I.36: en prórrogas cortas de permisos temporales, inicio_permiso = inicio de la autorización original y el "
     "período va en inicio_estado / fin_permiso (también si está escrito: 'entre el … y el …', 'hasta el …'). Las "
     "renovaciones por un plazo nuevo conservan la convención de la v3.", casos(r"I\.36")),
    ("Verificar a qué acto pertenece cada constancia",
     "I.37: se leen las constancias de firmeza de cada PDF; la de otro acto no se usa como ejecutoria propia y se "
     "asigna al acto que nombra (00329/2013 desde el PDF de 01204/2012).", casos(r"[Cc]onstancia")),
    ("Considerar el ámbito territorial al detectar solapamientos y sumar espectro",
     "I.35: nuevos campos ambito_geografico, territorios_incluidos y territorios_excluidos (de la IA en documentos "
     "nuevos, o leídos del texto: 'departamento de …', 'resto del país', 'a nivel nacional excepto …'). Los "
     "solapamientos entre territorios disjuntos ya no se avisan. Sin fórmula reconocible, queda en blanco "
     "(pendiente, no Nacional).", casos(r"Ámbito leído|Resto del país")),
    ("Evitar duplicar valores económicos entre segmentos",
     "Valores una sola vez por acto (primera fila); en filas heredadas por remisión no se repiten. Si total = "
     "pecuniaria, obligaciones_hacer_cop = 0 (aritmética, no inferencia).", casos(r"Total = pecuniaria")),
    ("Registros con verificaciones pendientes no se marcan como validados",
     "Todas las filas de la herramienta quedan 'En revisión'; ninguna regla cambia estado_revision.",
     sum(1 for r in list(nuevas01) if r.get("estado_revision") == "En revisión")),
    ("Leer y generar el archivo identificando las columnas por sus encabezados",
     "El extractor ubica cada columna por su nombre (AI–AK territoriales, observaciones en AL).", None),
    ("Fin de estado: fin inclusivo y cierre al inicio del sucesor",
     "Un estado sin sucesor cuyo permiso tiene fin expreso ya cumplido se cierra el día siguiente; si el fin depende "
     "de otra condición ('lo que ocurra primero'), queda abierto. Los permisos temporales en meses calculan su fin "
     "(02573/2010: 4 meses desde la firmeza).", casos(r"Fin inclusivo")),
    ("Ámbito por remisión (ajuste del 23/11 en la noche)",
     "I.35b: si el acto excluye 'los municipios de X y Y señalados en el artículo 1' sin repetirlos (1204/2012, "
     "1939/2012), la lista se toma del acto al que remite (2261/2011), sin los departamentos que ya no cita. Los "
     "nombres de municipios se escriben con tilde y sin letras sueltas del OCR.", casos(r"remisión al artículo 1")),
    ("Fin incierto: 'lo que ocurra primero'",
     "I.41: si el permiso vence en una fecha o antes por otra condición y el acto siguiente empieza después del día "
     "siguiente a esa fecha, fin_estado_exclusivo queda en blanco con nota (00329/2013). Un acto en otro territorio "
     "no cierra el estado anterior.", casos(r"fin_estado_exclusivo en blanco")),
    ("Varios valores por artículo sin total consolidado",
     "I.39: se suman una vez por acto en la primera fila, marcados para revisar. Si el acto se contradice entre "
     "letras y números, se toma el valor en letras y se anota (02912/2012: 139.273.520 en letras, 139.275.520 en "
     "números).", casos(r"I\.39")),
    ("Un acto con dos efectos: prórroga y adición en otro territorio",
     "I.40: 'adicionar al permiso … el uso del mismo en la ciudad de X, por el período …' crea una segunda fila "
     "del mismo bloque con su territorio y su período, sin repetir el valor económico (02912/2012, Bogotá).",
     casos(r"I\.40")),
    ("No sobrescribir las correcciones de la revisión",
     "Base = v4 revisada. Protegidos: los actos de la v3, los que Oscar corrigió y toda fila sin marca automática. "
     "Las filas de la herramienta que nadie tocó se regeneran con las reglas nuevas.",
     sum(x[4] for x in integridad)),
]

# ---------------- contraste ----------------
contraste = leer_csv("contraste_revision_oscar.csv")
por_campo = collections.OrderedDict()
for r in contraste:
    d = por_campo.setdefault(r["campo"], collections.Counter())
    d["total"] += 1
    d["antes"] += r["igual_v4_entregada"] == "Sí"
    d["ahora"] += r["igual_extractor_actual"] == "Sí"
tot_c = collections.Counter()
for d in por_campo.values():
    tot_c.update(d)


def causa(r):
    if r["valor_extractor_actual"] == "(sin fila)":
        return "Fila que la IA no separó (adición territorial de Bogotá en 02912/2012): requiere releer el acto con las reglas nuevas"
    if r["campo"].startswith("territorio") or r["campo"] == "ambito_geografico":
        if r["valor_extractor_actual"] and r["valor_oscar"] and unicodedata.normalize("NFKD", r["valor_extractor_actual"]).encode("ascii", "ignore").lower().replace(b" ", b"") == unicodedata.normalize("NFKD", r["valor_oscar"]).encode("ascii", "ignore").lower().replace(b" ", b""):
            return "Diferencia de tildes por el OCR"
        return "Lista territorial en el artículo 1 (escaneo): pendiente; la IA la llenará al releer el acto"
    if r["campo"].startswith("contraprestacion") or r["campo"] == "obligaciones_hacer_cop":
        return "Montos que el OCR no recupera (02912/2012): requiere releer el acto"
    if r["campo"] == "fin_estado_exclusivo":
        return "Cerrado por la prórroga siguiente cargada (05291/2013); la revisión lo deja abierto"
    return "Revisar"


pendientes_c = [r for r in contraste if r["igual_extractor_actual"] == "No"]

# ---------------- carpeta 05 y bloqueados ----------------
resumen = leer_csv("resumen.csv")
bloqueados = [b for b in leer_csv("bloqueados.csv") if nfc(b.get("carpeta")).replace("../Datos/", "").startswith(LOTE)]
datos05 = sorted(p for p in (P / "Datos/05_2013_Subasta_4G").rglob("*") if p.suffix.lower() == ".pdf")
por_archivo = {nfc(r["archivo"]): r for r in resumen}
cache = {}
for f in (RAIZ / "salidas/json").glob("*.json"):
    try:
        d = json.loads(f.read_text())
    except Exception:
        continue
    k = nfc(d.get("nombre_archivo") or Path(d.get("archivo", "")).name)
    if k not in cache or d.get("procesado", "") > cache[k].get("procesado", ""):
        cache[k] = d
hoy = datetime.date.today().isoformat()
llamadas_hoy = sum(1 for d in cache.values() if str(d.get("procesado", "")).startswith(hoy))
filas05 = []
for p in datos05:
    r = por_archivo.get(nfc(p.name), {})
    general = "RESOLUCI" in p.parent.name.upper() and "GENERAL" in p.parent.name.upper()
    if general:
        estado = "Resolución general de subasta: destino 04_Actos_Subastas (captura documental); no se envió a la IA"
    elif r.get("bloqueado"):
        estado = "Bloqueado: " + r["bloqueado"]
    elif str(r.get("escritura_matriz", "")).startswith("escrito"):
        estado = "Escrito en la v5"
    elif nfc(p.name) in cache:
        estado = (r.get("escritura_matriz") or "Extraído") or "Extraído"
    else:
        estado = "Pendiente: Gemini saturado o sin cuota; se procesa en la siguiente corrida"
    filas05.append((p.parent.name, p.name, r.get("id_acto"), r.get("accion_acto"), r.get("filas_01"), r.get("filas_02"),
                    r.get("campos_revisar"), r.get("modelo"), estado))

# ================= libro =================
wb = openpyxl.Workbook()
B, TIT = Font(bold=True), Font(bold=True, size=14)
SEC = Font(bold=True, size=12, color="FFFFFF")
F_SEC, F_ENC, F_TOT = PatternFill("solid", fgColor="005A70"), PatternFill("solid", fgColor="D9E1F2"), PatternFill("solid", fgColor="EEF3F8")
W = Alignment(wrap_text=True, vertical="top")
LINEA = Border(bottom=Side(style="thin", color="D9E2EC"))


def anchos(ws, valores):
    for j, a in enumerate(valores, 1):
        ws.column_dimensions[get_column_letter(j)].width = a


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


# 1. Resumen
ws = wb.active
ws.title = "1_Resumen"
anchos(ws, (70, 14, 34))
ws.cell(1, 1, "Resumen · ED08 · reglas de la revisión del 23/11/2026 y extracción de la carpeta 05").font = TIT
ws.cell(2, 1, f"Base: {MATRIZ_PATH.name} (revisión de Oscar). Matriz consolidada: {MATRIZ_COPIA_PATH.name}. "
              f"Corte: {datetime.date.today():%d/%m/%Y}.")
enc(ws, 4, ["Concepto", "Cantidad", "Detalle en la hoja"])
docs05_ok = sum(1 for x in filas05 if x[8].startswith(("Escrito", "Extraído")) or "ya está" in x[8])
items = [
    ("Campos iguales a la revisión de Oscar, v4 entregada (actos que corrigió)",
     f"{tot_c['antes']}/{tot_c['total']} ({tot_c['antes'] / max(tot_c['total'], 1):.0%})", "3_Contraste_revision"),
    ("Campos iguales a la revisión de Oscar, extractor actual (sin llamar a la IA)",
     f"{tot_c['ahora']}/{tot_c['total']} ({tot_c['ahora'] / max(tot_c['total'], 1):.0%})", "3_Contraste_revision"),
    ("Actos protegidos (v3 + corregidos por Oscar + filas manuales)", len(protegidos), "2_Reglas_incorporadas"),
    ("Filas protegidas alteradas", sum(x[4] for x in integridad), "—"),
    ("Filas de la herramienta regeneradas con cambios", len({c[0] for c in cambios}), "4_Cambios_filas_regeneradas"),
    ("Campos cambiados en esas filas", len(cambios), "4_Cambios_filas_regeneradas"),
    ("Documentos de la carpeta 05_2013_Subasta_4G", len(filas05), "5_Extraccion_05"),
    ("   extraídos", docs05_ok, "5_Extraccion_05"),
    ("   resoluciones generales (hoja 04, captura documental)", sum(1 for x in filas05 if x[8].startswith("Resolución general")), "5_Extraccion_05"),
    ("   pendientes (Gemini saturado o sin cuota)", sum(1 for x in filas05 if x[8].startswith("Pendiente")), "5_Extraccion_05"),
    ("Filas nuevas en 01_Ingreso", len(nuevas01), "5_Extraccion_05"),
    ("Filas nuevas en 02_Obligaciones_Hacer", len(nuevas02), "5_Extraccion_05"),
    ("Llamadas a Gemini usadas hoy", llamadas_hoy, "Las carpetas 06 y 07 se regeneraron sin llamadas"),
    ("Documentos bloqueados en las carpetas 05, 06 y 07", len(bloqueados), "6_Bloqueados_pendientes"),
]
for i, (c, v, h) in enumerate(items, 5):
    fila(ws, i, [c, v, h])
f = 6 + len(items)
seccion(ws, f, "Matriz consolidada", 3)
enc(ws, f + 1, ["Hoja", "Filas base / v5 / nuevas", "Protegidas alteradas / actos faltantes"])
for k, (hoja, a, b, nn, alt, falt) in enumerate(integridad, f + 2):
    fila(ws, k, [hoja, f"{a} / {b} / {nn}", f"{alt} / {falt}"])

# 2. Reglas
ws = wb.create_sheet("2_Reglas_incorporadas")
anchos(ws, (48, 90, 10))
ws.cell(1, 1, "Solicitudes del correo del 23/11/2026 y cómo quedaron en el extractor (convenciones, sección I)").font = TIT
enc(ws, 3, ["Solicitud", "Cómo se aplica", "Casos"])
for i, (a, b, c) in enumerate(reglas, 4):
    fila(ws, i, [a, b, c if c is not None else "—"])

# 3. Contraste
ws = wb.create_sheet("3_Contraste_revision")
anchos(ws, (28, 12, 18, 18, 22, 22, 60))
ws.cell(1, 1, "Actos corregidos por Oscar (expediente 11083) regenerados con las reglas actuales, sin llamar a la IA").font = TIT
ws.cell(2, 1, "La 02261/2011 se toma de la base (carpeta 04, sin procesar). Detalle completo: extractor/salidas/logs/contraste_revision_oscar.csv")
enc(ws, 4, ["Campo", "Comparaciones", "Iguales v4 entregada", "Iguales extractor actual"])
f = 5
for c, d in por_campo.items():
    fila(ws, f, [c, d["total"], d["antes"], d["ahora"]])
    f += 1
fila(ws, f, ["TOTAL", tot_c["total"], f"{tot_c['antes']} ({tot_c['antes'] / max(tot_c['total'], 1):.0%})",
             f"{tot_c['ahora']} ({tot_c['ahora'] / max(tot_c['total'], 1):.0%})"], negrita=True, fondo=F_TOT)
f += 2
seccion(ws, f, "Diferencias que quedan y por qué", 7)
enc(ws, f + 1, ["Acto", "Fila de Oscar", "Campo", "Valor de Oscar", "Valor del extractor", "", "Causa"])
for k, r in enumerate(pendientes_c, f + 2):
    fila(ws, k, [r["id_acto"], r["id_registro_oscar"], r["campo"], r["valor_oscar"], r["valor_extractor_actual"], "", causa(r)])

# 4. Cambios
ws = wb.create_sheet("4_Cambios_filas_regeneradas")
anchos(ws, (22, 24, 24, 26, 26, 90))
ws.cell(1, 1, "Filas de la herramienta que Oscar no había tocado, regeneradas con las reglas nuevas (sin llamar a la IA)").font = TIT
enc(ws, 3, ["id_registro", "id_acto", "Campo", "Valor en la base", "Valor en la v5", "Regla"])
for i, c in enumerate(cambios, 4):
    fila(ws, i, list(c))

# 5. Carpeta 05
ws = wb.create_sheet("5_Extraccion_05")
anchos(ws, (18, 60, 24, 16, 9, 9, 10, 18, 60))
ws.cell(1, 1, "Carpeta 05_2013_Subasta_4G").font = TIT
enc(ws, 3, ["Subcarpeta", "Archivo", "id_acto", "Acción", "Filas 01", "Filas 02", "Por revisar", "Modelo", "Resultado"])
for i, x in enumerate(filas05, 4):
    fila(ws, i, list(x))

# 6. Bloqueados y pendientes
ws = wb.create_sheet("6_Bloqueados_pendientes")
anchos(ws, (50, 60, 70, 40))
ws.cell(1, 1, "Documentos que no se procesaron (carpetas 05, 06 y 07)").font = TIT
enc(ws, 3, ["Carpeta", "Archivo", "Razón", "Ruta de revisión"])
f = 4
for b in bloqueados:
    fila(ws, f, [b.get("carpeta"), b.get("archivo"), b.get("razon"), b.get("ruta_revision_manual")])
    f += 1
for x in filas05:
    if x[8].startswith(("Pendiente", "Resolución general")):
        fila(ws, f, [f"05_2013_Subasta_4G/{x[0]}", x[1], x[8], "Hoja 04_Actos_Subastas" if "general" in x[8] else "Siguiente corrida"])
        f += 1

# 7. Indicadores numéricos (los lee el tablero de Power BI)
ws = wb.create_sheet("7_Indicadores")
anchos(ws, (40, 14))
enc(ws, 1, ["indicador", "valor"])
indicadores = [
    ("contraste_campos", tot_c["total"]), ("contraste_iguales_antes", tot_c["antes"]),
    ("contraste_iguales_ahora", tot_c["ahora"]), ("actos_protegidos", len(protegidos)),
    ("filas_protegidas_alteradas", sum(x[4] for x in integridad)),
    ("filas_regeneradas_con_cambios", len({c[0] for c in cambios})), ("campos_cambiados", len(cambios)),
    ("docs_05_total", len(filas05)), ("docs_05_extraidos", docs05_ok),
    ("docs_05_generales", sum(1 for x in filas05 if x[8].startswith("Resolución general"))),
    ("docs_05_pendientes", sum(1 for x in filas05 if x[8].startswith("Pendiente"))),
    ("filas_nuevas_01", len(nuevas01)), ("filas_nuevas_02", len(nuevas02)),
    ("bloqueados_lote", len(bloqueados)), ("llamadas_gemini_hoy", llamadas_hoy),
]
for i, (k, v) in enumerate(indicadores, 2):
    ws.cell(i, 1, k)
    ws.cell(i, 2, v)

wb.save(SALIDA)
print(f"Listo: {SALIDA}")
print(f"  contraste {tot_c['antes']}→{tot_c['ahora']} de {tot_c['total']}; cambios en filas regeneradas: {len(cambios)}; "
      f"05: {docs05_ok}/{len(filas05)} extraídos; llamadas hoy: {llamadas_hoy}")
