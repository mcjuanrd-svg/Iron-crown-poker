// Reparto visible y cartel de resultado. Uso: node --test tests/ui
const test = require("node:test");
const assert = require("node:assert");
const path = require("node:path");

const SALA = path.join(__dirname, "..", "..", "poker_ai", "web", "static", "sala");
const R = require(path.join(SALA, "reparto.js"));
const {tr, TEXTOS} = require(path.join(SALA, "i18n.js"));
const es = (k, v) => tr(k, v, "es"), en = (k, v) => tr(k, v, "en");
const fmt = n => String(n);

const jug = (extra = {}) => ({name: "x", stack: 100, ...extra});
const mesa = extra => ({table_id: "t", hand_number: 7, status: "playing", hole_cards: 2, board: [], result: null,
  players: [jug({name: "Ana", hero: true, hole: ["A♠", "K♦"]}), jug({name: "Bea", position: "BTN"}), jug({empty: true}), jug({name: "Ciro"})],
  ...extra});

test("una carta a cada jugador desde la izquierda del botón, luego la segunda; sin asientos vacíos", () => {
  assert.deepStrictEqual(R.ordenReparto(mesa()), [[3, 0], [0, 0], [1, 0], [3, 1], [0, 1], [1, 1]]);
  assert.strictEqual(R.ordenReparto(mesa({hole_cards: 4})).length, 12);  // Omaha: cuatro vueltas
});

test("al abrir la mesa a media mano no se reparte otra vez; una mano nueva sí, escalonada", () => {
  const memoria = {};
  assert.deepStrictEqual(R.planReparto(mesa({board: ["2♣", "7♦", "9♥"]}), memoria, 1000), {});  // primera vista
  const plan = R.planReparto(mesa({hand_number: 8}), memoria, 5000);
  assert.strictEqual(plan["h:3:0"], 5000);
  assert.strictEqual(plan["h:0:0"], 5000 + R.REPARTO_PASO);
  assert.strictEqual(plan["h:1:1"], 5000 + 5 * R.REPARTO_PASO);
  // el mismo estado repintado más tarde continúa (mismos momentos) y lo ya llegado deja de animarse
  const luego = R.planReparto(mesa({hand_number: 8}), memoria, 5000 + 5 * R.REPARTO_PASO + R.REPARTO_VOLTEO);
  assert.deepStrictEqual(luego, {});
});

test("flop de tres en tres con un respiro; turn y river de una en una", () => {
  const memoria = {};
  R.planReparto(mesa(), memoria, 0);
  R.planReparto(mesa({hand_number: 8}), memoria, 100);
  const flop = R.planReparto(mesa({hand_number: 8, board: ["2♣", "7♦", "9♥"]}), memoria, 9000);
  assert.deepStrictEqual([flop["b:0"], flop["b:1"], flop["b:2"]], [9000, 9000 + R.TABLERO_PASO, 9000 + 2 * R.TABLERO_PASO]);
  const turn = R.planReparto(mesa({hand_number: 8, board: ["2♣", "7♦", "9♥", "J♠"]}), memoria, 20000);
  assert.deepStrictEqual(Object.keys(turn), ["b:3"]);
});

test("las cartas de un rival solo se giran cuando el servidor ya las manda", () => {
  const memoria = {};
  R.planReparto(mesa(), memoria, 0);
  R.planReparto(mesa({hand_number: 8}), memoria, 0);
  assert.ok(!("r:3" in R.planReparto(mesa({hand_number: 8}), memoria, 10000)));
  const show = mesa({hand_number: 8, status: "between", board: ["2♣", "7♦", "9♥", "J♠", "3♦"], result: {net: [0, 0, 0, 0]}});
  show.players[3].hole = ["Q♣", "Q♥"];
  assert.strictEqual(R.planReparto(show, memoria, 12000)["r:3"], 12000);
});

test("resultado: quién gana, cuánto y con qué; sin disputa no se inventa jugada; bote dividido con cada parte", () => {
  const t = mesa({status: "between", result: {net: [80, -40, 0, -40], showdown: true, uncontested: false,
    winners: [{seat: 0, amount: 120, hand: "two_pair", rank: [13, 12, 7], cards: ["K♣", "Q♥", "K♦", "Q♠", "7♣"]}]}});
  assert.deepStrictEqual(R.lineasResultado(t, es, fmt), ["Ana gana 120 con doble pareja: Reyes y Damas"]);
  assert.deepStrictEqual(R.lineasResultado(t, en, fmt), ["Ana wins 120 with Two Pair — Kings and Queens"]);
  assert.deepStrictEqual([...R.cartasGanadoras(t)].sort(), ["7♣", "K♣", "K♦", "Q♠", "Q♥"]);

  const solo = mesa({status: "between", result: {net: [15, -10, 0, -5], showdown: false, uncontested: true,
    winners: [{seat: 0, amount: 15, hand: null, rank: null, cards: []}]}});
  assert.deepStrictEqual(R.lineasResultado(solo, es, fmt), ["Ana se lleva el bote (15) sin disputa: los demás se retiraron"]);
  assert.strictEqual(R.cartasGanadoras(solo).size, 0);

  const split = mesa({status: "between", result: {net: [0, 0, 0, -40], showdown: true, uncontested: false, winners: [
    {seat: 0, amount: 20, hand: "straight", rank: [14], cards: []}, {seat: 3, amount: 20, hand: "straight", rank: [14], cards: []}]}});
  assert.deepStrictEqual(R.lineasResultado(split, es, fmt),
    ["Bote dividido", "Ana gana 20 con escalera al As", "Ciro gana 20 con escalera al As"]);
});

test("cada jugada tiene su texto en español e inglés", () => {
  for (const idioma of ["es", "en"])
    for (const k of ["high_card", "pair", "two_pair", "trips", "straight", "flush", "full_house", "quads", "straight_flush", "royal_flush"])
      assert.ok(TEXTOS[idioma][`jugada.${k}`], `${idioma} ${k}`);
  assert.strictEqual(R.describirJugada({hand: "full_house", rank: [13, 7]}, en), "a Full House — Kings over Sevens");
  assert.strictEqual(R.describirJugada({hand: "royal_flush", rank: [14]}, es), "escalera real");
});

test("en español, la escalera va con su artículo: al As, a la Dama", () => {
  assert.strictEqual(R.describirJugada({hand: "straight", rank: [12]}, es), "escalera a la Dama");
  assert.strictEqual(R.describirJugada({hand: "flush", rank: [14]}, es), "color al As");
  assert.strictEqual(R.describirJugada({hand: "straight", rank: [12]}, en), "a Straight, Queen high");
});
