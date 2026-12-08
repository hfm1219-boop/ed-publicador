#!/usr/bin/env python3
"""Generador de reels de Economía & Democracia.

Uso:
  python3 render_reel.py guion.json -o reel.mp4 [--voz voz.json] [--fps 30]

guion.json  -> texto hablado + escenas (cada escena arranca cuando la voz dice su "cue").
voz.json    -> respuesta de ElevenLabs /with-timestamps (audio_base64 + alignment).
               Sin --voz, el video sale mudo con tiempos estimados (160 palabras/min) para revisar el diseño.
"""
import argparse, base64, json, re, subprocess, sys, tempfile, unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
TAIL = 1.2  # segundos después de la última palabra


def norm(s):
    s = unicodedata.normalize('NFD', s.lower())
    s = ''.join(c for c in s if unicodedata.category(c) != 'Mn')
    return re.sub(r'[^a-z0-9ñ ]', '', s)


def words_from_alignment(al):
    chars, st, en = al['characters'], al['character_start_times_seconds'], al['character_end_times_seconds']
    words, cur, s0, e0 = [], '', None, None
    for c, s, e in zip(chars, st, en):
        if c.isspace():
            if cur: words.append({'w': cur, 's': s0, 'e': e0})
            cur, s0 = '', None
        else:
            if s0 is None: s0 = s
            cur += c; e0 = e
    if cur: words.append({'w': cur, 's': s0, 'e': e0})
    return words


def words_estimated(text, wpm=160):
    words, t, per = [], 0.3, 60 / wpm
    for w in text.split():
        words.append({'w': w, 's': t, 'e': t + per * .9})
        t += per + (0.35 if re.search(r'[.?!]$', w) else 0.12 if w.endswith(',') else 0)
    return words


def place_scenes(scenes, words, duration):
    toks = [norm(w['w']) for w in words]
    pos = 0
    for i, sc in enumerate(scenes):
        if i == 0 and not sc.get('cue'):
            sc['start'] = 0.0; continue
        cue = norm(sc['cue']).split()
        for j in range(pos, len(toks) - len(cue) + 1):
            if toks[j:j + len(cue)] == cue:
                sc['start'] = max(0.0, words[j]['s'] - 0.15); pos = j + len(cue); break
        else:
            sys.exit(f'No encontré el cue "{sc["cue"]}" (escena {i + 1}) en el texto hablado, después de la escena anterior.')
    for i, sc in enumerate(scenes):
        sc['end'] = scenes[i + 1]['start'] if i + 1 < len(scenes) else duration


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('guion'); ap.add_argument('-o', '--out', default='reel.mp4')
    ap.add_argument('--voz'); ap.add_argument('--fps', type=int, default=30)
    ap.add_argument('--palabras', help='JSON con [{text,start,end}] (tiempos por palabra de ElevenLabs)')
    ap.add_argument('--audio', help='MP3 de la voz (si viene aparte de los tiempos)')
    a = ap.parse_args()

    spec = json.loads(Path(a.guion).read_text(encoding='utf-8'))
    tmp = Path(tempfile.mkdtemp())
    audio = None
    if a.voz:
        v = json.loads(Path(a.voz).read_text(encoding='utf-8'))
        audio = tmp / 'voz.mp3'; audio.write_bytes(base64.b64decode(v['audio_base64']))
        # 'alignment' sigue el texto tal como lo escribimos (por eso el guion escribe los números en letras)
        words = words_from_alignment(v['alignment'])
    elif a.palabras:
        raw = json.loads(Path(a.palabras).read_text(encoding='utf-8'))
        words = [{'w': w['text'], 's': w['start'], 'e': w['end']} for w in raw if w.get('type', 'word') == 'word']
        if a.audio: audio = Path(a.audio)
    else:
        words = words_estimated(spec['texto'])
    duration = words[-1]['e'] + TAIL
    place_scenes(spec['escenas'], words, duration)

    page_spec = {'duration': duration, 'scenes': spec['escenas'], 'words': words, 'source': spec.get('fuente', ''), 'edicion': spec.get('edicion', ''), 'ticker': spec.get('ticker', '')}
    tema = spec.get('tema', 'clasico')
    tpl = HERE / ('template.html' if tema == 'clasico' else f'template_{tema}.html')
    html = tpl.read_text(encoding='utf-8').replace(
        '<script>\n// SPEC', '<script>window.SPEC=' + json.dumps(page_spec, ensure_ascii=False) + ';\n// SPEC', 1)
    page = HERE / '_render.html'; page.write_text(html, encoding='utf-8')
    # tiempos de cada escena, para sfx.py (efectos de sonido)
    Path(a.out + '.escenas.json').write_text(json.dumps([{'type': x['type'], 'start': x['start'], 'state': x.get('state')} for x in spec['escenas']], ensure_ascii=False), encoding='utf-8')

    from playwright.sync_api import sync_playwright
    n = int(duration * a.fps)
    cmd = ['ffmpeg', '-y', '-loglevel', 'error', '-f', 'image2pipe', '-framerate', str(a.fps), '-i', '-']
    if audio: cmd += ['-i', str(audio)]
    cmd += ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-pix_fmt', 'yuv420p', '-r', str(a.fps)]
    if audio: cmd += ['-af', 'apad', '-c:a', 'aac', '-b:a', '192k', '-shortest']
    cmd += ['-movflags', '+faststart', a.out]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path='/usr/bin/google-chrome' if Path('/usr/bin/google-chrome').exists() else None)
        pg = b.new_page(viewport={'width': 1080, 'height': 1920})
        pg.goto(page.as_uri()); pg.evaluate('document.fonts.ready')
        for f in range(n):
            pg.evaluate(f'renderAt({f / a.fps})')
            ff.stdin.write(pg.screenshot(type='jpeg', quality=92))
            if f % 150 == 0: print(f'  cuadro {f}/{n}', flush=True)
        b.close()
    ff.stdin.close(); ff.wait()
    page.unlink()
    print(f'Listo: {a.out} ({duration:.1f} s, {len(spec["escenas"])} escenas)')


if __name__ == '__main__':
    main()
