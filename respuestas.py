#!/usr/bin/env python3
"""Respuestas públicas automáticas de Economía & Democracia.

Solo responde dos tipos de comentario, con frases que Humberto aprobó en respuestas.json:
  - FUENTE: cuando el bot ya envió el DM (según fuente_registro.json), confirma en público.
  - APOYO: comentarios cortos de elogio o solo emojis, sin pregunta ni crítica.
Todo lo demás (preguntas, críticas, debate) NO se responde: queda en
estado/pendientes_respuesta.json para el borrador semanal, que propone la respuesta
y Humberto la publica.

respuestas.json: {"modo": "prueba"|"activo", "ventana_horas": 72, "fuente": [...], "apoyo": [...]}
Registro: respuestas_registro.json (solo id del comentario, tipo, estado y frase; sin usuarios).
"""
import datetime as dt
import json
import os
import pathlib
import re
import sys
import urllib.parse

from fuente import GRAPH, IG_ID, llamar, todas, normal, pide, codigo

RAIZ = pathlib.Path(__file__).resolve().parent
CONFIG = RAIZ / "respuestas.json"
REGISTRO = RAIZ / "respuestas_registro.json"
PENDIENTES = RAIZ / "estado" / "pendientes_respuesta.json"
FUENTE_REG = RAIZ / "fuente_registro.json"

POSITIVAS = ("buen", "buena", "excelente", "genial", "gracias", "brutal", "crack", "top", "interesante",
             "muy bien", "bien explicado", "claro", "me gusta", "me encanta", "bacano", "chevere", "chévere",
             "que bueno", "qué bueno", "util", "útil", "magnifico", "magnífico", "increible", "increíble",
             "felicitaciones", "excelente contenido", "gran", "10/10", "exacto", "totalmente", "asi es", "así es")
NEGATIVAS = ("pero", "mentira", "falso", "no es", "no ", "sin embargo", "aunque", "error", "mal", "peor",
             "basura", "propaganda", "ridicul", "estupid", "idiota", "mamerto", "facho", "uribista",
             "petrista", "fuente?", "dato?", "?", "¿")


def solo_emojis(t):
    limpio = re.sub(r"[\s\W_]+", "", t, flags=re.UNICODE)
    return bool(t.strip()) and not re.search(r"[a-zA-Z0-9áéíóúñÁÉÍÓÚÑ]", t) and len(limpio) <= 12


def tipo(texto, palabras_fuente):
    t = (texto or "").strip()
    if any(pide(t, p) for p in palabras_fuente):
        return "fuente"
    if not t:
        return "otro"
    if solo_emojis(t):
        return "apoyo"
    n = normal(t)
    palabras = len(re.findall(r"\w+", n))
    if palabras <= 7 and any(normal(p) in n for p in POSITIVAS) and not any(normal(x) in n for x in NEGATIVAS):
        return "apoyo"
    return "otro"


def elegir(frases, usadas):
    """La frase menos usada; en empate, la que no se usó hace más tiempo."""
    conteo = {f: 0 for f in frases}
    ultima = {f: -1 for f in frases}
    for i, f in enumerate(usadas):
        if f in conteo:
            conteo[f] += 1
            ultima[f] = i
    return min(frases, key=lambda f: (conteo[f], ultima[f]))


def main():
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    modo = cfg.get("modo", "prueba")
    ventana = dt.timedelta(hours=cfg.get("ventana_horas", 72))
    reg = json.loads(REGISTRO.read_text(encoding="utf-8")) if REGISTRO.exists() else {}
    freg = json.loads(FUENTE_REG.read_text(encoding="utf-8")) if FUENTE_REG.exists() else {}
    fcfg = json.loads((RAIZ / "fuente.json").read_text(encoding="utf-8"))
    palabras_fuente = {r.get("palabra", "FUENTE") for r in fcfg.get("reglas", [])} or {"FUENTE"}
    mio = os.environ.get("IG_USERNAME") or llamar("GET", f"{GRAPH}/{IG_ID}?fields=username")["username"]
    ahora = dt.datetime.now(dt.timezone.utc)

    medios = todas(f"{GRAPH}/{IG_ID}/media?fields=id,permalink,timestamp,caption&limit=25", maximo=25)
    medios = [m for m in medios
              if ahora - dt.datetime.strptime(m["timestamp"], "%Y-%m-%dT%H:%M:%S%z") <= dt.timedelta(days=14)]
    usadas = [v.get("frase") for v in sorted(reg.values(), key=lambda v: v.get("revisado", "")) if v.get("frase")]
    pendientes = []
    errores = 0
    for m in medios:
        cod = codigo(m.get("permalink"))
        tema = (m.get("caption") or "").split("\n")[0][:80]
        comentarios = todas(f"{GRAPH}/{m['id']}/comments?fields=id,text,username,timestamp&limit=50")
        for c in comentarios:
            cid = c["id"]
            if c.get("username") == mio:
                continue
            cuando = dt.datetime.strptime(c["timestamp"], "%Y-%m-%dT%H:%M:%S%z")
            k = tipo(c.get("text"), palabras_fuente)
            if k == "otro":
                if cid not in reg:
                    pendientes.append({"post": cod, "tema": tema, "fecha": c["timestamp"], "texto": c.get("text")})
                continue
            previo = reg.get(cid)
            if previo and previo.get("estado") in ("respondido", "omitido", "fuera_de_ventana"):
                continue
            if previo and previo.get("estado") == "prueba_no_publicado" and modo != "activo":
                continue
            if previo and previo.get("estado") == "error" and previo.get("intentos", 0) >= 6:
                continue
            base = {"post": cod, "tipo": k, "fecha_comentario": c["timestamp"], "revisado": ahora.isoformat()}
            if ahora - cuando > ventana:
                reg[cid] = {**base, "estado": "fuera_de_ventana"}
                continue
            if k == "fuente" and freg.get(cid, {}).get("estado") != "enviado":
                continue  # no decir "te lo envié" hasta que el DM salió de verdad
            frase = elegir(cfg[k], usadas)
            if modo != "activo":
                reg[cid] = {**base, "estado": "prueba_no_publicado", "frase": frase}
                print(f"  [prueba] respondería ({k}) en {cod}: {frase}")
                usadas.append(frase)
                continue
            try:
                llamar("POST", f"{GRAPH}/{cid}/replies?message={urllib.parse.quote(frase)}")
                reg[cid] = {**base, "estado": "respondido", "frase": frase}
                usadas.append(frase)
                print(f"  ✓ respondido ({k}) en {cod}")
            except Exception as e:
                errores += 1
                reg[cid] = {**base, "estado": "error", "frase": frase,
                            "intentos": (previo or {}).get("intentos", 0) + 1, "error": str(e)[:400]}
                print(f"  ✗ {cid}: {e}")
    REGISTRO.write_text(json.dumps(reg, ensure_ascii=False, indent=2), encoding="utf-8")
    PENDIENTES.parent.mkdir(exist_ok=True)
    PENDIENTES.write_text(json.dumps({"actualizado": ahora.strftime("%Y-%m-%d %H:%M"),
                                      "comentarios": pendientes}, ensure_ascii=False, indent=1), encoding="utf-8")
    sys.exit(1 if errores else 0)


if __name__ == "__main__":
    main()
