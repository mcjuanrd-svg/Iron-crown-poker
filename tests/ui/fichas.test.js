// Fichas que entran al bote y salen hacia quien gana. Uso: node --test tests/ui
const test = require("node:test");
const assert = require("node:assert");
const path = require("node:path");

const F = require(path.join(__dirname, "..", "..", "poker_ai", "web", "static", "sala", "fichas.js"));

test("el bote empieza con la SB y la BB y crece poco, con tope", () => {
  assert.strictEqual(F.fichasBote(0, 10), 0);
  assert.strictEqual(F.fichasBote(30, 10), 3);  // SB + BB
  let antes = 0;
  for (const bote of [30, 100, 400, 2000, 20000, 1e9]) {
    const n = F.fichasBote(bote, 10);
    assert.ok(n >= antes && n <= F.FICHAS_MAX, `${bote}: ${n}`);
    antes = n;
  }
  assert.strictEqual(F.fichasBote(1e9, 10), F.FICHAS_MAX);
  assert.deepStrictEqual(F.pilasBote(12), [5, 5, 2]);
  assert.ok(F.pilasBote(F.FICHAS_MAX).length <= 4);
});

test("cada ficha puesta vuela una sola vez; al llegar a media mano no se anima lo anterior", () => {
  const h = (seat, action, chips) => ({seat, action, chips});
  const mano = (n, history) => ({table_id: "m", hand_number: n, history});
  const mem = {mano: null, vistos: 0};
  assert.deepStrictEqual(F.apuestasNuevas(mano(1, [h(0, "small_blind", 10), h(1, "big_blind", 20)]), mem), []);  // llegas tarde
  assert.deepStrictEqual(F.apuestasNuevas(mano(1, [h(0, "small_blind", 10), h(1, "big_blind", 20), h(2, "fold", 0), h(0, "call", 10)]), mem),
    [{seat: 0, chips: 10}]);
  assert.deepStrictEqual(F.apuestasNuevas(mano(1, [h(0, "small_blind", 10), h(1, "big_blind", 20), h(2, "fold", 0), h(0, "call", 10)]), mem), []);
  // mano siguiente, que sí ves empezar: las dos ciegas desde sus asientos
  assert.deepStrictEqual(F.apuestasNuevas(mano(2, [h(1, "small_blind", 10), h(2, "big_blind", 20)]), mem),
    [{seat: 1, chips: 10}, {seat: 2, chips: 20}]);
});

test("cada parte del bote va a quien la cobra (bote dividido y laterales ya sumados por el servidor)", () => {
  const t = {result: {winners: [{seat: 2, amount: 300}, {seat: 0, amount: 150}, {seat: 1, amount: 0}]}};
  assert.deepStrictEqual(F.pagosMano(t), [{seat: 2, chips: 300}, {seat: 0, chips: 150}]);
  assert.deepStrictEqual(F.pagosMano({result: null}), []);
});
