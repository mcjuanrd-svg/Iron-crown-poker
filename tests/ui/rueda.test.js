// Rueda de premios: el giro acaba siempre en la casilla que dijo el servidor. Uso: node --test tests/ui
const test = require("node:test");
const assert = require("node:assert");
const path = require("node:path");

const SALA = path.join(__dirname, "..", "..", "poker_ai", "web", "static", "sala");
globalThis.tr = require(path.join(SALA, "i18n.js")).tr;
const R = require(path.join(SALA, "rueda.js"));
const SEGMENTOS = [100, 5000, 250, 25000, 500, 1000000, 1000, 100000, 2500, 10000];  // wheel.SEGMENTS

test("la rueda se detiene en la casilla del servidor, desde cualquier posición", () => {
  const n = SEGMENTOS.length;
  for (const actual of [0, 17, 359.9, 1800, 7253.4, -90]) {
    for (let i = 0; i < n; i++) {
      const fin = R.anguloFinal(i, n, actual);
      assert.strictEqual(R.casillaEnPuntero(fin, n), i, `casilla ${i} desde ${actual}`);
      assert.ok(fin - actual >= R.VUELTAS_RUEDA * 360 && fin - actual < (R.VUELTAS_RUEDA + 1) * 360);
    }
  }
});

test("el puntero cae en el centro de la casilla, no en un borde", () => {
  const n = SEGMENTOS.length, paso = 360 / n;
  for (let i = 0; i < n; i++) {
    const fin = R.anguloFinal(i, n, 0);
    assert.strictEqual(R.casillaEnPuntero(fin + paso * 0.49, n), i);
    assert.strictEqual(R.casillaEnPuntero(fin - paso * 0.49, n), i);
  }
});

test("el dibujo pone cada premio en su casilla, en el orden del servidor", () => {
  const svg = R.ruedaSVG(SEGMENTOS, "es");
  assert.strictEqual((svg.match(/<path class="porcion/g) || []).length, SEGMENTOS.length);
  const etiquetas = [...svg.matchAll(/<text[^>]*>([^<]+)<\/text>/g)].map(m => m[1]);
  assert.deepStrictEqual(etiquetas, SEGMENTOS.map(c => R.etiquetaPremio(c, "es")));
  assert.match(svg, /class="porcion joya"/);  // el millón se distingue
  assert.match(svg, /aria-hidden="true"/);   // el resultado se anuncia como texto, no por el dibujo
});

test("tabla de probabilidades, estado y resultado", () => {
  const html = R.tablaProbabilidades([{chips: 100, probability: 0.4}, {chips: 1000000, probability: 0.00001}], "es");
  assert.match(html, /40\s%/);  // espacio de no separación, como escribe Intl en español
  assert.match(html, /0,001\s%/);
  assert.strictEqual(R.estadoRueda({available: true}).activo, true);
  const e = R.estadoRueda({available: false, next_at: "2026-12-04T14:00:00+00:00", server_now: "2026-12-04T12:30:00+00:00"},
                          d => d.toISOString().slice(11, 16));
  assert.deepStrictEqual(e, {activo: false, texto: "Próxima tirada: 14:00 (en 1 h 30 min)."});
  assert.match(R.resultadoRueda({chips: 25000}, "es"), /^Has ganado 25\.000 fichas virtuales\.$/);
});
