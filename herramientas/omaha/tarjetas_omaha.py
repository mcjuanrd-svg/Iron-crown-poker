# Sala Omaha: fondo y tarjetas de las seis mesas a partir del arte definitivo (fuentes/*.jpg, sin modificar).
# Las tarjetas solo pierden el negro de FUERA del marco (el halo se conserva, el interior queda opaco) y se recortan
# a su contenido; el arte no se toca. Todas van en la misma caja que las tarjetas de Cash (544×314) con «contain».
# El botón ENTRAR es el de cada imagen: se localiza y la página pone encima la zona de clic, con su mismo recorte.
# Uso: python tarjetas_omaha.py   -> static/sala/omaha/{fondo,omaha-N}.webp y static/sala/omaha/tarjetas.css
import numpy as np, cv2
from pathlib import Path
AQUI = Path(__file__).parent
APP = AQUI.parents[1] / "poker_ai" / "web" / "static" / "sala" / "omaha"
CAJA = 544 / 314        # proporción de la caja de las tarjetas de Cash
BOTON = (30, 13)        # zona de clic: % del ancho y del alto de la caja
BRILLO = {"omaha-1": "#ff6a2a", "omaha-2": "#4aa8ff", "omaha-3": "#4fe3ff",  # paleta de las tarjetas de Cash
          "omaha-4": "#c46bff", "omaha-5": "#ffc23d", "omaha-6": "#4dff6a"}


def recortar(bgr, fondo=0):
    """RGBA sin el fondo oscuro exterior (negro, o el gris `fondo`) y recortada al contenido."""
    bgr = bgr.astype(np.float32)
    h, w, _ = bgr.shape
    m = np.clip(bgr.max(axis=2) - fondo, 0, None)
    solido = cv2.morphologyEx((m >= 45).astype(np.uint8) * 255, cv2.MORPH_CLOSE,
                              cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (25, 25)))
    cv2.floodFill(solido, np.zeros((h + 2, w + 2), np.uint8), (0, 0), 128)  # lo unido a la esquina es el exterior
    dentro = cv2.erode((solido != 128).astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    a = np.clip((m - 12) / 48, 0, 1)
    a[dentro] = 1
    fuera = ~dentro & (a > 0)
    bgr[fuera] = np.clip(bgr[fuera] / a[fuera][:, None], 0, 255)  # el halo sin el negro de debajo
    ys = np.where((a > 0.06).sum(1) > 6)[0]; xs = np.where((a > 0.06).sum(0) > 6)[0]
    return np.dstack([bgr, a * 255]).astype(np.uint8)[ys[0]:ys[-1] + 1, xs[0]:xs[-1] + 1]


def centro_boton(im):
    """Centro (% de la imagen) del botón ENTRAR: la mancha saturada y brillante más grande abajo en el centro."""
    h, w = im.shape[:2]
    hsv = cv2.cvtColor(im[:, :, :3], cv2.COLOR_BGR2HSV)
    zona = (hsv[:, :, 1] > 90) & (hsv[:, :, 2] > 120) & (im[:, :, 3] > 200)
    zona[: int(h * .72)] = False; zona[:, : int(w * .3)] = False; zona[:, int(w * .7):] = False
    zona = cv2.morphologyEx(zona.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    _, _, st, _ = cv2.connectedComponentsWithStats(zona)
    x, y, bw, bh = st[1 + np.argmax(st[1:, cv2.CC_STAT_AREA]), :4]
    return (x + bw / 2) / w * 100, (y + bh / 2) / h * 100


def main():
    APP.mkdir(exist_ok=True)
    cv2.imwrite(str(APP / "fondo.webp"), cv2.imread(str(AQUI / "fuentes" / "fondo.jpg")), [cv2.IMWRITE_WEBP_QUALITY, 90])
    css = ["/* Generado por herramientas/omaha/tarjetas_omaha.py: no editar a mano. */"]
    for mesa in BRILLO:
        im = recortar(cv2.imread(str(AQUI / "fuentes" / f"{mesa}.jpg")))
        cv2.imwrite(str(APP / f"{mesa}.webp"), im, [cv2.IMWRITE_WEBP_QUALITY, 92])
        h, w = im.shape[:2]
        ar = w / h
        fw, fh = (1, CAJA / ar) if ar >= CAJA else (ar / CAJA, 1)  # tamaño de la imagen dentro de la caja
        bx, by = centro_boton(im)
        cx, cy = 50 + (bx - 50) * fw, 50 + (by - 50) * fh           # centro del botón en % de la caja
        # la zona de clic lleva de fondo la misma imagen, alineada píxel a píxel con la tarjeta
        size = f"{fw / BOTON[0] * 1e4:.2f}% {fh / BOTON[1] * 1e4:.2f}%"
        px = (cx - BOTON[0] / 2 - (100 - fw * 100) / 2) / (fw * 100 - BOTON[0]) * 100
        py = (cy - BOTON[1] / 2 - (100 - fh * 100) / 2) / (fh * 100 - BOTON[1]) * 100
        css.append(f'.carta-omaha[data-mesa="{mesa}"] {{ --img: url(/sala/omaha/{mesa}.webp); --brillo: {BRILLO[mesa]}; '
                   f'--bx: {cx:.2f}%; --by: {cy:.2f}%; --bs: {size}; --bp: {px:.2f}% {py:.2f}%; }}')
        print(mesa, (w, h), f"proporción {ar:.3f}", f"ENTRAR {bx:.1f}% {by:.1f}%")
    (APP / "tarjetas.css").write_text("\n".join(css) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
