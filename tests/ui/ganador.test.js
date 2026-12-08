// Anuncio «Nombre WINS» y halo celeste: solo con el ganador que dijo el servidor y hasta la mano siguiente.
const test = require("node:test");
const assert = require("node:assert");
const path = require("node:path");

const SALA = path.join(__dirname, "..", "..", "poker_ai", "web", "static", "sala");
const {tr} = require(path.join(SALA, "i18n.js"));
const G = require(path.join(SALA, "ganador.js"));
const esc = s => String(s).replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"})[c]);

const jugadores = ["Ana", "Marie", "Riccardo", "<b>Eve</b>"].map(name => ({name, empty: false}));
const mesa = (extra = {}) => ({table_id: "cash-1#1", hand_number: 7, status: "between", players: jugadores,
  result: {net: [0, 300, -300, 0], winners: [{seat: 1, amount: 600}]}, ...extra});

test("anuncia a quien el servidor dice que cobra, no a quien más gana en neto", () => {
  const a = G.anuncioGanador(mesa({result: {net: [500, -100, 0, 0], winners: [{seat: 1, amount: 600}]}}));
  assert.deepStrictEqual(a.asientos, [1]);
  assert.deepStrictEqual(a.nombres, ["Marie"]);
});

test("solo con la mano terminada: al empezar la siguiente no queda nada", () => {
  assert.ok(G.anuncioGanador(mesa()));
  assert.strictEqual(G.anuncioGanador(mesa({status: "playing"})), null);
  assert.strictEqual(G.anuncioGanador(mesa({status: "playing", result: null})), null);
  assert.strictEqual(G.anuncioGanador(null), null);
});

test("la misma mano da la misma clave (sin repetir la entrada); la siguiente, otra", () => {
  assert.strictEqual(G.anuncioGanador(mesa()).clave, G.anuncioGanador(mesa()).clave);
  assert.notStrictEqual(G.anuncioGanador(mesa()).clave, G.anuncioGanador(mesa({hand_number: 8})).clave);
});

test("bote repartido: todos los que cobran, una vez cada uno", () => {
  const a = G.anuncioGanador(mesa({result: {net: [0, 50, 50, -100], winners: [{seat: 2, amount: 150}, {seat: 1, amount: 150}, {seat: 2, amount: 10}]}}));
  assert.deepStrictEqual(a.asientos, [2, 1]);
});

test("el nombre va escapado y WINS sale de i18n", () => {
  const html = G.anuncioGanadorHTML(G.anuncioGanador(mesa({result: {net: [], winners: [{seat: 3, amount: 9}]}})), tr, esc);
  assert.match(html, /class="ganador-nombre">&lt;b&gt;Eve&lt;\/b&gt;</);
  assert.match(html, /class="ganador-wins" data-texto="WINS">WINS</);
  assert.doesNotMatch(html, /<b>/);
});

test("el halo es igual en todos los clientes (sin azar)", () => {
  assert.strictEqual(G.haloGanadorHTML(), G.haloGanadorHTML());
  assert.strictEqual((G.haloGanadorHTML().match(/chispa-celeste/g) || []).length, 10);
});
