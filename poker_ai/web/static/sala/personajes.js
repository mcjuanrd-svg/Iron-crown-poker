// Personajes de la mesa: cada jugador (persona o bot) se sienta como un personaje del castillo.
// Solo decorado: el nombre, la etiqueta BOT, las cartas y las fichas siguen en la placa del asiento.
// El estado sale de la mesa real (turno, retirada, resultado neto de la mano); nunca se reacciona al azar.
// Cada personaje tiene sus animaciones en sala.css ([data-pj="…"] define --idle, --gana y --pierde).

// w/h: tamaño de la imagen; ojos: párpados [x, y, ancho, alto] en % de la imagen; brillo: [x, y, color] que late;
// pavo: el mercader sujeta un muslo de pavo con la mano libre (y golpea la mesa con él cuando pierde).
const PERSONAJES = [
  {id: "bufon", w: 346, h: 360, ojos: [[32.5, 37.8, 3.4, 2.6], [39.8, 32.7, 3.4, 2.6]], parpado: "#dcae86"},
  {id: "reina", w: 360, h: 322, brillo: [50, 14, "#ffe9a8"]},
  {id: "mercader", w: 274, h: 360, pavo: true},
  {id: "mago", w: 360, h: 303, brillo: [92, 12.4, "#a9c1ff"]},
  {id: "dragon", w: 360, h: 342, brillo: [50, 10, "#ffb347"]},
  {id: "caballero", w: 360, h: 348, brillo: [50, 42, "#ffffff"]},
  {id: "verdugo", w: 338, h: 360, ojos: [[40.5, 24.4, 2.8, 1.8], [47, 24, 2.8, 1.8]], parpado: "#151515", brillo: [86, 70, "#ffffff"]},
  {id: "rey", w: 354, h: 348, ojos: [[46, 39, 3.8, 2], [54, 39, 3.8, 2]], parpado: "#b07a60", brillo: [50, 32, "#fff3b0"]},
  {id: "wyrm", w: 360, h: 338, ojos: [[59.2, 31.3, 4.4, 3.2]], parpado: "#5a2015", brillo: [66, 52, "#ffb347"]},
];

function _hash(s) {
  let h = 0;
  for (const c of String(s)) h = (h * 31 + c.codePointAt(0)) >>> 0;
  return h;
}

// Personaje de cada asiento: el mismo jugador lleva siempre el mismo (según su nombre) y en una mesa no se repiten.
function asignarPersonajes(players) {
  const usados = new Set();
  return players.map(p => {
    if (!p || p.empty) return null;
    let k = _hash(p.name) % PERSONAJES.length;
    while (usados.has(k) && usados.size < PERSONAJES.length) k = (k + 1) % PERSONAJES.length;
    usados.add(k);
    return PERSONAJES[k];
  });
}

// gana / pierde (perdió fichas sin retirarse) al terminar la mano; si no, turno, retirado o espera. null: asiento sin personaje.
function estadoPersonaje(t, i) {
  const p = t.players[i];
  if (!p || p.empty) return null;
  const neto = t.result ? t.result.net[i] || 0 : 0;
  if (neto > 0) return "gana";
  if (neto < 0 && !p.folded) return "pierde";
  if (p.out) return null;
  if (t.status === "waiting" || !(t.hand_number > 0)) return "espera";
  if (p.folded) return "retirado";
  if (p.acting && !t.result) return "turno";
  return "espera";
}

// Ángulos (grados, 0 = hacia arriba) para que el golpe de pavo vaya siempre hacia la mesa, sea cual sea el asiento.
function direccionMesa(px, py) {
  const hacia = Math.round(Math.atan2(50 - py, 50 - px) * 180 / Math.PI + 90);
  const norm = ((hacia + 180) % 360 + 360) % 360 - 180;
  return {hacia: norm, alza: norm >= 0 ? norm - 120 : norm + 120};
}

// Lado de la placa donde se sienta: hacia fuera de la mesa (izquierda si está arriba o abajo del todo);
// hacia dentro si fuera no cabe en la pantalla (móvil). x: centro del asiento en px de la ventana.
function ladoPersonaje(xPct, x, anchoVista, hueco) {
  const fuera = xPct > 51 ? 1 : -1;
  const sitio = fuera < 0 ? x : anchoVista - x;
  return sitio >= hueco ? fuera : -fuera;
}

function personajeHTML(pj) {
  const ancho = Math.min(1, pj.w / pj.h) * 100;
  const ojos = (pj.ojos || []).map(([x, y, w, h]) =>
    `<span class="pj-ojo" style="left:${x - w / 2}%;top:${y - h / 2}%;width:${w}%;height:${h}%;background:${pj.parpado}"></span>`).join("");
  const brillo = pj.brillo ? `<span class="pj-brillo" style="left:${pj.brillo[0]}%;top:${pj.brillo[1]}%;--brillo:${pj.brillo[2]}"></span>` : "";
  const pavo = pj.pavo ? `<span class="pj-pavo"><span class="pj-muslo"><span class="pj-golpe"></span></span></span>` : "";
  return `<span class="pj-aura"></span><span class="pj-fx"></span>` +
    `<span class="pj-cuerpo" style="width:${ancho}%;aspect-ratio:${pj.w} / ${pj.h}">` +
    `<img src="/sala/personajes/${pj.id}.webp" alt="" draggable="false">${ojos}${brillo}${pavo}</span>`;
}

if (typeof module !== "undefined") module.exports = {PERSONAJES, asignarPersonajes, estadoPersonaje, direccionMesa, ladoPersonaje, personajeHTML};
