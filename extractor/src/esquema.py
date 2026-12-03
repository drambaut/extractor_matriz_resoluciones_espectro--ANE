"""Estructura JSON que la IA debe devolver.

Cada dato viene como Campo: el valor, la cita literal del PDF de donde salió y
la página. La cita es lo que permite verificar automáticamente el valor.

Un acto puede afectar varios permisos (convención A.1), por eso los datos del
titular, las fechas del permiso y los bloques van dentro de `permisos`.
"""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class Campo(BaseModel):
    valor: Optional[str] = Field(description="Valor normalizado, o null si el documento no lo dice.")
    cita: Optional[str] = Field(
        description="Fragmento copiado LITERALMENTE del documento que respalda el valor (máx. ~300 caracteres)."
    )
    pagina: Optional[int] = Field(description="Número de la marca <<<PÁGINA n>>> donde está la cita.")
    ubicacion: Optional[str] = Field(description="Artículo, numeral, parágrafo o anexo, p. ej. 'art. 1' o 'Anexo I'.")


class ActoRelacionado(BaseModel):
    numero_acto: str
    anio: Optional[str]
    relacion: str = Field(
        description="Qué hace este acto con el relacionado: modifica, renueva, resuelve recurso contra, "
        "cede permiso otorgado por, devuelve espectro de, revoca, aclara, permiso original, o citado."
    )
    cita: Optional[str]
    pagina: Optional[int]


class Segmento(BaseModel):
    situacion: str = Field(
        description="vigente_tras_acto (el bloque queda asignado al titular tras este acto), "
        "devuelto (el bloque sale del permiso) o mencionado (rango anterior o citado que este acto no asigna)."
    )
    banda: Campo
    duplexacion: Campo
    inferior_1_mhz: Campo
    superior_1_mhz: Campo
    inferior_2_mhz: Campo
    superior_2_mhz: Campo
    mhz_declarados: Campo = Field(description="Cantidad de MHz que el acto dice para este bloque, si la dice.")
    # revisión del 23/11/2026: ámbito territorial de cada bloque (opcional: las respuestas guardadas no lo traen)
    ambito_geografico: Optional[Campo] = Field(default=None, description=(
        "Nacional, Nacional con exclusiones, Departamental o Municipal, según el acto; null si no lo dice."))
    territorios_incluidos: Optional[Campo] = Field(default=None, description=(
        "Territorios donde aplica el bloque, con los nombres del acto separados por '; '."))
    territorios_excluidos: Optional[Campo] = Field(default=None, description=(
        "Territorios excluidos, separados por '; '; 'No aplica: autorización limitada a <territorio>' si el "
        "acto limita el bloque a un territorio."))


class PermisoAfectado(BaseModel):
    expediente: Campo
    operador: Campo
    razon_social: Campo
    nit: Campo
    acto_relacionado: Campo = Field(
        description="Acto sobre el que este decide para ESTE permiso, como 'NNNN/AAAA' (p. ej. '598/2014'): "
        "el recurrido, el modificado, el renovado o el que otorgó el permiso cedido."
    )
    fecha_ejecutoria: Campo = Field(description="Firmeza acreditada para ESTE titular (constancia).")
    inicio_permiso: Campo
    fin_permiso: Campo
    duracion_permiso: Campo
    segmentos: list[Segmento]


NATURALEZAS_OBLIGACION = ("compromiso", "reconocimiento", "pago", "cumplimiento", "modalidad_sujeta_a_aprobacion",
                          "historica_revocada", "tecnica_administrativa")


class Obligacion(BaseModel):
    naturaleza: str = Field(
        description="Qué registra la fila: compromiso (el acto obliga a hacerlo), reconocimiento (el acto reconoce "
        "obligaciones ya ejecutadas como pago), pago (forma o cronograma de pago), cumplimiento (verificación de "
        "ejecución), modalidad_sujeta_a_aprobacion (proyectos posibles que aún deben aprobarse), historica_revocada "
        "(obligación anterior que este acto revoca o sustituye) o tecnica_administrativa (planes, informes, "
        "refarming, continuidad, sin valor remuneratorio)."
    )
    tipo_obligacion: Campo
    objeto_obligacion: Campo
    descripcion_obligacion: Campo
    cantidad_comprometida: Campo
    unidad: Campo
    plazo_segun_acto: Campo
    valor_obligacion_cop: Campo
    paginas_tabla: Optional[str] = Field(
        description="Si el valor del componente no está escrito y resulta de sumar una tabla del acto o del anexo "
        "(un valor por localidad, sección o sede), las páginas de esa tabla, p. ej. '88-91'. El código hace la suma."
    )


class ExtraccionActo(BaseModel):
    acto_general_subasta: bool = Field(
        description="true si es una resolución general que abre, reglamenta o modifica un proceso de selección "
        "objetiva o subasta (aplica a todos los interesados y no otorga un permiso individual)."
    )
    tipo_acto: Campo
    numero_acto: Campo
    fecha_acto: Campo
    titulo_acto: Campo
    accion_acto: Campo
    aspecto_afectado: Campo
    fecha_efectos: Campo = Field(
        description="Fecha desde la que el acto produce efectos sobre el permiso si el acto la fija "
        "('rige a partir del…', 'a partir del…'), distinta de la firmeza."
    )
    referencia_cctr: Campo
    contraprestacion_total_cop: Campo
    contraprestacion_pecuniaria_cop: Campo
    obligaciones_hacer_cop: Campo
    permisos: list[PermisoAfectado]
    actos_relacionados: list[ActoRelacionado]
    obligaciones: list[Obligacion]
    observaciones: str = Field(description="Resumen breve del efecto del acto y precisiones útiles para el revisor.")
    dudas: list[str] = Field(description="Datos que no se pudieron determinar con seguridad y por qué.")


def _campos(modelo: type[BaseModel]) -> list[str]:
    return [n for n, f in modelo.model_fields.items() if f.annotation is Campo]


CAMPOS_ACTO = _campos(ExtraccionActo)
CAMPOS_PERMISO = _campos(PermisoAfectado)
CAMPOS_SEGMENTO = _campos(Segmento)
CAMPOS_OBLIGACION = _campos(Obligacion)
