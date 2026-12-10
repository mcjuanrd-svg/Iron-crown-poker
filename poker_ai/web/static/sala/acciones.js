// Panel de acciones del turno: HTML y mensaje al servidor a partir del estado que manda el servidor.
// Sin DOM, para poder probarlo con node (tests/ui). El servidor vuelve a validar cada acción.
// Usa tr() de i18n.js, que se carga antes (en la prueba, también como global).

function fmtFichas(n) { return Number(n).toLocaleString("es-ES"); }

// Mando del turno, a la derecha de tu asiento: primero, en su propia casilla, el deslizador vertical con la cantidad
// encima; a su derecha, en otra, los botones (Retirarse y Pasar/Igualar juntos, Sí a todo, los atajos de bote y el
// botón que confirma la subida). No hay botón de all-in aparte: el tope del deslizador es tu stack y, con el deslizador justo ahí, el botón de
// confirmar dice «All-in» y manda la acción all_in de siempre (mensajeAccion). Pasar solo aparece si no hay nada que
// igualar; si lo hay, en su sitio está Igualar. El texto «Te toca · N s» solo lo oye el lector de pantalla: el tiempo
// se ve en el borde LED de tu placa (ledTiempo).
// «Sí a todo» iguala lo que hay apostado ahora mismo (si no llegas, el servidor lo deja en all-in, como Igualar);
// nunca sube ni acepta apuestas futuras. Sin nada que igualar, está desactivado y no manda nada.
function topeSubida(t) { return t.max_raise || t.hero_stack; }

// ¿Con esta cantidad te lo juegas todo? Solo en el tope exacto del deslizador y si ese tope es todo tu stack
// (en pot-limit el tope puede ser el bote, y entonces no es all-in).
function esTodo(t, valor) {
  const tope = topeSubida(t);
  return t.legal.includes("raise") && tope >= t.hero_stack && +valor >= tope;
}

// Color del deslizador: granate hasta el 75 % del recorrido; desde ahí, verde que se va dorando hasta el oro del all-in.
const ROJO_SUBIDA = [163, 58, 72], VERDE_SUBIDA = [60, 191, 106], ORO_SUBIDA = [212, 168, 73];
function tonoSubida(t, valor) {
  const tope = topeSubida(t), f = tope > t.min_raise ? (+valor - t.min_raise) / (tope - t.min_raise) : 1;
  if (f < 0.75) return `rgb(${ROJO_SUBIDA})`;
  const k = Math.min(1, (f - 0.75) / 0.25);
  return `rgb(${VERDE_SUBIDA.map((v, i) => Math.round(v + (ORO_SUBIDA[i] - v) * k))})`;
}

// Texto del botón que confirma la subida: «Subir a N» (lo que tendrás apostado) o, en el tope, «All-in N».
function textoSubida(t, valor, fmt = fmtFichas) {
  if (esTodo(t, valor)) return tr("accion.all_in", {fichas: fmt(t.hero_stack)});
  const apuesta = t.players[t.my_seat]?.bet || 0;
  return tr("accion.subir_a", {total: fmt(apuesta + +valor)});
}

function turnoHTML(t, fmt = fmtFichas) {
  const subir = t.legal.includes("raise");
  const tope = topeSubida(t);
  const preset = f => Math.max(t.min_raise, Math.min(tope, Math.round(t.to_call + f * (t.pot + t.to_call))));
  const retirarse = t.legal.includes("fold")
    ? `<button type="button" class="btn accion" data-accion="fold" aria-label="${tr("accion.retirarse_aria")}">${tr("accion.retirarse")}</button>` : "";
  const seguir = t.to_call
    ? `<button type="button" class="btn accion principal" data-accion="call" data-defecto aria-label="${tr("accion.igualar_aria", {fichas: t.to_call})}">${tr("accion.igualar", {fichas: fmt(t.to_call)})}</button>`
    : t.legal.includes("check")
      ? `<button type="button" class="btn accion principal" data-accion="check" data-defecto aria-label="${tr("accion.pasar_aria")}">${tr("accion.pasar")}</button>` : "";
  const puedeTodo = t.to_call > 0 && t.legal.includes("call");
  const siTodo = puedeTodo
    ? `<button type="button" class="btn accion si-todo" data-accion="call" aria-label="${tr("accion.si_todo_aria", {fichas: Math.min(t.to_call, t.hero_stack)})}"><span aria-hidden="true">✔✔</span> ${tr("accion.si_todo")}</button>`
    : `<button type="button" class="btn accion si-todo" disabled aria-label="${tr("accion.si_todo_nada")}"><span aria-hidden="true">✔✔</span> ${tr("accion.si_todo")}</button>`;
  const todo = esTodo(t, t.min_raise);  // stack corto: el mínimo ya es todo
  return `<span class="estado sr-only">${tr("turno.estado", {tiempo: `<span class="reloj" data-reloj>${Math.ceil(t.seconds_left)}</span>`})}
      ${t.to_call ? tr("turno.igualar_cuanto", {fichas: fmt(t.to_call)}) : tr("turno.puedes_pasar")}</span>
    ${subir ? `<div class="subida${todo ? " todo" : ""}" style="--tono:${tonoSubida(t, t.min_raise)}">
      <input type="number" id="subida-valor" min="${t.min_raise}" max="${tope}" value="${t.min_raise}" aria-label="${tr("accion.subir_fichas")}">
      ${tope >= t.hero_stack ? `<button type="button" class="marca-todo" data-preset="${tope}" aria-label="${tr("accion.all_in", {fichas: fmt(t.hero_stack)})}">${tr("accion.al_maximo")}</button>` : ""}
      <input type="range" id="subida-rango" min="${t.min_raise}" max="${tope}" step="1" value="${t.min_raise}" aria-orientation="vertical" aria-label="${tr("accion.subir_fichas")}">
    </div>` : ""}
    <div class="botones-accion">
      <div class="basicas" role="group" aria-label="${tr("accion.basicas")}">${retirarse}${seguir}</div>
      ${siTodo}
      ${subir ? `<div class="presets">
        <button type="button" class="btn accion preset" data-preset="${preset(0.5)}">${tr("accion.medio_bote")}</button>
        <button type="button" class="btn accion preset" data-preset="${preset(0.75)}">${tr("accion.tres_cuartos")}</button>
        <button type="button" class="btn accion preset" data-preset="${t.pot_limit ? tope : preset(1)}">${tr("accion.bote")}</button>
      </div>
      <button type="button" class="btn accion confirmar${todo ? " todo" : ""}" data-accion="raise" id="subida-boton">${textoSubida(t, t.min_raise, fmt)}</button>` : ""}
    </div>
`;
}

// Borde LED de la placa de quien tiene el turno: la tira verde se apaga a medida que pasa el tiempo. --resto lo pone
// aquí el estado del servidor y luego el reloj de sala.js (arrancarReloj), el mismo que cuenta los segundos.
function ledTiempo(t) {
  const resto = t.turn_seconds ? Math.max(0, Math.min(1, t.seconds_left / t.turn_seconds)) : 0;
  return `<span class="led-tiempo" data-barra aria-hidden="true" style="--resto:${resto.toFixed(3)}">` +
    `<svg><rect pathLength="100"></rect></svg></span>`;
}

function turnoAnuncio(t) {
  return t.to_call ? tr("turno.anuncio_igualar", {fichas: t.to_call}) : tr("turno.anuncio_pasar");
}

// Aviso de «se acaba el tiempo» para quien tiene el reloj en marcha (s = segundos que le quedan). Un turno es
// mesa+mano+asiento+acciones ya hechas: cambia en cuanto alguien actúa. memoria recuerda el último turno avisado,
// así un estado repetido o una reconexión no vuelven a avisar. Devuelve null (ocultar) o {texto, nuevo, pitido}:
// pitido es true una vez por cada segundo que queda (3, 2, 1), para el sonido intermitente.
const AVISO_SEGUNDOS = 3;
function alertaTiempo(t, s, memoria) {
  const i = t.seconds_left == null ? -1 : t.players.findIndex(p => p.acting);
  if (i < 0 || s > AVISO_SEGUNDOS) return null;
  const clave = `${t.table_id}:${t.hand_number}:${i}:${t.history.length}`;
  const nuevo = memoria.avisado !== clave, pitido = s > 0 && memoria.pitido !== `${clave}:${s}`;
  memoria.avisado = clave;
  if (pitido) memoria.pitido = `${clave}:${s}`;
  const p = t.players[i];
  return {nuevo, pitido, texto: p.hero ? tr("turno.alerta_tuya", {s}) : tr("turno.alerta_otro", {nombre: p.name, s})};
}

// Lo que se manda al servidor al pulsar un botón: exactamente la acción de ese botón, nada más.
// Subir con el deslizador en su tope (todo tu stack) es el all-in de siempre: una sola acción all_in.
function mensajeAccion(accion, t, valorSubida) {
  if (accion === "raise" && esTodo(t, valorSubida)) return {type: "action", action_id: t.action_id, action: "all_in", amount: 0};
  return {type: "action", action_id: t.action_id, action: accion, amount: accion === "raise" ? +valorSubida : 0};
}

// Medidor de tu mano bajo tu placa: 9 LED (1-3 rojo, 4-6 naranja, 7-9 verde) y el nombre de la jugada.
// Lo calcula el servidor (analysis.hand_meter, el mismo evaluador que reparte el bote); no es probabilidad de ganar.
function medidorManoHTML(m) {
  if (!m) return "";
  const hecha = tr(`mano.${m.made}`);
  // sin jugada (carta alta) manda el proyecto; con jugada, se añade detrás
  const texto = !m.draw ? hecha : m.made === "high_card" ? tr(`mano.proyecto_${m.draw}`) : `${hecha} + ${tr(`mano.proyecto_${m.draw}`)}`;
  const leds = Array.from({length: 9}, (_, i) =>
    `<span class="led ${i < 3 ? "rojo" : i < 6 ? "naranja" : "verde"}${i < m.leds ? " on" : ""}"></span>`).join("");
  return `<div class="medidor-mano" role="img" aria-label="${tr("mano.aria", {texto, n: m.leds})}">` +
    `<span class="leds" aria-hidden="true">${leds}</span><span class="medidor-texto" aria-hidden="true">${texto}</span></div>`;
}

if (typeof module !== "undefined") module.exports = {medidorManoHTML, turnoHTML, turnoAnuncio, mensajeAccion, ledTiempo, esTodo, textoSubida, tonoSubida, alertaTiempo, AVISO_SEGUNDOS};
