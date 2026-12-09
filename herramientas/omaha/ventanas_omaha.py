# Ventanas de entrada (buy-in) de las seis mesas de Omaha, a partir del arte definitivo (fuentes/ventana-N.*).
# Igual que en Cash (herramientas/cash/ventanas_cash.py): se borran los textos y el selector pintados y la página
# pone encima los reales (ciegas, barra, cifra, saldo, botón). El nombre y la placa «OMAHA N CARTAS» son los del arte.
# Las seis van a la misma caja (CAJA) para medir lo mismo, y el botón Entrar de cada una se recorta, se le quita
# la palabra y se deja a la misma medida (BOTON) y altura en todas; la palabra la pone la página (traducible).
# Uso: python ventanas_omaha.py [carpeta]   -> static/sala/omaha/ventana-omaha-N.webp, entrar-omaha-N.webp, ventanas.css
import sys, glob
import numpy as np, cv2
from pathlib import Path
AQUI = Path(__file__).parent
sys.path.insert(0, str(AQUI)); sys.path.insert(0, str(AQUI.parent / "cash"))
from tarjetas_omaha import recortar
from ventanas_cash import borrar_texto, borrar_boton, rellenar
APP = AQUI.parents[1] / "poker_ai" / "web" / "static" / "sala" / "omaha"

ALTO = 700                 # todas se miden a esta altura
CAJA = (392, 700)          # caja común (proporción 0,56, la media de las seis)
BOTON = (.60, 4.0, .925)   # Entrar: ancho (fracción de la caja), proporción ancho/alto y centro vertical

# Zonas (x0, y0, x1, y1) en cada arte a ALTO px de alto, antes de llevarlo a la caja:
# info = ciegas y bots; etiqueta = «Fichas con las que te sientas»; deslizador y caja = selector; nota = saldo.
VENTANAS = {
    "omaha-1": dict(info=(55, 218, 330, 242), etiqueta=(85, 342, 300, 364), deslizador=(40, 366, 238, 397),
                    caja=(238, 364, 338, 398), nota=(50, 402, 335, 438), boton=(118, 620, 262, 670), niebla="#ff6a2a"),
    "omaha-2": dict(info=(45, 243, 305, 288), etiqueta=(55, 303, 270, 327), deslizador=(35, 333, 198, 362),
                    caja=(200, 328, 298, 368), nota=(40, 366, 305, 402), boton=(40, 620, 295, 675), niebla="#e8b04a",
                    titulo_sobra=(60, 168, 282, 208)),  # el arte repite «KEEP» en una segunda línea
    "omaha-3": dict(info=(55, 236, 325, 260), etiqueta=(40, 278, 230, 300), deslizador=(40, 300, 220, 332),
                    caja=(222, 298, 348, 342), nota=(50, 340, 338, 382), boton=(40, 612, 345, 685), niebla="#3fd8ff",
                    boton_entero=True),
    "omaha-4": dict(info=(55, 212, 400, 240), etiqueta=(30, 262, 232, 284), deslizador=(30, 288, 268, 322),
                    caja=(268, 276, 412, 332), nota=(30, 330, 228, 390), boton=(115, 622, 335, 692), niebla="#a663ff"),
    "omaha-5": dict(info=(55, 212, 405, 240), etiqueta=(30, 260, 238, 284), deslizador=(30, 288, 270, 322),
                    caja=(270, 276, 416, 334), nota=(30, 332, 228, 392), boton=(90, 598, 365, 682), niebla="#b26bff"),
    "omaha-6": dict(info=(45, 180, 295, 200), etiqueta=(40, 310, 200, 332), deslizador=(40, 333, 195, 364),
                    caja=(192, 328, 298, 370), nota=(40, 366, 300, 400), boton=(45, 612, 295, 678), niebla="#2fd98a"),
}
TEXTOS = ("info", "etiqueta", "nota")


def cargar(n):
    im = cv2.imread(glob.glob(str(AQUI / "fuentes" / f"ventana-{n}.*"))[0], cv2.IMREAD_UNCHANGED)
    if im.shape[2] == 4: im = (im[..., :3] * (im[..., 3:] / 255.0)).astype(np.uint8)  # fondo transparente -> negro
    r = recortar(im, fondo=40 if n == 6 else 0)  # la de High Stakes Hall viene sobre gris
    h, w = r.shape[:2]
    return cv2.resize(r, (round(w * ALTO / h), ALTO), interpolation=cv2.INTER_AREA)


def borrar_letras(im, x0, y0, x1, y1):
    """Letras grandes y claras (un rótulo): se rellenan con lo que las rodea."""
    lum = im[y0:y1, x0:x1, :3].astype(np.float32) @ np.float32([.114, .587, .299])
    m = cv2.dilate((lum > 110).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
    rellenar(im, x0, y0, x1, y1, m)


def silueta_exacta(b):
    """Solo el botón: el cuerpo verde (su envolvente, sin huecos) más el borde dorado que lo rodea.
    Lo de fuera (fondo, marco de la ventana, adornos sueltos) queda transparente y se recorta."""
    hsv = cv2.cvtColor(np.ascontiguousarray(b[..., :3]), cv2.COLOR_BGR2HSV).astype(int)
    verde = ((hsv[..., 0] > 38) & (hsv[..., 0] < 92) & (hsv[..., 1] > 80) & (hsv[..., 2] > 45)).astype(np.uint8)
    verde = cv2.morphologyEx(verde, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    _, etiquetas, st, _ = cv2.connectedComponentsWithStats(verde)
    cuerpo = (etiquetas == 1 + np.argmax(st[1:, cv2.CC_STAT_AREA])).astype(np.uint8)
    # hexágono alargado del cuerpo: puntas a media altura y lados de arriba y abajo rectos
    xs, ys = np.nonzero(cuerpo.T)
    izq, der, arr, aba = xs.min(), xs.max(), ys.min(), ys.max()
    cy = (arr + aba) / 2; borde = max(3, round((aba - arr) * .14))   # grosor del marco dorado
    # dónde empiezan los lados rectos: se sigue la pendiente de las puntas en las filas a un cuarto del alto
    filas = [np.nonzero(cuerpo[round(y)])[0] for y in (arr + (aba - arr) * .25, aba - (aba - arr) * .25)]
    k = (cy - arr) / ((aba - arr) * .25)
    rx0 = izq + (np.mean([f.min() for f in filas]) - izq) * k
    rx1 = der - (der - np.mean([f.max() for f in filas])) * k
    hexagono = np.array([[izq - borde * 1.4, cy], [rx0 - borde * .4, arr - borde], [rx1 + borde * .4, arr - borde],
                         [der + borde * 1.4, cy], [rx1 + borde * .4, aba + borde], [rx0 - borde * .4, aba + borde]])
    m = np.zeros(b.shape[:2], np.uint8); cv2.fillPoly(m, [np.round(hexagono).astype(np.int32)], 1)
    a = cv2.GaussianBlur(m.astype(np.float32), (0, 0), .7)
    b = b.copy(); b[..., 3] = (a * 255).astype(np.uint8)
    x, y, w, h = cv2.boundingRect(m)
    return b[y:y + h, x:x + w], (x, y, w, h)


def igualar_boton(b, ancho, alto):
    """Botón a ancho×alto sin deformar las puntas: solo se estira (o encoge) el tramo central."""
    h, w = b.shape[:2]
    b = cv2.resize(b, (round(w * alto / h), alto), interpolation=cv2.INTER_AREA)
    w = b.shape[1]; punta = round(alto * .9)  # las puntas del hexágono no se estiran
    centro = cv2.resize(b[:, punta:w - punta], (max(ancho - 2 * punta, 1), alto), interpolation=cv2.INTER_AREA)
    return np.hstack([b[:, :punta], centro, b[:, w - punta:]])


def main():
    destino = Path(sys.argv[1]) if len(sys.argv) > 1 else APP
    destino.mkdir(exist_ok=True)
    W, H = CAJA
    bw = round(W * BOTON[0]); bh = round(bw / BOTON[1])
    entrar = ((W - bw) // 2, round(H * BOTON[2] - bh / 2), (W + bw) // 2, round(H * BOTON[2] + bh / 2))
    css = ["/* Generado por herramientas/omaha/ventanas_omaha.py: no editar a mano. */"]
    for mesa, z in VENTANAS.items():
        im = cargar(int(mesa[-1]))
        fx = W / im.shape[1]
        im = cv2.resize(im, (W, H), interpolation=cv2.INTER_AREA)  # a la caja común
        cajas = {k: (round(v[0] * fx), v[1], round(v[2] * fx), v[3]) for k, v in z.items() if isinstance(v, tuple)}
        for k in TEXTOS: borrar_texto(im, *cajas[k])
        for k in ("deslizador", "caja"):  # algo más grande: que no queden restos de la bola ni del marco
            x0, y0, x1, y1 = cajas[k]; rellenar(im, max(x0 - 6, 0), y0 - 6, min(x1 + 6, W), y1 + 6)
        if "titulo_sobra" in cajas: borrar_letras(im, *cajas.pop("titulo_sobra"))
        x0, y0, x1, y1 = cajas.pop("boton")
        P = 12  # margen para que quepan las puntas y el marco
        x0, y0, x1, y1 = max(x0 - P, 0), y0 - P, min(x1 + P, W), min(y1 + P, H)
        b = im[y0:y1, x0:x1].copy()
        mx, my = (x1 - x0) // 6, (y1 - y0) // 4
        borrar_boton(b, mx, my, b.shape[1] - mx, b.shape[0] - my)  # sin la palabra: la pone la página
        b, (sx, sy, sw, sh) = silueta_exacta(b)
        # el botón original se borra (se rellena con lo de alrededor) y encima va el nuevo
        viejo = np.zeros((H, W), np.uint8); viejo[y0 + sy:y0 + sy + sh, x0 + sx:x0 + sx + sw] = b[..., 3] > 60
        if z.get("boton_entero"): viejo[y0 + P:y1 - P, x0 + P:x1 - P] = 1  # sus alas doradas quedan fuera de la silueta
        rellenar(im, 0, 0, W, H, cv2.dilate(viejo, np.ones((9, 9), np.uint8)))
        b = igualar_boton(b, bw, bh)
        cajas["entrar"] = cajas["cancelar"] = entrar  # cancelar: la página no lo muestra, pero sitúa el aviso de error
        cajas["cerrar"] = (W - 50, 14, W - 18, 46)  # sin ✕ en el arte: la página la dibuja en esta esquina
        cv2.imwrite(str(destino / f"ventana-{mesa}.webp"), im, [cv2.IMWRITE_WEBP_QUALITY, 92])
        cv2.imwrite(str(destino / f"entrar-{mesa}.webp"), b, [cv2.IMWRITE_WEBP_QUALITY, 92])
        reglas = [f"--ar: {W} / {H};", f"--arte: url(/sala/omaha/ventana-{mesa}.webp);", f"--niebla: {z['niebla']};"]
        for k, (a, b_, c, d) in cajas.items():
            reglas.append(f"--{k}-x: {a / W * 100:.2f}%; --{k}-y: {b_ / H * 100:.2f}%; --{k}-w: {(c - a) / W * 100:.2f}%; --{k}-h: {(d - b_) / H * 100:.2f}%;")
        css.append(f'#dlg-entrar[data-mesa="{mesa}"] {{ ' + " ".join(reglas) + " }")
        css.append(f'#dlg-entrar[data-mesa="{mesa}"] .v-entrar {{ background-image: url(entrar-{mesa}.webp); background-size: 100% 100%; }}')
    (destino / "ventanas.css").write_text("\n".join(css) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
