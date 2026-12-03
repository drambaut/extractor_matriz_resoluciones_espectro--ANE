"""Convierte la extracción verificada en filas con las columnas de la matriz.

Aplica las convenciones de prompts/convenciones_matriz.md:
- 01_Ingreso: una fila por permiso afectado × bloque vigente tras el acto; una
  sola fila sin espectro por permiso si el acto no crea un estado de espectro.
- id_acto, id_registro, id_permiso (PER-<expediente>) y una propuesta de
  id_segmento (el encadenador la reemplaza si el bloque ya existía).
- Fechas derivadas: inicio_permiso = firmeza en otorgamientos "desde la firmeza";
  inicio_estado según el efecto del acto.
- 02_Obligaciones_Hacer: una fila por obligación.
- 99_Revision: cada dato con su cita, página y verificación, más los valores
  calculados y su regla.

Los valores calculados quedan marcados como "aviso" con la regla aplicada.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from src.esquema import CAMPOS_OBLIGACION
from src.reglas_revision import (AMBITOS, adicion_territorial, constancias, fin_por_duracion, territorio_por_remision,
                                 territorio_por_texto, valores_por_articulo)
from src.matriz import id_acto_desde_texto
from src.verificador import Verificacion, a_fecha, a_numero, digitos

PREFIJOS = {"Resolución": "RES-MINTIC", "Contrato": "CONTRATO"}
# Marca en `observaciones` de las filas escritas por la herramienta: permite reemplazarlas
# al reprocesar un acto sin tocar nunca las filas hechas a mano.
MARCA_AUTOMATICA = "[Extracción automática"
CAMPOS_SEGMENTO_FILA = ["banda", "duplexacion", "inferior_1_mhz", "superior_1_mhz", "inferior_2_mhz", "superior_2_mhz"]
CAMPOS_ACTO_FILA = ["tipo_acto", "numero_acto", "fecha_acto", "accion_acto", "aspecto_afectado", "referencia_cctr"]
CAMPOS_PERMISO_FILA = ["expediente", "operador", "razon_social", "nit", "fecha_ejecutoria"]
CAMPOS_ECONOMICOS = ["contraprestacion_total_cop", "contraprestacion_pecuniaria_cop", "obligaciones_hacer_cop"]
CAMPOS_NUMERICOS = {"inferior_1_mhz", "superior_1_mhz", "inferior_2_mhz", "superior_2_mhz",
                    "cantidad_comprometida", "valor_obligacion_cop", *CAMPOS_ECONOMICOS}
CAMPOS_FECHA = {"fecha_acto", "fecha_ejecutoria", "inicio_permiso", "fin_permiso", "inicio_estado"}
CAMPOS_TEXTO = {"numero_acto", "expediente", "nit"}


@dataclass
class Fila:
    valores: dict
    estados: dict = field(default_factory=dict)  # columna -> "aviso" | "revisar"
    notas: dict = field(default_factory=dict)  # columna -> regla con la que se calculó el valor
    meta: dict = field(default_factory=dict)  # datos para el encadenador

    def calculado(self, columna: str, valor, regla: str) -> None:
        self.valores[columna] = valor
        self.notas[columna] = regla
        if self.estados.get(columna) != "revisar":
            self.estados[columna] = "aviso"


NOTA_NATURALEZA = {
    "reconocimiento": "Naturaleza: reconocimiento de obligaciones ya ejecutadas; no es compromiso nuevo, no sumar.",
    "pago": "Naturaleza: forma o cronograma de pago; no es compromiso adicional.",
    "cumplimiento": "Naturaleza: verificación de cumplimiento; no es compromiso nuevo, no sumar.",
    "modalidad_sujeta_a_aprobacion": "Naturaleza: modalidad sujeta a aprobación; sin cantidad ni valor hasta que se apruebe.",
    "historica_revocada": "Naturaleza: obligación histórica revocada o sustituida; no sumar como compromiso actual.",
    "tecnica_administrativa": "Naturaleza: obligación técnica/administrativa sin valor remuneratorio; cantidad 1 = entregable, no acredita ejecución.",
}


@dataclass
class Registros:
    id_acto: str
    archivo: str
    ingreso: list[Fila]
    obligaciones: list[Fila]
    revision: list[dict]
    acto_general: bool = False  # resolución general de subasta: va a 04_Actos_Subastas, no a 01
    constancias: list = field(default_factory=list)  # constancias de firmeza que trae el PDF (convención I.37)
    territorio_acto: tuple | None = None  # ámbito que el acto declara para todo el permiso (convención I.35)
    territorio_remision: list | None = None  # 'excepto los municipios de X señalados en el art. 1' de otro acto
    valores_articulos: list = field(default_factory=list)  # 'será de <letras> pesos ($cifra)' por artículo (I.39)
    adicion_territorial: dict | None = None  # 'adicionar … el uso del mismo en la ciudad de X' (I.40)


def _valor_celda(campo: str, valor):
    if valor in (None, ""):
        return None
    if campo in CAMPOS_NUMERICOS:
        numero = a_numero(valor)
        return numero if numero is not None else valor
    if campo in CAMPOS_FECHA:
        return a_fecha(valor) or valor
    if campo in CAMPOS_TEXTO:
        return str(valor).replace(".", "") if campo == "expediente" else str(valor)
    return valor


def normalizar_numero_acto(valor) -> str | None:
    """Como en la matriz: el número del encabezado; si viene de un sello con ceros de relleno
    ('0002081', más de 5 dígitos) se deja en 4 dígitos ('2081')."""
    num = digitos(valor)
    if not num:
        return None
    return num.lstrip("0").zfill(4) if len(num) > 5 else num


def nits_conocidos(registro: tuple[dict, ...]) -> dict[str, str]:
    """Base de 9 dígitos -> NIT completo con dígito de verificación, según la matriz."""
    conocidos = {}
    for fila in registro:
        d = digitos(fila.get("nit"))
        if len(d) == 10:
            conocidos.setdefault(d[:9], f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9]}")
    return conocidos


def normalizar_nit(valor, conocidos: dict[str, str]) -> tuple[str | None, str | None]:
    """('800.153.993-7', regla) en formato de la matriz. La regla indica si se completó algo."""
    d = digitos(valor)
    if len(d) == 10:
        formato = f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9]}"
        return formato, (None if formato == valor else "Formato de la matriz (ddd.ddd.ddd-d)")
    if len(d) == 9:
        if d in conocidos:
            return conocidos[d], "Dígito de verificación tomado del mismo NIT en la matriz (el acto no lo trae)"
        return f"{d[:3]}.{d[3:6]}.{d[6:9]}", "Formato de la matriz; el acto no trae dígito de verificación"
    return valor, None


def formato_cop(valor) -> str:
    n = a_numero(valor)
    return f"$ {n:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") if n is not None else str(valor)


def _nota_revision(ver: Verificacion, ambitos: tuple[str, ...]) -> str:
    """Qué revisar y por qué, para escribir en observaciones (sin remitir a otros archivos)."""
    revisar, vistos = [], set()
    for h in ver.hallazgos:
        if h.nivel == "revisar" and h.ambito.startswith(ambitos) and h.campo not in vistos:
            vistos.add(h.campo)
            revisar.append(f"{h.campo}: {h.mensaje}")
    avisos = len({(h.ambito, h.campo) for h in ver.hallazgos if h.nivel == "aviso" and h.ambito.startswith(ambitos)})
    if not revisar:
        # "Sin campos por revisar" se entendía como una validación total aun cuando
        # hubiera advertencias. El resultado ahora expresa los dos niveles.
        return (f"{MARCA_AUTOMATICA}: 0 hallazgos críticos"
                + (f"; {avisos} avisos pendientes]" if avisos else "; sin avisos pendientes]"))
    extra = f" (y {len(revisar) - 6} más)" if len(revisar) > 6 else ""
    return (f"{MARCA_AUTOMATICA}. REVISAR: " + "; ".join(revisar[:6]) + extra
            + (f". {avisos} avisos menores" if avisos else "") + "]")


MONTO = re.compile(r"\$\s?(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{2})?)")


def _sumar_tabla(paginas: list[str], rango: str | None) -> tuple[float, int] | None:
    """Suma los montos '$ …' de las páginas indicadas ('88-91'). Devuelve (suma, cantidad de montos)."""
    numeros = [int(n) for n in re.findall(r"\d+", rango or "")]
    if not numeros or not paginas:
        return None
    desde, hasta = numeros[0], numeros[-1]
    # se unen los saltos de línea: en las tablas del PDF un monto puede quedar partido entre líneas
    texto = re.sub(r"\s+", " ", " ".join(paginas[max(desde - 1, 0):hasta]))
    montos = [a_numero(m.replace(",", "")) if re.search(r"\.\d{2}$", m) and "," in m else a_numero(m)
              for m in MONTO.findall(texto)]
    montos = [m for m in montos if m is not None]
    return (round(sum(montos), 2), len(montos)) if montos else None


# Contratos de concesión históricos (carpeta 01): el archivo se llama "<aaaammdd> Concesion <NNN> - <descripción>".
# El número que lee la IA es el de la modificación, que se repite entre contratos (la Modificación 3 de 2006
# existe en los contratos 007, 008 y 009 de Tigo): el identificador incluye el número del contrato (25/11/2026).
CONCESION = re.compile(r"^(\d{4})\d{4}\s+Concesi[oó]n(?:es)?\s+((?:\d{3}[\s,y]*)+?)\s*-\s*(.*)$", re.I)


def _plano(t: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c)).lower()


def id_contrato(nombre_archivo: str) -> tuple[str, str | None] | None:
    """(id del acto, id del contrato original o None) para un archivo de concesión histórica; None si no lo es."""
    import unicodedata
    from pathlib import Path
    m = CONCESION.match(unicodedata.normalize("NFC", Path(nombre_archivo).stem).strip())
    if not m:
        return None
    anio, contratos, desc = m.group(1), "-".join(re.findall(r"\d{3}", m.group(2))), _plano(m.group(3))
    mod = re.search(r"modific\w*\s+(\d+)", desc)
    tipo = f"M{int(mod.group(1)):02d}" if mod else ("PRORROGA" if "prorroga" in desc else ("ANEXOS" if "anexo" in desc else ""))
    return f"CONTRATO-{anio}-{contratos}" + (f"-{tipo}" if tipo else ""), (contratos if tipo else None)


def contrato_original(ruta: str, contratos: str) -> str | None:
    """Id del contrato original (el archivo sin modificación, prórroga ni anexo) en la misma carpeta."""
    from pathlib import Path
    carpeta = Path(ruta).parent
    if not carpeta.exists():
        return None
    for p in sorted(carpeta.glob("*.pdf")):
        r = id_contrato(p.name)
        if r and r[1] is None and r[0].endswith(f"-{contratos}"):
            return r[0]
    return None


def construir_id_acto(e: dict) -> str:
    prefijo = PREFIJOS.get(e["tipo_acto"].get("valor"), "ACTO")
    num = digitos(e["numero_acto"].get("valor")).lstrip("0")
    fecha = a_fecha(e["fecha_acto"].get("valor"))
    return f"{prefijo}-{fecha.year if fecha else 'SINFECHA'}-{num.zfill(5) if num else 'SINNUM'}"


def _id_relacionado(p: dict, e: dict) -> str | None:
    texto = p["acto_relacionado"].get("valor") or ""
    partes = re.findall(r"\d+", texto)
    if len(partes) >= 2:
        return id_acto_desde_texto(partes[0], partes[-1])
    if len(e["permisos"]) == 1:  # respaldo: el primer acto relacionado sobre el que decide
        for rel in e["actos_relacionados"]:
            if rel["relacion"] not in ("citado", "permiso original"):
                return id_acto_desde_texto(rel["numero_acto"], rel.get("anio"))
    return None


def _soporte(datos: list[dict], etiquetas: list | None = None) -> str:
    """'p. 26, art. 1; p. 41' a partir de las páginas y ubicaciones citadas.

    Las páginas de un soporte se nombran por su tipo: 'constancia de firmeza p. 1'.
    """
    por_pagina: dict[int, list[str]] = {}
    for d in datos:
        if d.get("valor") not in (None, "") and d.get("pagina"):
            ubic = por_pagina.setdefault(d["pagina"], [])
            for parte in re.split(r"[,;]", d.get("ubicacion") or ""):
                parte = re.sub(r"(?i)^art[íi]culo\s*", "art. ", parte.strip())
                # al estilo de la matriz: solo artículo, anexo, parágrafo, numeral, literal o tabla
                if re.match(r"(?i)(art|anexo|par[aá]g|numeral|literal|tabla|constancia)", parte) and parte not in ubic:
                    ubic.append(parte)
    def nombre(p: int) -> str:
        etiqueta = etiquetas[p - 1] if etiquetas and 0 < p <= len(etiquetas) else None
        if etiqueta:  # "constancia de firmeza: archivo.pdf, p. 1" -> "constancia de firmeza p. 1"
            return re.sub(r":.*,\s*p\.", " p.", etiqueta)
        return f"p. {p}"
    return "; ".join(nombre(p) + (f", {', '.join(u)}" if u else "") for p, u in sorted(por_pagina.items()))


def tramos(seg_o_fila: dict) -> tuple:
    """(inf1, sup1, inf2, sup2) numéricos, para comparar bloques."""
    def v(c):
        x = seg_o_fila.get(c)
        x = x.get("valor") if isinstance(x, dict) else x
        n = a_numero(x)
        return round(n, 3) if n is not None else None
    return tuple(v(c) for c in ("inferior_1_mhz", "superior_1_mhz", "inferior_2_mhz", "superior_2_mhz"))


def _id_segmento_propuesto(accion: str, expediente: str, banda: str, anio: int, n_banda: int, total_banda: int,
                           n_total: int, tramo: tuple) -> str:
    if accion == "Otorga":
        return f"SEG-{expediente}-{n_total:02d}"  # convención de subasta: SEG-91000002-01
    num_banda = (banda or "X").split()[0]
    # La banda y el año no identifican un bloque físico: una reorganización puede
    # moverlo dentro de la misma banda durante el mismo año. Se incorpora el rango
    # para evitar reutilizar un id_segmento en frecuencias distintas. El encadenador
    # conservará el id histórico cuando encuentre exactamente el mismo bloque.
    def texto(n):
        return (f"{n:g}" if n is not None else "X").replace(".", "_")
    firma = "-".join(texto(n) for n in tramo)
    sufijo = f"-{chr(64 + n_banda)}" if total_banda > 1 else ""
    return f"SEG-{expediente}-{num_banda}-{anio}-{firma}{sufijo}"


def construir_registros(resultado: dict, ver: Verificacion, registro: tuple[dict, ...] = ()) -> Registros:
    e = ver.extraccion
    contrato = id_contrato(resultado["nombre_archivo"])
    id_acto = contrato[0] if contrato else construir_id_acto(e)
    original = contrato_original(resultado.get("archivo", ""), contrato[1]) if contrato and contrato[1] else None
    anio_num = id_acto.split("-", 2)[-1] if id_acto.startswith("RES-MINTIC") else id_acto
    archivo = resultado["nombre_archivo"]
    if resultado.get("soportes"):  # convención del diccionario: varios soportes, cada uno con su función
        archivo += "".join(f"; {s['archivo']} ({s['tipo']})" for s in resultado["soportes"])
    etiquetas = resultado.get("etiquetas_paginas")
    accion = e["accion_acto"].get("valor")
    fecha_acto = a_fecha(e["fecha_acto"].get("valor"))
    fecha_efectos = a_fecha(e["fecha_efectos"].get("valor"))
    efectos_descartados = None
    if fecha_efectos and fecha_acto and fecha_efectos == fecha_acto:
        # revisión v3: la expedición no sustituye la fecha efectiva ni la firmeza
        efectos_descartados, fecha_efectos = fecha_efectos, None
    conocidos = nits_conocidos(registro)
    con_valores = accion in ("Otorga", "Renueva")  # convención: valores económicos solo si este acto los fija
    paginas = resultado["_doc"].paginas if "_doc" in resultado else []
    halladas = constancias(paginas)

    notas = [e["observaciones"].strip()]
    citados = [f"{c.replace('_cop', '').replace('_', ' ')} {formato_cop(e[c]['valor'])}"
               for c in CAMPOS_ECONOMICOS if e[c].get("valor") not in (None, "")]
    if citados and not con_valores:
        notas.append("Valores citados en el acto (no se registran como contraprestación de este acto): "
                     + "; ".join(citados) + ".")
    if efectos_descartados:
        notas.append(f"Fecha efectiva pendiente: la IA propuso {efectos_descartados.isoformat()}, igual a la expedición; "
                     "no se usa como inicio de estado sin soporte de firmeza o fecha efectiva.")
    if e["dudas"]:
        notas.append("Dudas de la IA: " + " ".join(e["dudas"]))

    ingreso: list[Fila] = []
    for i, p in enumerate(e["permisos"] or [None], 1):
        ambito_p = f"permiso {i}"
        # Una devolución parcial tiene dos efectos que deben quedar visibles: el
        # rango que permanece y el que sale del permiso. Antes el segundo quedaba
        # únicamente en observaciones.
        segs = [] if p is None else [(j, s) for j, s in enumerate(p["segmentos"], 1)
                                      if s["situacion"] in ("vigente_tras_acto", "devuelto")]
        devueltos = [] if p is None else [tramos(s) for s in p["segmentos"] if s["situacion"] == "devuelto"]
        expediente = digitos(p["expediente"].get("valor")) if p else ""
        obs_permiso = ""
        if p and p["duracion_permiso"].get("valor") and not p["inicio_permiso"].get("valor"):
            obs_permiso = f" Duración según el acto: {p['duracion_permiso']['valor']}."
        if devueltos:
            obs_permiso += " Bloques devueltos: " + "; ".join(
                f"{a:g}-{b:g}" + (f" / {c:g}-{d:g}" if c else "") for a, b, c, d in devueltos) + "."

        por_banda: dict[str, int] = {}
        for _, s in segs:
            por_banda[s["banda"].get("valor")] = por_banda.get(s["banda"].get("valor"), 0) + 1
        contador_banda: dict[str, int] = {}

        for n_seg, (j, seg) in enumerate(segs or [(None, None)], 1):
            es_devuelto = seg is not None and seg["situacion"] == "devuelto"
            fila = Fila({}, meta={"accion": accion, "aspecto": "Cierre del permiso" if es_devuelto else e["aspecto_afectado"].get("valor"),
                                  "estado": seg is not None, "devueltos": devueltos, "fecha_efectos": fecha_efectos,
                                  # revisión 23/11: datos originales para separar período y autorización (I.36)
                                  "permiso": p is not None,
                                  "periodo": ((p["inicio_permiso"].get("valor"), p["fin_permiso"].get("valor"))
                                              if p is not None else (None, None)),
                                  "duracion": p["duracion_permiso"].get("valor") if p is not None else None})
            v = fila.valores
            v.update({
                "id_registro": f"REG-{anio_num}-{len(ingreso) + 1:02d}",
                "id_acto": id_acto,
                "archivo_pdf": archivo,
                "estado_revision": "En revisión",
                "observaciones": " ".join(notas[:1]) + obs_permiso + " " + " ".join(notas[1:]) + " "
                                 + _nota_revision(ver, ("acto", ambito_p)),
            })
            datos_fila = []
            for campo in CAMPOS_ACTO_FILA:
                v[campo] = _valor_celda(campo, e[campo].get("valor"))
                fila.estados[campo] = ver.estado("acto", campo)
                datos_fila.append(e[campo])
            if es_devuelto:
                v["aspecto_afectado"] = "Cierre del permiso"
                fila.calculado("aspecto_afectado", "Cierre del permiso",
                               "Bloque devuelto: se registra como cierre del rango que sale del permiso")
            numero = normalizar_numero_acto(v.get("numero_acto"))
            if numero and numero != v.get("numero_acto"):
                fila.calculado("numero_acto", numero, f"Número del sello '{v['numero_acto']}' sin ceros de relleno (4 dígitos)")
            if p is not None:
                for campo in CAMPOS_PERMISO_FILA + ["inicio_permiso", "fin_permiso"]:
                    v[campo] = _valor_celda(campo, p[campo].get("valor"))
                    fila.estados[campo] = ver.estado(ambito_p, campo)
                    datos_fila.append(p[campo])
                if (fila.estados.get("fecha_ejecutoria") == "revisar"
                        and v.get("fecha_ejecutoria") and fecha_acto
                        and a_fecha(v["fecha_ejecutoria"]) < fecha_acto):
                    v["fecha_ejecutoria"] = None
                    fila.notas["fecha_ejecutoria"] = (
                        "Se deja vacía: la fecha citada es anterior a la expedición y requiere constancia propia del acto")
                nit, regla = normalizar_nit(v.get("nit"), conocidos)
                if regla:
                    fila.calculado("nit", nit, regla)
                v["id_acto_relacionado"] = original or _id_relacionado(p, e)
                fila.estados["id_acto_relacionado"] = ver.estado(ambito_p, "acto_relacionado")
                if expediente:
                    v["id_permiso"] = f"PER-{expediente}"
            if seg is not None:
                ambito_s = f"{ambito_p} · segmento {j}"
                for campo in CAMPOS_SEGMENTO_FILA:
                    v[campo] = _valor_celda(campo, seg[campo].get("valor"))
                    fila.estados[campo] = ver.estado(ambito_s, campo)
                    datos_fila.append(seg[campo])
                banda = seg["banda"].get("valor")
                contador_banda[banda] = contador_banda.get(banda, 0) + 1
                if expediente and fecha_acto:
                    fila.calculado("id_segmento", _id_segmento_propuesto(
                        accion, expediente, banda, fecha_acto.year, contador_banda[banda], por_banda[banda], n_seg,
                        tramos(seg)),
                        "Propuesto por convención C.8 (bloque nuevo); se reemplaza si el bloque ya existía")
                fila.meta["tramos"] = tramos(seg)
                _territorio(fila, seg, paginas, tuple(tramos(s)[0] for _, s in segs if s is not seg))
                _fechas_de_estado(fila, accion, fecha_efectos)
            elif p is not None:
                # fila sin efecto sobre el espectro: sin fechas del permiso (convención D.11)
                v["inicio_permiso"] = v["fin_permiso"] = None
            if p is not None and accion == "Otorga" and not v.get("inicio_permiso") and v.get("fecha_ejecutoria"):
                fila.calculado("inicio_permiso", v["fecha_ejecutoria"],
                               "Otorgamiento 'desde la firmeza': inicio = fecha de ejecutoria (convención D.11); fin pendiente de cómputo")
            if (p is not None and seg is not None and accion == "Otorga" and v.get("inicio_permiso")
                    and not v.get("fin_permiso") and re.search(r"(?i)mes", str(p["duracion_permiso"].get("valor") or ""))):
                # permisos temporales en meses (02573/2010: 4 meses desde la firmeza); los de años quedan pendientes
                fin = fin_por_duracion(v["inicio_permiso"], p["duracion_permiso"].get("valor"))
                if fin:
                    fila.calculado("fin_permiso", fin, f"Fin inclusivo: inicio + '{p['duracion_permiso']['valor']}' − 1 día (revisión 23/11/2026)")
            if not ingreso and con_valores:  # una sola vez por acto, y solo si el acto los fija
                for campo in CAMPOS_ECONOMICOS:
                    v[campo] = _valor_celda(campo, e[campo].get("valor"))
                    fila.estados[campo] = ver.estado("acto", campo)
                    datos_fila.append(e[campo])
                total, pecuniaria = a_numero(v.get("contraprestacion_total_cop")), a_numero(v.get("contraprestacion_pecuniaria_cop"))
                if total and pecuniaria and abs(total - pecuniaria) < 1 and v.get("obligaciones_hacer_cop") is None:
                    fila.calculado("obligaciones_hacer_cop", 0,
                                   "Total = pecuniaria: el acto no fija obligaciones de hacer valoradas (total = pecuniaria + OH)")
            if p is not None:
                _ejecutoria_por_constancia(fila, id_acto, halladas)
            v["pagina_soporte"] = _soporte(datos_fila, etiquetas)
            fila.estados = {k: n for k, n in fila.estados.items() if n != "ok"}
            ingreso.append(fila)
        _resto_del_pais(ingreso[-len(segs):] if segs else [])

    obligaciones = []
    for i, obl in enumerate(e["obligaciones"], 1):
        ambito = f"obligación {i}"
        fila = Fila({
            "id_obligacion": f"OBL-{anio_num}-{i:02d}",
            "id_acto": id_acto,
            "archivo_soporte": archivo,
            "pagina_articulo": _soporte([obl[c] for c in CAMPOS_OBLIGACION], etiquetas),
            "observaciones": _nota_revision(ver, (ambito,)),
        })
        for campo in CAMPOS_OBLIGACION:
            fila.valores[campo] = _valor_celda(campo, obl[campo].get("valor"))
            fila.estados[campo] = ver.estado(ambito, campo)
        if fila.valores.get("valor_obligacion_cop") is None and obl.get("paginas_tabla"):
            # el valor del componente es la suma de una tabla del anexo: se suma en el código, no con la IA
            suma = _sumar_tabla(resultado["_doc"].paginas if "_doc" in resultado else [], obl["paginas_tabla"])
            cantidad = a_numero(fila.valores.get("cantidad_comprometida"))
            if suma:
                total, n = suma
                if cantidad and int(cantidad) == n:
                    fila.calculado("valor_obligacion_cop", total,
                                   f"Suma de los {n} valores de la tabla (pp. {obl['paginas_tabla']}); coincide con la cantidad")
                else:
                    # No se escribe un total no atribuible al componente: podría ser
                    # la contraprestación global, como ocurrió con las 41 estaciones.
                    fila.notas["valor_obligacion_cop"] = (
                        f"No se registra valor: la suma de {n} montos de la tabla (pp. {obl['paginas_tabla']}) "
                        f"no coincide con la cantidad ({cantidad}); requiere discriminación expresa en la fuente")
                    fila.estados["valor_obligacion_cop"] = "revisar"
        descripcion = str(fila.valores.get("descripcion_obligacion") or "")
        if obl.get("naturaleza") in (None, "", "compromiso") and re.match(r"\s*(?:\[[^\]]*\]\s*)?Reconoc", descripcion, re.I):
            # regla determinística: la descripción dice que reconoce obligaciones ya ejecutadas
            obl["naturaleza"] = "reconocimiento"
            fila.notas["naturaleza"] = "La descripción indica un reconocimiento; se corrige la naturaleza propuesta"
        valor_obl = a_numero(fila.valores.get("valor_obligacion_cop"))
        economicos = {round(a_numero(e[c]["valor"]), 2) for c in CAMPOS_ECONOMICOS
                      if a_numero(e[c].get("valor")) not in (None, 0)}
        # solo se retira si el importe del acto quedó de verdad en 01 (otorgamiento o renovación) o si es un pago;
        # en un reconocimiento, el valor reconocido se registra una vez, aquí, con su naturaleza
        if valor_obl is not None and (obl.get("naturaleza") == "pago" or (con_valores and round(valor_obl, 2) in economicos)):
            fila.valores["valor_obligacion_cop"] = None
            fila.notas["valor_obligacion_cop"] = (
                f"Se retira {formato_cop(valor_obl)}: es el importe económico del acto o un pago, ya registrado una "
                "sola vez en 01_Ingreso; no es valor de una obligación de hacer")
            fila.estados["valor_obligacion_cop"] = "revisar"
        if obl.get("naturaleza") == "pago" and fila.valores.get("cantidad_comprometida") is not None:
            fila.valores["cantidad_comprometida"] = None
            fila.notas["cantidad_comprometida"] = "Un cronograma de pago no tiene cantidad comprometida"
        if obl.get("naturaleza") in NOTA_NATURALEZA:
            fila.valores["observaciones"] = NOTA_NATURALEZA[obl["naturaleza"]] + " " + fila.valores["observaciones"]
        if fila.notas:
            fila.valores["observaciones"] = ("Calculado: " + "; ".join(fila.notas.values()) + ". "
                                             + fila.valores["observaciones"])
        fila.estados = {k: n for k, n in fila.estados.items() if n != "ok"}
        obligaciones.append(fila)

    # una misma cantidad repetida en varias filas del acto (p. ej. CAPEX y OPEX de las mismas 116 localidades)
    vistas: dict[tuple, str] = {}
    for fila in obligaciones:
        v = fila.valores
        clave = (v.get("tipo_obligacion"), v.get("objeto_obligacion"), v.get("unidad"), a_numero(v.get("cantidad_comprometida")))
        if clave[3] in (None, 1):
            continue
        if clave in vistas:
            fila.estados.setdefault("cantidad_comprometida", "aviso")
            v["observaciones"] = (f"Misma cantidad ({clave[3]:g} {clave[2]}) que {vistas[clave]}: es otro componente del "
                                  "mismo alcance; no sumar las cantidades. " + (v.get("observaciones") or ""))
        else:
            vistas[clave] = v["id_obligacion"]

    return Registros(id_acto, archivo, ingreso, obligaciones, _filas_revision(id_acto, archivo, ver),
                     acto_general=bool(e.get("acto_general_subasta")), constancias=halladas,
                     territorio_acto=territorio_por_texto(paginas, {}),
                     territorio_remision=territorio_por_remision(paginas),
                     valores_articulos=valores_por_articulo(paginas),
                     adicion_territorial=adicion_territorial(paginas))


def _territorio(fila: Fila, seg: dict, paginas: list[str], otros_inicios: tuple = ()) -> None:
    """Ámbito territorial del bloque (convención I.35): el de la IA si lo trae; si no, el que dice el texto."""
    ia = {c: (seg.get(c) or {}).get("valor") for c in ("ambito_geografico", "territorios_incluidos", "territorios_excluidos")}
    if ia["ambito_geografico"] in AMBITOS:
        for c, valor in ia.items():
            fila.valores[c] = valor
        fila.estados.setdefault("ambito_geografico", "aviso")
        return
    hallado = territorio_por_texto(paginas, seg, otros_inicios)
    if hallado:
        ambito, incluidos, excluidos, regla = hallado
        fila.calculado("ambito_geografico", ambito, regla)
        fila.calculado("territorios_incluidos", incluidos, regla)
        if excluidos:
            fila.calculado("territorios_excluidos", excluidos, regla)


def _resto_del_pais(filas: list[Fila]) -> None:
    """'Resto del país': se excluyen los territorios que el mismo acto asigna aparte (Antioquia en 02573/2010)."""
    locales = [f.valores.get("territorios_incluidos") for f in filas
               if f.valores.get("ambito_geografico") in ("Departamental", "Municipal")]
    for f in filas:
        if (f.valores.get("ambito_geografico") == "Nacional con exclusiones" and not f.valores.get("territorios_excluidos")
                and locales):
            f.calculado("territorios_excluidos", "; ".join(dict.fromkeys(locales)),
                        "Resto del país: se excluyen los territorios asignados aparte en el mismo acto")


def _ejecutoria_por_constancia(fila: Fila, id_acto: str, halladas: list[dict]) -> None:
    """La ejecutoria sale de la constancia de ESTE acto; la de otro acto no se usa (convención I.37)."""
    v = fila.valores
    propia = next((c for c in halladas if c["id_acto"] == id_acto), None)
    ajenas = [c for c in halladas if c["id_acto"] != id_acto]
    actual = a_fecha(v.get("fecha_ejecutoria"))
    if propia and actual is None:
        fila.calculado("fecha_ejecutoria", propia["firmeza"], f"Constancia de firmeza de este acto, p. {propia['pagina']}")
    elif propia is None and actual and any(c["firmeza"] == actual for c in ajenas):
        otra = next(c for c in ajenas if c["firmeza"] == actual)
        v["fecha_ejecutoria"] = None
        fila.estados["fecha_ejecutoria"] = "revisar"
        fila.notas["fecha_ejecutoria"] = (f"Se deja vacía: la constancia de la p. {otra['pagina']} es de {otra['id_acto']}, "
                                          "no de este acto (convención I.37)")


def _fechas_de_estado(fila: Fila, accion: str, fecha_efectos) -> None:
    """inicio_estado según el efecto del acto (convención D.12)."""
    v = fila.valores
    if fecha_efectos:
        fila.calculado("inicio_estado", fecha_efectos, "Fecha desde la que el acto dice que rige (convención D.12)")
    elif accion == "Renueva" and v.get("inicio_permiso"):
        fila.calculado("inicio_estado", v["inicio_permiso"], "Renovación: inicio del nuevo periodo (convención D.12)")
    elif accion == "Otorga" and (v.get("inicio_permiso") or v.get("fecha_ejecutoria")):
        fila.calculado("inicio_estado", v.get("inicio_permiso") or v["fecha_ejecutoria"],
                       "Otorgamiento: firmeza del acto (convención D.12)")


def notas_calculadas(registros: Registros) -> list[dict]:
    """Renglones de 99_Revision para los valores calculados por regla o por encadenamiento."""
    filas = []
    for f in registros.ingreso:
        for col, regla in f.notas.items():
            filas.append({"id_acto": registros.id_acto, "archivo": registros.archivo,
                          "ambito": f.valores["id_registro"], "campo": col, "valor": f.valores.get(col),
                          "cita": None, "pagina": None, "ubicacion": None,
                          "verificacion": f.estados.get(col, "aviso"), "detalle": f"Calculado: {regla}"})
    return filas


def _filas_revision(id_acto: str, archivo: str, ver: Verificacion) -> list[dict]:
    e = ver.extraccion
    datos = [("acto", c, d) for c, d in e.items() if isinstance(d, dict) and "cita" in d]
    for i, p in enumerate(e["permisos"], 1):
        datos += [(f"permiso {i}", c, d) for c, d in p.items() if isinstance(d, dict) and "cita" in d]
        for j, seg in enumerate(p["segmentos"], 1):
            datos += [(f"permiso {i} · segmento {j} ({seg['situacion']})", c, d)
                      for c, d in seg.items() if isinstance(d, dict)]
    for i, obl in enumerate(e["obligaciones"], 1):
        datos += [(f"obligación {i}", c, d) for c, d in obl.items() if isinstance(d, dict)]

    filas = []
    for ambito, campo, dato in datos:
        ambito_base = ambito.split(" (")[0]
        mensajes = [h for h in ver.hallazgos if h.ambito == ambito_base and h.campo == campo]
        if dato.get("valor") in (None, "") and not mensajes:
            continue
        filas.append({
            "id_acto": id_acto, "archivo": archivo, "ambito": ambito, "campo": campo,
            "valor": dato.get("valor"), "cita": dato.get("cita"), "pagina": dato.get("pagina"),
            "ubicacion": dato.get("ubicacion"),
            "verificacion": ver.estado(ambito_base, campo),
            "detalle": " | ".join(h.mensaje for h in mensajes),
        })
    campos_con_dato = {(f["ambito"].split(" (")[0], f["campo"]) for f in filas}
    for h in ver.hallazgos:  # hallazgos sobre campos sin dato (p. ej. obligatorio vacío)
        if (h.ambito, h.campo) not in campos_con_dato:
            filas.append({"id_acto": id_acto, "archivo": archivo, "ambito": h.ambito, "campo": h.campo,
                          "valor": None, "cita": None, "pagina": None, "ubicacion": None,
                          "verificacion": h.nivel, "detalle": h.mensaje})
            campos_con_dato.add((h.ambito, h.campo))
    orden = {"revisar": 0, "aviso": 1, "ok": 2}
    return sorted(filas, key=lambda f: orden[f["verificacion"]])
