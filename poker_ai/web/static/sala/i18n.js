// Textos de la sala por idioma. Toda frase nueva que vea una persona va aquí, nunca escrita en el código.
// shortcut: solo hay español y aún quedan textos antiguos en index.html y sala.js; se irán moviendo aquí.
const TEXTOS = {
  es: {
    "turno.estado": "Te toca · {reloj} s.",
    "turno.igualar_cuanto": "Para igualar: {fichas}",
    "turno.puedes_pasar": "Puedes pasar.",
    "turno.anuncio_igualar": "Te toca. Para igualar {fichas} fichas.",
    "turno.anuncio_pasar": "Te toca. Puedes pasar.",
    "accion.basicas": "Acciones básicas",
    "accion.retirarse": "Retirarse",
    "accion.retirarse_aria": "Retirarse: abandonar la mano",
    "accion.pasar": "Pasar",
    "accion.pasar_aria": "Pasar sin apostar",
    "accion.igualar": "Igualar {fichas}",
    "accion.igualar_aria": "Igualar {fichas} fichas",
    "accion.subir_a": "Subir a {total}",
    "accion.subir_fichas": "Fichas para subir",
    "accion.medio_bote": "½ bote",
    "accion.tres_cuartos": "¾",
    "accion.bote": "Bote",
    "accion.all_in": "All-in {fichas}",
  },
};
const IDIOMA = (typeof document !== "undefined" && document.documentElement.lang) || "es";

function tr(clave, vars = {}) {
  const texto = (TEXTOS[IDIOMA] || TEXTOS.es)[clave] ?? TEXTOS.es[clave] ?? clave;
  return texto.replace(/\{(\w+)\}/g, (_, k) => vars[k] ?? "");
}

if (typeof module !== "undefined") module.exports = {TEXTOS, tr};
