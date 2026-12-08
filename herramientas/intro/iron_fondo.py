# Quita el fondo de cuadros (pintado en la imagen, sin transparencia) de los logos de Iron Crown Poker.
# Uso: python iron_fondo.py  ->  fuentes/iron-crown/{logo,emblema,iron,crown,poker}.png (RGBA, misma resolución)
# El emblema se reconstruye desde el propio logo (sin letras, azul liso, aros completos y lisos); las letras son las
# imágenes 3D de poker_ai/web/static/img/ (iron-crown-3d.png y poker-3d.png), con la medida de las del logo original.
# El fondo son cuadros grises claros neutros. Lo que es neutro y toca el borde de la imagen es fondo o sombra:
# su transparencia sale de cuánto oscurece al fondo de alrededor (la sombra de las letras queda como sombra real).
# El borde del logo se separa del gris del fondo (sin halo claro alrededor).
import numpy as np, cv2
from naipes import con_naipes
from hierro import iron_forjado
from pathlib import Path
from PIL import Image
from scipy import ndimage
CARPETA = Path(__file__).parent / "fuentes" / "iron-crown"


def quitar_fondo(src):
    rgb = np.asarray(Image.open(src).convert("RGB")).astype(np.float32)
    g = rgb.mean(2)
    croma = rgb.max(2) - rgb.min(2)
    # la compresión tiñe un poco el gris junto al oro: claro y poco saturado también es fondo (el oro tiene croma > 50)
    neutro = (croma <= 10) | ((croma <= 26) & (g >= 120))
    lab, _ = ndimage.label(neutro)
    borde = set(np.unique(np.r_[lab[0], lab[-1], lab[:, 0], lab[:, -1]])) - {0}
    fuera = np.isin(lab, list(borde))                       # fondo + sombras sobre el fondo
    claro = fuera & (g >= 190)                               # cuadros sin sombra: el fondo tal cual
    # fondo «detrás» de cada píxel: los cuadros visibles, continuados bajo la sombra y el logo
    fondo = cv2.inpaint(np.where(claro, g, 0).astype(np.uint8), (~claro).astype(np.uint8), 9, cv2.INPAINT_TELEA)
    fondo = fondo.astype(np.float32).clip(150, 255)
    alfa = np.ones(g.shape, np.float32)
    col = rgb.copy()
    # fuera: negro con la opacidad de lo que oscurece (sombra); el fondo limpio queda transparente
    a_fuera = np.clip(1 - g / fondo, 0, 1)
    a_fuera[a_fuera < .05] = 0
    alfa[fuera] = a_fuera[fuera]
    col[fuera] = 0
    # borde del logo (2 px hacia dentro): mezcla de logo y fondo -> se separa con el color de un poco más adentro
    dentro = ~fuera
    banda = dentro & ndimage.binary_dilation(fuera, iterations=2)
    nucleo = dentro & ~banda
    puro = cv2.inpaint(rgb.clip(0, 255).astype(np.uint8), (~nucleo).astype(np.uint8), 4, cv2.INPAINT_TELEA).astype(np.float32)
    F, B = puro[banda], np.repeat(fondo[banda][:, None], 3, 1)
    d = F - B
    a = np.clip(((rgb[banda] - B) * d).sum(1) / np.maximum((d * d).sum(1), 1), 0, 1)
    alfa[banda] = a
    col[banda] = F
    alfa = alfa.clip(0, 1)
    return Image.fromarray(np.dstack([col, alfa * 255]).round().clip(0, 255).astype(np.uint8), "RGBA")


def elip(n): return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (n, n))
R_INT, ARO = 268, (272, 297)     # radio donde empiezan los aros; franja del aro fino (desde el centro del disco)
N_ANG = 2880


def polar(im, c, R): return cv2.warpPolar(im, (R, N_ANG), c, R, cv2.INTER_LINEAR + cv2.WARP_POLAR_LINEAR)
def cartesiana(p, c, R, forma):
    return cv2.warpPolar(p, (forma[1], forma[0]), c, R, cv2.INTER_LINEAR + cv2.WARP_POLAR_LINEAR + cv2.WARP_INVERSE_MAP)


def rellena_giro(P, hueco):
    """P: (ángulo, radio, canal). Cada radio se rellena siguiendo el círculo, interpolando entre los ángulos vecinos."""
    out = P.copy(); t = np.arange(len(P))
    for r in range(P.shape[1]):
        h = hueco[:, r]
        if not h.any() or h.all(): continue
        ok = np.nonzero(~h)[0]; tt = np.r_[ok - len(P), ok, ok + len(P)]
        for k in range(P.shape[2]):
            v = P[ok, r, k]; out[h, r, k] = np.interp(t[h], tt, np.r_[v, v, v])
    return out


def cierra_aro(P, hueco):
    """Aro fino: no es un círculo perfecto (282 px a los lados, 291 abajo). En los ángulos 'hueco' se pinta el perfil
    de los extremos, desplazado al radio interpolado, para que el aro siga sin deformarse."""
    a, b = ARO; banda = P[:, a:b]
    oro = np.clip(banda[..., 0] - banda[..., 2], 0, None) * banda[..., 3]
    pico = (oro**2 * np.arange(a, b)).sum(1) / np.maximum((oro**2).sum(1), 1e-6)
    valido = ~hueco & (oro.max(1) > .15)
    ok = np.nonzero(valido)[0]; n = len(P); out = P.copy(); x = np.arange(a, b, dtype=np.float32)
    for t in np.nonzero(hueco)[0]:
        j = np.searchsorted(ok, t); tp, tn = ok[j - 1], ok[j % len(ok)]
        dn = (tn - t) % n; dp = (t - tp) % n; w = dp / (dp + dn)
        rp = (1 - w) * pico[tp] + w * pico[tn]
        for k in range(4):
            vp = np.interp(x - (rp - pico[tp]), x, P[tp, a:b, k]); vn = np.interp(x - (rp - pico[tn]), x, P[tn, a:b, k])
            out[t, a:b, k] = (1 - w) * vp + w * vn
    return out


def emblema_sin_letras(logo, emblema, tapa, c, R, r):
    """El emblema del propio logo, sin letras: azul liso, corona, aros continuados por detrás de las letras y aro fino cerrado."""
    rgb = logo[..., :3]
    base = logo.copy()
    borde = r > 324                                         # canto exterior y la cruz de arriba: del emblema (sin sombras)
    base[borde] = emblema[borde]
    # azul liso: media muy suave del azul del logo (sin manchas ni sombras)
    azul = (r < 330) & (rgb[..., 2] - rgb[..., 0] > .03)
    w = cv2.GaussianBlur((azul & ~tapa).astype(np.float32), (0, 0), 40)
    campo = cv2.GaussianBlur(rgb * (azul & ~tapa)[..., None], (0, 0), 40) / np.maximum(w, 1e-4)[..., None]
    dentro = (r < R_INT)
    corona = cv2.dilate((emblema[..., 0] - emblema[..., 2] > .1).astype(np.uint8), elip(5)) > 0
    base[..., :3] = np.where((dentro & (azul | tapa | ~corona))[..., None], campo, base[..., :3])
    base[dentro & tapa & corona] = emblema[dentro & tapa & corona]
    base[dentro, 3] = 1
    # aros: en polares son franjas rectas
    P = polar(base, c, R); H = polar(tapa.astype(np.float32), c, R) > .3
    H[:, :R_INT - 2] = False
    P = rellena_giro(P, H)
    filas = H[:, ARO[0]:ARO[1]].any(1)
    ang = np.arange(N_ANG) * 360 / N_ANG
    oro = np.clip(P[:, ARO[0]:ARO[1], 0] - P[:, ARO[0]:ARO[1], 2], 0, None).max(1)
    huecos = (ang > 20) & (ang < 160) & (oro < .15)          # los cortes del aro fino, abajo (ángulo 90 = abajo)
    P = cierra_aro(P, filas | huecos)
    M = H.copy(); M[filas | huecos, ARO[0]:ARO[1]] = True
    nuevo = cartesiana(P, c, R, r.shape); cambia = cartesiana(M.astype(np.float32), c, R, r.shape) > .02
    base[cambia] = nuevo[cambia]
    base[r > 336] = 0                                       # fuera del canto: transparente (sin la sombra gris del original)
    return base


def capas(logo, emblema):
    """logo, emblema: RGBA 0..1 sin fondo. Devuelve el emblema sin letras y las capas IRON, CROWN y POKER."""
    disco = ndimage.binary_fill_holes(emblema[..., 3] > .5)
    ys, xs = np.nonzero(disco); c = (float(xs.mean()), float(ys.mean())); R = 345
    yy, xx = np.mgrid[:logo.shape[0], :logo.shape[1]]; r = np.hypot(xx - c[0], yy - c[1])
    rgb = logo[..., :3]; croma = rgb.max(2) - rgb.min(2)
    pm = lambda im: np.dstack([im[..., :3] * im[..., 3:], im[..., 3:]])
    def nucleo_contra(fondo):
        # letra: distinta del fondo, dorada (no gris ni azul: fuera quedan sombras, halos y el brillo sobre el azul) y gruesa
        clara = (np.abs(pm(logo) - pm(fondo)).max(2) > .12) & (rgb[..., 0] - rgb[..., 2] > .02) & (croma > .17) & (logo[..., 3] > .5)
        # caras de la letra (oro claro, gruesas); la apertura quita las tiras del aro
        cara = cv2.morphologyEx((clara & (rgb.mean(2) > .42)).astype(np.uint8), cv2.MORPH_OPEN, elip(9))
        # la extrusión 3D está pegada a la cara (≤ 13 px); la sombra de la letra sobre el aro llega más lejos y no es letra
        cerca = (cv2.distanceTransform((cara == 0).astype(np.uint8), cv2.DIST_L2, 5) <= 13) | (r > 334)   # fuera del disco no hay aro
        return ndimage.binary_propagation(cara > 0, mask=clara & cerca)
    nucleo = nucleo_contra(emblema)
    for _ in range(2):   # el emblema se reconstruye desde el logo y las letras se vuelven a medir contra él (ya alineado)
        tapa = cv2.dilate(nucleo.astype(np.uint8), elip(11)) > 0
        base = emblema_sin_letras(logo, emblema, tapa, c, R, r)
        nucleo = nucleo_contra(base)
    # palabras: componentes grandes; los huecos pequeños dentro de la letra se rellenan (los de la O, R y P no)
    n, et, st, cen = cv2.connectedComponentsWithStats(nucleo.astype(np.uint8), 8)
    palabra = np.zeros(nucleo.shape, np.int32)               # 1 IRON, 2 CROWN, 3 POKER
    for i in range(1, n):
        if st[i, 4] < 800: continue
        cx, cy = cen[i]; palabra[et == i] = 3 if cy > 560 else (1 if cx < 611 else 2)
    assert set(np.unique(palabra)) == {0, 1, 2, 3}, "no se encontraron las tres palabras"
    lleno = ndimage.binary_fill_holes(palabra > 0); hl, nh = ndimage.label(lleno & ~(palabra > 0))
    tam = ndimage.sum(np.ones_like(hl), hl, range(1, nh + 1))
    peq = np.isin(hl, 1 + np.nonzero(tam < 150)[0])
    _, idx = cv2.distanceTransformWithLabels((palabra == 0).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    py, px = np.nonzero(palabra); de = np.zeros(idx.max() + 1, np.int32); de[idx[py, px]] = palabra[py, px]
    cercana = de[idx]
    letra = (palabra > 0) | peq
    # borde nítido: alfa geométrica (antialias de ~1 px), color del interior de la letra continuado (sin gris ni azul)
    alfa = cv2.GaussianBlur(letra.astype(np.float32), (0, 0), .7)
    interior = ndimage.binary_erosion(letra, iterations=1)
    col = cv2.inpaint((rgb * 255).astype(np.uint8), (~interior).astype(np.uint8), 3, cv2.INPAINT_TELEA).astype(np.float32) / 255
    col[interior] = rgb[interior]
    letras = {nombre: np.dstack([col, alfa * (cercana == k)]) for k, nombre in ((1, "iron"), (2, "crown"), (3, "poker"))}
    return base, letras


def alisa_aros(base, c, R):
    """Aros exterior e interior lisos: en polares cada aro es una franja recta; se suaviza a lo largo del giro
    (quita textura y manchas, conserva el relieve del canto). La cruz de arriba se deja tal cual."""
    P = polar(base, c, R)
    pm = np.concatenate([P[..., :3] * P[..., 3:], P[..., 3:]], 2)
    liso = np.concatenate([pm[-200:], pm, pm[:200]])
    liso = cv2.GaussianBlur(liso, (1, 0), sigmaX=0.01, sigmaY=18)[200:-200]       # ~2,3° a lo largo del giro
    ang = np.arange(N_ANG) * 360 / N_ANG
    cruz = np.clip((np.abs(ang - 270) - 14) / 6, 0, 1)[:, None, None]             # 0 en la cruz, 1 lejos
    radio = np.clip((np.arange(R) - (R_INT - 6)) / 4, 0, 1)[None, :, None]          # solo los aros
    w = cruz * radio
    pm = pm * (1 - w) + liso * w
    P = np.concatenate([pm[..., :3] / np.maximum(pm[..., 3:], 1e-6), pm[..., 3:]], 2)
    out = base.copy(); zona = (cartesiana(np.ascontiguousarray(w[..., 0], np.float32), c, R, base.shape[:2]) > 0)
    nuevo = cartesiana(P, c, R, base.shape[:2])
    out[zona] = nuevo[zona]
    return out


IMG = Path(__file__).parents[2] / "poker_ai" / "web" / "static" / "img"
def palabra_3d(archivo, x0, x1, escala, centro, forma):
    """Palabra de las imágenes 3D (fondo transparente): columnas x0..x1, a 'escala', centrada en 'centro' del logo."""
    im = Image.open(IMG / archivo).convert("RGBA")
    im = im.crop((x0, 0, x1, im.height)); im = im.crop(im.getbbox())
    im = im.convert("RGBa").resize((round(im.width * escala), round(im.height * escala)), Image.LANCZOS).convert("RGBA")
    lienzo = Image.new("RGBA", (forma[1], forma[0]))
    lienzo.paste(im, (round(centro[0] - im.width / 2), round(centro[1] - im.height / 2)))
    return np.asarray(lienzo).astype(np.float32) / 255


def oro_natural(capa):
    """CROWN en oro metálico natural: el relieve (luz y sombra) se mantiene, pero sin el amarillo chillón ni los blancos."""
    lum = capa[..., :3] @ np.array([.3, .55, .15], np.float32)
    t = np.clip((lum - .1) / .85, 0, 1) ** 1.7       # los amarillos claros bajan a oro medio; solo los filos quedan claros
    paradas = np.array([0, .45, .8, 1], np.float32)
    tonos = np.array([(.20, .12, .04), (.56, .38, .13), (.78, .60, .28), (.93, .82, .55)], np.float32)
    oro = np.stack([np.interp(t, paradas, tonos[:, k]) for k in range(3)], -1)
    return np.dstack([capa[..., :3] * .15 + oro * .85, capa[..., 3:]])


def sobre(fondo, capa):
    a = capa[..., 3:]; ao = a + fondo[..., 3:] * (1 - a)
    co = (capa[..., :3] * a + fondo[..., :3] * fondo[..., 3:] * (1 - a)) / np.maximum(ao, 1e-6)
    return np.dstack([co, ao])


def png(im, nombre):
    Image.fromarray((im.clip(0, 1) * 255).round().astype(np.uint8), "RGBA").save(CARPETA / f"{nombre}.png", optimize=True)


if __name__ == "__main__":
    logo, emblema = (np.asarray(quitar_fondo(CARPETA / f"{n}-original.webp")).astype(np.float32) / 255 for n in ("logo", "emblema"))
    base, viejas = capas(logo, emblema)
    disco = ndimage.binary_fill_holes(emblema[..., 3] > .5); ys, xs = np.nonzero(disco)
    base = alisa_aros(base, (float(xs.mean()), float(ys.mean())), 345)
    png(base, "emblema-base")              # sin naipes: para probar naipes.py por separado
    base = con_naipes(base)                 # A♠ y K♥ dentro de la corona (naipes.py)
    png(base, "emblema")
    # letras: las imágenes 3D (fondo transparente, más nítidas), con el mismo ancho y centro que las del logo original
    def caja(a): ys, xs = np.nonzero(a[..., 3] > .5); return xs.min(), ys.min(), xs.max(), ys.max()
    centro = {n: ((caja(v)[0] + caja(v)[2]) / 2, (caja(v)[1] + caja(v)[3]) / 2) for n, v in viejas.items()}
    ancho = {n: caja(v)[2] - caja(v)[0] for n, v in viejas.items()}
    IRON, CROWN, POKER = (151, 1058), (1198, 2514), (152, 1401)       # columnas de cada palabra en las imágenes 3D
    escala = (ancho["iron"] + ancho["crown"]) / ((IRON[1] - IRON[0]) + (CROWN[1] - CROWN[0]))
    forma = logo.shape[:2]
    letras = {"iron": palabra_3d("iron-crown-3d.png", *IRON, escala, centro["iron"], forma),
              "crown": oro_natural(palabra_3d("iron-crown-3d.png", *CROWN, escala, centro["crown"], forma)),
              "poker": palabra_3d("poker-3d.png", *POKER, escala * .6, centro["poker"], forma)}   # POKER al 60 %
    # IRON: acero forjado gótico de la referencia (hierro.py), algo más separado de CROWN que antes y sobre su misma base
    cx0, _, _, cy1 = caja(letras["crown"])
    letras["iron"] = iron_forjado(forma, cx0 - 16 - (centro["crown"][0] - ancho["crown"] / 2 - (centro["iron"][0] + ancho["iron"] / 2)), cy1 + 1)
    completo = base
    for nombre, capa in letras.items():
        png(capa, nombre); completo = sobre(completo, capa)
    png(completo, "logo")
    print("escala", round(escala, 3), {n: caja(v) for n, v in letras.items()})
