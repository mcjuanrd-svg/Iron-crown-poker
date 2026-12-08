// Fichas que entran al bote y salen hacia quien gana. Sin DOM, para probarlo con node (tests/ui).
// Solo decide qué se mueve y cuánto, a partir del estado real del servidor: nunca calcula botes ni saldos.

const FICHAS_MAX = 20;  // el montón del bote nunca pasa de 4 pilas de 5: crece poco y no tapa nada
const FICHAS_PILA = 5;

// Fichas que se ven en el bote: crecen despacio con el bote (en ciegas pequeñas) y con tope.
// Al empezar la mano, SB + BB = 3 ciegas pequeñas: 3 fichas.
function fichasBote(bote, sb) {
  if (!(bote > 0)) return 0;
  return Math.min(FICHAS_MAX, Math.max(1, Math.round(1.5 * Math.log2(1 + bote / Math.max(sb, 1)))));
}

// Alturas de las pilas, de izquierda a derecha.
function pilasBote(n) {
  const pilas = [];
  for (let i = 0; i < n; i += FICHAS_PILA) pilas.push(Math.min(FICHAS_PILA, n - i));
  return pilas;
}

// Fichas puestas desde el último repintado de esta mano (ciegas, igualadas, apuestas, subidas, all-in), en orden.
// Al llegar a una mesa ya empezada no se anima lo anterior: solo lo que pasa mientras miras.
function apuestasNuevas(t, memoria) {
  const mano = `${t.table_id}:${t.hand_number}`;
  const hist = t.history || [];
  if (memoria.mano !== mano) {
    const mirabas = memoria.mano != null;
    Object.assign(memoria, {mano, vistos: mirabas ? 0 : hist.length});
  }
  const nuevas = hist.slice(memoria.vistos).filter(h => h.chips > 0).map(h => ({seat: h.seat, chips: h.chips}));
  memoria.vistos = Math.max(memoria.vistos, hist.length);
  return nuevas;
}

// Parte del bote que cobra cada asiento (bote principal, botes laterales y bote dividido ya sumados por el servidor).
function pagosMano(t) {
  return (t.result?.winners || []).filter(w => w.amount > 0).map(w => ({seat: w.seat, chips: w.amount}));
}

if (typeof module !== "undefined") module.exports = {FICHAS_MAX, FICHAS_PILA, fichasBote, pilasBote, apuestasNuevas, pagosMano};
