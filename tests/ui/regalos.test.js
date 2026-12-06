// Regalos entre jugadores: catálogo, qué se anima y dibujo. Uso: node --test tests/ui
const test = require("node:test");
const assert = require("node:assert");
const path = require("node:path");

const SALA = path.join(__dirname, "..", "..", "poker_ai", "web", "static", "sala");
const G = require(path.join(SALA, "regalos.js"));
const {tr} = require(path.join(SALA, "i18n.js"));
const es = (k, v) => tr(k, v, "es"), en = (k, v) => tr(k, v, "en");

const regalo = (id, key = "beer") => ({id, key, from_seat: 0, to_seat: 2, from_name: "Ana", to_name: "Bea"});

test("al entrar no se repiten los regalos viejos; luego solo los nuevos y nunca más de los permitidos a la vez", () => {
  const memoria = {};
  assert.deepStrictEqual(G.nuevosRegalos({table_id: "t", gifts: [regalo(1), regalo(2)]}, memoria), []);
  assert.deepStrictEqual(G.nuevosRegalos({table_id: "t", gifts: [regalo(1), regalo(2), regalo(3)]}, memoria).map(g => g.id), [3]);
  assert.deepStrictEqual(G.nuevosRegalos({table_id: "t", gifts: [regalo(2), regalo(3)]}, memoria), []);  // repintado
  const lluvia = Array.from({length: 9}, (_, i) => regalo(10 + i));
  assert.strictEqual(G.nuevosRegalos({table_id: "t", gifts: lluvia}, memoria).length, G.REGALOS_A_LA_VEZ);
  assert.deepStrictEqual(G.nuevosRegalos({table_id: "t", gifts: [regalo(30, "<img>")]}, memoria), []);  // clave desconocida
  assert.deepStrictEqual(G.nuevosRegalos({table_id: "otra", gifts: [regalo(40)]}, memoria), []);  // otra mesa: primera vista
});

test("catálogo: tres categorías, cada regalo con nombre, sonido y efecto, en español e inglés", () => {
  assert.deepStrictEqual(G.CATEGORIAS, ["bebe", "divertido", "medieval"]);
  for (const r of G.REGALOS) {
    assert.ok(G.CATEGORIAS.includes(r.cat) && G.SONIDOS[r.sonido] && r.fx.length, r.key);
    for (const t of [es, en]) {
      assert.notStrictEqual(t(`regalo.${r.key}`), `regalo.${r.key}`, r.key);
      if (r.dice) assert.notStrictEqual(t(`regalo.${r.key}.dice`), `regalo.${r.key}.dice`, r.key);
    }
  }
  const html = G.catalogoHTML("medieval", false, es);
  assert.strictEqual((html.match(/data-regalo=/g) || []).length, 4);
  assert.strictEqual((html.match(/disabled/g) || []).length, 4);  // sin destinatario no se puede enviar
  assert.match(html, /aria-selected="true">Medievales/);
});

test("la animación sale del avatar de quien regala y acaba en el de quien recibe", () => {
  const html = G.regaloHTML(regalo(1, "goat"), {x: 100, y: 300}, {x: 400, y: 100}, es);
  assert.match(html, /--ox:-300px;--oy:200px;left:400px;top:100px/);
  assert.match(html, /G\.O\.A\.T\./);
  assert.strictEqual(G.anuncioRegalo(regalo(1), es), "Ana regala Jarra de cerveza a Bea");
});
