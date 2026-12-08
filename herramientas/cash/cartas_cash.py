# Arte de la ventana de Cash a partir de la imagen de referencia (fuentes/referencia.webp, 1672x941):
# se borran los textos pintados (nombres, ciegas, candados, "ENTRAR") para que la página escriba encima los datos reales,
# y se sacan el fondo y cada tarjeta por separado. Uso: python cartas_cash.py [--revisar]
import sys
import numpy as np, cv2
from pathlib import Path
AQUI = Path(__file__).parent
APP = AQUI.parents[1] / "poker_ai" / "web" / "static" / "sala" / "cash"

# caja de cada tarjeta (x0, y0, x1, y1) y zonas con texto a borrar: (x0, y0, x1, y1, umbral de brillo sobre el entorno)
CARTAS = {
    "cash-1": ((28, 238, 572, 552), [(205, 290, 500, 336, 22), (195, 345, 470, 402, 18), (85, 405, 470, 472, 18), (235, 488, 378, 532, 18)]),
    "cash-2": ((572, 238, 1108, 552), [(745, 296, 940, 340, 22), (725, 348, 990, 404, 18), (660, 412, 960, 478, 18), (765, 490, 912, 536, 18)]),
    "cash-3": ((1108, 238, 1662, 552), [(1272, 296, 1540, 340, 22), (1275, 348, 1535, 404, 18), (1180, 412, 1530, 474, 18), (1308, 490, 1452, 536, 18)]),
    "cash-4": ((20, 552, 572, 872), [(212, 598, 428, 645, 22), (185, 648, 455, 708, 18), (100, 716, 430, 784, 18), (235, 802, 378, 848, 18)]),
    "cash-5": ((572, 552, 1108, 872), [(742, 598, 975, 648, 22), (725, 648, 990, 708, 18), (640, 716, 980, 784, 18), (765, 802, 912, 848, 18)]),
    "cash-6": ((1108, 552, 1662, 872), [(1278, 598, 1548, 648, 22), (1272, 648, 1545, 708, 18), (1190, 716, 1535, 784, 18), (1312, 802, 1455, 848, 18)]),
}


def borra(im, x0, y0, x1, y1, umbral):
    """Quita lo que se separa de su entorno (letras, candados, iconos)
    y lo rellena con el fondo alisado en horizontal."""
    z = im[y0:y1, x0:x1].astype(np.float32)
    lum = z @ np.float32([.114, .587, .299])
    entorno = cv2.medianBlur(lum.clip(0, 255).astype(np.uint8), 31).astype(np.float32)
    letra = (np.abs(lum - entorno) > umbral).astype(np.uint8)  # la letra y su contorno oscuro
    letra = cv2.dilate(letra, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11)))
    m = (1 - letra).astype(np.float32)[..., None]
    k = dict(sigmaX=22, sigmaY=3)
    fondo = cv2.GaussianBlur(z * m, (0, 0), **k) / np.maximum(cv2.GaussianBlur(m, (0, 0), **k)[..., None], 1e-3)
    for _ in range(3):  # huecos anchos: se repite con el fondo ya rellenado
        fondo = np.where(m > .5, z, fondo)
        fondo = cv2.GaussianBlur(fondo, (0, 0), **k)
    a = cv2.GaussianBlur(letra.astype(np.float32), (0, 0), 1.5)[..., None].clip(0, 1)
    yy, xx = np.mgrid[0:y1 - y0, 0:x1 - x0]
    borde = np.minimum.reduce([xx, yy, x1 - x0 - 1 - xx, y1 - y0 - 1 - yy])
    a *= np.clip(borde / 4, 0, 1)[..., None]  # sin costuras en el borde de la zona
    im[y0:y1, x0:x1] = (z * (1 - a) + fondo * a).clip(0, 255).astype(np.uint8)


def main():
    im = cv2.imread(str(AQUI / "fuentes" / "referencia.webp"))
    for caja, zonas in CARTAS.values():
        for z in zonas: borra(im, *z)
    if "--revisar" in sys.argv:
        cv2.imwrite(str(AQUI / "trabajo_limpia.png"), im); return
    APP.mkdir(exist_ok=True)
    cv2.imwrite(str(APP / "fondo.webp"), im, [cv2.IMWRITE_WEBP_QUALITY, 86])
    for nombre, ((x0, y0, x1, y1), _) in CARTAS.items():
        h, w = y1 - y0, x1 - x0  # bordes que se funden: al crecer con el ratón la tarjeta no deja ver un rectángulo
        a = np.zeros((h, w), np.float32); cv2.rectangle(a, (10, 10), (w - 11, h - 11), 1., -1)
        a = cv2.GaussianBlur(a, (0, 0), 6)
        cv2.imwrite(str(APP / f"{nombre}.webp"), np.dstack([im[y0:y1, x0:x1], (a * 255).astype(np.uint8)]), [cv2.IMWRITE_WEBP_QUALITY, 88])


if __name__ == "__main__":
    main()
