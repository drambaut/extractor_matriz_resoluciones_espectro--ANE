# Extractor ED08: actos administrativos IMT → Matriz de campos

Herramienta semiautomática que convierte resoluciones en PDF en registros para las hojas
`01_Ingreso` y `02_Obligaciones_Hacer` de la matriz ED08 (base actual: `../matrices_base/MatrizCampos_ED08_v4_compartida_26nov.xlsx`, versión compartida de Oscar del 26/11/2026).

**La IA extrae y las reglas verifican.** La IA (Gemini) lee el acto y propone cada dato con la
cita literal del PDF y su página. Después, verificaciones automáticas comprueban cada valor.
Lo que no se puede confirmar queda marcado para que una persona lo revise contra la cita.

```
PDF ─► texto por página ─► Gemini: datos + cita + página ─► verificación ─► encadenamiento ─► copia de la matriz (01 y 02)
       (escaneado: OCR                                                                        └► salidas/logs/*.csv
        primero)
```

## Antes de llamar a Gemini (23/11/2026, noche)

Principio: Gemini lee e interpreta cada acto una vez; Python verifica y calcula. Para no repetir trabajo:

- **Sin pistas previas.** Ya no se envía el bloque "DATOS DETECTADOS POR REGLAS": Gemini volvía a extraer esos
  datos y la regla del encabezado tomaba actos citados (59 de 62 discrepancias). Se enciende con `ENVIAR_PISTAS_REGLAS=1`.
- **Documentos en espera** (`src/antes_de_llamar.py`). Solo cuando no hay lectura guardada, y sin gastar cuota:
  - resolución general de subasta: la carpeta dice "resolución general" y el título no nombra a un proveedor;
  - otro archivo de un acto ya registrado: el nombre del archivo y el encabezado de la p. 1 dicen el mismo acto;
  - acto de la v3 de Oscar (mismo nombre de archivo). Se procesa igual con `--incluir-actos-v3`.
  Quedan en `resumen.csv` como "en espera: <motivo>". `--forzar` los procesa.
- **Medición** con las respuestas guardadas: `scripts/evaluar_antes_de_llamar.py` (resoluciones generales 6/6 sin
  falsas alarmas; nombre + encabezado iguales: 40/40 coinciden con Gemini). Leer el título o el encabezado en el
  texto NO sirve como regla principal: las adjudicaciones de 2020 citan en la p. 1 el título de la 3078.

## Base v4 revisada y reglas del 23/11/2026

- **Base:** `../matrices_base/MatrizCampos_ED08_v4_compartida_26nov.xlsx` (versión compartida de Oscar del 26/11/2026, que incluye su revisión del 23/11). Solo se lee.
- **Copia de trabajo:** `../entrega/MatrizCampos_ED08_v5.xlsx`.
- **Qué está protegido** (`src/matriz.py`, `actos_protegidos`):
  - todo acto que ya venía en la v3;
  - todo acto que Oscar corrigió: alguna fila difiere de la v4 entregada (`../matrices_base/MatrizCampos_ED08_v4.xlsx`) o aparece en
    la hoja `Revision_Documental`;
  - toda fila sin la marca `[Extracción automática`.
- **Las demás filas de la base** son de la herramienta y nadie las tocó: se regeneran con las reglas nuevas
  usando las respuestas guardadas (sin llamar a la IA).
- **Columnas por encabezado:** las nuevas columnas territoriales (AI–AK) y `observaciones` en AL no requieren cambios.

Reglas de la revisión del 23/11 (sección I de las convenciones; código en `src/reglas_revision.py`):

| Regla | Qué hace |
|---|---|
| I.34 Permiso por autorización de origen | `id_permiso` = PER-expediente-año-número del otorgamiento cuando la base ya distingue autorizaciones del expediente (11083: 02573/2010 y 02261/2011); si un expediente tiene varias autorizaciones sin esquema, avisa |
| I.35 Ámbito territorial | `ambito_geografico`, `territorios_incluidos`, `territorios_excluidos`: de la IA (documentos nuevos) o leídos del texto ('departamento de …', 'resto del país', 'a nivel nacional excepto …', 'a nivel nacional' sin exclusiones). Sin fórmula reconocible queda en blanco (pendiente). Los solapamientos entre territorios disjuntos no se avisan |
| I.36 Período vs. autorización | En prórrogas cortas de permisos temporales: `inicio_permiso` = inicio de la autorización original; el período va en `inicio_estado` y `fin_permiso` (también si está escrito en la duración). Las renovaciones por un plazo nuevo conservan la convención de la v3 |
| I.37 Constancias | Se leen las constancias de firmeza de cada PDF; la de otro acto no se usa como ejecutoria propia y se asigna al acto que nombra |
| I.38 Prórroga por remisión | Sin rangos propios, la prórroga hereda los bloques del acto que prorroga; completa pares FDD incompletos; un rango que mezcla límites de dos bloques queda como antecedente sin MHz |
| Fin inclusivo | Estado sin sucesor con fin expreso ya cumplido: se cierra el día siguiente (no si el fin depende de "lo que ocurra primero"). Permisos temporales en meses: fin = inicio + N meses − 1 día |
| OH = 0 | Si total = pecuniaria, `obligaciones_hacer_cop` = 0 |
| I.35 por remisión | 'excepto los municipios de X y Y señalados en el artículo 1': la lista de exclusiones se toma del acto al que remite, sin los departamentos que ya no cita. Municipios con tilde y sin letras sueltas del OCR |
| I.39 Valores por artículo | Varios valores 'será de <letras> pesos ($cifra)' sin total: se suman una vez por acto, para revisar; si letras y números no coinciden, vale lo escrito en letras y se anota |
| I.40 Dos efectos | 'adicionar al permiso … el uso del mismo en la ciudad de X, por el período …': segunda fila del mismo bloque con su territorio y período, sin repetir el valor |
| I.41 Fin incierto | 'lo que ocurra primero' y el siguiente acto empieza después: `fin_estado_exclusivo` en blanco con nota. Un acto de otro territorio no cierra el estado anterior |

**Contraste con la revisión:** `scripts/probar_revision_oscar.py` regenera, sin llamar a la IA, los actos que Oscar
corrigió y los compara campo por campo con su revisión (`salidas/logs/contraste_revision_oscar.csv`).
**Notas de la entrega:** `../entrega/Notas_entrega_ED08_v5.xlsx`.

## Base v3 y protección de lo revisado (19/11/2026, histórico)

- **Base:** `../matrices_base/MatrizCampos_ED08_v3.xlsx` (consolidada y corregida por Oscar). Solo se lee.
- **Copia de trabajo de entonces:** `../matrices_base/MatrizCampos_ED08_v4.xlsx` (la v4 entregada).
- **Todas las filas de la base están protegidas**, tengan o no la marca `[Extracción automática`:
  nunca se vacían, reemplazan ni cierran.
- **Un acto que ya está en la base no se vuelve a escribir.** Lo que el documento aporte queda en
  `salidas/logs/complementos_propuestos.csv`, campo por campo: *complemento* si la base está vacía,
  *discrepancia* si difiere. Se decide en revisión documental contra la fuente.
- **Dos archivos del mismo acto** (copias en dos subcarpetas) se escriben una sola vez.
- **Resoluciones generales de subasta** no van a 01: quedan en el resumen con destino `04_Actos_Subastas`.

Controles agregados por la revisión v3 (sección H de las convenciones):

| Control | Caso que lo originó |
|---|---|
| Bloque ya registrado en otro permiso del mismo operador → revisar expediente | 05297/2024 filas 41-42 (12326) y 43 (12300) |
| Bloque reubicado cuyo acto de origen pertenece a otro permiso → revisar expediente | 05297/2024 fila 43, procedente de 02803/2021 |
| Bloque reproducido sin cambio → `Sin cambio del permiso`, sin estado ni MHz | 850 MHz en 05297/2024; remanente 1900 en 03675/2025 |
| Estado nuevo que se cruza con un estado abierto de otro permiso → aviso de solapamiento | solapamientos 2014-2018 |
| Número seguido de días/semanas/meses en la cita de una cantidad → se deja vacía (es plazo) | 40 días hábiles del refarming |
| Valor en una obligación de garantías → revisar | garantías ≠ OH remuneratorias |
| Naturaleza de la obligación (compromiso, reconocimiento, pago, cumplimiento, modalidad, histórica, técnica) | reconocimientos de OH de 2024 |
| Valor económico cero → aviso (solo si está acreditado) | regla "vacío ≠ cero" |
| Ejecutoria igual a la expedición → revisar (posible sustitución) | firmas ≠ ejecutoria |
| El control de expedientes "parecidos" ya no sugiere reemplazar por el expediente del operador | 12300 vs 12326 |

`bloqueados.csv` ahora incluye la ruta de revisión manual y el resultado de esa revisión.

## Convenciones aprendidas de la matriz

[prompts/convenciones_matriz.md](prompts/convenciones_matriz.md) reúne las reglas deducidas de
los 22 actos que el equipo llenó a mano, contrastadas con sus páginas de soporte:
- Una fila por acto × permiso × bloque.
- Emparejamiento FDD por la separación dúplex de la hoja 06.
- `id_permiso` = PER-expediente.
- `id_segmento` se conserva mientras no cambien las frecuencias.
- Fecha de efectos ≠ firmeza.
- Cierre de estados por el acto siguiente.

El archivo se inserta en las instrucciones de la IA y documenta lo que hace el código.
Si el equipo define una regla nueva, se agrega ahí.

## Encadenamiento entre actos

Después de extraer, [src/encadenador.py](src/encadenador.py) une los actos del lote entre sí
y con las filas ya registradas en la matriz:
- Reutiliza el `id_segmento` si el bloque ya existía.
- Hereda `inicio_permiso` y `fin_permiso` en modificaciones que mantienen la vigencia.
- Cierra cada estado (`fin_estado_exclusivo`) con el `inicio_estado` del acto que lo reemplaza.

Si una fila hecha a mano debe cerrarse por un acto nuevo, no se modifica: la propuesta queda en
`salidas/logs/cierres_propuestos.csv`. Las filas que escribió la herramienta sí se cierran en la copia.

## Instalación (una sola vez)

```bash
cd MatrizCamposED08/extractor
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env        # y poner la GEMINI_API_KEY
```

## Uso

**Un solo documento** (para probar y ver el detalle en consola):

```bash
.venv/bin/python scripts/extraer_uno.py "../Datos/10_2024_2025_Otros/06_DEV_2025/Resolución MinTIC 03675 del 2025.pdf"
```

**Una carpeta completa** (por defecto, la del piloto `10_2024_2025_Otros`):

```bash
.venv/bin/python scripts/extraer_lote.py
.venv/bin/python scripts/extraer_lote.py "../Datos/09_2023_Subasta_5G"
```

**Medir la precisión** contra los registros que ya se llenaron a mano en la matriz:

```bash
.venv/bin/python scripts/evaluar.py
```

Las respuestas de la IA se guardan en `salidas/json/` (y las transcripciones de escaneados en
`salidas/json/ocr/`). Volver a correr un documento no repite la llamada, salvo con `--forzar`.
Si cambian las instrucciones (`prompts/extraccion_acto.md`) o los catálogos y el diccionario de
la matriz, los documentos se vuelven a extraer solos. Las verificaciones se recalculan siempre,
así se pueden ajustar sin volver a pagar la IA.

## Salidas

**La copia de la matriz: `../entrega/MatrizCampos_ED08_v5.xlsx`** (base: `../matrices_base/MatrizCampos_ED08_v4_compartida_26nov.xlsx`). La herramienta escribe ahí.
La matriz original no se toca.

- Solo se llenan **01_Ingreso** y **02_Obligaciones_Hacer**, en las filas preformateadas
  vacías y con los formatos de la matriz. No se crean hojas nuevas.
- El archivo se edita por dentro sin dañar nada más: fórmulas, listas desplegables,
  validaciones y metadatos de SharePoint quedan iguales. Excel recalcula 03_Base_Calculada al abrirlo.
- Todas las filas quedan "En revisión". En `observaciones` va el resumen del acto y una marca
  `[Extracción automática: …]` con los campos que hay que revisar.
- Reprocesar un acto **reemplaza** sus filas, no las duplica.
- Las filas hechas a mano **nunca se modifican**. Si un acto ya está registrado a mano, no se escribe.
- Si la copia está abierta en Excel, la herramienta no escribe y lo avisa: hay que cerrarla.

**Registros en CSV (`salidas/logs/`).** Son archivos fijos que se actualizan en cada corrida; no
se crea uno por corrida. Se abren en Excel (separador `;`).

| Archivo | Contenido |
|---|---|
| `revision.csv` | Cada dato con su valor, cita literal, página y resultado de la verificación (ok / aviso / revisar), más los valores calculados con la regla aplicada |
| `resumen.csv` | Un renglón por PDF: modelo usado, tokens, campos por revisar, si se escribió en la matriz |
| `bloqueados.csv` | Documentos que no se procesan ni se escriben en la matriz, con la razón (escaneos ilegibles) |
| `cierres_propuestos.csv` | Filas hechas a mano a las que un acto nuevo les cerraría el estado (`fin_estado_exclusivo`). Se deciden en la revisión |
| `evaluacion.csv` | Lo genera `evaluar.py`: comparación campo por campo con la matriz manual |

## Qué verifica automáticamente

| Verificación | Detecta |
|---|---|
| La cita existe en la página indicada del PDF | Datos inventados o mal ubicados (corrige la página si la cita está en otra) |
| El valor aparece dentro de su cita (números, fechas, códigos) | Datos mal copiados |
| Valor dentro del catálogo de `07_Catalogos` | Valores fuera de estándar |
| Rangos de la parte resolutiva que la IA no incluyó | **Omisiones** de bloques de frecuencia |
| FDD con dos tramos, TDD con uno; inferior < superior; frecuencias dentro de la banda | Rangos mal leídos |
| MHz declarados = MHz calculados con los rangos | Bloques incompletos |
| Total = pecuniaria + obligaciones de hacer | Valores económicos inconsistentes |
| Número y año del acto vs. nombre del archivo | Archivos mal nombrados o intercambiados |
| Operador vs. razón social (Comcel → CLARO, Telecall → TELECALL…) | Sigla mal asignada |
| Expediente con un solo código numérico | Varios expedientes mezclados |
| Valores económicos en actos que no son otorgamiento ni renovación | Valores citados de otro acto como si los fijara este |
| Acción del acto vs. título ("resuelve el recurso…", "cesión…") | Clasificación dudosa |
| Fechas en orden (fin > inicio, ejecutoria ≥ expedición) | Fechas invertidas |

**PDF escaneados.** Primero se transcriben con OCR: en Mac, con el OCR nativo de macOS
(local, gratis, ~1 s por página); en otros equipos, con Gemini (`OCR_MOTOR` en `.env`). La
extracción y la verificación de citas se hacen sobre esa transcripción, así que también se
detectan valores inventados y bloques omitidos. Como la transcripción puede tener errores de
lectura, estos documentos llevan un aviso para confirmar números y fechas contra la imagen.

**Escaneos ilegibles: bloqueados.** Antes de llamar a la IA se mide qué proporción de las palabras
transcritas existen en un vocabulario de referencia (`src/vocabulario_es.txt`, sacado de las
resoluciones con texto del repositorio). Un escaneo legible da 80–90 %. Los escaneos de muy baja
resolución (por ejemplo, dos hojas por página a ~75 ppp, como 0597 y 0598 de 2014) dan 10–13 %. Por
debajo del 50 % el documento se **bloquea**: no se manda a la IA, no se escribe nada en la matriz
(y se retira lo que se hubiera escrito antes con él) y queda en `salidas/logs/bloqueados.csv`
con la razón. Requiere un mejor escaneo o captura manual.

## Qué NO hace (todavía)

- **`id_adjudicacion`.** No se cruza todavía con la hoja 05_SubastasEspectro.
- **Calcular el fin de un permiso "desde la firmeza".** Si se conoce la firmeza, `inicio_permiso`
  = firmeza. El fin queda pendiente de verificar el cómputo, como hizo el equipo.
- **Encadenar con actos que no están en el lote ni en la matriz.** Si falta el acto siguiente,
  el estado queda abierto: no se infiere el cierre.

## Modelos

**Cuota.** Con una clave del nivel gratuito, Gemini permite unas 20 solicitudes por día por
modelo, y en horas de alta demanda rechaza primero las solicitudes grandes (documentos
largos). Para procesar el repositorio completo (~450 PDF) hay que activar la facturación en el
proyecto de Google Cloud de la clave. Cada documento cuesta 1 llamada (los escaneados se
transcriben con el OCR de macOS, sin costo). `resumen.csv` registra los tokens
usados, para estimar el costo.

Se configuran en `.env` (`GEMINI_MODELOS`) en orden de preferencia. Si un modelo está
saturado (503) o sin cuota (429), se pasa al siguiente. El modelo usado en cada documento
queda en `resumen.csv`. Si algún documento se procesó con el modelo de respaldo
(`flash-lite`), conviene reprocesarlo con `--forzar` cuando haya capacidad.

## Estructura

```
extractor/
├── prompts/extraccion_acto.md   instrucciones para la IA (se completan con guía, diccionario y catálogos de la matriz)
├── prompts/convenciones_matriz.md  reglas aprendidas de la matriz llenada a mano
├── src/
│   ├── config.py                rutas y modelos (.env)
│   ├── pdf_texto.py             texto por página, detección de escaneados
│   ├── matriz.py                lee catálogos, diccionario y guía de la matriz oficial
│   ├── esquema.py               estructura JSON que devuelve la IA (valor + cita + página)
│   ├── llm.py                   cliente Gemini con reintentos y modelos de respaldo
│   ├── extractor.py             PDF -> IA -> JSON en caché
│   ├── verificador.py           verificaciones automáticas
│   ├── registros.py             JSON verificado -> filas de 01 / 02 / 99 (convenciones de ids y fechas)
│   ├── encadenador.py           une actos: id_segmento, fechas heredadas, cierres de estados
│   ├── ocr.py                   transcripción de escaneados (macOS Vision o Gemini)
│   ├── escritor_matriz.py       escribe en la copia de la matriz (edita solo 01 y 02 por dentro del .xlsx)
│   ├── logs.py                  CSV de registro (revision, resumen, cierres_propuestos)
│   └── proceso.py               une los pasos para un documento
├── scripts/
│   ├── extraer_uno.py
│   ├── extraer_lote.py
│   └── evaluar.py
└── salidas/                     resultados (no versionar)
```

Como los catálogos, el diccionario de campos y la guía se leen de la matriz, un cambio en
el Excel oficial se refleja en el extractor sin tocar el código.
