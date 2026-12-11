#!/usr/bin/env python3
"""Métricas de Facebook de Economía & Democracia, como dato aparte (no entran en las medianas).

Los reels y posts de Instagram pueden salir cruzados en la página de Facebook. Este módulo
lee lo publicado en la página en los últimos 30 días, sus estadísticas, y lo empareja con
la pieza de Instagram por el texto o por la hora. Escribe estado/facebook.json.
Si a un permiso le falta algo, lo anota en "errores" y sigue.
"""
import datetime as dt
import json
import os
import unicodedata

from metricas import get, ESTADO, TZ, HOY

PAGE_ID = os.environ.get("FB_PAGE_ID", "256784880861401")
DIAS = 30


def norm(s):
    s = unicodedata.normalize("NFKD", s or "")
    return " ".join("".join(c for c in s if not unicodedata.combining(c)).lower().split())


def get_page(ruta, token, params=None):
    """Llamada con el token de la página (sin el encabezado del token de Instagram)."""
    import urllib.error, urllib.parse, urllib.request
    from metricas import GRAPH
    url = f"{GRAPH}/{ruta}?" + urllib.parse.urlencode({**(params or {}), "access_token": token})
    try:
        with urllib.request.urlopen(url, timeout=60) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"GET {ruta} -> {e.code}: {e.read().decode(errors='replace')[:300]}") from None


def valores(r):
    out = {}
    for d in r.get("data", []):
        v = (d.get("values") or [{}])[0].get("value", d.get("total_value", {}).get("value"))
        out[d["name"]] = v
    return out


# Métricas de posts (carruseles, imágenes). Meta ha retirado y renombrado varias métricas de páginas,
# así que se pide cada una por separado y se descartan las que la API rechace, sin frenar el resto.
# Retiradas por Meta (la API responde #100): post_impressions, post_impressions_unique.
# post_total_media_view_unique devuelve 0 aunque haya vistas (dic 2026): no se usa.
POST_INSIGHTS = ["post_media_view", "post_clicks"]


def metricas_post(post_id, token, errores, rechazadas):
    met = {}
    try:  # interacción visible: siempre disponible con pages_read_engagement
        r = get_page(post_id, token, {"fields": "reactions.summary(true).limit(0),comments.summary(true).limit(0),shares"})
        met["reacciones"] = r.get("reactions", {}).get("summary", {}).get("total_count", 0)
        met["comentarios"] = r.get("comments", {}).get("summary", {}).get("total_count", 0)
        met["compartidos"] = r.get("shares", {}).get("count", 0)
    except Exception as e:
        errores.append(f"post {post_id} (interacción): {str(e)[:160]}")
    for m in POST_INSIGHTS:
        if m in rechazadas:
            continue
        try:
            v = valores(get_page(f"{post_id}/insights", token, {"metric": m})).get(m)
            if isinstance(v, dict):
                v = sum(x for x in v.values() if isinstance(x, (int, float)))
            if v is not None:
                met[m] = v
        except Exception as e:
            rechazadas.add(m)
            errores.append(f"métrica de post {m} no disponible: {str(e)[:120]}")
    return met


def resumen(p):
    """Texto corto y legible de las estadísticas de una pieza."""
    m = p["metricas"]
    if not m:
        return "—"
    partes = []
    if "fb_reels_total_plays" in m:
        partes.append(f"{m['fb_reels_total_plays']} reproducciones")
        if m.get("post_video_avg_time_watched"):
            partes.append(f"{m['post_video_avg_time_watched'] / 1000:.1f} s promedio")
        ret = m.get("post_video_retention_graph") or {}
        for seg in ("5", "10"):
            if seg in ret:
                partes.append(f"{round(ret[seg] * 100)} % a los {seg} s")
    for clave, nombre in (("post_media_view", "vistas"), ("post_clicks", "clics")):
        if clave == "post_media_view" and "fb_reels_total_plays" in m:
            continue  # en reels repite las reproducciones
        if m.get(clave) or clave == "post_media_view":
            partes.append(f"{m[clave]} {nombre}")
    for clave in ("reacciones", "comentarios", "compartidos"):
        if m.get(clave):
            partes.append(f"{m[clave]} {clave}")
    return ", ".join(partes) or "0"


def leer(filas_ig):
    errores, piezas = [], []
    try:
        token = get(PAGE_ID, {"fields": "access_token"})["access_token"]
    except Exception as e:
        return {"errores": [f"token de página: {e}"], "piezas": []}
    desde = HOY - dt.timedelta(days=DIAS)

    fuentes = [("reel", f"{PAGE_ID}/video_reels", "id,description,created_time,permalink_url"),
               ("post", f"{PAGE_ID}/posts", "id,message,created_time,permalink_url")]
    sin_permiso = False
    rechazadas = set()  # métricas de post que la API no acepta: se piden una sola vez por corrida
    for clase, ruta, campos in fuentes:
        try:
            r = get_page(ruta, token, {"fields": campos, "limit": 50})
        except Exception as e:
            errores.append(f"{ruta}: {e}")
            continue
        for x in r.get("data", []):
            fecha = dt.datetime.strptime(x["created_time"], "%Y-%m-%dT%H:%M:%S%z").astimezone(TZ)
            if fecha < desde:
                continue
            texto = x.get("description") or x.get("message") or ""
            met = {}
            if clase == "reel" and not sin_permiso:
                try:
                    met = valores(get_page(f"{x['id']}/video_insights", token))
                except Exception as e:
                    if "read_insights" in str(e):
                        sin_permiso = True
                        errores.append("Falta el permiso read_insights en el token: sin estadísticas de Facebook. Se listan las piezas, pero sin números.")
                    else:
                        errores.append(f"{clase} {x['id']}: {str(e)[:200]}")
            elif clase == "post":
                met = metricas_post(x["id"], token, errores, rechazadas)
            piezas.append({"clase": clase, "id": x["id"], "fecha": fecha.strftime("%Y-%m-%d %H:%M"),
                           "permalink": x.get("permalink_url"), "primera_linea": texto.strip().split("\n")[0][:110],
                           "metricas": met, "_texto": texto, "_fecha": fecha})

    # Emparejar con Instagram: mismo comienzo del texto, o la hora más cercana (máx. 3 h)
    vistos = set()
    for p in piezas:
        n = norm(p.pop("_texto"))[:60]
        f = p.pop("_fecha")
        cand = [i for i in filas_ig if n and norm(i.get("caption_completo", i["primera_linea"]))[:60] == n]
        if not cand:
            cand = sorted((i for i in filas_ig if abs((dt.datetime.strptime(i["fecha"], "%Y-%m-%d %H:%M").replace(tzinfo=TZ) - f).total_seconds()) <= 3 * 3600),
                          key=lambda i: abs((dt.datetime.strptime(i["fecha"], "%Y-%m-%d %H:%M").replace(tzinfo=TZ) - f).total_seconds()))
        if cand and cand[0]["codigo"] not in vistos:
            p["instagram"] = cand[0]["codigo"]
            vistos.add(cand[0]["codigo"])
    # Un reel también aparece en /posts: se unen por fecha y primera línea, y el post aporta la interacción
    unicas, ya, por_clave = [], set(), {}
    for p in sorted(piezas, key=lambda x: x["clase"] != "reel"):
        clave = (p["fecha"], norm(p["primera_linea"])[:40])
        if clave in por_clave:
            por_clave[clave]["metricas"].update({k: v for k, v in p["metricas"].items() if v is not None})
            continue
        por_clave[clave] = p
        k = p.get("instagram") or p["id"]
        if k in ya:
            continue
        ya.add(k)
        unicas.append(p)
    return {"errores": errores, "piezas": sorted(unicas, key=lambda x: x["fecha"], reverse=True)}


def escribir(filas_ig):
    res = leer(filas_ig)
    res["actualizado"] = HOY.strftime("%Y-%m-%d %H:%M")
    res["nota"] = "Dato aparte: no entra en las medianas ni en los múltiplos, que son solo de Instagram."
    (ESTADO / "facebook.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str))
    L = ["", "## Facebook (dato aparte, últimos 30 días)", ""]
    if res["piezas"]:
        L += ["| Fecha | Tipo | Primera línea | Pieza de Instagram | Estadísticas |", "|---|---|---|---|---|"]
        for p in res["piezas"][:20]:
            m = resumen(p)
            L.append(f"| {p['fecha'][:10]} | {p['clase']} | [{p['primera_linea'][:50]}]({p['permalink']}) | {p.get('instagram', '—')} | {m} |")
    else:
        L.append("Sin publicaciones leídas en la página.")
    if res["errores"]:
        L += ["", f"Errores al leer Facebook ({len(res['errores'])}): " + " · ".join(res["errores"][:3])]
    return L
