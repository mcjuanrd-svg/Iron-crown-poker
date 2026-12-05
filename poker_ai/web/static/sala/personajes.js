// Personajes de la mesa: cada jugador (persona o bot) se sienta como un personaje del castillo.
// Solo decorado: el nombre, la etiqueta BOT, las cartas y las fichas siguen en la placa del asiento.
// El estado sale de la mesa real (turno, retirada, resultado neto de la mano); nunca se reacciona al azar.
// Cada personaje tiene sus animaciones en sala.css ([data-pj="…"] define --idle, --gana y --pierde).

// w/h: tamaño de la imagen; ojos: párpados [x, y, ancho, alto] en % de la imagen; brillo: [x, y, color] que late;
// nombre: el de los bots que lo llevan (BOT_NAMES en online/tables.py); los dragones no tienen y solo los lleva gente.
// Se ven desde arriba y miran hacia abajo de la imagen (el dragón, hacia arriba: frente 180); se giran para mirar
// a la mesa. lateral: de perfil hacia la derecha, solo se refleja. retrato: de frente, no se gira.
// pavo: el mercader sujeta un muslo de pavo con la mano libre (y golpea la mesa con él cuando pierde).
// reac: [x, y] en % de la imagen, donde nace el efecto de la reacción grande (g: al ganar, p: al perder): corona, hacha,
// báculo, boca del dragón… Gira con el personaje.
const PERSONAJES = [
  {id: "bufon", nombre: "James", w: 346, h: 360, reac: {g: [86, 40], p: [30, 22]}, ojos: [[32.5, 37.8, 3.4, 2.6], [39.8, 32.7, 3.4, 2.6]], parpado: "#dcae86"},
  {id: "reina", nombre: "Marie", w: 360, h: 322, reac: {g: [50, 14]}, brillo: [50, 14, "#ffe9a8"]},
  {id: "mercader", nombre: "Jon", w: 274, h: 360, pavo: true, reac: {g: [36, 8], p: [50, 30]}},
  {id: "mago", nombre: "Raymer", w: 360, h: 303, reac: {g: [92, 12.4], p: [92, 12.4]}, brillo: [92, 12.4, "#a9c1ff"]},
  {id: "dragon", w: 360, h: 342, reac: {g: [50, 9], p: [50, 14]}, brillo: [50, 10, "#ffb347"], frente: 180},
  {id: "caballero", nombre: "Christian", w: 360, h: 348, reac: {g: [50, 18], p: [50, 45]}, brillo: [50, 42, "#ffffff"]},
  {id: "verdugo", nombre: "Riccardo", w: 338, h: 360, reac: {g: [86, 70]}, ojos: [[40.5, 24.4, 2.8, 1.8], [47, 24, 2.8, 1.8]], parpado: "#151515", brillo: [86, 70, "#ffffff"]},
  {id: "rey", nombre: "Joseph", w: 354, h: 348, reac: {g: [50, 14]}, ojos: [[46, 39, 3.8, 2], [54, 39, 3.8, 2]], parpado: "#b07a60", brillo: [50, 32, "#fff3b0"]},
  {id: "wyrm", lateral: true, w: 360, h: 338, reac: {g: [84, 40], p: [80, 34]}, ojos: [[59.2, 31.3, 4.4, 3.2]], parpado: "#5a2015", brillo: [66, 52, "#ffb347"]},
];

function _hash(s) {
  let h = 0;
  for (const c of String(s)) h = (h * 31 + c.codePointAt(0)) >>> 0;
  return h;
}

// Personaje de cada asiento: cada bot, el de su nombre (Marie es siempre la reina…); cada persona, uno según su
// nombre entre los que queden libres. El mismo jugador lleva siempre el mismo y en una mesa no se repiten.
// Quien eligió avatar en su perfil lleva ese personaje (el mismo que en su placa y en el perfil); el tabernero no tiene
// versión animada y se sienta con su retrato de perfil.
const TABERNERO = {id: "tabernero", src: "/sala/avatares/tabernero.webp", w: 300, h: 400, retrato: true,
  reac: {g: [44, 70], p: [50, 94]}};
function elegido(p) {
  const id = p && !p.empty && !p.bot ? p.cosmetics?.character : null;
  return id ? PERSONAJES.find(pj => pj.id === id) || (id === "tabernero" ? TABERNERO : null) : null;
}
function asignarPersonajes(players) {
  const propio = p => elegido(p) ? PERSONAJES.indexOf(elegido(p))
    : p && !p.empty && p.bot ? PERSONAJES.findIndex(pj => pj.nombre === p.name) : -1;
  const usados = new Set(players.map(propio).filter(k => k >= 0));
  return players.map(p => {
    if (!p || p.empty) return null;
    if (elegido(p)) return elegido(p);
    if (propio(p) >= 0) return PERSONAJES[propio(p)];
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

// Reacción grande (gran bote, mano fuerte o mucho perdido): la decide el servidor (result.moments) con la mano real.
// Solo acompaña a gana / pierde; la del dragón que escupe fuego sale solo aquí, nunca en una victoria normal.
function momentoPersonaje(t, i, estado) {
  const m = t.result?.moments?.[i];
  return (estado === "gana" && m === "big_win") || (estado === "pierde" && m === "big_loss") ? "grande" : "";
}

// Ángulos (grados, 0 = hacia arriba) para que el golpe de pavo vaya siempre hacia la mesa, sea cual sea el asiento.
function direccionMesa(px, py) {
  const hacia = Math.round(Math.atan2(50 - py, 50 - px) * 180 / Math.PI + 90);
  const norm = ((hacia + 180) % 360 + 360) % 360 - 180;
  return {hacia: norm, alza: norm >= 0 ? norm - 120 : norm + 120};
}

// Giro del personaje para que mire al centro de la mesa (y no le dé la espalda) y, ya girado, hacia dónde golpea el
// pavo en su propio marco. espejo: los de perfil se reflejan si la mesa les queda a la izquierda.
function orientacion(pj, px, py) {
  const norm = g => ((g + 180) % 360 + 360) % 360 - 180;
  const d = direccionMesa(px, py);
  const giro = pj.lateral || pj.retrato ? 0 : norm(d.hacia - 180 + (pj.frente || 0));
  const hacia = 180 - ((180 - d.hacia + giro) % 360 + 360) % 360;  // en (-180, 180]: abajo es 180, como antes
  return {giro, espejo: !!pj.lateral && px > 50, hacia, alza: hacia >= 0 ? hacia - 120 : hacia + 120};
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
  const reac = Object.entries(pj.reac || {}).map(([k, [x, y]]) => `<span class="pj-reac ${k}" style="left:${x}%;top:${y}%"></span>`).join("");
  return `<span class="pj-aura"></span><span class="pj-fx"></span>` +
    `<span class="pj-cuerpo" style="width:${ancho}%;aspect-ratio:${pj.w} / ${pj.h}">` +
    `<img src="${pj.src || `/sala/personajes/${pj.id}.webp`}" alt="" draggable="false">${ojos}${brillo}${pavo}${reac}</span>`;
}

if (typeof module !== "undefined") module.exports = {PERSONAJES, asignarPersonajes, estadoPersonaje, momentoPersonaje, direccionMesa, orientacion, ladoPersonaje, personajeHTML};
