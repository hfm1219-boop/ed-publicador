#!/usr/bin/env python3
"""Portada de los reels de Economía & Democracia (JPEG 1080x1920).

Uso:
  python3 portada.py guion.json -o portada.jpg

Lee el campo "portada" del guion:
  "portada": {"kicker": "Más de 2.000 horas al año",      # opcional, etiqueta dorada arriba del título
              "titulo": "Cada hora rinde menos",           # 6 palabras o menos
              "destacado": "rinde menos",                  # palabra(s) en dorado, dentro del título
              "bajada": "Colombia, último en la OCDE"}     # opcional, una línea
Si el guion no trae "portada", usa la primera escena (kicker, text, highlight).

Zonas: Instagram recorta la portada a 3:4 en la grilla del perfil (y 240–1680) y a 1:1 cuando
el reel se ve como post del feed (y 420–1500). El título y la bajada van dentro del 1:1;
la marca y el @ quedan dentro del 3:4.
"""
import argparse
import html
import json
import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent


def datos(spec):
    p = dict(spec.get("portada") or {})
    if not p.get("titulo"):
        h = spec["escenas"][0]
        p.setdefault("titulo", h.get("text", ""))
        p.setdefault("destacado", h.get("highlight", ""))
        p.setdefault("kicker", h.get("kicker", ""))
    return p


def titulo_html(titulo, destacado):
    t = html.escape(titulo)
    if destacado:
        d = html.escape(destacado)
        t = re.sub(re.escape(d), lambda m: f'<span class="oro">{m.group(0)}</span>', t, count=1, flags=re.I)
    return t


PLANTILLA = """<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><style>
@font-face{font-family:BC;src:url(fonts/barlow-condensed-latin-800-normal.woff2);font-weight:800}
@font-face{font-family:BC;src:url(fonts/barlow-condensed-latin-700-normal.woff2);font-weight:700}
@font-face{font-family:B;src:url(fonts/barlow-latin-400-normal.woff2);font-weight:400}
@font-face{font-family:B;src:url(fonts/barlow-latin-600-normal.woff2);font-weight:600}
*{margin:0;padding:0;box-sizing:border-box}
html,body{width:1080px;height:1920px;overflow:hidden;background:#0F1E3A}
#s{position:relative;width:1080px;height:1920px;color:#F4F1EA;font-family:B;
   background:repeating-linear-gradient(-60deg,rgba(255,255,255,.025) 0 2px,transparent 2px 70px),#0F1E3A}
.top{position:absolute;top:290px;left:100px;right:100px;display:flex;align-items:center;gap:22px;
     padding-bottom:26px;border-bottom:4px solid #F2B33D}
.badge{width:70px;height:70px;background:#F4F1EA;color:#0F1E3A;font-family:BC;font-weight:800;font-size:40px;
       line-height:70px;text-align:center;position:relative}
.badge:after{content:'';position:absolute;left:15px;right:15px;bottom:12px;height:4px;background:#0F1E3A}
.brand{font-family:BC;font-weight:700;font-size:38px;letter-spacing:5px}
#c{position:absolute;left:100px;right:100px;top:440px;height:1040px;display:flex;flex-direction:column;justify-content:center}
.k{align-self:flex-start;background:#F2B33D;color:#0F1E3A;font-family:BC;font-weight:800;font-size:44px;
   letter-spacing:2px;padding:8px 24px;border-radius:10px;text-transform:uppercase;margin-bottom:44px}
#t{font-family:BC;font-weight:800;font-size:150px;line-height:.95;text-transform:uppercase}
.oro{color:#F2B33D}
.b{font-family:B;font-weight:600;font-size:46px;line-height:1.25;margin-top:44px;color:#C9CFDB}
.h{position:absolute;bottom:265px;left:100px;font-family:BC;font-weight:700;font-size:38px;letter-spacing:2px;color:#F2B33D}
</style></head><body><div id="s">
<div class="top"><div class="badge">ED</div><div class="brand">ECONOMÍA &amp; DEMOCRACIA</div></div>
<div id="c">__KICKER__<div id="t">__TITULO__</div>__BAJADA__</div>
<div class="h">@economia_democracia</div>
</div>
<script>
// Reduce la letra hasta que el bloque quepa en la zona 1:1 (1040 px de alto).
const c=document.getElementById('c'), t=document.getElementById('t');
let f=150; while((c.scrollHeight>1040||t.scrollWidth>880)&&f>84){f-=4;t.style.fontSize=f+'px';}
window.TAM=f; window.DESBORDA=c.scrollHeight>1040||t.scrollWidth>880;
</script></body></html>"""


def render(spec, salida):
    p = datos(spec)
    if not p.get("titulo"):
        sys.exit("La portada no tiene título (ni campo 'portada' ni texto en la primera escena)")
    pal = len(p["titulo"].split())
    if pal > 6:
        print(f"  aviso: el título de la portada tiene {pal} palabras (la plantilla pide 6 o menos)")
    doc = (PLANTILLA
           .replace("__KICKER__", f'<div class="k">{html.escape(p["kicker"])}</div>' if p.get("kicker") else "")
           .replace("__TITULO__", titulo_html(p["titulo"], p.get("destacado", "")))
           .replace("__BAJADA__", f'<div class="b">{html.escape(p["bajada"])}</div>' if p.get("bajada") else ""))
    pagina = HERE / f"_portada_{next(tempfile._get_candidate_names())}.html"
    pagina.write_text(doc, encoding="utf-8")
    from playwright.sync_api import sync_playwright
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch(executable_path="/usr/bin/google-chrome" if Path("/usr/bin/google-chrome").exists() else None)
            pg = b.new_page(viewport={"width": 1080, "height": 1920})
            pg.goto(pagina.as_uri())
            pg.evaluate("document.fonts.ready")
            pg.wait_for_timeout(200)
            pg.evaluate("(()=>{const c=document.getElementById('c'),t=document.getElementById('t');let f=150;t.style.fontSize=f+'px';"
                        "while((c.scrollHeight>1040||t.scrollWidth>880)&&f>84){f-=4;t.style.fontSize=f+'px';}"
                        "window.TAM=f;window.DESBORDA=c.scrollHeight>1040||t.scrollWidth>880;})()")
            if pg.evaluate("window.DESBORDA"):
                print("  aviso: el texto de la portada no cabe en la zona 1:1; acórtalo")
            Path(salida).write_bytes(pg.screenshot(type="jpeg", quality=92))
            b.close()
    finally:
        pagina.unlink(missing_ok=True)
    print(f"Portada: {salida}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("guion")
    ap.add_argument("-o", "--out", default="portada.jpg")
    a = ap.parse_args()
    render(json.loads(Path(a.guion).read_text(encoding="utf-8")), a.out)


if __name__ == "__main__":
    main()
