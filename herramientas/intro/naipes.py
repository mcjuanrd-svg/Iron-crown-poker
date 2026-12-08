# Los naipes A♥ y K♠ de la marca, saliendo de la corona del emblema por detrás de su aro dorado.
# Uso: iron_fondo.py llama a con_naipes(emblema) antes de guardar; `python naipes.py` deja una prueba en trabajo/naipes.png
# (lee fuentes/iron-crown/emblema-base.png, el emblema sin naipes que guarda iron_fondo.py).
import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont
from pathlib import Path

FUENTES_WIN = Path("C:/Windows/Fonts")
S = 6                                          # se dibuja a 6× y se reduce: bordes y palos limpios
DISENO = 128, 178                              # medidas de dibujo del naipe (fuentes y márgenes van en estas unidades)
# medidas sacadas de la imagen de referencia (naipes en la corona) y pasadas al emblema (1376×768): el aro inferior
# de la corona mide 191 px allí y 289 aquí -> ×1,51; el tamaño final se afinó comparando las dos lado a lado
ANCHO, ALTO = 104, 148                         # naipe a la resolución del emblema
NEGRO = ((.17, .17, .20), (.02, .02, .03))     # degradado del palo: arriba, abajo
ROJO = ((.90, .16, .24), (.60, .03, .11))
TINTA = {"♠": NEGRO, "♥": ROJO}
ORO = np.array([.93, .74, .38])


def _fuente(nombre, px): return ImageFont.truetype(str(FUENTES_WIN / nombre), round(px * S))


def _corazon(cx, cy, t):
    """Contorno de corazón clásico, de ancho ~t, centrado en (cx, cy)."""
    u = np.linspace(0, 2 * np.pi, 400)
    x = 16 * np.sin(u) ** 3; y = -(13 * np.cos(u) - 5 * np.cos(2 * u) - 2 * np.cos(3 * u) - np.cos(4 * u))
    k = t / 34; return list(zip(cx + x * k, cy + (y + 2) * k))


def _palo(d, palo, cx, cy, t):
    """Pinta el palo (blanco sobre máscara) de ancho t con el centro de la parte ancha en (cx, cy)."""
    if palo == "♥":
        d.polygon(_corazon(cx, cy, t), fill=255); return
    d.polygon([(x, 2 * cy - y - t * .12) for x, y in _corazon(cx, cy, t)], fill=255)   # corazón invertido
    # tallo con los lados curvos hacia dentro, como en la baraja francesa
    u = np.linspace(0, 1, 40); alto = t * .42; base = cy + t * .18
    izq = [(cx - t * .03 - t * .20 * v ** 2.2, base + alto * v) for v in u]
    der = [(cx + t * .03 + t * .20 * v ** 2.2, base + alto * v) for v in u[::-1]]
    d.polygon(izq + der, fill=255)


def naipe(valor, palo):
    """Naipe RGBA 0..1 a la medida final: marfil con grano de papel, filo fino, índice y palo grande."""
    w, h = DISENO[0] * S, DISENO[1] * S
    forma = Image.new("L", (w, h), 0); ImageDraw.Draw(forma).rounded_rectangle((0, 0, w - 1, h - 1), 10 * S, fill=255)
    marco = Image.new("L", (w, h), 0)
    ImageDraw.Draw(marco).rounded_rectangle((6 * S, 6 * S, w - 1 - 6 * S, h - 1 - 6 * S), 6 * S, outline=255, width=max(1, S // 2))
    tinta = Image.new("L", (w, h), 0); d = ImageDraw.Draw(tinta)
    d.text((19 * S, 13 * S), valor, font=_fuente("timesbd.ttf", 36), fill=255, anchor="mt")   # índice
    _palo(d, palo, 19 * S, 56 * S, 17 * S)
    _palo(d, palo, w / 2 + 6 * S, h * .47, 58 * S)                                            # palo grande
    _palo(d, palo, w - 19 * S, h - 50 * S, 15 * S)                                            # palo pequeño abajo

    def baja(im): return np.asarray(im.resize((ANCHO, ALTO), Image.LANCZOS)).astype(np.float32) / 255
    a, m, t = baja(forma), baja(marco), baja(tinta)
    yy, xx = np.mgrid[:ALTO, :ANCHO].astype(np.float32)
    # marfil: un poco más cálido abajo, con grano fino y alguna mancha muy suave
    rng = np.random.default_rng(7)
    grano = cv2.GaussianBlur(rng.normal(0, 1, (ALTO, ANCHO)).astype(np.float32), (0, 0), .7) * .012
    nube = cv2.GaussianBlur(rng.normal(0, 1, (ALTO, ANCHO)).astype(np.float32), (0, 0), 9) * .05
    marfil = np.array([.985, .965, .915]) - (yy / ALTO)[..., None] * np.array([.03, .04, .06])
    rgb = marfil * (1 + grano + nube)[..., None]
    rgb = rgb * (1 - m[..., None] * .4) + np.array([.78, .62, .32]) * m[..., None] * .4      # filete interior dorado
    col = np.array(TINTA[palo][0]) * (1 - yy / ALTO)[..., None] + np.array(TINTA[palo][1]) * (yy / ALTO)[..., None]
    rgb = rgb * (1 - t[..., None]) + col * t[..., None]
    # canto: luz arriba-izquierda, sombra abajo-derecha, y un filo oscuro muy fino
    dist = cv2.distanceTransform((a > .5).astype(np.uint8), cv2.DIST_L2, 3)
    canto = np.clip(1 - dist / 3, 0, 1)
    lado = np.clip(((ANCHO - xx) / ANCHO + (ALTO - yy) / ALTO) - 1, -1, 1)      # >0 arriba-izquierda
    rgb = rgb + canto[..., None] * (np.where(lado > 0, .10, -.10) * np.abs(lado))[..., None]
    filo = np.clip(1 - dist / 1.1, 0, 1)
    rgb = rgb * (1 - filo[..., None] * .55) + np.array([.20, .16, .10]) * filo[..., None] * .55
    return np.dstack([rgb.clip(0, 1), a])


def _coloca(im, grados, centro, forma, fondo=.035):
    """Gira el naipe y lo inclina un poco hacia atrás (arriba más estrecho): perspectiva suave."""
    h, w = im.shape[:2]
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    p = np.float32([[-w / 2 * (1 - fondo), -h / 2], [w / 2 * (1 - fondo), -h / 2], [w / 2, h / 2], [-w / 2, h / 2]])
    r = np.radians(grados); R = np.float32([[np.cos(r), -np.sin(r)], [np.sin(r), np.cos(r)]])
    dst = p @ R.T + np.float32(centro)
    M = cv2.getPerspectiveTransform(src, dst)
    pm = np.dstack([im[..., :3] * im[..., 3:], im[..., 3:]])
    return cv2.warpPerspective(pm, M, (forma[1], forma[0]), flags=cv2.INTER_CUBIC, borderValue=0).clip(0, 1)


def _sobre(fondo, pm):
    a = pm[..., 3:]; ao = a + fondo[..., 3:] * (1 - a)
    return np.dstack([(pm[..., :3] + fondo[..., :3] * fondo[..., 3:] * (1 - a)) / np.maximum(ao, 1e-6), ao])


def banda(emb):
    """Las dos líneas lisas de la base de la corona (bajo las puntas con puntos): los naipes salen de detrás de la de arriba."""
    rgb = emb[..., :3]; oro = (rgb[..., 0] - rgb[..., 2] > .18) & (rgb[..., 0] > .45)
    h, w = oro.shape; cx = w // 2
    lleno = [oro[y, cx - 90:cx + 90].mean() for y in range(h)]
    y = next(y for y in range(h // 3, h) if lleno[y] > .95)        # aro de las puntas
    y = next(y for y in range(y, h) if lleno[y] < .05)              # hueco azul debajo
    arriba = next(y for y in range(y, h) if lleno[y] > .6)          # primera línea lisa
    m = np.zeros_like(oro); m[arriba - 3:arriba + 70] = oro[arriba - 3:arriba + 70]
    m = cv2.dilate(m.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    return m, arriba


def con_naipes(emb):
    """emb: RGBA 0..1 del emblema sin naipes. A♥ detrás a la izquierda y K♠ delante a la derecha, saliendo del aro."""
    forma = emb.shape[:2]; m, arriba = banda(emb); cx = forma[1] / 2
    yy = np.arange(forma[0], dtype=np.float32)[:, None]
    cerca = np.clip(1 - (arriba - yy) / 26, 0, 1) ** 1.6          # 1 junto al aro, 0 a 26 px por encima
    # ajustado comparando lado a lado con la referencia: borde de arriba 132 px por encima de la línea, a ±56 px del centro;
    # giro de 13° hacia fuera; el izquierdo queda detrás
    def sitio(dx, grados):
        r = np.radians(grados); arriba_c = np.array([cx + dx, arriba - 132.0])
        return arriba_c + np.array([-np.sin(r), np.cos(r)]) * ALTO / 2
    capas = [_coloca(naipe("A", "♥"), -13, sitio(-56, -13), forma),
             _coloca(naipe("K", "♠"), 13, sitio(56, 13), forma)]
    out = emb.copy()
    for pm in capas:
        pm[arriba + 4:] = 0                            # lo que baja del aro queda detrás de él
        a = pm[..., 3:]
        # junto al aro: sombra de contacto y el reflejo cálido del oro
        rgb = pm[..., :3] * (1 - .38 * cerca[..., None]) + ORO * a * (.16 * cerca[..., None])
        pm = np.dstack([rgb, a])
        # sombra suave sobre lo que hay detrás (el azul, los arcos y el otro naipe)
        s = cv2.GaussianBlur(a[..., 0], (0, 0), 7); s = np.roll(np.roll(s, 7, 0), 4, 1) * .6
        s2 = cv2.GaussianBlur(a[..., 0], (0, 0), 1.6); s2 = np.roll(s2, 2, 0) * .35            # oclusión pegada al canto
        out[..., :3] *= (1 - np.maximum(s, s2)[..., None] * (out[..., 3:] > 0))
        out = _sobre(out, pm)
    out[m] = emb[m]
    return out


if __name__ == "__main__":
    aqui = Path(__file__).parent
    e = cv2.cvtColor(cv2.imread(str(aqui / "fuentes/iron-crown/emblema-base.png"), -1), cv2.COLOR_BGRA2RGBA).astype(np.float32) / 255
    r = con_naipes(e)
    (aqui / "trabajo").mkdir(exist_ok=True)
    Image.fromarray((r * 255).round().astype(np.uint8), "RGBA").save(aqui / "trabajo/naipes.png")
    print("aro en y =", banda(e)[1])
