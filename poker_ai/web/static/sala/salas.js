// Salas Cash con arte propio: la mesa y el salón son la imagen de referencia del usuario (sala/cash/salas/*.webp,
// originales en herramientas/salas/referencias), tal cual; encima, solo fuego vivo en cada antorcha del dibujo.
// Solo cambia la fachada: asientos, cartas, bote y todo el juego siguen igual. Sin DOM, para probarlo con node.

const ARTE_W = 1920, ARTE_H = 1280;  // tamaño de las imágenes
// mesa: caja [x0, y0, x1, y1] de la mesa de madera en la imagen (lo que ocupa la .mesa del juego);
// muros: cuánto se agranda el salón alrededor de la mesa (el mismo número que en herramientas/salas/salas.py);
// fuegos: centro [x, y] de cada llama pintada en la imagen (medidos sobre ella).
const SALAS_ARTE = {
  "cash-1": {img: "/sala/cash/salas/leon-valiente.webp", mesa: [247, 209, 1673, 1087], muros: 1.4,
    fuegos: [[505, 38], [1431, 37], [164, 169], [1753, 174], [77, 373], [1846, 366], [56, 900], [1854, 893],
             [155, 1110], [1762, 1106], [499, 1254], [1430, 1252]]},
  // sin antorchas: solo velas apagadas y caídas en el suelo
  "cash-2": {img: "/sala/cash/salas/torre-real.webp", mesa: [272, 226, 1650, 1068], muros: 1.4, fuegos: []},
  // de aquí en adelante, piso uniforme y paredes de piedra construidas (salas.py --paredes): «muros: 1», y los fuegos
  // son las antorchas de esas paredes (los imprime salas.py --antorchas)
  "cash-3": {img: "/sala/cash/salas/dragon-esmeralda.webp", mesa: [176, 140, 1756, 1156], muros: 1,
    fuegos: [[-434, 203], [306, -322], [-434, 648], [966, -322], [-434, 1093], [1626, -322], [2366, 203], [306, 1618],
             [2366, 648], [966, 1618], [2366, 1093], [1626, 1618]]},
  "cash-4": {img: "/sala/cash/salas/torre-del-mago.webp", mesa: [160, 216, 1760, 1074], muros: 1,
    fuegos: [[-456, 268], [292, -190], [-456, 645], [960, -190], [-456, 1022], [1628, -190], [2376, 268], [292, 1480],
             [2376, 645], [960, 1480], [2376, 1022], [1628, 1480]]},
  "cash-5": {img: "/sala/cash/salas/salon-del-rey.webp", mesa: [124, 124, 1800, 1160], muros: 1,
    fuegos: [[-518, 186], [262, -350], [-518, 642], [962, -350], [-518, 1098], [1662, -350], [2442, 186], [262, 1634],
             [2442, 642], [962, 1634], [2442, 1098], [1662, 1634]]},
  "cash-6": {img: "/sala/cash/salas/castillo-fantasma.webp", mesa: [224, 206, 1700, 1096], muros: 1,
    fuegos: [[-350, 260], [346, -212], [-350, 651], [962, -212], [-350, 1042], [1578, -212], [2274, 260], [346, 1514],
             [2274, 651], [962, 1514], [2274, 1042], [1578, 1514]]},
};

function salaArte(catalogId) {
  return SALAS_ARTE[catalogId] || null;
}

// Variables CSS de la sala: proporción de la mesa, tamaño de la imagen respecto a la mesa y desfase del centro.
function estiloSala(s) {
  const [x0, y0, x1, y1] = s.mesa, w = x1 - x0, h = y1 - y0;
  const pc = v => `${+(v * 100).toFixed(3)}%`;
  return `--arte:url(${s.img});--muros:url(${s.img.replace(".webp", "-muros.webp")});--ar:${+(w / h).toFixed(4)};--aw:${pc(ARTE_W / w)};--ah:${pc(ARTE_H / h)};`
    + `--dx:${pc(((x0 + x1) / 2 - ARTE_W / 2) / ARTE_W)};--dy:${pc(((y0 + y1) / 2 - ARTE_H / 2) / ARTE_H)}`;
}

// El salón es la imagen agrandada «muros» veces alrededor de la mesa (herramientas/salas/salas.py): la mesa queda
// igual, el piso crece y los muros, con sus antorchas, quedan más lejos y más grandes.
function fuegosEnMuros(s) {
  const [x0, y0, x1, y1] = s.mesa, cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
  return s.fuegos.map(([x, y]) => [cx + (x - cx) * s.muros, cy + (y - cy) * s.muros]);
}

// Una llama animada sobre cada antorcha del dibujo, apuntando hacia fuera (lejos del centro de la mesa, como las pintadas).
function fuegosSalaHTML(s) {
  const [x0, y0, x1, y1] = s.mesa, cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
  return fuegosEnMuros(s).map(([x, y], i) => {
    const giro = Math.round(Math.atan2(x - cx, cy - y) * 180 / Math.PI);  // 0° = hacia arriba, horario
    return `<span class="fuego-sala" style="left:${+(x / ARTE_W * 100).toFixed(2)}%;top:${+(y / ARTE_H * 100).toFixed(2)}%;`
      + `--giro:${giro}deg;--s:${s.muros};--d:${-((i * 0.37) % 2.3).toFixed(2)}s"><span class="luz"></span><span class="llamas">`
      + `<i class="l1"></i><i class="l2"></i><i class="l3"></i><i class="chispa c1"></i><i class="chispa c2"></i><i class="chispa c3"></i></span></span>`;
  }).join("");
}

if (typeof module !== "undefined") module.exports = {SALAS_ARTE, salaArte, estiloSala, fuegosSalaHTML, fuegosEnMuros, ARTE_W, ARTE_H};
