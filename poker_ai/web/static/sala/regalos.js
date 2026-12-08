// Regalos de broma entre jugadores: cuestan REGALO_PRECIO fichas de la cartera y en la mesa son solo visuales
// (no tocan las fichas en juego, cartas ni apuestas).
// El servidor valida y reparte cada regalo a toda la mesa; aquí está el catálogo, qué regalos son nuevos,
// el dibujo de cada animación y su sonido sintetizado. La lógica pura se prueba con node (tests/ui/regalos.test.js).
// Añadir un regalo: una entrada en REGALOS, su clave en moderation.GIFTS, su nombre en i18n.js y su efecto en sala.css.

const REGALO_VUELO = 700;     // ms del viaje desde quien regala (igual que «regalo-vuela» en sala.css)
const REGALO_TOTAL = 2900;    // ms hasta que el regalo desaparece del todo
const REGALOS_A_LA_VEZ = 4;   // animaciones simultáneas como mucho: lo demás se descarta, no se acumula
const REGALO_PRECIO = 10;     // fichas de la cartera por regalo (igual que ledger.GIFT_PRICE; lo comprueba test_gifts)

// Chupete: no hay emoji, se dibuja (escudo, anilla y tetina).
const SVG_CHUPETE = `<svg viewBox="0 0 40 40" width="1em" height="1em" aria-hidden="true"><circle cx="20" cy="29" r="7" fill="none" stroke="#7fc8f8" stroke-width="3.5"/><ellipse cx="20" cy="18" rx="15" ry="8" fill="#f7a8c8" stroke="#c9578a" stroke-width="2"/><circle cx="20" cy="18" r="4" fill="#fff4c2"/><ellipse cx="20" cy="8" rx="5" ry="6" fill="#ffe08a" opacity=".9"/></svg>`;

// Muslo de pavo: el mismo dibujo que llevaba el mercader.
const IMG_MUSLO = `<img src="/sala/personajes/pavo.svg" alt="" draggable="false" style="height:1.3em;width:auto;vertical-align:-.25em">`;

// icono: lo que viaja y se ve en el catálogo. fx: lo que aparece al llegar (varios trozos = varias piezas que salen).
// dice: bocadillo (clave de i18n). sonido: receta de SONIDOS.
const REGALOS = [
  {key: "tissue", cat: "bebe", icono: "🧻", fx: ["🧻", "🤧", "🧻"], sonido: "soplo"},
  {key: "bottle", cat: "bebe", icono: "🍼", fx: ["🍼"], sonido: "pop"},
  {key: "drumstick", cat: "bebe", icono: IMG_MUSLO, fx: [IMG_MUSLO], sonido: "pop"},
  {key: "pacifier", cat: "bebe", icono: SVG_CHUPETE, fx: [SVG_CHUPETE], sonido: "pop"},
  {key: "milk", cat: "bebe", icono: "🥛", fx: ["🥛"], sonido: "trago"},
  {key: "kisses", cat: "divertido", icono: "💋", fx: ["💋", "❤️", "💕", "❤️"], sonido: "beso"},
  {key: "hush_hand", cat: "divertido", icono: "✋", fx: ["✋"], dice: true, sonido: "chist"},
  {key: "shush", cat: "divertido", icono: "🤫", fx: ["🤫"], dice: true, sonido: "chist"},
  {key: "egg", cat: "divertido", icono: "🥚", fx: ["🍳"], sonido: "huevo"},
  {key: "tomato", cat: "divertido", icono: "🍅", fx: ["🍅"], sonido: "plaf"},
  {key: "evil_laugh", cat: "divertido", icono: "😈", fx: ["😈"], dice: true, sonido: "risa"},
  {key: "beer", cat: "medieval", icono: "🍺", fx: ["🍺"], sonido: "brindis"},
  {key: "axe", cat: "medieval", icono: "🪓", fx: ["🪓"], sonido: "hacha"},
  {key: "sword", cat: "medieval", icono: "🗡️", fx: ["🗡️"], sonido: "espada"},
  {key: "goat", cat: "medieval", icono: "🐐", fx: ["💪", "🐐", "💪"], dice: true, sonido: "epico"},
];
const CATEGORIAS = ["bebe", "divertido", "medieval"];
const REGALO = Object.fromEntries(REGALOS.map(r => [r.key, r]));

// Regalos que aún no se han animado. La primera vista de cada mesa no anima nada (al entrar no se repite
// lo de antes); si llegan muchos de golpe, solo los últimos REGALOS_A_LA_VEZ.
function nuevosRegalos(t, memoria) {
  const lista = (t.gifts || []).filter(g => REGALO[g.key]);
  const primera = memoria.mesa !== t.table_id;
  if (primera) Object.assign(memoria, {mesa: t.table_id, visto: 0});
  const nuevos = primera ? [] : lista.filter(g => g.id > memoria.visto);
  memoria.visto = Math.max(memoria.visto, ...lista.map(g => g.id));
  return nuevos.slice(-REGALOS_A_LA_VEZ);
}

// Rótulo accesible y línea para el lector de pantalla: «Ana regala Cerveza a Bea».
function anuncioRegalo(g, tr) {
  return tr("regalos.anuncio", {de: g.from_name, regalo: tr(`regalo.${g.key}`), para: g.to_name});
}

// Animación de un regalo dentro de la capa de la mesa. o y d: centros (px) del avatar de origen y de destino.
function regaloHTML(g, o, d, tr) {
  const r = REGALO[g.key];
  const fx = r.fx.map((x, i) => `<span class="regalo-pieza p${i}">${x}</span>`).join("");
  const dice = r.dice ? `<span class="regalo-dice">${tr(`regalo.${g.key}.dice`)}</span>` : "";
  return `<div class="regalo regalo-${g.key}" aria-hidden="true" style="--ox:${Math.round(o.x - d.x)}px;--oy:${Math.round(o.y - d.y)}px;left:${Math.round(d.x)}px;top:${Math.round(d.y)}px">
    <span class="regalo-vuela">${r.icono}</span><span class="regalo-fx">${fx}</span>${dice}</div>`;
}

// Regalo que se queda delante del avatar (el servidor cuenta las manos: hands_left incluye la que se juega).
// Un punto por mano que le queda, de GIFT_HANDS. llega: recién enviado; aparece cuando termina el viaje.
const REGALO_MANOS = 3;
function regaloFijoHTML(g, tr, llega) {
  const r = REGALO[g.key];
  if (!r) return "";
  const n = Math.max(0, Math.min(REGALO_MANOS, g.hands_left));
  const puntos = Array.from({length: REGALO_MANOS}, (_, i) => `<i class="${i < n ? "on" : ""}"></i>`).join("");
  const titulo = tr("regalos.fijo", {regalo: tr(`regalo.${g.key}`), de: g.from_name, n});
  return `<div class="regalo-fijo regalo-fijo-${g.key}${llega ? " llega" : ""}" title="${titulo}">
    <span class="regalo-fijo-icono" aria-hidden="true">${r.icono}</span><span class="regalo-manos" aria-hidden="true">${puntos}</span></div>`;
}

// Catálogo del panel: pestañas de categoría y una ficha por regalo (icono animado, nombre y «Enviar»).
function catalogoHTML(cat, puedeEnviar, tr) {
  const tabs = CATEGORIAS.map(c => `<button type="button" role="tab" class="regalos-tab" data-cat="${c}" aria-selected="${c === cat}">${tr(`regalos.cat.${c}`)}</button>`).join("");
  const fichas = REGALOS.filter(r => r.cat === cat).map(r => `<li class="regalo-ficha">
    <span class="regalo-muestra regalo-muestra-${r.key}" aria-hidden="true">${r.icono}</span>
    <span class="regalo-nombre">${tr(`regalo.${r.key}`)}</span>
    <span class="regalo-precio">${tr("regalos.precio", {fichas: REGALO_PRECIO})}</span>
    <button type="button" class="regalo-enviar" data-regalo="${r.key}" ${puedeEnviar ? "" : "disabled"}
      aria-label="${tr("regalos.enviar_a", {regalo: tr(`regalo.${r.key}`), fichas: REGALO_PRECIO})}">${tr("regalos.enviar")}</button></li>`).join("");
  return `<div class="regalos-tabs" role="tablist">${tabs}</div><ul class="regalos-lista">${fichas}</ul>`;
}

// ------------------------------------------------------------ sonidos (WebAudio, con el volumen y silencio de la sala)
// Cada paso: [forma, f inicial, f final, inicio s, duración s, volumen]. «ruido-*» es ruido filtrado (paso bajo,
// banda o alto) cuyo filtro barre de f inicial a f final. Suenan al llegar el regalo, no al salir.
const SONIDOS = {
  soplo: [["ruido-banda", 600, 2400, 0, .35, .7]],
  pop: [["sine", 900, 260, 0, .12, 1], ["sine", 1300, 700, .14, .08, .5]],
  trago: [["sine", 220, 160, 0, .12, .8], ["sine", 200, 150, .18, .12, .8], ["sine", 180, 130, .36, .14, .8]],
  beso: [["sine", 1500, 500, 0, .07, .9], ["sine", 1700, 600, .2, .07, .7]],
  chist: [["ruido-alto", 3500, 5000, 0, .9, .8]],
  huevo: [["ruido-alto", 3000, 3000, 0, .04, 1], ["ruido-bajo", 900, 200, .05, .25, 1]],
  plaf: [["ruido-bajo", 1200, 150, 0, .3, 1], ["sine", 140, 60, 0, .2, .8]],
  risa: [["sawtooth", 260, 230, 0, .13, .7], ["sawtooth", 240, 210, .2, .13, .7], ["sawtooth", 220, 190, .4, .13, .7],
    ["sawtooth", 200, 160, .6, .22, .7]],
  brindis: [["sine", 180, 140, 0, .14, .7], ["sine", 170, 130, .18, .14, .7], ["triangle", 2100, 2100, .45, .5, .6],
    ["triangle", 2640, 2640, .47, .45, .4]],
  hacha: [["ruido-banda", 400, 1800, 0, .2, .6], ["sine", 110, 45, .2, .35, 1], ["triangle", 1400, 1400, .22, .4, .25]],
  espada: [["ruido-banda", 800, 4000, 0, .25, .7], ["triangle", 2900, 2900, .22, .7, .45], ["triangle", 3870, 3870, .22, .5, .3]],
  epico: [["sawtooth", 98, 98, 0, .9, .8], ["sawtooth", 147, 147, 0, .9, .6], ["sawtooth", 196, 196, .05, .9, .5],
    ["sawtooth", 247, 247, .45, .8, .5], ["sawtooth", 294, 294, .45, .8, .5]],
};

function tocarRegalo(s, key, retardo = REGALO_VUELO / 1000) {
  const g = ganancia(s);
  const receta = SONIDOS[REGALO[key]?.sonido];
  if (!g || !receta || typeof AudioContext === "undefined") return;
  audioCtx = audioCtx || new AudioContext();  // el mismo contexto que la fanfarria (allin.js)
  if (audioCtx.state === "suspended") audioCtx.resume();
  const t0 = audioCtx.currentTime + retardo;
  const master = audioCtx.createGain();
  master.gain.value = g;
  master.connect(audioCtx.destination);
  for (const [forma, f0, f1, ini, dur, vol] of receta) {
    const env = audioCtx.createGain();
    env.gain.setValueAtTime(0, t0 + ini);
    env.gain.linearRampToValueAtTime(vol, t0 + ini + .015);
    env.gain.exponentialRampToValueAtTime(.001, t0 + ini + dur);
    env.connect(master);
    let fuente, freq;
    if (forma.startsWith("ruido")) {
      const n = Math.ceil(audioCtx.sampleRate * dur), buf = audioCtx.createBuffer(1, n, audioCtx.sampleRate);
      const datos = buf.getChannelData(0);
      for (let i = 0; i < n; i++) datos[i] = Math.random() * 2 - 1;
      fuente = audioCtx.createBufferSource();
      fuente.buffer = buf;
      const filtro = audioCtx.createBiquadFilter();
      filtro.type = {"ruido-bajo": "lowpass", "ruido-banda": "bandpass", "ruido-alto": "highpass"}[forma];
      freq = filtro.frequency;
      fuente.connect(filtro).connect(env);
    } else {
      fuente = audioCtx.createOscillator();
      fuente.type = forma;
      freq = fuente.frequency;
      fuente.connect(env);
    }
    freq.setValueAtTime(f0, t0 + ini);
    freq.exponentialRampToValueAtTime(f1, t0 + ini + dur);
    fuente.start(t0 + ini);
    fuente.stop(t0 + ini + dur + .02);
  }
}

if (typeof module !== "undefined") module.exports = {REGALO_VUELO, REGALO_TOTAL, REGALOS_A_LA_VEZ, REGALO_PRECIO, REGALOS, CATEGORIAS, SONIDOS,
  REGALO_MANOS, nuevosRegalos, anuncioRegalo, regaloHTML, regaloFijoHTML, catalogoHTML};
