"""Encadena los actos entre sí: lo que no se puede saber leyendo un solo PDF.

Toma las filas nuevas del lote y las filas ya registradas en la matriz
(01_Ingreso), las ordena en el tiempo y aplica las convenciones C y D:

1. id_segmento: si el bloque (mismas frecuencias) ya existía en el mismo
   permiso, o es una cesión del bloque, se reutiliza su id_segmento.
2. inicio_permiso / fin_permiso: una modificación, cesión o devolución que no
   trae fechas hereda las del estado anterior del mismo permiso.
3. fin_estado_exclusivo: cada estado se cierra con el inicio_estado del acto
   siguiente que lo reemplaza:
   - asignación, renovación o cambio de frecuencias del mismo permiso;
   - cesión del mismo bloque;
   - devolución del mismo bloque.
   Si no hay acto siguiente registrado, queda vacío (no se infiere el cierre).

Controles de la revisión v3 (correo de Oscar, 19/11/2026):
4. Expediente por bloque: si un bloque ya está registrado en otro permiso, se marca
   para revisar. Nunca se reemplaza un expediente por el "habitual" del operador:
   un operador puede tener varios permisos (05297/2024: filas 41-42 → 12326, fila 43 → 12300).
5. Bloque reproducido sin cambio: si una modificación, recurso o devolución vuelve a
   citar como vigente un bloque idéntico al estado anterior del mismo permiso, la fila
   queda como antecedente (Sin cambio del permiso) y no abre un estado nuevo ni suma MHz
   (850 MHz en 05297/2024; remanente de 1900 en 03675/2025).
6. Solapamiento: un estado nuevo que se cruza con un estado abierto de otro permiso
   queda con aviso; no se resuelve por inferencia.

Las filas existentes de la matriz no se modifican: si alguna debe cerrarse por
un acto nuevo, se devuelve como "cierre propuesto".
Todo valor calculado queda marcado como aviso con la regla aplicada.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from src.registros import MARCA_AUTOMATICA, Fila, Registros, tramos
from src.reglas_revision import _plano, aplicar_revision, aplicar_valores_y_adiciones, cerrar_por_vencimiento, territorios_disjuntos
from src.verificador import a_fecha, a_numero

ASPECTOS_QUE_REEMPLAZAN_PERMISO = {"Asignación", "Plazo", "Frecuencias", "Varios cambios del permiso"}


@dataclass
class _Nodo:
    valores: dict
    fila: Fila | None  # None = fila existente en la matriz
    accion: str | None
    aspecto: str | None
    devueltos: list
    fecha_efectos: date | None

    @property
    def existente(self) -> bool:
        return self.fila is None

    @property
    def estado(self) -> bool:
        return self.valores.get("inferior_1_mhz") is not None

    @property
    def inicio_estado(self) -> date | None:
        return a_fecha(self.valores.get("inicio_estado"))

    @property
    def fecha(self) -> date:
        return self.inicio_estado or a_fecha(self.valores.get("fecha_acto")) or date.min

    @property
    def tramos(self) -> tuple:
        return tramos(self.valores)

    def poner(self, columna: str, valor, regla: str) -> None:
        if self.fila is not None:
            self.fila.calculado(columna, valor, regla)


def _anotar(fila: Fila, texto: str) -> None:
    fila.valores["observaciones"] = f"{fila.valores.get('observaciones') or ''} {texto}".strip()


def _revisar_relacionados_y_expedientes(lote: list[Registros], registro: tuple[dict, ...],
                                       generales: frozenset = frozenset()) -> None:
    """Convenciones E.16 (acto relacionado cargado) y control de expedientes leídos con error."""
    actos_lote = {r.id_acto for r in lote}
    conocidos = ({f.get("id_acto") for f in registro if f.get("id_acto") not in actos_lote} | actos_lote
                 | set(generales))  # las resoluciones generales están en 04_Actos_Subastas
    expedientes: dict[str, set[str]] = {}
    for f in registro:  # solo filas hechas a mano: las de la IA podrían traer el mismo error de lectura
        if (f.get("id_acto") not in actos_lote and f.get("operador") and f.get("expediente")
                and MARCA_AUTOMATICA not in str(f.get("observaciones") or "")):
            expedientes.setdefault(f["operador"], set()).add(str(f["expediente"]))
    for reg in lote:
        for fila in reg.ingreso:
            v = fila.valores
            rel = v.get("id_acto_relacionado")
            if rel and rel not in conocidos:
                v["id_acto_relacionado"] = None
                fila.notas["id_acto_relacionado"] = f"{rel} no está cargado en la matriz: se deja vacío (convención E.16)"
                fila.estados.setdefault("id_acto_relacionado", "aviso")
                _anotar(fila, f"Acto relacionado {rel} pendiente de carga en la matriz.")
            exp, operador = str(v.get("expediente") or ""), v.get("operador")
            propios = expedientes.get(operador, set())
            # Solo se sospecha un error de lectura si el expediente NO quedó confirmado en el PDF.
            # Un operador puede tener varios permisos (12300 y 12326 de MOVISTAR): no se
            # sugiere reemplazarlo por otro expediente del mismo operador.
            if exp and propios and exp not in propios and fila.estados.get("expediente") in ("aviso", "revisar"):
                parecidos = [p for p in propios if len(p) == len(exp) and sum(a != b for a, b in zip(p, exp)) <= 1]
                if parecidos:
                    fila.estados["expediente"] = "revisar"
                    _anotar(fila, f"[REVISAR expediente {exp}: la cita no lo confirma y se parece a "
                                  f"{', '.join(sorted(parecidos))} de {operador}. Confirmar en la fuente; un operador "
                                  "puede tener varios permisos, no reemplazar por operador.]")


def _heredar_valores_obligaciones(lote: list[Registros], registro_obl: tuple[dict, ...]) -> None:
    """Un recurso o modificación que vuelve a registrar obligaciones sin valor hereda el del acto
    relacionado si es el mismo componente (convención F.18; la persona hizo así en 03316/2024)."""
    actos_lote = {r.id_acto for r in lote}
    # primero las del lote (más recientes); de la matriz, solo las de actos que no se están reprocesando
    previas = [o.valores for r in lote for o in r.obligaciones] + [
        dict(o) for o in registro_obl if o.get("id_acto") not in actos_lote]
    clave = lambda o: (o.get("tipo_obligacion"), o.get("objeto_obligacion"), o.get("unidad"),
                       a_numero(o.get("cantidad_comprometida")))
    for reg in lote:
        relacionados = {f.valores.get("id_acto_relacionado") for f in reg.ingreso} - {None}
        for obl in reg.obligaciones:
            if obl.valores.get("valor_obligacion_cop") is not None:
                continue
            fuente = next((p for p in previas if p.get("id_acto") in relacionados and clave(p) == clave(obl.valores)
                           and p.get("valor_obligacion_cop") is not None), None)
            if fuente:
                obl.calculado("valor_obligacion_cop", fuente["valor_obligacion_cop"],
                              f"Mismo componente que {fuente['id_obligacion']} ({fuente['id_acto']}): se conserva su valor")
                _anotar(obl, f"Valor tomado de {fuente['id_obligacion']}; mismo alcance, no sumar ambas versiones.")


def encadenar(lote: list[Registros], registro: tuple[dict, ...],
              registro_obl: tuple[dict, ...] = (), generales: frozenset = frozenset()) -> list[dict]:
    """Completa las filas del lote en su lugar y devuelve los cierres propuestos para filas existentes."""
    _revisar_relacionados_y_expedientes(lote, registro, generales)
    aplicar_revision(lote, registro)  # revisión de Oscar del 23/11/2026 (convenciones I.34–I.38)
    aplicar_valores_y_adiciones(lote)  # valores por artículo y adición territorial (I.39, I.40)
    # Un valor económico de una obligación solo se conserva si el acto o su anexo
    # lo discrimina. No se hereda desde un acto relacionado: eso puede convertir la
    # contraprestación global en el supuesto valor de un componente.
    actos_lote = {r.id_acto for r in lote}
    nodos = [
        _Nodo(dict(f), None, f.get("accion_acto"), f.get("aspecto_afectado"), [], None)
        for f in registro if f.get("id_acto") not in actos_lote  # el lote reemplaza sus propios actos
    ]
    for reg in lote:
        for f in reg.ingreso:
            nodos.append(_Nodo(f.valores, f, f.meta.get("accion"), f.meta.get("aspecto"),
                               f.meta.get("devueltos", []), a_fecha(f.meta.get("fecha_efectos"))))
    nodos.sort(key=lambda n: (n.fecha, a_fecha(n.valores.get("fecha_acto")) or date.min))

    _controlar_permiso_del_bloque(nodos)
    _reutilizar_segmentos(nodos)
    _marcar_bloques_sin_cambio(nodos)
    _avisar_solapamientos(nodos)
    _heredar_fechas_permiso(nodos)
    cierres = _cerrar_estados(nodos)
    for n in nodos:
        if not n.existente:
            cerrar_por_vencimiento(n.fila)
    return cierres


def _se_cruzan(a: tuple, b: tuple) -> bool:
    def pares(t):
        return [(t[0], t[1]), (t[2], t[3])]
    for x1, x2 in pares(a):
        for y1, y2 in pares(b):
            if None not in (x1, x2, y1, y2) and x1 < y2 and y1 < x2:
                return True
    return False


def _abierto_en(n: _Nodo, fecha: date | None) -> bool:
    fin = a_fecha(n.valores.get("fin_estado_exclusivo"))
    return fin is None or (fecha is not None and fecha < fin)


def _controlar_permiso_del_bloque(nodos: list[_Nodo]) -> None:
    """Control 4: el mismo bloque físico registrado en otro permiso, sin que el acto sea una cesión."""
    for i, n in enumerate(nodos):
        if n.existente or n.accion == "Cede" or n.aspecto == "Titular":
            continue
        if not n.estado:  # sin frecuencias: solo se puede contrastar con el acto de origen
            otro = None
        else:
            otro = next((p for p in reversed(nodos[:i]) if p.estado and p.tramos == n.tramos
                         and p.valores.get("id_permiso") and n.valores.get("id_permiso")
                         and p.valores["id_permiso"] != n.valores["id_permiso"]
                         and p.valores.get("operador") == n.valores.get("operador")), None)
        if otro is None:
            # sin bloque idéntico (p. ej. reubicado por refarming): el acto de origen manda
            rel = n.valores.get("id_acto_relacionado")
            permisos_rel = {p.valores.get("id_permiso") for p in nodos
                            if rel and p.valores.get("id_acto") == rel and p.valores.get("id_permiso")
                            and p.valores.get("operador") == n.valores.get("operador")}
            if len(permisos_rel) == 1 and n.valores.get("id_permiso") not in permisos_rel:
                permiso = permisos_rel.pop()
                n.fila.estados["expediente"] = "revisar"
                n.fila.notas["expediente"] = f"El acto de origen {rel} corresponde a {permiso}"
                _anotar(n.fila, f"[REVISAR expediente: el acto relacionado {rel} está registrado en {permiso}. "
                                "Asignar el expediente por bloque según la relación documental.]")
            continue
        if otro:
            n.fila.estados["expediente"] = "revisar"
            n.fila.notas["expediente"] = (f"El bloque ya está registrado en {otro.valores['id_permiso']} "
                                          f"({otro.valores['id_registro']}, {otro.valores['id_acto']})")
            _anotar(n.fila, f"[REVISAR expediente: este bloque está registrado en {otro.valores['id_permiso']} "
                            f"({otro.valores['id_acto']}). Asignar el expediente por bloque según la relación "
                            "documental (acto de origen), no uno solo para toda la resolución.]")


def _marcar_bloques_sin_cambio(nodos: list[_Nodo]) -> None:
    """Control 5: un bloque reproducido sin modificarlo es antecedente, no un estado nuevo."""
    for i, n in enumerate(nodos):
        if (n.existente or not n.estado or n.accion in ("Otorga", "Renueva", "Cede") or n.fila.meta.get("prorroga")
                or n.aspecto in ("Titular", "Cierre", "Cierre del permiso", "Sin cambio del permiso")
                or n.tramos in n.devueltos):
            continue
        fecha = a_fecha(n.valores.get("fecha_acto"))
        # el estado más reciente que se cruza con el bloque (no uno antiguo con cierre pendiente)
        previo = next((p for p in reversed(nodos[:i]) if p.estado and _se_cruzan(p.tramos, n.tramos)
                       and (p.valores.get("id_permiso") == n.valores.get("id_permiso")
                            or p.valores.get("operador") == n.valores.get("operador"))
                       and p.valores.get("id_acto") != n.valores.get("id_acto")
                       and p.aspecto in ASPECTOS_QUE_REEMPLAZAN_PERMISO | {"Titular"}), None)
        if previo is None or previo.tramos != n.tramos or not _abierto_en(previo, fecha):
            continue
        regla = (f"Reproduce sin cambios el bloque de {previo.valores['id_registro']} ({previo.valores['id_acto']}): "
                 "se conserva como antecedente; no abre estado ni suma MHz")
        n.poner("aspecto_afectado", "Sin cambio del permiso", regla)
        n.aspecto = "Sin cambio del permiso"
        n.fila.meta["aspecto"] = n.aspecto
        if n.valores.get("inicio_estado"):
            n.poner("inicio_estado", None, regla)
        _anotar(n.fila, "Bloque citado sin modificación: antecedente, no nueva asignación.")


def _avisar_solapamientos(nodos: list[_Nodo]) -> None:
    """Control 6: estado nuevo que se cruza con un estado abierto de otro permiso."""
    for i, n in enumerate(nodos):
        if n.existente or not n.estado or n.aspecto not in ASPECTOS_QUE_REEMPLAZAN_PERMISO | {"Titular"}:
            continue
        inicio = n.inicio_estado or a_fecha(n.valores.get("fecha_acto"))
        for p in nodos[:i]:
            if (p.estado and p.valores.get("id_permiso") != n.valores.get("id_permiso")
                    and p.tramos != n.tramos and _se_cruzan(p.tramos, n.tramos)
                    and not territorios_disjuntos(p.valores, n.valores)
                    and p.aspecto in ASPECTOS_QUE_REEMPLAZAN_PERMISO | {"Titular"} and _abierto_en(p, inicio)):
                n.fila.estados.setdefault("inferior_1_mhz", "aviso")
                _anotar(n.fila, f"[AVISO solapamiento con {p.valores['id_registro']} ({p.valores.get('id_permiso')}, "
                                f"{p.valores['id_acto']}) sin cierre registrado: conciliar; no se infiere el cierre.]")
                break


def _reutilizar_segmentos(nodos: list[_Nodo]) -> None:
    for i, n in enumerate(nodos):
        if n.existente or not n.estado:
            continue
        previo = next((p for p in reversed(nodos[:i]) if p.estado and p.tramos == n.tramos
                       and p.valores.get("id_segmento")
                       and (p.valores.get("id_permiso") == n.valores.get("id_permiso") or n.accion == "Cede")), None)
        if previo:
            n.poner("id_segmento", previo.valores["id_segmento"],
                    f"Mismo bloque físico que {previo.valores['id_registro']} ({previo.valores['id_acto']}); "
                    "se conserva el id_segmento (convención C.8)")


def _heredar_fechas_permiso(nodos: list[_Nodo]) -> None:
    for i, n in enumerate(nodos):
        if n.existente or not n.estado or n.accion in ("Otorga", "Renueva"):
            continue
        # una fecha que una regla dejó vacía a propósito (p. ej. inicio no acreditado, I.36) no se hereda
        faltan = [c for c in ("inicio_permiso", "fin_permiso") if not n.valores.get(c) and c not in n.fila.notas]
        if not faltan:
            continue
        previo = next((p for p in reversed(nodos[:i]) if p.estado and any(p.valores.get(c) for c in faltan)
                       and (p.valores.get("id_permiso") == n.valores.get("id_permiso") or p.tramos == n.tramos)), None)
        if previo:
            regla = (f"Heredado del estado anterior {previo.valores['id_registro']} ({previo.valores['id_acto']}): "
                     "el acto mantiene la vigencia del permiso (convención D.11)")
            for c in faltan:
                if previo.valores.get(c):
                    n.poner(c, previo.valores[c], regla)


def _reemplaza(siguiente: _Nodo, actual: _Nodo) -> date | None:
    """Fecha en que `siguiente` reemplaza el estado `actual`, o None si no lo reemplaza."""
    if siguiente.devueltos and actual.tramos in siguiente.devueltos:
        return siguiente.fecha_efectos or siguiente.inicio_estado or a_fecha(siguiente.valores.get("fecha_acto"))
    if not siguiente.estado or not siguiente.inicio_estado or siguiente.inicio_estado <= (actual.inicio_estado or date.min):
        return None
    mismo_permiso = (siguiente.valores.get("id_permiso")
                     and siguiente.valores.get("id_permiso") == actual.valores.get("id_permiso"))
    if siguiente.aspecto in ASPECTOS_QUE_REEMPLAZAN_PERMISO and mismo_permiso:
        return siguiente.inicio_estado
    if (siguiente.aspecto == "Titular" or siguiente.accion == "Cede") and siguiente.tramos == actual.tramos:
        return siguiente.inicio_estado
    return None


def _fin_incierto(actual: _Nodo, fecha: date) -> bool:
    """Permiso que vence 'en X o cuando ocurra Y, lo que ocurra primero' y cuyo sucesor no empieza al día siguiente
    de X: no se sabe cuándo terminó (revisión de Oscar, 329/2013). Solo filas nuevas; las de la base no se tocan."""
    if actual.fila is None:
        return False
    fin = a_fecha(actual.valores.get("fin_permiso"))
    texto = _plano(f"{actual.fila.meta.get('duracion') or ''} {actual.valores.get('observaciones') or ''}")
    return bool(fin) and "ocurra primero" in texto and fecha > fin + timedelta(days=1)


def _cerrar_estados(nodos: list[_Nodo]) -> list[dict]:
    cierres = []
    for i, actual in enumerate(nodos):
        if not actual.estado or not actual.inicio_estado or actual.valores.get("fin_estado_exclusivo"):
            continue
        for siguiente in nodos[i + 1:]:
            if siguiente.valores.get("id_acto") == actual.valores.get("id_acto"):
                continue
            if territorios_disjuntos(actual.valores, siguiente.valores):
                continue  # el siguiente acto aplica en otro territorio: no reemplaza este estado (I.35)
            fecha = _reemplaza(siguiente, actual)
            if fecha and _fin_incierto(actual, fecha):
                _anotar(actual.fila, f"[fin_estado_exclusivo en blanco: el permiso vence en la fecha expresa "
                                     f"o antes, 'lo que ocurra primero', y el acto siguiente "
                                     f"({siguiente.valores['id_acto']}) empieza después ({fecha.isoformat()}); "
                                     "el fin efectivo no está acreditado (convención I.41).]")
                break
            if fecha:
                regla = (f"Cerrado por {siguiente.valores['id_acto']} ({siguiente.accion or '?'}, "
                         f"{siguiente.aspecto or '?'}) desde {fecha.isoformat()} (convención D.13)")
                if actual.existente:
                    cierres.append({"id_registro": actual.valores["id_registro"], "id_acto": actual.valores["id_acto"],
                                    "fin_estado_exclusivo": fecha, "motivo": regla})
                else:
                    actual.poner("fin_estado_exclusivo", fecha, regla)
                break
    return cierres
