# Matriz de campos ED08: asignación de espectro IMT

Proyecto de la ANE para registrar los actos administrativos de espectro IMT (resoluciones y contratos de concesión, 1994–2025) en la matriz de campos ED08, a partir de los PDF oficiales.

## Estado al 26/11/2026

- **Matriz vigente:** `MatrizCampos_ED08_v5.xlsx`.
  - Contiene 421 registros, 527 obligaciones de hacer y 353 actos.
  - Está construida sobre la versión compartida de Oscar del 26/11/2026 (`MatrizCampos_ED08_v4_compartida_26nov.xlsx`), cuyas filas quedaron intactas.
- **Notas de la entrega:** `Notas_entrega_ED08_v5.xlsx`. Incluye:
  - qué se hizo;
  - la comparación con los registros de Oscar;
  - los PDF que faltan;
  - las reglas aplicadas.
- **Avance del proyecto:** `Avance_ED08.html`. Se abre con el navegador.

## Qué hay en el repositorio

| Carpeta o archivo | Qué es |
|---|---|
| `extractor/` | Aplicativo en Python que lee los PDF con Gemini, verifica cada dato contra el documento y escribe la matriz. Ver `extractor/README.md` |
| `extractor/salidas/json/` | Respuestas ya leídas por Gemini y OCR de los escaneados. Permiten reconstruir la matriz **sin gastar cuota** |
| `Tablero_ED08_PowerBI/` | Tablero de Power BI (formato PBIP). Ver su `LEEME.md` |
| `MatrizCampos_ED08_*.xlsx` | Versiones de la matriz: v1 piloto, v3 consolidada por Oscar, v4 entregada, v4 revisada, v4 compartida y v5 |
| `ED08_Proyecto_y_tableros_v6.pdf` | Propuesta de Oscar (sección 5: tableros) |
| `*.html` | Mockups del tablero y página de avance |

## Lo que no está en el repositorio

- **Los PDF fuente** (`Datos/`, 1,3 GB). Están en el OneDrive del proyecto. Para correr el extractor hay que copiarlos en una carpeta `Datos/` junto a este archivo.
- **Las claves de Gemini.** Cada persona usa la suya en `extractor/.env`, que nunca se sube.

## Cómo usar el extractor

```bash
cd extractor
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
echo "GEMINI_API_KEY=tu_clave" > .env          # clave propia de Google AI Studio
bash scripts/cerrar_todo.sh                    # reconstruye la v5 con las lecturas guardadas (sin gastar cuota)
.venv/bin/python scripts/extraer_lote.py "../Datos/<carpeta>"   # procesa PDF nuevos (gasta cuota)
```

- El reconocimiento de texto de los PDF escaneados usa el OCR de macOS.
- La reconstrucción termina recalculando la matriz en Excel, lo que también requiere macOS con Microsoft Excel.

## Reglas importantes

- **Filas protegidas:** las filas de Oscar, las de la v3 y las hechas a mano nunca se sobrescriben. Las filas del aplicativo quedan «En revisión».
- **Validación:** solo una persona marca un registro como «Validado».
- **Calidad de la extracción:** al regenerar los actos que Oscar corrigió, el aplicativo coincide con su revisión en 263 de 264 campos (`scripts/probar_revision_oscar.py`).
