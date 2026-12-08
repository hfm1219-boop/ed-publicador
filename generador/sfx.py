#!/usr/bin/env python3
"""Efectos de sonido para los reels del motor (E&D y TBS), con los niveles del guion técnico de estilos-de-edicion.

Uso: python3 sfx.py reel.mp4 salida.mp4
Lee reel.mp4.escenas.json (lo escribe render_reel.py) y pone:
  - whoosh -18 dB en cada cambio de escena
  - golpe  -14 dB cuando aterriza una cifra (stat, compare, bars) o en cada paso numerado (step)
  - swoosh -16 dB en el tachado (strike) y en el barrido del Antes / Después (shelf despues)
Los sonidos se sintetizan con ffmpeg (ruido filtrado y una senoidal grave): no hay derechos de terceros.
La voz manda (amix sin normalizar, efectos muy por debajo) y la mezcla final se lleva a -14 LUFS con pico de -1,5 dBTP,
el nivel que recomienda la skill para redes (antes los reels salían cerca de -20,5 LUFS). No agrega música.
"""
import json, subprocess, sys, tempfile
from pathlib import Path

# segundos después del inicio de la escena en que cae el golpe (cuando termina la animación de la plantilla)
GOLPE = {'stat': 1.15, 'compare': 1.5, 'bars': 1.1, 'step': 0.05}
BARRIDO = {'strike': 0.5, 'shelf': 0.15}


def ff(*a):
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', *a], check=True)


def pico(f):
    r = subprocess.run(['ffmpeg', '-hide_banner', '-i', str(f), '-af', 'volumedetect', '-f', 'null', '-'],
                       capture_output=True, text=True).stderr
    return float(r.split('max_volume:')[1].split('dB')[0])


def normalizar(crudo, final):
    """Deja el pico del efecto en 0 dBFS: así el nivel de cada evento (-18, -14...) es su pico real."""
    ff('-i', str(crudo), '-af', f'volume={-pico(crudo):.2f}dB', '-ar', '44100', '-ac', '2', str(final))


def sonidos(tmp):
    whoosh, hit = tmp / 'whoosh.wav', tmp / 'hit.wav'
    ff('-f', 'lavfi', '-i', 'anoisesrc=c=pink:d=0.45:a=0.9', '-af',
       'bandpass=f=900:w=1400,afade=t=in:d=0.18,afade=t=out:st=0.2:d=0.25', str(tmp / 'w0.wav'))
    ff('-f', 'lavfi', '-i', 'sine=f=58:d=0.32', '-f', 'lavfi', '-i', 'anoisesrc=c=white:d=0.03:a=0.5',
       '-filter_complex', '[0]afade=t=out:st=0.02:d=0.3[a];[1]highpass=f=2500,volume=-6dB[b];[a][b]amix=inputs=2:normalize=0',
       str(tmp / 'h0.wav'))
    normalizar(tmp / 'w0.wav', whoosh)
    normalizar(tmp / 'h0.wav', hit)
    return whoosh, hit


def eventos(esc, whoosh, hit):
    ev = []
    for i, e in enumerate(esc):
        if i > 0:
            ev.append((whoosh, max(0.0, e['start'] - 0.12), -18))
        if e['type'] in GOLPE:
            ev.append((hit, e['start'] + GOLPE[e['type']], -14))
        if e['type'] == 'strike' or (e['type'] == 'shelf' and e.get('state') == 'despues'):
            ev.append((whoosh, e['start'] + BARRIDO[e['type']], -16))
    return ev


def main(src, out):
    esc = json.loads(Path(src + '.escenas.json').read_text(encoding='utf-8'))
    tmp = Path(tempfile.mkdtemp())
    ev = eventos(esc, *sonidos(tmp))
    tiene_voz = bool(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'a', '-show_entries', 'stream=index',
                                     '-of', 'csv=p=0', src], capture_output=True, text=True).stdout.strip())
    args, fc, labels = ['-i', src], [], []
    for k, (f, t, db) in enumerate(ev):
        args += ['-i', str(f)]
        ms = int(t * 1000)
        fc.append(f'[{k + 1}]volume={db}dB,adelay={ms}|{ms}[e{k}]')
        labels.append(f'[e{k}]')
    if tiene_voz:
        labels = ['[0:a]'] + labels
    fc.append(''.join(labels) + f'amix=inputs={len(labels)}:normalize=0:duration=longest,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100,apad[mix]')
    ff(*args, '-filter_complex', ';'.join(fc), '-map', '0:v', '-map', '[mix]', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k',
       '-shortest', '-movflags', '+faststart', out)
    print('Listo:', out, f'({len(ev)} efectos)')


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
