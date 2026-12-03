"""Inserta en el mockup HTML los datos de las páginas de espectro y de calidad (v5).

Lee la hoja 03 calculada (la matriz que se indique; por defecto la v4 revisada, que Excel ya calculó),
las hojas 09 y 12 y el resumen v5. Reemplaza el bloque entre /*D5-INICIO*/ y /*D5-FIN*/ del mockup.
Uso: python datos_mockup.py <mockup.html> <matriz.xlsx> <resumen_v5.xlsx>
"""
import collections, datetime as dt, json, re, sys, warnings
import openpyxl

warnings.simplefilter("ignore")
mockup, matriz, resumen = sys.argv[1:4]
HOY = dt.date.today()
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def D(v):
    return v.date() if isinstance(v, dt.datetime) else v


def banda(b):
    b = (b or "").strip()
    return "AWS" if b.startswith("AWS") else b


wb = openpyxl.load_workbook(matriz, read_only=True, data_only=True)
r = list(wb["03_Base_Calculada"].iter_rows(values_only=True)); h = r[0]
B = [dict(zip(h, x)) for x in r[1:] if x[0]]
for x in B:
    x["operador"] = (x["operador"] or "").upper().strip() or None
    x["banda"] = banda(x["banda"])


def vig(x, d):
    return (x["tratamiento_permiso"] == "Estado" and D(x["inicio_estado"]) and D(x["inicio_estado"]) <= d
            and (not x["fin_efectivo_exclusivo"] or D(x["fin_efectivo_exclusivo"]) > d))


def bloques(rows):
    g = {}
    for x in rows:
        k = (x["operador"], x["banda"], x["inferior_1_mhz"], x["superior_1_mhz"], x["inferior_2_mhz"])
        g[k] = max(g.get(k, 0), x["mhz_segmento"] or 0)
    return g


def num(n):
    return "" if n is None else f"{n:g}".replace(".", ",")


def frec(x):
    if x["inferior_1_mhz"] is None:
        return ""
    t = f"{num(x['inferior_1_mhz'])}–{num(x['superior_1_mhz'])}"
    return t + (f" / {num(x['inferior_2_mhz'])}–{num(x['superior_2_mhz'])}" if x["inferior_2_mhz"] is not None else "")


def acto(x):
    f = D(x["fecha_acto"])
    return f"Res. {x['numero_acto'] or 's/n'}" + (f"/{f.year}" if f else "")


def fecha(v):
    v = D(v)
    return v.strftime("%d/%m/%Y") if v and v.year < 9999 else ""


V = [x for x in B if vig(x, HOY)]
G = bloques(V)
plan_rows = list(wb["12_Espectro_Disponible"].iter_rows(values_only=True))
P = [dict(zip(plan_rows[0], x)) for x in plan_rows[1:] if x[9] and str(x[9]).startswith("PLAN-")]
canal = collections.Counter()
for x in P:
    if (x["condicion_uso"] == "Habilitado IMT" and x["inicio_aplicacion"] and D(x["inicio_aplicacion"]) <= HOY
            and (not x["fin_aplicacion_exclusivo"] or D(x["fin_aplicacion_exclusivo"]) > HOY)):
        canal[banda(x["banda"])] += x["mhz_segmento"] or 0
ORDEN = ["700 MHz", "850 MHz", "AWS", "1900 MHz", "2500 MHz", "3500 MHz"]
reg_banda = collections.Counter(); reg_op = collections.Counter(); banda_op = collections.defaultdict(collections.Counter)
for (op, b, *_), v in G.items():
    reg_banda[b] += v; reg_op[op] += v; banda_op[b][op] += v
prox = sorted((D(x["fin_permiso"]), x["operador"], x["banda"]) for x in V if x["fin_permiso"] and D(x["fin_permiso"]) > HOY)
E = [x for x in B if x["tratamiento_permiso"] == "Estado"]
estados = [["Vigente al corte", sum(1 for x in E if vig(x, HOY))],
           ["Aún no inicia", sum(1 for x in E if D(x["inicio_estado"]) and D(x["inicio_estado"]) > HOY)],
           ["Terminado o reemplazado", sum(1 for x in E if D(x["inicio_estado"]) and D(x["inicio_estado"]) <= HOY
                                           and x["fin_efectivo_exclusivo"] and D(x["fin_efectivo_exclusivo"]) <= HOY)],
           ["Vigencia por verificar (sin inicio)", sum(1 for x in E if not x["inicio_estado"])]]
sin = [x for x in E if not x["inicio_estado"]]

# topes: regla más reciente a la fecha
reg = [dict(zip(list(wb["09_Reglas_Topes"].iter_rows(values_only=True))[0], x))
       for x in list(wb["09_Reglas_Topes"].iter_rows(values_only=True))[1:] if x[0] and str(x[0]).startswith("TOPE")]
for x in reg:
    x["vig"] = D(x["inicio_aplicacion"]) or D(x["fecha_acto"])
    c = str(x["categoria_historica"]).strip()
    x["ranura"] = int(c[0]) if c[:1] in "123" else 0
fv = max(x["vig"] for x in reg if x["vig"] <= HOY)
aplicables = {x["ranura"]: x for x in reg if x["vig"] == fv and x["ranura"]}
topes = []
for k in (1, 2, 3):
    rg = aplicables.get(k)
    if not rg:
        continue
    c = collections.Counter()
    for (op, b, i1, *_), v in G.items():
        if i1 is not None and rg["frecuencia_min_MHz"] <= i1 < rg["frecuencia_max_MHz"]:
            c[op] += v
    topes.append({"k": k, "cat": rg["categoria_historica"], "tope": rg["tope_MHz"], "lo": rg["frecuencia_min_MHz"],
                  "hi": rg["frecuencia_max_MHz"], "acto": rg["acto_fuente"],
                  "ops": sorted(([o, c.get(o, 0)] for o in reg_op), key=lambda t: -t[1])})

evol_anios = list(range(2009, HOY.year + 1))
evol = {}
for a in evol_anios:
    d = HOY if a == HOY.year else dt.date(a, 12, 31)
    for (op, *_), v in bloques([x for x in B if vig(x, d)]).items():
        evol.setdefault(op, {})[a] = evol.setdefault(op, {}).get(a, 0) + v

# resumen v5
rv = openpyxl.load_workbook(resumen, read_only=True, data_only=True)
ind = {f[0]: f[1] for f in list(rv["7_Indicadores"].iter_rows(values_only=True))[1:] if f[0]}
filas_contraste = []
for f in list(rv["3_Contraste_revision"].iter_rows(values_only=True))[4:]:
    if not f[0] or f[0] == "TOTAL":
        break
    filas_contraste.append([f[0], f[2] / f[1] if f[1] else 0, f[3] / f[1] if f[1] else 0])
ext = collections.Counter()
for f in list(rv["5_Extraccion_05"].iter_rows(values_only=True))[3:]:
    if not f[0]:
        continue
    r_ = str(f[8] or "")
    ext["Escrito en la v5" if r_.startswith("Escrito") else "Resolución general (hoja 04)" if r_.startswith("Resolución general")
        else "Pendiente (Gemini)" if r_.startswith("Pendiente") else "Bloqueado" if r_.startswith("Bloqueado") else "Extraído"] += 1
bloq = collections.Counter()
for f in list(rv["6_Bloqueados_pendientes"].iter_rows(values_only=True))[3:]:
    if f[0]:
        r_ = str(f[2] or "")
        bloq["Escaneo ilegible" if r_.startswith("Escaneo") else "Resolución general (hoja 04)" if r_.startswith("Resolución general")
             else "Pendiente (Gemini)" if r_.startswith("Pendiente") else "PDF dañado o vacío"] += 1
reglas = [[f[0], f[2]] for f in list(rv["2_Reglas_incorporadas"].iter_rows(values_only=True))[3:] if f[0]]

D5 = {
    "corte": HOY.strftime("%d/%m/%Y"),
    "mhz": sum(G.values()), "bloques": len(G), "validados": sum(bloques([x for x in V if x["estado_revision"] == "Validado"]).values()),
    "bloques_validados": len(bloques([x for x in V if x["estado_revision"] == "Validado"])),
    "canal": sum(canal.values()), "por_verificar": len(bloques(sin)),
    "prox": [f"{prox[0][0].day} {MESES[prox[0][0].month - 1]} {prox[0][0].year}", f"{prox[0][1]} · {prox[0][2]}"] if prox else ["—", ""],
    "bandas": [[b, reg_banda.get(b, 0), canal.get(b, 0)] for b in ORDEN if reg_banda.get(b) or canal.get(b)],
    "por_op": sorted(([o, v] for o, v in reg_op.items()), key=lambda t: -t[1]),
    "banda_op": [{"k": b, "v": dict(banda_op[b])} for b in ORDEN if banda_op.get(b)],
    "estados": estados,
    "tabla_bloques": [[x["banda"], x["operador"], frec(x), x["mhz_segmento"], x["ambito_geografico"] or "—", x["id_permiso"],
                       acto(x), fecha(x["inicio_estado"]), fecha(x["fin_efectivo_exclusivo"]), x["pagina_soporte"] or ""]
                      for x in sorted(V, key=lambda x: (ORDEN.index(x["banda"]) if x["banda"] in ORDEN else 99, x["inferior_1_mhz"] or 0))],
    "sin_fecha": [[x["banda"], x["operador"], frec(x), acto(x), x["mhz_segmento"]] for x in sorted(sin, key=lambda x: (x["banda"] or "", x["operador"] or ""))],
    "bloq_banda": [[b, sum(1 for k in G if k[1] == b)] for b in ORDEN if any(k[1] == b for k in G)],
    "regla": ", ".join(sorted({x["acto_fuente"] for x in reg if x["vig"] == fv})), "topes": topes,
    "evol_anios": evol_anios, "evol": evol,
    "permisos": len({x["id_permiso"] for x in B if x["id_permiso"]}), "actos": len({x["id_acto"] for x in B}),
    "periodo": f"Del {min(D(x['fecha_acto']) for x in B if x['fecha_acto']):%d/%m/%Y} al {max(D(x['fecha_acto']) for x in B if x['fecha_acto']):%d/%m/%Y}",
    "n_estados": len(E), "n_ante": sum(1 for x in B if x["tratamiento_permiso"] in ("Antecedente", "Cierre")),
    "historial": [[fecha(x["fecha_acto"]), acto(x), x["accion_acto"], x["aspecto_afectado"], x["id_permiso"], x["operador"],
                   x["banda"], frec(x), fecha(x["inicio_estado"]), fecha(x["fin_efectivo_exclusivo"]), x["tratamiento_permiso"]]
                  for x in sorted(B, key=lambda x: (D(x["fecha_acto"]) or dt.date.min, x["id_registro"]))],
    "ind": ind, "contraste": filas_contraste, "ext": sorted(ext.items(), key=lambda t: -t[1]),
    "bloq": sorted(bloq.items(), key=lambda t: -t[1]), "reglas": reglas,
    "control": collections.Counter(x["control_registro"] for x in B).most_common(),
    "vigente": collections.Counter(x["vigente_consulta"] for x in B).most_common(),
}
s = open(mockup, encoding="utf-8").read()
bloque = "/*D5-INICIO*/const D5 = " + json.dumps(D5, ensure_ascii=False, default=str) + ";/*D5-FIN*/"
if "/*D5-INICIO*/" in s:
    s = re.sub(r"/\*D5-INICIO\*/.*?/\*D5-FIN\*/", lambda m: bloque, s, flags=re.S)
else:
    s = s.replace("const D = ", bloque + "\nconst D = ", 1)
open(mockup, "w", encoding="utf-8").write(s)
print("ok", D5["mhz"], "MHz;", D5["bloques"], "bloques; corte", D5["corte"])
