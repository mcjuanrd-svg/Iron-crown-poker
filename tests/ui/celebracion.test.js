// Celebración del ganador. Uso: node --test tests/ui  (también lo lanza tests/test_hand_controls.py)
const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const {RITMO_MANO} = require(path.join(__dirname, "..", "..", "poker_ai", "web", "static", "sala", "ritmo.js"));

const SALA = path.join(__dirname, "..", "..", "poker_ai", "web", "static", "sala");
const C = require(path.join(SALA, "celebracion.js"));

function mano(extra) {
  return {table_id: "t1", hand_number: 4, status: "between", result: {net: [120, -60, -60, 0], showdown: true},
          players: [{}, {}, {folded: true}, {empty: true}], ...extra};
}

test("solo quien gana fichas, con el resultado confirmado por el servidor", () => {
  assert.deepStrictEqual(C.ganadores(mano()), [0]);
  assert.deepStrictEqual(C.ganadores(mano({status: "playing"})), []);          // mano en curso: nada
  assert.deepStrictEqual(C.ganadores(mano({result: null})), []);               // sin resultado: nada
});

test("nunca se celebra a quien pierde, se retiró o quedó eliminado", () => {
  const t = mano({result: {net: [-20, 30, 50, 10], showdown: false}, players: [{}, {}, {folded: true}, {out: true}]});
  assert.deepStrictEqual(C.ganadores(t), [1]);
});

test("bote repartido: todos los que ganan brillan", () => {
  assert.deepStrictEqual(C.ganadores(mano({result: {net: [30, 30, -60, 0]}})), [0, 1]);
});

test("se apaga sola tras la duración y no se reinicia al volver a pintar la mesa", () => {
  const memoria = {};
  assert.deepStrictEqual(C.celebracion(mano(), 1000, memoria), {0: 0});
  assert.deepStrictEqual(C.celebracion(mano(), 1800, memoria), {0: 800});      // mismo resultado: continúa
  assert.deepStrictEqual(C.celebracion(mano(), 1000 + C.DURACION_CELEBRACION, memoria), {});
  assert.deepStrictEqual(C.celebracion(mano({hand_number: 5}), 9000, memoria), {0: 0});  // otra mano: empieza
});

test("estado visual: clase ganador con desfase solo en el asiento que gana", () => {
  const estado = C.celebracion(mano(), 500, {});
  assert.deepStrictEqual(C.claseCelebracion(estado, 0), {clase: " ganador", estilo: ' style="--celebracion-desfase:-0ms"'});
  assert.deepStrictEqual(C.claseCelebracion(estado, 1), {clase: "", estilo: ""});
});

test("CSS: duración igual a la del código, sin tapar las cartas y con movimiento reducido", () => {
  const css = fs.readFileSync(path.join(SALA, "sala.css"), "utf8");
  const ms = Math.round(+css.match(/animation: brillo-ganador calc\(([\d.]+)s \* var\(--ritmo, 1\)\)/)[1] * 1000 * RITMO_MANO);
  assert.strictEqual(ms, C.DURACION_CELEBRACION);
  assert.match(css, /animation: brillo-ganador [^;]* 1 both/);                 // una sola vez, no infinita
  assert.match(css, /\.cartas\.ganador::before, \.cartas\.ganador::after \{[^}]*pointer-events: none/);
  const reducido = css.slice(css.indexOf("@media (prefers-reduced-motion: reduce) {  /* sin movimiento"));
  assert.match(reducido, /\.cartas\.ganador \.carta \{ animation: none;/);
  assert.match(reducido, /::after \{ content: none; animation: none; \}/);
});
