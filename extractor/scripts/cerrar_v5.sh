#!/bin/bash
# Cierre de la entrega v5, sin llamar a la IA:
#   1. regenera MatrizCampos_ED08_v5.xlsx desde las respuestas guardadas, en orden cronológico;
#   2. repite el contraste con la revisión de Oscar;
#   3. arma Resumen_procesamiento_ED08_v5.xlsx.
# Después hay que abrir la v5 en Excel y guardarla (fórmulas de la hoja 03).
set -e
cd "$(dirname "$0")/.."
PY=.venv/bin/python
rm -f ../MatrizCampos_ED08_v5.xlsx
for d in "05_2013_Subasta_4G/SUB2013/AVANTEL" "05_2013_Subasta_4G/SUB2013/CLARO" "05_2013_Subasta_4G/SUB2013/DIRECTV" \
         "05_2013_Subasta_4G/SUB2013/MOVISTAR" "05_2013_Subasta_4G/SUB2013/UT TIGO_ETB" \
         "06_2014_2018_Otros" "07_2019_Subasta_IMT" "10_2024_2025_Otros"; do
  echo "#### $d"
  $PY -W ignore scripts/extraer_lote.py "../Datos/$d" --solo-guardados 2>&1 | grep -E "^Listo|^Escrito|Traceback|Error:" || true
done
$PY -W ignore scripts/probar_revision_oscar.py
$PY -W ignore scripts/armar_resumen_v5.py
