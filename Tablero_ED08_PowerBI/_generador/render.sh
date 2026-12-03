#!/bin/bash
# Genera fondo_pN.png y rects_pN.json para cada página a partir del mockup (requiere Google Chrome).
set -e
cd "$(dirname "$0")"
PY=${PY:-python3}
CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
$PY bg.py ../../Tablero_ED08_PowerBI_mockup.html out/fondo.html
for p in p1 p2 p3 p4 p5 p6 p7 p8; do
  "$CHROME" --headless=new --disable-gpu --hide-scrollbars --window-size=1280,720 --force-device-scale-factor=2 \
    --virtual-time-budget=6000 --screenshot="out/fondo_$p.png" "file://$PWD/out/fondo.html#$p" 2>/dev/null
  "$CHROME" --headless=new --disable-gpu --window-size=1280,720 --virtual-time-budget=6000 \
    --dump-dom "file://$PWD/out/fondo.html#$p" 2>/dev/null \
    | $PY -c "import sys,re,html; m=re.search(r'<script type=\"application/json\" id=\"rects\">(.*?)</script>', sys.stdin.read(), re.S); open('out/rects_$p.json','w').write(html.unescape(m.group(1)))"
  echo "$p ok"
done
