// Panel de acciones del turno. Uso: node --test tests/ui  (también lo lanza tests/test_hand_controls.py)
const test = require("node:test");
const assert = require("node:assert");
const path = require("node:path");

const SALA = path.join(__dirname, "..", "..", "poker_ai", "web", "static", "sala");
globalThis.tr = require(path.join(SALA, "i18n.js")).tr;  // como en el navegador: i18n.js se carga antes
const {turnoHTML, mensajeAccion, ledTiempo, esTodo, tonoSubida} = require(path.join(SALA, "acciones.js"));

function turno(extra) {
  return {legal: ["fold", "check", "all_in", "raise"], to_call: 0, min_raise: 20, max_raise: 0, hero_stack: 1000,
          pot: 30, pot_limit: false, my_seat: 0, players: [{bet: 0}], seconds_left: 8, turn_seconds: 10, action_id: 7, ...extra};
}
const acciones = html => [...html.matchAll(/data-accion="(\w+)"/g)].map(m => m[1]);
const grupo = html => html.match(/<div class="basicas"[^>]*>([\s\S]*?)<\/div>/)[1];

test("sin apuesta pendiente: Retirarse justo a la izquierda de Pasar, en el mismo grupo", () => {
  const html = turnoHTML(turno());
  assert.deepStrictEqual(acciones(grupo(html)), ["fold", "check"]);
  assert.deepStrictEqual(acciones(html).slice(0, 2), ["fold", "check"]);
  assert.ok(!acciones(html).includes("call"));
});

test("con apuesta pendiente: no hay Pasar; Retirarse va a la izquierda de Igualar", () => {
  const html = turnoHTML(turno({legal: ["fold", "call", "all_in", "raise"], to_call: 40}));
  assert.deepStrictEqual(acciones(grupo(html)), ["fold", "call"]);
  assert.ok(!acciones(html).includes("check"));
  assert.match(html, /Igualar 40/);
});

test("Retirarse solo aparece si el servidor lo permite", () => {
  const html = turnoHTML(turno({legal: ["check", "all_in"]}));
  assert.deepStrictEqual(acciones(grupo(html)), ["check"]);
});

test("el foco por defecto es Pasar/Igualar, nunca Retirarse", () => {
  for (const t of [turno(), turno({legal: ["fold", "call", "all_in"], to_call: 40})]) {
    const defecto = grupo(turnoHTML(t)).match(/<button[^>]*data-defecto[^>]*>/g);
    assert.strictEqual(defecto.length, 1);
    assert.ok(!defecto[0].includes('data-accion="fold"'));
  }
});

test("botones accesibles: etiqueta propia y type=button", () => {
  const html = turnoHTML(turno());
  assert.match(html, /data-accion="fold" aria-label="Retirarse: abandonar la mano"/);
  assert.match(html, /data-accion="check" data-defecto aria-label="Pasar sin apostar"/);
  for (const b of html.match(/<button[^>]*>/g)) assert.match(b, /type="button"/);
});

test("Retirarse manda exactamente fold, sin fichas, con el action_id del turno", () => {
  assert.deepStrictEqual(mensajeAccion("fold", turno(), "500"), {type: "action", action_id: 7, action: "fold", amount: 0});
  assert.deepStrictEqual(mensajeAccion("check", turno(), "500"), {type: "action", action_id: 7, action: "check", amount: 0});
  assert.strictEqual(mensajeAccion("raise", turno(), "120").amount, 120);
});

test("cuenta atrás: sin barra aparte; el LED de la placa sigue el tiempo que da el servidor", () => {
  const html = turnoHTML(turno({seconds_left: 7.2}));
  assert.match(html, /<span class="reloj" data-reloj>8<\/span>/);  // para el lector de pantalla
  assert.ok(!html.includes("barra-tiempo") && !html.includes("data-barra"));
  assert.match(ledTiempo({seconds_left: 5, turn_seconds: 10}), /data-barra aria-hidden="true" style="--resto:0\.500"/);
  assert.match(ledTiempo({seconds_left: 12, turn_seconds: 10}), /--resto:1\.000/);  // nunca pasa del total
  assert.match(ledTiempo({seconds_left: 0, turn_seconds: 10}), /--resto:0\.000/);
});

test("all-in: la marca del tope es un botón que sube la perilla al máximo; en el tope exacto se manda all_in, una vez", () => {
  const html = turnoHTML(turno());
  assert.ok(!acciones(html).includes("all_in"));  // la marca no juega: lleva la perilla arriba y se confirma con el botón dorado
  assert.match(html, /<button type="button" class="marca-todo" data-preset="1000" aria-label="All-in 1\.?000">All-in<\/button>/);
  assert.match(html, /id="subida-rango" min="20" max="1000"[^>]*aria-orientation="vertical"/);
  assert.match(html, /class="marca-todo"/);
  assert.deepStrictEqual(mensajeAccion("raise", turno(), "1000"), {type: "action", action_id: 7, action: "all_in", amount: 0});
  assert.deepStrictEqual(mensajeAccion("raise", turno(), "999"), {type: "action", action_id: 7, action: "raise", amount: 999});  // cerca no basta
  assert.ok(!esTodo(turno(), 999) && esTodo(turno(), 1000));
  // stack corto: el mínimo ya es todo, así que el botón nace como all-in
  assert.match(turnoHTML(turno({min_raise: 300, hero_stack: 300})), /class="btn accion confirmar todo"[^>]*>All-in 300/);
  // pot-limit: el tope es el bote, no tu stack; ahí no hay all-in
  const pl = turno({pot_limit: true, max_raise: 90});
  assert.ok(!esTodo(pl, 90));
  assert.strictEqual(mensajeAccion("raise", pl, "90").action, "raise");
  assert.ok(!turnoHTML(pl).includes("marca-todo"));
});

test("Sí a todo: iguala solo lo apostado ahora (call), nunca sube; desactivado sin nada que igualar", () => {
  const con = turnoHTML(turno({legal: ["fold", "call", "all_in", "raise"], to_call: 40}));
  const boton = con.match(/<button[^>]*class="[^"]*si-todo[^"]*"[^>]*>/)[0];
  assert.match(boton, /data-accion="call"/);
  assert.ok(!boton.includes("disabled"));
  assert.deepStrictEqual(mensajeAccion("call", turno({to_call: 40})), {type: "action", action_id: 7, action: "call", amount: 0});
  const sin = turnoHTML(turno()).match(/<button[^>]*class="[^"]*si-todo[^"]*"[^>]*>/)[0];
  assert.match(sin, /disabled/);
  assert.ok(!sin.includes("data-accion"));  // aunque se forzara el clic, no manda ninguna acción
  // sin fichas suficientes: la etiqueta dice lo que de verdad se iguala (el servidor lo convierte en all-in)
  assert.match(turnoHTML(turno({legal: ["fold", "call", "all_in"], to_call: 5000, hero_stack: 300})), /igualar lo apostado \(300 fichas\)/);
});

test("color del deslizador: granate hasta el 75 %, luego verde que se dora hasta el oro del all-in", () => {
  const t = turno();  // de 20 a 1000
  assert.strictEqual(tonoSubida(t, 20), "rgb(163,58,72)");
  assert.strictEqual(tonoSubida(t, 20 + 0.74 * 980), "rgb(163,58,72)");
  assert.strictEqual(tonoSubida(t, 20 + 0.75 * 980), "rgb(60,191,106)");
  assert.strictEqual(tonoSubida(t, 1000), "rgb(212,168,73)");
  assert.match(turnoHTML(t), /class="subida" style="--tono:rgb\(163,58,72\)"/);
});
