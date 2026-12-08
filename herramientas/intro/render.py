# Intro Kingdom of Poker: mismo zoom vibrante del vídeo original (cámara medida fotograma a fotograma)
# y las palabras se juntan: KING (izq.) + DOM (der.) chocan, OF baja, POKER sube.
# Uso: python render.py            -> los 150 fotogramas, el vídeo y el póster en salida/kingdom_poker_intro.* (ya no es la intro de la app)
#      python render.py 0 28 149   -> solo esos fotogramas en trabajo/render/ para revisarlos
import numpy as np, cv2, json, sys, subprocess
from pathlib import Path
AQUI = Path(__file__).parent; FUENTES = AQUI / "fuentes"; TRABAJO = AQUI / "trabajo"
SALA = AQUI.parents[1] / "poker_ai" / "web" / "static" / "sala"
K, FPS, N = 1.5, 25, 150
W, H = int(1280*K), int(720*K)
cam = json.load(open(FUENTES / "camara.json"))
def M(i):
    s, r, tx, ty, _ = cam[i]; a = np.radians(r)
    return np.array([[s*np.cos(a), -s*np.sin(a), tx], [s*np.sin(a), s*np.cos(a), ty], [0, 0, 1]])
L = N - 1
def camara(i):  # lienzo -> fotograma i
    return M(i) @ np.linalg.inv(M(L)) @ np.diag([1/K, 1/K, 1])
placa = cv2.imread(str(FUENTES / "placa.webp")).astype(np.float32) / 255
# logo nuevo: misma altura y centro que el viejo (cruz arriba en y=113, base en y=598, centro x=640)
alto = (598 - 113) * K
def capa(n):
    im = cv2.imread(str(TRABAJO / "capas" / f"{n}.png"), cv2.IMREAD_UNCHANGED).astype(np.float32) / 255
    return im
nombres = ["base", "king", "dom", "of", "poker"]
src = {n: capa(n) for n in nombres}
h0, w0 = src["base"].shape[:2]; f = alto / h0
x0, y0 = 640*K - w0*f/2, 113*K
def premult(im): return np.dstack([im[..., :3] * im[..., 3:], im[..., 3:]])
def coloca(im, dx=0., dy=0., esc=1., cx=0., cy=0.):
    # capa en el lienzo: escala f, desplazada (dx, dy) en píxeles del lienzo y escalada 'esc' alrededor de (cx, cy) de la capa
    A = np.array([[f*esc, 0, x0 + dx + cx*f*(1-esc)], [0, f*esc, y0 + dy + cy*f*(1-esc)]])
    return cv2.warpAffine(premult(im), A, (W, H), flags=cv2.INTER_CUBIC, borderValue=0).clip(0, 1)
def sobre(fondo, p): return p[..., :3] + fondo * (1 - p[..., 3:])
# cajas de cada palabra (en la capa) para el choque y el destello
def caja(n):
    ys, xs = np.where(src[n][..., 3] > .5); return xs.min(), ys.min(), xs.max(), ys.max()
kb, db = caja("king"), caja("dom")
union_x = (kb[2] + db[0]) / 2; union_y = (kb[1] + kb[3]) / 2  # punto donde se tocan G y D
# sombra del logo sobre la madera
sil = coloca(src["base"])[..., 3]
sombra = cv2.GaussianBlur(sil, (0, 0), 14*K); sombra = np.roll(sombra, int(10*K), 0) * .65
fondo = placa * (1 - sombra[..., None])
base = sobre(fondo, coloca(src["base"]))

T_SALE, T_CHOQUE = .20, 1.10      # KING y DOM: entran y se tocan
T_OF, T_POKER, DUR_V = 1.45, 1.85, .55
def mezcla(u): u = np.clip(u, 0, 1); return .55*u + .45*(3*u*u - 2*u**3)  # velocidad moderada hasta el contacto
def sale(u): u = np.clip(u, 0, 1); return 1 - (1 - u)**3
def rebote(t, A):  # retroceso amortiguado tras el golpe
    return 0 if t <= 0 else A * np.exp(-9*t) * np.sin(26*t)

# fuera de pantalla: el borde visible del lienzo al empezar (con el zoom de ese momento)
inv = np.linalg.inv(camara(int(T_SALE*FPS)))
izq = (inv @ [0, 360, 1])[0]; der = (inv @ [1280, 360, 1])[0]
dk0 = izq - (x0 + kb[2]*f) - 30*K       # KING arranca con su borde derecho fuera por la izquierda
dd0 = der - (x0 + db[0]*f) + 30*K       # DOM arranca fuera por la derecha
caida = 230*K

def palabras(t):
    capas = []
    u = (t - T_SALE) / (T_CHOQUE - T_SALE)
    r = rebote(t - T_CHOQUE, 9*K)
    pulso = 1 + .035*np.exp(-((t - T_CHOQUE - .07) / .09)**2)   # KINGDOM se hincha un poco al encajar
    if u <= 1:
        capas += [coloca(src["king"], dk0 * (1 - mezcla(u))), coloca(src["dom"], dd0 * (1 - mezcla(u)))]
    else:
        capas += [coloca(src["king"], -r, 0, pulso, union_x, union_y), coloca(src["dom"], r, 0, pulso, union_x, union_y)]
    for n, t0, d in (("of", T_OF, -caida), ("poker", T_POKER, caida)):
        v = (t - t0) / DUR_V
        if v <= 0: continue
        e = sale(v) + .04*np.sin(np.pi*np.clip(v, 0, 1))  # pequeño asentamiento
        p = coloca(src[n], 0, d * (1 - e))
        capas.append(p * np.clip(v * 2.2, 0, 1))
    return capas

def destello(t):
    # brillo dorado suave en el punto de unión + barrido de luz sobre KINGDOM
    g = np.exp(-((t - T_CHOQUE - .06) / .16)**2) * (t > T_CHOQUE - .05)
    return g

yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
px, py = x0 + union_x*f, y0 + union_y*f
halo = np.exp(-((xx - px)**2 + ((yy - py)*1.6)**2) / (2*(95*K)**2))[..., None] * np.array([.35, .75, 1.0], np.float32)  # BGR dorado
kingdom_a = None
def fotograma(i):
    t = i / FPS
    acc = None
    # desenfoque de movimiento: 4 submuestras dentro de medio fotograma
    for k in range(4):
        tk = t + k / (4*FPS) * .5
        im = base.copy()
        for p in palabras(tk): im = sobre(im, p)
        acc = im if acc is None else acc + im
    im = acc / 4
    g = destello(t)
    if g > .003:
        ka = (coloca(src["king"])[..., 3] + coloca(src["dom"])[..., 3]).clip(0, 1)[..., None]
        s = (t - T_CHOQUE) / .55  # barrido diagonal de izquierda a derecha
        bx = x0 + (kb[0] + (db[2] - kb[0]) * s) * f
        banda = np.exp(-((xx - bx + (yy - py)*.5) / (28*K))**2)[..., None]
        im = im + halo * .4 * g + ka * banda * .45 * (0 < s < 1.2) * np.array([.55, .85, 1.0], np.float32)
    im = cv2.warpAffine(im.clip(0, 1), camara(i)[:2], (1280, 720), flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_REFLECT)
    return (im.clip(0, 1) * 255 + .5).astype(np.uint8)

if __name__ == "__main__":
    sal = TRABAJO / "render"; sal.mkdir(parents=True, exist_ok=True)
    solo = [int(x) for x in sys.argv[1:]]
    for i in solo or range(N): cv2.imwrite(str(sal / f"f{i:03d}.png"), fotograma(i))
    if not solo:  # vídeo (mismo formato que el original: H.264, 25 fps, sin audio) y póster = último fotograma
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS), "-i", str(sal / "f%03d.png"),
                        "-c:v", "libx264", "-profile:v", "high", "-preset", "slow", "-crf", "19", "-pix_fmt", "yuv420p",
                        "-movflags", "+faststart", "-an", str(AQUI / "salida" / "kingdom_poker_intro.mp4")], check=True)
        cv2.imwrite(str(AQUI / "salida" / "kingdom_poker_intro.webp"), cv2.imread(str(sal / f"f{N-1:03d}.png")), [cv2.IMWRITE_WEBP_QUALITY, 88])
