// Intro de arranque: la barra sigue tareas reales, el vídeo es el original y los avisos y términos están traducidos.
const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const {EDAD_MINIMA, progresoIntro, seguirCarga} = require("../../poker_ai/web/static/sala/intro.js");
const {TEXTOS, tr} = require("../../poker_ai/web/static/sala/i18n.js");

const SALA = path.join(__dirname, "..", "..", "poker_ai", "web", "static", "sala");

test("la barra solo avanza cuando termina una tarea, también si falla", async () => {
  let fin;
  const lenta = new Promise(r => { fin = r; });
  const vistos = [];
  const hecho = seguirCarga([Promise.resolve(), Promise.reject(new Error("red")), lenta], (h, t) => vistos.push(progresoIntro(h, t)));
  await new Promise(r => setTimeout(r, 0));
  assert.deepStrictEqual(vistos, [33, 67]);  // la lenta sigue pendiente: nada de 100 todavía
  fin();
  await hecho;
  assert.deepStrictEqual(vistos, [33, 67, 100]);
  assert.strictEqual(progresoIntro(0, 0), 100);
});

test("el vídeo es el original, con fotograma fijo, y no arranca solo (movimiento reducido lo decide sala.js)", () => {
  const html = fs.readFileSync(path.join(SALA, "index.html"), "utf8");
  const video = html.match(/<video[^>]*>[\s\S]*?<\/video>/)[0];
  assert.match(video, /muted/);
  assert.doesNotMatch(video, /autoplay/);
  for (const f of [...video.matchAll(/(?:poster|src)="\/sala\/([^"]+)"/g)].map(m => m[1]))
    assert.ok(fs.existsSync(path.join(SALA, f)), f);
  assert.ok(html.indexOf('src="/sala/intro.js"') < html.indexOf('src="/sala/sala.js"'));
});

test("avisos y términos en cada idioma con la edad configurable", () => {
  for (const idioma of ["es", "en"]) {
    for (const k of ["intro.edad", "intro.bots", "intro.acepta", "intro.terminos", "intro.cargando", "terminos.titulo", "terminos.cerrar"])
      assert.ok(TEXTOS[idioma][k], `${idioma} ${k}`);
    for (let i = 1; i <= 8; i++) assert.ok(TEXTOS[idioma][`terminos.t${i}`] && TEXTOS[idioma][`terminos.p${i}`], `${idioma} ${i}`);
    assert.ok(tr("intro.edad", {edad: EDAD_MINIMA}, idioma).includes(String(EDAD_MINIMA)));
    assert.ok(tr("terminos.p2", {edad: 21}, idioma).includes("21"));
  }
  assert.strictEqual(tr("intro.edad", {edad: 18}, "en"), "18+ only");
});
