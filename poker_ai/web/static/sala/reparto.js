// Reparto visible y resultado de la mano. Sin DOM, para probarlo con node (tests/ui).
// Todo sale del estado real que manda el servidor: aquí solo se decide el orden y el momento de cada carta,
// nunca qué carta es. Las cartas ocultas de los rivales llegan como null y se reparten boca abajo.

const RITMO_REPARTO = typeof module !== "undefined" ? require("./ritmo.js").RITMO_MANO : RITMO_MANO;  // ritmo.js: un 60 % más lento que el original
const REPARTO_PASO = Math.round(110 * RITMO_REPARTO);     // ms entre carta y carta propia
const REPARTO_VUELO = Math.round(420 * RITMO_REPARTO);    // ms que tarda una carta en llegar del mazo (igual que «carta-vuela» en sala.css)
const REPARTO_VOLTEO = Math.round(620 * RITMO_REPARTO);   // ms de las que llegan boca arriba (vuelo + giro: «carta-voltea»)
const TABLERO_PASO = Math.round(170 * RITMO_REPARTO);     // ms entre las tres cartas del flop

// Orden del reparto: una carta a cada jugador con cartas, empezando a la izquierda del botón y en el sentido de
// las agujas del reloj (asientos en orden creciente), y luego la segunda (y en Omaha, la tercera y la cuarta).
function ordenReparto(t) {
  const n = t.players.length;
  const boton = Math.max(0, t.players.findIndex(p => p.position === "BTN"));
  const conCartas = [];
  for (let k = 1; k <= n; k++) {
    const i = (boton + k) % n, p = t.players[i];
    if (p && !p.empty && !p.out) conCartas.push(i);
  }
  const vueltas = t.hole_cards || 2;
  return Array.from({length: vueltas}, (_, v) => conCartas.map(i => [i, v])).flat();
}

// memoria: {mano, inicio, tablero, orden, reveladas}. Devuelve los momentos (ms, en el reloj de `ahora`) en que
// empieza cada carta nueva: {"h:asiento:k": t0, "b:i": t0, "r:asiento": t0}. Las que ya terminaron no salen.
// Al abrir la mesa a media mano no se reparte de nuevo lo que ya estaba sobre el tapete.
function planReparto(t, memoria, ahora) {
  const clave = `${t.table_id}:${t.hand_number}`;
  const enMano = t.status !== "waiting" && t.hand_number > 0;
  if (memoria.mano !== clave) {
    const primera = memoria.mano == null;
    const empieza = enMano && !primera && !t.board.length && !t.result;
    Object.assign(memoria, {mano: clave, inicio: ahora, tablero: empieza ? 0 : t.board.length, tableroT0: {},
      orden: empieza ? ordenReparto(t) : [],
      reveladas: Object.fromEntries(t.players.flatMap((p, i) => !empieza && p.hole && !p.hero ? [[i, -Infinity]] : []))});
  }
  const plan = {};
  memoria.orden.forEach(([i, k], idx) => {
    const t0 = memoria.inicio + idx * REPARTO_PASO;
    if (ahora < t0 + REPARTO_VOLTEO) plan[`h:${i}:${k}`] = t0;
  });
  // comunitarias: el flop de tres en tres con un respiro entre cartas; turn y river, de una en una
  if (t.board.length > memoria.tablero) {
    for (let i = memoria.tablero; i < t.board.length; i++) memoria.tableroT0[i] = ahora + (i - memoria.tablero) * TABLERO_PASO;
    memoria.tablero = t.board.length;
  }
  for (const [i, t0] of Object.entries(memoria.tableroT0)) if (ahora < t0 + REPARTO_VOLTEO) plan[`b:${i}`] = t0;
  // showdown: las cartas de un rival se giran solo cuando el servidor ya las manda (las reglas lo permiten)
  t.players.forEach((p, i) => {
    if (p.hero || !p.hole || !p.hole.length || !enMano) return;
    if (!(i in memoria.reveladas)) memoria.reveladas[i] = ahora;
    const t0 = memoria.reveladas[i];
    if (ahora < t0 + REPARTO_VOLTEO) plan[`r:${i}`] = t0;
  });
  return plan;
}

// ---------------------------------------------------------------- resultado
// Nombres de los rangos para describir la jugada (2..14). En el idioma de la interfaz, vía tr().
function nombreRango(r, plural, tr) {
  return tr(`rango.${plural ? "p" : "s"}${r}`);
}

// «Doble pareja: Reyes y Damas». Solo con lo que manda el servidor (categoría y rangos de la mejor jugada).
function describirJugada(w, tr) {
  if (!w.hand) return "";
  const [a, b] = w.rank || [];
  const uno = r => nombreRango(r, false, tr), varios = r => nombreRango(r, true, tr), al = r => tr(`rango.a${r}`);  // «a la Dama»
  const vars = {
    high_card: {a: uno(a)}, pair: {a: varios(a)}, two_pair: {a: varios(a), b: varios(b)}, trips: {a: varios(a)},
    straight: {a: uno(a), al: al(a)}, flush: {a: uno(a), al: al(a)}, full_house: {a: varios(a), b: varios(b)}, quads: {a: varios(a)},
    straight_flush: {a: uno(a), al: al(a)}, royal_flush: {},
  }[w.hand] || {};
  return tr(`jugada.${w.hand}`, vars);
}

// Líneas del cartel de resultado: quién cobra, cuánto y con qué; bote dividido; o sin disputa.
function lineasResultado(t, tr, fmt) {
  const r = t.result;
  if (!r || !r.winners || !r.winners.length) return [];
  const nombre = i => t.players[i]?.name || "";
  if (r.uncontested) {
    const w = r.winners[0];
    return [tr("resultado.sin_disputa", {nombre: nombre(w.seat), fichas: fmt(w.amount)})];
  }
  const lineas = r.winners.map(w => tr("resultado.gana", {nombre: nombre(w.seat), fichas: fmt(w.amount), jugada: describirJugada(w, tr)}));
  return r.winners.length > 1 ? [tr("resultado.dividido"), ...lineas] : lineas;
}

// Cartas que forman las jugadas ganadoras, para resaltarlas (tablero y cartas propias). Vacío sin showdown.
function cartasGanadoras(t) {
  return new Set((t.result?.winners || []).flatMap(w => w.cards || []));
}

if (typeof module !== "undefined") module.exports = {REPARTO_PASO, REPARTO_VUELO, REPARTO_VOLTEO, TABLERO_PASO,
  ordenReparto, planReparto, describirJugada, lineasResultado, cartasGanadoras};
