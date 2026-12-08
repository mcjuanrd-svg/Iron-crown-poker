# Arte de las ventanas de entrada (buy-in) de las seis mesas de Cash, a partir de fuentes/ventanas-{1,2}.webp.
# Se borran los textos y el selector pintados; la página pone encima los reales (nombre, ciegas, selector, botones).
# El Dragón Esmeralda no venía en las referencias: sale del Castillo Fantasma teñido de verde con el dragón de su tarjeta.
# Sin botón Cancelar: el botón Entrar dibujado se guarda aparte y se pone en el centro, a la misma altura.
# Uso: python ventanas_cash.py [--revisar]   -> static/sala/cash/ventana-<mesa>.webp y static/sala/cash/ventanas.css
import sys
import numpy as np, cv2
from pathlib import Path
AQUI = Path(__file__).parent
APP = AQUI.parents[1] / "poker_ai" / "web" / "static" / "sala" / "cash"

# origen, recorte (x0, y0, x1, y1) y zonas en coordenadas del recorte:
# texto = se borra lo que contrasta; solido = se rellena entero. Las cajas de la página (titulo, info, ...) van aparte.
VENTANAS = {
    "cash-1": ("ventanas-1", (30, 19, 360, 524), dict(
        borrar=[("texto", 35, 140, 300, 180), ("texto", 140, 215, 300, 275), ("solido", 138, 272, 233, 308),
                ("solido", 228, 262, 313, 318), ("texto", 155, 320, 312, 378)],
        titulo=(38, 140, 298, 180), info=(145, 214, 312, 270), etiqueta=None, deslizador=(143, 276, 228, 306),
        caja=(232, 266, 310, 314), nota=(158, 322, 312, 380), cerrar=None)),
    "cash-2": ("ventanas-1", (375, 74, 713, 524), dict(
        borrar=[("texto", 50, 138, 290, 182), ("texto", 28, 195, 230, 221), ("solido", 20, 216, 237, 254),
                ("solido", 236, 207, 323, 260), ("texto", 28, 262, 292, 302)],
        titulo=(50, 136, 290, 182), info=(28, 186, 312, 218), etiqueta=None, deslizador=(26, 221, 232, 251),
        caja=(240, 212, 318, 256), nota=(28, 262, 300, 304), cerrar=None)),
    "cash-5": ("ventanas-2", (17, 43, 372, 572), dict(
        borrar=[("texto", 122, 42, 292, 108), ("texto", 120, 138, 322, 178), ("texto", 125, 282, 240, 324),
                ("solido", 26, 328, 205, 364), ("solido", 202, 322, 325, 372), ("texto", 135, 377, 324, 427)],
        titulo=(126, 44, 290, 106), info=(118, 138, 324, 178), etiqueta=(120, 282, 250, 324), deslizador=(30, 331, 200, 361),
        caja=(205, 326, 320, 368), nota=(138, 378, 324, 428), cerrar="auto")),
    "cash-4": ("ventanas-2", (372, 43, 727, 572), dict(
        borrar=[("texto", 130, 44, 266, 103), ("texto", 88, 138, 282, 178), ("texto", 140, 282, 254, 324),
                ("solido", 122, 328, 209, 364), ("solido", 206, 322, 327, 372), ("texto", 138, 378, 326, 427)],
        titulo=(130, 44, 266, 104), info=(84, 138, 290, 178), etiqueta=(136, 282, 262, 324), deslizador=(127, 331, 205, 361),
        caja=(210, 326, 322, 368), nota=(140, 378, 326, 428), cerrar="auto")),
    "cash-6": ("ventanas-2", (729, 41, 1076, 571), dict(
        borrar=[("texto", 122, 46, 266, 105), ("texto", 88, 140, 306, 180), ("texto", 125, 284, 239, 326),
                ("solido", 26, 328, 207, 364), ("solido", 202, 322, 325, 374), ("texto", 135, 378, 326, 430)],
        titulo=(122, 46, 266, 106), info=(84, 140, 310, 180), etiqueta=(120, 284, 248, 326), deslizador=(30, 331, 202, 361),
        caja=(205, 326, 320, 370), nota=(138, 380, 326, 430), cerrar="auto")),
}
VENTANAS["cash-3"] = ("dragon", VENTANAS["cash-6"][1], VENTANAS["cash-6"][2])


def borrar_texto(im, x0, y0, x1, y1, umbral=20, entorno_px=21, grosor=5):
    z = im[y0:y1, x0:x1, :3].astype(np.float32)
    lum = z @ np.float32([.114, .587, .299])
    entorno = cv2.medianBlur(lum.clip(0, 255).astype(np.uint8), entorno_px).astype(np.float32)
    letra = (np.abs(lum - entorno) > umbral).astype(np.uint8)
    letra = cv2.dilate(letra, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (grosor, grosor)))
    rellenar(im, x0, y0, x1, y1, letra)


def borrar_boton(im, x0, y0, x1, y1):
    """Texto de un botón: cada fila se rellena mezclando sus extremos, así se conserva el brillo de arriba abajo."""
    z = im[y0:y1, x0:x1, :3].astype(np.float32)
    izq, der = z[:, :4].mean(1), z[:, -4:].mean(1)
    t = np.linspace(0, 1, x1 - x0, dtype=np.float32)[None, :, None]
    fondo = izq[:, None] * (1 - t) + der[:, None] * t
    lum = z @ np.float32([.114, .587, .299]); lf = fondo @ np.float32([.114, .587, .299])
    letra = (np.abs(lum - lf) > 22).astype(np.uint8)
    letra = cv2.dilate(letra, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    a = cv2.GaussianBlur(letra.astype(np.float32), (0, 0), 1.2)[..., None]
    fondo = cv2.GaussianBlur(fondo, (0, 0), 1)
    im[y0:y1, x0:x1, :3] = (z * (1 - a) + fondo * a).clip(0, 255).astype(np.uint8)


def rellenar(im, x0, y0, x1, y1, mascara=None):
    """Rellena la máscara (o la zona entera) con lo que la rodea, alisado, sin costuras en el borde."""
    h, w = im.shape[:2]
    m = np.zeros((h, w), np.uint8)
    if mascara is None: m[y0:y1, x0:x1] = 1
    else: m[y0:y1, x0:x1] = mascara
    color = np.ascontiguousarray(im[..., :3])
    hecho = cv2.inpaint(color, m * 255, 9, cv2.INPAINT_TELEA)
    suave = cv2.GaussianBlur(hecho, (0, 0), 3)
    a = cv2.GaussianBlur(m.astype(np.float32), (0, 0), 1.2)[..., None]
    im[..., :3] = (color * (1 - a) + suave * a).clip(0, 255).astype(np.uint8)


def boton(im, color):
    """Caja del botón Cancelar (rojo) o Entrar (verde), buscando su relleno en el cuarto de abajo."""
    h = im.shape[0]
    hsv = cv2.cvtColor(np.ascontiguousarray(im[..., :3]), cv2.COLOR_BGR2HSV)
    zona = np.zeros(im.shape[:2], bool); zona[int(h * .78):] = True
    if color == "rojo": m = ((hsv[..., 0] < 8) | (hsv[..., 0] > 170)) & (hsv[..., 1] > 110) & (hsv[..., 2] > 70)
    else: m = (hsv[..., 0] > 45) & (hsv[..., 0] < 80) & (hsv[..., 1] > 140) & (hsv[..., 2] > 90)
    m = (m & zona).astype(np.uint8)
    n, l, st, _ = cv2.connectedComponentsWithStats(m)
    i = 1 + np.argmax(st[1:, 4])
    x, y, w, hh = st[i, :4]
    return (x - 9, y - 6, x + w + 9, y + hh + 6)  # con el marco dorado


def silueta_boton(z):
    """Deja solo el botón (cuerpo verde y marco dorado, forma de hexágono alargado): el resto, transparente."""
    h, w = z.shape[:2]
    hsv = cv2.cvtColor(np.ascontiguousarray(z[..., :3]), cv2.COLOR_BGR2HSV).astype(int)
    verde = (hsv[..., 0] > 40) & (hsv[..., 0] < 85) & (hsv[..., 1] > 90) & (hsv[..., 2] > 50)
    oro = (hsv[..., 0] >= 8) & (hsv[..., 0] <= 35) & (hsv[..., 1] > 70) & (hsv[..., 2] > 90)
    forma = np.zeros((h, w), np.uint8)  # hexágono que envuelve el botón: así no entran fichas ni cartas de alrededor
    p = int(h * .55)
    cv2.fillPoly(forma, [np.array([[0, h // 2], [p, 0], [w - 1 - p, 0], [w - 1, h // 2], [w - 1 - p, h - 1], [p, h - 1]], np.int32)], 1)
    m = ((verde | oro) & (forma > 0)).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
    relleno = m.copy(); borde = np.zeros((h + 2, w + 2), np.uint8)
    for x, y in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):  # rellena los huecos de dentro: fuera es lo que toca las esquinas
        if relleno[y, x] == 0: cv2.floodFill(relleno, borde, (x, y), 2)
    m = (relleno != 2).astype(np.float32)
    a = cv2.GaussianBlur(m, (0, 0), .8)
    if z.shape[2] == 4: a = a * (z[..., 3] / 255)
    z = z if z.shape[2] == 4 else cv2.cvtColor(z, cv2.COLOR_BGR2BGRA)
    z[..., 3] = (a * 255).astype(np.uint8)
    return z


def tapar_botones(im, *cajas):
    """Borra los botones dibujados: la franja que tienen encima se refleja hacia abajo (sigue la textura del fondo)
    y se funde con bordes suaves."""
    h, w = im.shape[:2]
    y0 = min(c[1] for c in cajas) - 14; y1 = max(c[3] for c in cajas) + 2
    x0 = max(min(c[0] for c in cajas) - 10, 0); x1 = min(max(c[2] for c in cajas) + 10, w)
    alto = y1 - y0
    espejo = im[y0 - alto:y0, x0:x1, :3][::-1].astype(np.float32)
    espejo = cv2.GaussianBlur(espejo, (0, 0), 1.2) * .92        # algo más oscuro y suave: suelo, no copia
    m = np.zeros((h, w), np.float32); m[y0:y1, x0:x1] = 1
    m = cv2.GaussianBlur(m, (0, 0), 2.5)[y0:y1, x0:x1, None]
    zona = im[y0:y1, x0:x1, :3].astype(np.float32)
    im[y0:y1, x0:x1, :3] = (zona * (1 - m) + espejo * m).clip(0, 255).astype(np.uint8)


def cerrar_auto(im):
    hsv = cv2.cvtColor(np.ascontiguousarray(im[..., :3]), cv2.COLOR_BGR2HSV)
    w = im.shape[1]
    m = ((hsv[..., 0] < 8) | (hsv[..., 0] > 170)) & (hsv[..., 1] > 120) & (hsv[..., 2] > 70)
    m[:, :int(w * .75)] = False; m[110:] = False
    n, l, st, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8))
    i = 1 + np.argmax(st[1:, 4]); x, y, ww, hh = st[i, :4]
    return (x - 4, y - 4, x + ww + 4, y + hh + 4)


def dragon(castillo):
    """El Castillo teñido de esmeralda y con el dragón de su tarjeta dentro del escudo."""
    im = castillo.copy()
    hsv = cv2.cvtColor(np.ascontiguousarray(im[..., :3]), cv2.COLOR_BGR2HSV).astype(np.int16)
    azul = (hsv[..., 0] >= 75) & (hsv[..., 0] <= 112) & (hsv[..., 1] > 35)
    hsv[..., 0] = np.where(azul, hsv[..., 0] - 30, hsv[..., 0])
    hsv[..., 1] = np.where(azul, hsv[..., 1] * .82, hsv[..., 1])  # esmeralda, sin saturar
    im[..., :3] = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR)
    ref = cv2.imread(str(AQUI / "fuentes" / "referencia.webp"))
    cabeza = ref[262:412, 1138:1278]                      # cabeza y cuello del dragón de la tarjeta
    x0, y0, x1, y1 = 24, 24, 104, 126                     # interior del escudo
    cabeza = cv2.resize(cabeza, (x1 - x0, y1 - y0), interpolation=cv2.INTER_AREA)
    m = np.zeros((y1 - y0, x1 - x0), np.float32)          # silueta de escudo: arriba recto, abajo en punta
    pts = np.array([[2, 2], [x1 - x0 - 3, 2], [x1 - x0 - 3, 62], [(x1 - x0) // 2, y1 - y0 - 2], [2, 62]], np.int32)
    cv2.fillPoly(m, [pts], 1.)
    m = cv2.GaussianBlur(m, (0, 0), 2)[..., None]
    zona = im[y0:y1, x0:x1, :3].astype(np.float32)
    im[y0:y1, x0:x1, :3] = (zona * (1 - m) + cabeza * m).astype(np.uint8)
    return im


def main():
    fuentes = {n: cv2.imread(str(AQUI / "fuentes" / f"{n}.webp"), cv2.IMREAD_UNCHANGED) for n in ("ventanas-1", "ventanas-2")}
    css = ["/* generado por herramientas/cash/ventanas_cash.py: cajas de cada ventana en % de su arte */"]
    APP.mkdir(exist_ok=True)
    for mesa, (origen, (x0, y0, x1, y1), z) in VENTANAS.items():
        base = VENTANAS["cash-6"] if origen == "dragon" else None
        src = fuentes["ventanas-2" if base else origen]
        im = src[y0:y1, x0:x1].copy()
        if base: im = dragon(im)
        h, w = im.shape[:2]
        cancelar, verde = boton(im, "rojo"), boton(im, "verde")
        cajas = {"cancelar": cancelar, "entrar": (verde[0], cancelar[1], verde[2], cancelar[3])}  # misma altura que Cancelar
        if z["cerrar"] == "auto": cajas["cerrar"] = cerrar_auto(im)
        else: cajas["cerrar"] = (w - 52, 26, w - 14, 64)  # sin ✕ pintada: la página dibuja una en esta esquina
        for tipo, *r in z["borrar"]:
            (borrar_texto if tipo == "texto" else rellenar)(im, *r)
        for nombre in ("cancelar", "entrar"):  # solo el texto del botón: el botón dibujado se queda
            bx0, by0, bx1, by1 = cajas[nombre]; mx, my = (bx1 - bx0) // 9, (by1 - by0) // 6
            borrar_boton(im, bx0 + mx, by0 + my, bx1 - mx, by1 - my)
        # Sin Cancelar (se cierra con la ✕ o Esc): se guarda el botón Entrar dibujado, se borran los dos del arte
        # y Entrar vuelve en el centro, a la misma altura
        ex0, ey0, ex1, ey1 = cajas["entrar"]
        boton_entrar = silueta_boton(im[ey0:ey1, ex0:ex1].copy())
        tapar_botones(im, cajas["cancelar"], cajas["entrar"])
        cx0 = (w - (ex1 - ex0)) // 2
        cajas["entrar"] = (cx0, ey0, cx0 + ex1 - ex0, ey1)
        for k in ("titulo", "info", "etiqueta", "deslizador", "caja", "nota"):
            if z[k]: cajas[k] = z[k]
        if "--revisar" in sys.argv:
            v = im.copy()
            for k, (a, b, c, d) in cajas.items(): cv2.rectangle(v, (a, b), (c, d), (0, 255, 255, 255), 1)
            fondo = np.full((h, w, 3), 255, np.float32); al = v[..., 3:] / 255
            cv2.imwrite(str(AQUI / f"revisar_{mesa}.png"), cv2.resize((v[..., :3] * al + fondo * (1 - al)).astype(np.uint8), None, fx=2, fy=2))
            continue
        cv2.imwrite(str(APP / f"ventana-{mesa}.webp"), im, [cv2.IMWRITE_WEBP_QUALITY, 92])
        cv2.imwrite(str(APP / f"entrar-{mesa}.webp"), boton_entrar, [cv2.IMWRITE_WEBP_QUALITY, 92])
        reglas = [f"--ar: {w} / {h};", f"background-image: url(ventana-{mesa}.webp);"]
        for k, (a, b, c, d) in cajas.items():
            reglas.append(f"--{k}-x: {a / w * 100:.2f}%; --{k}-y: {b / h * 100:.2f}%; --{k}-w: {(c - a) / w * 100:.2f}%; --{k}-h: {(d - b) / h * 100:.2f}%;")
        css.append(f'#dlg-entrar[data-mesa="{mesa}"] {{ ' + " ".join(reglas) + " }")
        css.append(f'#dlg-entrar[data-mesa="{mesa}"] .v-entrar {{ background-image: url(entrar-{mesa}.webp); background-size: 100% 100%; }}')
        for k in (("cerrar",) if z["cerrar"] == "auto" else ()):  # la ✕ muestra su trozo del arte
            a, b, c, d = cajas[k]; bw, bh = (c - a) / w, (d - b) / h
            css.append(f'#dlg-entrar[data-mesa="{mesa}"] .v-{k} {{ background-image: url(ventana-{mesa}.webp); '
                       f'background-size: {100 / bw:.2f}% {100 / bh:.2f}%; background-position: {a / w / (1 - bw) * 100:.2f}% {b / h / (1 - bh) * 100:.2f}%; }}')
    if "--revisar" not in sys.argv:
        (APP / "ventanas.css").write_text("\n".join(css) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
