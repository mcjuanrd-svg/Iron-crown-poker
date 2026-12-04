// Rueda de premios: dibujo y giro. El premio lo decide el servidor antes de girar; aquí solo se anima hasta la
// casilla que el servidor dijo (spin.segment). Nada de este archivo elige ni cambia el resultado.
// Sin DOM, para probarlo con node (tests/ui). Usa tr() de i18n.js.

const VUELTAS_RUEDA = 5;

function etiquetaPremio(n, idioma = "es") {
  return new Intl.NumberFormat(idioma, {notation: "compact", maximumFractionDigits: 1}).format(n);
}

// Ángulo final (absoluto, en grados, horario) para que el centro de la casilla `indice` quede bajo el puntero de
// arriba, partiendo del ángulo actual y dando al menos `vueltas` vueltas completas.
function anguloFinal(indice, n, actual = 0, vueltas = VUELTAS_RUEDA) {
  const paso = 360 / n;
  const objetivo = ((-(indice + 0.5) * paso) % 360 + 360) % 360;   // rotación que pone esa casilla arriba
  const ahora = ((actual % 360) + 360) % 360;
  return actual + vueltas * 360 + ((objetivo - ahora) % 360 + 360) % 360;
}

// Casilla que queda bajo el puntero con la rueda girada `angulo` grados (para comprobar el giro).
function casillaEnPuntero(angulo, n) {
  const paso = 360 / n;
  return Math.floor((((-angulo) % 360 + 360) % 360) / paso) % n;
}

function ruedaSVG(segmentos, idioma = "es") {
  const n = segmentos.length, r = 100, paso = 2 * Math.PI / n;
  const punto = (a, radio) => [(radio * Math.sin(a)).toFixed(2), (-radio * Math.cos(a)).toFixed(2)];
  const porciones = segmentos.map((chips, i) => {
    const [x1, y1] = punto(i * paso, r), [x2, y2] = punto((i + 1) * paso, r);
    const [tx, ty] = punto((i + 0.5) * paso, r * 0.68);
    const grados = ((i + 0.5) * 360 / n).toFixed(2);
    const clase = chips >= 1e6 ? "joya" : i % 2 ? "par" : "impar";
    return `<path class="porcion ${clase}" d="M0 0 L${x1} ${y1} A${r} ${r} 0 0 1 ${x2} ${y2} Z"/>`
      + `<text class="${clase}" x="${tx}" y="${ty}" transform="rotate(${grados} ${tx} ${ty})" text-anchor="middle" dominant-baseline="middle">${etiquetaPremio(chips, idioma)}</text>`;
  }).join("");
  const bombillas = Array.from({length: n * 2}, (_, i) => {  // luces del aro, entre casilla y casilla
    const [x, y] = punto(i * paso / 2, 101.5);
    return `<circle class="bombilla" cx="${x}" cy="${y}" r="1.6"/>`;
  }).join("");
  return `<svg viewBox="-104 -104 208 208" aria-hidden="true" focusable="false"><circle r="103" class="aro"/>${porciones}${bombillas}<circle r="14" class="eje"/></svg>`;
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

if (typeof module !== "undefined") module.exports = {VUELTAS_RUEDA, etiquetaPremio, anguloFinal, casillaEnPuntero, ruedaSVG,
  tablaProbabilidades, estadoRueda, resultadoRueda};
