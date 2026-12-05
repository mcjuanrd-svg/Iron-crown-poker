// Medidor de tu mano: 9 LED por colores y texto que dice lo mismo (no solo color). Uso: node --test tests/ui
const test = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const SALA = path.join(__dirname, "..", "..", "poker_ai", "web", "static", "sala");
globalThis.tr = require(path.join(SALA, "i18n.js")).tr;
const {medidorManoHTML} = require(path.join(SALA, "acciones.js"));

test("enciende tantos LED como diga el servidor, con sus tres colores", () => {
  const h = medidorManoHTML({made: "two_pair", draw: null, leds: 7});
  assert.strictEqual((h.match(/class="led /g) || []).length, 9);
  assert.strictEqual((h.match(/ on"/g) || []).length, 7);
  assert.deepStrictEqual([...h.matchAll(/class="led (\w+)/g)].map(m => m[1]),
    ["rojo", "rojo", "rojo", "naranja", "naranja", "naranja", "verde", "verde", "verde"]);
  assert.match(h, /Doble pareja/);
  assert.match(h, /aria-label="Tu mano: Doble pareja\. Fuerza 7 de 9\."/);
});

test("un proyecto sin jugada se nombra como proyecto, nunca como mano hecha", () => {
  assert.match(medidorManoHTML({made: "high_card", draw: "flush", leds: 5}), /medidor-texto[^>]*>Proyecto de color</);
  assert.match(medidorManoHTML({made: "pair", draw: "straight", leds: 6}), />Pareja \+ Proyecto de escalera</);
  assert.strictEqual(medidorManoHTML(null), "");  // fuera de la mano o retirado: nada
});
