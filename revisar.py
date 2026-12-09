#!/usr/bin/env python3
"""Control del caption antes de publicar (Economía & Democracia).

revisar(post) devuelve (bloqueos, avisos):
  - bloqueos: el post NO se publica (publicar.py escribe error.json con el motivo).
  - avisos: se publica igual, pero quedan anotados en cola/<pieza>/revision.json
    para que Humberto y la revisión diaria los vean antes de la hora.
Uso manual: python3 revisar.py            (revisa toda la cola pendiente)
            python3 revisar.py cola/<pieza>
"""
import json
import pathlib
import re
import sys
import unicodedata

RAIZ = pathlib.Path(__file__).resolve().parent
COLA = RAIZ / "cola"
INVISIBLES = "​‌‍⁠﻿­"

# Frases que delatan texto de IA o relleno (en minúsculas y sin tildes).
MULETILLAS = [
    "en el mundo actual", "en la era de", "es importante destacar", "cabe destacar", "cabe resaltar",
    "sin lugar a dudas", "en conclusion", "en resumen,", "en definitiva", "sumergete", "descubre como",
    "fascinante", "crucial", "mas que nunca", "un viaje", "potenciar", "desbloquear", "vale la pena mencionar",
    "panorama", "en este sentido", "juega un papel", "un papel fundamental", "no cabe duda", "dicho esto",
    "a fin de cuentas", "te invito a reflexionar", "reflexionemos", "hablemos de", "¿sabias que",
]


def sin_tildes(s):
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


def limpiar(caption):
    """Quita caracteres invisibles (marcas de agua de texto generado)."""
    return "".join(c for c in caption if c not in INVISIBLES)


def regla_existente(caption):
    """True si fuente.json ya tiene una regla preparada que reconoce este caption."""
    try:
        reglas = json.loads((RAIZ / "fuente.json").read_text(encoding="utf-8")).get("reglas", [])
    except Exception:
        return False
    n = sin_tildes(caption)
    return any(r.get("caption_contiene") and sin_tildes(r["caption_contiene"]) in n and r.get("mensaje")
               for r in reglas)


def revisar(post):
    bloqueos, avisos = [], []
    tipo = post.get("tipo")
    if tipo == "historia":
        return bloqueos, avisos
    cap = post.get("caption", "") or ""
    n = sin_tildes(cap)

    if not cap.strip():
        bloqueos.append("Caption vacío: sin caption no hay tesis, pedido ni palabras de búsqueda.")
    if len(cap) > 2200:
        bloqueos.append(f"Caption de {len(cap)} caracteres: Instagram admite 2.200.")
    hashtags = re.findall(r"#\w+", cap)
    if len(hashtags) > 30:
        bloqueos.append(f"{len(hashtags)} hashtags: Instagram admite 30.")
    elif len(hashtags) > 5:
        avisos.append(f"{len(hashtags)} hashtags: la guía dice 0 a 5.")

    palabra = sin_tildes(post.get("palabra_fuente", "FUENTE"))
    pide_fuente = re.search(rf"comenta\W+{re.escape(palabra)}", n) is not None
    if post.get("palabra_fuente") and not pide_fuente:
        bloqueos.append(f"Trae palabra_fuente '{post['palabra_fuente']}' pero el caption no dice 'Comenta {post['palabra_fuente']}'.")
    if pide_fuente and not post.get("dm_fuente") and not regla_existente(cap):
        bloqueos.append("Pide 'Comenta FUENTE' pero no trae dm_fuente: nadie recibiría el documento.")
    if pide_fuente and (post.get("encuesta") or post.get("invitar_comentarios")):
        bloqueos.append("Dos pedidos: 'Comenta FUENTE' y encuesta o invitación a comentar. Uno solo por post.")
    otros = [p for p in ("guardalo", "compartelo") if p in n]
    if pide_fuente and otros:
        avisos.append(f"Además de FUENTE pide {' y '.join(otros)}: la guía dice un solo pedido.")
    if post.get("dm_fuente") and palabra == "fuente" and "http" not in post["dm_fuente"]:
        bloqueos.append("dm_fuente no trae ningún link.")

    if re.search(r"https?://|www\.|\b\w+\.(com|co|org|gov)\b/?", cap, re.I):
        avisos.append("Trae un link: en el caption no se puede tocar. Mejor 'Comenta FUENTE' o 'link en la bio'.")
    if "—" in cap:
        avisos.append("Trae raya (—): es una de las marcas más reconocibles de texto de IA. Cambia por punto o coma.")
    if any(c in cap for c in INVISIBLES):
        avisos.append("Traía caracteres invisibles; se quitan solos al publicar.")
    vistas = [m for m in MULETILLAS if m in n]
    if vistas:
        avisos.append("Frases de relleno o con sello de IA: " + ", ".join(f"'{m}'" for m in vistas) + ".")
    if len(re.findall(r"no es solo\b.*?\bsino", n)) > 1:
        avisos.append("Más de un 'no es solo X, sino Y': la guía permite uno por pieza.")

    primera = cap.strip().split("\n")[0] if cap.strip() else ""
    if re.match(r"el problema\b", sin_tildes(primera)):
        avisos.append("Abre con 'El problema…': Humberto pidió no repetir esa apertura.")
    if tipo == "carrusel" and not 6 <= len(post.get("archivos", [])) <= 10:
        avisos.append(f"Carrusel de {len(post.get('archivos', []))} láminas: la guía dice 6 a 10.")
    if tipo == "carrusel" and len(primera) > 125:
        avisos.append(f"Primera línea de {len(primera)} caracteres: se corta antes de '… más' (máx. 125).")
    if tipo == "reel" and len(cap) > 400:
        avisos.append(f"Caption de reel de {len(cap)} caracteres: la guía dice 80 a 400.")
    return bloqueos, avisos


def revisar_pieza(pieza):
    post = json.loads((pieza / "post.json").read_text(encoding="utf-8"))
    return revisar(post)


def main():
    piezas = [pathlib.Path(a) for a in sys.argv[1:]] or sorted(
        p for p in COLA.glob("*") if (p / "post.json").exists()
        and not (p / "publicado.json").exists() and not (p / "error.json").exists())
    malas = 0
    for p in piezas:
        b, a = revisar_pieza(p)
        estado = "BLOQUEADA" if b else ("con avisos" if a else "ok")
        print(f"{p.name}: {estado}")
        for x in b:
            print(f"   ✗ {x}")
        for x in a:
            print(f"   · {x}")
        malas += bool(b)
    sys.exit(1 if malas else 0)


if __name__ == "__main__":
    main()
