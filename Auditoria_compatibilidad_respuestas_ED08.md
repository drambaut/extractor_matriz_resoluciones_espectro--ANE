# Auditoría de compatibilidad de las 205 respuestas guardadas de Gemini

Fecha: 20/11/2026. Alcance: **solo lectura**.
- No se llamó a Gemini y no se ejecutó OCR ni ningún lote.
- No se modificaron `extractor/salidas/`, las matrices v3 y v4, los prompts ni el mecanismo de reutilización.
- Se comprobó con huellas SHA-256, antes y después de la auditoría, que ningún archivo de `salidas/` ni de las matrices cambió.

**Cómo leer las cifras.** **[medido]** = calculado sobre los archivos reales. **[inferido]** = deducido de fechas, del esquema de las respuestas y del código, porque no hay una fuente directa.

**Archivos de detalle**
- `Auditoria_respuestas_ED08/auditoria_respuestas.csv`: una fila por respuesta, con categoría, razones, revisión, campos afectados y comparación con la v3. Se abre en Excel con separador `;`.
- `Auditoria_respuestas_ED08/auditoria_respuestas.json`: el mismo contenido en JSON.
- `extractor/scripts/auditar_respuestas.py`: el script de auditoría, que se puede volver a correr. Es de solo lectura.

---

## Resumen

| Categoría | Respuestas | Documentos para los que es la mejor respuesta disponible |
|---|---|---|
| **Compatible** | **144** | 144 |
| **Parcialmente reutilizable** | **57** (21 de ellas redundantes) | 36: 35 actos ya revisados en la v3 y 1 caso H.30 |
| **Incompatible** | **4** | 1, también presente en la v3 y hoy bloqueado por ilegible |
| Total | 205 | 181 PDF distintos |

[medido]

**Conclusiones principales**

1. **Las 104 respuestas que la caché estricta habría descartado se reparten así:**
   - **43 son compatibles.** Tienen las instrucciones actuales y el texto que se les envió coincide con el que se enviaría hoy.
   - **61 son de versiones anteriores, y las 61 son de la carpeta `10_2024_2025_Otros`**, el piloto de octubre. 57 de ellas corresponden a actos que **ya están en la v3 revisada por Oscar**. Las otras 4 son las 3 de esquema plano y el caso 0597/2014 [medido].
2. **Ningún documento necesita volver a Gemini para completar la matriz** [medido]:
   - Los 35 actos cuya mejor respuesta es antigua ya están en la v3. Sus filas están protegidas y el extractor no las vuelve a escribir.
   - Las respuestas antiguas solo alimentan `complementos_propuestos.csv`.
   - Volver a extraerlos costaría ~61 llamadas (~1,9 millones de tokens, con la media del lote actual de 31.477 tokens por llamada) sin cambiar ninguna celda [inferido].
3. **Que cambie la versión del prompt no invalida la extracción completa** [medido].
   - En 21 pares de re-extracciones del mismo PDF con versiones distintas, la **identificación del acto** coincidió 21/21 (número, fecha y acción). Los **rangos de frecuencia** coincidieron 20/21 y el **total COP** 20/21.
   - Lo que sí cambia con las instrucciones son los campos de interpretación que después reguló Oscar (sección H):

     | Campo | Pares que coinciden |
     |---|---|
     | `aspecto_afectado` | 16/21 |
     | número de obligaciones | 13/21 |
     | expedientes por bloque | 19/21 |
     | ejecutoria | 19/21 |

4. **Solo 3 casos requieren revisión humana.** Ver la sección 5.

---

## 1. Qué cambió entre versiones

**Limitación.** El extractor no guardaba el texto de las instrucciones anteriores: solo una huella de 6 caracteres (`version_instrucciones`), y la carpeta no es un repositorio git. Por eso no se puede comparar línea por línea el texto de los prompts. Los cambios se reconstruyen con tres fuentes:
- el **esquema** que trae cada respuesta [medido];
- sus **fechas** [medido];
- las fechas de modificación del código y las reglas de la sección H [inferido].

| Versión | Respuestas | Periodo | Esquema de la respuesta | Texto enviado | ¿Reglas H de Oscar? |
|---|---|---|---|---|---|
| `d3db9b` | 1 | 19/10, 13:04 | **Plano**: los datos del permiso están en el acto; sin lista de permisos ni bloques; sin `fecha_efectos` | Completo | No |
| `36fc85` | 2 | 19/10, 15:17–15:43 | Plano, como el anterior; obligaciones sin `naturaleza` ni `paginas_tabla` | Completo | No |
| `d28403` | 13 | 19/10, 16:23–17:07 | **Permisos y bloques** (estructura actual); sin `acto_general_subasta`; obligaciones sin `naturaleza` ni `paginas_tabla` | Completo | No |
| `10d638` | 34 | 19/10 22:10 – 20/10 09:21 | Como el anterior, ya con `paginas_tabla` | Completo | No |
| `8ac56e` | 5 | 20/10, 16:40–16:48 | Igual a `10d638` | Completo | No |
| `3524ee` | 6 | 12/11 | Igual a `10d638` | Completo | No |
| **`3b72eb` (actual)** | 144 | 19/11 11:09 – 20/11 03:37 | **Esquema actual completo**: `acto_general_subasta` (H.31) y `naturaleza` de las obligaciones (H.26) | 139 con texto reducido y bloque de pistas; 5 con texto completo | **Sí** |

[medido, salvo la columna de reglas H, que es inferida: `convenciones_matriz.md`, que contiene la sección H, se modificó el 19/11 a las 10:45, antes de la primera respuesta `3b72eb`]

**Dentro de `3b72eb`, la huella de las instrucciones no cambió**, pero el 19/11 a las 15:40 se modificaron `preproceso.py` y la forma de armar el texto enviado. Para las 43 respuestas anteriores a ese cambio se recalculó el texto reducido con el código actual y se comparó con el que guardó cada respuesta:
- **38 coinciden exactamente**: mismas páginas completas, extractos, omisiones y proporción.
- Las **5 restantes** se enviaron con el texto completo, sin reducción ni pistas. Es decir, Gemini vio *más* contexto, no menos.
- Lo único que no se puede comprobar es el **bloque de pistas por reglas** de esas 38. Son ~265 tokens que no son evidencia: la respuesta se verifica contra el PDF, no contra las pistas.

[medido]

**¿Afectan estos cambios la validez de las extracciones?**
- **Cambio de esquema** (estructura plana → permisos y bloques): sí. Las 3 respuestas planas no se pueden usar con el código actual.
- **Campos agregados** (`acto_general_subasta`, `naturaleza`): parcialmente.
  - Sin la marca de subasta, el acto se trataría como individual. Ninguna de las 57 respuestas afectadas tiene un título que hable de subasta o proceso de selección [medido].
  - Sin `naturaleza`, una obligación se trataría como compromiso. Python solo corrige los "Reconoc…". Afecta a 31 respuestas [medido].
- **Reglas H de Oscar**: afectan los campos que solo Gemini puede aplicar. Son el expediente por bloque (H.23), la situación de bloques citados (H.24), la naturaleza (H.26), el rótulo de versiones (H.32) y la marca de subasta (H.31).
  - Las demás reglas H las vuelve a aplicar Python en cada corrida sobre cualquier respuesta: plazo ≠ cantidad, ejecutoria frente a expedición, valores solo en otorgamientos y renovaciones, número frente a nombre del archivo, y bloque reproducido sin cambio en el encadenador.
- **Texto reducido o pistas**: sin efecto comprobado en las 43. El texto coincide, o fue más completo.

---

## 2. Qué se verificó en cada respuesta

1. **Correspondencia con el PDF.**
   - Se busca el md5 completo entre los 445 PDF de `Datos/`, incluidas las combinaciones de acto y soportes con el mismo agrupamiento del lote.
   - Se comparan el nombre, el número de páginas y si es escaneado.
   - Resultado: **las 205 corresponden a un PDF existente**, con el mismo número de páginas [medido].
2. **Integridad.** Estructura, esquema actual y campos faltantes.
3. **Evidencias.** Se aplica el **verificador actual** al texto del PDF. En los escaneados se usa la transcripción OCR ya guardada (104 archivos), sin ejecutar OCR nuevo. Se mide:
   - las citas que no aparecen;
   - los valores sin cita o fuera de su cita;
   - la identificación del acto.
4. **Reglas actuales.** Se construyen las filas con `construir_registros` vigente (sin escribirlas) y, si el acto está en la v3, se comparan los campos que se pueden comparar antes del encadenamiento.
5. **Condiciones de extracción.** Versión de instrucciones, si la respuesta es anterior a las reglas H y si el texto enviado coincide con el actual.

**Criterio de clasificación (explícito)**
- **Incompatible:**
  - no hay un PDF con ese contenido; o
  - la estructura es de un esquema abandonado; o
  - el número del acto no aparece en ninguna parte del PDF; o
  - ≥ 50 % de las citas no aparecen en el PDF; o
  - las reglas actuales no pueden procesarla.
- **Parcialmente reutilizable:** corresponde al PDF y tiene la estructura actual, pero se generó con instrucciones anteriores (sin reglas H), o le faltan campos del esquema actual, o el texto enviado difiere del actual.
- **Compatible:** instrucciones actuales, texto enviado igual al actual (o completo), esquema completo y correspondencia comprobada.
  - Las marcas de revisión de campos concretos ("revisar" o "aviso") **no** cambian la categoría: una extracción nueva las tendría igual, y ya van a la revisión normal de la matriz.
- **No se declaró incompatible ninguna respuesta solo por la versión del prompt, ni compatible solo por tener un JSON con el formato esperado.**

**Ajuste hecho durante la auditoría.** Con un criterio inicial, 8 respuestas `3b72eb` quedaban incompatibles porque la cita del número del acto no aparecía literal. Al revisarlas una por una:
- en las 8 el número **sí está en el texto** y coincide con el nombre del archivo;
- en escaneados y sellos, Gemini armó la cita juntando líneas que el OCR separa (por ejemplo, "RESOLUCIÓN NUMERO" y ": 0000884" en líneas distintas).

Desde ese ajuste, una cita no literal con el valor presente en el PDF se trata como **nota de campo**, y se manda a revisión humana si además contradice el nombre del archivo.

---

## 3. Resultado por categoría

### 3.1 Compatibles: 144 (todas `3b72eb`)

| Subgrupo | Respuestas | Condición |
|---|---|---|
| Condiciones verificadas por completo | 101 | Generadas después del último cambio del texto enviado; texto reducido igual al actual |
| Texto reducido igual; pistas no verificables | 38 | Anteriores al cambio de las 15:40 del 19/11 |
| Texto completo, sin reducción ni pistas | 5 | Gemini vio todo el documento |

[medido]

**Notas de campo (no cambian la categoría):**
- 8 citas del número no literales, con el número presente en el PDF;
- 1 cita de fecha no literal que coincide con el nombre del archivo.

**Revisión de campos concretos.** Las citas que no aparecen son marcas normales del verificador:
- 99 respuestas no tienen ninguna;
- 37 tienen menos del 10 %;
- 8 tienen entre el 10 % y el 25 %.

Todas van ya marcadas "revisar" en la matriz [medido].

**Revisión humana:** 2 (sección 5).

### 3.2 Parcialmente reutilizables: 57 (todas de octubre a noviembre, carpeta 10)

| Razón | Respuestas |
|---|---|
| Sin marca `acto_general_subasta` (se asumiría acto individual) | 57 |
| Instrucciones anteriores, sin reglas H | 57 (`10d638` 34 · `d28403` 12 · `3524ee` 6 · `8ac56e` 5) |
| Obligaciones sin `naturaleza` | 31 |

[medido]

**Qué se puede reutilizar y qué no:**
- **Reutilizable** (estable entre versiones y verificado contra el PDF): tipo, número, fecha y acción del acto; razón social; rangos de frecuencia; contraprestación total.
- **A revisar o confirmar** antes de usar: expediente por bloque (H.23), situación de los bloques (H.24), aspecto afectado, obligaciones (naturaleza, cantidad frente a plazo, versiones; H.25, H.26 y H.32) y ejecutoria.

**Documentos afectados:**
- **21 son redundantes**: el mismo PDF tiene otra respuesta igual o mejor.
- Quedan **36 documentos** cuya mejor respuesta es parcial:
  - **35 actos ya están en la v3**, con 95,3 % de coincidencia en los campos comparables [medido]. Se listan en el anexo A.
  - **1 no está en la v3 bajo ese identificador**: el PDF "Res 0597 del 27 de marzo de 2014", que contiene el acto 598 (caso H.30, ver sección 5).

La coincidencia con la v3 es en parte circular: la v3 se construyó desde la entrega de Daniel, que salió de estas mismas respuestas. Las diferencias corresponden a las correcciones de Oscar: `aspecto_afectado` 11, expediente 9, `inicio_permiso` 9, `accion_acto` 5, `referencia_cctr` 5.

### 3.3 Incompatibles: 4

| Respuesta | Versión | Razón | ¿Se pierde algo? |
|---|---|---|---|
| Res 2081 del 30 de julio de 2018 | `d3db9b` | Esquema plano abandonado | No: el mismo PDF tiene una respuesta `10d638` parcial, y el acto está en la v3 |
| Resolución MinTIC 03675 del 2025 | `36fc85` | Esquema plano abandonado | No: hay una respuesta `3524ee` parcial, y el acto está en la v3 |
| Resolución número 02449 de 2024 | `36fc85` | Esquema plano abandonado | No: hay una respuesta `8ac56e` parcial, y el acto está en la v3 |
| Res 0598 del 27 de marzo de 2014 | `d28403` | Ninguna cita aparece en el texto actual: el número del acto no aparece en el PDF, y no se puede comprobar ninguna cita | No: el escaneo está **bloqueado por ilegible** (13 % de palabras reconocibles), y Oscar lo registró manualmente en la v3. La respuesta salió de una transcripción distinta a la que hay hoy |

[medido]

---

## 4. Verificable automáticamente y revisión humana

| | Respuestas |
|---|---|
| Clasificación decidida por controles automáticos | 202 |
| Requieren revisión humana | 3 |

En los 4 incompatibles el motivo es automático (esquema o citas ausentes). El caso 0598 coincide además con un documento que ya está en revisión manual por ilegible.

---

## 5. Casos para revisión humana

| PDF | Categoría | Qué revisar |
|---|---|---|
| Resolucion 2312 del 01 de septiembre de 2014 | Compatible | **Fecha del acto.** Gemini leyó el 11/09/2014 (la cita OCR dice "E11 SEP 2014") y el nombre del archivo dice el 01/09. Hay que confirmar en la imagen del PDF |
| Resolución 1081 del 29 de junio de 2018 | Compatible | **Número del acto.** El contenido es la 1801/2018, no la 1081 que dice el nombre. El lote ya lo trató como el mismo acto que la 1801. Hay que confirmar que el nombre del archivo es un error de digitación |
| Res 0597 del 27 de marzo de 2014 | Parcialmente reutilizable | **Caso H.30, nombres intercambiados.** La respuesta identifica el acto 598, sin fecha, y el escaneo está bloqueado por ilegible. Oscar ya resolvió 0597 y 0598/2014 en la v3. Hay que confirmar que no se use esta respuesta |

[medido]

---

## 6. Implicaciones para decidir la reutilización (sin implementar)

1. **Las 144 compatibles se pueden reutilizar tal cual, sin cuota.** El criterio de la caché por etapas debería ser "mismas instrucciones + texto reducido comprobado igual", **no** la fecha de generación. Con la regla por fecha que se había planteado, se habrían descartado 43 respuestas válidas.
2. **Las 57 parciales no necesitan Gemini.** Sus actos están en la v3, que prevalece y está protegida. Lo coherente es conservarlas como fuente de *complementos* marcados "reglas anteriores", y **nunca** escribirlas en las hojas 01 y 02. Volver a extraerlas solo serviría para obtener complementos con las reglas actuales: ~35 llamadas por los actos no redundantes [inferido]. Es una decisión del equipo, no una necesidad técnica.
3. **Las 4 incompatibles no requieren acción.** No hay pérdida de información.
4. **Cuota necesaria para dejar la matriz igual de completa que hoy: 0 llamadas.** La cuota disponible conviene reservarla para los ~229 PDF que nunca se han procesado (ver el diagnóstico Python/Gemini).
5. **Recomendación sobre el registro de versiones.** Guardar el texto completo de las instrucciones cada vez que cambie su huella. Hoy no hay forma de saber exactamente qué decía un prompt anterior, y esta auditoría tuvo que reconstruirlo por inferencia.

---

## Anexo A. Actos cuya mejor respuesta es parcial (los 35 están en la v3)

Coincidencia con la v3 en los campos comparables [medido]:

| Coincidencia | Actos |
|---|---|
| 100 % | 0884/2015 · 3512/2017 · 0978/2018 · 2081/2018 · 2082/2018 · 0010/2022 · 1129/2022 · 01053, 01055, 01056, 02200, 02449, 02657, 02658, 03316, 03521, 05070, 05193, 05194 y 05572 de 2024 · 01135, 01921, 02412, 02615 y 03703 de 2025 |
| 96 % | 04366/2025 · 03016/2025 |
| 92 % | 2068/2018 · 04480/2025 · 04598/2025 |
| 89 % | 03675/2025 |
| 87 % | 05297/2024 |
| 85 % | 04362/2025 · 04781/2025 |
| 83 % | 03046/2024 |

El detalle por campo de cada acto está en `auditoria_respuestas.csv`, columna `v3_diferencias`.
