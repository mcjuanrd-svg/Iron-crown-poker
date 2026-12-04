// Bono diario: lo que se muestra sale de lo que decide el servidor. Uso: node --test tests/ui
const test = require("node:test");
const assert = require("node:assert");
const path = require("node:path");

const SALA = path.join(__dirname, "..", "..", "poker_ai", "web", "static", "sala");
globalThis.tr = require(path.join(SALA, "i18n.js")).tr;
const B = require(path.join(SALA, "bono.js"));
const fmt = n => Number(n).toLocaleString("es-ES");
const local = d => d.toISOString().slice(11, 16) + " UTC";

test("disponible: botón activo con la cantidad", () => {
  const e = B.estadoBono({daily_available: true, daily_amount: 5000, daily_next_at: "2026-12-04T10:00:00+00:00",
                          server_now: "2026-12-04T10:00:00+00:00"}, fmt, local);
  assert.strictEqual(e.activo, true);
  assert.strictEqual(e.boton, `Recoger bono diario (+${fmt(5000)})`);
});

test("recogido: botón apagado y próxima hora con lo que falta según el reloj del servidor", () => {
  const f = {daily_available: false, daily_amount: 5000, daily_next_at: "2026-12-05T00:00:00+00:00",
             server_now: "2026-12-04T18:47:30+00:00"};
  const e = B.estadoBono(f, fmt, local);
  assert.strictEqual(e.activo, false);
  assert.strictEqual(e.texto, "Próximo bono: 00:00 UTC (en 5 h 13 min).");
  assert.deepStrictEqual(B.faltaBono({...f, server_now: "2026-12-05T00:00:00+00:00"}), {h: 0, min: 0});  // nunca negativo
});

test("resultado: recibido o ya recogido (reintento seguro, sin error)", () => {
  assert.strictEqual(B.resultadoBono({credited: true, amount: 5000}, fmt), `Bono diario recibido: +${fmt(5000)} fichas virtuales.`);
  assert.strictEqual(B.resultadoBono({credited: false, daily_next_at: "2026-12-05T00:00:00+00:00"}, fmt, local),
                     "Ya recogiste el bono de hoy. El próximo, a partir de 00:00 UTC.");
});
