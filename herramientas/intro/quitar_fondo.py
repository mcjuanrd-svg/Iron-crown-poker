# Logo del lobby: quita el fondo blanco que toca el borde (no el blanco de los naipes, que está dentro del escudo).
# Uso: python quitar_fondo.py fuentes/logo-kingdom.webp ../../poker_ai/web/static/sala/lobby/logo.webp
import sys, numpy as np
from PIL import Image
from scipy import ndimage
src, dst = sys.argv[1], sys.argv[2]
rgb = np.asarray(Image.open(src).convert("RGB")).astype(np.float64)
mn = rgb.min(axis=2)
claro = mn > 225
lab, _ = ndimage.label(claro)
borde = set(np.unique(np.r_[lab[0], lab[-1], lab[:, 0], lab[:, -1]])) - {0}
fondo = np.isin(lab, list(borde))
# franja antialias: 3 px alrededor del fondo; alfa según cuánto se aleja del blanco (contorno azul marino ~ min 25)
franja = ndimage.binary_dilation(fondo, iterations=3) & ~fondo
alfa = np.ones(mn.shape)
alfa[fondo] = 0
a = np.clip((255 - mn) / (255 - 25), 0, 1)
alfa[franja] = a[franja]
# descontaminar: quitar el blanco mezclado en la franja
out = rgb.copy()
m = franja & (alfa > 0.02)
out[m] = np.clip((rgb[m] - (1 - alfa[m])[:, None] * 255) / alfa[m][:, None], 0, 255)
rgba = np.dstack([out, alfa * 255]).round().astype(np.uint8)
im = Image.fromarray(rgba, "RGBA")
im = im.crop(im.getbbox())
w, h = im.size
im = im.resize((round(w * 440 / h), 440), Image.LANCZOS)  # misma altura que el logo anterior
im.save(dst, "WEBP", quality=90, method=6)
print(im.size)
