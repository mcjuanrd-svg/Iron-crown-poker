// Aviso de 3 s: una vez por turno, solo para quien tiene el reloj en marcha. Uso: node --test tests/ui
const test = require("node:test");
const assert = require("node:assert");
const path = require("node:path");

const SALA = path.join(__dirname, "..", "..", "poker_ai", "web", "static", "sala");
globalThis.tr = require(path.join(SALA, "i18n.js")).tr;
const {alertaTiempo, AVISO_SEGUNDOS} = require(path.join(SALA, "acciones.js"));

// Mesa de 3: Ana (tú, asiento 0), Luis (1) y un bot (2). `actua` = asiento con el reloj en marcha.
function mesa(actua, acciones = 0, extra = {}) {
  return {table_id: 4, hand_number: 9, seconds_left: 2.5, history: Array(acciones).fill({}),
          players: [{name: "Ana", hero: true}, {name: "Luis"}, {name: "Bot Rocío", bot: true}].map((p, i) => ({...p, acting: i === actua})),
          ...extra};
}

test("aparece a los 3 s, no antes", () => {
  assert.strictEqual(AVISO_SEGUNDOS, 3);
  assert.strictEqual(alertaTiempo(mesa(1), 4, {}), null);
  assert.deepStrictEqual(alertaTiempo(mesa(1), 3, {}), {nuevo: true, pitido: true, texto: "A Luis se le acaba el tiempo: 3 s."});
});

test("se dispara una sola vez por turno, aunque lleguen estados repetidos o reconectes", () => {
  const m = {};
  assert.strictEqual(alertaTiempo(mesa(0), 3, m).nuevo, true);
  assert.strictEqual(alertaTiempo(mesa(0), 2, m).nuevo, false);
  assert.strictEqual(alertaTiempo(mesa(0, 0, {seconds_left: 1.2}), 1, m).nuevo, false);  // mismo turno, estado nuevo
  assert.match(alertaTiempo(mesa(0), 1, m).texto, /tu tiempo.*1 s/);
});

test("se oculta al acabar el turno y vuelve a estar disponible para el siguiente", () => {
  const m = {};
  alertaTiempo(mesa(0), 3, m);
  assert.strictEqual(alertaTiempo(mesa(1, 1, {seconds_left: 9.8}), 10, m), null);  // le toca a Luis, aún con tiempo
  assert.strictEqual(alertaTiempo(mesa(2, 2, {seconds_left: null}), 0, m), null);  // piensa el bot: no hay reloj
  assert.strictEqual(alertaTiempo(mesa(-1, 3, {seconds_left: null}), 0, m), null); // mano terminada
  const luis = alertaTiempo(mesa(1, 1), 3, m);
  assert.deepStrictEqual(luis, {nuevo: true, pitido: true, texto: "A Luis se le acaba el tiempo: 3 s."});
});

test("el mismo jugador en otra calle o en otra mano es otro turno", () => {
  const m = {};
  alertaTiempo(mesa(0, 2), 3, m);
  assert.strictEqual(alertaTiempo(mesa(0, 5), 3, m).nuevo, true);
  assert.strictEqual(alertaTiempo(mesa(0, 5, {hand_number: 10}), 3, m).nuevo, true);
});

test("el pitido suena una vez por segundo (3, 2, 1), nunca dos veces en el mismo, y no a los 0 s", () => {
  const m = {};
  const pitidos = [3, 3, 3, 2, 2, 1, 1, 0].map(s => alertaTiempo(mesa(0), s, m).pitido);
  assert.deepStrictEqual(pitidos, [true, false, false, true, false, true, false, false]);
  assert.strictEqual(alertaTiempo(mesa(1, 1), 3, m).pitido, true);  // turno siguiente: vuelve a sonar desde 3
});
