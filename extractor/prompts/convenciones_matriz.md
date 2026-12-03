# Convenciones de diligenciamiento aprendidas de la matriz ED08

Reglas deducidas de los 22 actos que el equipo llenó a mano en `Matriz_Campos_ED08_v1.xlsx`,
contrastadas con las páginas de soporte citadas en cada fila. Este archivo se inserta en las
instrucciones de la IA y documenta lo que hace el código.

## A. Filas: una por acto × permiso × bloque

1. **Un acto puede afectar varios permisos.** Se registra una fila por cada permiso afectado,
   aunque sean del mismo operador.
   - 03317/2024 y 00072/2025 aplazan garantías de dos permisos de WOM (expedientes 91000004 y 91012321): dos filas.
   - 0978/2018 y 2068/2018 se dirigen a CLARO, MOVISTAR y TIGO: una fila por operador. Si no se conoce el expediente de alguno, se deja vacío.
2. **Dentro de cada permiso, una fila por bloque físico** cuando el acto crea un estado de espectro:
   otorga, renueva, cambia frecuencias o cambia de titular.
   - 02449/2024 renueva 3 bloques: 850 MHz y dos bloques separados de 1900 MHz, así que son 3 filas.
3. **Actos sin efecto sobre el espectro** (recursos, garantías, pagos, obligaciones, actos
   preparatorios): una fila por permiso, sin banda ni frecuencias.
4. **Valores económicos una sola vez por acto**, en su primera fila.

## B. Bloques FDD

5. El artículo 1 a veces lista los tramos sin decir cuál va con cuál:
   "824,0 a 836,5, 869,0 a 881,5 … 1850,0 a 1852,5, 1855,0 a 1860,0, 1930,0 a 1932,5 y 1935,0 a 1940,0" (02449/2024, p. 26).
   **Se emparejan por la separación dúplex de la banda** (hoja 06_TopesEspectro):
   700 → +55 MHz, 850 → +45, 1900 → +80, AWS → +400, 2500 FDD → +120.
   Así, 1850–1852,5 va con 1930–1932,5, y 1855–1860 va con 1935–1940.

## C. Identificadores

6. `id_acto` = `RES-MINTIC-AAAA-NNNNN`, con el número en 5 dígitos. `numero_acto` se transcribe
   como en el encabezado ('0598', '2081', '02449'), como texto.
7. `id_permiso` = `PER-` + expediente del permiso (`PER-12327`, `PER-91000004`). Se conserva en
   renovaciones, recursos y modificaciones del mismo permiso.
8. `id_segmento` identifica el bloque físico y **se conserva mientras no cambien sus frecuencias**:
   - Subasta: `SEG-<expediente>-01` (`SEG-91000002-01`).
   - Bloque creado o reorganizado por un acto: `SEG-<expediente>-<banda>-<año del acto>`, con
     sufijo `-A`, `-B` si hay varios bloques en la misma banda (`SEG-12327-1900-2018-A`).
   - La renovación 02449/2024 conserva los `id_segmento` creados por 2081/2018 porque las
     frecuencias son las mismas.
9. `id_adjudicacion` solo para permisos otorgados por subasta (`SUB-2023-022`, hoja 05).

## D. Fechas

10. `fecha_ejecutoria` sale de la **constancia de firmeza** ("…quedando en firme el día 11/09/2018",
    2081/2018 p. 15), no de la fecha de expedición de la constancia ni de la firma electrónica.
    La firmeza puede acreditarse en OTRO acto: la de 00497/2024 consta en 02463/2025, p. 105.
    La constancia vale solo para el titular notificado; no se extiende a los demás.
11. `inicio_permiso` / `fin_permiso`:
    - Si el acto da fechas expresas, se usan ("desde el 29 de marzo de 2024 hasta el 28 de marzo de 2044", 02449/2024).
    - Si dice "por 20 años desde la firmeza", inicio = fecha de firmeza (si está acreditada) y fin queda pendiente de verificar el cómputo.
    - Una modificación de frecuencias que mantiene el vencimiento hereda las fechas del permiso que modifica (2081/2018 conserva 2014-03-29 → 2024-03-28).
    - Filas sin efecto sobre el espectro: vacías.
12. `inicio_estado` = fecha en que el acto **produce efectos** sobre el bloque:
    - La que fija el propio acto ("rige a partir del 1 de julio de 2018", 2081/2018 art. 3). Es distinta de la firmeza (11/09/2018).
    - En una renovación, el inicio del nuevo periodo (29/03/2024).
    - En un otorgamiento, la firmeza.
    - En una cesión o devolución, la fecha desde la que se autoriza ("a partir del 10 de septiembre de 2025").
13. `fin_estado_exclusivo` = `inicio_estado` del acto siguiente que reemplaza ese estado:
    - 0598/2014 se cierra el 2018-07-01 por 2081/2018.
    - 2081/2018 se cierra el 2024-03-29 por 02449/2024.
    - **Si el acto siguiente no está registrado, se deja vacío** (0597/2014 de MOVISTAR: "no inferir cierre").

## E. Clasificación

14. `accion_acto` = **Otro** cuando el acto no otorga, renueva, modifica, cede ni devuelve el permiso:
    - Aprobar proyectos de cobertura como pago parcial (3512/2017, 2082/2018).
    - Actos preparatorios (0978/2018).
    - Terminar y archivar una actuación administrativa (2068/2018). Esto NO es "Termina": no termina el permiso ni libera espectro.
15. `aspecto_afectado`:
    - Aprobar proyectos de cobertura u obligaciones de hacer como pago parcial de la contraprestación → **Cobertura** (3512/2017, 2082/2018).
    - Recursos o modificaciones que solo cambian garantías, filtros, información de seguimiento o plazos de garantía o de primer pago → **Garantías** (02404, 03317, 03634, 00072).
    - Cambios en el valor o la composición de pagos y obligaciones → **Contraprestación** (0884/2015, 02463/2025).
    - Cambios en plazos o alcance de obligaciones de hacer → **Cobertura** (03316/2024).
    - Recurso que no cambia condiciones → **Sin cambio del permiso** (01789, 02818).
16. `id_acto_relacionado`:
    - Renovación → el acto que otorgó o renovó el permiso que se renueva (02449/2024 → 0598/2014).
    - Recurso → el acto recurrido.
    - Modificación → el acto modificado.
    - Si el acto relacionado no está cargado en la matriz, se deja vacío y se anota en observaciones ("01403/2014 pendiente de carga").

## F. Obligaciones de hacer (hoja 02)

17. Una fila por componente (tipo + objeto + unidad). **Carreteras primarias y secundarias van en filas
    separadas**, cada una con su cantidad y su valor (02449/2024: 31 secciones primarias y 26 secundarias);
    no las agrupes. Usa "Carretera (sin categoría indicada)" solo si el acto no las distingue. **Excepción:** si el acto aprueba
    proyectos con valor individual, una fila por proyecto (2082/2018: 8 proyectos = 8 filas).
18. Si un recurso o una modificación cambia plazos, cantidades o valores, se registran de nuevo
    las obligaciones afectadas con el `id_acto` del acto nuevo, y en observaciones se indica qué
    fila sustituyen ("sustituye OBL-2024-02449-01; no sumar ambas versiones").
19. Las cantidades que dependen de un archivo complementario se dejan vacías ("cantidad pendiente del archivo complementario").
20. La unidad corresponde al objeto: Localidad (vereda, corregimiento, centro poblado) → **Localidades**;
    Sede educativa → Sedes; Carretera → Secciones de carretera (o km si el acto mide en km);
    Estación base → Estaciones. Un proyecto de cobertura en una vereda es 1 localidad, no estaciones (3512/2017).
21. Si el valor de un componente no está escrito como total y es la suma de una tabla (un valor por localidad,
    sección o sede), NO lo calcules: deja `valor_obligacion_cop` en null e indica en `paginas_tabla` las páginas
    de la tabla. El código suma la tabla y comprueba que el número de valores coincida con la cantidad
    (02449/2024: 31 secciones primarias suman 63.437.114.198,79 y 26 secundarias 70.467.394.114,32).

## G. Observaciones

22. Frases cortas con las cifras clave, lo que **no** cambia ("No amplía plazo del permiso",
    "No genera nuevo estado de espectro") y lo pendiente ("Firmeza pendiente", "Fechas pendientes de constancia").

## H. Correcciones de la revisión v3 (Oscar, 19/11/2026)

Errores que se encontraron en la extracción automática al contrastarla con las resoluciones y
anexos originales. Tienen prioridad sobre cualquier regla anterior.

23. **Expediente por bloque, no por resolución.** Si un acto afecta varios permisos del mismo
    operador, cada bloque lleva el expediente del permiso al que pertenece, identificado por el acto
    de origen que se cita para ese bloque. 05297/2024 (MOVISTAR): los bloques de 850 y 1900 que vienen
    de 02657/2024 son del expediente 12326; el bloque 1877,5–1885 / 1957,5–1965 viene de 02803/2021 y es
    del 12300. No asignes un único expediente a toda la resolución ni el expediente "habitual" del
    operador: un operador puede tener varios permisos. Si el acto no dice a qué expediente pertenece
    un bloque, deja el expediente vacío y explícalo en `dudas`.
24. **Citar un bloque no es asignarlo.** Si el acto reproduce un bloque sin modificarlo (850 MHz en
    05297/2024; el remanente de 1900 en 03675/2025), ese bloque se conserva como antecedente:
    `situacion` = `vigente_tras_acto` solo si el acto lo otorga, renueva, cambia o cede; si solo lo
    menciona, `mencionado`. Las modificaciones exclusivamente económicas, de garantías o de cobertura
    no crean un estado de espectro ni suman MHz.
25. **Un plazo no es una cantidad.** "Ocho (8) semanas / cuarenta (40) días hábiles" del refarming son
    plazos: van en `plazo_segun_acto`, nunca en `cantidad_comprometida`. Distingue localidades,
    estaciones, sedes, secciones de carretera y kilómetros, y usa solo cantidades que el acto escribe.
    No conviertas secciones en km ni trates estaciones estimadas como secciones. 01212/2024: 6 secciones
    de carretera primaria (11 EB estimadas) y 6 de secundaria (10 EB estimadas) son dos filas con unidad
    Secciones de carretera y las EB en la descripción; 72 EB para centros poblados es objeto Localidad
    con unidad Estaciones, y los 110 objetivos geográficos van en la descripción.
26. **Naturaleza de cada obligación** (`naturaleza`): las filas de 02 registran compromisos, no
    cumplimiento. Una resolución que **reconoce** obligaciones ejecutadas como pago es
    `reconocimiento`, no un compromiso nuevo. Los planes, informes, compromisos de continuidad o de
    refarming son `tecnica_administrativa`, tipo Otra / objeto Otro, sin valor; cantidad 1 = un
    entregable (un plan, un informe), no acredita ejecución. Si el acto permite presentar proyectos
    para aprobación (modalidades posibles), es `modalidad_sujeta_a_aprobacion`, sin cantidad ni valor
    (0597 y 0598/2014, arts. 6–7). Una obligación que el acto revoca o sustituye es
    `historica_revocada` (02142/2022 art. 3 revoca la actualización tecnológica de 02802/2021).
27. **Garantías, inversiones técnicas y valores garantizados no son obligaciones de hacer valoradas.**
    No copies el valor asegurado de una póliza como `valor_obligacion_cop`. "OH remuneratorias 0" no
    niega obligaciones técnicas sin valor (02657/2024: 100 % pecuniario y actualización técnica de
    4 estaciones).
28. **Valores económicos: una vez por acto y sin sumar versiones.** Un recurso o modificación que
    revisa el total (02802/2021: 228.864.649.988 → 02142/2022: 185.045.598.686,85) es una versión
    nueva, no un valor adicional. Si el acto cita un importe de otro acto, no lo registres como
    contraprestación propia. Si la contraprestación es un porcentaje de ingresos ("0,7 % de los
    ingresos brutos", "5 % trimestral") no hay valor fijo en COP: deja el campo vacío y explícalo.
    Cero solo si el acto lo dice expresamente; un dato desconocido queda vacío.
29. **Ejecutoria y fecha efectiva no se sustituyen.** La firma electrónica, la fecha de expedición y un
    vencimiento estimado no son la ejecutoria ni la fecha efectiva. Si no hay constancia, déjalas vacías.
30. **El contenido manda sobre el nombre del archivo.** Los PDF de 0597 y 0598/2014 tienen los nombres
    intercambiados: identifica el acto por su encabezado y su titular, nunca por el nombre del archivo.
31. **Resoluciones generales de subasta** (apertura o modificación de un proceso de selección objetiva,
    como 3078 y 3121/2019): `acto_general_subasta` = true. No son asignaciones individuales y no van a
    01_Ingreso: su destino es 04_Actos_Subastas.
32. **Rotula las versiones en la descripción.** Si un acto revisa obligaciones de otro, empieza
    `descripcion_obligacion` con "[Revisión de NNNNN] …"; la fila sustituida se identifica como
    "[Histórica; modificada por NNNNN] …" en revisión (no se edita aquí la fila anterior).
33. **Secuencia histórica.** Relaciona originales, recursos, modificaciones, renovaciones, cesiones y
    cierres con `acto_relacionado`. Un bloque o un valor sustituido no se suma como simultáneo al que
    lo reemplaza.

## I. Correcciones de la revisión de la v4 (Oscar, 23/11/2026)

34. **Permiso = autorización de origen, no solo expediente.** Un mismo expediente puede tener varias
    autorizaciones distintas (11083: la temporal de 02573/2010 y la de 02261/2011). En `acto_relacionado`
    indica el acto que otorgó la autorización que se prorroga o modifica, según el texto, no el último
    acto del expediente.
35. **Ámbito territorial de cada bloque.** Para cada segmento llena `ambito_geografico` (Nacional,
    Nacional con exclusiones, Departamental o Municipal), `territorios_incluidos` y
    `territorios_excluidos` con los nombres que escribe el acto (separados por "; "). Si el acto limita
    el bloque a un territorio, en excluidos escribe "No aplica: autorización limitada a <territorio>".
    Si el mismo rango tiene frecuencias distintas por territorio (Antioquia y resto del país), son
    segmentos distintos. Si el acto no dice el ámbito, déjalo en null: vacío significa pendiente, no
    Nacional. Una adición territorial (Bogotá en 02912/2012) es un segmento propio con sus fechas.
36. **Expedición, ejecutoria y período son fechas distintas.** En una prórroga, `inicio_permiso` y
    `fin_permiso` son las del período que el acto señala expresamente ("del 20 de agosto al 11 de
    septiembre de 2011"); el código separa el inicio de la autorización original.
37. **La constancia debe ser de este acto.** Un PDF puede traer al final la constancia de firmeza de
    otro acto (el PDF de 01204/2012 trae la de 00329/2013). Registra `fecha_ejecutoria` solo si la
    constancia nombra el número de ESTE acto; si es de otro, déjala en null y dilo en `dudas`.
38. **Prórroga por remisión.** Si la prórroga no repite los rangos y remite a las condiciones del acto
    original, deja los segmentos vacíos: el código hereda los bloques del acto original.
39. **Varios importes en un acto.** Si el acto fija valores separados (prórroga + adición territorial)
    sin total, pon cada importe en `observaciones` con su concepto y deja el total en null: el código lo
    suma una sola vez por acto.
40. **Un acto con dos efectos.** Si el acto prorroga el permiso y además adiciona el uso del mismo bloque
    en otro territorio ("adicionar al permiso … el uso del mismo en la ciudad de Bogotá, por el período …"),
    son dos filas: la prórroga y la adición, cada una con su territorio y su período. El valor económico
    va una sola vez, en la primera fila. Si el acto se contradice entre letras y números, se toma el
    valor en letras y se anota (02912/2012).
41. **Fin incierto.** Si el permiso vence "en tal fecha o cuando ocurra otra cosa, lo que ocurra
    primero" y el acto siguiente no empieza al día siguiente de esa fecha, `fin_estado_exclusivo` queda
    en blanco con nota: no se sabe cuándo terminó (00329/2013). Un acto que aplica en otro territorio no
    cierra el estado anterior. Si el acto excluye "los municipios de X señalados en el artículo 1" sin
    repetirlos, la lista se toma del acto al que remite (1204 y 1939 de 2012 → 2261 de 2011).
