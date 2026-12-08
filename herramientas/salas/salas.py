"""Prepara el arte de una sala Cash para el juego (sala/cash/salas/): la mesa igual, el piso más grande y limpio, y
muros alrededor.

    # sala con muros propios en la imagen (León Valiente): los mismos muros, agrandados y más lejos
    python herramientas/salas/salas.py leon-valiente --mesa 247,209,1673,1087 --muros 1.4 --piso "740,10,1180,160;740,1150,1200,1278"
    # sala sin muros en la imagen (Torre Real): solo la mesa, piso uniforme y paredes de piedra construidas
    python herramientas/salas/salas.py torre-real --mesa 272,226,1650,1068 --piso "800,40,1110,200" --borde-mesa 1.0,1.03 --mesa-exacta --paredes 1150,740 --sombra 0

--mesa: caja de la mesa en la imagen (como «mesa» en salas.js). --piso: trozos de piso limpio, separados por «;», con
los que se embaldosa el piso nuevo. --borde-mesa: hasta dónde llega la imagen buena, en radios de la mesa (desde,hasta).
--muros: el salón de la imagen agrandado así alrededor de la mesa (como «muros» en salas.js), visible desde
--borde-muros (en radios de su propia mesa). --paredes: en su lugar, paredes de piedra construidas a esa distancia
del centro de la mesa (px de la imagen, ancho,alto). --sombra: cuánto se oscurece el piso lejos de la mesa.
--mesa-exacta: --borde-mesa se mide desde el borde real de la madera (para dejar el piso limpio hasta la mesa).
--plano: luz pareja en los trozos de piso (piso uniforme aunque la imagen tenga sombras).
--antorchas: con --paredes, tres antorchas por pared; imprime sus «fuegos» para salas.js (con «muros: 1»).

- <nombre>.webp: la imagen (1920×1280) con solo la mesa y el piso de alrededor; lo de fuera, transparente.
- <nombre>-muros.webp: el salón de fondo, media imagen más por cada lado (2W×2H a 0,6 de escala).
"""
import argparse
from pathlib import Path

import numpy as np
from PIL import Image

RAIZ = Path(__file__).resolve().parents[2]
REF = RAIZ / "herramientas" / "salas" / "referencias"
DEST = RAIZ / "poker_ai" / "web" / "static" / "sala" / "cash" / "salas"
ESCALA_FONDO = 0.6
FORMA = 2.6  # la madera es un óvalo alargado (estadio): superelipse
FRANJA = 150  # px del borde de la imagen que son solo muro
rng = np.random.default_rng(7)


def suave(v, a, b):
    t = np.clip((v - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def radio(xx, yy, c, semi):
    return (np.abs((xx - c[0]) / semi[0]) ** FORMA + np.abs((yy - c[1]) / semi[1]) ** FORMA) ** (1 / FORMA)


def espejo(i, n, b):
    """Índice dentro de [0, n): fuera, la franja del borde (b px) repetida en espejo."""
    t0 = (-i - 1) % (2 * b); t1 = (i - n) % (2 * b)
    return np.where(i < 0, np.where(t0 < b, t0, 2 * b - 1 - t0),
                    np.where(i >= n, np.where(t1 < b, n - 1 - t1, n - 2 * b + t1), i))


def aplanar(t, radio_luz=30):
    """La misma piedra con luz pareja: quita las zonas claras y oscuras grandes (la sombra de la mesa, el halo de una
    antorcha) y deja solo el detalle de las losas, para que el piso salga uniforme."""
    from PIL import ImageFilter
    lum = t @ np.array([.299, .587, .114])
    fondo = np.asarray(Image.fromarray(lum.clip(0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(radio_luz)), dtype=np.float64)
    return t * (lum.mean() / np.maximum(fondo, 8))[..., None]


def igualar(t, ref):
    """El trozo, con el color medio y el contraste de ref (la piedra de alrededor de la mesa). El contraste, por
    luminancia: escalar cada canal por separado avivaría el musgo y el oro."""
    lum = lambda v: v @ np.array([.299, .587, .114])
    m, d = t.reshape(-1, 3).mean(0), lum(t.reshape(-1, 3)).std() + 1e-6
    return ((t - m) * min(lum(ref).std() / d, 1) * 0.9 + ref.mean(0)).clip(0, 255)  # sin subir nunca el contraste


def piso(trozos, alto, ancho):
    """Baldosas de piedra: trozos al azar, volteados, en hileras desplazadas y fundidos por los bordes."""
    out = np.zeros((alto, ancho, 3)); peso = np.zeros((alto, ancho, 1))
    th = min(t.shape[0] for t in trozos)
    y = -th // 3
    while y < alto:
        x = -int(rng.integers(0, 200))
        while x < ancho:
            t = trozos[rng.integers(len(trozos))][:th]
            if rng.random() < .5: t = t[:, ::-1]
            if rng.random() < .5: t = t[::-1]
            h, w = t.shape[:2]
            vy = np.minimum(np.arange(h), np.arange(h)[::-1])[:, None]
            vx = np.minimum(np.arange(w), np.arange(w)[::-1])[None, :]
            p = (np.clip(np.minimum(vy, vx) / 24, 0, 1) + 1e-3)[..., None]
            y0, x0 = max(y, 0), max(x, 0); y1, x1 = min(y + h, alto), min(x + w, ancho)
            if y1 > y0 and x1 > x0:
                out[y0:y1, x0:x1] += t[y0 - y:y1 - y, x0 - x:x1 - x] * p[y0 - y:y1 - y, x0 - x:x1 - x]
                peso[y0:y1, x0:x1] += p[y0 - y:y1 - y, x0 - x:x1 - x]
            x += w - 40
        y += th - 40
    return out / np.maximum(peso, 1e-6)


SALIENTE = 45  # saliente sobre el piso de las pilastras de las paredes
ORO, ROJO = np.array([214, 170, 76.]), np.array([128, 20, 30.])  # columnas reales: oro viejo y rojo de estandarte
COLUMNA = 130  # media anchura de la columna de cada esquina
ALTO_PARED = 300  # px de pared que se ven desde arriba antes de su remate


def paredes(xx, yy, c, medio, trozos, suelo, pilastras=(-0.75, -0.25, 0.25, 0.75), ancho=55, ejes="xy", madera=None, real=False):
    """Paredes de piedra alrededor del piso, vistas desde arriba como en las otras salas: una cara de sillares que sube
    hacia fuera (oscura al pie, más clara arriba), su remate y, detrás, oscuridad. Sombra corta al pie, sobre el piso."""
    qx, qy = np.abs(xx - c[0]) - medio[0], np.abs(yy - c[1]) - medio[1]
    d = np.maximum(qx, qy)                    # > 0: pared (esquinas en inglete)
    lado = qx > qy                            # paredes izquierda y derecha: los sillares corren en vertical
    escala = 1.5                              # sillares de pared, algo mayores que las losas
    grandes = [np.asarray(Image.fromarray(t.astype(np.uint8)).resize(
        (round(t.shape[1] * escala), round(t.shape[0] * escala)), Image.LANCZOS), dtype=np.float64) for t in trozos]
    largo = int(max(xx.max() - xx.min(), yy.max() - yy.min())) + 1
    tiras = [piso(grandes, ALTO_PARED + 120, largo) for _ in range(2)]  # una para cada orientación
    u = np.where(lado, yy - yy.min(), xx - xx.min()).astype(int)
    v = np.clip(d, 0, ALTO_PARED + 119).astype(int)
    cara = np.where(lado[..., None], tiras[0][v, u], tiras[1][v, u])
    luz = 0.42 + 0.55 * suave(d, 0, ALTO_PARED)                               # sube hacia la luz
    luz *= 1 - 0.45 * np.exp(-(d / 12) ** 2)                                  # la arista del pie
    remate = suave(d, ALTO_PARED, ALTO_PARED + 10) * (1 - suave(d, ALTO_PARED + 60, ALTO_PARED + 70))
    luz = luz + 0.25 * remate                                                 # piedra del remate, más clara
    luz *= 1 - 0.9 * suave(d, ALTO_PARED + 60, ALTO_PARED + 160)              # detrás del remate, oscuridad
    pared = cara * luz[..., None]
    pie = 1 - 0.3 * suave(-d, -50, 0) * (d <= 0)                              # sombra corta al pie, sobre el piso
    out = np.where((d > 0)[..., None], pared, suelo * pie[..., None])
    # en cada esquina, una columna de piedra discreta (vista desde arriba): rompe el inglete plano de las paredes
    for sx in (-1, 1):
        for sy in (-1, 1):
            px, py = c[0] + sx * (medio[0] + 40), c[1] + sy * (medio[1] + 40)
            ex, ey = xx - px, yy - py
            fuera = np.maximum(np.abs(ex), np.abs(ey)) - COLUMNA       # < 0: encima de la columna
            if madera is not None or real:                              # tronco de madera o columna real: redonda
                fuera = np.hypot(ex, ey) - COLUMNA
            sombra = 1 - 0.45 * (1 - suave(fuera, 0, 70)) * (fuera >= 0)
            out *= sombra[..., None]
            tapa = tiras[1][(ey + COLUMNA).clip(0, ALTO_PARED + 119).astype(int), (ex + COLUMNA + 600).astype(int).clip(0, largo - 1)]
            borde = -fuera                                              # distancia al canto
            luz = 0.92 + 0.3 * (1 - suave(borde, 0, 24)) * (sx * ex + sy * ey < 0)  # cantos hacia la sala, iluminados
            luz = luz - 0.35 * (1 - suave(borde, 0, 24)) * (sx * ex + sy * ey >= 0)  # y los del otro lado, en sombra
            if real:  # capitel: piedra clara con dos anillos dorados y un botón de oro en el centro
                oro = ((np.abs(borde - 12) < 5) | (np.abs(borde - 44) < 3) | (borde > COLUMNA - 16))
                tapa = np.where(oro[..., None], ORO * (0.8 + 0.35 * suave(-(sx * ex + sy * ey), -COLUMNA, COLUMNA))[..., None], tapa * 1.12)
                luz = np.where(np.abs(borde - 28) < 4, luz * 0.75, luz)
            elif madera is None:
                luz = np.where(np.abs(borde - 48) < 5, luz * 0.7, luz)   # moldura: un surco alrededor de la tapa
            else:  # la cara del tronco: anillos de la veta (algo irregulares) sobre la madera de la imagen, y corteza al canto
                r = np.hypot(ex, ey) + 6 * np.sin(np.arctan2(ey, ex) * 3 + sx + 2 * sy)
                tapa = madera[(ey + COLUMNA).astype(int) % madera.shape[0], (ex + COLUMNA).astype(int) % madera.shape[1]]
                luz = luz * (0.9 + 0.12 * np.sin(r / 4.5)) * (1 - 0.45 * (1 - suave(borde, 6, 16)))
            out = np.where((fuera < 0)[..., None], tapa * luz[..., None], out)
    # y pilastras discretas a lo largo de cada pared, entre las antorchas: del piso al remate, algo salientes
    for lado in (-1, 1):
        for f in pilastras:
            for eje in ejes:
                if eje == "x":   # paredes izquierda/derecha
                    a_lo, a_tr = yy - (c[1] + f * medio[1]), lado * (xx - c[0]) - medio[0]
                else:
                    a_lo, a_tr = xx - (c[0] + f * medio[0]), lado * (yy - c[1]) - medio[1]
                # a_lo: a lo largo de la pared; a_tr: hacia fuera desde el pie (negativo: sobre el piso)
                dentro = (np.abs(a_lo) < ancho) & (a_tr > -SALIENTE) & (a_tr < ALTO_PARED)
                canto = np.minimum(ancho - np.abs(a_lo), a_tr + SALIENTE)
                sombra = 1 - 0.4 * (1 - suave(a_lo - ancho, 0, 50)) * (a_lo >= ancho) * (a_tr > -SALIENTE) * (a_tr < ALTO_PARED)
                out *= sombra[..., None]                                          # sombra a un lado, sobre piso y pared
                luz = 0.72 + 0.45 * suave(a_tr, -SALIENTE, ALTO_PARED)            # como la pared: sube hacia la luz
                luz = luz * (1 + 0.25 * (1 - suave(canto, 0, 12)) * (a_lo < 0)) * (1 - 0.35 * (1 - suave(canto, 0, 12)) * (a_lo >= 0))
                u = (a_lo + ancho).clip(0).astype(int); v = (a_tr + SALIENTE).clip(0, ALTO_PARED + 119).astype(int)
                piedra = tiras[0][v, (u + 300 + int(f * 1000) % 900).clip(0, largo - 1)]
                if madera is not None:  # poste de madera: la veta corre de la pared al piso, el ancho del poste estirado
                    piedra = madera[v % madera.shape[0], (u * madera.shape[1] // (2 * ancho)).clip(0, madera.shape[1] - 1)]
                    piedra = piedra * (0.5 + 0.55 * np.sqrt((1 - (a_lo / ancho) ** 2).clip(0)))[..., None]  # viga redonda: rolliza
                if real:  # filo dorado a los lados y un estandarte rojo colgado del remate, en punta, con su emblema
                    piedra = np.where((np.abs(np.abs(a_lo) - ancho + 5) < 4)[..., None], ORO, piedra * 1.08)
                    media = ancho * 0.5
                    tela = (np.abs(a_lo) < media) & (a_tr > 45 + 0.9 * np.abs(a_lo)) & (a_tr < ALTO_PARED - 15)
                    filo = tela & ((np.abs(a_lo) > media - 5) | (a_tr < 51 + 0.9 * np.abs(a_lo)) | (a_tr > ALTO_PARED - 21))
                    emblema = np.hypot(a_lo, a_tr - (ALTO_PARED - 85)) < 15
                    pliegue = 0.85 + 0.15 * np.cos(a_lo / media * np.pi * 1.5)
                    piedra = np.where(tela[..., None], ROJO * pliegue[..., None], piedra)
                    piedra = np.where((filo | (tela & emblema))[..., None], ORO, piedra)
                out = np.where(dentro[..., None], piedra * luz[..., None], out)
    return out


def antorchas(img, c, medio, desfase):
    """Antorchas de hierro y madera clavadas en la cara de las paredes, tres por pared; devuelve dónde arde cada una
    (en px de la imagen de la sala, como «fuegos» en salas.js: ahí el juego pone la llama animada)."""
    from PIL import ImageDraw
    dib = ImageDraw.Draw(img)
    fuegos = []
    for lado in (-1, 1):
        for f in (-0.5, 0, 0.5):
            for eje in "xy":  # paredes izquierda/derecha (eje x) y de arriba/abajo (eje y)
                def punto(dd, f=f, lado=lado, eje=eje):
                    if eje == "x":
                        return c[0] + lado * (medio[0] + dd), c[1] + f * medio[1]
                    return c[0] + f * medio[0], c[1] + lado * (medio[1] + dd)
                placa, punta = punto(190), punto(80)
                px = lambda q: (q[0] + desfase[0], q[1] + desfase[1])
                (x0, y0), (x1, y1) = px(placa), px(punta)
                dib.rounded_rectangle((x0 - 26, y0 - 26, x0 + 26, y0 + 26), 8, fill=(38, 34, 31), outline=(14, 12, 11), width=4)
                dib.line((x0, y0, x1, y1), fill=(22, 16, 11), width=20)
                dib.line((x0, y0, x1, y1), fill=(96, 64, 36), width=12)
                dib.ellipse((x1 - 20, y1 - 20, x1 + 20, y1 + 20), fill=(52, 46, 40), outline=(16, 14, 12), width=4)
                dib.ellipse((x1 - 11, y1 - 11, x1 + 11, y1 + 11), fill=(30, 20, 12))
                fuegos.append([round(punta[0]), round(punta[1])])
    return fuegos


def borde_madera(a, xx, yy, c, semi, bins=720, umbral=35):
    """Radio (en radios de la mesa) del borde exterior de la madera en cada dirección, para cada punto (xx, yy)."""
    H, W = a.shape[:2]
    gy, gx = np.mgrid[0:H, 0:W].astype(np.float64)
    r = radio(gx, gy, c, semi)
    ang = lambda x, y: ((np.arctan2((y - c[1]) / semi[1], (x - c[0]) / semi[0]) + np.pi) / (2 * np.pi) * bins).astype(int) % bins
    color = (np.ptp(a, axis=2) > umbral) & (r < 1.04) & (r > 0.8)
    borde = np.full(bins, 0.95)
    np.maximum.at(borde, ang(gx, gy)[color], r[color])
    borde = np.array([np.median(np.take(borde, range(i - 8, i + 9), mode="wrap")) for i in range(bins)])
    return borde[ang(xx, yy)]


MARRON = np.array([112, 76, 46.])  # madera natural


def marron(t):
    """La veta del trozo (su luz), teñida de marrón natural: la madera de las imágenes sale gris en la penumbra."""
    lum = t.mean(-1, keepdims=True)
    return (lum / lum.mean() * MARRON).clip(0, 255)


def salon(img, a_args):
    a = np.asarray(img, dtype=np.float64)
    H, W = a.shape[:2]
    m = a_args.mesa
    c = ((m[0] + m[2]) / 2, (m[1] + m[3]) / 2)
    semi = ((m[2] - m[0]) / 2, (m[3] - m[1]) / 2)
    yy, xx = np.mgrid[-(H // 2):H + H // 2, -(W // 2):W + W // 2].astype(np.float64)
    # el piso nuevo, con la luz y el color de la piedra que rodea la mesa en la imagen
    r0 = radio(*np.mgrid[0:H, 0:W][::-1].astype(np.float64), c, semi)
    lo = 1.08 if a_args.borde_mesa[0] < 1.2 else a_args.borde_mesa[0] - 0.2
    ref = a[(r0 > lo) & (r0 < lo + 0.12)]
    ref = ref[np.ptp(ref, axis=1) < 28]  # solo piedra gris: sin madera, oro ni espadas
    # --plano: cada trozo con su propio color y luz pareja (la piedra junto a la mesa suele estar en sombra)
    trozos = [((aplanar(a[y0:y1, x0:x1]) if a_args.plano else igualar(a[y0:y1, x0:x1], ref)) * a_args.luz).clip(0, 255)
              for x0, y0, x1, y1 in a_args.piso]
    if a_args.plano and len(trozos) > 1:  # todos con el mismo tono medio, para que no se note de qué trozo es cada losa
        medio = np.mean([t.reshape(-1, 3).mean(0) for t in trozos], axis=0)
        trozos = [(t - t.reshape(-1, 3).mean(0) + medio).clip(0, 255) for t in trozos]
    suelo = piso(trozos, *xx.shape)
    if a_args.paredes:
        out = paredes(xx, yy, c, a_args.paredes, trozos, suelo, a_args.pilastras, a_args.ancho_pilastra, a_args.ejes_pilastras,
                      None if a_args.madera is None else marron(a[a_args.madera[1]:a_args.madera[3], a_args.madera[0]:a_args.madera[2]]), a_args.real)
    else:
        # el salón agrandado alrededor de la mesa; más allá de la imagen, el muro del borde sigue en espejo
        s = a_args.muros
        sx, sy = c[0] + (xx - c[0]) / s, c[1] + (yy - c[1]) / s
        fondo = a[espejo(np.round(sy).astype(int), H, FRANJA), espejo(np.round(sx).astype(int), W, FRANJA)]
        m_muros = suave(radio(sx, sy, c, semi), *a_args.borde_muros)[..., None]
        out = fondo * m_muros + suelo * (1 - m_muros)
    # sombra de la mesa sobre el piso y, si se pide, algo menos de luz lejos de ella
    r = radio(xx, yy, c, semi)[..., None]
    out *= 1 - 0.35 * np.exp(-((r - 1) / 0.12) ** 2) * (r > 1)
    out *= 1 - a_args.sombra * suave(r, 1.5, 2.6)
    if a_args.mesa_exacta:
        # la imagen buena acaba justo donde acaba la madera, ángulo a ángulo (lo de color: la piedra es gris)
        r = r / borde_madera(a, xx, yy, c, semi, umbral=a_args.color)[..., None]
    m_mesa = 1 - suave(r, *a_args.borde_mesa)
    # y nunca hasta el mismo borde de la imagen: sin cortes rectos donde acaba
    lejos = np.minimum(np.minimum(xx, W - 1 - xx), np.minimum(yy, H - 1 - yy))[..., None]
    m_mesa *= suave(lejos, 0, 120)
    dentro = (slice(H // 2, H // 2 + H), slice(W // 2, W // 2 + W))
    out[dentro] = a * m_mesa[dentro] + out[dentro] * (1 - m_mesa[dentro])
    alfa = (m_mesa[dentro][..., 0] * 255).astype(np.uint8)
    fondo = Image.fromarray(out.clip(0, 255).astype(np.uint8))
    if a_args.antorchas:
        print("fuegos:", antorchas(fondo, c, a_args.paredes, (W // 2, H // 2)))
    return fondo, alfa


def main():
    caja = lambda t: [int(v) for v in t.split(",")]
    par = lambda t: tuple(float(v) for v in t.split(","))
    p = argparse.ArgumentParser()
    p.add_argument("nombre")
    p.add_argument("--mesa", type=caja, required=True)
    p.add_argument("--piso", type=lambda t: [caja(x) for x in t.split(";")], required=True)
    p.add_argument("--muros", type=float, default=1.4)
    p.add_argument("--borde-mesa", type=par, default=(1.06, 1.14))
    p.add_argument("--borde-muros", type=par, default=(1.15, 1.22))
    p.add_argument("--paredes", type=par)
    p.add_argument("--sombra", type=float, default=0.55)
    p.add_argument("--mesa-exacta", action="store_true")
    p.add_argument("--color", type=float, default=35)  # --mesa-exacta: saturación que ya es madera, oro o tapete
    p.add_argument("--antorchas", action="store_true")
    # pilastras: dónde (fracción de cada pared desde el centro), media anchura y en qué paredes (x: lados, y: arriba/abajo)
    p.add_argument("--pilastras", type=lambda t: [float(x) for x in t.split(",")], default=[-0.75, -0.25, 0.25, 0.75])
    p.add_argument("--ancho-pilastra", type=int, default=55)
    p.add_argument("--ejes-pilastras", default="xy")
    p.add_argument("--real", action="store_true")  # columnas de palacio: capiteles con oro y estandartes rojos
    p.add_argument("--madera", type=caja)  # trozo de un poste vertical de la imagen: pilastras de madera en vez de piedra
    p.add_argument("--plano", action="store_true")  # luz pareja en los trozos de piso: piso uniforme
    p.add_argument("--luz", type=float, default=1)  # más (o menos) luz en el piso y las paredes  # con --paredes: antorchas en ellas (imprime sus «fuegos»)
    a_args = p.parse_args()
    img = Image.open(REF / f"{a_args.nombre}.webp").convert("RGB")
    assert img.size == (1920, 1280), img.size  # salas.js mide todo sobre 1920×1280
    fondo, alfa = salon(img, a_args)
    frente = img.copy(); frente.putalpha(Image.fromarray(alfa))
    frente.save(DEST / f"{a_args.nombre}.webp", quality=86, method=6)
    fondo.resize((round(fondo.width * ESCALA_FONDO), round(fondo.height * ESCALA_FONDO)), Image.LANCZOS) \
        .save(DEST / f"{a_args.nombre}-muros.webp", quality=74, method=6)
    for f in (f"{a_args.nombre}.webp", f"{a_args.nombre}-muros.webp"):
        print(f, (DEST / f).stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
