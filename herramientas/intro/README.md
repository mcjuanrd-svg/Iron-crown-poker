# Intros: cómo se generan los vídeos

La intro de la app es la de **Iron Crown Poker** (`poker_ai/web/static/sala/intro/iron_crown_poker_intro.mp4` y su póster `.webp`), al final de este archivo.

## Intro Kingdom of Poker (marca anterior, ya no está en la app)

`render.py` la deja en `salida/kingdom_poker_intro.mp4` y `.webp`.
El vídeo dura 6 s a 25 fps y usa la misma cámara que el vídeo original: un zoom hacia atrás con vibración, medido fotograma a fotograma.
Las palabras se animan así:
1. KING entra por la izquierda y DOM por la derecha. Al tocarse dan un pequeño golpe y aparece un brillo dorado (0,2 a 1,1 s).
2. OF baja desde arriba (desde 1,45 s).
3. POKER sube desde abajo (desde 1,85 s).

El logo está completo a los 2,4 s, antes de que el intro se cierre (como mínimo a los 4 s, `INTRO_MIN_MS`).

Necesita Python con `numpy`, `scipy`, `pillow` y `opencv-python-headless`, y `ffmpeg` en el PATH.
Los scripts no forman parte de la app, así que estas librerías no están en `requirements.txt`.

## Volver a generar el vídeo (por ejemplo, tras retocar tiempos en `render.py`)

```
python capas.py      # separa el logo en capas: emblema sin letras + KING, DOM, OF, POKER
python render.py     # 150 fotogramas, el vídeo y el póster en salida/
```

Para revisar fotogramas sueltos sin tocar el vídeo instalado: `python render.py 0 28 45 149`.
Se guardan en `trabajo/render/`.

## Archivos en `fuentes/`

- `logo-kingdom.webp`: el logo tal como lo entregaste, con fondo blanco. `capas.py` le quita el fondo.
- `camara.json`: la cámara del vídeo original, una fila por fotograma: escala, giro en grados, desplazamiento x/y y puntos usados.
- `placa.webp`: el fondo de madera sin el logo viejo, sin pérdida, a 1,5× (1920×1080).

`camara.json` y `placa.webp` salieron del vídeo original con el logo Reyes Poker, que está en git antes de este cambio.
Para volver a sacarlos:

```
python medir.py <reyes_poker_intro.mp4 original>
python placa.py
```

## Logo del lobby

`quitar_fondo.py` genera `sala/lobby/logo.webp`: quita el fondo blanco y deja el logo a 440 px de alto.

## Intro Iron Crown Poker

Es la intro de la app. `iron_render.py` la deja en `salida/iron_crown_poker_intro.mp4` (6 s, 1280×720, 25 fps, sin audio)
junto con su póster `.webp`, y copia los dos a `sala/intro/`.

```
python iron_fondo.py    # emblema limpio (aros completos y lisos) + letras 3D de static/img/ -> fuentes/iron-crown/*.png
python iron_render.py   # 150 fotogramas, vídeo y póster (instalados en sala/intro/)
```

La cámara se acerca despacio (×1 a ×1,28) con un temblor de mano y da una sacudida cuando las palabras chocan.
1. IRON entra por la izquierda y CROWN por la derecha. Chocan y encajan con un brillo dorado (0,95 a 2,05 s).
2. POKER sube desde abajo (desde 2,55 s), y después pasa un reflejo de luz.

Para revisar fotogramas sueltos: `python iron_render.py 0 53 149`. Se guardan en `trabajo/iron-crown/`.

**Instalada en la app** el 7-12-2026, cuando la sala pasó a llamarse Iron Crown Poker.
El logo del lobby (`sala/lobby/logo.webp`) también es ahora el de Iron Crown, recortado de `fuentes/iron-crown/logo.png`.
El de Kingdom quedó en `salida/kingdom_logo_lobby.webp`.

## Naipes A♥ y K♠ de la corona

`naipes.py` dibuja los dos naipes de la marca (A♥ detrás, K♠ delante) y los pone dentro de la corona, por detrás del aro dorado.
La posición, el tamaño, el giro (13° hacia fuera) y el solape están medidos sobre la imagen de referencia que dio el usuario (ver comentarios en `con_naipes`).
`iron_fondo.py` lo llama antes de guardar `emblema.png`, así que salen en el logo, la intro, su póster (pantalla de entrada) y el logo del lobby.
Tras `iron_fondo.py` e `iron_render.py`, el logo del lobby se vuelve a recortar de `fuentes/iron-crown/logo.png` (caja del alfa, 440 px de alto).
El emblema pequeño de la barra del lobby (`#emblem` en `sala/index.html`) lleva los mismos naipes en SVG.

## IRON en acero forjado

`hierro.py` saca las letras I-R-O-N de la referencia que dio el usuario (`fuentes/iron-crown/referencia-ironbound.webp`,
la palabra «IRONBOUND»): las separa de su cinta oscura con transparencia, las iguala al mismo alto (en la referencia la
cinta está arqueada), les añade un toque carmesí en los huecos más oscuros y un contorno negro con sombra.
`iron_fondo.py` lo usa para la capa `iron.png`: acaba 16 px más separado de CROWN que en el logo original y sobre su misma base.
CROWN pasa por `oro_natural()` (iron_fondo.py): mismo relieve, en oro metálico natural en vez de amarillo brillante. POKER y la corona no cambian.

Tras `iron_fondo.py` e `iron_render.py` se vuelven a recortar:
- `sala/lobby/logo.webp` (caja del alfa de `logo.png`, 440 px de alto; ahora 568×440),
- `sala/lobby/iron.webp` (caja del alfa de `iron.png`, 72 px de alto): la palabra «Iron» de la barra del lobby.
