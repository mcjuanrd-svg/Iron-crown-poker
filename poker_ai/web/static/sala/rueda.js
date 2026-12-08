// Rueda de premios: dibujo y giro. El premio lo decide el servidor antes de girar; aquí solo se anima hasta la
// casilla que el servidor dijo (spin.segment). Nada de este archivo elige ni cambia el resultado.
// Sin DOM, para probarlo con node (tests/ui). Usa tr() de i18n.js.

const VUELTAS_RUEDA = 5;

function etiquetaPremio(n, idioma = "es") {
  return new Intl.NumberFormat(idioma, {notation: "compact", maximumFractionDigits: 1}).format(n);
}

// Rueda medieval (rueda/rueda-iron-crown.webp): 8 casillas de 45°, centradas en 0°, 45°, … (0° = arriba, sentido horario).
// El servidor sigue con sus 10 premios y probabilidades (wheel.py); aquí solo se decide DÓNDE se ve cada premio.
// Las dos casillas más humildes llevan dos premios, uno en cada mitad. [centro de la casilla, mitad: -1, 0 o +1]
const CASILLAS_RUEDA = {
  1000000: [0, 0],      // corona sobre montón de monedas, bajo la espada: JACKPOT
  10000: [45, 0],       // lingotes de oro
  2500: [90, 0],        // monedas y gemas
  500: [135, -1], 1000: [135, 1],   // saco de monedas
  100: [180, -1], 250: [180, 1],    // madera
  100000: [225, 0],     // corona real
  5000: [270, 0],       // gemas
  25000: [315, 0],      // cofre del tesoro
};
const MEDIA_CASILLA = 22.5, MITAD = 11.25;  // grados
// El dibujo es a mano (las barras se desvían hasta ±3°): el puntero para siempre a ≥ 7° de cualquier barra.
const HOLGURA = 7;

// Ángulo (grados, desde arriba, horario) de la rueda donde se ve `chips`; azar ∈ [0, 1) lo mueve dentro de su zona.
function anguloPremio(chips, azar = 0.5) {
  const [centro, mitad] = CASILLAS_RUEDA[chips];
  const zona = (mitad ? MITAD : MEDIA_CASILLA) - HOLGURA;   // medio ancho útil (una mitad mide 2 × MITAD)
  const base = centro + mitad * MITAD;
  return base + (azar * 2 - 1) * zona;
}

// Rotación final (absoluta, grados, horaria) que deja `chips` bajo el puntero de arriba, desde `actual`, con ≥ `vueltas`.
function anguloFinal(chips, actual = 0, azar = 0.5, vueltas = VUELTAS_RUEDA) {
  const objetivo = ((-anguloPremio(chips, azar)) % 360 + 360) % 360;
  const ahora = ((actual % 360) + 360) % 360;
  return actual + vueltas * 360 + ((objetivo - ahora) % 360 + 360) % 360;
}

// Premio que se ve bajo el puntero con la rueda girada `angulo` grados (para comprobar el giro).
function premioEnPuntero(angulo) {
  const bajo = ((-angulo) % 360 + 360) % 360;   // ángulo del dibujo que queda arriba
  for (const [chips, [centro, mitad]] of Object.entries(CASILLAS_RUEDA)) {
    const d = ((bajo - centro + 540) % 360) - 180;   // -180..180 respecto al centro de la casilla
    if (Math.abs(d) < MEDIA_CASILLA && (!mitad || Math.sign(d || mitad) === mitad)) return +chips;
  }
}

// Imagen de la rueda y, encima (girando con ella), la cifra de cada casilla junto al aro, sin tapar el dibujo central.
// Las mitades y el JACKPOT llevan la cifra a un lado (el JACKPOT, a los dos lados de la espada).
function ruedaHTML(idioma = "es") {
  const R = 71;   // radio de las placas (unidades: la imagen mide 200; la rueda, 167): sobre el aro, no sobre los tesoros
  const placa = (grados, texto, clase = "", letra = 6.4) => {
    const t = grados * Math.PI / 180, x = (R * Math.sin(t)).toFixed(2), y = (-R * Math.cos(t)).toFixed(2);
    const g = ((grados % 360) + 360) % 360, derecho = g > 90 && g < 270 ? grados + 180 : grados;  // abajo, sin quedar boca abajo
    const ancho = texto.length * letra * 0.78 + 5;
    return `<g class="placa-premio ${clase}" transform="translate(${x} ${y}) rotate(${derecho})">`
      + `<rect x="${(-ancho / 2).toFixed(1)}" y="-4.8" width="${ancho.toFixed(1)}" height="9.6" rx="2"/>`
      + `<text text-anchor="middle" dominant-baseline="central" font-size="${letra}">${texto}</text></g>`;
  };
  // el JACKPOT, a los dos lados de la espada y del puntero, con letra más pequeña para caber en su casilla
  const placas = Object.entries(CASILLAS_RUEDA).map(([chips, [centro, mitad]]) => +chips >= 1e6
    ? placa(centro - 13, "JACKPOT", "joya", 4.4) + placa(centro + 13, etiquetaPremio(+chips, idioma), "joya", 4.8)
    : placa(centro + mitad * MITAD, etiquetaPremio(+chips, idioma))).join("");
  return `<img class="rueda-img" src="/sala/rueda/rueda-iron-crown.webp" alt="" width="1024" height="1024" draggable="false">`
    + `<svg class="rueda-cifras" viewBox="-100 -100 200 200" aria-hidden="true" focusable="false">${placas}</svg>`;
}

function tablaProbabilidades(odds, idioma = "es") {
  const pct = new Intl.NumberFormat(idioma, {style: "percent", maximumSignificantDigits: 3});
  const num = new Intl.NumberFormat(idioma);
  return `<thead><tr><th>${tr("rueda.col_premio")}</th><th class="num">${tr("rueda.col_prob")}</th></tr></thead><tbody>${
    odds.map(o => `<tr><td>${num.format(o.chips)}</td><td class="num">${pct.format(o.probability)}</td></tr>`).join("")}</tbody>`;
}

function estadoRueda(w, local = d => d.toLocaleString()) {
  if (w.available) return {activo: true, texto: tr("rueda.disponible")};
  const min = Math.ceil(Math.max(0, Date.parse(w.next_at) - Date.parse(w.server_now)) / 60000);
  return {activo: false, texto: tr("rueda.proxima", {cuando: local(new Date(w.next_at)), h: Math.floor(min / 60), min: min % 60})};
}

function resultadoRueda(spin, idioma = "es") {
  return tr("rueda.premio", {fichas: new Intl.NumberFormat(idioma).format(spin.chips)});
}

// Momentos (ms desde que empieza el giro) en que una casilla pasa por el puntero, siguiendo la curva real del giro
// (la cubic-bezier de «.rueda» en sala.css): tics seguidos al principio que se van espaciando hasta parar.
// grados: lo que gira esta tirada; n: casillas; curva: [x1, y1, x2, y2]; separacion: ms mínimos entre tics (no zumban).
function ticsRueda(grados, n, duracion, curva, separacion = 28) {
  const [x1, y1, x2, y2] = curva;
  const b = (s, a, c) => 3 * (1 - s) ** 2 * s * a + 3 * (1 - s) * s * s * c + s ** 3;
  const paso = 360 / n, tics = [];
  for (let k = 1; k * paso <= grados; k++) {
    let lo = 0, hi = 1;  // la curva sube siempre: se busca por bisección el instante en que llega a esa casilla
    for (let i = 0; i < 30; i++) { const m = (lo + hi) / 2; if (b(m, y1, y2) < k * paso / grados) lo = m; else hi = m; }
    const t = Math.round(b((lo + hi) / 2, x1, x2) * duracion);
    if (!tics.length || t - tics[tics.length - 1] >= separacion) tics.push(t);
  }
  return tics;
}

// ------------------------------------------------------------ celebración del premio
const DURACION_PREMIO = 5200;  // ms; igual que las animaciones «premio-*» de sala.css

// Cuanto mayor el premio, más fiesta: título y número de fuegos de fondo.
function nivelPremio(chips) {
  if (chips >= 1e6) return {nivel: "millon", titulo: "rueda.el_millon", fuegos: 16};
  if (chips >= 1e5) return {nivel: "enorme", titulo: "rueda.premio_enorme", fuegos: 14};
  if (chips >= 5000) return {nivel: "grande", titulo: "rueda.gran_premio", fuegos: 11};
  return {nivel: "normal", titulo: "rueda.enhorabuena", fuegos: 8};
}

// Fuegos repartidos alrededor del mensaje, nunca encima del centro (el mensaje debe leerse siempre).
function posicionesFuegos(n) {
  return Array.from({length: n}, (_, i) => {
    const a = i * 2 * Math.PI / n + (i % 2 ? .35 : 0);
    const r = i % 2 ? 44 : 38;  // % desde el centro: fuera de la tarjeta, que ocupa el ~30 % central
    return {x: +(50 + r * Math.cos(a)).toFixed(1), y: +(50 + r * Math.sin(a) * .9).toFixed(1), retraso: +((i * .37) % 1.6).toFixed(2)};
  });
}

function celebracionPremioHTML(spin, idioma = "es") {
  const p = nivelPremio(spin.chips);
  const fuegos = posicionesFuegos(p.fuegos).map((f, i) =>
    `<span class="premio-fuego tono-${i % 4}" style="left:${f.x}%;top:${f.y}%;animation-delay:${f.retraso}s"></span>`).join("");
  return `<div class="premio-rayos"></div>${fuegos}
    <div class="premio-tarjeta premio-${p.nivel}">
      ${p.nivel === "millon" ? `<span class="premio-jackpot">${tr("rueda.jackpot")}</span>` : ""}
      <strong class="premio-titulo">${tr(p.titulo)}</strong>
      <span class="premio-ganado">${tr("rueda.has_ganado")}</span>
      <span class="premio-cifra" data-cifra="${spin.chips}">${new Intl.NumberFormat(idioma).format(spin.chips)}</span>
      <span class="premio-fichas">${tr("rueda.fichas_virtuales")}</span>
    </div>`;
}

// Cifra que sube de 0 al premio (t de 0 a 1, con frenada al final); la cifra final siempre es la exacta.
function cifraEnCurso(chips, t) {
  if (t >= 1) return chips;
  return Math.round(chips * (1 - (1 - Math.max(0, t)) ** 3));
}

if (typeof module !== "undefined") module.exports = {ticsRueda, VUELTAS_RUEDA, etiquetaPremio, anguloFinal, anguloPremio, premioEnPuntero, ruedaHTML, CASILLAS_RUEDA,
  tablaProbabilidades, estadoRueda, resultadoRueda, DURACION_PREMIO, nivelPremio, posicionesFuegos, celebracionPremioHTML, cifraEnCurso};
