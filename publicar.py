#!/usr/bin/env python3
"""Publicador de Economía & Democracia en Instagram (API Graph, inicio de sesión de Facebook).

Recorre cola/<pieza>/post.json y publica las que ya tengan su hora.
Solo usa la biblioteca estándar de Python.

post.json:
{
  "tipo": "reel" | "imagen" | "carrusel",
  "caption": "texto...",
  "archivos": ["video.mp4"]            # o ["1.jpg","2.jpg",...] para carrusel
  "publicar_en": "2026-12-06T18:30:00-05:00",   # opcional; sin esto sale ya
  "portada": "portada.jpg",             # opcional, solo reels: imagen de portada (JPEG 9:16, va como cover_url)
  "portada_ms": 1500,                   # opcional, solo reels: milisegundo de la portada (se ignora si hay "portada")
  "encuesta": {"opciones": ["Sí", "No"], "extendida": false},   # opcional: encuesta en el caption (2 a 4 opciones, máx. 25 caracteres)
  "invitar_comentarios": true           # opcional: invitación a comentar (el caption es la pregunta)
}
"tipo": "historia" publica una historia de imagen (1080x1920, JPEG, un solo archivo, sin caption ni stickers).
Una publicación lleva como máximo un complemento: encuesta o invitación a comentar, no ambos.
Al publicar escribe cola/<pieza>/publicado.json y borra los archivos de medios.
"""
import datetime as dt
import json
import os
import pathlib
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from revisar import revisar, limpiar
from facebook_publicar import cruzar

FIRMA = "Sigue a @economia_democracia: la economía de Colombia explicada con datos."

API = os.environ.get("GRAPH_VERSION", "v25.0")
GRAPH = f"https://graph.facebook.com/{API}"
RUPLOAD = f"https://rupload.facebook.com/ig-api-upload/{API}"
TOKEN = os.environ["IG_TOKEN"]
IG_ID = os.environ["IG_USER_ID"]
REPO = os.environ.get("GITHUB_REPOSITORY", "hfm1219-boop/ed-publicador")
RAMA = os.environ.get("GITHUB_REF_NAME", "main")
RAIZ = pathlib.Path(__file__).resolve().parent
COLA = RAIZ / "cola"


def llamar(metodo, url, datos=None, headers=None, cuerpo=None):
    h = {"Authorization": f"Bearer {TOKEN}"}
    h.update(headers or {})
    if datos is not None:
        cuerpo = urllib.parse.urlencode(datos).encode()
        h["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=cuerpo, headers=h, method=metodo)
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        detalle = e.read().decode(errors="replace")
        raise RuntimeError(f"{metodo} {url.split('?')[0]} -> {e.code}: {detalle}") from None


def url_publica(ruta):
    rel = ruta.relative_to(RAIZ).as_posix()
    return f"https://raw.githubusercontent.com/{REPO}/{RAMA}/{urllib.parse.quote(rel)}"


def esperar_contenedor(cid, limite=600):
    t0 = time.time()
    while True:
        st = llamar("GET", f"{GRAPH}/{cid}?fields=status_code,status")
        code = st.get("status_code")
        print(f"   contenedor {cid}: {code}")
        if code == "FINISHED":
            return
        if code in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram rechazó el medio: {st}")
        if time.time() - t0 > limite:
            raise RuntimeError(f"Tiempo agotado esperando el contenedor {cid}: {st}")
        time.sleep(10)


def publicar_contenedor(cid, intentos=8):
    """media_publish con reintentos. Meta a veces responde 9007 / 2207027 ("Media ID is not available",
    "El contenido multimedia no está listo") aunque el contenedor ya diga FINISHED (le pasó a la historia
    de la prima el 9 dic 2026). Ese error significa que NO se publicó, así que reintentar no duplica.
    Cualquier otro error se lanza de inmediato."""
    espera = 10
    for n in range(1, intentos + 1):
        try:
            return llamar("POST", f"{GRAPH}/{IG_ID}/media_publish", {"creation_id": cid})["id"]
        except RuntimeError as e:
            no_listo = "2207027" in str(e) or '"code":9007' in str(e)
            if not no_listo or n == intentos:
                raise
            print(f"   contenedor {cid} aún no listo para publicar (intento {n}/{intentos}); espero {espera} s")
            time.sleep(espera)
            espera = min(espera * 2, 60)


def complementos(post):
    """Encuesta o invitación a comentar en el caption (API con inicio de sesión de Facebook, desde sep 2026)."""
    enc, inv = post.get("encuesta"), post.get("invitar_comentarios")
    if enc and inv:
        raise RuntimeError("Una publicación lleva encuesta o invitación a comentar, no ambas")
    if enc:
        ops = enc.get("opciones") or []
        if not 2 <= len(ops) <= 4 or any(not 1 <= len(o) <= 25 for o in ops):
            raise RuntimeError("La encuesta lleva de 2 a 4 opciones de 1 a 25 caracteres")
        poll = {f"option_{l}": o for l, o in zip("abcd", ops)}
        datos = {"poll_attachment": json.dumps(poll, ensure_ascii=False)}
        if enc.get("extendida"):
            datos["is_poll_duration_extended"] = "true"
        return datos
    if inv:
        return {"is_comment_prompt_used": "true"}
    return {}


def contenedor_reel(video, caption, portada_ms=None, extra=None, portada=None):
    datos = {"media_type": "REELS", "upload_type": "resumable", "caption": caption, "share_to_feed": "true"}
    datos.update(extra or {})
    if portada is not None:
        datos["cover_url"] = url_publica(portada)  # Meta la descarga de raw.githubusercontent.com
    elif portada_ms is not None:
        datos["thumb_offset"] = str(portada_ms)
    cid = llamar("POST", f"{GRAPH}/{IG_ID}/media", datos)["id"]
    cuerpo = video.read_bytes()
    llamar("POST", f"{RUPLOAD}/{cid}", headers={
        "Authorization": f"OAuth {TOKEN}", "offset": "0", "file_size": str(len(cuerpo)),
        "Content-Type": "application/octet-stream"}, cuerpo=cuerpo)
    return cid


def contenedor_imagen(img, caption=None, en_carrusel=False, extra=None, historia=False):
    datos = {"image_url": url_publica(img)}
    if historia:
        datos["media_type"] = "STORIES"
    elif en_carrusel:
        datos["is_carousel_item"] = "true"
    else:
        datos["caption"] = caption
        datos.update(extra or {})
    return llamar("POST", f"{GRAPH}/{IG_ID}/media", datos)["id"]


def con_firma(caption, post):
    """Firma para seguir la cuenta (decisión de Humberto, 27 dic 2026). No cuenta como el pedido del post.
    Va antes de los hashtags. "firma": false en post.json la quita."""
    if post.get("tipo") == "historia" or post.get("firma") is False or "@economia_democracia" in caption:
        return caption
    m = re.search(r"(?:\s*#\w+)+\s*$", caption)
    cuerpo = caption[:m.start()].rstrip() if m else caption.rstrip()
    tags = m.group(0).strip() if m else ""
    return cuerpo + "\n\n" + FIRMA + ("\n\n" + tags if tags else "")


def publicar(pieza):
    post = json.loads((pieza / "post.json").read_text(encoding="utf-8"))
    tipo, caption = post["tipo"], post.get("caption", "")
    archivos = [pieza / a for a in post["archivos"]]
    for a in archivos:
        if not a.exists():
            raise RuntimeError(f"Falta el archivo {a.name}")
    bloqueos, _ = revisar(post)
    if bloqueos:
        raise RuntimeError("Control del caption: " + " | ".join(bloqueos))
    caption = con_firma(limpiar(caption), post)
    extra = complementos(post)
    if tipo == "historia":
        if extra:
            raise RuntimeError("Las historias no admiten encuesta ni invitación a comentar por la API")
        cid = contenedor_imagen(archivos[0], historia=True)
    elif tipo == "reel":
        portada = pieza / post["portada"] if post.get("portada") else None
        if portada is not None and not portada.exists():
            raise RuntimeError(f"Falta la portada {portada.name}")
        aviso_portada = None
        try:
            cid = contenedor_reel(archivos[0], caption, post.get("portada_ms"), extra, portada)
            esperar_contenedor(cid)
        except Exception as e:
            if portada is None:
                raise
            # Una portada rechazada no debe frenar el reel: se reintenta sin ella.
            aviso_portada = f"sin portada: {e}"[:300]
            print(f"   ! portada rechazada, reintento sin ella ({e})")
            cid = contenedor_reel(archivos[0], caption, post.get("portada_ms"), extra)
    elif tipo == "imagen":
        cid = contenedor_imagen(archivos[0], caption, extra=extra)
    elif tipo == "carrusel":
        if not 2 <= len(archivos) <= 10:
            raise RuntimeError("Un carrusel lleva de 2 a 10 imágenes")
        hijos = [contenedor_imagen(a, en_carrusel=True) for a in archivos]
        for h in hijos:
            esperar_contenedor(h)
        cid = llamar("POST", f"{GRAPH}/{IG_ID}/media", {
            "media_type": "CAROUSEL", "children": ",".join(hijos), "caption": caption, **extra})["id"]
    else:
        raise RuntimeError(f"Tipo desconocido: {tipo}")
    esperar_contenedor(cid)
    media_id = publicar_contenedor(cid)
    info = llamar("GET", f"{GRAPH}/{media_id}?fields=permalink,timestamp")
    res = {"media_id": media_id, **info}
    if tipo == "reel" and post.get("portada"):
        res["portada"] = aviso_portada or "ok"
    res["facebook"] = cruzar(post, archivos, url_publica, caption)
    print(f"   Facebook: {res['facebook'].get('estado')}")
    if extra:
        try:
            est = llamar("GET", f"{GRAPH}/{media_id}?fields=caption_add_on_attachment_status")
            res["complemento"] = est.get("caption_add_on_attachment_status")
        except Exception as e:  # el post ya salió; solo se registra
            res["complemento"] = f"sin confirmar: {e}"[:300]
    return res


def agregar_regla_fuente(post, permalink, nombre):
    """Si post.json trae "dm_fuente", deja lista la regla del bot de FUENTE para esa publicación."""
    import re
    mensaje = post.get("dm_fuente")
    m = re.search(r"/(?:reel|p|tv)/([^/?#]+)", permalink or "")
    if not mensaje or not m:
        return
    ruta = RAIZ / "fuente.json"
    cfg = json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else {"modo": "prueba", "reglas": []}
    if any(r.get("codigo") == m.group(1) for r in cfg["reglas"]):
        return
    cfg["reglas"].append({"codigo": m.group(1), "tema": post.get("tema", nombre),
                          "palabra": post.get("palabra_fuente", "FUENTE"), "mensaje": mensaje})
    ruta.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def vencida(post, ahora):
    cuando = post.get("publicar_en")
    return not cuando or dt.datetime.fromisoformat(cuando) <= ahora


def main():
    ahora = dt.datetime.now(dt.timezone.utc)
    fallos = 0
    for pieza in sorted(p for p in COLA.glob("*") if (p / "post.json").exists()):
        if (pieza / "publicado.json").exists() or (pieza / "error.json").exists():
            continue
        post = json.loads((pieza / "post.json").read_text(encoding="utf-8"))
        b, a = revisar(post)
        rev = pieza / "revision.json"
        nuevo = json.dumps({"bloqueos": b, "avisos": a}, ensure_ascii=False, indent=2)
        if b or a:
            if not rev.exists() or rev.read_text(encoding="utf-8") != nuevo:
                rev.write_text(nuevo, encoding="utf-8")
        elif rev.exists():
            rev.unlink()
        if not vencida(post, ahora):
            print(f"· {pieza.name}: programada para {post['publicar_en']}" + (" · BLOQUEADA por el control del caption" if b else ""))
            continue
        print(f"→ Publicando {pieza.name} ({post['tipo']})")
        try:
            res = publicar(pieza)
            (pieza / "publicado.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
            for a in post["archivos"] + ([post["portada"]] if post.get("portada") else []):
                (pieza / a).unlink(missing_ok=True)
            agregar_regla_fuente(post, res.get("permalink"), pieza.name)
            print(f"   ✓ {res.get('permalink')}")
        except Exception as e:  # una pieza fallida no frena las demás
            fallos += 1
            (pieza / "error.json").write_text(json.dumps({"error": str(e), "cuando": ahora.isoformat()},
                                                         ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"   ✗ {e}")
    sys.exit(1 if fallos else 0)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "verificar":
        print(json.dumps(llamar("GET", f"{GRAPH}/me?fields=id,name"), ensure_ascii=False))
        print(json.dumps(llamar("GET", f"{GRAPH}/{IG_ID}?fields=username,followers_count,media_count"), ensure_ascii=False))
        print(json.dumps(llamar("GET", f"{GRAPH}/{IG_ID}/content_publishing_limit?fields=config,quota_usage"), ensure_ascii=False))
        medios = llamar("GET", f"{GRAPH}/{IG_ID}/media?fields=timestamp,media_product_type,permalink,caption&limit=5")
        for m in medios.get("data", []):
            print(m.get("timestamp"), m.get("media_product_type"), m.get("permalink"), "|", (m.get("caption") or "SIN CAPTION")[:70].replace("\n", " "))
    else:
        main()
