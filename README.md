# ed-publicador

Publica en Instagram (@economia_democracia) lo que Claude deja en `cola/`.

## Cómo funciona
1. Claude crea `cola/<fecha>_<tema>/` con `post.json` y el medio (MP4 para reels, JPG para imagen o carrusel).
2. GitHub Actions corre cada 15 minutos (y al subir una pieza). Si `publicar_en` ya pasó, publica.
3. Deja `publicado.json` con el enlace, o `error.json` con el motivo, y borra el medio del repositorio.

## post.json
```json
{
  "tipo": "reel",
  "caption": "Texto del caption",
  "archivos": ["reel.mp4"],
  "publicar_en": "2026-12-06T18:30:00-05:00"
}
```
`tipo`: `reel`, `imagen` o `carrusel` (2 a 10 imágenes). Sin `publicar_en` sale en la siguiente corrida.

## Configuración (una vez)
- Secreto `IG_TOKEN` (Settings → Secrets and variables → Actions): token del usuario del sistema `ed-publicador` del portafolio Economia & Democracia.
- Probar: Actions → "Publicar en Instagram" → Run workflow → modo `verificar`.

## Notas
- El repositorio es público: una pieza en cola se puede ver aquí hasta que se publique. El token nunca aparece.
- Los reels se suben directo a Meta (subida reanudable); las imágenes Instagram las descarga desde `raw.githubusercontent.com`.
- Para reintentar una pieza con error, borra su `error.json`.

## Reels automáticos (desde el 5 dic 2026)
1. Claude sube `guiones/<id>.json` (texto hablado, escenas, tema, fuente, `caption`, `publicar_en`, `dm_fuente`).
2. El flujo **Producir reels** pide la voz a ElevenLabs (secreto `ELEVENLABS_API_KEY`), arma el video con `generador/render_reel.py` y lo deja en `cola/` con su hora.
3. El **Vigía** lo publica a esa hora y responde FUENTE.
Cada guion gasta créditos de voz una sola vez: `guiones/<id>.hecho.json` evita repetirlo. Para rehacer la voz, borra `<id>.voz.json` y `<id>.hecho.json`.
