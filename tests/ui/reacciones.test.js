// Reacciones e idiomas. Uso: node --test tests/ui  (también lo lanza tests/test_hand_controls.py)
const test = require("node:test");
const assert = require("node:assert");
const path = require("node:path");

const SALA = path.join(__dirname, "..", "..", "poker_ai", "web", "static", "sala");
const i18n = require(path.join(SALA, "i18n.js"));
Object.assign(globalThis, {traducir: i18n.traducir, tr: i18n.tr});  // en el navegador son globales
const R = require(path.join(SALA, "reacciones.js"));

test("elección de idioma: guardado, luego navegador, luego el idioma de origen", () => {
  assert.strictEqual(i18n.elegirIdioma("fr", ["de-DE"]), "fr");
  assert.strictEqual(i18n.elegirIdioma("xx", ["de-DE", "en"]), "de");         // guardado que no existe: se ignora
  assert.strictEqual(i18n.elegirIdioma(null, ["en-GB"]), "en");                // región: se usa el idioma base
  assert.strictEqual(i18n.elegirIdioma(null, ["ja-JP", "PT-br"]), "pt");       // el primero que tengamos
  assert.strictEqual(i18n.elegirIdioma(null, ["ja", "zh"]), i18n.FUENTE);      // ninguno: origen
  assert.strictEqual(i18n.elegirIdioma(undefined, undefined), i18n.FUENTE);
  assert.strictEqual(i18n.elegirIdioma("__proto__", []), i18n.FUENTE);        // nada raro del objeto de textos
});

test("cada destinatario ve la misma clave en su idioma", () => {
  const m = {key: "good_luck", name: "Ana"};
  assert.match(R.lineaReaccion(m, "en"), /<span lang="en">Good luck!<\/span>/);
  assert.match(R.lineaReaccion(m, "de"), /<span lang="de">Viel Glück!<\/span>/);
  assert.match(R.lineaReaccion(m, "es"), /<span lang="es">¡Suerte!<\/span>/);
});

test("todas las reacciones existen en el idioma de origen", () => {
  for (const [clave] of R.REACCIONES) assert.ok(i18n.TEXTOS[i18n.FUENTE][`reaccion.${clave}`], clave);
});

test("traducción que falta: se usa el idioma de origen y se marca con su lang", () => {
  i18n.TEXTOS.zz = {"reaccion.good_hand": "Zz mano"};  // idioma a medias, solo para la prueba
  try {
    assert.deepStrictEqual(R.textoReaccion("good_hand", "zz"), {texto: "Zz mano", idioma: "zz"});
    assert.deepStrictEqual(R.textoReaccion("thanks", "zz"), {texto: "¡Gracias!", idioma: "es"});
    assert.match(R.lineaReaccion({key: "thanks", name: "Ana"}, "zz"), /<span lang="es">¡Gracias!<\/span>/);
  } finally {
    delete i18n.TEXTOS.zz;
  }
});

test("clave desconocida o idioma inexistente: nunca se rompe ni muestra la clave cruda", () => {
  assert.deepStrictEqual(R.textoReaccion("no_existe", "en"), {texto: "(reacción)", idioma: "es"});
  assert.strictEqual(R.textoReaccion("thanks", "klingon").texto, "¡Gracias!");
  assert.strictEqual(R.textoReaccion("constructor", "__proto__").texto, "(reacción)");  // claves heredadas: no
});

test("los nombres se escapan; la reacción no puede inyectar HTML", () => {
  const html = R.lineaReaccion({key: "<img src=x onerror=alert(1)>", name: "<b>Eva</b>"}, "es");
  assert.ok(!html.includes("<img") && !html.includes("<b>"));
  assert.match(html, /&lt;b&gt;Eva&lt;\/b&gt;/);
});

test("botones: uno por reacción, type=button, icono decorativo y lang correcto", () => {
  const html = R.botonesReaccion("it");
  const claves = [...html.matchAll(/data-reaccion="(\w+)"/g)].map(m => m[1]);
  assert.deepStrictEqual(claves, R.REACCIONES.map(([c]) => c));
  for (const b of html.match(/<button[^>]*>/g)) {
    assert.match(b, /type="button"/);
    assert.match(b, /lang="it"/);
  }
  assert.match(html, /<span class="icono" aria-hidden="true">/);
  assert.match(html, /Ben giocato!/);
});

test("al servidor solo va la clave estable, nunca el texto traducido", () => {
  assert.deepStrictEqual(R.mensajeReaccion("well_played"), {type: "reaction", key: "well_played"});
});

test("16 reacciones sin repetir clave ni icono, y traducidas en todos los idiomas", () => {
  assert.strictEqual(R.REACCIONES.length, 16);
  assert.strictEqual(new Set(R.REACCIONES.map(([c]) => c)).size, 16);
  assert.strictEqual(new Set(R.REACCIONES.map(([, i]) => i)).size, 16);
  for (const idioma of Object.keys(i18n.TEXTOS))
    for (const [clave] of R.REACCIONES) assert.ok(i18n.TEXTOS[idioma][`reaccion.${clave}`], `${idioma}: ${clave}`);
});
