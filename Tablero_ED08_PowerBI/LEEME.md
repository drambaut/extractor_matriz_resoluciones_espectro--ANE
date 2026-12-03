# Tablero ED08 en Power BI

Proyecto de Power BI (formato PBIP) del tablero de la matriz de campos ED08. Tiene 8 páginas:
- las 3 del tablero de seguimiento que Oscar vio y le gustó;
- 5 vistas de su propuesta (sección 5 de `ED08_Proyecto_y_tableros_v6`), con su mismo diseño.

| Página | Responde | Origen |
|---|---|---|
| Resumen | ¿Cuánto se ha procesado? Actos, registros, obligaciones, subastas | Nuestro tablero |
| Inicio | ¿Cuánto está asignado a la fecha de corte, qué vence primero y cómo se reparte por banda y titular? | Vista 1 de Oscar |
| Bandas IMT | ¿Cuánto hay asignado en cada banda y modo? | Vista 2 de Oscar |
| Bloques | ¿Dónde está cada bloque, de quién es y qué acto lo respalda? | Vista 3 de Oscar |
| Operadores y topes | ¿Cuánto tiene cada operador frente al tope vigente? | Vista 4 de Oscar |
| Espectro y subastas | ¿Qué se adjudicó en cada subasta y por cuánto? | Nuestro tablero (cubre la vista 5) |
| Línea de tiempo | ¿Cómo evolucionaron los actos desde 1994? | Vista 7 de Oscar |
| Contraprestación y obligaciones | ¿Cuánto es pecuniario y cuánto obligaciones de hacer? | Nuestro tablero |

**Diseño de las vistas de Oscar.**
- El fondo de cada página es su propio boceto, sin las cifras de ejemplo, las etiquetas de estado ni los marcadores 1-2-3.
- Encima van los gráficos de Power BI, en la misma posición.
- La barra azul de arriba sirve para navegar.
- La fecha de corte está sincronizada entre estas páginas.

**Solo datos reales.** Las vistas usan las hojas 01, 02, 03, 05 y 09 de la matriz. No se usan:
- la hoja 11, porque la propia matriz la marca como «ejemplo estático sin verificar»;
- la hoja 12 (canalización), porque está marcada como «datos de prueba»;
- el MAEER, porque no está en la matriz.

Lo que dependía de ellos se omitió; ver «Lo que no se incluyó» al final.

## Qué se necesita

- **Power BI Desktop en Windows** (gratis). No se necesita licencia Pro ni Premium para construirlo ni para abrirlo.
- El archivo de datos: `MatrizCampos_ED08_v5.xlsx` (la matriz). El resumen de la entrega ya no se usa.

## Cómo abrirlo

1. **Abre la matriz v5 en Excel y guárdala.** El extractor escribe las hojas 01 y 02 pero no calcula las fórmulas de la hoja 03, y Power BI lee los valores que Excel dejó guardados.
2. Copia esta carpeta completa al equipo con Windows.
3. Copia la matriz a `C:\ED08\`. Si prefieres otra carpeta, sigue con el paso 4 y cambia las rutas en el paso 6.
4. Abre `Tablero_ED08.pbip` con Power BI Desktop.
   - Si Desktop no reconoce el archivo, activa en **Archivo › Opciones › Características de versión preliminar**: "Opción para guardar proyectos de Power BI (.pbip)" y "Almacenar informes con el formato de metadatos mejorado (PBIR)". Reinicia Desktop.
5. El tablero abre sin datos, porque el proyecto no guarda copia de los datos.
6. Si los Excel no están en `C:\ED08\`, ve a **Inicio › Transformar datos › Editar parámetros** y cambia:
   - `RutaMatriz`: ruta completa de la matriz.
7. Haz clic en **Inicio › Actualizar**. Si Power BI pregunta por los niveles de privacidad, elige **Organizacional**.
8. Guarda. Para entregar un solo archivo, usa **Archivo › Guardar como › .pbix**.

## Cómo se leen las páginas de espectro

- **Fecha de corte.** Arriba a la derecha. Por defecto es hoy. También se puede elegir el 31 de diciembre de cualquier año desde 1994.
- **Registrado vigente.** Cuenta un estado de espectro (hoja 03, tratamiento «Estado») solo si cumple las dos condiciones:
  - su `inicio_estado` está acreditado y es anterior o igual al corte;
  - su fin efectivo es posterior al corte.
- **Vigencia por verificar.** Es un estado sin `inicio_estado`. No se suma, pero se muestra aparte.
- **Sin duplicar.** Un mismo bloque (operador, banda y frecuencias) se cuenta una vez, aunque esté en dos territorios o en dos filas.
- **Validado.** Es solo lo que tiene `estado_revision` = Validado. La guía de la matriz dice que solo eso aporta a la tenencia confirmada. El resto está «en revisión».
- **Topes.** La regla aplicable es la de la hoja 09_Reglas_Topes más reciente a la fecha de corte. Hoy es el Dec. 984/2022: bandas bajas 50, medias 100 y medias altas 100 MHz.
  - Las reglas siguen «Pendientes» de verificar, así que el margen no es confirmado.
  - La propuesta de nuevos topes (65 / 140 / 100) solo está en el ejemplo sin verificar de la hoja 11; por eso no se muestra.
- **Franjas de bloques.** Cada banda se dibuja de la frecuencia más baja a la más alta de los bloques registrados en la matriz. No es la canalización oficial, que no está verificada.
  - Color de titular: bloque vigente al corte.
  - Crema: bloque sin fecha de inicio (vigencia por verificar).
  - Gris: sin bloque registrado vigente.

## Cómo comprobar que cargó bien

Con la matriz al 23/11/2026, sin filtros y con corte «Hoy»:

| Página | Indicador | Valor esperado |
|---|---|---|
| Inicio | MHz asignados (registrados vigentes) | 240 MHz |
| Inicio | Próximo vencimiento | 20 may 2029 · TIGO · 1900 MHz |
| Operadores y topes | Bandas bajas (Dec. 984/2022, tope 50) | CLARO 25, UT TIGO-MOVISTAR 20 |
| Operadores y topes | Bandas medias altas (tope 100) | UT TIGO-MOVISTAR 80 |
| Bloques | Titulares con bloques vigentes en las franjas | Claro, Tigo, UT Tigo-Movistar y Movistar |
| Línea de tiempo | Subtítulo | 242 actos de la matriz (2009–2025) e hitos de proceso |

Estas cifras salen de la hoja 03 de la v5, recalculada en Excel. Las asignaciones 4G de 2013 aún no tienen constancia de ejecutoria: cuentan como «vigencia por verificar», no como vigentes.

## Cómo está armado

**Modelo.** Power Query lee directamente la matriz (hojas 01, 02, 03, 05 y 09). No hay que preparar nada a mano.

| Tabla | Origen | Una fila por |
|---|---|---|
| Actos | 01_Ingreso agrupada por `id_acto` | acto administrativo |
| Ingreso | 01_Ingreso | registro de permiso |
| Obligaciones | 02_Obligaciones_Hacer | obligación |
| BaseCalculada | 03_Base_Calculada | registro, con fechas efectivas, territorio y soporte |
| Subastas | 05_SubastasEspectro | adjudicación |
| ReglasTopes | 09_Reglas_Topes | regla de tope |
| Operadores, Bandas, BandaEspectro | calculadas | operador / banda |
| Cortes, Anios, EstadoCorte | calculadas | fecha de corte / año / categoría |
| Franja, FranjaSeccion | calculadas desde BaseCalculada | posición de la franja de cada banda (120 por banda) / tramo |
| BandaModo | calculada desde BaseCalculada | banda y modo (FDD/TDD) |
| OpCat1, OpCat2, OpCat3 | calculadas desde BaseCalculada | operador (una tabla por categoría de tope, para saber qué gráfica se tocó) |
| Hitos | BaseCalculada, ReglasTopes y Subastas | acto, regla de tope o subasta en la línea de tiempo |

**Relaciones.**
- Operadores y Bandas filtran a Ingreso (cada registro) y a Subastas. Ingreso y Actos se filtran en las dos direcciones: un acto aparece al filtrar por un operador o una banda si alguno de sus registros lo tiene. Actos filtra a Obligaciones, e Ingreso a BaseCalculada.
- BandaEspectro filtra a BaseCalculada y a Franja.
- En todas las páginas el operador y la banda se toman de cada registro, no de la primera fila del acto. Un acto con dos operadores cuenta en la barra de cada uno.
- Los segmentadores se filtran entre sí: cada lista solo muestra los valores que tienen datos con los demás filtros de la página (filtro de visual con una medida mayor que 0: `Total actos`, `Adjudicaciones`, `Datos espectro` o `Registros del historial`, según la página).

**Reglas de cálculo de las páginas de seguimiento.** Son las mismas del mockup:
- Cada acto toma el operador, la acción, el aspecto y el estado de su primera fila en 01_Ingreso.
- La contraprestación solo se cuenta en actos que otorgan o renuevan, una vez por acto.
- "Por desagregar" = total − pecuniaria − obligaciones de hacer.

**Diseño.**
- El encabezado ANE, los títulos, las tarjetas y los paneles son una imagen de fondo por página, generada del mockup `Tablero_ED08_PowerBI_mockup.html`. Los gráficos de Power BI van encima.
- Para cambiar un título o un rótulo hay que editar el mockup y regenerar:
  1. `_generador/render.sh`
  2. `python _generador/gen.py <carpeta>`
  3. `_generador/validar.py`
- Ojo: el informe ya tiene cambios hechos a mano (en Desktop y después) que el generador no conoce. Por ejemplo, el fondo del Resumen se editó para dejar 2 gráficas abajo, no 3. Si se corre `gen.py` otra vez, esos cambios se pierden.

## Cuando llegue un lote nuevo

1. Reemplaza los dos Excel. Si cambian de nombre, actualiza los parámetros.
2. Abre la matriz en Excel y guárdala, para que la hoja 03 quede calculada.
3. Haz clic en **Actualizar**.

## Limitaciones conocidas

- Las cifras de espectro son de la matriz, en revisión. No reemplazan las cifras oficiales del MAEER, que la propuesta usa en la Vista 1.
- El ámbito territorial está lleno solo donde el acto lo dice con una fórmula reconocible. El resto queda en blanco, que significa pendiente, no Nacional.
- La lista de bloques muestra filas, no la franja gráfica por frecuencia del boceto de Oscar. Esa franja necesitaría un visual personalizado.
- Power BI usa la fuente Segoe UI. "Por desagregar" se ve en gris liso.
- No se pudo abrir en Power BI Desktop durante la construcción (se armó en Mac). Los archivos del informe se validaron contra los esquemas oficiales de Microsoft y las fórmulas contra el modelo. Si al abrir aparece un error, anota el mensaje y la página.

## Lo que no se incluyó (no hay datos reales en la matriz)

| Vista | Elemento del boceto de Oscar | Por qué no está |
|---|---|---|
| Inicio y Bandas IMT | Remanentes, total por banda, % asignado, canalización, comparación con mayo de 2024 y tarjetas del MAEER | Dependen de la canalización (hoja 12, datos de prueba) o del MAEER, que no está en la matriz |
| Inicio y Bandas IMT | Filtro «Alcance» | Sin canalización no hay «todas las bandas» frente a «bandas con asignación» |
| Inicio | Pestaña «Titular» del resumen | El resumen cambia con la banda elegida; el titular filtra la página |
| Bloques | Diferenciar «no asignado o devuelto» de «sin registro en la matriz» | Se necesita la canalización oficial; se muestra como «sin bloque registrado vigente» |
| Bloques, Línea de tiempo y Topes | Botones «Abrir acto de soporte» | Los PDF no están en una ubicación compartida; el acto y la página se muestran como texto |
| Operadores y topes | Escenario «+ Propuesta» (65 / 140 / 100) | Solo está en el ejemplo sin verificar de la hoja 11 |
| Línea de tiempo | Filtros Banda, Titular y Proceso; hitos «1994 · Concesiones», Ley 1341, D. 1078 y Ley 1978 | El número de cada círculo no se puede recalcular con esos filtros; las leyes y la concesión de 1994 no están en la matriz |
| Planeación | Vista completa | Necesita la canalización (hoja 12, datos de prueba) para saber qué está libre |

**Para regenerar las vistas de Oscar:** `python _generador/vistas_oscar.py <proyecto_origen> <proyecto_salida> <pdf_de_Oscar> <carpeta_con_elementos.json>`. Parte del proyecto corregido a mano y no lo pisa. No uses `gen.py`: borraría los cambios hechos en Desktop.
