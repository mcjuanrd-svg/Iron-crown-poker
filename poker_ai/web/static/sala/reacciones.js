// Reacciones de la mesa. Viaja solo la clave; quien la recibe la ve en su idioma (traducir() de i18n.js).
// Las claves deben coincidir con REACTIONS de poker_ai/online/moderation.py (lo comprueba test_reactions).
const REACCIONES = [
  ["good_hand", "👏"], ["good_luck", "🍀"], ["nice_move", "✨"],
  ["well_played", "🤝"], ["one_more_hand", "🔁"], ["thanks", "🙏"],
  ["celebrate", "🎉"], ["cool", "😎"], ["surprised", "😮"],
  ["nervous", "😬"], ["thinking", "🤔"], ["facepalm", "🤦"],
  ["strong_hand", "💪"], ["unlucky", "🍂"], ["winner", "👑"],
  ["nice_bluff", "🎭"],
];

function _esc(s) {
  return String(s).replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
}

function textoReaccion(clave, idioma) {
  return traducir(`reaccion.${clave}`, idioma) || traducir("reaccion.desconocida", idioma);
}

function botonesReaccion(idioma) {
  return REACCIONES.map(([clave, icono]) => {
    const {texto, idioma: lang} = textoReaccion(clave, idioma);
    // solo el icono a la vista; el texto sigue en el botón para lectores de pantalla y como tooltip
    return `<button type="button" class="reaccion" data-reaccion="${clave}" lang="${lang}" title="${_esc(texto)}">` +
      `<span class="icono" aria-hidden="true">${icono}</span><span class="reaccion-texto">${_esc(texto)}</span></button>`;
  }).join("");
}

// Una reacción recibida: nombre de quien la envía y el texto en el idioma de quien la lee.
function lineaReaccion(m, idioma) {
  const icono = (REACCIONES.find(([c]) => c === m.key) || [null, "💬"])[1];
  const {texto, idioma: lang} = textoReaccion(m.key, idioma);
  return `<span class="quien">${_esc(m.name)}:</span> <span class="icono" aria-hidden="true">${icono}</span>` +
    `<span lang="${lang}">${_esc(texto)}</span>`;
}

function mensajeReaccion(clave) { return {type: "reaction", key: clave}; }

if (typeof module !== "undefined") module.exports = {REACCIONES, textoReaccion, botonesReaccion, lineaReaccion, mensajeReaccion};
