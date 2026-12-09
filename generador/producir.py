#!/usr/bin/env python3
"""Produce los reels pendientes de guiones/ y los deja en la cola.

Por cada guiones/<id>.json que no tenga guiones/<id>.hecho.json:
  1. Pide la voz a ElevenLabs con los tiempos de cada palabra (gasta créditos; una sola vez por guion).
  2. Renderiza el MP4 con render_reel.py y le mezcla efectos de sonido con sfx.py.
  3. Crea cola/<fecha>_<id>/ con reel.mp4 y post.json (caption, hora, DM de FUENTE).
  4. Escribe guiones/<id>.hecho.json para no volver a gastar créditos.

Campos extra del guion (además de texto, escenas, fuente, tema):
  "publicar_en": "2026-12-12T06:00:00-05:00",   # obligatorio; 06:00 noticia y coyuntura, 18:30 ideas, autores y atemporales
  "caption": "...",                             # obligatorio
  "dm_fuente": "Hola {nombre}, ...",            # opcional (activa el bot de FUENTE)
  "voz": "dmhH2prAmoohn8gIhBca",                # opcional; por defecto la voz de ED
  "portada": {"kicker": "...", "titulo": "...",  # opcional; sin esto la portada sale de la primera escena
              "destacado": "...", "bajada": "..."}
"""
import json
import os
import pathlib
import subprocess
import sys
import urllib.error
import urllib.request

RAIZ = pathlib.Path(__file__).resolve().parent.parent
GUIONES = RAIZ / "guiones"
COLA = RAIZ / "cola"
GEN = RAIZ / "generador"
VOZ_ED = "dmhH2prAmoohn8gIhBca"
MODELO = os.environ.get("ED_MODELO", "eleven_multilingual_v2")
KEY = os.environ.get("ELEVENLABS_API_KEY", "")


def pedir_voz(texto, voz, destino):
    cuerpo = json.dumps({"text": texto, "model_id": MODELO,
                         "voice_settings": {"stability": 0.45, "similarity_boost": 0.8,
                                            "style": 0.15, "use_speaker_boost": True}}).encode()
    req = urllib.request.Request(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voz}/with-timestamps?output_format=mp3_44100_128",
        data=cuerpo, method="POST",
        headers={"xi-api-key": KEY, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            destino.write_bytes(r.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"ElevenLabs respondió {e.code}: {e.read().decode(errors='replace')[:400]}") from None


def producir(g):
    gid = g.stem
    spec = json.loads(g.read_text(encoding="utf-8"))
    falta = [k for k in ("texto", "escenas", "caption", "publicar_en") if not spec.get(k)]
    if falta:
        print(f"· {gid}: le falta {', '.join(falta)}; no se produce")
        return False
    voz_json = GUIONES / f"{gid}.voz.json"
    if not voz_json.exists():
        if not KEY:
            raise RuntimeError("Falta el secreto ELEVENLABS_API_KEY en GitHub")
        print(f"→ {gid}: generando voz")
        pedir_voz(spec["texto"], spec.get("voz", VOZ_ED), voz_json)
    fecha = spec["publicar_en"][:10]
    destino = COLA / f"{fecha}_{gid}"
    destino.mkdir(parents=True, exist_ok=True)
    print(f"→ {gid}: renderizando")
    crudo = destino / "reel_sin_sfx.mp4"
    subprocess.run([sys.executable, str(GEN / "render_reel.py"), str(g), "--voz", str(voz_json),
                    "-o", str(crudo)], check=True)
    # Efectos de sonido (whoosh, golpe, swoosh). Si algo falla, el reel sale igual, solo con la voz.
    try:
        subprocess.run([sys.executable, str(GEN / "sfx.py"), str(crudo), str(destino / "reel.mp4")], check=True)
        crudo.unlink()
    except Exception as e:
        print(f"   ! {gid}: sin efectos de sonido ({e})")
        crudo.replace(destino / "reel.mp4")
    pathlib.Path(str(crudo) + ".escenas.json").unlink(missing_ok=True)
    post = {"tipo": "reel", "caption": spec["caption"], "archivos": ["reel.mp4"],
            "publicar_en": spec["publicar_en"], "tema": spec.get("titulo", gid)}
    # Portada (cover_url). Si falla, el reel sale igual con el primer cuadro como portada.
    try:
        subprocess.run([sys.executable, str(GEN / "portada.py"), str(g), "-o", str(destino / "portada.jpg")], check=True)
        post["portada"] = "portada.jpg"
    except Exception as e:
        print(f"   ! {gid}: sin portada ({e})")
    if spec.get("dm_fuente"):
        post["dm_fuente"] = spec["dm_fuente"]
    (destino / "post.json").write_text(json.dumps(post, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (GUIONES / f"{gid}.hecho.json").write_text(json.dumps(
        {"cola": destino.relative_to(RAIZ).as_posix(), "publicar_en": spec["publicar_en"]},
        ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"   ✓ {destino.relative_to(RAIZ)}")
    return True


def main():
    errores = 0
    for g in sorted(GUIONES.glob("*.json")):
        if g.name.endswith((".voz.json", ".hecho.json", ".palabras.json")):
            continue
        if (GUIONES / f"{g.stem}.hecho.json").exists():
            continue
        try:
            producir(g)
        except Exception as e:
            errores += 1
            print(f"   ✗ {g.stem}: {e}")
    sys.exit(1 if errores else 0)


if __name__ == "__main__":
    main()
