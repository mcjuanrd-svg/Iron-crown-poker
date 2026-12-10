/* Iron Crown Poker: entrada, lobby y mesa en tiempo real. El servidor decide todo; aquí solo se muestra y se pide. */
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

// ---------------------------------------------------------------- ilustraciones por modalidad
// Cara de cada entrada (ya trae su nombre escrito) y, encima, una capa con el brillo dorado de ese nombre.
// Las ilustraciones anteriores (lobby/arte-*.webp) se conservan como copia.
const ARTE = Object.fromEntries(["cash", "omaha", "sitgo"].map(id =>
  [id, `<img src="/sala/lobby/entrada-${id}.webp" alt="" draggable="false"><img class="brillo-nombre" src="/sala/lobby/entrada-${id}-brillo.webp" alt="" draggable="false">`]));
const ACCIONES = {fold: "Se retira", check: "Pasa", call: "Iguala", bet: "Apuesta", raise: "Sube", all_in: "All-in",
  small_blind: "Pone la SB", big_blind: "Pone la BB"};
// etiqueta de color bajo la placa: amarillo pasa, rojo se retira, verde iguala/apuesta/sube, verde fuerte all-in,
// negro las ciegas («BB 200»: la cantidad es la que puso, de la mesa)
function etiquetaAccion(u) {
  const ciega = {small_blind: "SB", big_blind: "BB"}[u.action];
  const todo = u.action === "all_in" || u.all_in;
  const clase = ciega ? "ac-ciega" : u.action === "fold" ? "ac-retira" : u.action === "check" ? "ac-pasa" : todo ? "ac-allin" : "ac-sube";
  const texto = ciega ? `${ciega} ${fmt(u.chips)}` : (todo ? ACCIONES.all_in : ACCIONES[u.action] || u.action) + (u.chips ? ` ${fmt(u.chips)}` : "");
  return `<span class="accion-chip ${clase}">${esc(texto)}</span>`;
}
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
  if (ruta.startsWith("#/tienda") !== rutaActual.startsWith("#/tienda")) {  // entras o sales de la tienda (la rueda)
    musicaEnTienda = ruedaGirando = false; clearTimeout(reanudarMusica); pararTics();
  }
  rutaActual = ruta;
  sonarMusica();  // en la mesa se pausa; al volver al lobby sigue donde iba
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
const NOTA_ENTRADA = $("#entrar-nota").textContent;
// solo desarrollo: la pestaña «Desarrollo» aparece si el servidor está en modo pruebas y lo abres en este ordenador
api("/api/dev/status").then(() => { $("#pestana-dev").hidden = false; }).catch(() => {});
$("#entrar-form .pestanas").addEventListener("click", e => {
  const b = e.target.closest("[data-modo]");
  if (!b) return;
  modo = b.dataset.modo;
  document.querySelectorAll(".pestana").forEach(x => x.setAttribute("aria-selected", x === b));
  $("#campos-cuenta").hidden = modo === "invitado" || modo === "desarrollo";
  $("#fila-edad").hidden = modo === "entrar";
  $("#nota-clave").hidden = modo !== "registro";
  $("#entrar-clave").autocomplete = modo === "registro" ? "new-password" : "current-password";
  $("#entrar-boton").textContent = {invitado: "Entrar como invitado", entrar: "Iniciar sesión", registro: "Crear cuenta",
    desarrollo: tr("entrada.dev_boton")}[modo];
  $("#entrar-nota").textContent = modo === "desarrollo" ? tr("entrada.dev_nota") : NOTA_ENTRADA;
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
      : modo === "desarrollo" ? await api("/api/dev/login", {method: "POST", body: {age_confirmed: true}})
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
// La tienda es la vista de la rueda: allí la música del lobby calla hasta que una tirada termina (y suena el premio).
let ruedaGirando = false, musicaEnTienda = false, pararTics = () => {}, reanudarMusica = null;
const finFanfarria = notas => Math.round(Math.max(...notas.map(([, ini, dur]) => ini + dur)) * 1000) + 100;  // ms
async function cargarRueda(girando = false) {
  try { RUEDA = await api("/api/wheel"); } catch (err) { aviso(`No se pudo cargar la rueda: ${err.message}`); return; }
  if (!$("#rueda .rueda-img")) $("#rueda").innerHTML = ruedaHTML(IDIOMA);
  $("#rueda-tabla").innerHTML = tablaProbabilidades(RUEDA.odds, IDIOMA);  // en «Normas y avisos», no junto a la rueda
  const e = estadoRueda(RUEDA);
  $("#rueda-girar").disabled = girando || !e.activo;
  $("#rueda-girar").classList.toggle("rueda-girar-listo", !girando && e.activo);
  $(".rueda-marco").classList.toggle("rueda-lista", !girando && e.activo);  // la rueda entera invita a tocarla
  $("#rueda-estado").textContent = e.texto;
}
$("#rueda-girar").addEventListener("click", async () => {
  const boton = $("#rueda-girar");
  boton.disabled = true;
  boton.classList.remove("rueda-girar-listo");
  $(".rueda-marco").classList.remove("rueda-lista");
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
  const rueda = $("#rueda"), desde = anguloRueda;
  // el premio lo dice el servidor; Math.random solo varía dónde, dentro de su casilla, se para (nunca en una barra)
  anguloRueda = anguloFinal(r.spin.chips, anguloRueda, Math.random());
  const terminar = () => {
    pararTics();  // la rueda ya está quieta y el premio, a la vista: los tics callan aquí
    ruedaGirando = false;
    // la música vuelve, con fundido, cuando acaba la fanfarria del premio (sin ella, al momento): nunca se pisan
    clearTimeout(reanudarMusica);
    reanudarMusica = setTimeout(() => { musicaEnTienda = true; sonarMusica(true); }, ganancia(sonido) ? finFanfarria(fanfarriaDe(r.spin)) : 0);
    resaltar($("#rueda-resultado"), resultadoRueda(r.spin, IDIOMA));
    celebrarPremio(r.spin);  // solo aquí: cuando el premio ya se anuncia
    boton.textContent = tr("rueda.girar");
    cargarYo();
    cargarRueda();
  };
  const reducido = matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (!reducido) {  // tics al ritmo real del giro: la misma curva y duración que la transición de .rueda
    const cs = getComputedStyle(rueda);
    const curva = (cs.transitionTimingFunction.match(/[\d.]+/g) || [.25, .1, .25, 1]).map(Number);
    ruedaGirando = true;
    pararTics();
    pararTics = tocarRueda(sonido, ticsRueda(anguloRueda - desde, 8, parseFloat(cs.transitionDuration) * 1000, curva));
  }
  rueda.style.transform = `rotate(${anguloRueda}deg)`;
  if (reducido) terminar();
  else rueda.addEventListener("transitionend", terminar, {once: true});
});

// Tocar o hacer clic en cualquier punto de la rueda la gira: hace lo mismo que el botón «Girar la rueda» (que sigue ahí
// para el teclado). Un toque = un giro: el botón se desactiva al instante y no vuelve hasta que la rueda para; un
// segundo toque mientras gira, o si aún no toca, no hace nada. «click» llega una sola vez por toque y nunca al deslizar.
$(".rueda-marco").addEventListener("click", e => {
  const m = e.currentTarget.getBoundingClientRect();
  const aro = m.width * 0.835 / 2;  // radio del aro en la imagen (fuera del círculo, la espada y el hueco no cuentan)
  if (Math.hypot(e.clientX - m.left - m.width / 2, e.clientY - m.top - m.height / 2) > aro) return;
  const boton = $("#rueda-girar");
  if (!boton.disabled) boton.click();
});

// Celebración del premio: mensaje grande, fanfarria y fuegos de fondo durante unos segundos. No tapa controles
// (no recibe clics) y el texto accesible es el de #rueda-resultado. Sin movimiento: el mensaje aparece quieto.
let premioTimer = null;
const fanfarriaDe = spin => nivelPremio(spin.chips).nivel === "millon" ? FANFARRIA_JACKPOT : FANFARRIA_PREMIO;
function celebrarPremio(spin) {
  const capa = $("#premio-capa");
  clearTimeout(premioTimer);
  capa.innerHTML = celebracionPremioHTML(spin, IDIOMA);
  capa.hidden = false;
  tocarFanfarria(sonido, fanfarriaDe(spin));
  // JACKPOT: la rueda brilla en oro mientras dura la celebración (sin movimiento: brillo quieto)
  const marco = $(".rueda-marco");
  marco.classList.toggle("rueda-jackpot", nivelPremio(spin.chips).nivel === "millon");
  setTimeout(() => marco.classList.remove("rueda-jackpot"), DURACION_PREMIO);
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
  $("#categorias").innerHTML = LOBBY.categories.map(c => `<button class="categoria${$("#modal-mesas").open && c.id === categoria ? " elegida" : ""}" aria-haspopup="dialog" data-cat="${c.id}">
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

const VARIANTE_OMAHA = {omaha: "omaha.4cartas", omaha5: "omaha.5cartas"};

function nombreMesa(t) {
  if (t.name) return t.name;  // las mesas de Cash tienen nombre propio
  const c = LOBBY.categories.find(x => x.id === t.category);
  return `${c.name} · ${t.stakes_name}`;
}

function pintarMesas() {
  $("#lista-mesas").className = categoria === "cash" ? "lista-mesas cash-escenario"
    : categoria === "omaha" ? "lista-mesas cash-escenario omaha-escenario" : "lista-mesas";
  if (categoria === "cash") return pintarCash();
  if (categoria === "omaha") return pintarOmaha();
  const ciegas = $("#f-ciegas").value, nivel = $("#f-nivel").value, abiertas = $("#f-abiertas").checked;
  const mesas = LOBBY.tables.filter(t => t.category === categoria
    && (!ciegas || (t.stakes || t.stakes_name) === ciegas) && (!nivel || String(t.level) === nivel)
    && (!abiertas || t.humans < t.seats));
  if (!mesas.length) { $("#lista-mesas").innerHTML = `<div class="vacio">Ninguna mesa coincide con los filtros.</div>`; return; }
  $("#lista-mesas").innerHTML = mesas.map(t => {
    const barra = Array.from({length: t.seats}, (_, i) => `<i class="${i < t.humans ? "lleno" : ""}"></i>`).join("");
    const buyin = t.category === "sitgo" ? `Inscripción ${fmt(t.min_buy_in)} · premio ${fmt(t.prize_min)} – ${fmt(t.prize_max)}` : `Buy-in ${fmt(t.min_buy_in)} – ${fmt(t.max_buy_in)}`;
    const gente = t.category === "sitgo"
      ? (t.registered ? `${t.registered}/3 inscritos esperando` : "Sin inscritos ahora")
      : `${t.humans} ${t.humans === 1 ? "persona" : "personas"}`;
    const boton = t.you_are_seated ? `<a class="btn gold small" href="#/mesa">Volver</a>`
      : `<button class="btn gold small llamada" data-unirse="${t.id}">${t.mode === "sitgo" ? "Inscribirse" : "Entrar"}</button>`;
    return `<div class="fila-mesa ${t.you_are_seated ? "sentado" : ""}">
      <div><div class="nombre">${esc(nombreMesa(t))}</div><div class="sub">${t.category === "sitgo" ? "Ciegas dobles cada 2 manos" : `Mesa ${esc(t.id.split("-")[1])}`}</div></div>
      <div class="dato">Ciegas ${t.small_blind}/${t.big_blind}<div class="sub">${t.category === "sitgo" ? `Stack inicial ${fmt(t.starting_stack)}` : t.variant.startsWith("omaha") ? "Pot-Limit" : "No-Limit"}</div></div>
      <div class="dato">${buyin}</div>
      <div class="dato" aria-label="${gente}">${gente}<div class="asientos-barra" aria-hidden="true">${barra}</div></div>
      <div>${esc(t.level_name)}<div class="sub">${esc(t.level_label)}</div></div>
      <div class="unirse">${boton}</div>
    </div>`;
  }).join("");
}

// ---------------------------------------------------------------- Cash: seis tarjetas sobre el arte de la sala
// El arte (cash/*.webp) no lleva textos: nombre, ciegas, buy-in, asientos y candado salen del servidor.
// El candado es solo aviso: el servidor vuelve a comprobar el nivel al sentarse (tables.Registry.join_cash).
const miles = n => Number(n).toLocaleString("es-ES", {useGrouping: "always"});  // 1.000 también con cuatro cifras
const ICONO_CANDADO = `<svg viewBox="0 0 24 28" aria-hidden="true"><path d="M6 12V8a6 6 0 0 1 12 0v4" fill="none" stroke="#e9c46a" stroke-width="3"/>
  <rect x="2" y="12" width="20" height="15" rx="3" fill="url(#cc-oro)" stroke="#5a3a08"/><circle cx="12" cy="18.5" r="2.2" fill="#3a2404"/>
  <path d="M11 19.5h2l.6 4h-3.2z" fill="#3a2404"/><defs><linearGradient id="cc-oro" x1="0" y1="0" x2="0" y2="1">
  <stop offset="0" stop-color="#fff0b0"/><stop offset=".5" stop-color="#e9b33d"/><stop offset="1" stop-color="#9c6410"/></linearGradient></defs></svg>`;
const ICONO_GENTE = `<svg viewBox="0 0 32 24" aria-hidden="true"><g fill="#f1c24e" stroke="#5a3a08" stroke-width="1">
  <circle cx="21" cy="7" r="5"/><path d="M11 23c0-6 4.5-9 10-9s10 3 10 9z"/><circle cx="11" cy="8" r="4.5"/><path d="M1 23c0-5.5 4-8.5 10-8.5 2 0 3.6.4 5 1-2.6 1.8-4 4.3-4 7.5z"/></g></svg>`;
let cartaElegida = null, entrandoMesa = false;
const sinMovimiento = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

function pintarCash() {
  cartaElegida = null; entrandoMesa = false;
  const tuyo = LOBBY.player_level ?? 1;
  $("#lista-mesas").innerHTML = `<h3 class="sr-only">${esc(tr("cash.titulo"))}</h3>` + LOBBY.tables.filter(t => t.category === "cash").map(t => {
    const bloqueada = tuyo < t.min_player_level, nombre = nombreMesa(t);
    const gente = Math.min(t.humans, t.seats);
    const estado = bloqueada
      ? `<span class="cc-icono">${ICONO_CANDADO}</span><span><b>${esc(tr("cash.nivel", {n: t.min_player_level}))}</b><small>${esc(tr("cash.nivel_sub"))}</small></span>`
      : `<span class="cc-icono">${ICONO_GENTE}</span><span aria-label="${esc(tr("cash.jugadores_aria", {n: gente, total: t.seats}))}"><b>${gente} / ${t.seats}</b><small>${esc(tr("cash.jugadores_sub"))}</small></span>`;
    const boton = t.you_are_seated
      ? `<a class="cc-entrar" href="#/mesa">${esc(tr("cash.volver"))}</a>`
      : `<button class="cc-entrar" type="button" data-carta="${esc(t.id)}" ${bloqueada
          ? `aria-disabled="true" aria-label="${esc(tr("cash.bloqueada_aria", {mesa: nombre, n: t.min_player_level, tuyo}))}"`
          : `aria-label="${esc(tr("cash.entrar_aria", {mesa: nombre}))}"`}>${esc(tr("cash.entrar"))}</button>`;
    return `<article class="carta-cash${bloqueada ? " bloqueada" : ""}${t.you_are_seated ? " sentado" : ""}" data-mesa="${esc(t.id)}">
      <h4 class="cc-nombre">${esc(nombre)}</h4>
      <p class="cc-estado">${estado}</p>
      <p class="cc-datos"><span><b class="cc-juego">NLH</b><i aria-hidden="true">|</i>${esc(tr("cash.ciegas", {sb: miles(t.small_blind), bb: miles(t.big_blind)}))}</span>
        <span>${esc(tr("cash.buyin", {min: miles(t.min_buy_in), max: miles(t.max_buy_in)}))}</span></p>
      ${boton}
    </article>`;
  }).join("");
}

// ---------------------------------------------------------------- Omaha: seis tarjetas sobre su fondo, como Cash
// El arte definitivo (omaha/omaha-N.webp) ya lleva nombre, variante, ciegas, buy-in y su botón ENTRAR: la página solo
// pone la zona de clic sobre ese ENTRAR y los datos reales para lectores de pantalla. Mismos efectos y misma entrada
// que Cash (elegirCarta); el nivel lo vuelve a comprobar el servidor al sentarse.
function pintarOmaha() {
  cartaElegida = null; entrandoMesa = false;
  const tuyo = LOBBY.player_level ?? 1;
  $("#lista-mesas").innerHTML = `<h3 class="sr-only">${esc(tr("omaha.titulo"))}</h3>` + LOBBY.tables.filter(t => t.category === "omaha").map(t => {
    const bloqueada = tuyo < t.min_player_level, nombre = nombreMesa(t);
    const datos = [tr(VARIANTE_OMAHA[t.variant]), "Pot-Limit", tr("cash.ciegas", {sb: miles(t.small_blind), bb: miles(t.big_blind)}),
      tr("cash.buyin", {min: miles(t.min_buy_in), max: miles(t.max_buy_in)}),
      tr("cash.jugadores_aria", {n: Math.min(t.humans, t.seats), total: t.seats})].join(" · ");
    const boton = t.you_are_seated
      ? `<a class="co-entrar" href="#/mesa" aria-label="${esc(tr("cash.volver"))}: ${esc(nombre)}"></a>`
      : `<button class="co-entrar" type="button" data-carta="${esc(t.id)}" ${bloqueada
          ? `aria-disabled="true" aria-label="${esc(tr("cash.bloqueada_aria", {mesa: nombre, n: t.min_player_level, tuyo}))}"`
          : `aria-label="${esc(tr("cash.entrar_aria", {mesa: nombre}))}"`}></button>`;
    return `<article class="carta-cash carta-omaha${bloqueada ? " bloqueada" : ""}${t.you_are_seated ? " sentado" : ""}" data-mesa="${esc(t.id)}">
      <h4 class="sr-only">${esc(nombre)}</h4><p class="sr-only">${esc(datos)}</p>${boton}
    </article>`;
  }).join("");
}

// Clic en una tarjeta: se ilumina, las demás se apagan y se abre el buy-in de siempre (el mismo diálogo y la misma API).
function elegirCarta(carta) {
  if (cartaElegida || entrandoMesa) return;  // un clic doble no abre dos entradas
  if (carta.classList.contains("sentado")) return ir("#/mesa");
  if (carta.classList.contains("bloqueada")) {
    carta.classList.remove("sacude"); void carta.offsetWidth; carta.classList.add("sacude");
    return;
  }
  cartaElegida = carta;
  carta.classList.add("elegida");
  $("#lista-mesas").classList.add("eligiendo");
  setTimeout(() => abrirSentarse(carta.dataset.mesa), sinMovimiento() ? 0 : 260);
}
function soltarCarta() {
  if (entrandoMesa || !cartaElegida) return;
  cartaElegida.classList.remove("elegida");
  $("#lista-mesas").classList.remove("eligiendo");
  cartaElegida = null;
}
// Ya sentado: la tarjeta crece y se desvanece antes de pasar a la mesa real (#/mesa)
function animarEntrada() {
  if (!cartaElegida || sinMovimiento()) return Promise.resolve();
  cartaElegida.classList.add("entrando");
  return new Promise(r => setTimeout(r, 620));
}

$("#categorias").addEventListener("click", e => {
  const b = e.target.closest("[data-cat]");
  if (!b) return;
  categoria = b.dataset.cat;
  sessionStorage.setItem("reyes.categoria", categoria);
  pintarModalidad();
  $("#modal-mesas").showModal();
  b.classList.add("elegida");  // la entrada elegida sigue grande e iluminada mientras su ventana de mesas está abierta
});
$("#modal-mesas").addEventListener("close", () => document.querySelectorAll(".categoria.elegida").forEach(c => c.classList.remove("elegida")));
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
  $("#perfil-dev").hidden = $("#perfil-dev-nota").hidden = !PERFIL.dev_tools;
  $("#perfil-error").textContent = $("#perfil-ok").textContent = "";
  pintarPerfil();
}

function pintarPerfil() {
  if (!PERFIL) return;
  const p = PERFIL, l = p.level, s = p.stats;
  const yo = {avatar: YO?.equipped?.avatar, outfit: YO?.equipped?.outfit};
  $("#perfil-retrato").innerHTML = avatar({...yo, character: p.avatar}, false);
  const pct = Math.min(100, Math.round(l.progress / Math.max(1, l.cost) * 100));
  const progreso = esc(tr("perfil.progreso", {won: fmt(l.progress), next: fmt(l.cost), sig: l.level + 1}));
  $("#perfil-nivel").innerHTML = `<div class="perfil-nivel-n">${esc(tr("perfil.nivel", {n: l.level}))}
      <span class="rango rango-${esc(l.rank)}">${esc(tr(`rango.${l.rank}`))}</span></div>
    <div class="perfil-barra" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}"
      aria-label="${progreso}"><span style="width:${pct}%"></span></div>
    <p class="nota">${progreso}</p>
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
$("#perfil-dev").addEventListener("click", async e => {  // solo desarrollo: el servidor decide si está permitido
  const b = e.currentTarget;
  $("#perfil-error").textContent = $("#perfil-ok").textContent = "";
  b.disabled = true;
  try {
    PERFIL = {...PERFIL, ...await api("/api/dev/test-account", {method: "POST"})};
    await cargarYo();
    pintarPerfil();
    $("#perfil-ok").textContent = tr("perfil.dev_ok");
  } catch (err) { $("#perfil-error").textContent = err.message; }
  b.disabled = false;
});
$("#perfil-avatares").addEventListener("click", e => {
  const b = e.target.closest("[data-avatar]");
  if (b) guardarPerfil({avatar: b.dataset.avatar});
});

// ---------------------------------------------------------------- sentarse / inscribirse
let mesaElegida = null;
$("#lista-mesas").addEventListener("click", e => {
  const carta = e.target.closest(".carta-cash");
  if (carta) { if (!e.target.closest("a")) elegirCarta(carta); return; }
  const b = e.target.closest("[data-unirse]");
  if (b) abrirSentarse(b.dataset.unirse);
});
function abrirSentarse(id) {
  const t = mesaElegida = LOBBY.tables.find(x => x.id === id);
  const dlg = $("#dlg-entrar"), omaha = t.category === "omaha", tematica = t.category === "cash" || omaha;  // llevan el arte de su mesa
  dlg.classList.toggle("tematica", tematica);
  dlg.classList.toggle("omaha", omaha);
  if (tematica) dlg.dataset.mesa = t.id; else delete dlg.dataset.mesa;
  $("#dlg-titulo").textContent = nombreMesa(t);
  const detalle = $("#dlg-detalle");
  if (tematica) detalle.innerHTML = `${esc(tr("entrar.info", {sb: miles(t.small_blind), bb: miles(t.big_blind), n: t.seats}))}${omaha ? " · " : "<br>"}`
    + esc(tr("entrar.bots", {nombre: t.level_name, dificultad: t.level_label})
      + (t.min_player_level > 1 ? tr("entrar.nivel", {nivel: t.min_player_level}) : ""));  // el requisito solo si lo hay
  else detalle.textContent = t.mode === "sitgo"
    ? `Hold'em · 3 jugadores · stack ${fmt(t.starting_stack)} · ciegas ${t.small_blind}/${t.big_blind} que se duplican cada 2 manos · bots ${t.level_name}. Un solo ganador se lleva el premio, que se sortea al crear el torneo: ${fmt(t.prize_min)} fichas virtuales (2× la inscripción, 75 %) o 3×, 4× o 5× (hasta ${fmt(t.prize_max)}). Si faltan personas, los bots completan la mesa.`
    : `${VARIANTE_OMAHA[t.variant] ? `${tr(VARIANTE_OMAHA[t.variant])} · Pot-Limit · ` : ""}Ciegas ${t.small_blind}/${t.big_blind} · ${t.seats} asientos · bots ${t.level_name} (${t.level_label})`;
  const saldo = YO?.balance ?? 0, tope = Math.min(t.max_buy_in, saldo);
  buyin = {min: t.min_buy_in, max: Math.max(t.min_buy_in, tope), paso: t.big_blind, saldo};
  const fija = t.min_buy_in === t.max_buy_in;  // Sit & Go: la inscripción no se elige
  Object.assign($("#dlg-rango"), {min: buyin.min, max: buyin.max, step: buyin.paso, disabled: fija});
  for (const s of ["#dlg-buyin", "#dlg-subir", "#dlg-bajar"]) $(s).disabled = fija;
  // propuesta: el máximo, pero dejando en la cartera un 10 % (al menos 10 regalos): con todo en la mesa la cartera
  // queda a 0 y no se pueden pagar regalos. Se puede subir hasta el máximo igualmente.
  const reserva = Math.max(10 * REGALO_PRECIO, Math.ceil(saldo / 10));
  ponerBuyin(fija ? buyin.max : Math.max(buyin.min, Math.floor((saldo - reserva) / buyin.paso) * buyin.paso));
  $("#dlg-saldo").textContent = tematica
    ? tr("entrar.saldo", {min: miles(t.min_buy_in), max: miles(t.max_buy_in), fichas: miles(saldo)})
    : `Tienes ${fmt(saldo)} fichas virtuales. Al levantarte, las fichas de la mesa vuelven a tu saldo.`;
  $("#dlg-ok").textContent = t.mode === "sitgo" ? `Inscribirme (${fmt(t.min_buy_in)})` : tr("entrar.entrar");
  // sin fichas para el mínimo: se avisa ya y no se deja intentar (el servidor lo rechazaría igual)
  const corto = saldo < t.min_buy_in;
  $("#dlg-error").textContent = corto ? tr("entrar.minimo", {min: miles(t.min_buy_in), fichas: miles(saldo)}) : "";
  $("#dlg-ok").disabled = corto;
  dlg.classList.remove("cerrando");
  dlg.showModal();
}

// ---- selector de fichas: barra, cifra (con separador de miles) y flechas, siempre dentro de [mínimo, máximo]
let buyin = {min: 0, max: 0, paso: 1, saldo: 0};
const leerBuyin = () => Number(String($("#dlg-buyin").value).replace(/\D/g, "")) || 0;
function ponerBuyin(v) {
  v = Math.min(buyin.max, Math.max(buyin.min, Math.round(v)));
  $("#dlg-rango").value = v;
  $("#dlg-buyin").value = miles(v);
  pintarBarra();
}
function pintarBarra() {  // tramo dorado de la barra hasta el punto elegido
  const r = $("#dlg-rango"), total = +r.max - +r.min;
  r.style.setProperty("--pct", `${total > 0 ? (+r.value - +r.min) / total * 100 : 100}%`);
}
function moverBuyin(signo) {
  const v = leerBuyin(), paso = buyin.paso;
  ponerBuyin(signo > 0 ? Math.floor(v / paso) * paso + paso : Math.ceil(v / paso) * paso - paso);
  $("#dlg-error").textContent = "";
}
$("#dlg-rango").addEventListener("input", e => { $("#dlg-buyin").value = miles(e.target.value); pintarBarra(); $("#dlg-error").textContent = ""; });
$("#dlg-buyin").addEventListener("input", () => {  // mientras escribes: la barra sigue a la cifra sin corregirte aún
  const v = leerBuyin();
  $("#dlg-rango").value = Math.min(buyin.max, Math.max(buyin.min, v));
  pintarBarra();
});
$("#dlg-buyin").addEventListener("change", () => ponerBuyin(leerBuyin()));
$("#dlg-buyin").addEventListener("keydown", e => {
  if (e.key === "ArrowUp" || e.key === "ArrowDown") { e.preventDefault(); moverBuyin(e.key === "ArrowUp" ? 1 : -1); }
});
$("#dlg-subir").addEventListener("click", () => moverBuyin(1));
$("#dlg-bajar").addEventListener("click", () => moverBuyin(-1));

// ---- cerrar (✕, Cancelar o Esc): misma acción, con una salida suave; no toca el saldo ni pide nada al servidor
function cerrarVentana() {
  const dlg = $("#dlg-entrar");
  if (!dlg.open || dlg.classList.contains("cerrando")) return;
  if (sinMovimiento()) return dlg.close();
  dlg.classList.add("cerrando");
  setTimeout(() => { dlg.close(); dlg.classList.remove("cerrando"); }, 170);
}
$("#dlg-cerrar").addEventListener("click", cerrarVentana);
$("#dlg-entrar").addEventListener("cancel", e => { e.preventDefault(); cerrarVentana(); });
$("#dlg-entrar").addEventListener("close", soltarCarta);
$("#dlg-form").addEventListener("submit", async e => {
  e.preventDefault();
  if (e.submitter?.value !== "ok") return cerrarVentana();
  const t = mesaElegida, v = leerBuyin();
  if (t.mode !== "sitgo") {  // comprobación previa; el servidor vuelve a validar buy-in, saldo y nivel
    if (v < t.min_buy_in || v > t.max_buy_in) return void ($("#dlg-error").textContent = tr("entrar.fuera", {min: miles(t.min_buy_in), max: miles(t.max_buy_in)}));
    if (v > buyin.saldo) return void ($("#dlg-error").textContent = tr("entrar.sin_saldo", {fichas: miles(buyin.saldo)}));
  }
  $("#dlg-ok").disabled = true;
  try {
    if (t.mode === "sitgo") await api(`/api/sitgo/${encodeURIComponent(t.id)}/register`, {method: "POST"});
    else await api(`/api/tables/${encodeURIComponent(t.id)}/join`, {method: "POST", body: {buy_in: v}});
    entrandoMesa = true;  // el cierre del diálogo no apaga la tarjeta: ahora se anima la entrada
    cargarYo().catch(() => null);  // la cabecera enseña la cartera real (sin las fichas que se llevó la mesa)
    $("#dlg-entrar").close();
    await animarEntrada();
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
  clearTimeout(salida?.fin);
  salida = null;
  $("#levantarse").disabled = false;
  if (!LOBBY) LOBBY = await api("/api/lobby").catch(() => null);
  conectar();
}

function conectar() {
  cerrarSocket();
  socket = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  socket.onopen = () => { reintento = 0; $("#aviso-red").hidden = true; };
  socket.onmessage = e => {
    const msg = JSON.parse(e.data);
    if (msg.type === "error") {
      if (regaloEspera) { regaloEspera = false; regaloConfirma = null; if (estado) pintarRegalos(estado); }  // el regalo no salió: no se cobró
      if (!msg.stale) avisar(msg.error);
      return;
    }
    if (msg.type === "gift_sent") {
      if (YO) { YO.balance = msg.balance; pintarCabecera(); }
      if (regaloConfirma && msg.request_id === regaloConfirma.id) regaloConfirma = null;
      regaloEspera = false;
      if (msg.charged) avisar(tr("regalos.enviado", {regalo: tr(`regalo.${msg.key}`), fichas: msg.price}), "ok");
      if (estado) pintarRegalos(estado);
      return;
    }
    if (salida) {  // pediste levantarte: ninguna mano posterior llega a pintarse (ni un instante)
      if (salida.yendo) return;
      if (!msg.started || msg.table_id !== salida.mesa || msg.hand_number > salida.mano) return salirDeMesa();
    }
    if (!msg.started) {
      if (inactivo) { inactivo = false; avisar(tr("mesa.inactivo_fuera")); }
      cargarYo(); ir("#/lobby"); return;
    }
    for (const p of msg.players || []) p.rebuy_end = performance.now() + (p.rebuy_seconds || 0) * 1000;
    sincronizarRecarga(msg);
    estado = msg;
    inactivo = msg.my_seat != null && !!msg.players[msg.my_seat].inactive;  // el servidor te levanta por inactividad
    pintarMesa(estado);
    // la mano en la que te levantaste ya terminó: ves el resultado un momento, cobras y sales
    if (salida && msg.status !== "playing" && !salida.fin) salida.fin = setTimeout(levantarse, SALIDA_RESULTADO_MS);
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

// aviso dentro del juego (nunca alert(), que para la partida): arriba, con los colores de la sala, y se va solo
let avisoReloj = null;
function avisar(texto, tipo = "error") {
  $("#anuncio").textContent = texto;
  let a = $("#aviso-juego");
  if (!a) { document.body.insertAdjacentHTML("beforeend", `<div class="aviso-juego" id="aviso-juego" role="status" aria-live="polite" hidden></div>`); a = $("#aviso-juego"); }
  a.className = `aviso-juego ${tipo}`;
  a.innerHTML = `<span class="aj-icono" aria-hidden="true">${tipo === "ok" ? "✔" : "!"}</span><span>${esc(texto)}</span>`;
  a.hidden = false;
  clearTimeout(avisoReloj);
  avisoReloj = setTimeout(() => { a.hidden = true; }, tipo === "ok" ? 3000 : 5000);
}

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

// arte: sala con imagen propia (salas.js); los asientos van fuera de la madera, en el borde exterior de la mesa
function geometria(n, yo, arte = false) {
  const movil = matchMedia("(max-width: 640px)").matches;
  const rx0 = movil ? 38 : 45, ry0 = movil ? 45 : 44;  // en móvil, 38: los asientos laterales no se salen de la pantalla
  const [rx, ry] = arte ? (movil ? [53, 57] : [60, 59]) : [rx0, ry0];
  const frente = (anguloAsiento(0, n) + 180) * Math.PI / 180;  // justo enfrente de tu asiento
  const crupier = {x: 50 + rx0 * Math.cos(frente), y: 50 + ry0 * Math.sin(frente)};  // el crupier, en su sitio de siempre
  return Object.assign(Array.from({length: n}, (_, i) => {
    const rel = ((i - (yo ?? 0)) % n + n) % n;  // tu asiento siempre abajo en el centro
    const a = anguloAsiento(rel, n) * Math.PI / 180;
    const x = 50 + rx * Math.cos(a), y = 50 + ry * Math.sin(a);
    const lerp = f => [50 + (x - 50) * f, 50 + (y - 50) * f];
    // silla: algo más afuera que el asiento y girada con el respaldo hacia fuera (mira al centro de la mesa)
    return {x, y, dealer: [50 + (x - 50) * 0.7 + 5 * Math.sin(a), 50 + (y - 50) * 0.7 - 5 * Math.cos(a)],
      silla: [...lerp(1.1), Math.round(a * 180 / Math.PI + 90)]};
  }), {crupier});
}

// Al empezar el Sit & Go: ventana breve con inscripción, premio sorteado y «un solo ganador». No bloquea: la partida
// sigue detrás y se cierra sola. Una vez por torneo (también tras recargar); quien llega tarde ya no la ve.
const PREMIO_SITGO_MS = 6000;
function avisarPremioSitgo(t) {
  const torneo = t.tournament, clave = `rp_premio_${t.table_id}`;
  if (!torneo || t.status === "waiting" || torneo.finished || t.hand_number > 2 || sessionStorage.getItem(clave)) return;
  sessionStorage.setItem(clave, "1");
  const fichas = n => esc(tr("sitgo.premio.fichas", {n: fmt(n)}));
  const caja = document.createElement("div");
  caja.className = "premio-sitgo";
  caja.setAttribute("role", "status");
  caja.innerHTML = `<button type="button" class="premio-sitgo-cerrar" aria-label="${esc(tr("sitgo.premio.cerrar"))}">×</button>
    <strong>${esc(tr("sitgo.premio.titulo"))}</strong>
    <dl><div><dt>${esc(tr("sitgo.premio.inscripcion"))}</dt><dd>${fichas(torneo.fee)}</dd></div>
      <div class="premio-sitgo-premio"><dt>${esc(tr("sitgo.premio.premio"))}</dt><dd>${fichas(torneo.prize)}</dd></div></dl>
    <p class="premio-sitgo-multiplo">${esc(tr("sitgo.premio.multiplo", {m: torneo.prize_multiplier}))}</p>
    <p>${esc(tr("sitgo.premio.ganador"))}</p>`;
  const cerrar = () => caja.remove();
  caja.querySelector("button").addEventListener("click", cerrar);
  setTimeout(cerrar, PREMIO_SITGO_MS);
  $("#mesa").append(caja);
}

// Sala con arte propio (salas.js): la imagen de la sala hace de mesa y salón, con fuego vivo en sus antorchas.
// Solo se monta al cambiar de sala; las demás mesas siguen con el salón y la mesa de siempre.
function montarSala(t) {
  const salon = $(".salon"), arte = salaArte(t.catalog_id), id = arte ? t.catalog_id : "";
  if ((salon.dataset.sala || "") === id) return;
  if (arte) { salon.dataset.sala = id; salon.style.cssText = estiloSala(arte); }
  else { delete salon.dataset.sala; salon.style.cssText = ""; }
  $("#sala-arte").innerHTML = arte ? fuegosSalaHTML(arte) : "";
}

const memoriaCelebracion = {};
function pintarMesa(t) {
  const def = LOBBY?.tables.find(x => x.id === t.catalog_id);
  const torneo = t.tournament;
  const ciegas = torneo
    ? (t.status === "waiting" ? `Esperando jugadores: ${torneo.registered}/${torneo.seats}`
      : `Nivel ${torneo.level} · ciegas ${torneo.blinds.join("/")} · suben a ${torneo.next_blinds.join("/")} en ${torneo.hands_to_next_level} ${torneo.hands_to_next_level === 1 ? "mano" : "manos"}`)
      + ` · ${tr("sitgo.premio.linea", {n: fmt(torneo.prize), m: torneo.prize_multiplier})}`
    : `${VARIANTE_OMAHA[t.variant] ? `${tr(VARIANTE_OMAHA[t.variant])} · ` : ""}${t.pot_limit ? "Pot-Limit · " : ""}Ciegas ${t.blinds[0]}/${t.blinds[1]}`;
  avisarPremioSitgo(t);
  montarSala(t);
  $("#mesa-info").innerHTML = `<strong>${esc(def ? nombreMesa(def) : "Mesa")}</strong>${ciegas}${def ? ` · ${esc(def.level_name)} <span class="bot-esquina-txt">bots</span>` : ""} · Mano ${t.hand_number}`;

  const geo = geometria(t.players.length, t.my_seat, !!salaArte(t.catalog_id));
  // el crupier (no juega: sin cartas, sin asiento, sin acciones) se sienta enfrente de ti
  $("#mesa").style.setProperty("--crx", `${geo.crupier.x}%`);
  $("#mesa").style.setProperty("--cry", `${geo.crupier.y}%`);
  const ultimas = {};  // la última decisión de cada jugador en esta mano; la mano nueva llega con el historial vacío
  const calle = t.history.length ? t.history[t.history.length - 1].street : null;
  for (const h of t.history) ultimas[h.seat] = h;
  const final = t.result;
  const celebrando = celebracion(t, Date.now(), memoriaCelebracion);
  const ganaMano = anuncioGanador(t);
  const recoger = cartasQueSeRetiran(t);
  const fichas = fichasQueSeMueven(t);  // antes de pintar las pilas: lo que aún va de camino no se ha sumado  // antes de repintar: dónde estaban las cartas de quien acaba de retirarse
  $("#propina").hidden = t.my_seat == null;  // solo quien está sentado puede dar propina

  $("#asientos").innerHTML =t.players.map((p, i) => {
    const g = geo[i];
    const cel = claseCelebracion(celebrando, i);
    // la silla vacía solo donde no hay personaje sentado
    const silla = p.empty || p.out ? `<span class="silla" style="--sx:${g.silla[0]}%;--sy:${g.silla[1]}%;--sr:${g.silla[2]}deg"></span>` : "";
    if (p.empty) return `${silla}<div class="asiento vacio" style="--x:${g.x}%;--y:${g.y}%"><div class="placa"><div class="n">Libre</div></div></div>`;
    const tam = p.hero ? (t.hole_cards === 5 ? "omaha5" : t.hole_cards === 4 ? "omaha" : "") : "mini";
    const enMano = t.status !== "waiting" && t.hand_number > 0;
    const cartas = p.hero && p.folded && enMano && !p.out && p.hole?.length
      ? cartasRetiradasHTML(p.hole, tam, volteoActivo(t))  // las tuyas siguen a la vista, oscurecidas (solo tú las recibes)
      : !enMano || p.out || p.folded ? "" :p.hole && p.hole.length
      ? p.hole.map(c => carta(c, tam)).join("")
      : Array.from({length: t.hole_cards || 2}, () => carta(null, "mini")).join("");
    const pos = enMano && !p.out ? p.position : "";  // abreviatura de engine.position_names (UTG, HJ, BTN…)
    const u = ultimas[i];
    const neto = final ? final.net[i] : null;
    const dealer = enMano && p.position === "BTN" ? `<span class="dealer" style="--dx:${g.dealer[0]}%;--dy:${g.dealer[1]}%" aria-label="botón del dealer">D</span>` : "";
    // cash, sin fichas: cuenta atrás de la recompra (4 s) y luego «Sin fichas», apagado; sigue sentado
    const quedan = p.no_chips ? Math.ceil((p.rebuy_end - performance.now()) / 1000) : 0;
    const apagado = p.no_chips && quedan <= 0;
    const recompra = p.no_chips ? cuentaRecompraHTML(p, quedan) : "";  // tu botón va junto a AUTO RELOAD
    const nota = recompra || (p.out ? "Eliminado" : p.leaving ? "Se levanta" : neto ? `<span class="resultado-neto ${neto > 0 ? "gana" : "pierde"}">${neto > 0 ? "+" : ""}${fmt(neto)}</span>`
      : p.acting && !p.hero && t.seconds_left != null ? `<span class="reloj" data-reloj>${Math.ceil(t.seconds_left || 0)}</span>`
      : u ? etiquetaAccion(u) : "");
    const cobra = final?.winners?.some(w => w.seat === i) ? "gana-mano" : "";
    const fijo = (t.gifts_shown || []).find(g => g.seat === i);
    const regaloFijo = fijo ? regaloFijoHTML(fijo, (k, v) => esc(tr(k, v)), regaloLlega(fijo.id)) : "";
    const celeste = ganaMano?.asientos.includes(i) ? "celeste" : "";
    return `${silla}${dealer}<div class="asiento ${cobra} ${celeste} ${p.hero ? "heroe" : ""} ${(p.folded && !p.no_chips) || p.out ? "retirado" : ""} ${apagado ? "sin-fichas" : ""} ${g.x < 45 ? "lado-izq" : g.x > 55 ? "lado-der" : ""} ${p.hero && t.your_turn ? "turno" : ""} ${p.acting && !p.hero ? "actuando" : ""}"
        data-asiento="${i}" style="--x:${g.x}%;--y:${g.y}%" aria-label="${esc(p.name)}${p.bot ? ", bot" : ""}${pos ? `, ${pos}` : ""}, ${fmt(p.stack)} fichas${fijo ? `, ${esc(tr("regalos.fijo", {regalo: tr(`regalo.${fijo.key}`), de: fijo.from_name, n: fijo.hands_left}))}` : ""}">
      <div class="cartas${t.hole_cards === 5 ? " cinco" : ""}${cel.clase}"${cel.estilo}>${cartas}</div>
      <div class="placa${p.rank ? ` rango-${p.rank}` : ""}">${p.acting && t.seconds_left != null ? ledTiempo(t) : ""}${regaloFijo}${!p.hero && !p.empty && t.my_seat != null ? `<button type="button" class="regalo-rapido" data-regalo-rapido aria-label="${esc(tr("regalos.para_nombre", {nombre: p.name}))}"><img src="/sala/iconos/regalo.png" alt="" draggable="false"></button>` : ""}<span class="placa-av">${avatar(p.cosmetics, p.bot)}${nivelHTML(p)}</span>
        <div class="n">${esc(p.name)}</div>
        ${p.bot ? `<div class="estilo"><span class="bot-marca">bot</span> · ${esc(p.style)}</div>` : ""}
        <div class="s"><span class="pila-n">${fmt(p.stack - (vuelo.pagos[i] || 0))}</span>${pos ? `<span class="pos">${esc(pos)}</span>` : ""}</div>
        ${p.rank ? `<div class="rango">${esc(tr(`rango.${p.rank}`))}</div>` : ""}</div>
      ${p.hero ? medidorManoHTML(t.hand_meter) : ""}
      <div class="ultima">${nota}</div>
    </div>`;
  }).join("");
  pintarPersonajes(t, geo);
  llevarAlCrupier(recoger);
  pintarBote(t);
  lanzarFichas(fichas);
  $("#comunitarias").innerHTML = Array.from({length: 5}, (_, i) => t.board[i] ? carta(t.board[i]) : `<span class="carta hueco"></span>`).join("");
  $("#fase").textContent = final ? (final.showdown ? "Showdown" : "Mano terminada") : t.status === "waiting" ? "En espera" : FASES[calle] || "Preflop";
  resaltarGanadoras(t);
  pintarGanador(ganaMano);
  animarReparto(t);
  const evento = h => `${esc(FASES[h.street] || h.street)} · ${esc(h.name)} (${esc(h.position)}): ${esc(ACCIONES[h.action] || h.action)}${h.chips ? ` ${fmt(h.chips)}` : ""}`;
  $("#registro").innerHTML = t.history.map(h => `<li>${evento(h)}</li>`).join("");
  $("#registro").scrollTop = $("#registro").scrollHeight;  // lo último que pasó, siempre a la vista
  // plegado, el panel enseña solo el último evento; desplegado, toda la mano
  $("#registro-ultimo").innerHTML = t.history.length ? evento(t.history[t.history.length - 1]) : esc(tr("eventos.vacio"));
  pintarAcciones(t, geo);
  celebrarAllIn(t);
  pintarChat(t);
  pintarRegalos(t);
  pintarFicha(t);
  arrancarReloj(t);
}

// ---------------------------------------------------------------- anuncio de quien gana (ganador.js)
// Se monta una vez por mano (la clave evita repetir la entrada con cada estado o al reconectar), sigue a la vista mientras
// dura el resultado y se funde al empezar la mano siguiente. Cada repintado solo recoloca: el tablero y los avatares.
let ganadorVisto = null, ganadorFin = null;
function pintarGanador(a) {
  const caja = $("#anuncio-ganador"), halos = $("#halos-ganador");
  if (!a) {
    if (!ganadorVisto) return;
    ganadorVisto = null;
    caja.classList.remove("visible"); halos.classList.remove("visible");
    clearTimeout(ganadorFin);
    ganadorFin = setTimeout(() => { if (!ganadorVisto) caja.innerHTML = halos.innerHTML = ""; }, 700);  // tras el fundido
    return;
  }
  if (ganadorVisto !== a.clave) {
    ganadorVisto = a.clave;
    clearTimeout(ganadorFin);
    caja.innerHTML = anuncioGanadorHTML(a, tr, esc);
    halos.innerHTML = a.asientos.map(i => `<span class="halo-ganador" data-asiento="${i}">${haloGanadorHTML()}</span>`).join("");
    caja.classList.remove("visible"); void caja.offsetWidth;  // la entrada se ve una vez por mano
    caja.classList.add("visible"); halos.classList.add("visible");
  }
  const mesa = $("#mesa").getBoundingClientRect(), tablero = $("#comunitarias").getBoundingClientRect();
  caja.style.setProperty("--tope", `${tablero.top - mesa.top}px`);  // justo encima de las cartas comunitarias
  for (const h of halos.children) {
    const av = document.querySelector(`.asiento[data-asiento="${h.dataset.asiento}"] .placa-av`)?.getBoundingClientRect();
    if (av) h.style.cssText = `left:${av.left + av.width / 2 - mesa.left}px;top:${av.top + av.height / 2 - mesa.top}px;--t:${Math.max(av.width, av.height)}px`;
  }
}

// ---------------------------------------------------------------- fichas: entran al bote y salen hacia quien gana
// Cada ciega, igualada, apuesta o subida vuela desde el asiento hasta el bote, delante del crupier; al acabar la mano,
// cada parte del bote vuela hasta quien la cobra. Las cifras son siempre las del servidor: mientras una ficha va de
// camino, el bote (o la pila de quien cobra) enseña lo que aún no ha llegado restado, y al llegar se suma una sola vez.
// Vuelan por la capa bajo el centro y los asientos: no tapan cartas, placas ni botones.
const [FICHA_VUELO, FICHA_PASO, PAGO_ESPERA, PAGO_PASO] = [480, 140, 700, 300].map(ms => Math.round(ms * RITMO_MANO));  // ms, al ritmo de la mano (ritmo.js)
const memoriaFichas = {mano: null, vistos: 0};
const vuelo = {mano: null, bote: 0, pagos: {}, sinResultado: false, pagado: false};
function fichasQueSeMueven(t) {
  const mano = `${t.table_id}:${t.hand_number}`;
  if (vuelo.mano !== mano) {
    Object.assign(vuelo, {mano, bote: 0, pagos: {}, sinResultado: false, pagado: false});
    $("#recogida").querySelectorAll(".ficha-vuelo").forEach(el => el.remove());
  }
  const apuestas = apuestasNuevas(t, memoriaFichas);
  // solo se paga en vuelo si viste la mano jugarse; al llegar con el resultado ya puesto, las pilas ya lo incluyen
  const pagos = t.result && vuelo.sinResultado && !vuelo.pagado ? pagosMano(t) : [];
  if (t.result) vuelo.pagado = true; else vuelo.sinResultado = true;
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return [];
  const sale = [...apuestas.map((a, k) => ({...a, mano, alBote: true, retardo: k * FICHA_PASO})),
    ...pagos.map((p, k) => ({...p, mano, alBote: false, retardo: PAGO_ESPERA + k * PAGO_PASO}))];
  for (const f of sale) {
    if (f.alBote) vuelo.bote += f.chips; else vuelo.pagos[f.seat] = (vuelo.pagos[f.seat] || 0) + f.chips;
  }
  return sale;
}
const COLOR_FICHA = ["ficha-r", "ficha-v", "ficha-o"];
function pintarBote(t) {
  const bote = t.result ? Object.values(vuelo.pagos).reduce((a, b) => a + b, 0) : Math.max(0, t.pot - vuelo.bote);
  $("#bote").textContent = `Bote ${fmt(bote)}`;
  const pilas = pilasBote(fichasBote(bote, t.blinds[0])), x0 = (80 - (pilas.length * 20 - 2)) / 2;
  $("#bote-pila").innerHTML = pilas.map((h, k) => Array.from({length: h}, (_, j) =>
    `<use href="#${COLOR_FICHA[(k + j) % 3]}" x="${x0 + k * 20}" y="${21.8 - j * 4.2}"/>`).join("")).join("");
}
function llegaFicha(f) {
  if (vuelo.mano !== f.mano) return;  // ya empezó otra mano: sus cifras vienen del servidor
  if (f.alBote) vuelo.bote = Math.max(0, vuelo.bote - f.chips);
  else vuelo.pagos[f.seat] = Math.max(0, (vuelo.pagos[f.seat] || 0) - f.chips);
  if (!estado || `${estado.table_id}:${estado.hand_number}` !== f.mano) return;
  pintarBote(estado);
  const p = estado.players[f.seat], n = $("#asientos").querySelectorAll(".asiento")[f.seat]?.querySelector(".pila-n");
  if (p && n) n.textContent = fmt(p.stack - (vuelo.pagos[f.seat] || 0));
}
function lanzarFichas(sale) {
  if (!sale.length) return;
  const capa = $("#recogida"), base = capa.getBoundingClientRect(), b = $("#bote-pila").getBoundingClientRect();
  const k = base.width / (capa.offsetWidth || 1) || 1;  // si la mesa está escalada, de px de pantalla a px de la capa
  const bote = [(b.left + b.width / 2 - base.left) / k, (b.top + b.height / 2 - base.top) / k];
  const asientos = $("#asientos").querySelectorAll(".asiento");
  for (const f of sale) {
    const r = asientos[f.seat]?.querySelector(".placa")?.getBoundingClientRect();
    if (!r) { llegaFicha(f); continue; }
    const sitio = [(r.left + r.width / 2 - base.left) / k, (r.top + r.height / 2 - base.top) / k];
    const [de, a] = f.alBote ? [sitio, bote] : [bote, sitio];
    const el = document.createElement("span");
    el.className = "ficha-vuelo";
    el.textContent = fmt(f.chips);
    el.style.cssText = `left:${de[0]}px;top:${de[1]}px`;
    capa.append(el);
    const fin = `translate(calc(-50% + ${Math.round(a[0] - de[0])}px), calc(-50% + ${Math.round(a[1] - de[1])}px))`;
    el.animate([{transform: "translate(-50%, -50%)", opacity: 0}, {opacity: 1, offset: .15}, {transform: fin, opacity: 1, offset: .85},
      {transform: fin, opacity: 0}], {duration: FICHA_VUELO, delay: f.retardo, easing: "cubic-bezier(.4,0,.2,1)", fill: "both"});
    // las cifras no esperan a la animación: en una pestaña de fondo no avanza, y el bote quedaría a medias
    setTimeout(() => { el.remove(); llegaFicha(f); }, f.retardo + FICHA_VUELO);
  }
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
// Tus cartas tras retirarte: oscurecidas en su sitio y, con un clic o toque, se giran las dos y enseñan el dorso de tu
// baraja (.carta.dorso con el dorso que tengas puesto). Solo cambia lo que ves tú: no manda nada al servidor.
const VOLTEO = "rp_volteo";
const claveVolteo = t => `${t.table_id}:${t.hand_number}`;
function volteoActivo(t) {
  try { return sessionStorage.getItem(VOLTEO) === claveVolteo(t); } catch { return false; }
}
function cartasRetiradasHTML(hole, tam, vuelta) {
  return `<button type="button" class="retiradas${vuelta ? " vuelta" : ""}" data-voltear aria-pressed="${vuelta}"
      aria-label="${esc(tr("mano.voltear"))}">${hole.map(c => `<span class="giro">${carta(c, `${tam} cara`)}${carta(null, `${tam} reverso`)}</span>`).join("")}
      <span class="marca-retirada" aria-hidden="true">${esc(tr("mano.retirada"))}</span></button>`;
}
$("#asientos").addEventListener("click", e => {
  const b = e.target.closest("[data-voltear]");
  if (!b || !estado) return;
  e.stopPropagation();  // girarlas no es ninguna acción de juego
  const vuelta = b.classList.toggle("vuelta");
  b.setAttribute("aria-pressed", vuelta);
  try { vuelta ? sessionStorage.setItem(VOLTEO, claveVolteo(estado)) : sessionStorage.removeItem(VOLTEO); } catch {}
});

function cartasQueSeRetiran(t) {
  if (memoriaRetiro.mano !== `${t.table_id}:${t.hand_number}`) {
    memoriaRetiro.mano = `${t.table_id}:${t.hand_number}`;
    memoriaRetiro.retirados = new Set();
  }
  const asientos = $("#asientos").querySelectorAll(".asiento");
  const salen = [];
  t.players.forEach((p, i) => {
    if (!p.folded || p.hero || memoriaRetiro.retirados.has(i)) return;  // las tuyas no van al crupier: se quedan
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
      {duration: Math.round(520 * RITMO_MANO), delay: k * Math.round(60 * RITMO_MANO), easing: "cubic-bezier(.4,0,.2,1)", fill: "forwards"}).onfinish = () => el.remove();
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
    // hacia dentro de la mesa (pasa en móvil), arriba taparía al crupier y en las salas con arte, el tapete y las cartas
    // comunes: sin personaje; su placa sigue con el avatar
    if (lado !== (x > 51 ? 1 : -1) && (y < 35 || $(".salon").dataset.sala)) { el.remove(); return; }
    el.style.cssText = `--px:${x}%;--py:${y}%;--lado:${lado};--i:${i};--giro:${d.giro}deg;--espejo:${d.espejo ? -1 : 1};--hacia:${d.hacia}deg;--alza:${d.alza}deg`;  // mismos valores: no reinicia nada
    const sinFichas = p.no_chips && p.rebuy_end <= performance.now() ? " sin-fichas" : "";
    const clase = `${estado} ${momentoPersonaje(t, i, estado)}${sinFichas}`.trim();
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
// ---------------------------------------------------------------- música del lobby (en bucle; nunca en la mesa ni durante la intro)
// Suena si la intro ya terminó, hay sesión, no estás en una mesa y no está silenciada ni ella ni todo el juego.
let musica = leerSonido(localStorage.getItem("rp_musica"));  // {silencio, volumen}: la música va aparte de los efectos
// Se descarga al arrancar, mientras se ve la intro, para que empiece al instante al llegar al lobby.
const pista = Object.assign(new Audio("/sala/audio/lobby.mp3"), {loop: true, preload: "auto"});
let introHecha = false, rutaActual = "", sinPermiso = false;
const ICONO_NOTA = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 18V5l11-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="17" cy="16" r="3"/></svg>`;
const ICONO_ONDA = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12h2M6 9v6M10 5v14M14 8v8M18 4v16M22 12h-2"/></svg>`;  // onda de sonido: los efectos
const TACHADO = `<svg class="tachado" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 3l18 18"/></svg>`;
const debeSonar = () => introHecha && YO && rutaActual !== "#/mesa" && rutaActual !== "#/entrar" && !musica.silencio
  && !(rutaActual.startsWith("#/tienda") && (ruedaGirando || !musicaEnTienda));  // en la tienda, solo tras una tirada
const FUNDIDO_MS = 1500;
let fundido = null;
function sonarMusica(suave = false) {  // en las mesas no hay música: allí siempre se pausa. suave: entra con fundido
  if (!debeSonar()) { clearInterval(fundido); fundido = null; pista.pause(); return pintarMusica(); }
  if (suave && pista.paused) {
    pista.volume = 0;
    clearInterval(fundido);
    const t0 = performance.now();
    fundido = setInterval(() => {
      const k = Math.min(1, (performance.now() - t0) / FUNDIDO_MS);
      pista.volume = k * musica.volumen / 100;  // sigue al control de volumen si lo mueves durante el fundido
      if (k === 1) { clearInterval(fundido); fundido = null; }
    }, 50);
  } else if (!fundido) pista.volume = musica.volumen / 100;
  pista.muted = sinPermiso;
  if (pista.paused) pista.play().catch(e => {
    if (e.name !== "NotAllowedError") return console.warn("música del lobby", e);
    // el navegador aún no deja sonar (nadie ha tocado la página): empieza sin volumen, que sí se permite,
    // y se oye con el primer toque o tecla en cualquier parte (desbloquearAudio); sin botón de «tocar» en el lobby
    sinPermiso = pista.muted = true;
    pista.play().catch(() => {});
  });
  pintarMusica();
}
// El primer gesto del arranque (entrar, la intro o el lobby) desbloquea el audio. Si aún no toca música, se «ceba» la pista
// en silencio y se para, para que Safari también la deje sonar después sin otro toque.
const GESTOS = ["pointerdown", "keydown", "touchend"];
function desbloquearAudio() {
  const ya = !pista.paused;
  pista.muted = true;
  pista.play().then(() => {
    GESTOS.forEach(g => removeEventListener(g, desbloquearAudio, true));
    sinPermiso = false;
    if (!ya && !introHecha) { pista.pause(); pista.currentTime = 0; }  // la música empieza desde el principio al acabar la intro
    sonarMusica();
  }, () => {});
}
GESTOS.forEach(g => addEventListener(g, desbloquearAudio, true));
// botón de icono: nota (música) u onda (efectos), tachado si está silenciado
function pintarIcono(b, icono, silencio, clave) {
  const texto = tr(`${clave}.${silencio ? "activar" : "silenciar"}`);
  b.setAttribute("aria-pressed", String(silencio));
  b.setAttribute("aria-label", texto); b.title = texto;
  b.innerHTML = icono + (silencio ? TACHADO : "");
}
function pintarMusica() {
  for (const id of ["#musica-silencio", "#mesa-musica"]) pintarIcono($(id), ICONO_NOTA, musica.silencio, "musica");
  pintarIcono($("#efectos-silencio"), ICONO_ONDA, sonido.silencio, "efectos");
  const v = $("#musica-volumen");
  v.value = musica.volumen; v.title = `${tr("musica.volumen")}: ${musica.volumen} %`;
}
function guardarMusica() { localStorage.setItem("rp_musica", JSON.stringify(musica)); sonarMusica(); }
for (const id of ["#musica-silencio", "#mesa-musica"])  // la nota: solo la música (en la mesa no suena; se guarda para el lobby)
  $(id).addEventListener("click", () => { musica.silencio = !musica.silencio; guardarMusica(); pintarMusica(); });
$("#efectos-silencio").addEventListener("click", () => { sonido.silencio = !sonido.silencio; guardarSonido(); });
// tocar el volumen de la música quita su silencio y suena al volumen elegido (los efectos no se tocan)
function activarMusica() { if (musica.silencio) { musica.silencio = false; guardarMusica(); } }
$("#musica-volumen").addEventListener("pointerdown", activarMusica);  // también con un clic que no cambia el valor
$("#musica-volumen").addEventListener("input", e => { musica.volumen = +e.target.value; activarMusica(); guardarMusica(); });

function pintarSonido() {
  pintarIcono($("#sonido-silencio"), ICONO_ONDA, sonido.silencio, "efectos");
  $("#sonido-volumen").value = sonido.volumen;
  $("#sonido-volumen").disabled = sonido.silencio;
  pintarMusica();
}
function guardarSonido() { localStorage.setItem("rp_sonido", JSON.stringify(sonido)); if (sonido.silencio) pararTics(); pintarSonido(); sonarMusica(); }
$("#sonido-silencio").addEventListener("click", () => { sonido.silencio = !sonido.silencio; guardarSonido(); });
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
// sección de reacciones y regalos: solo ocupa sitio con alguno de sus paneles abierto; al abrir, se lleva a la vista
function mostrarPanel(panel) {
  $(".chat").hidden = $("#chat-panel").hidden && $("#regalos-panel").hidden;
  if (panel && !panel.hidden) panel.scrollIntoView({block: "nearest", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth"});
}
$("#chat-abrir").addEventListener("click", () => {
  const abrir = $("#chat-abrir").getAttribute("aria-expanded") !== "true";
  $("#chat-abrir").setAttribute("aria-expanded", abrir);
  $("#chat-panel").hidden = !abrir;
  $(".chat").classList.toggle("abierta", abrir);
  mostrarPanel($("#chat-panel"));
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

// ---------------------------------------------------------------- regalos (10 fichas de la cartera; en la mesa solo visuales)
const memoriaRegalos = {};
let regaloPara = null, regaloCat = CATEGORIAS[0], regaloEspera = false, regalosFirma = "";
let regaloConfirma = null;  // {key, id}: el regalo elegido, a falta de confirmar; id = el mismo envío aunque se pulse dos veces
function abrirRegalos(abrir) {
  $("#regalos-abrir").setAttribute("aria-expanded", abrir);
  $("#regalos-panel").hidden = !abrir;
  $("#regalos").classList.toggle("abierta", abrir);
  mostrarPanel($("#regalos-panel"));
}
// abre el catálogo con el destinatario ya elegido (desde la ficha o el regalito de la placa)
function regalarA(i) {
  regaloPara = i;
  regaloConfirma = null;
  cerrarFicha();
  abrirRegalos(true);
  pintarRegalos(estado);
  $("#regalos-panel .regalo-enviar:not([disabled])")?.focus({preventScroll: true});
}
function pintarRegalos(t) {
  $("#regalos").hidden = t.my_seat == null;  // regala quien está sentado
  if (regaloPara != null && (t.players[regaloPara]?.empty || regaloPara === t.my_seat)) regaloPara = null;
  const otros = t.players.map((p, i) => ({p, i})).filter(({p, i}) => !p.empty && i !== t.my_seat);
  const alcanza = (YO?.balance ?? 0) >= REGALO_PRECIO;
  if (regaloPara == null) regaloConfirma = null;
  const firma = [IDIOMA, regaloCat, regaloPara, regaloEspera, alcanza, regaloConfirma?.key, ...otros.map(({p, i}) => `${i}:${p.name}`)].join("|");
  if (firma !== regalosFirma) {  // solo si cambia algo: repintar en cada mensaje quitaría el foco del teclado
    regalosFirma = firma;
    $("#regalos-destinos").innerHTML = otros.length ? otros.map(({p, i}) =>
      `<button type="button" class="regalos-destino" data-para="${i}" aria-pressed="${i === regaloPara}">${esc(p.name)}${p.bot ? ` <span class="bot-marca">bot</span>` : ""}</button>`).join("")
      : `<span class="nota">${esc(tr("regalos.nadie"))}</span>`;
    $("#regalos-catalogo").innerHTML = catalogoHTML(regaloCat, regaloPara != null && !regaloEspera, (k, v) => esc(tr(k, v)))
      + (!alcanza ? `<p class="regalos-aviso">${esc(tr("regalos.sin_fichas", {fichas: REGALO_PRECIO}))}</p>`
        : regaloPara == null && otros.length ? `<p class="regalos-aviso">${esc(tr("regalos.elige"))}</p>` : "")
      + (regaloConfirma && regaloPara != null ? `<div class="regalos-confirma" role="group" aria-label="${esc(tr("regalos.confirmar"))}">
          <span>${esc(tr("regalos.pregunta", {regalo: tr(`regalo.${regaloConfirma.key}`), nombre: t.players[regaloPara].name, fichas: REGALO_PRECIO}))}</span>
          <button type="button" class="btn gold small" data-confirmar ${regaloEspera ? "disabled" : ""}>${esc(tr(regaloEspera ? "regalos.enviando" : "regalos.confirmar"))}</button>
          <button type="button" class="btn ghost small" data-cancelar ${regaloEspera ? "disabled" : ""}>${esc(tr("regalos.cancelar"))}</button></div>` : "");
  }
  animarRegalos(t);
}
function centroAvatar(i, base) {
  const a = $("#asientos").querySelectorAll(".asiento")[i];
  const r = (a?.querySelector(".placa-av") || a)?.getBoundingClientRect();
  return r ? {x: r.left + r.width / 2 - base.left, y: r.top + r.height / 2 - base.top} : null;
}
// regalo fijo recién llegado: aparece al acabar el viaje (aún no animado, o animado hace menos de 1,5 s)
const regalosLlegada = {};
function regaloLlega(id) {
  return memoriaRegalos.mesa === estado?.table_id && (id > (memoriaRegalos.visto || 0) || Date.now() - (regalosLlegada[id] || 0) < 1500);
}
function capaRegalos() {
  const mesa = $("#mesa");
  let capa = mesa.querySelector(".regalos-capa");
  if (!capa) { mesa.insertAdjacentHTML("beforeend", `<div class="regalos-capa" aria-hidden="true"></div>`); capa = mesa.lastElementChild; }
  return capa;
}
// el regalo fijo que se va (tercera mano terminada o quien lo tenía se levantó) se despide con una animación corta
let regalosFijos = {mesa: null, por: {}};
function despedirRegalos(t) {
  const ahora = Object.fromEntries((t.gifts_shown || []).map(g => [g.seat, g]));
  if (regalosFijos.mesa === t.table_id && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
    const base = $("#mesa").getBoundingClientRect();
    for (const [seat, g] of Object.entries(regalosFijos.por)) {
      if (ahora[seat] || !REGALO[g.key]) continue;
      const d = centroAvatar(+seat, base);
      if (!d) continue;
      capaRegalos().insertAdjacentHTML("beforeend", `<div class="regalo-adios" style="left:${Math.round(d.x - 30)}px;top:${Math.round(d.y)}px">${REGALO[g.key].icono}</div>`);
      const el = capaRegalos().lastElementChild;
      setTimeout(() => el.remove(), 600);
    }
  }
  regalosFijos = {mesa: t.table_id, por: ahora};
}
function animarRegalos(t) {
  despedirRegalos(t);
  const nuevos = nuevosRegalos(t, memoriaRegalos);
  if (!nuevos.length) return;
  $("#anuncio").textContent = nuevos.map(g => anuncioRegalo(g, tr)).join(" ");
  const mesa = $("#mesa");
  const capa = capaRegalos();
  const base = mesa.getBoundingClientRect();
  const quieto = matchMedia("(prefers-reduced-motion: reduce)").matches;
  for (const g of nuevos) regalosLlegada[g.id] = Date.now();
  for (const g of nuevos) {
    const o = centroAvatar(g.from_seat, base), d = centroAvatar(g.to_seat, base);
    if (!d) continue;
    capa.insertAdjacentHTML("beforeend", regaloHTML(g, o || d, d, (k, v) => esc(tr(k, v))));
    const el = capa.lastElementChild;
    setTimeout(() => el.remove(), quieto ? 1800 : REGALO_TOTAL);
    tocarRegalo(sonido, g.key, quieto ? 0 : REGALO_VUELO / 1000);
  }
  const viajes = capa.querySelectorAll(".regalo");
  for (let i = 0; i < viajes.length - REGALOS_A_LA_VEZ; i++) viajes[i].remove();  // nunca se acumulan
}
$("#regalos-abrir").addEventListener("click", () => abrirRegalos($("#regalos-abrir").getAttribute("aria-expanded") !== "true"));
// tocar a otro jugador en la mesa: se abre su ficha (nombre, nivel, fichas, regalo que lleva) y, dentro, «Enviar regalo».
// El catálogo solo se abre desde ese botón.
let fichaDe = null;
function fichaJugador() {
  let f = $("#ficha-jugador");
  if (!f) {
    $("#mesa").insertAdjacentHTML("beforeend", `<div class="ficha-jugador" id="ficha-jugador" role="dialog" aria-modal="false" aria-labelledby="fj-nombre" hidden></div>`);
    f = $("#ficha-jugador");
    f.addEventListener("click", e => {
      e.stopPropagation();
      const b = e.target.closest("button");
      if (!b) return;
      if (b.dataset.cerrar != null) return cerrarFicha();
      if (b.dataset.regalar != null) regalarA(fichaDe);
    });
  }
  return f;
}
function pintarFicha(t) {
  const f = $("#ficha-jugador");
  if (!f || f.hidden || fichaDe == null) return;
  const p = t.players[fichaDe];
  if (!p || p.empty) return cerrarFicha();
  const fijo = (t.gifts_shown || []).find(g => g.seat === fichaDe);
  const datos = [
    p.bot ? `<span class="bot-marca">bot</span> · ${esc(p.style || "")}` : p.rank ? esc(tr(`rango.${p.rank}`)) : "",
    p.level ? esc(tr("ficha.nivel", {n: p.level})) : "",
    esc(tr("ficha.fichas", {n: fmt(p.stack)})),
    p.position && t.status !== "waiting" ? esc(p.position) : "",
  ].filter(Boolean).join(" · ");
  f.innerHTML = `<button type="button" class="fj-cerrar" data-cerrar aria-label="${esc(tr("ficha.cerrar"))}">✕</button>
    <div class="fj-cabeza"><span class="fj-av" aria-hidden="true">${avatar(p.cosmetics, p.bot)}</span>
      <div><div class="fj-nombre" id="fj-nombre">${esc(p.name)}</div><div class="fj-datos">${datos}</div></div></div>
    ${fijo ? `<p class="fj-regalo">${esc(tr("regalos.fijo", {regalo: tr(`regalo.${fijo.key}`), de: fijo.from_name, n: fijo.hands_left}))}</p>` : ""}
    <button type="button" class="btn gold small fj-regalar" data-regalar><span aria-hidden="true">🎁</span> ${esc(tr("regalos.menu"))}</button>`;
}
function abrirFicha(i) {
  const f = fichaJugador(), d = centroAvatar(i, $("#mesa").getBoundingClientRect());
  fichaDe = i;
  f.hidden = false;
  pintarFicha(estado);
  const w = $("#mesa").clientWidth;  // dentro de la mesa aunque el jugador esté en un borde
  f.style.left = `${Math.round(Math.min(Math.max(d.x, 130), w - 130))}px`;
  f.style.top = `${Math.round(d.y)}px`;
  f.classList.toggle("abajo", d.y < 190);
  f.querySelector("[data-regalar]")?.focus();
}
// la cuenta atrás de la recompra; al llegar a cero el asiento se apaga sin esperar al servidor (el fin es el mismo)
setInterval(() => {
  for (const el of document.querySelectorAll("[data-recompra-fin]")) {
    const s = Math.ceil((+el.dataset.recompraFin - performance.now()) / 1000);
    if (s > 0) { if (el.textContent !== String(s)) { el.textContent = s; el.setAttribute("aria-label", tr("recompra.cuenta", {s})); } continue; }
    const a = el.closest(".asiento");
    a?.classList.add("sin-fichas");
    $(`#personajes [data-asiento="${a?.dataset.asiento}"]`)?.classList.add("sin-fichas");
    el.outerHTML = `<span class="sin-fichas-nota">${esc(tr("recompra.sin_fichas"))}</span>`;
  }
}, 250);
$("#mando").addEventListener("click", async e => {
  const b = e.target.closest("[data-recompra]");
  if (!b) return;
  e.stopPropagation();
  b.disabled = true;  // una recompra por pulsación; el servidor rechaza además cualquier repetición
  try {
    const r = await api("/api/tables/rebuy", {method: "POST"});
    avisar(tr("recompra.hecha", {fichas: fmt(r.amount)}), "ok");
  } catch (err) { avisar(err.message); b.disabled = false; }
});
function cerrarFicha() { const f = $("#ficha-jugador"); if (f) f.hidden = true; fichaDe = null; }
$("#asientos").addEventListener("click", e => {
  const a = e.target.closest(".asiento");
  if (!a || a.classList.contains("heroe") || a.classList.contains("vacio") || !estado || estado.my_seat == null) return;
  e.stopPropagation();
  if (e.target.closest("[data-regalo-rapido]")) return regalarA(+a.dataset.asiento);
  abrirFicha([...$("#asientos").querySelectorAll(".asiento")].indexOf(a));
});
document.addEventListener("click", e => { const f = $("#ficha-jugador"); if (f && !f.hidden && !f.contains(e.target)) cerrarFicha(); });
document.addEventListener("keydown", e => { const f = $("#ficha-jugador"); if (e.key === "Escape" && f && !f.hidden) cerrarFicha(); });
$("#regalos-panel").addEventListener("click", e => {
  const b = e.target.closest("button");
  if (!b || !estado) return;
  if (b.dataset.para) regaloPara = +b.dataset.para;
  else if (b.dataset.cat) regaloCat = b.dataset.cat;
  else if (b.dataset.regalo && regaloPara != null && !regaloEspera) {
    // elegir no envía: primero se confirma (y si no te llega, te lo dice sin cobrar nada)
    if ((YO?.balance ?? 0) < REGALO_PRECIO) return avisar(tr("regalos.sin_fichas", {fichas: REGALO_PRECIO}));
    regaloConfirma = {key: b.dataset.regalo, id: crypto.randomUUID()};
  } else if (b.dataset.cancelar != null) regaloConfirma = null;
  else if (b.dataset.confirmar != null && regaloConfirma && regaloPara != null && !regaloEspera) {
    if (socket?.readyState !== 1) return avisar(tr("regalos.sin_conexion"));
    // el mismo id en cada reintento: el servidor cobra y entrega una sola vez
    socket.send(JSON.stringify({type: "gift", key: regaloConfirma.key, to_seat: regaloPara, request_id: regaloConfirma.id}));
    regaloEspera = true;
    setTimeout(() => { if (regaloEspera) { regaloEspera = false; if (estado) pintarRegalos(estado); } }, 6000);  // sin respuesta: se puede reintentar (mismo id)
  } else return;
  pintarRegalos(estado);
  const k = ["para", "cat", "regalo"].find(x => b.dataset[x]);  // el foco vuelve al mismo botón tras repintar
  if (k) $(`#regalos-panel [data-${k}="${b.dataset[k]}"]`)?.focus();
  else $("#regalos-panel [data-confirmar]")?.focus();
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
function pintarAcciones(t, geo) {
  const panel = $("#panel-accion"), mando = $("#mando");
  panel.classList.toggle("tu-turno", !!t.your_turn);
  const recarga = t.mode === "cash" && t.my_seat != null;  // AUTO RELOAD: siempre a mano, a la derecha de la apuesta
  mando.hidden = !t.your_turn && !recarga;
  mando.classList.toggle("reposo", !t.your_turn);
  $("#recarga-movil").hidden = !recarga;
  $("#recarga-movil").innerHTML = recarga ? recargaHTML(t) : "";
  if (recarga) mando.style.cssText = `--x:${geo[t.my_seat].x}%;--y:${geo[t.my_seat].y}%`;
  // fuera de tu turno, huecos invisibles del mismo ancho: el botón no se mueve de sitio
  const sinFichas = recarga && t.players[t.my_seat].no_chips;  // tu recompra, donde irían los botones de apuesta
  if (!t.your_turn) mando.innerHTML = recarga ? `<div class="subida hueco"></div>${sinFichas ? recompraHTML(t) : `<div class="botones-accion hueco"></div>`}${recargaHTML(t)}` : "";
  $("#atajos").hidden = t.my_seat == null;  // regalos y reacciones, junto a tu placa
  if (t.my_seat != null) $("#atajos").style.cssText = `--x:${geo[t.my_seat].x}%;--y:${geo[t.my_seat].y}%`;
  const yo = t.my_seat != null ? t.players[t.my_seat] : null;
  let anuncio = "";
  if (t.your_turn) {
    mando.style.cssText = `--x:${geo[t.my_seat].x}%;--y:${geo[t.my_seat].y}%`;
    mando.innerHTML = turnoHTML(t, fmt) + (recarga ? recargaHTML(t) : "");
    panel.innerHTML = "";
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
    panel.innerHTML = `<span class="estado">${yo.inactive ? esc(tr("mesa.inactivo_aviso")) : "Te levantarás al terminar esta mano."}</span>`;
  } else {
    const quien = t.players.find(p => p.acting);
    panel.innerHTML = `<span class="estado">${quien ? `Le toca a ${esc(quien.name)}…` : "Repartiendo…"}</span>`;
  }
  if (anuncio && anuncio !== anuncioPrevio) $("#anuncio").textContent = anuncio;
  anuncioPrevio = anuncio;
  // el foco va a Pasar/Igualar, nunca a Retirarse: un Enter distraído no puede tirar la mano
  if (t.your_turn) mando.querySelector("[data-defecto]")?.focus({preventScroll: true});
}

// la cantidad elegida, en el deslizador, la casilla y el botón; en el tope del deslizador, el botón dice «All-in»
function fijarSubida(v) {
  $("#subida-rango").value = $("#subida-valor").value = v;
  const todo = esTodo(estado, v);
  $("#subida-boton").innerHTML = textoSubida(estado, v, fmt);
  $("#subida-boton").classList.toggle("todo", todo);
  $(".mando .subida").classList.toggle("todo", todo);
  $(".mando .subida").style.setProperty("--tono", tonoSubida(estado, v));
}
$("#mando").addEventListener("input", e => {
  if (["subida-rango", "subida-valor"].includes(e.target.id)) fijarSubida(e.target.value);
});
async function pulsarAccion(e) {
  const p = e.target.closest("[data-preset]");
  if (p) { fijarSubida(p.dataset.preset); return; }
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
  e.currentTarget.querySelectorAll("button").forEach(x => x.disabled = true);  // una sola acción por pulsación
  socket?.send(JSON.stringify(mensajeAccion(accion, estado, $("#subida-valor")?.value)));
}
// cuenta atrás de la recompra (4 s) o, ya pasada, «Sin fichas»
function cuentaRecompraHTML(p, quedan) {
  return quedan > 0
    ? `<span class="recompra-cuenta" data-recompra-fin="${p.rebuy_end}" role="timer" aria-label="${esc(tr("recompra.cuenta", {s: quedan}))}">${quedan}</span>`
    : `<span class="sin-fichas-nota">${esc(tr("recompra.sin_fichas"))}</span>`;
}
function recompraHTML(t) {
  const p = t.players[t.my_seat], quedan = Math.ceil((p.rebuy_end - performance.now()) / 1000);
  return `<div class="botones-accion recompra-caja" role="group" aria-label="${esc(tr("recompra.sin_fichas"))}">
    ${cuentaRecompraHTML(p, quedan)}
    <button type="button" class="btn gold recompra-btn" data-recompra aria-label="${esc(tr("recompra.boton_aria", {fichas: fmt(t.rebuy_amount)}))}">${esc(tr("recompra.boton"))} ${fmt(t.rebuy_amount)}</button>
  </div>`;
}
// AUTO RELOAD: interruptor; lo guarda el servidor para tu asiento y el navegador para las próximas mesas
function recargaHTML(t) {
  const on = !!t.auto_reload;
  const titulo = esc(tr(on ? "recarga.titulo_on" : "recarga.titulo_off", {fichas: fmt(t.rebuy_amount || 0)}));
  return `<div class="recarga-caja"><button type="button" class="recarga${on ? " activa" : ""}" data-recarga aria-pressed="${on}" title="${titulo}" aria-label="${titulo}"><span class="recarga-luz" aria-hidden="true"></span>AUTO<br>RELOAD</button></div>`;
}
let recargaMesa = null, avisoRecarga = null;
function sincronizarRecarga(msg) {
  if (!msg.started || msg.mode !== "cash" || msg.my_seat == null) return;
  if (recargaMesa !== msg.table_id) {  // al sentarte, tu preferencia guardada pasa a tu asiento
    recargaMesa = msg.table_id;
    const pref = localStorage.getItem("rp_auto_reload") === "1";
    if (pref !== !!msg.auto_reload) {
      msg.auto_reload = pref;
      api("/api/tables/auto_reload", {method: "POST", body: {on: pref}}).catch(err => avisar(err.message));
    }
  }
  const clave = msg.reload_notice && `${msg.table_id}:${msg.reload_notice}`;
  if (clave && clave !== avisoRecarga) avisar(tr(msg.reload_notice === "partial" ? "recarga.parcial" : "recarga.sin_saldo"));
  avisoRecarga = clave;
}
function pulsarRecarga(e) {
  const b = e.target.closest("[data-recarga]");
  if (!b || !estado) return;
  const on = !estado.auto_reload;
  estado.auto_reload = on;
  localStorage.setItem("rp_auto_reload", on ? "1" : "0");
  b.closest(".recarga-caja").outerHTML = recargaHTML(estado);
  api("/api/tables/auto_reload", {method: "POST", body: {on}}).catch(err => {
    avisar(err.message);
    estado.auto_reload = !on;
    localStorage.setItem("rp_auto_reload", on ? "0" : "1");
  });
}
$("#mando").addEventListener("click", pulsarRecarga);
$("#recarga-movil").addEventListener("click", pulsarRecarga);
$("#panel-accion").addEventListener("click", pulsarAccion);
$("#mando").addEventListener("click", pulsarAccion);

// Levantarse. Entre manos: sales ya. Durante una mano: el servidor tira tu mano, los demás la terminan y, al acabar,
// vuelves al lobby antes de que se reparta la siguiente (que nunca se pinta). Las fichas las liquida siempre el servidor.
const SALIDA_MS = 450;            // fundido de salida de la mesa: se nota sin hacerse lento
const SALIDA_RESULTADO_MS = 1800; // cuánto ves el resultado de tu última mano antes de salir (menos que la pausa entre manos)
let salida = null;                // {mesa, mano, fin, yendo}
let inactivo = false;             // el servidor te levantará por inactividad: al salir se explica por qué
async function levantarse() {
  if (salida?.yendo) return;
  $("#levantarse").disabled = true;
  // marcada antes de preguntar: el aviso del servidor («ya no estás en la mesa») puede llegar por el socket antes que
  // esta respuesta, y también debe salir con fundido en vez de saltar
  const yaPedida = !!salida;
  salida ||= {mesa: estado?.table_id, mano: estado?.hand_number};
  try {
    const r = await api("/api/tables/leave", {method: "POST"});
    if (r.status === "left") return salirDeMesa();
    pintarMesa(estado);
    // la mano pudo terminar antes de que llegara esta respuesta (los bots juegan rápido): el resultado ya está a la vista
    if (estado.status !== "playing" && !salida.fin) salida.fin = setTimeout(levantarse, SALIDA_RESULTADO_MS);
  } catch (err) {
    if (yaPedida || salida?.yendo) return salirDeMesa();  // el servidor ya te levantó (p. ej. empezaba la mano siguiente)
    salida = null;
    $("#levantarse").disabled = false;
    avisar(err.message);
  }
}
function salirDeMesa() {
  if (salida?.yendo) return;
  clearTimeout(salida?.fin);
  salida = {...salida, yendo: true};
  const vista = $("#view-mesa");
  vista.classList.add("saliendo");
  const quieto = matchMedia("(prefers-reduced-motion: reduce)").matches;
  setTimeout(async () => {
    await cargarYo().catch(() => null);  // saldo ya con las fichas de la mesa
    ir("#/lobby");
    vista.classList.remove("saliendo");
  }, quieto ? 0 : SALIDA_MS);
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
  if (quieto) sinVideo(); else video.play().catch(sinVideo);   // sin movimiento: el logo quieto en vez del vídeo
  const imagen = src => new Promise(listo => { const i = new Image(); i.onload = i.onerror = listo; i.src = src; });
  // la música del lobby, lista para sonar al irse la intro (si falla, la intro no espera por ella)
  const musicaLista = pista.readyState >= 4 ? null : new Promise(r => ["canplaythrough", "error"].forEach(ev => pista.addEventListener(ev, r, {once: true})));
  const tareas = [mostrar(), document.fonts?.ready, musicaLista,
    ...["/sala/salon.svg", "/sala/silla.svg", "/sala/crupier.webp", ...PERSONAJES.map(p => `/sala/personajes/${p.id}.webp`)].map(imagen)];
  const pintar = hechas => {
    const pct = progresoIntro(hechas, tareas.length);
    barra.style.setProperty("--progreso", `${pct}%`);
    barra.setAttribute("aria-valuenow", pct);
  };
  pintar(0);
  // shortcut: si algo se cuelga 15 s se abre igual; la sala enseña sus propios errores de red
  const espera = ms => new Promise(r => setTimeout(r, ms));
  const cerrar = () => {
    intro.setAttribute("aria-busy", "false");
    intro.classList.add("fuera");
    sonarMusica();  // la música empieza justo al irse la intro, nunca antes
    setTimeout(() => intro.remove(), quieto ? 0 : 400);
  };
  Promise.all([Promise.race([seguirCarga(tareas, pintar), espera(15000)]), espera(INTRO_MIN_MS)]).then(async () => {
    introHecha = true;
    if (!debeSonar()) return cerrar();
    // El navegador solo deja sonar audio con volumen tras un toque en la página. Si ya lo hubo (o lo permite), la intro se va
    // sola y la música suena en ese instante; si no, la intro termina con «Entrar»: ese toque abre el lobby y arranca la música.
    pista.muted = false; pista.volume = musica.volumen / 100;
    if (await pista.play().then(() => true, () => false)) { sinPermiso = false; return cerrar(); }
    pista.pause(); pista.currentTime = 0;
    const b = $("#intro-entrar");
    barra.hidden = true;           // la carga ya terminó: sin la línea dorada encima del botón
    b.hidden = false; b.focus();
    b.addEventListener("click", () => { sinPermiso = false; cerrar(); }, {once: true});
  });
}
arrancar();
