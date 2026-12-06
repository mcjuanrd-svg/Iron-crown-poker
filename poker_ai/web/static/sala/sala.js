/* Reyes Poker: entrada, lobby y mesa en tiempo real. El servidor decide todo; aquí solo se muestra y se pide. */
const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const fmt = n => Number(n).toLocaleString("es-ES");

async function api(path, {method = "GET", body} = {}) {
  const write = method !== "GET";
  const res = await fetch(path, {method, credentials: "same-origin",
    headers: write ? {"Content-Type": "application/json"} : {}, body: write ? JSON.stringify(body || {}) : undefined});
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(data.error || (Array.isArray(data.detail) ? "Revisa los datos del formulario" : `Error ${res.status}`));
    err.status = res.status;
    throw err;
  }
  return data;
}

// ---------------------------------------------------------------- ilustraciones originales por modalidad
// Arte de cada modalidad (fichas, cuatro cartas, mesita), recortado de la referencia: solo decorado, sin billetes ni dinero.
const ARTE = Object.fromEntries(["cash", "omaha", "sitgo"].map(id =>
  [id, `<img src="/sala/lobby/arte-${id}.webp" alt="" draggable="false">`]));
const ACCIONES = {fold: "Se retira", check: "Pasa", call: "Iguala", bet: "Apuesta", raise: "Sube", all_in: "All-in",
  small_blind: "Pone la SB", big_blind: "Pone la BB"};
const FASES = {preflop: "Preflop", flop: "Flop", turn: "Turn", river: "River"};

// ---------------------------------------------------------------- sesión y navegación
let YO = null;  // usuario y saldo, siempre del servidor

async function cargarYo() {
  try { YO = await api("/api/me"); } catch (err) { YO = null; if (err.status !== 401) throw err; }
  pintarCabecera();
  return YO;
}

function pintarCabecera() {
  if (!YO) return;
  $("#saldo").textContent = $("#saldo-tienda").textContent = fmt(YO.balance);
  $("#usuario").textContent = YO.display_name;
  $("#perfil-mini").innerHTML = avatar({avatar: YO.equipped?.avatar, outfit: YO.equipped?.outfit, character: YO.avatar}, false);
  // fieltro y dorso elegidos: solo cambian tu vista
  const sufijo = (id, pref) => (id || "").replace(pref, "");
  document.body.className = `dorso-${sufijo(YO.equipped?.card_back, "dorso-")}`;
  $("#mesa").className = `mesa tema-${sufijo(YO.equipped?.theme, "fieltro-")}`;
}

// ---------------------------------------------------------------- cosméticos
const GLIFOS = {tinta: "✒", espejo: "◐", insomnio: "☾", subconsciente: "◉"};
function avatar(cosmetics, bot) {
  if (bot) return `<svg aria-hidden="true"><use href="#bot-face"/></svg>`;
  if (cosmetics?.character) return `<img class="av av-pj" src="/sala/avatares/${encodeURIComponent(cosmetics.character)}.webp" alt="" draggable="false">`;
  const av = (cosmetics?.avatar || "avatar-clasico").replace("avatar-", "");
  const at = (cosmetics?.outfit || "atuendo-ninguno").replace("atuendo-", "");
  if (av === "clasico") return `<svg aria-hidden="true" class="at-${at}" style="border-radius:50%"><use href="#human-face"/></svg>`;
  return `<span class="av av-${av} at-${at}" aria-hidden="true">${GLIFOS[av] || ""}</span>`;
}

function ir(ruta) { if (location.hash !== ruta) location.hash = ruta; else mostrar(); }
async function mostrar() {
  if (YO === null) await cargarYo().catch(() => null);
  let ruta = location.hash || "#/lobby";
  if (!YO && ruta !== "#/normas") ruta = "#/entrar";
  if ($("#modal-mesas").open) $("#modal-mesas").close();  // al irse del lobby (p. ej. al entrar en una mesa)
  document.querySelectorAll(".view").forEach(v => v.hidden = true);
  if (ruta !== "#/mesa") cerrarSocket();
  if (ruta === "#/entrar") { $("#view-entrar").hidden = false; return; }
  if (ruta === "#/mesa") { $("#view-mesa").hidden = false; return abrirMesa(); }
  if (ruta === "#/normas") {
    $("#view-normas").hidden = false;
    $("#view-normas a").href = YO ? "#/lobby" : "#/entrar";
    if (YO) api("/api/wheel").then(w => { $("#rueda-tabla").innerHTML = tablaProbabilidades(w.odds, IDIOMA); }).catch(() => {});
    return;
  }
  if (ruta.startsWith("#/tienda")) { $("#view-tienda").hidden = false; return cargarTienda(); }
  if (ruta === "#/perfil") { $("#view-perfil").hidden = false; return cargarPerfil(); }
  $("#view-lobby").hidden = false;
  return cargarLobby();
}
addEventListener("hashchange", mostrar);

// ---------------------------------------------------------------- entrar: invitado, iniciar sesión, crear cuenta
let modo = "invitado";
$("#entrar-form .pestanas").addEventListener("click", e => {
  const b = e.target.closest("[data-modo]");
  if (!b) return;
  modo = b.dataset.modo;
  document.querySelectorAll(".pestana").forEach(x => x.setAttribute("aria-selected", x === b));
  $("#campos-cuenta").hidden = modo === "invitado";
  $("#fila-edad").hidden = modo === "entrar";
  $("#nota-clave").hidden = modo !== "registro";
  $("#entrar-clave").autocomplete = modo === "registro" ? "new-password" : "current-password";
  $("#entrar-boton").textContent = {invitado: "Entrar como invitado", entrar: "Iniciar sesión", registro: "Crear cuenta"}[modo];
  $("#entrar-error").textContent = "";
});
$("#entrar-form").addEventListener("submit", async e => {
  e.preventDefault();
  const edad = $("#entrar-edad").checked;
  if (modo !== "entrar" && !edad) { $("#entrar-error").textContent = "Debes confirmar que tienes 18 años o más."; return; }
  const cuenta = {username: $("#entrar-usuario").value.trim(), password: $("#entrar-clave").value};
  $("#entrar-boton").disabled = true;
  try {
    YO = modo === "invitado" ? await api("/api/auth/guest", {method: "POST", body: {age_confirmed: true}})
      : modo === "entrar" ? await api("/api/auth/login", {method: "POST", body: cuenta})
      : await api("/api/auth/register", {method: "POST", body: {...cuenta, age_confirmed: edad}});
    $("#entrar-clave").value = "";
    pintarCabecera();
    ir(YO.table_id ? "#/mesa" : "#/lobby");
  } catch (err) { $("#entrar-error").textContent = err.message; }
  finally { $("#entrar-boton").disabled = false; }
});
$("#salir").addEventListener("click", async () => {
  await api("/api/auth/logout", {method: "POST"}).catch(() => {});
  YO = null;
  ir("#/entrar");
});
// ---------------------------------------------------------------- tienda
let TIENDA = null;
const TIPOS = {"avatar": "Avatar", "outfit": "Atuendo", "theme": "Fieltro", "card_back": "Dorso"};

function aviso(texto) {
  $("#tienda-aviso").textContent = texto;
  $("#tienda-aviso").hidden = !texto;
}

function vistaPrevia(item) {
  const key = item.id.split("-").slice(1).join("-");
  if (item.slot === "avatar") return avatar({avatar: item.id}, false);
  if (item.slot === "outfit") return avatar({outfit: item.id}, false);
  if (item.slot === "theme") return `<span class="swatch tema-${key}" style="background: radial-gradient(ellipse, var(--felt-2), var(--felt))"></span>`;
  return `<span class="prev-dorso dorso-${key}"></span>`;
}

async function cargarTienda() {
  try { [TIENDA] = await Promise.all([api("/api/store"), cargarYo()]); }
  catch (err) { aviso(`No se pudo cargar la tienda: ${err.message}`); return; }
  const f = TIENDA.free_chips;
  $("#t-reglas").innerHTML = f.rules.map(r => `<li>${esc(r)}</li>`).join("");
  cargarRueda();
  const bono = estadoBono(f, fmt);
  $("#t-diario").disabled = !bono.activo;
  $("#t-diario").textContent = bono.boton;
  $("#t-diario-estado").textContent = bono.texto;
  $("#t-rescate").disabled = !f.rescue_available;
  $("#t-rescate").textContent = f.rescue_available ? `Pedir rescate (+${fmt(f.rescue_amount)})`
    : `Rescate: solo con menos de ${fmt(f.rescue_below)} fichas`;

  const grupos = {};
  for (const it of TIENDA.items) (grupos[it.collection] ||= []).push(it);
  $("#t-items").innerHTML = Object.entries(grupos).map(([col, items]) => `<h3 class="coleccion">${esc(col)}</h3>
    <div class="articulos">${items.map(it => `<div class="articulo ${it.equipped ? "equipado" : ""}">
      <div class="preview">${vistaPrevia(it)}</div>
      <span class="tipo-art">${esc(TIPOS[it.slot])}</span><strong>${esc(it.name)}</strong>
      ${it.blurb ? `<span class="nota">${esc(it.blurb)}</span>` : ""}
      ${it.equipped ? `<button class="btn ghost small" disabled>Equipado</button>`
        : it.owned ? `<button class="btn gold small" data-equipar="${esc(it.id)}" data-slot="${esc(it.slot)}">Equipar</button>`
        : `<span class="precio">${fmt(it.price)} fichas</span><button class="btn gold small" data-comprar="${esc(it.id)}"
            ${TIENDA.balance < it.price ? "disabled title='No tienes fichas suficientes'" : ""}>Comprar</button>`}
    </div>`).join("")}</div>`).join("");

  $("#t-pagos-nota").textContent = TIENDA.payments_note || "Pago seguro en la página del proveedor: aquí nunca se guardan datos de tarjeta.";
  $("#t-packs").innerHTML = TIENDA.packs.map(p => `<div class="paquete"><strong>${esc(p.name)}</strong>
    ${fmt(p.chips)} fichas virtuales<div class="precio">${(p.amount_cents / 100).toLocaleString("es-ES", {style: "currency", currency: p.currency.toUpperCase()})}</div>
    <button class="btn ${TIENDA.payments_enabled ? "gold" : "ghost"} small" data-paquete="${esc(p.id)}" ${TIENDA.payments_enabled ? "" : "disabled"}>
      ${TIENDA.payments_enabled ? "Comprar" : "No disponible"}</button></div>`).join("");

  const w = await api("/api/wallet");
  $("#t-movimientos").innerHTML = `<thead><tr><th>Fecha</th><th>Movimiento</th><th class="num">Fichas</th></tr></thead><tbody>${
    w.entries.map(e => `<tr><td>${esc(new Date(e.created_at.replace(" ", "T") + "Z").toLocaleString("es-ES"))}</td>
      <td>${esc(e.label)}</td><td class="num ${e.amount > 0 ? "pos" : "neg"}">${e.amount > 0 ? "+" : ""}${fmt(e.amount)}</td></tr>`).join("")}</tbody>`;
  if (location.hash.includes("pago=ok")) aviso("Pago recibido por el proveedor. Las fichas aparecen cuando el proveedor confirma el cobro.");
}

// Texto de un premio con una entrada suave (sin movimiento si se pide reducirlo, ver sala.css).
function resaltar(el, texto) {
  el.textContent = texto;
  el.classList.remove("nuevo");
  void el.offsetWidth;  // reinicia la animación
  el.classList.add("nuevo");
}

// ---------------------------------------------------------------- rueda de premios
let RUEDA = null, anguloRueda = 0, tiradaPendiente = null;
async function cargarRueda(girando = false) {
  try { RUEDA = await api("/api/wheel"); } catch (err) { aviso(`No se pudo cargar la rueda: ${err.message}`); return; }
  if (!$("#rueda svg")) $("#rueda").innerHTML = ruedaSVG(RUEDA.segments, IDIOMA);
  $("#rueda-tabla").innerHTML = tablaProbabilidades(RUEDA.odds, IDIOMA);  // en «Normas y avisos», no junto a la rueda
  const e = estadoRueda(RUEDA);
  $("#rueda-girar").disabled = girando || !e.activo;
  $("#rueda-girar").classList.toggle("rueda-girar-listo", !girando && e.activo);
  $("#rueda-estado").textContent = e.texto;
}
$("#rueda-girar").addEventListener("click", async () => {
  const boton = $("#rueda-girar");
  boton.disabled = true;
  boton.classList.remove("rueda-girar-listo");
  boton.textContent = tr("rueda.girando");
  // el mismo identificador en cada reintento: si la respuesta se perdió, el servidor devuelve la misma tirada
  tiradaPendiente ||= crypto.randomUUID();
  let r;
  try { r = await api("/api/wheel/spin", {method: "POST", body: {request_id: tiradaPendiente}}); }
  catch (err) {
    if (err.status && err.status < 500) tiradaPendiente = null;  // rechazada (p. ej. aún no toca): no reintentar con ella
    aviso(err.message);
    boton.textContent = tr("rueda.girar");
    return cargarRueda();
  }
  tiradaPendiente = null;
  const rueda = $("#rueda");
  anguloRueda = anguloFinal(r.spin.segment, RUEDA.segments.length, anguloRueda);  // la casilla la dice el servidor
  const terminar = () => {
    resaltar($("#rueda-resultado"), resultadoRueda(r.spin, IDIOMA));
    celebrarPremio(r.spin);  // solo aquí: cuando el premio ya se anuncia
    boton.textContent = tr("rueda.girar");
    cargarYo();
    cargarRueda();
  };
  const reducido = matchMedia("(prefers-reduced-motion: reduce)").matches;
  rueda.style.transform = `rotate(${anguloRueda}deg)`;
  if (reducido) terminar();
  else rueda.addEventListener("transitionend", terminar, {once: true});
});

// Celebración del premio: mensaje grande, fanfarria y fuegos de fondo durante unos segundos. No tapa controles
// (no recibe clics) y el texto accesible es el de #rueda-resultado. Sin movimiento: el mensaje aparece quieto.
let premioTimer = null;
function celebrarPremio(spin) {
  const capa = $("#premio-capa");
  clearTimeout(premioTimer);
  capa.innerHTML = celebracionPremioHTML(spin, IDIOMA);
  capa.hidden = false;
  tocarFanfarria(sonido, FANFARRIA_PREMIO);
  const cifra = capa.querySelector(".premio-cifra"), num = new Intl.NumberFormat(IDIOMA);
  if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
    const t0 = performance.now();
    const paso = ahora => {
      if (capa.hidden || !capa.contains(cifra)) return;
      const t = (ahora - t0) / 1400;
      cifra.textContent = num.format(cifraEnCurso(spin.chips, t));
      if (t < 1) requestAnimationFrame(paso);
    };
    requestAnimationFrame(paso);
    // si el navegador frena los fotogramas (pestaña en segundo plano), la cifra exacta llega igualmente
    setTimeout(() => { if (capa.contains(cifra)) cifra.textContent = num.format(spin.chips); }, 1500);
  }
  premioTimer = setTimeout(() => { capa.hidden = true; capa.innerHTML = ""; }, DURACION_PREMIO);
}

$("#t-diario").addEventListener("click", async () => {
  $("#t-diario").disabled = true;  // evita el doble clic; el servidor tampoco acreditaría dos veces
  try {
    const texto = resultadoBono((await api("/api/wallet/daily", {method: "POST"})).daily, fmt);
    aviso(texto);
    await cargarTienda();
    return resaltar($("#t-diario-estado"), `${texto} ${$("#t-diario-estado").textContent}`);  // resultado y próxima hora
  } catch (err) { aviso(err.message); }
  cargarTienda();
});
$("#t-rescate").addEventListener("click", async () => {
  try { await api("/api/wallet/rescue", {method: "POST"}); aviso("Rescate recibido."); } catch (err) { aviso(err.message); }
  cargarTienda();
});
$("#t-items").addEventListener("click", async e => {
  const comprar = e.target.closest("[data-comprar]"), equipar = e.target.closest("[data-equipar]");
  if (!comprar && !equipar) return;
  try {
    if (comprar) {
      const it = TIENDA.items.find(x => x.id === comprar.dataset.comprar);
      if (!confirm(`¿Comprar ${it.name} por ${fmt(it.price)} fichas virtuales?`)) return;
      comprar.disabled = true;
      await api(`/api/store/cosmetics/${encodeURIComponent(it.id)}/buy`, {method: "POST"});
      aviso(`${it.name} es tuyo. Equípalo cuando quieras.`);
    } else {
      await api("/api/store/equip", {method: "POST", body: {slot: equipar.dataset.slot, item_id: equipar.dataset.equipar}});
      aviso("Equipado.");
    }
  } catch (err) { aviso(err.message); }
  cargarTienda();
});
$("#t-packs").addEventListener("click", async e => {
  const b = e.target.closest("[data-paquete]");
  if (!b || !TIENDA.payments_enabled) return;
  try { location.href = (await api("/api/store/checkout", {method: "POST", body: {pack_id: b.dataset.paquete}})).url; }
  catch (err) { aviso(err.message); }
});

// ---------------------------------------------------------------- lobby
let LOBBY = null;
let categoria = sessionStorage.getItem("reyes.categoria") || "cash";

async function cargarLobby() {
  try { [LOBBY] = await Promise.all([api("/api/lobby"), cargarYo()]); }
  catch (err) { $("#lista-mesas").innerHTML = `<div class="vacio">No se pudo cargar el lobby: ${esc(err.message)}</div>`; return; }
  pintarNiveles();
  pintarLobby();
}

function pintarNiveles() {
  $("#f-nivel").innerHTML = `<option value="">Todos</option>` + Object.entries(LOBBY.levels).map(([k, l]) =>
    `<option value="${k}">${esc(l.name)} · ${esc(l.label)}</option>`).join("");
}

function pintarLobby() {
  const sentado = LOBBY.tables.find(t => t.you_are_seated);
  $("#aviso-mesa").innerHTML = sentado ? `<div class="aviso"><span>Estás en <strong>${esc(nombreMesa(sentado))}</strong>.</span>
    <a class="btn gold small" href="#/mesa">Volver a la mesa</a></div>` : "";
  $("#categorias").innerHTML = LOBBY.categories.map(c => `<button class="categoria" aria-haspopup="dialog" data-cat="${c.id}">
      <span class="etiqueta abierta">Disponible</span>
      <div class="arte">${ARTE[c.id]}</div>
      <div class="texto"><h3>${esc(c.kind)}</h3><div class="juego">${esc(c.game)}</div></div>
    </button>`).join("");
  pintarModalidad();
}

// Ventana de mesas de la modalidad elegida: su nombre, sus filtros y sus mesas
function pintarModalidad() {
  const cat = LOBBY.categories.find(c => c.id === categoria);
  $("#modal-mesas").dataset.cat = categoria;
  $("#mesas-titulo").textContent = cat ? cat.kind : "Mesas";
  $("#mesas-tipo").textContent = cat ? `${cat.name} · ${cat.game}` : "";
  $("#categoria-desc").textContent = cat ? cat.blurb : "";
  const delaCat = LOBBY.tables.filter(t => t.category === categoria);
  const sel = $("#f-ciegas"), actual = sel.value;
  const opciones = [...new Map(delaCat.map(t => [t.stakes || t.stakes_name, t])).values()];
  sel.innerHTML = `<option value="">Todas</option>` + opciones.map(t =>
    `<option value="${esc(t.stakes || t.stakes_name)}">${esc(t.stakes_name)} (${t.small_blind}/${t.big_blind})</option>`).join("");
  sel.value = opciones.some(t => (t.stakes || t.stakes_name) === actual) ? actual : "";
  pintarMesas();
}

function nombreMesa(t) {
  const c = LOBBY.categories.find(x => x.id === t.category);
  return `${c.name} · ${t.stakes_name}`;
}

function pintarMesas() {
  const ciegas = $("#f-ciegas").value, nivel = $("#f-nivel").value, abiertas = $("#f-abiertas").checked;
  const mesas = LOBBY.tables.filter(t => t.category === categoria
    && (!ciegas || (t.stakes || t.stakes_name) === ciegas) && (!nivel || String(t.level) === nivel)
    && (!abiertas || t.humans < t.seats));
  if (!mesas.length) { $("#lista-mesas").innerHTML = `<div class="vacio">Ninguna mesa coincide con los filtros.</div>`; return; }
  $("#lista-mesas").innerHTML = mesas.map(t => {
    const barra = Array.from({length: t.seats}, (_, i) => `<i class="${i < t.humans ? "lleno" : ""}"></i>`).join("");
    const buyin = t.category === "sitgo" ? `Inscripción ${fmt(t.min_buy_in)} · premio ${fmt(t.prize)}` : `Buy-in ${fmt(t.min_buy_in)} – ${fmt(t.max_buy_in)}`;
    const gente = t.category === "sitgo"
      ? (t.registered ? `${t.registered}/3 inscritos esperando` : "Sin inscritos ahora")
      : `${t.humans} ${t.humans === 1 ? "persona" : "personas"}`;
    const boton = t.you_are_seated ? `<a class="btn gold small" href="#/mesa">Volver</a>`
      : `<button class="btn gold small llamada" data-unirse="${t.id}">${t.mode === "sitgo" ? "Inscribirse" : "Entrar"}</button>`;
    return `<div class="fila-mesa ${t.you_are_seated ? "sentado" : ""}">
      <div><div class="nombre">${esc(nombreMesa(t))}</div><div class="sub">${t.category === "sitgo" ? "Ciegas dobles cada 2 manos" : `Mesa ${esc(t.id.split("-")[1])}`}</div></div>
      <div class="dato">Ciegas ${t.small_blind}/${t.big_blind}<div class="sub">${t.category === "sitgo" ? `Stack inicial ${fmt(t.starting_stack)}` : t.variant === "omaha" ? "Pot-Limit" : "No-Limit"}</div></div>
      <div class="dato">${buyin}</div>
      <div class="dato" aria-label="${gente}">${gente}<div class="asientos-barra" aria-hidden="true">${barra}</div></div>
      <div>${esc(t.level_name)}<div class="sub">${esc(t.level_label)}</div></div>
      <div class="unirse">${boton}</div>
    </div>`;
  }).join("");
}

$("#categorias").addEventListener("click", e => {
  const b = e.target.closest("[data-cat]");
  if (!b) return;
  categoria = b.dataset.cat;
  sessionStorage.setItem("reyes.categoria", categoria);
  pintarModalidad();
  $("#modal-mesas").showModal();
});
["#f-ciegas", "#f-nivel", "#f-abiertas"].forEach(s => $(s).addEventListener("change", pintarMesas));

// ---------------------------------------------------------------- perfil
// Nivel bajo el avatar de cada asiento. Los bots no ganan niveles: llevan siempre la misma marca neutra.
function nivelHTML(p) {
  if (p.bot) return `<span class="nivel-tag bot" title="${esc(tr("nivel.bot_titulo"))}">${esc(tr("nivel.bot"))}</span>`;
  return p.level ? `<span class="nivel-tag" title="${esc(tr("nivel.titulo", {n: p.level}))}">${esc(tr("nivel.corto", {n: p.level}))}</span>` : "";
}

const JUGADAS = ["royal_flush", "straight_flush", "quads", "full_house", "flush", "straight", "trips", "two_pair", "pair", "high_card"];
let PERFIL = null;

async function cargarPerfil() {
  try { PERFIL = await api("/api/me/profile"); } catch (err) { avisar(err.message); return; }
  $("#perfil-nombre-input").value = PERFIL.display_name;
  $("#perfil-error").textContent = $("#perfil-ok").textContent = "";
  pintarPerfil();
}

function pintarPerfil() {
  if (!PERFIL) return;
  const p = PERFIL, l = p.level, s = p.stats;
  const yo = {avatar: YO?.equipped?.avatar, outfit: YO?.equipped?.outfit};
  $("#perfil-retrato").innerHTML = avatar({...yo, character: p.avatar}, false);
  const tramo = Math.max(1, l.next - l.floor), pct = Math.min(100, Math.round((l.won - l.floor) / tramo * 100));
  $("#perfil-nivel").innerHTML = `<div class="perfil-nivel-n">${esc(tr("perfil.nivel", {n: l.level}))}</div>
    <div class="perfil-barra" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}"
      aria-label="${esc(tr("perfil.progreso", {won: fmt(l.won), next: fmt(l.next), sig: l.level + 1}))}"><span style="width:${pct}%"></span></div>
    <p class="nota">${esc(tr("perfil.progreso", {won: fmt(l.won), next: fmt(l.next), sig: l.level + 1}))}</p>
    <p class="nota">${esc(tr("perfil.nivel_nota"))}</p>`;
  const opcion = (id, img, nombre) => `<button type="button" class="avatar-opcion" role="radio" aria-checked="${(p.avatar || "") === id}" data-avatar="${id}">
      ${img}<span>${esc(nombre)}</span></button>`;
  $("#perfil-avatares").innerHTML = p.avatars.map(a => opcion(a, avatar({character: a}, false), tr(`avatar.${a}`))).join("")
    + opcion("", avatar(yo, false), tr("perfil.avatar_tienda"));
  const sinDatos = `<span class="nota">${esc(tr("perfil.sin_datos"))}</span>`;
  const mejores = [...s.hands_won_by_rank].sort((a, b) => JUGADAS.indexOf(a.rank) - JUGADAS.indexOf(b.rank)).slice(0, 3);
  const registro = new Date(p.registered_at.replace(" ", "T") + (p.registered_at.includes("+") ? "" : "Z"));
  const fila = (k, v) => `<div><dt>${esc(tr(k))}</dt><dd>${v}</dd></div>`;
  $("#perfil-stats").innerHTML = fila("perfil.mesas", fmt(s.tables_played))
    + fila("perfil.mejores", mejores.length ? mejores.map(m => `${esc(tr(`mano.${m.rank}`))} <small>×${fmt(m.count)}</small>`).join("<br>")
      : `${sinDatos}<small class="nota">${esc(tr("perfil.desde_ahora"))}</small>`)
    + fila("perfil.perdidas", s.hands_played ? esc(tr("perfil.perdidas_de", {n: fmt(s.hands_lost), total: fmt(s.hands_played)})) : sinDatos)
    + fila("perfil.registro", isNaN(registro) ? sinDatos : esc(registro.toLocaleDateString(IDIOMA, {day: "numeric", month: "long", year: "numeric"})))
    + fila("perfil.mayor", s.biggest_win ? fmt(s.biggest_win) : sinDatos);
}

async function guardarPerfil(cambios) {
  $("#perfil-error").textContent = $("#perfil-ok").textContent = "";
  try {
    PERFIL = await api("/api/me/profile", {method: "PUT", body: cambios});
    await cargarYo();
    pintarPerfil();
    $("#perfil-ok").textContent = tr("perfil.guardado");
  } catch (err) { $("#perfil-error").textContent = err.message; }
}
$("#perfil-form").addEventListener("submit", e => {
  e.preventDefault();
  guardarPerfil({display_name: $("#perfil-nombre-input").value});
});
$("#perfil-avatares").addEventListener("click", e => {
  const b = e.target.closest("[data-avatar]");
  if (b) guardarPerfil({avatar: b.dataset.avatar});
});

// ---------------------------------------------------------------- sentarse / inscribirse
let mesaElegida = null;
$("#lista-mesas").addEventListener("click", e => {
  const b = e.target.closest("[data-unirse]");
  if (!b) return;
  const t = mesaElegida = LOBBY.tables.find(x => x.id === b.dataset.unirse);
  $("#dlg-titulo").textContent = nombreMesa(t);
  $("#dlg-detalle").textContent = t.mode === "sitgo"
    ? `Hold'em · 3 jugadores · stack ${fmt(t.starting_stack)} · ciegas ${t.small_blind}/${t.big_blind} que se duplican cada 2 manos · bots ${t.level_name}. El ganador se lleva ${fmt(t.prize)} fichas virtuales; si faltan personas, los bots completan la mesa.`
    : `${t.variant === "omaha" ? "Pot-Limit Omaha · " : ""}Ciegas ${t.small_blind}/${t.big_blind} · ${t.seats} asientos · bots ${t.level_name} (${t.level_label})`;
  const tope = Math.min(t.max_buy_in, YO?.balance ?? t.max_buy_in);
  for (const id of ["#dlg-rango", "#dlg-buyin"]) {
    Object.assign($(id), {min: t.min_buy_in, max: Math.max(t.min_buy_in, tope), step: t.big_blind,
                          value: Math.max(t.min_buy_in, tope), disabled: t.min_buy_in === t.max_buy_in});
  }
  $("#dlg-saldo").textContent = `Tienes ${fmt(YO?.balance ?? 0)} fichas virtuales. Al levantarte, las fichas de la mesa vuelven a tu saldo.`;
  $("#dlg-ok").textContent = t.mode === "sitgo" ? `Inscribirme (${fmt(t.min_buy_in)})` : "Entrar";
  $("#dlg-error").textContent = "";
  $("#dlg-entrar").showModal();
});
$("#dlg-rango").addEventListener("input", e => $("#dlg-buyin").value = e.target.value);
$("#dlg-buyin").addEventListener("input", e => $("#dlg-rango").value = e.target.value);
$("#dlg-form").addEventListener("submit", async e => {
  if (e.submitter?.value !== "ok") return;
  e.preventDefault();
  $("#dlg-ok").disabled = true;
  try {
    const t = mesaElegida;
    if (t.mode === "sitgo") await api(`/api/sitgo/${encodeURIComponent(t.id)}/register`, {method: "POST"});
    else await api(`/api/tables/${encodeURIComponent(t.id)}/join`, {method: "POST", body: {buy_in: +$("#dlg-buyin").value}});
    $("#dlg-entrar").close();
    ir("#/mesa");
  } catch (err) { $("#dlg-error").textContent = err.message; }
  finally { $("#dlg-ok").disabled = false; }
});

// ---------------------------------------------------------------- mesa en tiempo real (WebSocket)
let socket = null, estado = null, anuncioPrevio = "", reintento = 0, relojTimer = null;

function cerrarSocket() {
  if (socket) { socket.onclose = null; socket.close(); socket = null; }
  clearInterval(relojTimer);
  $("#alerta-tiempo").hidden = true;
}

async function abrirMesa() {
  if (!LOBBY) LOBBY = await api("/api/lobby").catch(() => null);
  conectar();
}

function conectar() {
  cerrarSocket();
  socket = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  socket.onopen = () => { reintento = 0; $("#aviso-red").hidden = true; };
  socket.onmessage = e => {
    const msg = JSON.parse(e.data);
    if (msg.type === "error") { if (!msg.stale) avisar(msg.error); return; }
    if (!msg.started) { cargarYo(); ir("#/lobby"); return; }
    estado = msg;
    pintarMesa(estado);
  };
  socket.onclose = ev => {  // reconexión automática: el asiento se conserva en el servidor
    if (ev.code === 4401) { YO = null; ir("#/entrar"); return; }
    if (location.hash !== "#/mesa") return;
    reintento = Math.min(reintento + 1, 6);
    $("#aviso-red").textContent = "Conexión perdida. Reconectando…";
    $("#aviso-red").hidden = false;
    setTimeout(() => { if (location.hash === "#/mesa") conectar(); }, 500 * 2 ** reintento);
  };
}

function avisar(texto) { $("#anuncio").textContent = texto; alert(texto); }

function carta(c, clase = "") {
  if (!c) return `<span class="carta ${clase} dorso" aria-label="carta oculta"></span>`;
  const rango = c.slice(0, -1) === "T" ? "10" : c.slice(0, -1);
  const palo = c.slice(-1);
  return `<span class="carta ${clase} ${/[♥♦]/.test(palo) ? "roja" : ""}" aria-label="${esc(rango + palo)}">${esc(rango)}${esc(palo)}</span>`;
}

// Ángulo (grados; 90 = abajo, 270 = arriba) del asiento que está `rel` puestos a tu izquierda. Tú, abajo en el centro;
// el crupier, enfrente (arriba): los demás se reparten por los dos lados dejándole su hueco, así nadie se le sienta encima.
function anguloAsiento(rel, n) {
  if (rel === 0) return 90;
  const izq = Math.ceil((n - 1) / 2), der = n - 1 - izq;
  return rel <= izq ? 90 + 180 * rel / (izq + 1) : 270 + 180 * (rel - izq) / (der + 1);
}

function geometria(n, yo) {
  const movil = matchMedia("(max-width: 640px)").matches;
  const rx = movil ? 38 : 45, ry = movil ? 45 : 44;  // en móvil, 38: los asientos laterales no se salen de la pantalla
  const frente = (anguloAsiento(0, n) + 180) * Math.PI / 180;  // justo enfrente de tu asiento
  const crupier = {x: 50 + rx * Math.cos(frente), y: 50 + ry * Math.sin(frente)};
  return Object.assign(Array.from({length: n}, (_, i) => {
    const rel = ((i - (yo ?? 0)) % n + n) % n;  // tu asiento siempre abajo en el centro
    const a = anguloAsiento(rel, n) * Math.PI / 180;
    const x = 50 + rx * Math.cos(a), y = 50 + ry * Math.sin(a);
    const lerp = f => [50 + (x - 50) * f, 50 + (y - 50) * f];
    // silla: algo más afuera que el asiento y girada con el respaldo hacia fuera (mira al centro de la mesa)
    return {x, y, apuesta: lerp(0.55), dealer: [50 + (x - 50) * 0.7 + 5 * Math.sin(a), 50 + (y - 50) * 0.7 - 5 * Math.cos(a)],
      silla: [...lerp(1.1), Math.round(a * 180 / Math.PI + 90)]};
  }), {crupier});
}

// Apuesta de cada asiento: delante de él, hacia el centro, justo fuera de todo lo que ocupa el asiento (cartas,
// placa, nivel, medidor y última acción), sea cual sea su tamaño en esta pantalla. Un punto fijo del camino al
// centro no basta: tu asiento es más alto que los demás y sus cartas tapaban la apuesta.
const APUESTA_HUECO = 6;  // px libres entre el asiento y la ficha de la apuesta
function colocarApuestas() {
  const m = $("#mesa").getBoundingClientRect();
  if (!m.width) return;
  const asientos = $("#asientos").querySelectorAll(".asiento");
  for (const b of $("#asientos").querySelectorAll(".apuesta")) {
    const a = asientos[b.dataset.asiento];
    if (!a) continue;
    const r = [a, ...a.children].map(e => e.getBoundingClientRect()).filter(x => x.width)  // las cartas pueden salirse del asiento
      .reduce((u, x) => ({l: Math.min(u.l, x.left), t: Math.min(u.t, x.top), r: Math.max(u.r, x.right), b: Math.max(u.b, x.bottom)}),
        {l: Infinity, t: Infinity, r: -Infinity, b: -Infinity});
    const sx = (r.l + r.r) / 2 - m.left, sy = (r.t + r.b) / 2 - m.top;
    let dx = m.width / 2 - sx, dy = m.height / 2 - sy;
    const largo = Math.hypot(dx, dy) || 1;
    dx /= largo; dy /= largo;
    // distancia por el rayo hasta salir del asiento agrandado con media ficha y el hueco
    const k = Math.min(largo * .8,  // nunca hasta el centro (bote y comunitarias)
      ((r.r - r.l) / 2 + b.offsetWidth / 2 + APUESTA_HUECO) / Math.max(Math.abs(dx), 1e-6),
      ((r.b - r.t) / 2 + b.offsetHeight / 2 + APUESTA_HUECO) / Math.max(Math.abs(dy), 1e-6));
    b.style.setProperty("--bx", `${(sx + dx * k) / m.width * 100}%`);
    b.style.setProperty("--by", `${(sy + dy * k) / m.height * 100}%`);
  }
}

const memoriaCelebracion = {};
function pintarMesa(t) {
  const def = LOBBY?.tables.find(x => x.id === t.catalog_id);
  const torneo = t.tournament;
  const ciegas = torneo
    ? (t.status === "waiting" ? `Esperando jugadores: ${torneo.registered}/${torneo.seats}`
      : `Nivel ${torneo.level} · ciegas ${torneo.blinds.join("/")} · suben a ${torneo.next_blinds.join("/")} en ${torneo.hands_to_next_level} ${torneo.hands_to_next_level === 1 ? "mano" : "manos"}`)
    : `${t.pot_limit ? "Pot-Limit · " : ""}Ciegas ${t.blinds[0]}/${t.blinds[1]}`;
  $("#mesa-info").innerHTML = `<strong>${esc(def ? nombreMesa(def) : "Mesa")}</strong>${ciegas}${def ? ` · ${esc(def.level_name)} <span class="bot-esquina-txt">bots</span>` : ""} · Mano ${t.hand_number}`;

  const geo = geometria(t.players.length, t.my_seat);
  // el crupier (no juega: sin cartas, sin asiento, sin acciones) se sienta enfrente de ti
  $("#mesa").style.setProperty("--crx", `${geo.crupier.x}%`);
  $("#mesa").style.setProperty("--cry", `${geo.crupier.y}%`);
  const ultimas = {};
  const calle = t.history.length ? t.history[t.history.length - 1].street : null;
  for (const h of t.history) if (h.street === calle) ultimas[h.seat] = h;
  const final = t.result;
  const celebrando = celebracion(t, Date.now(), memoriaCelebracion);
  const recoger = cartasQueSeRetiran(t);  // antes de repintar: dónde estaban las cartas de quien acaba de retirarse
  $("#propina").hidden = t.my_seat == null;  // solo quien está sentado puede dar propina

  $("#asientos").innerHTML =t.players.map((p, i) => {
    const g = geo[i];
    const cel = claseCelebracion(celebrando, i);
    // la silla vacía solo donde no hay personaje sentado
    const silla = p.empty || p.out ? `<span class="silla" style="--sx:${g.silla[0]}%;--sy:${g.silla[1]}%;--sr:${g.silla[2]}deg"></span>` : "";
    if (p.empty) return `${silla}<div class="asiento vacio" style="--x:${g.x}%;--y:${g.y}%"><div class="placa"><div class="n">Libre</div></div></div>`;
    const tam = p.hero ? (t.hole_cards === 4 ? "omaha" : "") : "mini";
    const enMano = t.status !== "waiting" && t.hand_number > 0;
    const cartas = !enMano || p.out || p.folded ? "" :p.hole && p.hole.length
      ? p.hole.map(c => carta(c, tam)).join("")
      : Array.from({length: t.hole_cards || 2}, () => carta(null, "mini")).join("");
    const pos = enMano && !p.out ? p.position : "";  // abreviatura de engine.position_names (UTG, HJ, BTN…)
    const u = ultimas[i];
    const neto = final ? final.net[i] : null;
    const dealer = enMano && p.position === "BTN" ? `<span class="dealer" style="--dx:${g.dealer[0]}%;--dy:${g.dealer[1]}%" aria-label="botón del dealer">D</span>` : "";
    const apuesta = p.bet ? `<span class="apuesta" data-asiento="${i}" style="--bx:${g.apuesta[0]}%;--by:${g.apuesta[1]}%">${fmt(p.bet)}</span>` : "";
    const nota = p.out ? "Eliminado" : p.leaving ? "Se levanta" : neto ? `<span class="resultado-neto ${neto > 0 ? "gana" : "pierde"}">${neto > 0 ? "+" : ""}${fmt(neto)}</span>`
      : p.acting && !p.hero && t.seconds_left != null ? `<span class="reloj" data-reloj>${Math.ceil(t.seconds_left || 0)}</span>`
      : u ? esc(ACCIONES[u.action] || u.action) + (u.chips ? ` ${fmt(u.chips)}` : "") : "";
    const cobra = final?.winners?.some(w => w.seat === i) ? "gana-mano" : "";
    return `${silla}${dealer}${apuesta}<div class="asiento ${cobra} ${p.hero ? "heroe" : ""} ${p.folded || p.out ? "retirado" : ""} ${p.hero && t.your_turn ? "turno" : ""} ${p.acting && !p.hero ? "actuando" : ""}"
        style="--x:${g.x}%;--y:${g.y}%" aria-label="${esc(p.name)}${p.bot ? ", bot" : ""}${pos ? `, ${pos}` : ""}, ${fmt(p.stack)} fichas">
      <div class="cartas${cel.clase}"${cel.estilo}>${cartas}</div>
      <div class="placa"><span class="placa-av">${avatar(p.cosmetics, p.bot)}${nivelHTML(p)}</span>
        <div class="n">${esc(p.name)}</div>
        ${p.bot ? `<div class="estilo"><span class="bot-marca">bot</span> · ${esc(p.style)}</div>` : ""}
        <div class="s">${fmt(p.stack)}${pos ? `<span class="pos">${esc(pos)}</span>` : ""}</div></div>
      ${p.hero ? medidorManoHTML(t.hand_meter) : ""}
      <div class="ultima">${nota}</div>
    </div>`;
  }).join("");
  pintarPersonajes(t, geo);
  llevarAlCrupier(recoger);
  colocarApuestas();

  $("#bote").textContent = `Bote ${fmt(t.pot)}`;
  $("#comunitarias").innerHTML = Array.from({length: 5}, (_, i) => t.board[i] ? carta(t.board[i]) : `<span class="carta hueco"></span>`).join("");
  $("#fase").textContent = final ? (final.showdown ? "Showdown" : "Mano terminada") : t.status === "waiting" ? "En espera" : FASES[calle] || "Preflop";
  resaltarGanadoras(t);
  animarReparto(t);
  const evento = h => `${esc(FASES[h.street] || h.street)} · ${esc(h.name)} (${esc(h.position)}): ${esc(ACCIONES[h.action] || h.action)}${h.chips ? ` ${fmt(h.chips)}` : ""}`;
  $("#registro").innerHTML = t.history.map(h => `<li>${evento(h)}</li>`).join("");
  $("#registro").scrollTop = $("#registro").scrollHeight;  // lo último que pasó, siempre a la vista
  // plegado, el panel enseña solo el último evento; desplegado, toda la mano
  $("#registro-ultimo").innerHTML = t.history.length ? evento(t.history[t.history.length - 1]) : esc(tr("eventos.vacio"));
  pintarAcciones(t);
  celebrarAllIn(t);
  pintarChat(t);
  pintarRegalos(t);
  arrancarReloj(t);
}

// ---------------------------------------------------------------- reparto: cada carta sale del mazo del crupier
// El orden y el momento salen de reparto.js; aquí solo se pone en marcha la animación CSS de cada carta ya pintada.
// La mesa se repinta con cada mensaje: el retardo (negativo si ya había empezado) continúa el vuelo donde iba.
const memoriaReparto = {};
function animarReparto(t) {
  const plan = planReparto(t, memoriaReparto, performance.now());
  if (!Object.keys(plan).length || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const ahora = performance.now();
  const m = $(".crupier-figura").getBoundingClientRect();
  const mazo = [m.left + m.width / 2, m.top + m.height * .7];
  const asientos = $("#asientos").querySelectorAll(".asiento");
  const poner = (el, t0, clase) => {
    if (!el) return;
    const r = el.getBoundingClientRect();
    el.style.setProperty("--dx", `${Math.round(mazo[0] - r.left - r.width / 2)}px`);
    el.style.setProperty("--dy", `${Math.round(mazo[1] - r.top - r.height / 2)}px`);
    el.style.setProperty("--retardo", `${Math.round(t0 - ahora)}ms`);
    el.classList.add(clase);
  };
  for (const [clave, t0] of Object.entries(plan)) {
    const [tipo, a, b] = clave.split(":");
    if (tipo === "h") {
      const el = asientos[a]?.querySelectorAll(".cartas .carta")[b];
      poner(el, t0, el?.classList.contains("dorso") ? "reparto" : "reparto-boca");  // las tuyas llegan boca arriba
    } else if (tipo === "b") poner($("#comunitarias").children[a], t0, "reparto-boca");
    else asientos[a]?.querySelectorAll(".cartas .carta").forEach(el => poner(el, t0, "revela"));
  }
}

// Las cartas de la jugada ganadora (tablero y propias) quedan marcadas mientras se ve el resultado.
function resaltarGanadoras(t) {
  const mejores = new Set([...cartasGanadoras(t)].map(c => c.replace(/^T/, "10")));
  if (!mejores.size) return;
  document.querySelectorAll("#asientos .carta, #comunitarias .carta").forEach(el => {
    if (mejores.has(el.getAttribute("aria-label"))) el.classList.add("mejor");
  });
}

// ---------------------------------------------------------------- cartas retiradas: se deslizan hasta el crupier
// Van por una capa bajo el centro de la mesa y bajo los asientos: no tapan cartas, fichas ni botones. Cuando la
// mesa ya dice que esa persona se retiró, sus cartas ya no se pintan; aquí solo vuela una copia y desaparece.
const memoriaRetiro = {mano: null, retirados: new Set()};
function cartasQueSeRetiran(t) {
  if (memoriaRetiro.mano !== `${t.table_id}:${t.hand_number}`) {
    memoriaRetiro.mano = `${t.table_id}:${t.hand_number}`;
    memoriaRetiro.retirados = new Set();
  }
  const asientos = $("#asientos").querySelectorAll(".asiento");
  const salen = [];
  t.players.forEach((p, i) => {
    if (!p.folded || memoriaRetiro.retirados.has(i)) return;
    memoriaRetiro.retirados.add(i);
    const cartas = asientos[i]?.querySelectorAll(".cartas .carta");  // solo si se veían (no al entrar a media mano)
    if (cartas?.length) salen.push([...cartas].map(c => ({rect: c.getBoundingClientRect(), html: c.outerHTML})));
  });
  return salen;
}
function llevarAlCrupier(salen) {
  if (!salen.length || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const capa = $("#recogida"), base = capa.getBoundingClientRect(), d = $("#crupier").getBoundingClientRect();
  const destino = [d.left + d.width / 2 - base.left, d.top + d.height / 2 - base.top];
  for (const cartas of salen) cartas.forEach(({rect, html}, k) => {
    capa.insertAdjacentHTML("beforeend", html);
    const el = capa.lastElementChild;
    const x = rect.left - base.left, y = rect.top - base.top;
    el.style.cssText = `position:absolute;left:${x}px;top:${y}px;width:${rect.width}px;height:${rect.height}px;margin:0`;
    const dx = destino[0] - x - rect.width / 2, dy = destino[1] - y - rect.height / 2;
    el.animate([{transform: "none", opacity: 1}, {transform: `translate(${dx}px, ${dy}px) rotate(${k ? 20 : -20}deg) scale(.55)`, opacity: 0}],
      {duration: 520, delay: k * 60, easing: "cubic-bezier(.4,0,.2,1)", fill: "forwards"}).onfinish = () => el.remove();
  });
}

// ---------------------------------------------------------------- propina al crupier: 10 fichas virtuales de tu cartera
const PROPINA = 10;
let propinaPendiente = null;  // mismo id hasta que el servidor responda: un reintento no cobra dos veces
function decirCrupier(texto) {
  const globo = $("#crupier-dice");
  globo.textContent = texto;
  globo.hidden = false;
  globo.classList.remove("nuevo"); void globo.offsetWidth; globo.classList.add("nuevo");
  $("#anuncio").textContent = texto;
  clearTimeout(decirCrupier.t);
  decirCrupier.t = setTimeout(() => { globo.hidden = true; }, 3200);
}
// panel de eventos: plegado por defecto para dejar sitio a la mesa; se recuerda si lo abres
const panelEventos = document.querySelector("details.registro");
panelEventos.open = localStorage.getItem("rp_eventos") === "abierto";
panelEventos.addEventListener("toggle", () => localStorage.setItem("rp_eventos", panelEventos.open ? "abierto" : "plegado"));

function pintarCrupier() {
  $("#crupier-nombre").textContent = tr("crupier.nombre");
  $("#propina").textContent = tr("crupier.propina", {fichas: PROPINA});
  $("#propina").title = tr("crupier.propina_titulo", {fichas: PROPINA});
}
$("#propina").addEventListener("click", async () => {
  const b = $("#propina");
  if (b.disabled) return;
  if ((YO?.balance ?? 0) < PROPINA) return decirCrupier(tr("crupier.sin_fichas", {fichas: PROPINA}));
  b.disabled = true;
  propinaPendiente ||= crypto.randomUUID();
  try {
    const r = await api("/api/tables/tip", {method: "POST", body: {request_id: propinaPendiente}});
    propinaPendiente = null;
    YO = r;
    pintarCabecera();
    decirCrupier(tr("crupier.gracias"));
  } catch (err) {
    if (err.status) propinaPendiente = null;  // el servidor contestó (no cobró): la próxima es otra propina
    decirCrupier(err.message);
  } finally {
    b.disabled = false;
  }
});

// Personajes: los elementos se conservan entre mensajes (si no, cada acción reiniciaría sus animaciones);
// solo cambia la clase cuando cambia el estado real, y así cada reacción suena una vez.
function pintarPersonajes(t, geo) {
  const capa = $("#personajes");
  const pjs = asignarPersonajes(t.players);
  const caja = capa.getBoundingClientRect();
  const hueco = 52 + parseFloat(getComputedStyle(capa).getPropertyValue("--tam")) * 0.9;  // media placa + el personaje
  for (const el of [...capa.children]) if (+el.dataset.asiento >= t.players.length) el.remove();
  t.players.forEach((p, i) => {
    let el = capa.querySelector(`[data-asiento="${i}"]`);
    const pj = pjs[i], estado = pj && estadoPersonaje(t, i);
    if (!estado) { el?.remove(); return; }
    if (el?.dataset.pj !== pj.id) {
      el?.remove();
      capa.insertAdjacentHTML("beforeend", `<div class="pj" data-asiento="${i}" data-pj="${pj.id}">${personajeHTML(pj)}</div>`);
      el = capa.lastElementChild;
    }
    const {x, y} = geo[i], d = orientacion(pj, x, y);
    const lado = ladoPersonaje(x, caja.left + caja.width * x / 100, innerWidth, hueco);
    // arriba, hacia dentro de la mesa, taparía al crupier (pasa en móvil): sin personaje; su placa sigue con el avatar
    if (y < 35 && lado !== (x > 51 ? 1 : -1)) { el.remove(); return; }
    el.style.cssText = `--px:${x}%;--py:${y}%;--lado:${lado};--i:${i};--giro:${d.giro}deg;--espejo:${d.espejo ? -1 : 1};--hacia:${d.hacia}deg;--alza:${d.alza}deg`;  // mismos valores: no reinicia nada
    const clase = `${estado} ${momentoPersonaje(t, i, estado)}`.trim();
    if (el.dataset.estado !== clase) { el.className = `pj ${clase}`; el.dataset.estado = clase; }
  });
}

// ---------------------------------------------------------------- all-in: rótulo, fanfarria y fuegos (una vez por evento)
const memoriaAllIn = {};
let sonido = leerSonido(localStorage.getItem("rp_sonido"));
function celebrarAllIn(t) {
  const nuevos = nuevosAllIn(t, memoriaAllIn);
  if (!nuevos.length) return;
  // el aviso de texto va siempre, aunque no haya sonido ni animación; si además te toca, se dice después
  $("#anuncio").textContent = nuevos.map(anuncioAllIn).join(" ") + (t.your_turn ? " " + turnoAnuncio(t) : "");
  tocarFanfarria(sonido);
  const mesa = $("#mesa");
  mesa.querySelector(".allin-capa")?.remove();
  mesa.insertAdjacentHTML("beforeend", efectoAllInHTML(nuevos[nuevos.length - 1]));
  const capa = mesa.lastElementChild;
  setTimeout(() => capa.remove(), DURACION_ALLIN);
}
function pintarSonido() {
  const b = $("#sonido-silencio");
  b.setAttribute("aria-pressed", String(sonido.silencio));
  b.innerHTML = `<span aria-hidden="true">${sonido.silencio ? "🔇" : "🔊"}</span> <span class="sonido-texto">${esc(tr(sonido.silencio ? "sonido.silenciado" : "sonido.silenciar"))}</span>`;
  $("#sonido-volumen").value = sonido.volumen;
  $("#sonido-volumen").disabled = sonido.silencio;
  const r = $("#rueda-sonido");  // el mismo ajuste, junto a la rueda (en la tienda no está la barra de la mesa)
  r.setAttribute("aria-pressed", String(sonido.silencio));
  r.innerHTML = `<span aria-hidden="true">${sonido.silencio ? "🔇" : "🔊"}</span> ${esc(tr(sonido.silencio ? "sonido.silenciado" : "sonido.silenciar"))}`;
}
function guardarSonido() { localStorage.setItem("rp_sonido", JSON.stringify(sonido)); pintarSonido(); }
$("#sonido-silencio").addEventListener("click", () => { sonido.silencio = !sonido.silencio; guardarSonido(); });
$("#rueda-sonido").addEventListener("click", () => { sonido.silencio = !sonido.silencio; guardarSonido(); });
$("#sonido-volumen").addEventListener("input", e => { sonido.volumen = +e.target.value; guardarSonido(); });
$("#sonido-volumen").addEventListener("change", () => tocarFanfarria(sonido));  // al soltar: se oye el nivel elegido
pintarSonido();

// ---------------------------------------------------------------- reacciones, bloquear y denunciar
let chatVisto = "";
function pintarChat(t) {
  const msgs = t.chat || [];
  const firma = IDIOMA + ":" + msgs.map(m => m.id).join(",");
  if (firma === chatVisto) return;
  chatVisto = firma;
  const lista = $("#chat-lista");
  lista.innerHTML = msgs.length ? msgs.map(m => `<li>${lineaReaccion(m, IDIOMA)}
    ${YO && m.user_id !== YO.id ? `<span class="acciones-msg">
      <button type="button" data-bloquear="${m.user_id}" data-nombre="${esc(m.name)}">${esc(tr("reacciones.bloquear"))}</button>
      <button type="button" data-denunciar="${m.user_id}" data-msg="${m.id}" data-nombre="${esc(m.name)}">${esc(tr("reacciones.denunciar"))}</button></span>` : ""}</li>`).join("")
    : `<li class="nota">${esc(tr("reacciones.vacio"))}</li>`;
  lista.scrollTop = lista.scrollHeight;
  // plegada, la barra enseña solo la última reacción (bloquear y denunciar, al desplegar)
  $("#chat-ultimo").innerHTML = msgs.length ? lineaReaccion(msgs[msgs.length - 1], IDIOMA) : esc(tr("reacciones.vacio"));
}

function pintarIdioma() {
  $("#idioma").innerHTML = Object.keys(TEXTOS).map(c =>
    `<option value="${c}" lang="${c}" ${c === IDIOMA ? "selected" : ""}>${esc(TEXTOS[c]["idioma.nombre"])}</option>`).join("");
  aplicarTextos(document);
  $("#reacciones").innerHTML = botonesReaccion(IDIOMA);
  pintarSonido();
  pintarCrupier();
  pintarAvisoIntro();
  pintarPerfil();
}
pintarIdioma();
$("#idioma").addEventListener("change", e => {
  cambiarIdioma(e.target.value);
  pintarIdioma();
  if (estado?.started) pintarMesa(estado);
});

// barra de reacciones: plegada al entrar; el botón la abre y la cierra
$("#chat-abrir").addEventListener("click", () => {
  const abrir = $("#chat-abrir").getAttribute("aria-expanded") !== "true";
  $("#chat-abrir").setAttribute("aria-expanded", abrir);
  $("#chat-panel").hidden = !abrir;
  $(".chat").classList.toggle("abierta", abrir);
});

$("#chat-ocultar").checked = localStorage.getItem("chat-oculto") === "1";
$(".chat").classList.toggle("oculto", $("#chat-ocultar").checked);
$("#chat-ocultar").addEventListener("change", e => {
  localStorage.setItem("chat-oculto", e.target.checked ? "1" : "0");
  $(".chat").classList.toggle("oculto", e.target.checked);
});

// Pausa corta tras cada reacción: evita llegar al límite del servidor (5 cada 10 s), que es quien manda.
$("#reacciones").addEventListener("click", e => {
  const b = e.target.closest("[data-reaccion]");
  if (!b || !socket || socket.readyState !== 1) return;
  socket.send(JSON.stringify(mensajeReaccion(b.dataset.reaccion)));
  $("#anuncio").textContent = tr("reacciones.enviada", {texto: b.querySelector("span:not(.icono)").textContent});
  const botones = $("#reacciones").querySelectorAll("button");
  botones.forEach(x => x.disabled = true);
  setTimeout(() => botones.forEach(x => x.disabled = false), 2000);
});

// ---------------------------------------------------------------- regalos (gratis y solo visuales: no tocan la partida)
const memoriaRegalos = {};
let regaloPara = null, regaloCat = CATEGORIAS[0], regaloEspera = false, regalosFirma = "";
function abrirRegalos(abrir) {
  $("#regalos-abrir").setAttribute("aria-expanded", abrir);
  $("#regalos-panel").hidden = !abrir;
  $("#regalos").classList.toggle("abierta", abrir);
}
function pintarRegalos(t) {
  $("#regalos").hidden = t.my_seat == null;  // regala quien está sentado
  if (regaloPara != null && (t.players[regaloPara]?.empty || regaloPara === t.my_seat)) regaloPara = null;
  const otros = t.players.map((p, i) => ({p, i})).filter(({p, i}) => !p.empty && i !== t.my_seat);
  const firma = [IDIOMA, regaloCat, regaloPara, regaloEspera, ...otros.map(({p, i}) => `${i}:${p.name}`)].join("|");
  if (firma !== regalosFirma) {  // solo si cambia algo: repintar en cada mensaje quitaría el foco del teclado
    regalosFirma = firma;
    $("#regalos-destinos").innerHTML = otros.length ? otros.map(({p, i}) =>
      `<button type="button" class="regalos-destino" data-para="${i}" aria-pressed="${i === regaloPara}">${esc(p.name)}${p.bot ? ` <span class="bot-marca">bot</span>` : ""}</button>`).join("")
      : `<span class="nota">${esc(tr("regalos.nadie"))}</span>`;
    $("#regalos-catalogo").innerHTML = catalogoHTML(regaloCat, regaloPara != null && !regaloEspera, (k, v) => esc(tr(k, v)))
      + (regaloPara == null && otros.length ? `<p class="regalos-aviso">${esc(tr("regalos.elige"))}</p>` : "");
  }
  animarRegalos(t);
}
function centroAvatar(i, base) {
  const a = $("#asientos").querySelectorAll(".asiento")[i];
  const r = (a?.querySelector(".placa-av") || a)?.getBoundingClientRect();
  return r ? {x: r.left + r.width / 2 - base.left, y: r.top + r.height / 2 - base.top} : null;
}
function animarRegalos(t) {
  const nuevos = nuevosRegalos(t, memoriaRegalos);
  if (!nuevos.length) return;
  $("#anuncio").textContent = nuevos.map(g => anuncioRegalo(g, tr)).join(" ");
  const mesa = $("#mesa");
  let capa = mesa.querySelector(".regalos-capa");
  if (!capa) { mesa.insertAdjacentHTML("beforeend", `<div class="regalos-capa" aria-hidden="true"></div>`); capa = mesa.lastElementChild; }
  const base = mesa.getBoundingClientRect();
  const quieto = matchMedia("(prefers-reduced-motion: reduce)").matches;
  for (const g of nuevos) {
    const o = centroAvatar(g.from_seat, base), d = centroAvatar(g.to_seat, base);
    if (!d) continue;
    capa.insertAdjacentHTML("beforeend", regaloHTML(g, o || d, d, (k, v) => esc(tr(k, v))));
    const el = capa.lastElementChild;
    setTimeout(() => el.remove(), quieto ? 1800 : REGALO_TOTAL);
    tocarRegalo(sonido, g.key, quieto ? 0 : REGALO_VUELO / 1000);
  }
  while (capa.children.length > REGALOS_A_LA_VEZ) capa.firstElementChild.remove();  // nunca se acumulan
}
$("#regalos-abrir").addEventListener("click", () => abrirRegalos($("#regalos-abrir").getAttribute("aria-expanded") !== "true"));
// tocar a otro jugador en la mesa: lo elige como destinatario y abre el catálogo
$("#asientos").addEventListener("click", e => {
  const a = e.target.closest(".asiento");
  if (!a || a.classList.contains("heroe") || a.classList.contains("vacio") || !estado || estado.my_seat == null) return;
  regaloPara = [...$("#asientos").querySelectorAll(".asiento")].indexOf(a);
  abrirRegalos(true);
  pintarRegalos(estado);
  $("#regalos-panel").scrollIntoView({block: "nearest", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth"});
});
$("#regalos-panel").addEventListener("click", e => {
  const b = e.target.closest("button");
  if (!b || !estado) return;
  if (b.dataset.para) regaloPara = +b.dataset.para;
  else if (b.dataset.cat) regaloCat = b.dataset.cat;
  else if (b.dataset.regalo && regaloPara != null && socket?.readyState === 1 && !regaloEspera) {
    socket.send(JSON.stringify({type: "gift", key: b.dataset.regalo, to_seat: regaloPara}));
    regaloEspera = true;  // pausa corta: el límite real (3 cada 10 s) lo pone el servidor
    setTimeout(() => { regaloEspera = false; if (estado) pintarRegalos(estado); }, 1500);
  } else return;
  pintarRegalos(estado);
  const k = ["para", "cat", "regalo"].find(x => b.dataset[x]);  // el foco vuelve al mismo botón tras repintar
  $(`#regalos-panel [data-${k}="${b.dataset[k]}"]`)?.focus();
});

let denuncia = null;
$("#chat-lista").addEventListener("click", async e => {
  const b = e.target.closest("button");
  if (!b) return;
  if (b.dataset.bloquear) {
    if (!confirm(tr("reacciones.bloquear_confirmar", {nombre: b.dataset.nombre}))) return;
    try { await api("/api/blocks", {method: "POST", body: {user_id: +b.dataset.bloquear}}); chatVisto = ""; avisar(tr("reacciones.bloqueado", {nombre: b.dataset.nombre})); }
    catch (err) { avisar(err.message); }
  } else if (b.dataset.denunciar) {
    denuncia = {target_user_id: +b.dataset.denunciar, message_id: +b.dataset.msg};
    $("#den-quien").textContent = tr("reacciones.denunciar_aviso", {nombre: b.dataset.nombre});
    $("#den-error").textContent = "";
    $("#den-detalle").value = "";
    $("#dlg-denuncia").showModal();
  }
});

$("#dlg-denuncia").addEventListener("close", async () => {
  if ($("#dlg-denuncia").returnValue !== "ok" || !denuncia) return;
  try {
    const r = await api("/api/reports", {method: "POST", body: {...denuncia, reason: $("#den-motivo").value, details: $("#den-detalle").value || null}});
    avisar(r.message);
  } catch (err) { avisar(err.message); }
  denuncia = null;
});

const memoriaAlerta = {};
function pintarAlerta(a, heroe) {
  const el = $("#alerta-tiempo");
  el.hidden = !a;
  if (!a) return;
  el.textContent = a.texto;
  el.classList.toggle("tuya", heroe);
  if (a.nuevo) $("#anuncio").textContent = a.texto;  // una vez por turno, también sin ver la pantalla
  if (a.pitido && heroe) tocarPitido(sonido);         // suena solo en tu turno: el de los demás no te concierne
}

function arrancarReloj(t) {  // cuenta atrás local entre mensajes; el servidor es quien decide el tiempo
  clearInterval(relojTimer);
  const tick = () => {
    const resto = t.seconds_left == null ? 0 : Math.max(0, fin - Date.now());
    const s = Math.ceil(resto / 1000);
    document.querySelectorAll("[data-reloj]").forEach(el => { el.textContent = s; el.classList.toggle("urgente", s <= AVISO_SEGUNDOS); });
    document.querySelectorAll("[data-barra]").forEach(el => {
      el.style.setProperty("--resto", (resto / 1000 / (t.turn_seconds || 1)).toFixed(3));
      el.classList.toggle("urgente", s <= AVISO_SEGUNDOS);
    });
    pintarAlerta(alertaTiempo(t, s, memoriaAlerta), !!t.your_turn);
  };
  const fin = Date.now() + (t.seconds_left || 0) * 1000;
  tick();  // con cada estado nuevo: si el turno cambió o terminó, el aviso se va ya
  if (t.seconds_left != null) relojTimer = setInterval(tick, 100);
}

let votoSiguiente = null;  // mano en la que ya pulsaste «Siguiente mano»
function pintarAcciones(t) {
  const panel = $("#panel-accion");
  panel.classList.toggle("tu-turno", !!t.your_turn);
  const yo = t.my_seat != null ? t.players[t.my_seat] : null;
  let anuncio = "";
  if (t.your_turn) {
    panel.innerHTML = turnoHTML(t, fmt);
    anuncio = turnoAnuncio(t);
  } else if (t.tournament && t.tournament.finished) {
    const puesto = t.tournament.hero_place;
    const final = puesto === 1 ? `¡Has ganado el Sit & Go! +${fmt(t.tournament.prize)} fichas virtuales.` : puesto ? `Terminaste en ${puesto}.º lugar.` : "El torneo ha terminado.";
    panel.innerHTML = `<span class="banner-resultado">${final}</span><button class="btn gold" data-accion="salir">Volver al lobby</button>`;
    anuncio = final;
  } else if (t.queued) {
    panel.innerHTML = `<span class="estado">Te sentarás al empezar la próxima mano.</span>`;
  } else if (t.status === "waiting" && t.tournament) {
    panel.innerHTML = `<span class="estado">Inscrito. Esperando a otros jugadores (${t.tournament.registered}/${t.tournament.seats}); si no llegan, los bots completarán la mesa.</span>
      <button class="btn ghost" data-accion="salir">Anular inscripción</button>`;
  } else if (t.result && t.my_seat != null) {
    const neto = t.result.net[t.my_seat];
    const tuyo = neto > 0 ? `Ganaste ${fmt(neto)} fichas.` : neto < 0 ? `Perdiste ${fmt(-neto)} fichas.` : "Mano terminada.";
    anuncio = [...lineasResultado(t, tr, fmt), tuyo].join(" ");
    const pedida = votoSiguiente === `${t.table_id}:${t.hand_number}`;
    // quién cobra, cuánto y con qué: bajo la mesa, donde no pisa asientos ni cartas; se queda toda la pausa entre manos
    const lineas = lineasResultado(t, tr, fmt).map(l => `<span>${esc(l)}</span>`).join("");
    panel.innerHTML = `${lineas ? `<span class="resultado-lineas">${lineas}</span>` : ""}<span class="banner-resultado">${esc(tuyo)}</span>
      <span class="estado">${esc(tr(pedida ? "resultado.esperando" : "resultado.pronto"))}</span>
      <button class="btn ghost" data-accion="siguiente"${pedida ? " disabled" : ""}>${esc(tr("resultado.siguiente"))}</button>`;
  } else if (yo && yo.leaving) {
    panel.innerHTML = `<span class="estado">Te levantarás al terminar esta mano.</span>`;
  } else {
    const quien = t.players.find(p => p.acting);
    panel.innerHTML = `<span class="estado">${quien ? `Le toca a ${esc(quien.name)}…` : "Repartiendo…"}</span>`;
  }
  if (anuncio && anuncio !== anuncioPrevio) $("#anuncio").textContent = anuncio;
  anuncioPrevio = anuncio;
  // el foco va a Pasar/Igualar, nunca a Retirarse: un Enter distraído no puede tirar la mano
  if (t.your_turn) panel.querySelector("[data-defecto]")?.focus({preventScroll: true});
}

$("#panel-accion").addEventListener("input", e => {
  if (!["subida-rango", "subida-valor"].includes(e.target.id)) return;
  const v = e.target.value;
  $("#subida-rango").value = v;
  $("#subida-valor").value = v;
  $("#subida-total").textContent = fmt(estado.players[estado.my_seat].bet + +v);
});
$("#panel-accion").addEventListener("click", async e => {
  const p = e.target.closest("[data-preset]");
  if (p) {
    $("#subida-valor").value = $("#subida-rango").value = p.dataset.preset;
    $("#subida-total").textContent = fmt(estado.players[estado.my_seat].bet + +p.dataset.preset);
    return;
  }
  const b = e.target.closest("[data-accion]");
  if (!b) return;
  const accion = b.dataset.accion;
  if (accion === "salir") { await levantarse(); return; }
  if (accion === "siguiente") {  // acorta la pausa del resultado (cuando todas las personas sentadas lo piden)
    votoSiguiente = `${estado.table_id}:${estado.hand_number}`;
    b.disabled = true;
    b.previousElementSibling.textContent = tr("resultado.esperando");
    api("/api/tables/next", {method: "POST"}).catch(err => avisar(err.message));
    return;
  }
  $("#panel-accion").querySelectorAll("button").forEach(x => x.disabled = true);
  socket?.send(JSON.stringify(mensajeAccion(accion, estado, $("#subida-valor")?.value)));
});

async function levantarse() {
  try {
    const r = await api("/api/tables/leave", {method: "POST"});
    if (r.status === "left") { await cargarYo(); ir("#/lobby"); }
  } catch (err) { avisar(err.message); }
}
$("#levantarse").addEventListener("click", levantarse);
addEventListener("resize", () => { if (estado && !$("#view-mesa").hidden) pintarMesa(estado); });


// ---------------------------------------------------------------- términos e intro de arranque
function pintarAvisoIntro() {
  const aviso = $("#intro-aviso");
  if (!aviso) return;  // la intro ya se fue
  aviso.innerHTML = `${esc(tr("intro.edad", {edad: EDAD_MINIMA}))} · ${esc(tr("intro.bots"))} · ${esc(tr("intro.acepta"))}
    <button type="button" class="enlace" data-terminos>${esc(tr("intro.terminos"))}</button>`;
}

document.addEventListener("click", e => {
  if (!e.target.closest("[data-terminos]")) return;
  $("#terminos-texto").innerHTML = Array.from({length: 8}, (_, i) =>
    `<h3>${esc(tr(`terminos.t${i + 1}`))}</h3><p>${esc(tr(`terminos.p${i + 1}`, {edad: EDAD_MINIMA}))}</p>`).join("");
  $("#terminos").showModal();
});

// La intro tapa la sala hasta que la primera vista, las fuentes y las imágenes de la mesa han cargado,
// y se va en cuanto están, tras un mínimo de INTRO_MIN_MS (el vídeo dura 6 s; no se espera a que acabe). Sin movimiento o sin vídeo: queda el fotograma fijo.
function arrancar() {
  const intro = $("#intro"), video = $("#intro-video"), barra = $("#intro-barra");
  const quieto = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const sinVideo = () => intro.classList.add("sin-video");
  video.addEventListener("error", sinVideo, true);  // también el error de <source>
  if (!quieto) video.play().catch(sinVideo);
  const imagen = src => new Promise(listo => { const i = new Image(); i.onload = i.onerror = listo; i.src = src; });
  const tareas = [mostrar(), document.fonts?.ready,
    ...["/sala/salon.svg", "/sala/silla.svg", "/sala/crupier.webp", ...PERSONAJES.map(p => `/sala/personajes/${p.id}.webp`)].map(imagen)];
  const pintar = hechas => {
    const pct = progresoIntro(hechas, tareas.length);
    barra.style.setProperty("--progreso", `${pct}%`);
    barra.setAttribute("aria-valuenow", pct);
  };
  pintar(0);
  // shortcut: si algo se cuelga 15 s se abre igual; la sala enseña sus propios errores de red
  const espera = ms => new Promise(r => setTimeout(r, ms));
  Promise.all([Promise.race([seguirCarga(tareas, pintar), espera(15000)]), espera(INTRO_MIN_MS)]).then(() => {
    intro.setAttribute("aria-busy", "false");
    intro.classList.add("fuera");
    setTimeout(() => intro.remove(), quieto ? 0 : 400);
  });
}
arrancar();
