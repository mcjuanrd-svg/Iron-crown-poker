// Sistema visual: movimiento reducido, contraste, foco y tamaños táctiles. Uso: node --test tests/ui
const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");

const SALA = path.join(__dirname, "..", "..", "poker_ai", "web", "static", "sala");
const CSS = fs.readFileSync(path.join(SALA, "sala.css"), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");

// Reglas de primer nivel y de @media: [{media, selectores, cuerpo}]
function reglas(css) {
  const out = [];
  const leer = (texto, media) => {
    let i = 0;
    while (i < texto.length) {
      const abre = texto.indexOf("{", i);
      if (abre < 0) break;
      const cabeza = texto.slice(i, abre).trim();
      let prof = 1, j = abre + 1;
      while (prof && j < texto.length) { if (texto[j] === "{") prof++; else if (texto[j] === "}") prof--; j++; }
      const cuerpo = texto.slice(abre + 1, j - 1);
      if (cabeza.startsWith("@media")) leer(cuerpo, cabeza);
      else if (!cabeza.startsWith("@keyframes")) out.push({media, selectores: cabeza.split(",").map(s => s.trim()), cuerpo});
      i = j;
    }
  };
  leer(css, "");
  return out;
}
const R = reglas(CSS);
const reducido = R.filter(r => /prefers-reduced-motion/.test(r.media || ""));
const paraTodos = R.filter(r => !/prefers-reduced-motion/.test(r.media || ""));

test("toda animación tiene su versión sin movimiento", () => {
  const anula = sel => reducido.some(r => r.selectores.includes(sel) && /animation:\s*none|display:\s*none|content:\s*none/.test(r.cuerpo));
  const faltan = [];
  let revisadas = 0;
  for (const r of paraTodos) {
    const m = r.cuerpo.match(/(?:^|;|\s)animation:\s*([^;]+)/);
    if (!m || /^none\b/.test(m[1].trim())) continue;
    for (const sel of r.selectores) { revisadas++; if (!anula(sel)) faltan.push(sel); }
  }
  assert.ok(revisadas >= 10, `solo se encontraron ${revisadas} animaciones: ¿falla el analizador?`);
  assert.deepStrictEqual(faltan, []);
});

test("las transiciones largas (giro, barra) se quitan con movimiento reducido", () => {
  const faltan = [];
  for (const r of paraTodos) {
    const m = r.cuerpo.match(/transition:\s*([^;]+)/);
    if (!m) continue;
    const largas = [...m[1].matchAll(/([\d.]+)s/g)].some(x => +x[1] >= 0.3) || /transform/.test(m[1]);
    if (!largas) continue;
    for (const sel of r.selectores)
      if (!reducido.some(x => x.selectores.includes(sel) && /transition:\s*none/.test(x.cuerpo))) faltan.push(sel);
  }
  assert.deepStrictEqual(faltan, []);
});

function lum(hex) {
  const v = hex.match(/\w\w/g).map(h => parseInt(h, 16) / 255).map(c => c <= .03928 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4);
  return .2126 * v[0] + .7152 * v[1] + .0722 * v[2];
}
const contraste = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + .05) / (y + .05); };
const token = n => CSS.match(new RegExp(`--${n}:\\s*(#[0-9a-f]{6})`, "i"))[1];

test("contraste AA de los textos sobre los paneles", () => {
  const fondos = ["navy-950", "navy-900", "navy-800"].map(token);
  for (const t of ["text", "text-2", "text-3", "gold-300", "gold-500", "danger", "ok", "gold-bright"])
    for (const f of fondos) assert.ok(contraste(token(t), f) >= 4.5, `${t} sobre ${f}: ${contraste(token(t), f).toFixed(2)}`);
  assert.ok(contraste("#1a1408", token("gold-600")) >= 4.5, "texto de los botones dorados");
  assert.ok(contraste("#121212", "#f1e9d8") >= 7 && contraste(token("red-card"), "#f1e9d8") >= 4.5, "valores de las cartas");
});

test("foco visible en botones, deslizadores, menús y desplegables", () => {
  for (const sel of [".btn:focus-visible", "summary:focus-visible", "input[type=range]:focus-visible", "select:focus-visible"])
    assert.ok(R.some(r => r.selectores.includes(sel) && /outline:\s*2px solid/.test(r.cuerpo)), sel);
  assert.ok(!/outline:\s*(none|0)\b/.test(CSS), "nadie quita el contorno de foco");
});

test("en móvil los controles miden al menos 44 px", () => {
  const movil = R.filter(r => /max-width:\s*640px/.test(r.media || ""));
  const alto = sel => movil.some(r => r.selectores.includes(sel) && /min-height:\s*44px/.test(r.cuerpo));
  for (const sel of [".btn", ".btn.small", "input[type=range]", "select"]) assert.ok(alto(sel), sel);
});

test("las recompensas nunca sugieren dinero real", () => {
  const i18n = require(path.join(SALA, "i18n.js"));
  const textos = Object.entries(i18n.TEXTOS.es).filter(([k]) => /^(bono|rueda|allin|fichas)\./.test(k)).map(([, v]) => v).join(" ");
  assert.ok(!/[€$£]|\b(EUR|USD|euros?|dólares?)\b/i.test(textos));
  assert.match(i18n.TEXTOS.es["fichas.insignia"], /virtuales/);
  const html = fs.readFileSync(path.join(SALA, "index.html"), "utf8");
  assert.strictEqual((html.match(/class="insignia-virtual"/g) || []).length, 2);  // bono diario y rueda
});

test("mesa al 88,5 % (75 % + 18 %), reacciones y eventos lado a lado, acciones debajo", () => {
  assert.ok(R.some(r => r.selectores.includes(".mesa") && !r.media && /width:\s*min\(88\.5%/.test(r.cuerpo) && /margin:[^;]*auto/.test(r.cuerpo)));
  assert.ok(R.some(r => r.selectores.includes(".mesa-paneles") && !r.media && /grid-template-columns:\s*1fr 1fr/.test(r.cuerpo)));
  assert.ok(R.some(r => r.selectores.includes(".mesa-paneles") && /max-width:\s*640px/.test(r.media) && /grid-template-columns:\s*1fr;/.test(r.cuerpo)));
  const html = fs.readFileSync(path.join(SALA, "index.html"), "utf8");
  const [paneles, chat, eventos, acciones] = ['class="mesa-paneles"', 'class="chat"', 'class="registro"', '<div class="panel-accion"'].map(s => html.indexOf(s));
  assert.ok(paneles > 0 && paneles < chat && chat < eventos && eventos < acciones, "orden: [reacciones | eventos] y luego acciones");
  assert.match(html.slice(eventos, acciones), /<\/div>\s*$/, "las acciones quedan fuera de la fila de paneles");
});

test("las reacciones muestran solo el icono pero conservan su texto para lectores y tooltip", () => {
  globalThis.traducir = require(path.join(SALA, "i18n.js")).traducir;
  const B = require(path.join(SALA, "reacciones.js"));
  for (const b of B.botonesReaccion("es").match(/<button[\s\S]*?<\/button>/g)) {
    const texto = b.match(/title="([^"]+)"/)[1];
    assert.match(b, new RegExp(`<span class="reaccion-texto">${texto.replace(/[?!¡¿]/g, ".")}</span>`));
  }
  assert.ok(R.some(r => r.selectores.includes(".reaccion .reaccion-texto") && /clip:/.test(r.cuerpo)));
  assert.ok(R.some(r => r.selectores.includes(".reaccion") && /pointer:\s*coarse/.test(r.media || "") && /44px/.test(r.cuerpo)));
});

test("salón del castillo: decorado sin texto, oculto a lectores y con el fuego quieto si se reduce el movimiento", () => {
  for (const f of ["salon.svg", "silla.svg"]) {
    const svg = fs.readFileSync(path.join(SALA, f), "utf8");
    assert.doesNotMatch(svg, /<text|<image|href="http/, f);  // ni rótulos ni imágenes de fuera
  }
  const html = fs.readFileSync(path.join(SALA, "index.html"), "utf8");
  assert.match(html, /<div class="salon-deco" aria-hidden="true">/);
  const lobby = html.slice(html.indexOf('<div class="lobby-deco" aria-hidden="true">'), html.indexOf('<header', html.indexOf('lobby-deco')));
  assert.strictEqual((lobby.match(/class="antorcha t\d"/g) || []).length, 2);  // salón del lobby
  assert.strictEqual((html.match(/class="antorcha t\d"/g) || []).length, 6);   // y las 4 de la mesa
  assert.match(html, /<svg class="tablero"[^>]*aria-hidden="true"/);
  assert.match(html, /stop-color: var\(--felt/);  // el paño sigue usando el fieltro elegido en la tienda
  assert.ok(reducido.some(r => r.selectores.includes(".antorcha .chispa") && /display:\s*none/.test(r.cuerpo)));
});
