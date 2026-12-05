// Personajes de la mesa: asignación estable, estado sacado de la mesa real y recortes presentes. Uso: node --test tests/ui
const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const {PERSONAJES, asignarPersonajes, estadoPersonaje, momentoPersonaje, direccionMesa, orientacion, personajeHTML} = require("../../poker_ai/web/static/sala/personajes.js");

const SALA = path.join(__dirname, "..", "..", "poker_ai", "web", "static", "sala");
const jug = (name, extra = {}) => ({name, stack: 100, ...extra});
const mesa = (players, extra = {}) => ({status: "playing", hand_number: 3, result: null, players, ...extra});

test("cada personaje tiene su recorte, sus animaciones y el mercader lleva el pavo", () => {
  const css = fs.readFileSync(path.join(SALA, "sala.css"), "utf8");
  assert.strictEqual(PERSONAJES.length, 9);
  for (const pj of PERSONAJES) {
    assert.ok(fs.existsSync(path.join(SALA, "personajes", `${pj.id}.webp`)), pj.id);
    assert.match(css, new RegExp(`\\[data-pj="${pj.id}"\\][^}]*--idle:[^}]*--gana:[^}]*--pierde:`), pj.id);
  }
  assert.ok(fs.existsSync(path.join(SALA, "personajes", "pavo.svg")));
  assert.deepStrictEqual(PERSONAJES.filter(p => p.pavo).map(p => p.id), ["mercader"]);
  assert.match(personajeHTML(PERSONAJES.find(p => p.pavo)), /pj-pavo/);
  assert.match(personajeHTML(PERSONAJES[0]), /alt=""/);  // decorado: el nombre sigue en la placa
});

test("el mismo jugador lleva siempre el mismo personaje y en una mesa no se repiten", () => {
  const nueve = Array.from({length: 9}, (_, i) => jug(`Jugador ${i}`));
  const a = asignarPersonajes(nueve).map(p => p.id);
  assert.strictEqual(new Set(a).size, 9);
  assert.deepStrictEqual(asignarPersonajes(nueve).map(p => p.id), a);
  const solo = asignarPersonajes([{empty: true}, jug("Jugador 4")]);
  assert.strictEqual(solo[0], null);
  assert.strictEqual(solo[1].id, asignarPersonajes([jug("Jugador 4")])[0].id);
});

test("el estado sale del resultado real: gana quien suma, pierde quien perdió sin retirarse", () => {
  const players = [jug("a"), jug("b", {folded: true}), jug("c"), jug("d", {acting: true}), jug("e", {out: true}), {empty: true}];
  const t = mesa(players);
  assert.deepStrictEqual(players.map((_, i) => estadoPersonaje(t, i)), ["espera", "retirado", "espera", "turno", null, null]);
  const fin = mesa(players, {status: "between", result: {net: [30, -2, -28, 0, 0, 0], showdown: true}});
  // b solo perdió la ciega al retirarse: sin enfado. d no actúa una vez acabada la mano.
  assert.deepStrictEqual(players.map((_, i) => estadoPersonaje(fin, i)), ["gana", "retirado", "pierde", "espera", null, null]);
  // quien se queda sin fichas en la última mano todavía reacciona antes de levantarse
  const eliminado = mesa([jug("a"), jug("e", {out: true})], {status: "between", result: {net: [50, -50]}});
  assert.strictEqual(estadoPersonaje(eliminado, 1), "pierde");
  assert.strictEqual(estadoPersonaje(mesa([jug("a")], {status: "waiting", hand_number: 0}), 0), "espera");
});

test("el personaje se sienta hacia fuera de la mesa, o hacia dentro si fuera no cabe", () => {
  const {ladoPersonaje} = require("../../poker_ai/web/static/sala/personajes.js");
  assert.strictEqual(ladoPersonaje(10, 300, 1280, 100), -1);  // asiento izquierdo con sitio: a su izquierda
  assert.strictEqual(ladoPersonaje(90, 980, 1280, 100), 1);
  assert.strictEqual(ladoPersonaje(50, 640, 1280, 100), -1);  // arriba o abajo del todo: a la izquierda
  assert.strictEqual(ladoPersonaje(10, 40, 375, 100), 1);     // móvil: fuera no cabe, se sienta hacia dentro
});

test("el golpe de pavo apunta siempre hacia el centro de la mesa", () => {
  assert.strictEqual(direccionMesa(50, 98).hacia, 0);     // asiento de abajo: la mesa queda arriba
  assert.strictEqual(direccionMesa(50, 2).hacia, -180);   // arriba: hacia abajo
  assert.strictEqual(direccionMesa(2, 50).hacia, 90);     // izquierda: hacia la derecha
  assert.strictEqual(direccionMesa(98, 50).hacia, -90);
  for (const [x, y] of [[50, 98], [50, 2], [2, 50], [98, 50], [20, 20]]) {
    const {hacia, alza} = direccionMesa(x, y);
    assert.strictEqual(Math.abs(hacia - alza), 120);  // levanta el muslo antes del golpe, sin dar vueltas enteras
  }
});

test("cada bot lleva el personaje de su nombre; Marie es la reina y nadie se lo quita", () => {
  const tablas = fs.readFileSync(path.join(SALA, "..", "..", "..", "online", "tables.py"), "utf8");
  const servidor = JSON.parse(tablas.match(/^BOT_NAMES = (\[.*\])$/m)[1]);
  assert.deepStrictEqual(PERSONAJES.filter(p => p.nombre).map(p => p.nombre).sort(), [...servidor].sort());
  assert.strictEqual(PERSONAJES.find(p => p.nombre === "Marie").id, "reina");
  const bots = servidor.slice(0, 5).map(name => jug(name, {bot: true}));
  for (let i = 0; i < 50; i++) {  // personas con nombres cualesquiera, sentadas antes que los bots
    const a = asignarPersonajes([jug(`Persona ${i}`), ...bots]);
    assert.deepStrictEqual(a.slice(1).map(p => p.nombre), servidor.slice(0, 5));
    assert.ok(!servidor.slice(0, 5).includes(a[0].nombre));
  }
  // una persona que se llame "Marie" no es la reina de los bots: lleva otro personaje
  assert.notStrictEqual(asignarPersonajes([jug("Marie"), jug("Marie", {bot: true})])[0].id, "reina");
});

test("el personaje de la mesa es el avatar elegido en el perfil (aunque un bot lleve el mismo)", () => {
  const yo = {name: "Ana", bot: false, cosmetics: {character: "reina"}};
  const pjs = asignarPersonajes([yo, {name: "Marie", bot: true}, {name: "Luis", bot: false, cosmetics: {character: "tabernero"}}]);
  assert.strictEqual(pjs[0].id, "reina");
  assert.strictEqual(pjs[1].id, "reina");  // Marie sigue siendo la reina: los bots no cambian de personaje
  assert.match(personajeHTML(pjs[2]), /\/sala\/avatares\/tabernero\.webp/);
});

test("los personajes miran a la mesa: arriba sin girar, abajo dados la vuelta, a la izquierda mirando a la derecha", () => {
  const rey = PERSONAJES.find(p => p.id === "rey"), dragon = PERSONAJES.find(p => p.id === "dragon"), wyrm = PERSONAJES.find(p => p.id === "wyrm");
  assert.strictEqual(orientacion(rey, 50, 6).giro, 0);
  assert.strictEqual(Math.abs(orientacion(rey, 50, 94).giro), 180);
  assert.strictEqual(orientacion(rey, 5, 50).giro, -90);
  assert.strictEqual(orientacion(rey, 95, 50).giro, 90);
  assert.strictEqual(orientacion(dragon, 50, 94).giro, 0);   // el dragón ya mira hacia arriba
  assert.deepStrictEqual([orientacion(wyrm, 80, 50).giro, orientacion(wyrm, 80, 50).espejo, orientacion(wyrm, 20, 50).espejo], [0, true, false]);
  assert.strictEqual(orientacion(rey, 50, 94).hacia, 180);  // ya girado, la mesa le queda siempre «abajo»
});

test("cada bot se sienta como su personaje: Riccardo el del hacha, James el bufón, Jon el mosquetero, Joseph el rey", () => {
  const de = Object.fromEntries(PERSONAJES.filter(p => p.nombre).map(p => [p.nombre, p.id]));
  assert.deepStrictEqual(de, {Marie: "reina", Riccardo: "verdugo", Christian: "caballero", James: "bufon",
    Jon: "mercader", Raymer: "mago", Joseph: "rey"});
});

test("reacción grande: solo con el resultado real del servidor y del mismo signo que el resultado", () => {
  const fin = mesa([jug("a"), jug("b"), jug("c")], {status: "between",
    result: {net: [60, -30, -30], showdown: true, moments: ["big_win", "big_loss", null]}});
  assert.deepStrictEqual([0, 1, 2].map(i => momentoPersonaje(fin, i, estadoPersonaje(fin, i))), ["grande", "grande", ""]);
  assert.strictEqual(momentoPersonaje(fin, 0, "pierde"), "");  // nunca una reacción de victoria al perder
  assert.strictEqual(momentoPersonaje(mesa([jug("a")]), 0, "espera"), "");
  assert.strictEqual(momentoPersonaje({...fin, result: {net: [60, -30, -30]}}, 0, "gana"), "");  // servidor antiguo
});

test("cada personaje (y el tabernero) tiene su reacción grande de victoria y de derrota; el fuego, solo al ganar en grande", () => {
  const css = fs.readFileSync(path.join(SALA, "sala.css"), "utf8");
  const tabernero = asignarPersonajes([{name: "L", bot: false, cosmetics: {character: "tabernero"}}])[0];
  for (const pj of [...PERSONAJES, tabernero]) {
    const regla = css.slice(css.indexOf(`[data-pj="${pj.id}"] { --gana-g:`)).split("}")[0];
    assert.match(regla, /^\[data-pj="\w+"\] \{ --gana-g:.*--pierde-g:/, pj.id);
    assert.match(personajeHTML(pj), /pj-reac g/, pj.id);
  }
  const fuego = [...css.matchAll(/([^{}]+)\{[^}]*animation:\s*fx-fuego/g)].map(m => m[1].trim());
  assert.strictEqual(fuego.length, 2);
  for (const sel of fuego) assert.match(sel, /^\.pj\[data-pj="(dragon|wyrm)"\]\.gana\.grande /);
});
