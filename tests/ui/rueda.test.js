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

test("la zona de la rueda no muestra tabla de premios ni probabilidades; la tabla está en Normas y avisos", () => {
  const fs = require("node:fs");
  const html = fs.readFileSync(path.join(SALA, "index.html"), "utf8");
  const tienda = html.slice(html.indexOf('aria-labelledby="t-rueda"'), html.indexOf('aria-labelledby="t-cosmeticos"'));
  assert.doesNotMatch(tienda, /<table|probabilidad|rueda-tabla/i);
  assert.match(tienda, /href="#\/normas"/);
  const normas = html.slice(html.indexOf('id="view-normas"'));
  assert.match(normas, /id="rueda-tabla"/);
  assert.match(normas, /data-i18n="rueda.nota_casillas"/);  // aviso: las casillas iguales no son igual de probables
});

test("celebración: título según el premio, cifra exacta y fuegos fuera del mensaje", () => {
  assert.deepStrictEqual([100, 4999, 5000, 99999, 100000, 1000000].map(c => R.nivelPremio(c).nivel),
                         ["normal", "normal", "grande", "grande", "enorme", "millon"]);
  const html = R.celebracionPremioHTML({chips: 25000}, "es");
  assert.match(html, /¡Gran premio!/);
  assert.match(html, /Has ganado/);
  assert.match(html, /data-cifra="25000">25\.000</);
  assert.match(html, /fichas virtuales/);
  assert.doesNotMatch(html, /[€$£]/);
  assert.strictEqual((html.match(/class="premio-fuego/g) || []).length, R.nivelPremio(25000).fuegos);
  assert.match(R.celebracionPremioHTML({chips: 1000000}, "es"), /¡EL MILLÓN!/);
  for (const f of R.posicionesFuegos(16)) {  // la tarjeta ocupa el centro: ningún fuego cae encima del texto
    assert.ok(Math.hypot(f.x - 50, (f.y - 50) / .9) >= 37, JSON.stringify(f));
    assert.ok(f.x >= 0 && f.x <= 100 && f.y >= 0 && f.y <= 100);
  }
});

test("la cifra sube desde 0 y acaba siempre en el premio exacto", () => {
  assert.strictEqual(R.cifraEnCurso(25000, 0), 0);
  assert.ok(R.cifraEnCurso(25000, .5) > 12500 && R.cifraEnCurso(25000, .5) < 25000);
  assert.strictEqual(R.cifraEnCurso(25000, 1), 25000);
  assert.strictEqual(R.cifraEnCurso(1000000, 7), 1000000);
});

test("la fanfarria del premio nunca suena más fuerte que el volumen elegido", () => {
  const A = require(path.join(SALA, "allin.js"));
  for (let t = 0; t < 3; t += .01) {
    const suma = A.FANFARRIA_PREMIO.filter(([, ini, dur]) => t >= ini && t < ini + dur).reduce((s, n) => s + (n[3] ?? 1), 0);
    assert.ok(suma <= 1 + 1e-9, `a los ${t.toFixed(2)} s suman ${suma}`);
  }
});
