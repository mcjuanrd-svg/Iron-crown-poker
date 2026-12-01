/* POKER AI TRAINER: panel. Todo lo que se muestra sale de la API del motor. */
const $ = s => document.querySelector(s);
const BB = 10;
const KIND_LABEL = {mandatory: "Obligatoria", preference: "Preferencia", experimental: "Experimental"};
const EXAMPLES = [
  "Cuando tenga una pareja de ases quiero que juegues agresivamente.",
  "Cuando esté en posición de ciega pequeña y tenga cartas débiles, quiero que seas conservador.",
  "Cuando detectes que un rival apuesta demasiado frecuentemente, quiero que estudies la posibilidad de explotar esa tendencia.",
  "Si estoy en posición inicial, ser más conservador.",
  "Nunca vayas all-in con cartas débiles",
];
let META = null;

async function api(path, {method = "GET", body} = {}) {
  const write = method !== "GET";  // el servidor exige JSON en toda petición que cambia datos
  const res = await fetch(path, {method, headers: write ? {"Content-Type": "application/json"} : {},
    body: write ? JSON.stringify(body || {}) : undefined});
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `Error ${res.status}`);
  return data;
}

function card(c, extra = "") {
  const red = /[♥♦]/.test(c);
  return `<span class="pcard ${red ? "red" : ""} ${extra}">${esc(c)}</span>`;
}
const cards = list => `<span class="cards">${(list || []).map(c => card(c)).join("")}</span>`;
const splitCards = s => (s || "").split(" ").filter(Boolean);
const pct = (v, d = 1) => v == null ? "—" : (v * 100).toFixed(d) + "%";
const num = (v, d = 1) => v == null ? "—" : fmtNum(v, d);
const fmtDate = s => s ? new Date(s.replace(" ", "T") + "Z").toLocaleString("es") : "";

function message(el, text, kind = "good") {
  el.innerHTML = `<div class="msg ${kind}">${esc(text)}</div>`;
}

async function guarded(btn, fn) {
  btn.disabled = true;
  try { await fn(); } finally { btn.disabled = false; }
}

// ------------------------------------------------------------ navegación
const loaders = {};
function show(section) {
  if (!loaders[section]) section = "panel";
  if (section !== "mesa") clearTimeout(livePollTimer);
  document.querySelectorAll(".view").forEach(v => { v.hidden = v.id !== section; });
  document.querySelectorAll(".sidebar a").forEach(a => a.classList.toggle("active", a.dataset.section === section));
  loaders[section]().catch(err => console.error(err));
}
addEventListener("hashchange", () => show(location.hash.slice(1)));

// ------------------------------------------------------------ trabajos en segundo plano
let jobTimer = null, jobHandlers = {};
async function pollJob() {
  const job = await api("/api/job");
  const box = $("#job");
  if (job.status === "running") {
    box.innerHTML = `<strong>${esc(job.kind)}</strong><br>${esc(job.message)}<div class="progress"><div style="width:${(job.progress * 100).toFixed(0)}%"></div></div>`;
    jobTimer = setTimeout(pollJob, 700);
    return;
  }
  box.innerHTML = job.status === "idle" ? "" : job.status === "error"
    ? `<span class="status critical">Error en ${esc(job.kind)}</span><br>${esc(job.error)}`
    : `<span class="status good">${esc(job.kind)} terminado</span>`;
  const handler = jobHandlers[job.id];
  if (handler) { delete jobHandlers[job.id]; handler(job); }
  refreshBadge();
}
function watchJob(id, handler) {
  jobHandlers[id] = handler;
  clearTimeout(jobTimer);
  pollJob();
}

async function refreshBadge() {
  const o = await api("/api/overview");
  const b = $("#badge-proposals");
  b.hidden = !o.proposals_pending;
  b.textContent = o.proposals_pending;
}

// ------------------------------------------------------------ 1. panel principal
loaders.panel = async () => {
  const [o, st] = await Promise.all([api("/api/overview"), api("/api/stats")]);
  const kpi = (label, value, sub = "") => `<div class="kpi"><div class="label">${esc(label)}</div><div class="value">${esc(value)}</div><div class="sub">${esc(sub)}</div></div>`;
  $("#panel-kpis").innerHTML = [
    kpi("Estado de la IA", o.status, `Conflictos: ${({ask: "preguntar", priority: "prioridad", newest: "más reciente"})[o.policy]}`),
    kpi("Reglas activas", o.rules_active, `${o.rules_total} en total · ${o.instructions} instrucciones`),
    kpi("Manos analizadas", o.analyzed, `${o.decisions} decisiones · ${o.errors} errores`),
    kpi("Manos simuladas", o.simulated_hands.toLocaleString("es"), o.simulated_hands ? `${num(o.simulated_ev_bb100)} BB/100 (EV)` : "aún ninguna"),
    kpi("Entrenamiento Q", o.training_hands.toLocaleString("es"), `${o.q_states} estados aprendidos`),
    kpi("Propuestas pendientes", o.proposals_pending, `${o.proposals_accepted} aceptadas`),
  ].join("");
  evolutionChart($("#panel-evolution"), st.evolution, 200);
  const le = o.last_evaluation;
  $("#panel-learning").innerHTML = `
    <table class="table"><tbody>
      <tr><td>Manos de entrenamiento autónomo</td><td class="num">${o.training_hands.toLocaleString("es")}</td></tr>
      <tr><td>Situaciones distintas aprendidas (tabla Q)</td><td class="num">${o.q_states}</td></tr>
      <tr><td>Última evaluación</td><td class="num">${le ? `${esc(le.label)}: ${num(le.ev_bb100)} BB/100 en ${le.hands} manos` : "—"}</td></tr>
      <tr><td>Propuestas aceptadas / pendientes</td><td class="num">${o.proposals_accepted} / ${o.proposals_pending}</td></tr>
      <tr><td>Rentabilidad simulada (real)</td><td class="num">${num(o.simulated_bb100)} BB/100</td></tr>
    </tbody></table>
    <p class="muted small">${o.training_hands ? "" : "Lanza un entrenamiento desde el Simulador para que la IA empiece a aprender por su cuenta."}</p>`;
};

function evolutionChart(el, evo, height = 240) {
  lineChart(el, {
    xLabel: "mano", height,
    yFormat: v => fmtNum(v, 0) + " bb",
    series: [
      {name: "EV ajustado", color: "var(--series-1)", points: evo.map(p => ({x: p.hand, y: p.ev_bb}))},
      {name: "Resultado real", color: "var(--series-2)", points: evo.map(p => ({x: p.hand, y: p.real_bb}))},
    ],
  });
}

// ------------------------------------------------------------ 2. entrenador
$("#teach-examples").innerHTML = EXAMPLES.map(e => `<button type="button" class="chip">${esc(e)}</button>`).join("");
$("#teach-examples").addEventListener("click", e => {
  if (e.target.classList.contains("chip")) $("#teach-text").value = e.target.textContent;
});
$("#teach-form").addEventListener("submit", e => {
  e.preventDefault();
  guarded(e.submitter, async () => {
    const out = $("#teach-result");
    try {
      const r = await api("/api/teach", {method: "POST", body: {
        text: $("#teach-text").value, priority: +$("#teach-priority").value,
        kind: $("#teach-kind").value || null, force: $("#teach-force").checked}});
      message(out, r.message, {saved: r.conflicts.length ? "warning" : "good", ambiguous: "warning", conflict: "critical"}[r.status]);
      if (r.status === "saved") { $("#teach-text").value = ""; $("#teach-force").checked = false; }
      await loaders.entrenador();
    } catch (err) { message(out, err.message, "critical"); }
  });
});
$("#policy").addEventListener("change", async e => {
  await api("/api/policy", {method: "POST", body: {policy: e.target.value}});
});

loaders.entrenador = async () => {
  const data = await api("/api/rules");
  $("#policy").value = data.policy;
  const byId = Object.fromEntries(data.rules.map(r => [r.id, r]));
  $("#rules-conflicts").innerHTML = data.conflicts.length
    ? `<div class="msg warning">Reglas que se contradicen:\n${data.conflicts.map(([a, b]) => `#${a} ${byId[a].name}  ↔  #${b} ${byId[b].name}`).map(esc).join("\n")}</div>` : "";
  const t = $("#rules-table");
  if (!data.rules.length) { t.innerHTML = `<tr><td class="empty">Aún no has enseñado ninguna regla.</td></tr>`; return; }
  t.innerHTML = `<thead><tr><th>#</th><th>Regla</th><th>Tipo</th><th>Prioridad</th><th>Activa</th><th class="num">Aplicada</th><th class="num">Resultado</th><th>Creada</th><th></th></tr></thead><tbody>${
    data.rules.map(r => `<tr data-id="${r.id}">
      <td>${r.id}</td>
      <td><strong>${esc(r.name)}</strong><br><span class="muted small">${esc(r.description)}</span></td>
      <td><span class="tag ${r.kind}">${KIND_LABEL[r.kind]}</span></td>
      <td><input type="number" min="1" max="10" value="${r.priority}" data-field="priority" aria-label="Prioridad"></td>
      <td><input type="checkbox" ${r.active ? "checked" : ""} data-field="active" aria-label="Activa"></td>
      <td class="num">${r.times_applied}</td>
      <td class="num">${r.times_applied ? fmtNum(r.result_chips / BB, 1) + " bb" : "—"}</td>
      <td class="small muted">${fmtDate(r.created_at)}</td>
      <td><button class="btn small danger" data-delete>Borrar</button></td></tr>`).join("")}</tbody>`;
};
$("#rules-table").addEventListener("change", async e => {
  const field = e.target.dataset.field, id = e.target.closest("tr")?.dataset.id;
  if (!field || !id) return;
  const value = field === "active" ? e.target.checked : +e.target.value;
  try { await api(`/api/rules/${id}`, {method: "POST", body: {[field]: value}}); }
  catch (err) { alert(err.message); }
  loaders.entrenador();
});
$("#rules-table").addEventListener("click", async e => {
  if (!e.target.matches("[data-delete]")) return;
  const id = e.target.closest("tr").dataset.id;
  if (!confirm(`¿Borrar la regla #${id}? La instrucción original seguirá en la memoria.`)) return;
  await api(`/api/rules/${id}`, {method: "DELETE"});
  loaders.entrenador();
});

// ------------------------------------------------------------ 3. cerebro
loaders.cerebro = async () => {};
$("#brain-form").addEventListener("submit", e => {
  e.preventDefault();
  guarded(e.submitter, async () => {
    const out = $("#brain-result");
    out.innerHTML = `<div class="card empty">Calculando equity, outs y EV…</div>`;
    try {
      const d = await api("/api/analyze", {method: "POST", body: {
        hole: $("#b-hole").value, board: $("#b-board").value, position: $("#b-position").value,
        players: +$("#b-players").value, pot: +$("#b-pot").value, to_call: +$("#b-call").value,
        stack: +$("#b-stack").value, history: $("#b-history").value,
        opponents: $("#b-opponent").value === "normal" ? [] : [$("#b-opponent").value],
        iterations: +$("#b-iter").value}});
      renderDecision(out, d);
    } catch (err) { out.innerHTML = `<div class="msg critical">${esc(err.message)}</div>`; }
  });
});

function renderDecision(out, d) {
  const changed = d.best.action !== d.math_best.action;
  const evItems = d.options.map(o => ({label: o.action + (o.amount ? ` ${o.amount}` : ""), value: o.ev,
    note: `Riesgo ${o.risk_label}${o.bonus ? ` · reglas ${fmtNum(o.bonus, 1)}` : ""}`}));
  out.innerHTML = `
    <div class="card">
      <div class="decision">
        <div>${cards(d.hole)} <span class="muted">sobre</span> ${d.board.length ? cards(d.board) : "<span class='muted'>preflop</span>"}</div>
        <div><div class="muted small">DECISIÓN RECOMENDADA</div><div class="action">${esc(d.best.action)}${d.best.amount ? ` <span class="muted">${d.best.amount}</span>` : ""}</div></div>
        <div class="meta">Recomendación matemática: <strong>${esc(d.math_best.action)}</strong>${changed ? " · <span class='status warning'>cambiada por tus reglas</span>" : ""}<br>Fase: ${esc(d.street)}</div>
      </div>
    </div>
    <div class="grid-auto">
      <div class="card"><h2>Matemática</h2>
        <div class="small muted">Equity estimada ${pct(d.equity)} · la línea marca las pot odds (${pct(d.pot_odds)})</div>
        <div class="meter" role="img" aria-label="Equity ${pct(d.equity)}, pot odds ${pct(d.pot_odds)}"><div class="fill" style="width:${d.equity * 100}%"></div><div class="mark" style="left:${d.pot_odds * 100}%"></div></div>
        <table class="table"><tbody>
          <tr><td>Equity</td><td class="num">${pct(d.equity)}</td></tr>
          <tr><td>Pot odds</td><td class="num">${pct(d.pot_odds)}</td></tr>
          ${d.outs && d.outs.improve != null ? `<tr><td>Outs (color / escalera)</td><td class="num">${d.outs.improve} (${d.outs.flush} / ${d.outs.straight})</td></tr>
          <tr><td>Probabilidad de mejorar</td><td class="num">${pct(d.draw_probability)}</td></tr>` : ""}
          <tr><td>EV de la decisión</td><td class="num">${num(d.best.ev)} fichas</td></tr>
          <tr><td>Riesgo</td><td class="num">${esc(d.best.risk_label)}</td></tr>
        </tbody></table></div>
      <div class="card"><h2>EV de cada acción</h2><div id="brain-ev"></div></div>
    </div>
    <div class="card"><h2>Explicación</h2><p>${esc(d.explanation)}</p>
      ${d.rules_applied.length ? `<p>${d.rules_applied.map(r => `<span class="tag">#${r.id} ${esc(r.name)} · ${esc(r.kind)}</span>`).join(" ")}</p>` : `<p class="muted small">Ninguna regla del entrenador aplica en esta situación.</p>`}
      <h2>Opciones evaluadas</h2>
      <div class="table-wrap"><table class="table"><thead><tr><th>Acción</th><th class="num">Fichas</th><th class="num">EV</th><th class="num">Ajuste reglas</th><th>Riesgo</th><th>Por qué</th></tr></thead><tbody>
        ${d.options.map(o => `<tr><td><strong>${esc(o.action)}</strong></td><td class="num">${o.amount}</td><td class="num">${num(o.ev)}</td><td class="num">${o.bonus ? num(o.bonus) : "—"}</td><td>${esc(o.risk_label)}</td><td class="small">${esc(o.reason)}</td></tr>`).join("")}
      </tbody></table></div>
      <form id="error-form" class="row" style="margin-top:12px">
        <label style="flex:3">¿Crees que la decisión es un error? <input id="error-note" placeholder="Explica por qué (opcional)"></label>
        <button class="btn" type="submit">Marcar como error</button>
      </form>
      <div id="error-result"></div>
    </div>`;
  barChart($("#brain-ev"), evItems, {format: v => fmtNum(v, 1), unit: " fichas"});
  $("#error-form").addEventListener("submit", async e => {
    e.preventDefault();
    await api(`/api/decisions/${d.decision_id}/error`, {method: "POST", body: {note: $("#error-note").value}});
    message($("#error-result"), "Guardado en Errores detectados.", "good");
  });
}

// ------------------------------------------------------------ 4. simulador
const RIVAL_DEFAULT = ["conservador", "agresivo", "muy agresivo", "pasivo", "impredecible", "farolero"];
function renderRivals() {
  const n = Math.min(9, Math.max(2, +$("#s-players").value || 2)) - 1;
  const box = $("#s-rivals");
  const old = [...box.querySelectorAll("select")].map(s => s.value);
  box.innerHTML = Array.from({length: n}, (_, i) => `<label>Rival ${i + 1}<select>${
    META.profiles.map(p => `<option ${p.key === (old[i] || RIVAL_DEFAULT[i % 6]) ? "selected" : ""}>${esc(p.key)}</option>`).join("")}</select></label>`).join("");
}
$("#s-players").addEventListener("input", renderRivals);

$("#sim-form").addEventListener("submit", e => {
  e.preventDefault();
  guarded(e.submitter, async () => {
    const out = $("#sim-result");
    try {
      const {job} = await api("/api/simulate", {method: "POST", body: {
        players: +$("#s-players").value, hands: +$("#s-hands").value, seed: +$("#s-seed").value,
        iterations: +$("#s-iter").value, opponents: [...$("#s-rivals").querySelectorAll("select")].map(s => s.value)}});
      out.innerHTML = `<div class="card empty">Simulando… el progreso aparece en la barra lateral.</div>`;
      watchJob(job, j => j.status === "done" ? renderSimulation(out, j.result) : message(out, j.error, "critical"));
    } catch (err) { message(out, err.message, "critical"); }
  });
});

function renderSimulation(out, r) {
  out.innerHTML = `
    <div class="card"><h2>Resultado de la mesa</h2>
      <div class="table-wrap"><table class="table"><thead><tr><th>Jugador</th><th class="num">Manos</th><th class="num">% victorias</th><th class="num">Fichas</th><th class="num">BB/100</th><th class="num">EV BB/100</th><th class="num">VPIP</th><th class="num">PFR</th><th class="num">3-bet</th><th class="num">Faroles</th><th>La IA lo ve como</th></tr></thead><tbody>
      ${r.players.map(p => `<tr><td><strong>${esc(p.name)}</strong></td><td class="num">${p.manos}</td><td class="num">${pct(p.victorias, 0)}</td><td class="num">${fmtNum(p.fichas, 0)}</td><td class="num">${num(p.bb100)}</td><td class="num">${num(p.ev_bb100)}</td><td class="num">${pct(p.vpip, 0)}</td><td class="num">${pct(p.pfr, 0)}</td><td class="num">${pct(p["3bet"], 0)}</td><td class="num">${pct(p.faroles, 0)}</td><td>${esc(r.inferred[p.name] || "")}</td></tr>`).join("")}
      </tbody></table></div>
      <p class="muted small">EV BB/100 de la IA: intervalo de confianza del 95% de ±${r.ev_ci95.toFixed(1)}. Con pocas manos el resultado es sobre todo ruido.</p>
    </div>
    <div class="grid-2">
      <div class="card"><h2>IA por posición</h2><div id="sim-pos"></div></div>
      <div class="card"><h2>IA por tipo de mano</h2><div id="sim-hand"></div></div>
    </div>`;
  const items = o => Object.entries(o).map(([k, v]) => ({label: k, value: v.bb100, note: `${v.hands} manos`})).sort((a, b) => b.value - a.value);
  barChart($("#sim-pos"), items(r.by_position), {unit: " BB/100"});
  barChart($("#sim-hand"), items(r.by_hand), {unit: " BB/100"});
}

$("#train-form").addEventListener("submit", e => {
  e.preventDefault();
  guarded(e.submitter, async () => {
    const out = $("#sim-result");
    try {
      const {job} = await api("/api/train", {method: "POST", body: {
        hands: +$("#t-hands").value, method: $("#t-method").value, deals: +$("#t-deals").value,
        players: +$("#t-players").value, self_play: $("#t-self").checked}});
      out.innerHTML = `<div class="card empty">Entrenando… el progreso aparece en la barra lateral.</div>`;
      watchJob(job, j => j.status === "done" ? renderTraining(out, j.result) : message(out, j.error, "critical"));
    } catch (err) { message(out, err.message, "critical"); }
  });
});

function renderTraining(out, r) {
  const rows = Object.entries(r.evaluation).flatMap(([label, byOpp]) =>
    Object.entries(byOpp).map(([opp, s]) => `<tr><td>${esc(label)}</td><td>${esc(opp)}</td><td class="num">${s.hands}</td><td class="num">${num(s.ev_bb100)} ± ${s.ci95.toFixed(1)}</td><td class="num">${num(s.bb100)}</td></tr>`));
  out.innerHTML = `
    <div class="card"><h2>Patrones descubiertos</h2>
      ${r.patterns.length ? `<ul>${r.patterns.map(p => `<li>${esc(p.text)}</li>`).join("")}</ul>` : `<div class="empty">Hacen falta más manos para encontrar patrones claros.</div>`}
      <p>${r.new_proposals.length ? `<a href="#propuestas">${r.new_proposals.length} propuesta(s) de mejora nuevas →</a>` : "<span class='muted'>Ninguna alternativa superó a la estrategia actual con confianza suficiente.</span>"}</p>
    </div>
    <div class="card"><h2>Evaluación ${r.players === 2 ? "heads-up" : `en mesa de ${r.players}`} (EV ajustado, BB/100 ± IC 95%)</h2>
      <div class="table-wrap"><table class="table"><thead><tr><th>Estrategia</th><th>Rival</th><th class="num">Manos</th><th class="num">EV BB/100</th><th class="num">Real BB/100</th></tr></thead><tbody>${rows.join("")}</tbody></table></div>
    </div>`;
}

loaders.simulador = async () => { if (!$("#s-rivals").children.length) renderRivals(); };

// ------------------------------------------------------------ mesa interactiva local
let livePollTimer = null;
const liveActionNames = {fold: "se retira", check: "pasa", call: "ve", raise: "sube", all_in: "va all-in",
  small_blind: "pone la ciega pequeña", big_blind: "pone la ciega grande"};
function renderLiveTable(t) {
  const startButton = $("#live-start-form button[type=submit]");
  startButton.disabled = t.started && ["playing", "waiting"].includes(t.status);
  const out = $("#live-table");
  if (!t.started) {
    out.innerHTML = `<div class="card empty">Configura la mesa y pulsa «Iniciar mesa».</div>`;
    return;
  }
  const stage = t.status === "waiting" ? "Tu turno" : t.status === "playing" ? "Los bots están jugando…"
    : t.status === "error" ? "Error en la mano" : "Mano terminada";
  const seats = t.players.map(p => `<div class="seat ${p.hero ? "hero" : ""} ${p.folded ? "folded" : ""} ${t.your_turn && p.hero ? "acting" : ""}">
    <span class="name">${esc(p.name)}</span><span class="small">${esc(p.position)}${t.button === p.seat ? " · botón" : ""}</span>
    <span class="cards">${p.hole ? p.hole.map(c => card(c)).join("") : '<span class="pcard back"></span><span class="pcard back"></span>'}</span>
    <span class="act">${p.folded ? "Retirado" : p.bet ? `Apuesta ${fmtNum(p.bet, 0)}` : ""}</span>
    <span class="small">${fmtNum(p.stack, 0)} fichas</span></div>`).join("");
  const board = t.board.length ? cards(t.board) : '<span class="cards"><span class="pcard slot"></span><span class="pcard slot"></span><span class="pcard slot"></span><span class="pcard slot"></span><span class="pcard slot"></span></span>';
  const callName = t.to_call ? `Ver ${fmtNum(t.to_call, 0)}` : "Pasar";
  let controls = "";
  if (t.your_turn) {
    controls = `<div class="live-actions">
      <button class="btn danger" data-live-action="fold">Retirarme</button>
      <button class="btn primary" data-live-action="${t.to_call ? "call" : "check"}">${callName}</button>
      ${t.legal.includes("raise") ? `<label>Subida total (incluye igualar)
        <input id="live-raise" type="number" min="${t.min_raise}" max="${t.hero_stack}" step="1" value="${t.min_raise}"></label>
        <button class="btn" data-live-action="raise">Subir</button>` : ""}
      <button class="btn" data-live-action="all_in">All-in</button>
      <span class="muted small">Tus fichas: ${fmtNum(t.hero_stack, 0)}</span>
    </div>`;
  } else if (t.status === "finished") {
    controls = t.can_next ? `<button class="btn primary" data-live-action="next">Repartir otra mano</button>`
      : `<p class="muted">La mesa terminó porque alguien se quedó sin fichas. Inicia una mesa nueva para seguir.</p>`;
  } else if (t.status === "error") {
    controls = `<p class="msg critical">${esc(t.error || "No se pudo completar la mano")}</p>`;
  }
  const outcome = t.result ? `<p class="live-status">${t.result.net[0] > 0 ? `Ganaste ${fmtNum(t.result.net[0], 0)} fichas.`
    : t.result.net[0] < 0 ? `Perdiste ${fmtNum(-t.result.net[0], 0)} fichas.` : "Empate: recuperaste tus fichas."}</p>` : "";
  const history = t.history.length ? `<details class="card"><summary>Acciones de la mano</summary><ul class="live-history">
    ${t.history.map(h => `<li>${esc(h.name)} (${esc(h.position)}): ${esc(liveActionNames[h.action] || h.action)}${h.chips ? ` ${fmtNum(h.chips, 0)}` : ""} · ${esc(h.street)}</li>`).join("")}
    </ul></details>` : "";
  out.innerHTML = `<div class="card"><div class="card-head"><h2>Mano ${t.hand_number}</h2><span class="live-status">${stage}</span></div>
    <div class="felt"><div class="center"><span class="pot">Bote: ${fmtNum(t.pot, 0)}</span><span class="small">${t.board.length ? "Mesa" : "Preflop"}</span>${board}</div><div class="seats">${seats}</div></div>
    ${outcome}${controls}</div>${history}`;
}

async function refreshLiveTable() {
  try {
    const table = await api("/api/table");
    renderLiveTable(table);
    if (location.hash === "#mesa" && (table.status === "playing" || table.action_pending))
      livePollTimer = setTimeout(refreshLiveTable, 350);
  } catch (err) {
    const text = err.message === "Ruta no encontrada"
      ? "Reinicia POKER AI TRAINER para cargar la mesa activa."
      : err.message;
    message($("#live-message"), text, "critical");
  }
}

loaders.mesa = async () => {
  clearTimeout(livePollTimer);
  if (!$("#live-profile").options.length)
    $("#live-profile").innerHTML = META.profiles.map(p => `<option value="${esc(p.key)}">${esc(p.key)}</option>`).join("");
  await refreshLiveTable();
};

$("#live-start-form").addEventListener("submit", e => {
  e.preventDefault();
  guarded(e.submitter, async () => {
    try {
      $("#live-message").innerHTML = "";
      await api("/api/table/start", {method: "POST", body: {
        players: +$("#live-players").value, stack: +$("#live-stack").value,
        opponents: [$("#live-profile").value]}});
      await refreshLiveTable();
    } catch (err) { message($("#live-message"), err.message, "critical"); }
  });
});

$("#live-table").addEventListener("click", async e => {
  const button = e.target.closest("[data-live-action]");
  if (!button) return;
  const action = button.dataset.liveAction;
  button.disabled = true;
  try {
    $("#live-message").innerHTML = "";
    if (action === "next") await api("/api/table/next", {method: "POST"});
    else await api("/api/table/action", {method: "POST", body: {
      action, amount: action === "raise" ? +$("#live-raise").value : 0}});
    await refreshLiveTable();
  } catch (err) { message($("#live-message"), err.message, "critical"); await refreshLiveTable(); }
});

// ------------------------------------------------------------ 5. memoria
$("#mem-mode").addEventListener("change", () => loaders.memoria());
loaders.memoria = async () => {
  const mode = $("#mem-mode").value;
  const m = await api("/api/memory?limit=100" + (mode ? `&mode=${mode}` : ""));
  $("#mem-instructions").innerHTML = m.instructions.length ? `<thead><tr><th>Fecha</th><th>Instrucción</th><th>Regla</th></tr></thead><tbody>${
    m.instructions.map(i => `<tr><td class="small muted">${fmtDate(i.created_at)}</td><td>${esc(i.text)}</td><td>${
      i.rule_id ? `#${i.rule_id} ${esc(i.name)} ${i.active ? "" : "<span class='tag'>desactivada</span>"}` : "<span class='muted small'>sin regla (ambigua, en conflicto o borrada)</span>"}</td></tr>`).join("")}</tbody>`
    : `<tr><td class="empty">Aún no hay instrucciones.</td></tr>`;
  $("#mem-hands").innerHTML = m.hands.length ? `<thead><tr><th>#</th><th>Tipo</th><th>Cartas</th><th>Board</th><th>Posición</th><th>Decisión</th><th class="num">Resultado</th><th>Fecha</th></tr></thead><tbody>${
    m.hands.map(h => `<tr class="clickable" data-id="${h.id}" data-replay="${h.replayable}">
      <td>${h.id}</td><td>${h.mode === "simulation" ? "Simulada" : "Analizada"}</td><td>${cards(splitCards(h.hole_cards))}</td>
      <td>${cards(splitCards(h.board))}</td><td>${esc(h.position || "")}</td>
      <td>${h.action ? `${esc(h.action.toUpperCase())} · equity ${pct(h.equity, 0)}` : ""}</td>
      <td class="num">${h.result_chips == null ? "—" : fmtNum(h.result_chips / BB, 1) + " bb"}</td>
      <td class="small muted">${fmtDate(h.played_at)}</td></tr>`).join("")}</tbody>`
    : `<tr><td class="empty">Aún no hay manos. Analiza una en Cerebro o simula una mesa.</td></tr>`;
};
$("#mem-hands").addEventListener("click", async e => {
  const tr = e.target.closest("tr[data-id]");
  if (!tr) return;
  if (tr.dataset.replay === "1") { location.hash = "historial"; openReplay(+tr.dataset.id); return; }
  const h = await api(`/api/hands/${tr.dataset.id}`);
  $("#mem-detail").innerHTML = h.decisions.map(d => `<div class="msg">Mano #${h.id} · ${esc(d.street)} · ${esc(d.action.toUpperCase())}${d.amount ? " " + d.amount : ""} · equity ${pct(d.equity)} · pot odds ${pct(d.pot_odds)} · EV ${num(d.ev)}\n\n${esc(d.reasoning)}</div>`).join("");
});

// ------------------------------------------------------------ 6. estadísticas
loaders.estadisticas = async () => {
  const s = await api("/api/stats");
  evolutionChart($("#st-evolution"), s.evolution);
  const items = list => list.map(p => ({label: p.key, value: p.bb100, note: `${p.hands} manos`}));
  barChart($("#st-position"), items(s.by_position), {unit: " BB/100"});
  barChart($("#st-hand"), items(s.by_hand), {unit: " BB/100"});
  barChart($("#st-rules"), s.rules.filter(r => r.times_applied).map(r => ({label: `#${r.id} ${r.name}`.slice(0, 22), value: r.bb_per_use,
    note: `${r.name} · aplicada ${r.times_applied} veces${r.active ? "" : " · desactivada"}`})), {format: v => fmtNum(v, 2), unit: " bb"});
  $("#st-sims").innerHTML = s.simulations.length ? `<thead><tr><th>Estrategia</th><th>Rival</th><th class="num">Manos</th><th class="num">EV BB/100 ± IC 95%</th></tr></thead><tbody>${
    s.simulations.map(r => `<tr title="${esc(fmtDate(r.created_at))}"><td style="white-space:nowrap">${esc(r.label)}</td><td class="small">${esc(r.opponent)}</td><td class="num">${r.hands}</td><td class="num" style="white-space:nowrap">${num(r.ev_bb100)} ± ${r.ci95.toFixed(0)}</td></tr>`).join("")}</tbody>`
    : `<tr><td class="empty">Aún no hay evaluaciones.</td></tr>`;
  $("#st-errors").innerHTML = s.errors.length ? `<thead><tr><th>Fecha</th><th>Origen</th><th>Decisión</th><th>Nota</th></tr></thead><tbody>${
    s.errors.map(e => `<tr><td class="small muted">${fmtDate(e.created_at)}</td><td>${e.source === "trainer" ? "Entrenador" : "Análisis de EV"}</td><td>Mano #${e.hand_id} · ${esc(e.street)} · ${esc(e.action.toUpperCase())}</td><td>${esc(e.note)}</td></tr>`).join("")}</tbody>`
    : `<tr><td class="empty">No se han detectado errores.</td></tr>`;
};

// ------------------------------------------------------------ 7. propuestas
loaders.propuestas = async () => {
  const p = await api("/api/proposals");
  $("#prop-pending").innerHTML = p.pending.length ? p.pending.map(x => `
    <div class="card proposal" data-id="${x.id}">
      <div class="card-head"><h2>Propuesta #${x.id}</h2><span class="status ${x.ci_low > 0 ? "good" : "warning"}">Confianza ${pct(x.confidence, 0)}</span></div>
      <dl class="fields">
        <dt>Estrategia actual</dt><dd>${esc(x.current)}</dd>
        <dt>Estrategia alternativa</dt><dd>${esc(x.alternative)}</dd>
        <dt>Resultados de las simulaciones</dt><dd>${x.hands.toLocaleString("es")} manos · actual ${num(x.current_bb100)} BB/100 · alternativa ${num(x.alternative_bb100)} BB/100 (EV ajustado)</dd>
        <dt>Diferencia de rendimiento</dt><dd><strong>${num(x.diff_bb100)} BB/100</strong> <span class="muted">(IC 95%: ${num(x.ci_low)} a ${num(x.ci_high)})</span></dd>
        <dt>Nivel de confianza</dt><dd>${pct(x.confidence, 1)}</dd>
        <dt>Recomendación</dt><dd>${esc(x.recommendation)}</dd>
      </dl>
      <div class="row"><button class="btn primary" data-verdict="accept">Aceptar</button><button class="btn" data-verdict="reject">Rechazar</button></div>
    </div>`).join("") : `<div class="card empty">No hay propuestas pendientes. Lanza un entrenamiento autónomo desde el Simulador.</div>`;
  const resolved = [...p.accepted, ...p.rejected].sort((a, b) => b.id - a.id);
  $("#prop-resolved").innerHTML = resolved.length ? `<thead><tr><th>#</th><th>Alternativa</th><th class="num">Diferencia</th><th class="num">Confianza</th><th>Decisión</th></tr></thead><tbody>${
    resolved.map(x => `<tr><td>${x.id}</td><td>${esc(x.alternative)}</td><td class="num">${num(x.diff_bb100)}</td><td class="num">${pct(x.confidence, 0)}</td><td>${x.status === "accepted" ? "<span class='status good'>Aceptada</span>" : "<span class='status critical'>Rechazada</span>"}</td></tr>`).join("")}</tbody>`
    : `<tr><td class="empty">Todavía no has resuelto ninguna propuesta.</td></tr>`;
};
$("#prop-pending").addEventListener("click", async e => {
  const verdict = e.target.dataset.verdict;
  if (!verdict) return;
  const id = e.target.closest("[data-id]").dataset.id;
  const word = verdict === "accept" ? "aceptar" : "rechazar";
  if (!confirm(`¿Seguro que quieres ${word} la propuesta #${id}?`)) return;
  try { await api(`/api/proposals/${id}/${verdict}`, {method: "POST"}); }
  catch (err) { alert(err.message); }
  loaders.propuestas();
  refreshBadge();
});

// ------------------------------------------------------------ 8. historial (reproductor)
loaders.historial = async () => {
  const m = await api("/api/memory?mode=simulation&limit=200");
  const list = $("#hist-list");
  list.innerHTML = m.hands.length ? m.hands.map(h => `<button class="hist-item" data-id="${h.id}">
      <span>#${h.id} ${cards(splitCards(h.hole_cards))} <span class="muted small">${esc(h.position)}</span></span>
      <span class="small">${fmtNum(h.result_chips / BB, 1)} bb</span></button>`).join("")
    : `<div class="empty">Simula una mesa para tener manos que estudiar.</div>`;
};
$("#hist-list").addEventListener("click", e => {
  const b = e.target.closest(".hist-item");
  if (b) openReplay(+b.dataset.id);
});

let replay = null;
async function openReplay(id) {
  const h = await api(`/api/hands/${id}`);
  document.querySelectorAll(".hist-item").forEach(b => b.classList.toggle("selected", +b.dataset.id === id));
  const r = h.replay;
  if (!r) { $("#replay").innerHTML = `<div class="empty">Esta mano no tiene reproducción.</div>`; return; }
  // estados: 0 = ciegas, k = tras la acción k, último = showdown/resultado
  const n = r.names.length, states = [];
  const bets = Array(n).fill(0), invested = Array(n).fill(0), folded = Array(n).fill(false), last = Array(n).fill("");
  for (const [seat, chips] of r.blinds) { bets[seat] += chips; invested[seat] += chips; last[seat] = `ciega ${chips}`; }
  let street = "preflop";
  const snap = (acting, text) => states.push({street, bets: [...bets], invested: [...invested], folded: [...folded], last: [...last], acting, text});
  snap(null, "Se reparten las cartas y se ponen las ciegas");
  for (const [seat, st, action, chips] of r.log) {
    if (st !== street) { street = st; bets.fill(0); last.fill(""); }
    if (action === "fold") folded[seat] = true;
    bets[seat] += chips; invested[seat] += chips;
    last[seat] = action.toUpperCase().replace("_", "-") + (chips ? ` ${chips}` : "");
    snap(seat, `${r.names[seat]} (${r.positions[seat]}): ${last[seat]}`);
  }
  street = r.showdown ? "showdown" : street;
  states.push({...states[states.length - 1], street, acting: null, final: true,
    text: r.pots.map(([amount, winners]) => `Bote de ${amount} para ${winners.map(w => r.names[w]).join(", ")}`).join(" · ")});
  replay = {r, states, i: 0, timer: null, hand: h};
  drawReplay();
}

const BOARD_BY_STREET = {preflop: 0, flop: 3, turn: 4, river: 5, showdown: 5};
function drawReplay() {
  const {r, states, i} = replay, s = states[i];
  const showAll = $("#rp-show")?.checked ?? false;
  const nBoard = BOARD_BY_STREET[s.street];
  const board = [...r.board.slice(0, nBoard).map(c => card(c)), ...Array(5 - nBoard).fill(`<span class="pcard slot"></span>`)].join("");
  const pot = s.invested.reduce((a, b) => a + b, 0);
  $("#replay").innerHTML = `
    <div class="card-head"><h2>Mano #${replay.hand.id}</h2><label class="check"><input type="checkbox" id="rp-show" ${showAll ? "checked" : ""}> Ver cartas de todos</label></div>
    <div class="felt">
      <div class="center"><div class="cards">${board}</div><div class="pot">Bote ${pot}</div><div class="small">${esc(s.street.toUpperCase())}</div></div>
      <div class="seats">${r.names.map((name, k) => {
        const visible = k === 0 || showAll || (s.final && r.showdown && !s.folded[k]);
        return `<div class="seat ${s.acting === k ? "acting" : ""} ${s.folded[k] ? "folded" : ""}">
          <span class="name">${esc(name)}</span><span class="small">${esc(r.positions[k])}${k === r.button ? " · botón" : ""}</span>
          <span class="cards">${r.holes[k].map(c => visible ? card(c) : `<span class="pcard back"></span>`).join("")}</span>
          <span class="act">${esc(s.last[k])}</span>
          ${s.final ? `<span class="small">${fmtNum(r.net[k], 0)}</span>` : ""}</div>`;
      }).join("")}</div>
    </div>
    <div class="replay-controls">
      <button class="btn small" data-rp="first" aria-label="Inicio">⏮</button>
      <button class="btn small" data-rp="prev" aria-label="Anterior">◀</button>
      <button class="btn small primary" data-rp="play">${replay.timer ? "Pausa" : "Reproducir"}</button>
      <button class="btn small" data-rp="next" aria-label="Siguiente">▶</button>
      <button class="btn small" data-rp="last" aria-label="Final">⏭</button>
      <span class="muted small">Paso ${i + 1} de ${states.length}: ${esc(s.text)}</span>
    </div>
    <details><summary>Historial completo</summary><pre class="pre">${esc(replay.hand.history)}</pre></details>`;
}
$("#replay").addEventListener("change", e => { if (e.target.id === "rp-show") drawReplay(); });
$("#replay").addEventListener("click", e => {
  const op = e.target.dataset.rp;
  if (!op || !replay) return;
  const max = replay.states.length - 1;
  const stop = () => { clearInterval(replay.timer); replay.timer = null; };
  if (op === "play") {
    if (replay.timer) stop();
    else {
      if (replay.i === max) replay.i = 0;
      replay.timer = setInterval(() => { replay.i = Math.min(max, replay.i + 1); if (replay.i === max) stop(); drawReplay(); }, 900);
    }
  } else {
    stop();
    replay.i = {first: 0, prev: Math.max(0, replay.i - 1), next: Math.min(max, replay.i + 1), last: max}[op];
  }
  drawReplay();
});

// ------------------------------------------------------------ arranque
(async () => {
  META = await api("/api/meta");
  $("#b-position").innerHTML = META.positions.map(p => `<option ${p === "CO" ? "selected" : ""}>${p}</option>`).join("");
  $("#b-opponent").innerHTML = META.analysis_profiles.map(p => `<option>${p}</option>`).join("");
  show(location.hash.slice(1) || "panel");
  pollJob();
})();
