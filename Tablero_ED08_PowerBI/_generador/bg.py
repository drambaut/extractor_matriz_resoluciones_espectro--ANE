"""Genera, a partir del mockup HTML, una página por pestaña sin datos (solo el diseño)
y un script que mide la posición de cada zona donde va un visual de Power BI."""
import re, sys, pathlib

SRC = pathlib.Path(sys.argv[1])
OUT = pathlib.Path(sys.argv[2])
html = SRC.read_text(encoding="utf-8")

# Quitar el script original (dibuja los gráficos) y dejar solo estilos + estructura
html = re.sub(r"<script>\s*(?:/\*D5-INICIO\*/.*?/\*D5-FIN\*/\s*)?const D = .*?</script>", "", html, flags=re.S)

TITLES = {"p1": "Resumen", "p2": "Espectro y subastas",
          "p3": "Contraprestación y obligaciones", "p4": "Calidad del dato",
          "p5": "Espectro por banda", "p6": "Bloques", "p7": "Operadores y topes", "p8": "Línea de tiempo"}

extra_css = """
<style>
  html,body{height:auto;overflow:hidden;background:#f4f6f8}
  body{display:block}
  .canvas{box-shadow:none}
  .slicer div{border:0!important;background:transparent!important}
  .slicer div::after{display:none!important}
  .vh{display:none!important}
  .v:hover{outline:none}
</style>
"""

script = r"""
<script>
(function(){
  const pid=(location.hash||'#p1').slice(1);
  const TITLES=%TITLES%;
  const canvas=document.getElementById('canvas');
  document.body.innerHTML=''; document.body.appendChild(canvas);
  canvas.style.position='relative';
  document.querySelectorAll('.page').forEach(p=>p.classList.toggle('on',p.id===pid));
  document.getElementById('ptitle').textContent='Permisos de espectro IMT · '+TITLES[pid];
  // Ajustes de texto: sin cifras fijas en el fondo
  const set=(sel,t)=>{const e=document.querySelector(sel); if(e) e.textContent=t;};
  document.querySelectorAll('#p4 h3').forEach(h=>{ if(h.textContent.startsWith('Documentos bloqueados')) h.textContent='Documentos bloqueados'; });
  document.querySelectorAll('#p4 .sub').forEach(s=>{ if(s.textContent.startsWith('107 registros')) s.textContent='Registros de la base calculada · los pendientes se mantienen marcados, no se completan por inferencia'; });
  set('#p4 .card:nth-child(1) em','Último lote procesado');
  const tercero={p2:'Año de subasta',p5:'Fecha de corte',p6:'Fecha de corte',p7:'Fecha de corte',p8:'Permiso'}[pid];
  if(tercero){ const l=document.querySelectorAll('.slicer label'); if(l[2]) l[2].textContent=tercero; }
  // em dinámicos -> vacíos con id para superponer tarjetas
  const dyn=[['#p1 .card:nth-child(4) em','e-p1-sub'],['#p2 .card:nth-child(1) em','e-p2-anios'],
             ['#p4 .card:nth-child(1) em','e-p4-antes'],['#p4 .card:nth-child(4) em','e-p4-05'],
             ['#p5 .card:nth-child(5) em','e-p5-venc'],['#p7 .card:nth-child(3) em','e-p7-ocup'],
             ['#p8 .card:nth-child(2) em','e-p8-actos']];
  dyn.forEach(([s,id])=>{const e=document.querySelector(s); if(e){e.id=id;}});
  ['k-val2','k3-n','k3-pecp','k3-oblp','k3-pendn','e-p1-sub','e-p2-anios','e-p4-antes','e-p4-05','e-p5-venc','e-p7-ocup','e-p8-actos','s-tope1','s-tope2','s-tope3'].forEach(id=>{const e=document.getElementById(id); if(e) e.innerHTML='&nbsp;';});
  // números de las tarjetas -> vacíos
  document.querySelectorAll('.page.on .card b').forEach((b,i)=>{ if(!b.id) b.id=pid+'-kpi'+i; b.innerHTML='&nbsp;'; });
  // zonas de gráficos y tablas -> vacías
  document.querySelectorAll('.plot,.tbl,.ctl,.legend').forEach(e=>e.innerHTML='');
  document.querySelectorAll('.slicer div').forEach(e=>e.innerHTML='&nbsp;');
  const out={};
  const cr=canvas.getBoundingClientRect();
  const R=e=>{const r=e.getBoundingClientRect();return [Math.round(r.left-cr.left),Math.round(r.top-cr.top),Math.round(r.width),Math.round(r.height)];};
  const page=document.getElementById(pid);
  page.querySelectorAll('.plot,.tbl,.ctl,.sub[id]').forEach(e=>{ if(e.id) out[e.id]=R(e); });
  page.querySelectorAll('.card').forEach((c,i)=>{ out[pid+'-card'+i]=R(c); const b=c.querySelector('b'); out[pid+'-num'+i]=R(b); const em=c.querySelector('em'); if(em) out[pid+'-em'+i]=R(em); });
  document.querySelectorAll('.slicer div').forEach((s,i)=>out['slicer'+i]=R(s));
  const pre=document.createElement('script'); pre.type='application/json'; pre.id='rects'; pre.textContent=JSON.stringify(out);
  document.head.appendChild(pre);
})();
</script>
"""
script = script.replace("%TITLES%", repr(TITLES).replace("'", '"'))
html = html.replace("</head>", extra_css + "</head>").replace("</body>", script + "</body>")
OUT.write_text(html, encoding="utf-8")
print("ok", OUT)
