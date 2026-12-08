# La palabra IRON del logo, en acero forjado gótico: las letras I-R-O-N salen de la propia referencia que dio el usuario
# (fuentes/iron-crown/referencia-ironbound.webp, palabra «IRONBOUND»), separadas de su cinta oscura con transparencia.
# Uso: iron_fondo.py llama a iron_forjado(); `python hierro.py` deja una prueba en trabajo/iron-forjado.png.
import numpy as np, cv2
from PIL import Image
from pathlib import Path
from scipy import ndimage

REF = Path(__file__).parent / "fuentes" / "iron-crown" / "referencia-ironbound.webp"
CAJA = (660, 880, 170, 500)          # filas y columnas de «IRONB» en la referencia (1024×1024)
LETRAS = ((30, 72), (74, 147), (147, 215), (215, 292))   # columnas (dentro de CAJA) de I, R, O, N; la B queda fuera
CONTRAPUNZON = 250                   # huecos menores (px) son grano del metal; los de R y O, mayores, quedan abiertos


def _letras():
    """Cada letra de la referencia como RGBA 0..1 recortada a su caja."""
    r = np.asarray(Image.open(REF).convert("RGB")).astype(np.float32) / 255
    y0, y1, x0, x1 = CAJA
    c = r[y0:y1, x0:x1]
    L = cv2.GaussianBlur(c.mean(2), (0, 0), 1.3)
    m = cv2.morphologyEx((L > .18).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)).astype(bool)
    lab, _ = ndimage.label(m)
    out = []
    for a, b in LETRAS:
        trozo = lab[:, a:b]
        ids, n = np.unique(trozo[trozo > 0], return_counts=True)
        k = ids[n.argmax()]                                  # la pieza grande de esa franja es la letra
        letra = lab == k
        huecos = ndimage.binary_fill_holes(letra) & ~letra   # grano y gotas rojas dentro del metal: se rellenan
        hl, nh = ndimage.label(huecos)
        tam = ndimage.sum(huecos, hl, range(1, nh + 1))
        letra |= np.isin(hl, [i + 1 for i, t in enumerate(tam) if t < CONTRAPUNZON])
        # borde suave: el filo claro decide el alfa; por dentro, opaco
        suave = np.clip((L - .12) / .10, 0, 1)
        dentro = cv2.erode(letra.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
        cerca = cv2.dilate(letra.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
        alfa = np.where(dentro, 1.0, np.where(cerca, suave, 0.0)).astype(np.float32)
        ys, xs = np.nonzero(alfa > .02)
        sl = slice(ys.min(), ys.max() + 1), slice(xs.min(), xs.max() + 1)
        out.append(np.dstack([c[sl], alfa[sl]]))
    return out


def _escala(im, f):
    pm = Image.fromarray((np.dstack([im[..., :3] * im[..., 3:], im[..., 3:]]) * 255).round().astype(np.uint8), "RGBa")
    w, h = max(1, round(im.shape[1] * f)), max(1, round(im.shape[0] * f))
    a = np.asarray(pm.resize((w, h), Image.LANCZOS).convert("RGBA")).astype(np.float32) / 255
    return a


def iron_forjado(forma, derecha, base, alto=116, hueco=18):
    """Capa RGBA 0..1 del tamaño `forma` con IRON terminando en x=`derecha` y apoyado en y=`base`.
    Cada letra se lleva al mismo alto (en la referencia la cinta está arqueada y I y R salen mayores)."""
    letras = [_escala(l, alto / l.shape[0]) for l in _letras()]
    ancho = sum(l.shape[1] for l in letras) + hueco * (len(letras) - 1)
    capa = np.zeros((*forma, 4), np.float32)
    x, base = round(derecha - ancho), round(base)
    for l in letras:
        h, w = l.shape[:2]
        zona = capa[base - h:base, x:x + w]
        a = l[..., 3:]
        zona[..., :3] = l[..., :3] * a + zona[..., :3] * zona[..., 3:] * (1 - a)
        zona[..., 3:] = a + zona[..., 3:] * (1 - a)
        zona[..., :3] /= np.maximum(zona[..., 3:], 1e-6)
        x += w + hueco
    # carmesí de la referencia, discreto: solo en los huecos más oscuros del metal (nunca en los filos claros)
    lum = capa[..., :3].mean(2)
    hondo = (np.clip((.2 - lum) / .12, 0, 1) * capa[..., 3])[..., None] * .4
    capa[..., :3] = capa[..., :3] * (1 - hondo) + np.array([.42, .03, .05]) * hondo
    # pulido: más definición en el grano (máscara de enfoque) y filos claros algo más plateados; los oscuros no cambian
    rgb = capa[..., :3]
    rgb = rgb + .45 * (rgb - cv2.GaussianBlur(rgb, (0, 0), 1.6))
    rgb = rgb.clip(0, 1) ** .88                                   # medios algo más claros: el acero se lee mejor
    luz = (np.clip((rgb.mean(2) - .30) / .45, 0, 1) ** 1.3)[..., None]
    rgb = rgb + luz * .34 * (np.array([.97, .98, 1.0]) - rgb)
    capa[..., :3] = rgb.clip(0, 1)
    # contorno negro fino y sombra, como en la referencia: el acero oscuro se separa del azul del emblema
    a = capa[..., 3]
    borde = cv2.GaussianBlur(cv2.dilate(a, np.ones((5, 5), np.uint8)), (0, 0), 1.0)
    sombra = np.roll(np.roll(cv2.GaussianBlur(a, (0, 0), 4), 4, 0), 2, 1) * .7
    oscuro = np.maximum(borde * .92, sombra)
    halo = cv2.GaussianBlur(a, (0, 0), 7) * .34          # halo plata muy discreto, por fuera del contorno negro
    fondo_a = oscuro + halo * (1 - oscuro)
    fondo_rgb = (np.array([.03, .02, .02]) * oscuro[..., None] + np.array([.86, .89, .94]) * (halo * (1 - oscuro))[..., None]) / np.maximum(fondo_a, 1e-6)[..., None]
    out_a = a + fondo_a * (1 - a)
    out_rgb = (capa[..., :3] * a[..., None] + fondo_rgb * (fondo_a * (1 - a))[..., None]) / np.maximum(out_a, 1e-6)[..., None]
    return np.dstack([out_rgb, out_a]).clip(0, 1)


if __name__ == "__main__":
    aqui = Path(__file__).parent
    capa = iron_forjado((260, 520), 500, 200)
    fondo = np.zeros_like(capa); fondo[..., :3] = (.07, .12, .2); fondo[..., 3] = 1
    a = capa[..., 3:]; prueba = capa[..., :3] * a + fondo[..., :3] * (1 - a)
    (aqui / "trabajo").mkdir(exist_ok=True)
    Image.fromarray((prueba * 255).round().astype(np.uint8)).resize((1040, 520), Image.LANCZOS).save(aqui / "trabajo" / "iron-forjado.png")
