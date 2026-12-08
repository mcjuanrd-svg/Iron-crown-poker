# Separa el logo Kingdom of Poker en capas: emblema sin letras + KING, DOM, OF, POKER (RGBA, resolución original).
# Uso: python capas.py [logo.webp]  ->  trabajo/capas/{base,king,dom,of,poker,completo}.png
import numpy as np, cv2, sys
from pathlib import Path
AQUI = Path(__file__).parent; FUENTES = AQUI / "fuentes"; TRABAJO = AQUI / "trabajo"
SALA = AQUI.parents[1] / "poker_ai" / "web" / "static" / "sala"
from PIL import Image
from scipy import ndimage
src = sys.argv[1] if len(sys.argv) > 1 else FUENTES / "logo-kingdom.webp"
out = TRABAJO / "capas"; out.mkdir(parents=True, exist_ok=True)
rgb = np.asarray(Image.open(src).convert("RGB")).astype(np.float64)
# 1) fondo blanco fuera (mismo método que el logo del lobby)
mn = rgb.min(2); lab, _ = ndimage.label(mn > 225)
borde = set(np.unique(np.r_[lab[0], lab[-1], lab[:, 0], lab[:, -1]])) - {0}
fondo = np.isin(lab, list(borde)); franja = ndimage.binary_dilation(fondo, iterations=3) & ~fondo
alfa = np.ones(mn.shape); alfa[fondo] = 0; alfa[franja] = np.clip((255 - mn) / 230, 0, 1)[franja]
col = rgb.copy(); m = franja & (alfa > .02)
col[m] = np.clip((rgb[m] - (1 - alfa[m])[:, None] * 255) / alfa[m][:, None], 0, 255)
# 2) letras: componentes doradas por posición (x mínima, y mínima) medidas en el original
R, B = rgb[..., 0], rgb[..., 2]
oro = ((R - B > 45) & (R > 110)).astype(np.uint8)
n, et, st, _ = cv2.connectedComponentsWithStats(oro, 8)
def comp(x0, x1, y0, y1):
    k = np.zeros(oro.shape, bool)
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if a > 300 and x0 <= x < x1 and y0 <= y < y1: k |= et == i
    return k
palabras = {"king": comp(390, 700, 430, 470), "dom": comp(700, 990, 430, 470),
            "of": comp(640, 720, 550, 565), "poker": comp(530, 800, 575, 615)}
todo = np.zeros(oro.shape, bool)
capas = {}
for nombre, k in palabras.items():
    k = ndimage.binary_dilation(k, iterations=4)            # borde biselado y antialias de la letra
    todo |= ndimage.binary_dilation(k, iterations=2)
    a = cv2.GaussianBlur(k.astype(np.float32), (0, 0), 1.0) * alfa
    capas[nombre] = (col, a)
# 3) emblema sin letras: se rellena con el azul de alrededor
base = cv2.inpaint(col.astype(np.uint8), todo.astype(np.uint8), 7, cv2.INPAINT_TELEA).astype(np.float64)
ys, xs = np.where(alfa > 0); y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
def guarda(nombre, c, a):
    Image.fromarray(np.dstack([c, a * 255]).round().clip(0, 255).astype(np.uint8)[y0:y1, x0:x1], "RGBA").save(f"{out}/{nombre}.png")
guarda("base", base, alfa)
guarda("completo", col, alfa)
for nombre, (c, a) in capas.items(): guarda(nombre, c, a)
print("recorte", x0, y0, x1 - x0, y1 - y0)
