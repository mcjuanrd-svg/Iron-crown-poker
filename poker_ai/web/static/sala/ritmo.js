// Ritmo de la mano: cuánto más despacio van sus animaciones (reparto y giro de cartas, fichas al bote y al ganador,
// brillo y reacciones del ganador, ALL IN). 1 = el ritmo original; 1.6 = un 60 % más lento que el original (1,28 × 1,25: un 25 % más lento que el ritmo anterior), para seguir la jugada.
// Solo es visual: no toca el tiempo para decidir (turn_seconds del servidor y su cuenta atrás), ni reglas ni fichas.
// sala.css lo usa como --ritmo; reparto.js, fichas (sala.js), celebracion.js y allin.js, como RITMO_MANO.
var RITMO_MANO = 1.6;
if (typeof document !== "undefined") document.documentElement.style.setProperty("--ritmo", RITMO_MANO);
if (typeof module !== "undefined") module.exports = {RITMO_MANO};
