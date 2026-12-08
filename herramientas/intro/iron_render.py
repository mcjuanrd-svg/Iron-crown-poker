# Intro Iron Crown Poker: mismo estilo que la de Kingdom (madera, desenfoque de movimiento, golpe con brillo dorado),
# pero la cámara se acerca despacio al logo con un temblor sutil. IRON entra por la izquierda, CROWN por la derecha,
# chocan y encajan en el centro; después POKER sube desde abajo.
# Uso: python iron_render.py            -> 150 fotogramas, salida/iron_crown_poker_intro.mp4 y su póster .webp, instalados en sala/intro/
#      python iron_render.py 0 50 149   -> solo esos fotogramas en trabajo/iron-crown/ para revisarlos
# Necesita fuentes/iron-crown/{logo,emblema,iron,crown,poker}.png (los genera iron_fondo.py).
import numpy as np, cv2, sys, subprocess, shutil
from pathlib import Path
AQUI = Path(__file__).parent; FUENTES = AQUI / "fuentes"; TRABAJO = AQUI / "trabajo" / "iron-crown"; SALIDA = AQUI / "salida"
APP = AQUI.parents[1] / "poker_ai" / "web" / "static" / "sala" / "intro"
K, FPS, N = 1.5, 25, 150
W, H = int(1280*K), int(720*K)


def lee(n): return cv2.imread(str(FUENTES / "iron-crown" / f"{n}.png"), cv2.IMREAD_UNCHANGED).astype(np.float32) / 255
logo = lee("logo")
capas = {n: lee(n) for n in ("iron", "crown", "poker")}
capas["base"] = lee("emblema")              # el emblema sin letras, con los aros completos
def premult(im): return np.dstack([im[..., :3] * im[..., 3:], im[..., 3:]])

def caja(im):
    ys, xs = np.where(im[..., 3] > .5); return xs.min(), ys.min(), xs.max(), ys.max()
lb = caja(logo); ib, cb, pb = caja(capas["iron"]), caja(capas["crown"]), caja(capas["poker"])

# --- colocación en el lienzo (K = 1,5): con el zoom final (ZOOM) el logo mide 520 px de alto, centrado ------------------------------------
ZOOM = 1.28                            # la cámara va de 1 a ZOOM: nunca se ve fuera de la madera
f = 520/ZOOM*K / (lb[3] - lb[1])
x0 = 640*K - (lb[0] + lb[2]) / 2 * f; y0 = 352*K - (lb[1] + lb[3]) / 2 * f
def coloca(im, dx=0., dy=0., esc=1., cx=0., cy=0.):
    A = np.array([[f*esc, 0, x0 + dx + cx*f*(1-esc)], [0, f*esc, y0 + dy + cy*f*(1-esc)]])
    return cv2.warpAffine(premult(im), A, (W, H), flags=cv2.INTER_CUBIC, borderValue=0).clip(0, 1)
def sobre(fondo, p): return p[..., :3] + fondo * (1 - p[..., 3:])

placa = cv2.imread(str(FUENTES / "placa.webp")).astype(np.float32) / 255
# la placa tiene una franja borrosa donde estaba el logo antiguo (x 590..1110 del lienzo); el logo nuevo es más ancho
# y la dejaba ver. Se le pone la veta real de la madera de los lados (en espejo); la costura (x 960) queda tras el emblema.
luz = cv2.GaussianBlur(placa, (0, 0), 20); veta = placa - luz
xs = np.arange(W); fuente = np.where(xs < 960, 1180 - xs, 2220 - xs).clip(0, W - 1)
dentro = np.clip(np.minimum(xs - 590, 1110 - xs) / 30, 0, 1)[None, :, None]
placa = luz + veta * (1 - dentro) + veta[:, fuente] * dentro
sil = coloca(capas["base"])[..., 3]
sombra = np.roll(cv2.GaussianBlur(sil, (0, 0), 14*K), int(10*K), 0) * .65
base = sobre(placa * (1 - sombra[..., None]), coloca(capas["base"]))
# cada palabra lleva su sombra sobre la madera (igual que la del emblema); sobre el emblema no cae
fuera_emblema = 1 - coloca(capas["base"])[..., 3:]
def sombra_de(im):
    a = cv2.GaussianBlur(im[..., 3], (0, 0), 7*K/f); a = np.roll(a, int(round(6*K/f)), 0) * .45   # discreta
    return np.dstack([np.zeros_like(im[..., :3]), a])
sombras = {n: sombra_de(capas[n]) for n in ("iron", "crown")}
def con_sombra(n, *args):
    s = coloca(sombras[n], *args); s[..., 3:] *= fuera_emblema
    return [s, coloca(capas[n], *args)]

# --- tiempos ---------------------------------------------------------------------------------------------
T_ENTRA, T_CHOQUE = .95, 2.05          # IRON y CROWN entran despacio y se tocan
T_POKER, DUR_P = 2.55, .75
T_ZOOM = 5.4                           # la cámara termina de acercarse
def mezcla(u): u = np.clip(u, 0, 1); return .55*u + .45*(3*u*u - 2*u**3)
def sale(u): u = np.clip(u, 0, 1); return 1 - (1 - u)**3
def rebote(t, A): return 0 if t <= 0 else A * np.exp(-9*t) * np.sin(26*t)

# --- cámara: acercamiento lento (1 -> ZOOM) con temblor de mano y un golpe al encajar -----------------------
rng = np.random.default_rng(7)
ondas = [(rng.uniform(.6, 3.2), rng.uniform(0, 2*np.pi)) for _ in range(12)]
def ruido(t, j):  # suma de senos, determinista, entre -1 y 1 aprox.
    return sum(np.sin(2*np.pi*fr*t + ph + j) for fr, ph in ondas[j*4:(j+1)*4]) / 2.2
def camara(t):  # lienzo -> fotograma
    u = np.clip(t / T_ZOOM, 0, 1)
    s = 1 + (ZOOM - 1) * (1 - (1 - u)**2.2)                    # cada vez más despacio: suspense
    temblor = 1 - .55*u                                     # tiembla un poco más al principio
    g = rebote(t - T_CHOQUE, 1.0)                           # sacudida del choque
    dx = 2.2*temblor*ruido(t, 0) + 5*g; dy = 1.8*temblor*ruido(t, 1) - 3*g
    a = np.radians(.16*temblor*ruido(t, 2) + .25*g)
    c, sn = s*np.cos(a), s*np.sin(a)
    # escala y giro alrededor del centro del logo (640, 352)
    T = np.array([[c, -sn, 640 - c*640 + sn*352 + dx], [sn, c, 352 - sn*640 - c*352 + dy], [0, 0, 1]])
    return T @ np.diag([1/K, 1/K, 1])

# fuera de pantalla al empezar a entrar (con el zoom de ese momento)
inv = np.linalg.inv(camara(T_ENTRA))
izq = (inv @ [0, 360, 1])[0]; der = (inv @ [1280, 360, 1])[0]
di0 = izq - (x0 + ib[2]*f) - 30*K
dc0 = der - (x0 + cb[0]*f) + 30*K
union_x = (ib[2] + cb[0]) / 2; union_y = (ib[1] + ib[3]) / 2
# POKER surge dentro del emblema, desde detrás de la línea dorada de abajo (y = 641 en el logo): se revela al subir
subida = (641 - pb[1]) * f
ventana = np.zeros(logo.shape[:2] + (4,), np.float32)
ventana[:, :, 3] = np.clip((641 - np.arange(logo.shape[0], dtype=np.float32)) / 4, 0, 1)[:, None]
ventana_poker = coloca(ventana)[..., 3:]

def palabras(t):
    out = []
    u = (t - T_ENTRA) / (T_CHOQUE - T_ENTRA)
    if u > 0:
        if u <= 1:
            out += con_sombra("iron", di0 * (1 - mezcla(u))) + con_sombra("crown", dc0 * (1 - mezcla(u)))
        else:
            r = rebote(t - T_CHOQUE, 9*K)
            pulso = 1 + .035*np.exp(-((t - T_CHOQUE - .07) / .09)**2)   # IRON CROWN se hincha un poco al encajar
            out += con_sombra("iron", -r, 0, pulso, union_x, union_y) + con_sombra("crown", r, 0, pulso, union_x, union_y)
    v = (t - T_POKER) / DUR_P
    if v > 0:
        e = sale(v) + .04*np.sin(np.pi*np.clip(v, 0, 1))
        out.append(coloca(capas["poker"], 0, subida * (1 - e)) * ventana_poker)
    return out

yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
px, py = x0 + union_x*f, y0 + union_y*f
halo = np.exp(-((xx - px)**2 + ((yy - py)*1.6)**2) / (2*(110*K)**2))[..., None] * np.array([.35, .75, 1.0], np.float32)
letras_a = (coloca(capas["iron"])[..., 3] + coloca(capas["crown"])[..., 3]).clip(0, 1)[..., None]
poker_a = coloca(capas["poker"])[..., 3][..., None]
oro = np.array([.55, .85, 1.0], np.float32)   # BGR

def barrido(t, t0, dur, x_a, x_b, a):
    s = (t - t0) / dur
    if not 0 < s < 1.2: return 0
    bx = x0 + (x_a + (x_b - x_a) * s) * f
    return a * np.exp(-((xx - bx + (yy - py)*.5) / (28*K))**2)[..., None]

def fotograma(i):
    t = i / FPS
    acc = 0
    for k in range(4):                      # desenfoque de movimiento: 4 submuestras en medio fotograma
        im = base.copy()
        for p in palabras(t + k / (4*FPS) * .5): im = sobre(im, p)
        acc = acc + im
    im = acc / 4
    g = np.exp(-((t - T_CHOQUE - .06) / .18)**2) * (t > T_CHOQUE - .05)
    if g > .003: im = im + halo * .45 * g
    im = im + letras_a * barrido(t, T_CHOQUE, .6, ib[0], cb[2], .45) * oro
    im = im + poker_a * barrido(t, T_POKER + DUR_P, .45, pb[0], pb[2], .35) * oro
    im = cv2.warpAffine(im.clip(0, 1), camara(t)[:2], (1280, 720), flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_REFLECT)
    # entrada desde la penumbra (0,6 s)
    im = im * min(1, .25 + .75 * (t / .6))
    return (im.clip(0, 1) * 255 + .5).astype(np.uint8)

if __name__ == "__main__":
    TRABAJO.mkdir(parents=True, exist_ok=True)
    solo = [int(x) for x in sys.argv[1:]]
    for i in solo or range(N): cv2.imwrite(str(TRABAJO / f"f{i:03d}.png"), fotograma(i))
    if not solo:
        SALIDA.mkdir(exist_ok=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS), "-i", str(TRABAJO / "f%03d.png"),
                        "-c:v", "libx264", "-profile:v", "high", "-preset", "slow", "-crf", "19", "-pix_fmt", "yuv420p",
                        "-movflags", "+faststart", "-an", str(SALIDA / "iron_crown_poker_intro.mp4")], check=True)
        cv2.imwrite(str(SALIDA / "iron_crown_poker_intro.webp"), cv2.imread(str(TRABAJO / f"f{N-1:03d}.png")), [cv2.IMWRITE_WEBP_QUALITY, 88])
        for ext in ("mp4", "webp"): shutil.copy(SALIDA / f"iron_crown_poker_intro.{ext}", APP)
