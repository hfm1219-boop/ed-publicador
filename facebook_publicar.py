#!/usr/bin/env python3
"""Cruza a la página de Facebook lo que publicar.py acaba de sacar en Instagram.

Decisión de Humberto (27 dic 2026): todo lo de la cola sale también en Facebook, salvo historias.
Un fallo en Facebook nunca frena ni deshace la publicación de Instagram: queda anotado en
publicado.json bajo "facebook".

post.json puede traer "facebook": false para no cruzar una pieza.

Usa el token de página (PAGE_TOKEN, lo saca vigia.yml); si no está, lo pide con IG_TOKEN.
Uso de prueba (no publica nada visible): python3 facebook_publicar.py prueba <imagen.jpg> [video.mp4]
"""
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

API = os.environ.get("GRAPH_VERSION", "v25.0")
GRAPH = f"https://graph.facebook.com/{API}"
PAGE_ID = os.environ.get("FB_PAGE_ID", "256784880861401")
FIRMA_IG = "Sigue a @economia_democracia: la economía de Colombia explicada con datos."


def _token():
    t = os.environ.get("PAGE_TOKEN")
    if t:
        return t
    r = _llamar("GET", f"{GRAPH}/{PAGE_ID}?fields=access_token", token=os.environ["IG_TOKEN"])
    return r["access_token"]


def _llamar(metodo, url, datos=None, token=None, headers=None, cuerpo=None):
    h = {"Authorization": f"Bearer {token}"}
    h.update(headers or {})
    if datos is not None:
        cuerpo = urllib.parse.urlencode(datos).encode()
        h["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=cuerpo, headers=h, method=metodo)
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{metodo} {url.split('?')[0]} -> {e.code}: {e.read().decode(errors='replace')[:400]}") from None


def texto_facebook(caption, post):
    """En Facebook no funcionan el bot de FUENTE ni la firma con @ de Instagram: se quitan esas líneas."""
    palabra = (post.get("palabra_fuente") or "FUENTE")
    texto = re.sub(rf"[^.\n!?]*\bcomenta\W+{re.escape(palabra)}\b[^.\n!?]*[.!?]?", "", caption, flags=re.I)
    texto = texto.replace(FIRMA_IG, "")
    texto = "\n".join(l.rstrip() for l in texto.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]{2,}", " ", texto)).strip()


def _foto(url_img, token, publicada, mensaje=None):
    datos = {"url": url_img, "published": "true" if publicada else "false"}
    if mensaje:
        datos["message"] = mensaje
    return _llamar("POST", f"{GRAPH}/{PAGE_ID}/photos", datos, token)["id"]


def _reel(video, descripcion, token, estado="PUBLISHED"):
    ini = _llamar("POST", f"{GRAPH}/{PAGE_ID}/video_reels", {"upload_phase": "start"}, token)
    vid = ini["video_id"]
    url_subida = ini.get("upload_url") or f"https://rupload.facebook.com/video-upload/{API}/{vid}"
    cuerpo = video.read_bytes()
    _llamar("POST", url_subida, token=token, headers={
        "Authorization": f"OAuth {token}", "offset": "0", "file_size": str(len(cuerpo)),
        "Content-Type": "application/octet-stream"}, cuerpo=cuerpo)
    _llamar("POST", f"{GRAPH}/{PAGE_ID}/video_reels", {
        "upload_phase": "finish", "video_id": vid, "video_state": estado, "description": descripcion}, token)
    return vid


def cruzar(post, archivos, url_publica, caption):
    """Publica en la página. Devuelve un dict para publicado.json; nunca lanza excepción."""
    tipo = post.get("tipo")
    if tipo == "historia" or post.get("facebook") is False:
        return {"estado": "no se cruza"}
    try:
        token = _token()
        texto = texto_facebook(caption, post)
        if tipo == "reel":
            return {"estado": "ok", "video_id": _reel(archivos[0], texto, token)}
        if tipo == "imagen":
            return {"estado": "ok", "post_id": _foto(url_publica(archivos[0]), token, True, texto)}
        if tipo == "carrusel":
            ids = [_foto(url_publica(a), token, False) for a in archivos]
            datos = {"message": texto}
            for i, f in enumerate(ids):
                datos[f"attached_media[{i}]"] = json.dumps({"media_fbid": f})
            return {"estado": "ok", "post_id": _llamar("POST", f"{GRAPH}/{PAGE_ID}/feed", datos, token)["id"]}
        return {"estado": f"tipo {tipo} no se cruza"}
    except Exception as e:
        return {"estado": "error", "error": str(e)[:500]}


def prueba(img_url, video=None):
    """Sube una foto sin publicar (y un reel en borrador si se da) y los borra. No queda nada visible."""
    token = _token()
    fid = _foto(img_url, token, False)
    print("foto sin publicar:", fid)
    print("borrada:", _llamar("DELETE", f"{GRAPH}/{fid}", token=token))
    if video:
        import pathlib
        try:
            vid = _reel(pathlib.Path(video), "prueba", token, estado="DRAFT")
            print("reel en borrador:", vid)
            print("borrado:", _llamar("DELETE", f"{GRAPH}/{vid}", token=token))
        except Exception as e:
            print("reel en borrador falló:", e)


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "prueba":
        prueba(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
