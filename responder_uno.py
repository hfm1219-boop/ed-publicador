"""Respuesta pública manual aprobada por Humberto. Uso: python3 responder_uno.py CODIGO_POST "texto del comentario" "respuesta" """
import json, sys, urllib.parse, datetime as dt
from fuente import GRAPH, IG_ID, llamar, todas, codigo, normal
from respuestas import REGISTRO
cod, texto, frase = sys.argv[1:4]
m = next(x for x in todas(f"{GRAPH}/{IG_ID}/media?fields=id,permalink&limit=25", maximo=50) if codigo(x.get("permalink")) == cod)
cs = [c for c in todas(f"{GRAPH}/{m['id']}/comments?fields=id,text,timestamp&limit=50") if normal(c.get("text")).strip() == normal(texto).strip()]
if len(cs) != 1: sys.exit(f"Encontré {len(cs)} comentarios con ese texto; no respondo.")
c = cs[0]
r = llamar("POST", f"{GRAPH}/{c['id']}/replies?message={urllib.parse.quote(frase)}")
reg = json.loads(REGISTRO.read_text(encoding="utf-8")) if REGISTRO.exists() else {}
reg[c["id"]] = {"post": cod, "tipo": "manual", "fecha_comentario": c["timestamp"], "estado": "respondido",
                "frase": frase, "revisado": dt.datetime.now(dt.timezone.utc).isoformat()}
REGISTRO.write_text(json.dumps(reg, ensure_ascii=False, indent=2), encoding="utf-8")
print("respondido", r)
