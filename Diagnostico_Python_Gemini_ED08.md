# Diagnóstico: reparto de trabajo entre Python y Gemini en el extractor ED08

Fecha: 20/11/2026. Alcance: solo lectura. No se modificó código, prompts, reglas ni matrices, no se ejecutaron lotes y no se llamó a Gemini.

**Fuentes revisadas**
- Código: `extractor/src/*.py` y `extractor/scripts/*.py`.
- Instrucciones: `extractor/prompts/extraccion_acto.md` y `extractor/prompts/convenciones_matriz.md`, incluida la sección H de Oscar.
- Matriz base `MatrizCampos_ED08_v3.xlsx`: hojas 01, 02, 04, 05, 06, 07 y 08.
- Datos de ejecución:
  - los 205 resultados guardados en `extractor/salidas/json/`;
  - los registros de `extractor/salidas/logs/`;
  - un recuento de los PDF de `Datos/`.

**Cómo leer las cifras.** Cada cifra está marcada como **[medido]** (calculada sobre archivos reales) o **[estimado]** (proyección con supuestos explícitos). Las mediciones del lote más reciente usan la versión de instrucciones `3b72eb`: 144 documentos, del 19 al 20/11/2026, 94 de ellos escaneados con OCR.

---

## Resumen ejecutivo

1. **Sí hay extracción duplicada, pero su peso en tokens es pequeño.**
   - Las reglas de Python detectan datos y los envían a Gemini como *"DATOS DETECTADOS POR REGLAS"*. Gemini los vuelve a extraer completos, con su cita.
   - Ese bloque mide ~800 caracteres, unos **265 tokens por llamada, ≈1 % de la entrada** [medido].
2. **El principal problema de ese bloque es la calidad, no el costo.**
   - La regla que detecta el encabezado (número y fecha del acto) toma con frecuencia una **resolución citada como antecedente**.
   - En las 62 discrepancias entre esa regla y Gemini, la regla estaba equivocada en 59 y Gemini acertó en las 62. La comprobación se hizo contra el nombre del archivo [medido].
   - **Esto descarta pasar `numero_acto` y `fecha_acto` a Python como fuente principal.**
3. **Las duplicaciones reales con efecto están en otros cuatro puntos:**
   - a) Gemini calcula datos que Python ya deriva y sobrescribe: sigla del operador (146/146 coinciden [medido]) y emparejamiento FDD.
   - b) El prompt le explica a Gemini reglas de campos que solo calcula Python: identificadores, `inicio_estado`, `fin_estado_exclusivo` y 14 filas del diccionario. Son ≈2.000–2.900 tokens por llamada (8–12 % de la entrada). Sumando P2-P4, ≈2.700–3.600 tokens, **11–15 % de la entrada** [estimado].
   - c) Gemini devuelve información que nadie usa: actos "citados", que son el 43 % de `actos_relacionados`, y el título completo del acto. Son ≈10–12 % de la salida visible [medido].
   - d) **Llamadas completas a Gemini sobre actos que ya están en la v3 protegida.** Esas respuestas solo alimentan `complementos_propuestos.csv`.
4. **Hay mucho más ahorro en las llamadas que en los tokens.**
   - Hay 229 PDF únicos sin resultado guardado [medido].
   - En 48 de ellos (21 %), el nombre del archivo es exactamente el `archivo_pdf` de una fila de la v3 [medido]. Procesarlos no escribe nada en la matriz.
   - Con la cuota gratuita, el límite real son las solicitudes por día (~20 por modelo y por día según el README), no los tokens.
5. **Los costos fijos dominan.**
   - Las instrucciones fijas son ≈10.100 tokens por llamada, ≈41 % de la entrada media [medido por regresión].
   - El razonamiento interno de Gemini (3.880 tokens de media) supera la salida visible (3.306 de media) [medido].
   - Ninguno de los dos es duplicación, pero conviene considerarlos (ver cambio P10).

---

## 1. Funcionamiento actual y duplicidades detectadas

### 1.1 Flujo real (verificado en el código)

```
extraer_lote.py ── md5 (duplicados idénticos) ── soportes.agrupar (constancias/anexos al acto)
   │
   ├─ extractor.motivo_bloqueo   (archivo dañado / OCR ilegible; sin IA)
   ├─ extractor.hay_resultado_guardado  (caché por md5 + huella de instrucciones)
   │
   └─ proceso.procesar_documento
        ├─ extractor.extraer_documento
        │     ├─ pdf_texto.leer_pdf  /  ocr.transcribir_macos (escaneados)
        │     ├─ preproceso.reducir            → texto reducido (páginas completas, extractos literales, omitidas)
        │     ├─ preproceso.datos_deterministicos + bloque_datos → "DATOS DETECTADOS POR REGLAS" (pistas)
        │     └─ llm.generar_json(ExtraccionActo)   ← 1 llamada por documento: TODOS los campos con valor+cita+página
        ├─ verificador.verificar   → comprueba citas, valores, catálogos, coherencia; re-empareja FDD; corrige página
        └─ registros.construir_registros → filas 01/02: ids, normalizaciones, fechas derivadas, suma de tablas, reglas v3
   proceso.guardar_en_matriz
        ├─ proceso._depurar_lote   (mismo acto en dos archivos; resoluciones generales → 04, que no se escribe)
        ├─ encadenador.encadenar   (id_segmento, fechas heredadas, cierres, controles de expediente y solapamiento)
        └─ escritor_matriz.escribir_en_matriz (actos de la v3: solo complementos_propuestos.csv)
```

**Lo que hace Python antes de Gemini:**
- Detecta datos con expresiones regulares: encabezado, título, expedientes, NIT, CCTR, rangos en MHz, montos, frases de firmeza y actos citados ([preproceso.py:99-136](extractor/src/preproceso.py#L99-L136)).
- Reduce el texto que se envía ([preproceso.py:161-217](extractor/src/preproceso.py#L161-L217)).
- Los datos detectados **no se usan después**. Solo se envían como pistas ([extractor.py:195-206](extractor/src/extractor.py#L195-L206)).

**Lo que hace Gemini:**
- Devuelve el esquema completo `ExtraccionActo` ([esquema.py:91-114](extractor/src/esquema.py#L91-L114)): 11 campos del acto, 9 por permiso, 7 por bloque y 8 por obligación, cada uno con valor, cita, página y ubicación.
- Devuelve también las listas de actos relacionados, obligaciones, observaciones y dudas.

**Lo que hace Python después de Gemini:**
- Verifica sin extraer ([verificador.py](extractor/src/verificador.py)).
- Deriva y transforma ([registros.py](extractor/src/registros.py)) y encadena ([encadenador.py](extractor/src/encadenador.py)).
- Algunos valores de Gemini se **sobrescriben**:
  - emparejamiento FDD;
  - aspecto "Cierre del permiso" en bloques devueltos;
  - "Sin cambio del permiso" en bloques reproducidos;
  - cantidad que en realidad es un plazo;
  - naturaleza "reconocimiento";
  - valores económicos de actos que no son otorgamiento ni renovación.

**Observación sobre la hoja 04:**
- Hoy no se extrae ningún campo de `04_Actos_Subastas`. Gemini solo marca `acto_general_subasta`, y el acto queda en el resumen con destino 04 ([proceso.py:80-85](extractor/src/proceso.py#L80-L85)).
- El diccionario que recibe Gemini se filtra solo a las hojas 01 y 02 ([matriz.py:85](extractor/src/matriz.py#L85)).

### 1.2 Duplicidades reales

| # | Qué hace Python | Qué hace Gemini | ¿Por qué es redundante? | Cómo eliminarla | Tipo |
|---|---|---|---|---|---|
| D1 | `datos_deterministicos` detecta encabezado, título, expedientes, NIT, CCTR, rangos, montos, firmeza y actos citados, y los envía como pistas ([extractor.py:196-198](extractor/src/extractor.py#L196-L198)). | Vuelve a extraer todos esos datos con su cita. Las pistas no se usan en ninguna verificación. | **Innecesaria y con riesgo.** La regla del encabezado tomó un acto citado en 59 de 62 discrepancias [medido]. En escaneados acertó el número solo en 31 de 87 [medido]. Gemini ya recibe completas esas páginas (p. 1-2, parte resolutiva, firmas, constancias y páginas con firmeza), porque `reducir` las conserva. | Retirar el bloque del contenido enviado. Usar las mismas detecciones **después** de Gemini, como control independiente (ver P2). | Innecesaria |
| D2 | `_emparejar_fdd` vuelve a emparejar los tramos por la separación dúplex de la hoja 06 cuando no cuadran ([verificador.py:500-555](extractor/src/verificador.py#L500-L555)). | El prompt le pide emparejar por separación dúplex (sección *Segmentos* y convención B.5, con `{{SEPARACIONES}}`). | Los dos hacen el mismo cálculo y Python prevalece. Es aritmética, no interpretación. | Pedir a Gemini que liste los tramos tal como aparecen, con su situación. El emparejamiento queda solo en Python. | Innecesaria |
| D3 | `RAZON_OPERADOR` asigna la sigla esperada según la razón social ([verificador.py:69-83](extractor/src/verificador.py#L69-L83)). | Asigna la sigla con la tabla del prompt (*operador: Comcel = CLARO…*). | 146 de 146 permisos coinciden [medido]. La sigla es una función de la razón social, que sí requiere a Gemini: en una cesión, el titular es el cesionario. | Gemini devuelve solo `razon_social`. Python deriva `operador` con la tabla. Si no hay coincidencia, OTRO más *revisar*. | Innecesaria |
| D4 | Calcula `id_registro`, `id_acto`, `id_permiso`, `id_segmento`, `inicio_estado`, `fin_estado_exclusivo`, la primera fila económica y el acto relacionado "no cargado" ([registros.py](extractor/src/registros.py), [encadenador.py](extractor/src/encadenador.py)). | Recibe las reglas de esos cálculos: convenciones A.4, C.6-C.9, D.11 (cálculo), D.12, D.13 y E.16 (último punto), los pasos 1, 3 y 7 de la guía, y 14 filas del diccionario de campos que no llena. | Son instrucciones para un trabajo que Gemini no hace. Cuestan ≈3.200 caracteres de diccionario [medido] más ≈1.600 de convenciones [estimado], sin contar la guía. | Separar `convenciones_matriz.md` en reglas para la IA y documentación del código. Filtrar el diccionario a los campos del esquema. | Innecesaria (en el prompt) |
| D5 | `_id_relacionado` usa primero `permiso.acto_relacionado` y luego la lista ([registros.py:165-174](extractor/src/registros.py#L165-L174)). También envía la pista `actos_citados_resolutiva`. | Devuelve el acto relacionado por permiso **y** la lista `actos_relacionados`, con 198 entradas "citado". | Las entradas "citado" no se usan en ninguna parte: el código y `armar_resumen.py` las excluyen. Son el 43 % de la lista y ≈3,4 % de la salida [medido]. | Pedir solo relaciones jurídicas (modifica, renueva, recurso, cede, devuelve, revoca, aclara, permiso original). | Innecesaria |
| D6 | Puede detectar el título con `RE_TITULO`: lo detectó en 114 de 144 documentos y coincidió con Gemini en 104 [medido]. | Copia el título completo: 6 % de la salida, 414 caracteres por documento [medido]. | `titulo_acto` no es columna de la hoja 01. Solo alimenta un aviso (título frente a acción) y la hoja 04. | Para 01: Python extrae el título con la regla, limitada a la p. 1 tras el encabezado. Si no lo encuentra, el aviso se omite. Para 04: Gemini, en el bloque opcional (P9). | Innecesaria |
| D7 | Tiene dos o tres implementaciones de la misma detección: rangos en MHz (`preproceso.RE_MHZ` frente al patrón de `_completitud_rangos`) y "RESUELVE" (`preproceso.RE_RESUELVE`, `texto.find("RESUELVE")` en el verificador y `"RESUELVE" in texto` en soportes). | — | Las pistas y los controles pueden discrepar entre sí. Por ejemplo, `RE_MHZ` acepta "y" y "–" y el verificador no. | Un solo módulo de patrones compartido. | Local, sin costo de API |
| D8 | El escritor descarta, después de la llamada, todo acto que ya está en la v3. Solo propone complementos ([escritor_matriz.py:305-309](extractor/src/escritor_matriz.py#L305-L309)). | Extrae el acto completo. | En el historial, 63 de 202 llamadas fueron a 37 actos que hoy están en la v3 [medido]. Entre los pendientes, 48 de 229 PDF tienen el mismo nombre que un `archivo_pdf` de la v3 [medido]. | Antes de llamar, comparar con el `archivo_pdf` de la v3. Omitir o dejar en espera, con marca (P1). **Se pierden los complementos propuestos de esos actos: decisión del equipo.** | Duplica el trabajo manual de Oscar |
| D9 | `_depurar_lote` descarta el segundo archivo de un mismo acto **después** de llamar a Gemini por los dos ([proceso.py:68-98](extractor/src/proceso.py#L68-L98)). | Extrae los dos. | 11 llamadas extra por otro archivo del mismo acto. Otras 21 por re-extracciones con versiones nuevas de las instrucciones (2081/2018 se extrajo 4 veces) [medido]. | Antes de llamar, si el nombre del archivo **y** el encabezado de la p. 1 apuntan a un acto ya procesado, dejarlo en espera (no omitirlo en automático). Pasar reglas a Python (D2, D3) evita futuras re-extracciones. | Parcialmente evitable |
| D10 | `motivo_bloqueo` se ejecuta dos veces, en el lote y en `extraer_documento`. `_leer` se repite en `hay_resultado_guardado`. `tipo_soporte` abre todos los PDF candidatos. | — | Repite lecturas locales; el OCR queda en caché. | Opcional: pasar el documento leído entre pasos. | Local, menor |

### 1.3 Validaciones independientes que NO son duplicación y deben conservarse

Comprueban lo que propone Gemini con un criterio distinto, así que dan seguridad que la propia extracción no da:

- **Cita y valor:**
  - cita literal en la página indicada;
  - valor contenido en su cita;
  - pertenencia al catálogo.
- **Frecuencias:**
  - completitud de rangos de la parte resolutiva frente a los segmentos extraídos;
  - MHz declarados frente a los calculados;
  - FDD con dos tramos y TDD con uno;
  - frecuencias dentro de la banda.
- **Fechas:**
  - ejecutoria posterior a la expedición; igual a la expedición → revisar;
  - fecha de efectos igual a la expedición → descartada.
- **Valores económicos:**
  - total = pecuniaria + obligaciones de hacer;
  - valor cero → aviso;
  - valor económico en un acto que no otorga ni renueva → aviso.
- **Identificación y clasificación:**
  - número del acto frente al nombre del archivo;
  - título frente a la acción.
- **Obligaciones:**
  - plazo que no es cantidad;
  - garantía con valor;
  - naturaleza sin valor;
  - suma de la tabla frente a la cantidad;
  - valor igual al total del acto → retirado.
- **Encadenamiento:**
  - bloque registrado en otro permiso;
  - bloque reproducido sin cambio;
  - solapamiento;
  - expediente parecido a otro del mismo operador.

Además de mantenerlas, se recomienda **agregar** un control de identificación: el número y la fecha de Gemini se comparan con el encabezado *anclado* de la p. 1 y con el nombre del archivo (P2).

---

## 2. Clasificación de campos ED08

**Responsable recomendado.** Python, Gemini, Gemini + Python (Mixto) o persona. En los campos marcados con † se recomienda cambiar la asignación actual.

**Categorías:**
- **Determinístico:** Python lo obtiene con una regla inequívoca, sin interpretación.
- **Contextual:** Gemini interpreta el documento.
- **Mixto:** Gemini identifica o interpreta, y Python calcula, normaliza o transforma. Ningún dato se extrae dos veces.

### 2.1 Hoja 01_Ingreso (35 columnas)

| Campo | Cómo se obtiene hoy | ¿Duplicado? | Categoría → responsable | Justificación | Condiciones (y qué pasa si no se cumplen) | Riesgo de perder información o contexto | Evidencia para validar |
|---|---|---|---|---|---|---|---|
| id_registro | Python `REG-<año-número>-NN` ([registros.py:283](extractor/src/registros.py#L283)) | No | Determinístico → Python | Clave interna | Ninguna | Nulo | Unicidad en la copia (`escritor_matriz` 2a) |
| id_acto | Python con tipo, número y fecha ([registros.py:158-162](extractor/src/registros.py#L158-L162)) | No | Mixto → Gemini identifica · Python arma | Depende del número y la fecha correctos | Si falta el número o la fecha → `SINNUM`/`SINFECHA` y revisar | Bajo: hereda los errores de identificación | Encabezado del acto (p. 1) |
| id_permiso | Python `PER-` + expediente | No | Mixto → Gemini (expediente) · Python | Derivación pura | Sin expediente → vacío | Hereda los errores de expediente | Cita del expediente |
| id_segmento | Python lo propone y el encadenador lo reutiliza | **Sí en el prompt** (C.8 se envía a Gemini) | Determinístico relacional → Python | No sale del PDF: depende de la historia del bloque | Bloque idéntico en el mismo permiso o cesión → se reutiliza; si no, uno nuevo | Medio: un bloque reubicado abre un id nuevo (correcto según C.8) | Filas previas de la matriz |
| tipo_acto | Gemini (catálogo de 5 valores); Python lo envía como pista dentro del encabezado | Sí (pista D1) | Contextual leve → Gemini, con control de Python | La palabra del encabezado sería determinística, pero el encabezado no se detectó en 7 de 94 escaneados y pasar el campo a Python ahorraría <1,5 % de la salida | — | Bajo | Encabezado de la p. 1 |
| numero_acto | Gemini; Python quita los ceros de relleno del sello y lo compara con el nombre del archivo | Sí (pista D1) | **Contextual → Gemini**, con control de Python | La regla tomó un acto citado en 59 de 62 discrepancias [medido]. Elegir *cuál* número es el del acto exige saber qué es encabezado y qué es antecedente | Control: si el número de Gemini no coincide ni con el encabezado anclado ni con el nombre del archivo → **revisar** (hoy solo es aviso) | **Alto** si se pasara a Python | Encabezado o sello de la p. 1 |
| fecha_acto | Gemini (ISO) | Sí (pista D1) | **Contextual → Gemini**, con control de Python | Mismo problema que el número: los antecedentes de la p. 1 llevan fecha completa | Igual que `numero_acto`. No sustituir la fecha por la firma ni la notificación | **Alto** si se pasara a Python | Encabezado de la p. 1 |
| accion_acto | Gemini; Python compara con el título (aviso) | No | Contextual → Gemini | Decisión jurídica: un recurso conserva "Resuelve recurso" aunque modifique | — | — | Parte resolutiva y título |
| id_acto_relacionado | Gemini (por permiso, y la lista como respaldo); Python lo convierte en id y lo vacía si no está cargado (E.16) | Sí (D5: dos salidas más la pista) | Mixto → Gemini identifica la relación · Python la mapea | Elegir el acto *sobre el que* decide es interpretación | Con varios relacionados → el de la relación jurídica principal; si no está cargado → vacío y nota | Medio: confundir "permiso original" con "modificado" | Cita del artículo que nombra el acto |
| expediente | Gemini por bloque (H.23); pista con todos los expedientes; controles del verificador y del encadenador | Sí (pista D1) | **Contextual → Gemini**, con control de Python | Un acto puede tener varios expedientes y el bloque se asigna por el acto de origen (05297/2024) | Control nuevo: si Gemini lo deja vacío y hay **un solo** expediente en las páginas propias del acto → aviso con el candidato, nunca relleno automático | **Alto** si se pasara a Python: la regla encuentra todos, incluidos los de antecedentes | Firmas, notificación, CCTR |
| operador | Gemini con la tabla del prompt; Python verifica contra la razón social | **Sí (D3)** | **Mixto† → Gemini (razón social) · Python (sigla)** | Coinciden en 146 de 146 [medido]. Es un mapeo de catálogo | Razón social presente y en la tabla. Unión temporal y nombres nuevos → OTRO más **revisar** | Bajo, si la razón social es la del titular *tras* el acto | Cita de la razón social |
| razon_social | Gemini | No | Contextual → Gemini | Titular tras el acto (en una cesión, el cesionario), no cualquier sociedad mencionada | — | Medio: cedente frente a cesionario | Parte resolutiva |
| nit | Gemini; Python da formato y completa el dígito de verificación con la matriz | Sí (pista D1) | Mixto† (prioridad baja) → Gemini (titular) · Python localiza el NIT literal | El NIT pertenece a la sociedad. Python puede buscarlo en el documento **para la razón social que dio Gemini** | Hay más de un NIT distinto en 32 de 113 documentos [medido] → solo se toma el que corresponde al NIT conocido de esa razón social. Si no aparece literal → vacío (o la regla actual del dígito, con aviso) | Bajo con la condición; alto si se toma "el primer NIT" | Cita del NIT |
| banda | Gemini (catálogo); Python verifica que los límites estén dentro de la banda | No | Contextual → Gemini, con control de Python | Los rangos de la hoja 06 se solapan (1900: 1800-1990; AWS: 1710-2170; 2500 tiene FDD y TDD) | Python podría derivarla solo si la separación FDD identifica una sola banda. No compensa: ahorro <1 % | Medio si se derivara sin condición | Rangos y CCTR |
| duplexacion | Gemini; Python deduce FDD al emparejar (aviso) | Parcial (D2) | Mixto → Python cuando hay pareja con separación estándar · Gemini si no | El diccionario prohíbe inferirla solo por el nombre de la banda | Un solo tramo en 2500 → valor de Gemini o del CCTR; sin soporte → revisar | Bajo | Rangos y CCTR |
| inferior/superior_1_mhz | Gemini con situación (vigente, devuelto, mencionado); Python normaliza, empareja y controla la completitud | **Sí en el emparejamiento (D2)** | **Mixto† → Gemini (tramos y situación) · Python (emparejamiento y normalización)** | Saber si un rango queda asignado, sale o solo se menciona es interpretación (H.24) | Banda sin separación en la hoja 06 → no se empareja y se revisa | **Alto** si Python tomara "todos los rangos de la parte resolutiva" | Artículo 1 o anexo técnico |
| inferior/superior_2_mhz | Igual que el tramo 1 | Sí (D2) | Mixto† | Igual | TDD → vacío | Igual | Igual |
| inicio_permiso | Gemini solo si la fecha es expresa; Python: otorgamiento → firmeza; el encadenador hereda | No | Mixto → Gemini (fecha expresa) · Python (derivaciones D.11) | Las fechas de vigencia del permiso original aparecen en los considerandos | Sin firmeza acreditada → vacío (regla de Oscar) | **Alto**: vigencia del permiso anterior tomada como nueva | Artículo de vigencia y constancia |
| fin_permiso | Igual; no se calcula a partir de la duración (decisión vigente) | No | Mixto → Gemini · Python hereda | El cómputo "20 años desde la firmeza" está pendiente de verificar | Solo una duración → vacío y nota | Alto (igual que el inicio) | Artículo de vigencia |
| inicio_estado | Python, con la fecha de efectos o según la acción ([registros.py:424-433](extractor/src/registros.py#L424-L433)) | **Sí en el prompt** (D.12) | Mixto → Gemini (`fecha_efectos`) · Python | Gemini solo debe encontrar "rige a partir del…" | Efectos igual a la expedición → descartada (ya implementado) | Medio | Artículo "rige a partir de" |
| fin_estado_exclusivo | Python, encadenador | **Sí en el prompt** (D.13) | Determinístico relacional → Python | Depende del acto siguiente, no del PDF | Sin acto siguiente registrado → vacío | Medio: cierre mal atribuido si `aspecto_afectado` está mal | Acto sucesor |
| id_adjudicacion | Nadie (pendiente) | No | Mixto → Python consulta la hoja 05 con banda, operador, año y bloque | Consulta en catálogo | Solo otorgamientos por subasta, con una coincidencia única; si hay varias → vacío | Bajo | Hoja 05 y acto de adjudicación |
| archivo_pdf | Python | No | Determinístico → Python | — | — | — | — |
| pagina_soporte | Python, con páginas y ubicaciones de las citas ([registros.py:177-196](extractor/src/registros.py#L177-L196)) | No | Mixto → Gemini cita · Python verifica y arma | La página se corrige si la cita está en otra | Cita no encontrada → revisar | Bajo | Las propias citas |
| estado_revision | Python: siempre "En revisión" | No | Determinístico → Python | — | Nunca "Validado" en automático | — | — |
| responsable_revision | Vacío | No | **Persona** | El diccionario prohíbe asignarlo en automático | — | — | — |
| aspecto_afectado | Gemini; Python lo cambia a "Cierre del permiso" en devueltos y a "Sin cambio" en bloques reproducidos | No (corrección) | Contextual → Gemini, con correcciones de Python | Efecto jurídico principal, con orden de prioridad | Si cambian 2 o más de Asignación, Titular, Frecuencias o Plazo → "Varios cambios" | Alto: determina la tenencia en la hoja 03 | Parte resolutiva |
| fecha_ejecutoria | Gemini; pista con frases de firmeza; Python verifica el orden de fechas | Sí (pista D1) | **Contextual → Gemini**, con control de Python | Hay que saber a qué acto y a qué titular se refiere la constancia (D.10, H.29) | Ejecutoria anterior a la expedición → vacía; igual → revisar (ya implementado) | **Alto**: firmeza de un acto anterior citado | Constancia propia |
| referencia_cctr | Gemini; pista con la regla CCTR | Sí (pista D1) | Mixto → Gemini elige el CCTR aplicable · Python da formato | Cuando hay CCTR en el texto, Gemini lo llenó en 31 de 32 casos [medido]. Puede haber varios (03675/2025) | Varios CCTR o permisos → el de ese permiso; si es dudoso → revisar | Medio: CCTR antiguo citado | Cita con número y fecha |
| contraprestacion_total_cop | Gemini solo si este acto lo fija; Python: solo en otorgamientos y renovaciones, una vez, y total = suma | Sí (pista de montos) | **Contextual → Gemini**, con control de Python | Hay que distinguir lo que fija el acto, lo que cita, porcentajes de ingresos y versiones (H.28) | Pendiente de decidir: un recurso que revisa el total (02142/2022) hoy se descarta a notas por la regla de otorgamiento y renovación | **Alto**: valores históricos | Artículo de contraprestación |
| contraprestacion_pecuniaria_cop | Igual | Igual | Contextual → Gemini | Igual | Igual | Alto | Igual |
| obligaciones_hacer_cop | Igual | Igual | Contextual → Gemini | Igual | Igual | Alto | Igual |
| observaciones | Gemini (observaciones y dudas) más las notas de verificación y cálculo de Python | No | Mixto | — | — | — | — |

**Campos auxiliares del esquema (no son columnas, pero se piden a Gemini):**

| Campo | Uso | Recomendación |
|---|---|---|
| `titulo_acto` | Aviso de título frente a acción; título de la hoja 04 | **Python†** para la hoja 01 (D6). Gemini solo en el bloque de la hoja 04 |
| `fecha_efectos` | `inicio_estado` | Gemini: interpretación de "rige a partir del" |
| `duracion_permiso` | Nota en observaciones | Gemini: literal |
| `mhz_declarados` | Control frente a los MHz calculados | Gemini: es una validación independiente; se conserva |
| `situacion` (segmento) | Filtra los bloques vigentes y devueltos | Gemini: núcleo contextual |
| `actos_relacionados` | Respaldo del acto relacionado y del resumen | Gemini **sin las entradas "citado"†** (D5) |
| `acto_general_subasta` | Destino a la hoja 04 | Gemini |
| `naturaleza` (obligación) | Notas y reglas de valor | Gemini; Python corrige "Reconoc…" |
| `paginas_tabla` | Python suma la tabla | Mixto: ya es el patrón correcto |
| `dudas` | Observaciones | Gemini |

### 2.2 Hoja 02_Obligaciones_Hacer (13 columnas)

| Campo | Cómo se obtiene hoy | ¿Duplicado? | Categoría → responsable | Justificación | Condiciones | Riesgo | Evidencia |
|---|---|---|---|---|---|---|---|
| id_obligacion | Python `OBL-<año-número>-NN` | No | Determinístico → Python | Clave | — | — | — |
| id_acto | Python | No | Mixto → Python (desde la identificación de Gemini) | — | — | — | — |
| tipo_obligacion | Gemini (catálogo) | No | Contextual → Gemini | Qué exige el acto | Catálogo; si el valor no está → revisar | Medio | Artículo de la obligación |
| objeto_obligacion | Gemini (catálogo); Python controla la coherencia con la unidad | No | Contextual → Gemini | Primaria frente a secundaria (F.17) | No inferir la categoría de la carretera | Medio | Artículo o anexo |
| descripcion_obligacion | Gemini, con el rótulo "[Revisión de NNNNN]" (H.32) | No | Contextual → Gemini | Resumen fiel y versión | — | Medio: una versión anterior presentada como nueva | Artículo o anexo |
| cantidad_comprometida | Gemini; Python vacía la cantidad si la cita la acompaña de una unidad de tiempo (plazo) | No (control) | Contextual → Gemini, con control de Python | Secciones frente a EB estimadas, localidades (H.25) | Plazo → vacía y revisar (ya implementado) | **Alto**: plazos y EB estimadas | Cita con número y unidad |
| unidad | Gemini; Python verifica la unidad según el objeto | No | Contextual → Gemini, con control de Python | — | Localidad medida en estaciones → aviso | Medio | Cita |
| plazo_segun_acto | Gemini, literal | No | Contextual → Gemini | Plazos relativos a la firmeza | No convertir a fecha | Medio | Cita |
| valor_obligacion_cop | Gemini si está discriminado; Python suma la tabla, retira el total del acto o pagos, y revisa garantías | No (Mixto ya separado) | Mixto → Gemini identifica · Python suma y depura | Patrón correcto: Gemini dice *dónde* y Python suma | Número de valores = cantidad; si no → revisar | **Alto**: total global copiado como valor de un componente | Tabla o anexo |
| archivo_soporte | Python | No | Determinístico → Python | — | — | — | — |
| pagina_articulo | Python, desde las citas | No | Mixto | — | — | — | — |
| observaciones | Python (notas de naturaleza y cálculo) más Gemini | No | Mixto | — | — | — | — |
| control_obligacion | Fórmula de Excel (no se escribe) | No | Fórmula | — | — | — | — |

### 2.3 Hoja 04_Actos_Subastas (20 columnas; hoy no se extrae ninguna)

| Campo | Hoy | Categoría → responsable | Justificación y condiciones | Riesgo | Evidencia |
|---|---|---|---|---|---|
| id_acto_general | No se extrae | Mixto → Python, desde tipo, número y fecha de Gemini | Igual que `id_acto` | Bajo | Encabezado |
| id_subasta | No | Mixto → Gemini identifica el proceso · Python asigna la clave de la hoja 05 | No inferir solo por el año (diccionario) | Medio | Considerandos |
| anio_subasta | No | Contextual → Gemini | Puede diferir del año de una modificación | Medio | Considerandos |
| tipo_acto, numero_acto, fecha_acto | No | Contextual → Gemini, con control de Python | Como en la hoja 01 | Alto si se pasara a Python | Encabezado |
| accion_proceso | No | Contextual → Gemini | Apertura o Modifica | Bajo | Parte resolutiva |
| id_acto_base | No | Mixto → Gemini identifica · Python mapea al id | Debe existir en la hoja 04 y no apuntar a sí mismo | Medio | Artículo que modifica |
| titulo_acto | No | Contextual → Gemini, en el bloque de la 04 | Mantener el alcance | Bajo | Encabezado |
| bandas_proceso | No | Contextual → Gemini | "No representan rangos asignados" | Medio | Parte resolutiva |
| alcance_cambios, articulos_anexos_afectados, cronograma_hitos, reglas_obligaciones | No | Contextual → Gemini | Separar lo establecido por este acto de las reglas anteriores | **Alto**: atribuir cambios previos | Parte resolutiva y anexos |
| archivo_pdf, pagina_soporte | No | Determinístico o Mixto → Python | — | — | — |
| estado_revision | No | Python: "En revisión" | — | — | — |
| responsable_revision | No | **Persona** | — | — | — |
| observaciones | No | Mixto | — | — | — |
| control_acto_general | Fórmula | Fórmula | — | — | — |

**Resumen de la clasificación (01, 02, 04 y auxiliares):**
- **Determinísticos (Python):** id_registro, id_obligacion, archivo_pdf, archivo_soporte, estado_revision, id_segmento y fin_estado_exclusivo (relacionales).
- **Mixtos:** id_acto, id_permiso, id_acto_relacionado, operador†, nit†, duplexacion, rangos MHz†, inicio_permiso, fin_permiso, inicio_estado, pagina_soporte, referencia_cctr, valor_obligacion_cop, id_adjudicacion e ids de la hoja 04.
- **Contextuales (Gemini):** el resto.
- Ningún campo que hoy hace Gemini puede pasar íntegro a Python **sin condición**, salvo `operador` (función de la razón social) y el emparejamiento FDD.

---

## 3. Propuesta de distribución de responsabilidades

### 3.1 Flujo propuesto (sigue siendo una sola llamada por documento)

```
A. Antes de la IA (Python, sin cuota)
   1. Defecto de archivo / OCR ilegible            (ya existe)
   2. Duplicado idéntico por md5                     (ya existe)
   3. Soportes unidos a su acto                      (ya existe)
   4. NUEVO  ¿Ya está en la v3?  archivo_pdf de la base == nombre del PDF
             → omitir o dejar "pendiente: ya en v3" (decisión del equipo; se pierden complementos)
   5. NUEVO  ¿Mismo acto que otro ya procesado?  nombre del archivo Y encabezado anclado coinciden
             → dejar en espera para confirmación humana (no se omite en automático)
   6. reducir()  sin cambios  (no se recorta más contexto jurídico)
   7. Detecciones de formato (encabezado anclado, expedientes, NIT, CCTR, rangos, montos, firmeza)
             → se GUARDAN para el paso C; ya NO se envían a Gemini

B. Gemini (1 llamada, contexto documental completo de las páginas que hoy conserva reducir)
   Esquema reducido:  sin operador, sin titulo_acto (salvo actos generales), sin entradas "citado"
                      (prioridad baja: sin nit)
   Prompt reducido:   solo reglas de los campos que Gemini decide; sin reglas de ids, cierres,
                      emparejamiento FDD ni tabla de siglas; diccionario filtrado a esos campos
   Bloque opcional 04: solo si acto_general_subasta = true (sin llamada adicional)

C. Después de la IA (Python)
   1. Derivaciones:  operador ← razón social; NIT literal ← razón social; emparejamiento FDD;
                     título ← regla anclada; ids; inicio_estado; sumas de tablas; normalizaciones
   2. Verificaciones actuales (todas)
   3. NUEVO control de identificación: número/fecha de Gemini vs. encabezado anclado vs. nombre del archivo
   4. NUEVO candidatos sin relleno: expediente único en páginas propias cuando Gemini lo deja vacío → aviso
   5. Encadenamiento (sin cambios)

D. Revisión humana:  "revisar" / "aviso" en observaciones, revision.csv, complementos y cierres propuestos
```

### 3.2 Principios del reparto

1. **Python deriva, no decide pertinencia.**
   - Python solo toma un valor del PDF por su cuenta cuando la zona del documento basta para determinarlo: por ejemplo, el título en la p. 1 después del encabezado.
   - Todo lo que depende de *a qué acto, titular o bloque corresponde* lo decide Gemini.
   - Python transforma lo que Gemini ya identificó: de la razón social a la sigla; de los tramos al par FDD; de las páginas de la tabla a la suma.
2. **Las reglas de Python ya no se envían a Gemini como pistas: se usan después para comprobar su respuesta.** Así se elimina la duplicación sin perder el cruce de fuentes.
3. **El contexto no se recorta más.**
   - El ahorro viene de quitar del prompt las instrucciones que Gemini no usa, no de quitarle texto del acto.
   - `reducir()` sigue igual: antecedentes, modificaciones y referencias quedan como extractos literales.
4. **Un conflicto nunca se resuelve en silencio.** Si Python y Gemini discrepan en un campo que Python solo controla, el campo queda en *revisar* con los dos valores.
5. **Compatibilidad con los 205 resultados guardados.**
   - `ruta_cache` reutiliza la versión anterior si existe ([extractor.py:62-77](extractor/src/extractor.py#L62-L77)). Cambiar el prompt **no** vuelve a llamar a Gemini por lo ya procesado.
   - Las derivaciones nuevas deben aceptar JSON con y sin `operador`, `titulo_acto` y `nit`.
   - El README dice lo contrario: que se re-extrae solo. Hay que corregirlo.

---

## 4. Riesgos y mecanismos de control

### 4.1 Campos donde una regla daría un valor aparentemente correcto pero jurídicamente equivocado

| Campo | Error típico de una regla | Dato que lo respalda | Mecanismo sin re-extraer |
|---|---|---|---|
| numero_acto / fecha_acto | Toma la resolución citada en la p. 1 ("Resolución 1226 del 20 de mayo de 2019" en la 1934/2019) | 59 de 62 discrepancias erróneas por la regla [medido] | Gemini sigue siendo la fuente. Python solo controla con un encabezado **anclado**: primeras líneas de la p. 1, patrón "RESOLUCIÓN NÚMERO … DE …" o sello, más el nombre del archivo. Si las dos fuentes no coinciden con Gemini → revisar |
| fecha_ejecutoria | Firmeza de un acto anterior; fecha de emisión de la constancia; firma electrónica | D.10, H.29; 00497/2024 consta en 02463/2025 | Gemini decide. Python: anterior a la expedición → vacía; igual → revisar (ya implementado) |
| inicio/fin_permiso | Vigencia del permiso original citada en los considerandos; renovación frente al periodo anterior | D.11 | Gemini solo da fechas expresas del acto. Python hereda por encadenamiento con nota |
| Rangos MHz | Bloque reproducido sin cambio contado como nuevo; rango anterior "mencionado" tomado como vigente | H.24 (05297/2024, 03675/2025) | La situación la da Gemini. El encadenador marca "Sin cambio del permiso" y el control de completitud detecta omisiones |
| expediente | Un expediente para toda la resolución; el expediente "habitual" del operador | H.23 (12326 frente a 12300) | Gemini por bloque. El encadenador marca el bloque registrado en otro permiso. El candidato de Python es solo un aviso |
| nit / operador | Cedente en lugar de cesionario; otro operador en actos dirigidos a varios (0978 y 2068/2018) | Hay más de un NIT en 32 de 113 documentos [medido] | Python busca el NIT **de la razón social que eligió Gemini**, nunca "el primero" |
| Valores económicos | Valores de otro acto; garantías; porcentaje de ingresos; versión revisada sumada a la anterior | H.27, H.28 | Gemini decide si el acto los fija. Python: regla de otorgamiento y renovación, total = suma, cero → aviso |
| cantidad_comprometida | "40 días hábiles" leído como cantidad; EB estimadas leídas como secciones | H.25 | Control de plazo (ya implementado). Unidad según el objeto |
| Obligaciones | Reconocimiento u obligación histórica revocada registrada como compromiso nuevo | H.26 | Naturaleza dada por Gemini y corrección "Reconoc…" de Python. Valor en una naturaleza sin valor → aviso |
| referencia_cctr | CCTR antiguo citado como antecedente | 03675/2025 tiene varios | Gemini elige. Python solo da formato |
| banda | 1900 frente a AWS (los rangos de la hoja 06 se solapan); 2500 FDD frente a TDD | Hoja 06 | Gemini con control de rango. Python solo empareja |

### 4.2 Mecanismos generales

1. **Anclaje de zona.** Cada detección de Python declara de qué zona puede salir: encabezado de la p. 1, parte resolutiva, constancia propia o páginas propias del acto. Una detección fuera de su zona no sirve como control.
2. **Dos fuentes independientes para la identificación.** Gemini más el encabezado anclado, o Gemini más el nombre del archivo. Una sola coincidencia sirve de aviso; ninguna, de revisar. El nombre del archivo nunca decide solo (H.30: 0597 y 0598/2014).
3. **Python no rellena por inferencia.** Los candidatos se informan como aviso y nunca se escriben en la celda (regla de Oscar: vacío ≠ cero).
4. **Pruebas sin cuota antes de tocar el prompt.** Los cambios del lado de Python (P3, P4, P6-título, P7, P8 y los controles de P2) se evalúan con `evaluar.py --solo-cache` sobre los 37 actos de la v3 que ya tienen resultado guardado.
5. **Piloto con cuota mínima para los cambios de prompt.**
   - Aplica a P2 (retirar pistas), P4, P5 y P6 (esquema).
   - Muestra de 8 a 10 documentos con la v3 como referencia, mezclando texto, escaneados, otorgamiento, recurso, cesión y documentos con anexo de obligaciones. Cuesta unas 10 llamadas.
   - Métrica principal: los "errores sin marca" de `evaluar.py`.
   - Solo después se procesa el lote pendiente.

---

## 5. Cambios recomendados, en orden de prioridad

| Prioridad | Cambio | Archivos / funciones | Por qué | Efecto esperado | Necesita cuota para validarse |
|---|---|---|---|---|---|
| **P1** | No llamar a Gemini por los PDF cuyo nombre es el `archivo_pdf` de una fila de la v3 (opción de lote, p. ej. `--omitir-base`). Quedan como "pendiente: ya en v3" | [extraer_lote.py:77-97](extractor/scripts/extraer_lote.py#L77-L97) (antes de `procesar_documento`); función auxiliar en [matriz.py](extractor/src/matriz.py) que exponga los `archivo_pdf` de la base | El resultado de esas llamadas nunca entra a la matriz (D8) | **−48 de 229 llamadas (−21 %)** [medido el emparejamiento; el ahorro es una estimación]. Se pierden los complementos de esos actos: **decisión del equipo** | No |
| **P2** | Retirar el bloque "DATOS DETECTADOS POR REGLAS" del contenido. Usar las detecciones como control posterior: identificación anclada y expediente candidato | [extractor.py:196-206](extractor/src/extractor.py#L196-L206); [preproceso.py](extractor/src/preproceso.py) (anclar `RE_ENCABEZADO` a las primeras líneas de la p. 1); [verificador.py `_coherencia_acto`](extractor/src/verificador.py#L419-L460) | Elimina la duplicación D1 y las pistas erróneas (59 encabezados mal detectados) | ≈−265 tokens por llamada (−1 %) [medido]. Gana sobre todo en calidad del control | Sí (piloto) |
| **P3** | `operador` derivado por Python desde `razon_social` y retirado del esquema y del prompt | [esquema.py `PermisoAfectado`](extractor/src/esquema.py#L50-L63); tabla de siglas de [extraccion_acto.md](extractor/prompts/extraccion_acto.md); [verificador.py:69-83, 462-476](extractor/src/verificador.py#L462-L476) (pasar de control a derivación, con la tabla compartida o leída de la hoja 07); [registros.py `construir_registros`](extractor/src/registros.py#L225); [evaluar.py](extractor/scripts/evaluar.py) | D3: 146 de 146 coinciden. Un cambio de regla futuro no exige volver a llamar a Gemini | ≈−1,5 % de la salida; −~180 tokens de prompt [estimado] | Parcial (lado Python sin cuota) |
| **P4** | Emparejamiento FDD solo en Python: el prompt pide los tramos tal como aparecen | Sección *Segmentos* de [extraccion_acto.md](extractor/prompts/extraccion_acto.md) y convención B.5; `{{SEPARACIONES}}` en [extractor.py `construir_instrucciones`](extractor/src/extractor.py#L33-L48); se mantiene [`_emparejar_fdd`](extractor/src/verificador.py#L500-L555) | D2 | −~230 tokens de prompt [estimado]; menos errores de emparejamiento | Sí (piloto) |
| **P5** | Quitar del prompt lo que solo usa Python: diccionario filtrado a los campos del esquema; guía sin los pasos 1, 3 y 7; convenciones separadas en "reglas para la IA" y "documentación del código" (C.6-C.9 salvo el número del acto, D.11 cálculo, D.12, D.13, A.4, E.16 último punto); repeticiones internas consolidadas (acción y aspecto, plazo, vacío ≠ cero y ejecutoria aparecen dos o tres veces) | [extractor.py `construir_instrucciones`](extractor/src/extractor.py#L33-L48); [matriz.py:85](extractor/src/matriz.py#L85) (diccionario); [convenciones_matriz.md](extractor/prompts/convenciones_matriz.md) (separar, no borrar: también documenta el código) | D4 | ≈−2.000 a −2.900 tokens por llamada (−8 a −12 % de la entrada) [estimado: 3.189 caracteres de diccionario medidos, más las secciones de convenciones y guía, a ~3,3 caracteres por token] | Sí (piloto) |
| **P6** | `actos_relacionados` sin "citado"; `titulo_acto` por Python (regla anclada) para la hoja 01 | [esquema.py `ActoRelacionado`/`ExtraccionActo`](extractor/src/esquema.py#L25-L33); sección *Actos relacionados* de [extraccion_acto.md](extractor/prompts/extraccion_acto.md); [verificador.py:430-435](extractor/src/verificador.py#L430-L435); [extraer_uno.py:61](extractor/scripts/extraer_uno.py#L61) | D5, D6 | ≈−9 % de la salida visible (3,4 % + 6 %) [medido sobre la composición actual] | Sí (piloto) |
| P7 | NIT localizado por Python para la razón social que dio Gemini | [esquema.py](extractor/src/esquema.py); [registros.py `normalizar_nit`](extractor/src/registros.py#L105-L115); `RE_NIT` de [preproceso.py](extractor/src/preproceso.py#L34) | Duplicación parcial (pista) | −1,2 % de la salida. Prioridad baja por su complejidad | Parcial |
| P8 | Un solo módulo de patrones (MHz, RESUELVE, encabezado, firmeza) para preproceso, verificador y soportes | [preproceso.py](extractor/src/preproceso.py#L28-L43); [verificador.py `_completitud_rangos`](extractor/src/verificador.py#L557-L580); [soportes.py:53](extractor/src/soportes.py#L53) | D7: pistas y controles coherentes | Sin efecto en la API | No |
| P9 | Bloque opcional de la hoja 04 en la misma llamada, cuando `acto_general_subasta` = true, y su escritura en la 04 | [esquema.py](extractor/src/esquema.py); [extraccion_acto.md](extractor/prompts/extraccion_acto.md); [escritor_matriz.py](extractor/src/escritor_matriz.py) | Completa la hoja 04 sin llamadas extra. No elimina una duplicación | Más salida solo en actos generales (pocos) | Sí |
| P10 | (Fuera de la duplicación) Probar un razonamiento interno más bajo en el piloto | [llm.py `generar_json`](extractor/src/llm.py#L130-L154) (hoy sin configuración de razonamiento) | El razonamiento es el 54 % de los tokens generados [medido] | Potencialmente el mayor ahorro de salida y de tiempo. **Riesgo en la interpretación jurídica:** solo con el piloto y la métrica de errores sin marca | Sí |
| P11 | Corregir el README: "se vuelven a extraer solos" no es lo que hace `ruta_cache` | [README.md](extractor/README.md) | Planificación de cuota | — | No |

### 5.1 Beneficio estimado sobre el lote pendiente

**Supuestos.** Los 229 PDF pendientes se parecen al lote `3b72eb`: entrada media de 24.369 tokens, salida de 3.306, razonamiento de 3.880 y 125 s por llamada [medido]. Los históricos de 1994-2009 pueden diferir: más escaneados, más bloqueos por legibilidad y documentos más cortos.

| Escenario | Llamadas | Entrada (M tokens) | Salida + razonamiento (M tokens) | Tiempo de API |
|---|---|---|---|---|
| Actual | 229 | ≈5,6 | ≈1,65 | ≈8,0 h |
| P1 | 181 | ≈4,4 | ≈1,30 | ≈6,3 h |
| P1 + P2-P6 | 181 | ≈3,9 | ≈1,23 | ≈6,0 h |

Todas las cifras de esta tabla son estimaciones, salvo el número de llamadas del escenario actual.

- Con la cuota gratuita (~20 solicitudes por día y por modelo, con 4 modelos configurados), **solo P1 reduce los días de procesamiento**. Los demás cambios reducen el costo si se activa la facturación, y reducen el riesgo de cortes por longitud.
- **Diferencia con los "248 PDF" mencionados.** El recuento por contenido da 229 PDF únicos sin resultado guardado y 39 copias idénticas excluidas [medido]. La diferencia probablemente se explica por copias y soportes que se leen junto con su acto.
- **Mayor beneficio no cuantificable.** Con P3, P4 y P6 en Python, los ajustes futuros de esas reglas se recalculan sin volver a pagar a Gemini. En el historial hubo 21 re-extracciones por cambios de instrucciones [medido].
