# Matriz de campos ED08: asignación de espectro IMT

Proyecto de la ANE para registrar los actos administrativos de espectro IMT (resoluciones y contratos de concesión, 1994–2025) en la matriz de campos ED08, a partir de los PDF oficiales.

## Estado al 26/11/2026

- **Matriz vigente:** `entrega/MatrizCampos_ED08_v5.xlsx`.
  - Contiene 421 registros, 527 obligaciones de hacer y 353 actos.
  - Está construida sobre la versión compartida de Oscar del 26/11/2026, cuyas filas quedaron intactas.
- **Notas de la entrega:** `entrega/Notas_entrega_ED08_v5.xlsx`. Incluye:
  - qué se hizo;
  - la comparación con los registros de Oscar;
  - los PDF que faltan;
  - las reglas aplicadas.

## Organización

```
entrega/          Lo entregado a Oscar: la matriz v5 y sus notas
matrices_base/    Matrices que el extractor necesita leer para no tocar las filas de Oscar
                  (v3 consolidada, v4 entregada y v4 compartida del 26/11)
extractor/        Aplicativo en Python (ver extractor/README.md)
  salidas/json/   Lecturas ya hechas por Gemini y OCR: reconstruyen la v5 sin gastar cuota
tablero/          Tablero de Power BI en formato PBIP (ver tablero/LEEME.md)
documentos/       Propuesta de Oscar (sección 5: tableros), mockup del tablero y página de avance
```

## Lo que no está en el repositorio

- **Los PDF fuente** (`Datos/`, 1,3 GB). Están en el OneDrive del proyecto. Para correr el extractor hay que copiarlos en una carpeta `Datos/` junto a este archivo.
- **Las claves de Gemini.** Cada persona usa la suya en `extractor/.env`, que nunca se sube.

## Cómo usar el extractor

```bash
cd extractor
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
echo "GEMINI_API_KEY=tu_clave" > .env          # clave propia de Google AI Studio
bash scripts/cerrar_todo.sh                    # reconstruye entrega/MatrizCampos_ED08_v5.xlsx con las lecturas guardadas (sin gastar cuota)
.venv/bin/python scripts/extraer_lote.py "../Datos/<carpeta>"   # procesa PDF nuevos (gasta cuota)
```

- El reconocimiento de texto de los PDF escaneados usa el OCR de macOS.
- La reconstrucción termina recalculando la matriz en Excel, lo que también requiere macOS con Microsoft Excel.

## Reglas importantes

- **Filas protegidas:** las filas de Oscar, las de la v3 y las hechas a mano nunca se sobrescriben. Las filas del aplicativo quedan «En revisión».
- **Validación:** solo una persona marca un registro como «Validado».
- **Calidad de la extracción:** al regenerar los actos que Oscar corrigió, el aplicativo coincide con su revisión en 263 de 264 campos (`extractor/scripts/probar_revision_oscar.py`).
