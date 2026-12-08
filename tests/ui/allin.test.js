// Momento ALL IN. Uso: node --test tests/ui  (también lo lanza tests/test_hand_controls.py)
const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const {RITMO_MANO} = require(path.join(__dirname, "..", "..", "poker_ai", "web", "static", "sala", "ritmo.js"));

const SALA = path.join(__dirname, "..", "..", "poker_ai", "web", "static", "sala");
globalThis.tr = require(path.join(SALA, "i18n.js")).tr;
const A = require(path.join(SALA, "allin.js"));

const ev = (name, all_in, chips = 100) => ({seat: 0, name, action: all_in ? "all_in" : "call", chips, all_in});
const estado = (hand_number, history, table_id = "t1") => ({table_id, hand_number, history});

test("el primer estado al entrar o recargar no celebra all-in ya pasados", () => {
  const m = {};
  assert.deepStrictEqual(A.nuevosAllIn(estado(3, [ev("Ana", true)]), m), []);
});

test("cada all-in confirmado suena una sola vez, aunque el estado se repita", () => {
  const m = {};
  A.nuevosAllIn(estado(3, [ev("Ana", false)]), m);
  const h = [ev("Ana", false), ev("Bot 2", true, 980)];
  assert.deepStrictEqual(A.nuevosAllIn(estado(3, h), m).map(e => e.name), ["Bot 2"]);
  assert.deepStrictEqual(A.nuevosAllIn(estado(3, h), m), []);                         // mismo estado otra vez
  assert.deepStrictEqual(A.nuevosAllIn(estado(3, [...h, ev("Eva", false)]), m), []);  // llega otra acción
});

test("estados viejos o de una mano anterior que llegan tarde no la disparan", () => {
  const m = {};
  A.nuevosAllIn(estado(3, []), m);
  A.nuevosAllIn(estado(3, [ev("Ana", true), ev("Bot 2", true)]), m);
  assert.deepStrictEqual(A.nuevosAllIn(estado(3, [ev("Ana", true)]), m), []);         // historial más corto
  A.nuevosAllIn(estado(4, []), m);
  assert.deepStrictEqual(A.nuevosAllIn(estado(3, [ev("Ana", true), ev("Bot 2", true), ev("X", true)]), m), []);
});

test("mano nueva: su all-in sí cuenta, también si es la primera acción que llega", () => {
  const m = {};
  A.nuevosAllIn(estado(3, [ev("Ana", true)]), m);
  assert.deepStrictEqual(A.nuevosAllIn(estado(4, [ev("Eva", true)]), m).map(e => e.name), ["Eva"]);
});

test("otra mesa: se empieza de cero sin celebrar lo que ya pasó allí", () => {
  const m = {};
  A.nuevosAllIn(estado(3, []), m);
  assert.deepStrictEqual(A.nuevosAllIn(estado(9, [ev("Ana", true)], "t2"), m), []);
});

test("volumen: silencio es 0, el máximo es discreto y lo guardado se valida", () => {
  assert.strictEqual(A.ganancia({silencio: true, volumen: 100}), 0);
  assert.strictEqual(A.ganancia({silencio: false, volumen: 100}), A.VOLUMEN_MAX);
  assert.ok(A.VOLUMEN_MAX <= 0.2);
  assert.ok(A.ganancia(A.SONIDO_DEFECTO) < A.VOLUMEN_MAX / 2);                        // por defecto, bajo
  assert.deepStrictEqual(A.leerSonido('{"silencio":true,"volumen":250}'), {silencio: true, volumen: 100});
  assert.deepStrictEqual(A.leerSonido("basura"), A.SONIDO_DEFECTO);
  assert.deepStrictEqual(A.leerSonido(null), A.SONIDO_DEFECTO);
  assert.deepStrictEqual(A.leerSonido('{"silencio":"sí","volumen":"x"}'), A.SONIDO_DEFECTO);
});

test("fanfarria breve, aviso de texto y capa decorativa que no tapa ni bloquea", () => {
  const fin = Math.max(...A.FANFARRIA.map(([, ini, dur]) => ini + dur));
  assert.ok(fin <= 1.5, "la fanfarria dura demasiado");
  assert.strictEqual(A.anuncioAllIn({name: "Bot 2", chips: 980}), "¡All-in! Bot 2 apuesta todas sus fichas (980).");
  const html = A.efectoAllInHTML({name: "<b>Eva</b>"});
  assert.match(html, /class="allin-capa" aria-hidden="true"/);
  assert.match(html, /<strong>ALL IN<\/strong>/);
  assert.ok(!html.includes("<b>"));
  const css = fs.readFileSync(path.join(SALA, "sala.css"), "utf8");
  assert.match(css, /\.allin-capa \{[^}]*pointer-events: none/);
  assert.strictEqual(Math.round(+css.match(/animation: allin-rotulo calc\(([\d.]+)s \* var\(--ritmo, 1\)\)/)[1] * 1000 * RITMO_MANO), A.DURACION_ALLIN);
  const reducido = css.slice(css.indexOf("@media (prefers-reduced-motion: reduce) {  /* sin movimiento: el rótulo"));
  assert.match(reducido, /\.allin-rotulo \{ animation: none; \}/);
  assert.match(reducido, /\.allin-fuego \{ display: none; \}/);
});
