# Fondo de madera sin el logo viejo, en coordenadas del último fotograma (el plano más abierto) x K.
import numpy as np, cv2, json
from scipy import ndimage
# Uso: python placa.py (después de medir.py)  ->  fuentes/placa.webp
from pathlib import Path
AQUI = Path(__file__).parent; FUENTES = AQUI / "fuentes"; TRABAJO = AQUI / "trabajo"
SALA = AQUI.parents[1] / "poker_ai" / "web" / "static" / "sala"
K = 1.5
fr = np.load(TRABAJO / "frames.npy"); cam = json.load(open(FUENTES / "camara.json"))
def M(i):
    s, r, tx, ty, _ = cam[i]; a = np.radians(r)
    return np.array([[s*np.cos(a), -s*np.sin(a), tx], [s*np.sin(a), s*np.cos(a), ty], [0, 0, 1]])
L = len(fr) - 1; W, H = int(1280*K), int(720*K)
up = cv2.resize(fr[L], (W, H), interpolation=cv2.INTER_CUBIC).astype(np.float32)
# el centro sale del primer fotograma (más cerca, más detalle)
A0 = (np.diag([K, K, 1]) @ M(L))[:2]
f0 = cv2.warpAffine(fr[0], A0, (W, H), flags=cv2.INTER_CUBIC).astype(np.float32)
v = cv2.warpAffine(np.ones((720, 1280), np.float32), A0, (W, H))
v = cv2.GaussianBlur(cv2.erode(v, np.ones((41, 41))), (0, 0), 12)[..., None]
placa = up * (1 - v) + f0 * v
# logo viejo: insignia redonda + cruz (medidas sobre el último fotograma), ensanchada por su sombra
m = np.zeros((H, W), np.uint8)
cv2.ellipse(m, (int(640*K), int(385*K)), (int(256*K), int(268*K)), 0, 0, 360, 1, -1)
cv2.rectangle(m, (int(608*K), int(100*K)), (int(672*K), int(160*K)), 1, -1)
# la veta es horizontal: cada fila se rellena interpolando entre sus dos bordes, y la textura se copia de la misma fila más a la izquierda
lo = cv2.GaussianBlur(placa, (0, 0), 6); hi = placa - lo
out = placa.copy()
for y in np.where(m.any(1))[0]:
    xs = np.where(m[y])[0]; a, b = xs.min() - 1, xs.max() + 1
    t = np.linspace(0, 1, b - a + 1)[:, None]
    seg = lo[y, a] * (1 - t) + lo[y, b] * t
    src = np.arange(a, b + 1) - int(520*K)
    out[y, a:b + 1] = seg + hi[y, np.clip(src, 0, W - 1)]
# costura suave
fe = cv2.GaussianBlur(m.astype(np.float32), (0, 0), 4)[..., None]
placa = (placa * (1 - fe) + out * fe).clip(0, 255).astype(np.uint8)
cv2.imwrite(str(FUENTES / "placa.webp"), placa, [cv2.IMWRITE_WEBP_QUALITY, 101])  # 101 = sin pérdida
