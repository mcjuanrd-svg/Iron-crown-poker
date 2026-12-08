// Salas Cash con arte propio: el salón se agranda alrededor de la mesa y las llamas siguen a sus antorchas.
const test = require("node:test");
const assert = require("node:assert");
const path = require("node:path");

const S = require(path.join(__dirname, "..", "..", "poker_ai", "web", "static", "sala", "salas.js"));

test("las antorchas se alejan del centro de la mesa tanto como se agrandan los muros", () => {
  const s = {mesa: [0, 0, 200, 100], muros: 1.5, fuegos: [[100, 50], [0, 0], [300, 50]]};
  assert.deepStrictEqual(S.fuegosEnMuros(s), [[100, 50], [-50, -25], [400, 50]]);
  assert.match(S.fuegosSalaHTML(s), /--s:1.5;/);
});

test("cada sala trae sus medidas y su imagen de muros", () => {
  for (const [id, s] of Object.entries(S.SALAS_ARTE)) {
    assert.ok(s.muros >= 1, id);
    assert.match(S.estiloSala(s), /--muros:url\(\/sala\/cash\/salas\/[a-z-]+-muros\.webp\)/);
  }
});
