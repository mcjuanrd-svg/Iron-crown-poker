// Rueda de premios: el giro acaba siempre en la casilla que dijo el servidor. Uso: node --test tests/ui
const test = require("node:test");
const assert = require("node:assert");
const path = require("node:path");

const SALA = path.join(__dirname, "..", "..", "poker_ai", "web", "static", "sala");
globalThis.tr = require(path.join(SALA, "i18n.js")).tr;
const R = require(path.join(SALA, "rueda.js"));
const SEGMENTOS = [100, 5000, 250, 25000, 500, 1000000, 1000, 100000, 2500, 10000];  // wheel.SEGMENTS

test("cada premio del servidor tiene su sitio en la rueda medieval de 8 casillas; el JACKPOT, arriba bajo la espada", () => {
  assert.deepStrictEqual(Object.keys(R.CASILLAS_RUEDA).map(Number).sort((a, b) => a - b), [...SEGMENTOS].sort((a, b) => a - b));
  const casillas = new Set(Object.values(R.CASILLAS_RUEDA).map(([c]) => c));
  assert.deepStrictEqual([...casillas].sort((a, b) => a - b), [0, 45, 90, 135, 180, 225, 270, 315]);
  assert.deepStrictEqual(R.CASILLAS_RUEDA[1000000], [0, 0]);
});

test("la rueda se para en el premio del servidor, desde cualquier posición y con cualquier variación", () => {
  for (const chips of SEGMENTOS) {
    for (const actual of [0, 17, 359.9, 1800, 7253.4, -90]) {
      for (const azar of [0, 0.25, 0.5, 0.75, 0.9999]) {
        const fin = R.anguloFinal(chips, actual, azar);
        assert.strictEqual(R.premioEnPuntero(fin), chips, `${chips} desde ${actual} (azar ${azar})`);
        assert.ok(fin - actual >= R.VUELTAS_RUEDA * 360 && fin - actual < (R.VUELTAS_RUEDA + 1) * 360);
      }
    }
  }
});

test("el puntero nunca para sobre una barra: siempre a 7° o más de cualquier borde (y de la mitad, si la casilla lleva dos)", () => {
  for (const chips of SEGMENTOS) {
    for (const azar of [0, 0.5, 0.9999]) {
      const a = R.anguloPremio(chips, azar);
      const aBarra = Math.min(...[22.5, 67.5, 112.5, 157.5, 202.5, 247.5, 292.5, 337.5].map(b => Math.abs(((a - b + 540) % 360) - 180)));
      assert.ok(aBarra >= 7 - 1e-9, `${chips}: ${a}°`);
      const [centro, mitad] = R.CASILLAS_RUEDA[chips];
      if (mitad) assert.ok(Math.abs(a - centro) >= 7 - 1e-9, `${chips}: ${a}° junto a la mitad`);
    }
  }
});

test("la rueda es la imagen nueva (transparente) con la cifra de cada premio encima, girando con ella", () => {
  const html = R.ruedaHTML("es");
  assert.match(html, /<img class="rueda-img" src="\/sala\/rueda\/rueda-iron-crown\.webp" alt=""/);
  const cifras = [...html.matchAll(/<text[^>]*>([^<]+)<\/text>/g)].map(m => m[1]);
  for (const c of SEGMENTOS) assert.ok(cifras.includes(R.etiquetaPremio(c, "es")), c);
  assert.ok(cifras.includes("JACKPOT"));
  assert.match(html, /aria-hidden="true"/);   // el resultado se anuncia como texto, no por el dibujo
  const fs = require("node:fs");
  assert.ok(fs.statSync(path.join(SALA, "rueda", "rueda-iron-crown.webp")).size > 50_000);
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
  assert.match(R.celebracionPremioHTML({chips: 1000000}, "es"), /class="premio-jackpot">JACKPOT</);
  assert.doesNotMatch(R.celebracionPremioHTML({chips: 100000}, "es"), /premio-jackpot/);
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

test("tics de la rueda: uno por casilla, rápidos al principio y cada vez más espaciados, y el último al parar", () => {
  const curva = [.12, .72, .16, 1], n = 12, duracion = 4600;
  const tics = R.ticsRueda(5 * 360 + 90, n, duracion, curva);
  assert.ok(tics.length > 30 && tics.length <= 5 * n + 3, `${tics.length} tics`);
  const huecos = tics.slice(1).map((t, i) => t - tics[i]);
  assert.ok(huecos.every(h => h >= 28), "nunca más seguidos que 28 ms (no zumba)");
  assert.ok(huecos.at(-1) > 4 * huecos[0], "el final se frena");
  assert.ok(tics.at(-1) <= duracion && tics.at(-1) > duracion * .6, "el último cerca del final del giro");
  assert.deepStrictEqual(R.ticsRueda(0, n, duracion, curva), []);
});
