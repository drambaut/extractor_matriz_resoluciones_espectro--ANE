#!/bin/bash
# Reconstruye MatrizCampos_ED08_v5.xlsx desde las respuestas guardadas (sin llamar a la IA), en orden
# cronológico de carpetas; repite la prueba contra Oscar; arma el resumen; recalcula la hoja 03 en Excel.
# Las filas protegidas (v3, correcciones de Oscar, filas a mano) no se tocan.
set -e
cd "$(dirname "$0")/.."
PY=.venv/bin/python
rm -f ../MatrizCampos_ED08_v5.xlsx
for d in "01_1994_2009_Historicos" "02_2010_Subasta_2500" "03_2011_Subasta_1900" "04_2010_2011_Otros" \
         "05_2013_Subasta_4G/SUB2013/AVANTEL" "05_2013_Subasta_4G/SUB2013/CLARO" "05_2013_Subasta_4G/SUB2013/DIRECTV" \
         "05_2013_Subasta_4G/SUB2013/MOVISTAR" "05_2013_Subasta_4G/SUB2013/UT TIGO_ETB" \
         "06_2014_2018_Otros" "07_2019_Subasta_IMT" "08_2021_2023_Otros" "09_2023_Subasta_5G" "10_2024_2025_Otros"; do
  echo "#### $d"
  $PY -W ignore scripts/extraer_lote.py "../Datos/$d" --solo-guardados 2>&1 | grep -E "^Listo|^Escrito|NO SE ESCRIBI|no escrito|Traceback|Error:" || true
done
$PY -W ignore scripts/probar_revision_oscar.py
$PY -W ignore scripts/armar_resumen_v5.py
F="$(cd .. && pwd)/MatrizCampos_ED08_v5.xlsx"
osascript -e "tell application \"Microsoft Excel\"
set wb to open workbook workbook file name (POSIX file \"$F\" as text)
calculate full
save wb
close wb saving no
end tell" && echo "v5 recalculada en Excel"
