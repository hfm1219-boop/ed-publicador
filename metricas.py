#!/usr/bin/env python3
"""Métricas de Economía & Democracia (API Graph de Instagram, permiso instagram_manage_insights).

Lee las publicaciones de la cuenta y sus estadísticas, y escribe:
  estado/metricas.json  datos por publicación (para que Claude los lea)
  estado/metricas.md    reporte legible: últimos 14 días frente a la mediana

Métrica principal: cuántas veces supera cada pieza la mediana de su propio formato
(reel o carrusel/imagen) en los últimos 90 días. Vistas, guardados y compartidos pesan
más que los me gusta. Solo biblioteca estándar.
"""
import datetime as dt
import json
import os
import pathlib
import statistics
import urllib.error
import urllib.parse
import urllib.request

API = os.environ.get("GRAPH_VERSION", "v25.0")
GRAPH = f"https://graph.facebook.com/{API}"
TOKEN = os.environ["IG_TOKEN"]
IG_ID = os.environ["IG_USER_ID"]
RAIZ = pathlib.Path(__file__).resolve().parent
ESTADO = RAIZ / "estado"
TZ = dt.timezone(dt.timedelta(hours=-5))
HOY = dt.datetime.now(TZ)
VENTANA_MEDIANA = 90
VENTANA_REPORTE = 14
MAX_POSTS = 200

METRICAS = {
    "REELS": ["views", "reach", "saved", "shares", "likes", "comments", "total_interactions",
              "ig_reels_avg_watch_time"],
    "FEED": ["views", "reach", "saved", "shares", "likes", "comments", "total_interactions",
             "profile_visits", "follows"],
}


def get(ruta, params=None):
    q = urllib.parse.urlencode(params or {})
    url = f"{GRAPH}/{ruta}" + (f"?{q}" if q else "")
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {TOKEN}"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"GET {ruta} -> {e.code}: {e.read().decode(errors='replace')[:300]}") from None


def insights(media_id, tipo):
    """Pide todas las métricas juntas; si Meta rechaza una, las pide una por una."""
    nombres = METRICAS["REELS" if tipo == "REELS" else "FEED"]
    def leer(lista):
        r = get(f"{media_id}/insights", {"metric": ",".join(lista)})
        return {d["name"]: (d.get("values") or [{}])[0].get("value", d.get("total_value", {}).get("value"))
                for d in r.get("data", [])}
    try:
        return leer(nombres), []
    except RuntimeError:
        out, fallas = {}, []
        for n in nombres:
            try:
                out.update(leer([n]))
            except RuntimeError:
                fallas.append(n)
        return out, fallas


def temas_de_la_cola():
    """permalink -> tema, según cola/*/publicado.json y post.json."""
    m = {}
    for pub in (RAIZ / "cola").glob("*/publicado.json"):
        try:
            p = json.loads(pub.read_text())
            post = json.loads((pub.parent / "post.json").read_text())
            link = p.get("permalink") or ""
            code = link.rstrip("/").split("/")[-1]
            if code:
                m[code] = post.get("tema") or pub.parent.name
        except Exception:
            pass
    return m


def mediana(vals):
    vals = [v for v in vals if isinstance(v, (int, float))]
    return statistics.median(vals) if vals else None


def main():
    ESTADO.mkdir(exist_ok=True)
    cuenta = get(IG_ID, {"fields": "username,followers_count,media_count"})
    posts, after = [], None
    campos = "id,caption,permalink,timestamp,media_type,media_product_type"
    while len(posts) < MAX_POSTS:
        params = {"fields": campos, "limit": 50}
        if after:
            params["after"] = after
        r = get(f"{IG_ID}/media", params)
        posts += r.get("data", [])
        after = r.get("paging", {}).get("cursors", {}).get("after")
        if not r.get("paging", {}).get("next"):
            break

    temas = temas_de_la_cola()
    filas, sin_datos = [], 0
    for p in posts:
        fecha = dt.datetime.strptime(p["timestamp"], "%Y-%m-%dT%H:%M:%S%z").astimezone(TZ)
        dias = (HOY - fecha).days
        tipo = "REELS" if p.get("media_product_type") == "REELS" else "FEED"
        met, fallas = ({}, [])
        if dias <= VENTANA_MEDIANA:
            try:
                met, fallas = insights(p["id"], tipo)
            except RuntimeError:
                sin_datos += 1
        code = (p.get("permalink") or "").rstrip("/").split("/")[-1]
        cap = (p.get("caption") or "").strip().split("\n")[0][:110]
        cap_full = (p.get("caption") or "")[:300]
        filas.append({
            "codigo": code, "permalink": p.get("permalink"), "fecha": fecha.strftime("%Y-%m-%d %H:%M"),
            "dias": dias, "formato": "reel" if tipo == "REELS" else p.get("media_type", "").lower(),
            "tema": temas.get(code), "primera_linea": cap, "caption_completo": cap_full, "metricas": met, "no_disponibles": fallas,
        })

    # Mediana por formato (reel frente a carrusel/imagen) en la ventana
    def grupo(f):
        return "reel" if f["formato"] == "reel" else "feed"
    base = {}
    for g in ("reel", "feed"):
        en_ventana = [f for f in filas if grupo(f) == g and f["dias"] <= VENTANA_MEDIANA and f["dias"] >= 2]
        base[g] = {k: mediana([f["metricas"].get(k) for f in en_ventana])
                   for k in ("views", "reach", "saved", "shares", "likes", "comments")}
        base[g]["n"] = len(en_ventana)
    for f in filas:
        b = base[grupo(f)]
        f["multiplo"] = {k: round(f["metricas"][k] / b[k], 2)
                         for k in ("views", "saved", "shares")
                         if isinstance(f["metricas"].get(k), (int, float)) and b.get(k)}

    salida = {"actualizado": HOY.strftime("%Y-%m-%d %H:%M"), "cuenta": cuenta, "mediana_90_dias": base,
              "publicaciones": filas, "sin_datos": sin_datos}
    (ESTADO / "metricas.json").write_text(json.dumps(salida, ensure_ascii=False, indent=1))

    # Reporte legible
    L = [f"# Métricas de @{cuenta.get('username')} · {salida['actualizado']} (hora de Bogotá)", "",
         f"Seguidores: {cuenta.get('followers_count')} · Publicaciones: {cuenta.get('media_count')}", "",
         "## Mediana de los últimos 90 días (piezas con 2 días o más)", "",
         "| Formato | Piezas | Vistas | Alcance | Guardados | Compartidos | Me gusta |", "|---|---|---|---|---|---|---|"]
    for g, nom in (("reel", "Reel"), ("feed", "Carrusel o imagen")):
        b = base[g]
        L.append(f"| {nom} | {b['n']} | {b['views']} | {b['reach']} | {b['saved']} | {b['shares']} | {b['likes']} |")
    L += ["", f"## Últimos {VENTANA_REPORTE} días", "",
          "| Fecha | Formato | Tema o primera línea | Vistas | Alcance | Guardados | Compartidos | × mediana (vistas) | Tiempo medio visto (reel) |",
          "|---|---|---|---|---|---|---|---|---|"]
    for f in sorted([f for f in filas if f["dias"] <= VENTANA_REPORTE], key=lambda x: x["fecha"], reverse=True):
        m = f["metricas"]
        etiqueta = f["tema"] or f["primera_linea"][:60]
        L.append(f"| {f['fecha'][:10]} | {f['formato']} | [{etiqueta}]({f['permalink']}) | {m.get('views', '—')} | "
                 f"{m.get('reach', '—')} | {m.get('saved', '—')} | {m.get('shares', '—')} | {f['multiplo'].get('views', '—')} | "
                 f"{str(round(m['ig_reels_avg_watch_time'] / 1000, 1)) + ' s' if isinstance(m.get('ig_reels_avg_watch_time'), (int, float)) else '—'} |")
    maduras = [f for f in filas if 7 <= f["dias"] <= VENTANA_MEDIANA and f["multiplo"].get("views")]
    if maduras:
        orden = sorted(maduras, key=lambda x: x["multiplo"]["views"], reverse=True)
        L += ["", "## Lo que más superó su mediana (90 días, piezas con 7 días o más)", ""]
        for f in orden[:5]:
            L.append(f"- {f['multiplo']['views']}× · {f['formato']} · {f['tema'] or f['primera_linea'][:70]} ({f['permalink']})")
        L += ["", "## Lo que quedó más abajo", ""]
        for f in (orden[5:][-5:][::-1] if len(orden) > 5 else []):
            L.append(f"- {f['multiplo']['views']}× · {f['formato']} · {f['tema'] or f['primera_linea'][:70]} ({f['permalink']})")
    if base["reel"]["n"] < 5 or base["feed"]["n"] < 5:
        L.append("")
        L.append(f"Ojo: pocas piezas para comparar (reels {base['reel']['n']}, carruseles o imágenes {base['feed']['n']}); los múltiplos todavía son una señal débil.")
    L += ["", "Nota: los posts pautados inflan sus números; marcarlos antes de sacar conclusiones."]
    if sin_datos:
        L.append(f"Aviso: {sin_datos} publicaciones recientes no devolvieron estadísticas.")
    try:
        from facebook import escribir as escribir_facebook
        L += escribir_facebook(filas)
    except Exception as e:  # Facebook es un dato aparte: nunca frena las métricas de Instagram
        L += ["", f"Facebook: no se pudo leer ({str(e)[:200]})."]
    (ESTADO / "metricas.md").write_text("\n".join(L) + "\n")

    # Comentarios de los últimos 14 días, sin nombres de usuario (el repositorio es público).
    # Sirven para sacar ganchos y temas con las palabras de la audiencia. Se omiten los "FUENTE".
    coment = []
    for p_, f in zip(posts, filas):
        if f["dias"] > VENTANA_REPORTE:
            continue
        try:
            r = get(f"{p_['id']}/comments", {"fields": "text,timestamp,like_count", "limit": 50})
        except RuntimeError:
            continue
        for c in r.get("data", []):
            t = (c.get("text") or "").strip()
            if not t or t.lower().strip(" .!¡") in ("fuente",):
                continue
            coment.append({"post": f["codigo"], "tema": f["tema"] or f["primera_linea"][:60],
                           "fecha": c.get("timestamp"), "me_gusta": c.get("like_count"), "texto": t[:500]})
    (ESTADO / "comentarios.json").write_text(json.dumps(
        {"actualizado": salida["actualizado"], "comentarios": coment}, ensure_ascii=False, indent=1))
    print(f"ok: {len(filas)} publicaciones, sin datos: {sin_datos}, comentarios: {len(coment)}")


if __name__ == "__main__":
    main()
