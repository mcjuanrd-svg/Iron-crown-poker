// Momento ALL IN: rótulo, fanfarria breve y fuegos alrededor de la mesa, una vez por cada all-in confirmado.
// La parte que decide (qué all-in es nuevo, volumen, notas) no usa DOM ni audio, para probarla con node (tests/ui).
// Usa tr() de i18n.js, que se carga antes.

const DURACION_ALLIN = 2200;  // ms; igual que las animaciones «allin-*» de sala.css
const VOLUMEN_MAX = 0.18;     // ganancia con el control al 100 %: una fanfarria discreta, nunca un susto
const SONIDO_DEFECTO = {silencio: false, volumen: 40};

// all-in nuevos desde el último estado. Solo cuenta lo que el servidor confirmó (history.all_in) y cada evento una
// vez: un estado repetido, uno viejo que llega tarde o el primero tras entrar o recargar no vuelven a celebrarlo.
function nuevosAllIn(t, memoria) {
  const hist = t.history || [];
  const nuevo = () => Object.assign(memoria, {mesa: t.table_id, mano: t.hand_number, vistos: hist.length});
  if (memoria.mesa !== t.table_id) { nuevo(); return []; }                    // primera vez en esta mesa: ya pasó
  if (t.hand_number < memoria.mano) return [];                                // estado de una mano anterior
  if (t.hand_number > memoria.mano) Object.assign(memoria, {mano: t.hand_number, vistos: 0});
  const salen = hist.slice(memoria.vistos).filter(h => h.all_in);
  memoria.vistos = Math.max(memoria.vistos, hist.length);
  return salen;
}

function leerSonido(texto) {
  try {
    const s = JSON.parse(texto);
    const v = Number(s.volumen);
    return {silencio: s.silencio === true, volumen: Number.isFinite(v) ? Math.max(0, Math.min(100, Math.round(v))) : SONIDO_DEFECTO.volumen};
  } catch { return {...SONIDO_DEFECTO}; }
}

function ganancia(s) { return s.silencio ? 0 : VOLUMEN_MAX * s.volumen / 100; }

// Fanfarria de trompeta: tresillo y acorde final (sol-do-mi-sol). [hz, inicio s, duración s]
const FANFARRIA = [[392, 0, .11], [392, .13, .11], [392, .26, .11], [523.25, .4, .22], [659.25, .64, .2], [783.99, .86, .5]];

// Fanfarria triunfal del premio de la rueda: llamada, subida y acorde final do-mi-sol-do. [hz, inicio s, duración s, volumen]
// En el acorde suenan tres notas a la vez: sus volúmenes suman 1 para no pasar del volumen elegido.
const FANFARRIA_PREMIO = [[392, 0, .12], [392, .14, .12], [392, .28, .12], [523.25, .42, .34], [466.16, .8, .12], [523.25, .94, .12],
  [587.33, 1.08, .12], [659.25, 1.22, .3], [783.99, 1.56, .18], [1046.5, 1.78, .9, .4], [659.25, 1.78, .9, .3], [783.99, 1.78, .9, .3]];

function anuncioAllIn(h) { return tr("allin.anuncio", {nombre: h.name, fichas: h.chips}); }

// ------------------------------------------------------------ navegador (sonido y efecto)
let audioCtx = null;
function tocarFanfarria(s, notas = FANFARRIA) {
  const g = ganancia(s);
  if (!g || typeof AudioContext === "undefined") return;
  audioCtx = audioCtx || new AudioContext();
  if (audioCtx.state === "suspended") audioCtx.resume();  // sin un clic previo el navegador no deja sonar: se calla
  const t0 = audioCtx.currentTime + .03;
  const master = audioCtx.createGain();
  master.gain.value = g;
  const filtro = audioCtx.createBiquadFilter();  // sierra filtrada: timbre de metal, sin estridencia
  filtro.type = "lowpass";
  filtro.frequency.value = 2200;
  filtro.connect(master).connect(audioCtx.destination);
  for (const [hz, ini, dur, vol = 1] of notas) {
    const osc = audioCtx.createOscillator(), env = audioCtx.createGain();
    osc.type = "sawtooth";
    osc.frequency.value = hz;
    env.gain.setValueAtTime(0, t0 + ini);
    env.gain.linearRampToValueAtTime(vol, t0 + ini + .025);
    env.gain.setValueAtTime(.8 * vol, t0 + ini + dur * .6);
    env.gain.linearRampToValueAtTime(0, t0 + ini + dur);
    osc.connect(env).connect(filtro);
    osc.start(t0 + ini);
    osc.stop(t0 + ini + dur + .02);
  }
}

// Pitido de «se acaba el tiempo»: doble toque corto y agudo, con el mismo silencio y volumen que la fanfarria.
function tocarPitido(s) {
  const g = ganancia(s);
  if (!g || typeof AudioContext === "undefined") return;
  audioCtx = audioCtx || new AudioContext();
  if (audioCtx.state === "suspended") audioCtx.resume();
  const t0 = audioCtx.currentTime + .01;
  for (const ini of [0, .16]) {
    const osc = audioCtx.createOscillator(), env = audioCtx.createGain();
    osc.type = "square";
    osc.frequency.value = 988;  // si agudo: se oye bien sin ser estridente a este volumen
    env.gain.setValueAtTime(0, t0 + ini);
    env.gain.linearRampToValueAtTime(g * .6, t0 + ini + .01);
    env.gain.linearRampToValueAtTime(0, t0 + ini + .1);
    osc.connect(env).connect(audioCtx.destination);
    osc.start(t0 + ini);
    osc.stop(t0 + ini + .12);
  }
}

function _escAllIn(s) { return String(s).replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"})[c]); }

// Capa decorativa sobre la mesa: no recibe clics y deja libres las cartas (rótulo arriba, fuegos en los bordes).
function efectoAllInHTML(h) {
  const fuegos = ["a", "b", "c", "d", "e", "f"].map(p => `<span class="allin-fuego allin-${p}"></span>`).join("");
  return `<div class="allin-capa" aria-hidden="true"><div class="allin-rotulo"><strong>${_escAllIn(tr("allin.rotulo"))}</strong><span>${_escAllIn(h.name)}</span></div>${fuegos}</div>`;
}

if (typeof module !== "undefined") module.exports = {DURACION_ALLIN, VOLUMEN_MAX, SONIDO_DEFECTO, FANFARRIA, FANFARRIA_PREMIO, nuevosAllIn,
  leerSonido, ganancia, anuncioAllIn, efectoAllInHTML};
