# Reservas

Piezas fuera de la cola: el vigía no las publica. Para programarlas, moverlas a `cola/<fecha>_<id>/` y ajustar `publicar_en`.

- `minimo_regional/`: carrusel del mínimo regional (antes dom 20 dic 2026). Se publica después del decreto del salario mínimo 2027, con portada nueva: la actual repetía las cifras de Sincelejo y Bogotá del reel de pobreza del 7 dic.

- `frase_votar/` (13 dic 2026): sacada de la cola del lun 21 dic porque repite el carrusel "Votar no basta" (5 dic) y la semana tenía frases de más (regla: 2 carruseles y 2 frases por semana). Se puede usar en enero o más adelante; cambiar `publicar_en` y moverla a `cola/`.

- Prueba de frases cortas contra largas (13 dic 2026, decisión de Humberto): 9 frases de opinión producidas, sin fecha. Cortas (≤12 palabras): `frase_promesa`, `frase_emprender`, `frase_complejo`, `frase_informado`. Largas (13–21): `frase_regulacion`, `frase_competencia`, `frase_ia`, `frase_seguidores`, `frase_igualdad`. El sufijo de `tema` en post.json dice cuál es. Falta decidir fechas: el calendario de enero del Plan no tiene espacios de frase.
