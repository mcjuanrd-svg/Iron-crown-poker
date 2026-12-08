// Brillo sobre las cartas de quien gana la mano. Sin DOM, para poder probarlo con node (tests/ui).
// Solo con el resultado ya confirmado por el servidor (t.result llega cuando la mano ha terminado).

const RITMO_CELEBRACION = typeof module !== "undefined" ? require("./ritmo.js").RITMO_MANO : RITMO_MANO;  // ritmo.js: un 60 % más lento que el original
const DURACION_CELEBRACION = Math.round(2400 * RITMO_CELEBRACION); // ms; igual que la animación «celebracion» de sala.css
const FIN_DE_MANO = ["between", "finished", "closed"];

// Asientos que ganan fichas en la mano: nunca quien se retiró, quedó eliminado o pierde.
function ganadores(t) {
  if (!t.result || !FIN_DE_MANO.includes(t.status)) return [];
  return t.players.flatMap((p, i) => (t.result.net[i] > 0 && !p.empty && !p.folded && !p.out ? [i] : []));
}

// El servidor puede mandar varios estados con el mismo resultado y la mesa se vuelve a pintar en cada uno.
// memoria recuerda cuándo empezó la celebración de esta mano: devuelve {asiento: ms ya transcurridos} para
// seguir la animación donde iba (sin reiniciarla) y nada cuando ya pasó su duración.
function celebracion(t, ahora, memoria) {
  const quienes = ganadores(t);
  if (!quienes.length) return {};
  const clave = `${t.table_id}:${t.hand_number}`;
  if (memoria.clave !== clave) Object.assign(memoria, {clave, inicio: ahora});
  const pasado = ahora - memoria.inicio;
  return pasado < DURACION_CELEBRACION ? Object.fromEntries(quienes.map(i => [i, pasado])) : {};
}

// Clase y retraso negativo para el contenedor de cartas de un asiento.
function claseCelebracion(estado, i) {
  return i in estado ? {clase: " ganador", estilo: ` style="--celebracion-desfase:-${Math.round(estado[i])}ms"`} : {clase: "", estilo: ""};
}

if (typeof module !== "undefined") module.exports = {DURACION_CELEBRACION, ganadores, celebracion, claseCelebracion};
