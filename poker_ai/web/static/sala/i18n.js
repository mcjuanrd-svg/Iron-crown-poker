// Textos de la sala por idioma. Toda frase nueva que vea una persona va aquí, nunca escrita en el código.
// FUENTE es el idioma de origen: si una clave falta en el idioma elegido, se usa la de FUENTE.
// shortcut: la interfaz solo está escrita en español (las reacciones, en seis idiomas) y aún quedan textos
// antiguos en index.html y sala.js; se irán moviendo aquí.
const FUENTE = "es";
const TEXTOS = {
  es: {
    "idioma.nombre": "Español",
    "idioma.etiqueta": "Idioma",
    "turno.estado": "Te toca · {reloj} s.",
    "turno.igualar_cuanto": "Para igualar: {fichas}",
    "turno.puedes_pasar": "Puedes pasar.",
    "turno.anuncio_igualar": "Te toca. Para igualar {fichas} fichas.",
    "turno.anuncio_pasar": "Te toca. Puedes pasar.",
    "turno.alerta_tuya": "¡Se acaba tu tiempo! Quedan {s} s.",
    "turno.alerta_otro": "A {nombre} se le acaba el tiempo: {s} s.",
    "bono.recoger": "Recoger bono diario (+{fichas})",
    "bono.recogido_hoy": "Bono de hoy recogido",
    "bono.disponible": "Disponible ahora. Fichas virtuales: sin valor, no se retiran ni se transfieren.",
    "bono.proximo": "Próximo bono: {cuando} (en {h} h {min} min).",
    "bono.recibido": "Bono diario recibido: +{fichas} fichas virtuales.",
    "bono.ya_recogido": "Ya recogiste el bono de hoy. El próximo, a partir de {cuando}.",
    "fichas.insignia": "Fichas virtuales · sin valor monetario",
    "rueda.titulo": "Rueda de premios",
    "rueda.aviso": "Cada 4 horas puedes girar la rueda y ganar de 100 a 1.000.000 de fichas virtuales. Son fichas sin valor monetario: no se pueden retirar, canjear por dinero ni por premios, ni transferir a otras personas. El premio lo sortea el servidor antes del giro; la animación solo lo muestra.",
    "rueda.girar": "Girar la rueda",
    "rueda.girando": "Girando…",
    "rueda.disponible": "¡Ya puedes girar!",
    "rueda.proxima": "Próxima tirada: {cuando} (en {h} h {min} min).",
    "rueda.premio": "Has ganado {fichas} fichas virtuales.",
    "rueda.probabilidades": "Rueda de premios: premios y probabilidades",
    "rueda.nota_casillas": "En la rueda todas las casillas se dibujan del mismo tamaño, pero no son igual de probables: la probabilidad real de cada premio es la de esta tabla. Inicia sesión para verla.",
    "rueda.como_funciona": "Cómo funciona la rueda",
    "rueda.enhorabuena": "¡Enhorabuena!",
    "rueda.gran_premio": "¡Gran premio!",
    "rueda.premio_enorme": "¡Premio enorme!",
    "rueda.el_millon": "¡EL MILLÓN!",
    "rueda.has_ganado": "Has ganado",
    "rueda.fichas_virtuales": "fichas virtuales",
    "rueda.col_premio": "Fichas",
    "rueda.col_prob": "Probabilidad",
    "allin.rotulo": "ALL IN",
    "allin.anuncio": "¡All-in! {nombre} apuesta todas sus fichas ({fichas}).",
    "sonido.grupo": "Sonido",
    "sonido.silenciar": "Silenciar",
    "sonido.silenciado": "Silenciado",
    "sonido.volumen": "Volumen de los sonidos",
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
    "reacciones.titulo": "Reacciones de la mesa",
    "reacciones.enviar": "Enviar una reacción a la mesa",
    "reacciones.ocultar": "Ocultar reacciones",
    "reacciones.vacio": "Aún no hay reacciones.",
    "reacciones.nota": "Solo hay reacciones predefinidas y cada persona las ve en su idioma. Los bots no las reciben. Puedes bloquear o denunciar a cualquier persona desde sus reacciones.",
    "reacciones.enviada": "Reacción enviada: {texto}",
    "reacciones.bloquear": "Bloquear",
    "reacciones.denunciar": "Denunciar",
    "reacciones.bloquear_confirmar": "¿Bloquear a {nombre}? Dejarás de ver sus reacciones.",
    "reacciones.bloqueado": "Has bloqueado a {nombre}.",
    "reacciones.denunciar_aviso": "Vas a denunciar a {nombre}. La reacción queda adjunta a la denuncia.",
    "reaccion.desconocida": "(reacción)",
    "reaccion.good_hand": "¡Buena mano!",
    "reaccion.good_luck": "¡Suerte!",
    "reaccion.nice_move": "¡Buena jugada!",
    "reaccion.well_played": "¡Bien jugado!",
    "reaccion.one_more_hand": "¿Otra mano?",
    "reaccion.thanks": "¡Gracias!",
    "crupier.nombre": "Crupier",
    "crupier.propina": "Propina · {fichas}",
    "crupier.propina_titulo": "Dar {fichas} fichas virtuales de tu cartera al crupier",
    "crupier.gracias": "¡Gracias por la propina! ¡Buena suerte!",
    "crupier.sin_fichas": "Necesitas al menos {fichas} fichas en tu cartera para dar propina.",
    "mano.aria": "Tu mano: {texto}. Fuerza {n} de 9.",
    "mano.high_card": "Carta alta", "mano.pair": "Pareja", "mano.two_pair": "Doble pareja", "mano.trips": "Trío",
    "mano.straight": "Escalera", "mano.flush": "Color", "mano.full_house": "Full", "mano.quads": "Póker",
    "mano.straight_flush": "Escalera de color", "mano.royal_flush": "Escalera real",
    "mano.proyecto_flush": "Proyecto de color", "mano.proyecto_straight": "Proyecto de escalera",
    "mano.proyecto_gutshot": "Escalera interna", "mano.proyecto_flush_straight": "Proyecto de color y escalera",
  },
  en: {
    "idioma.nombre": "English", "idioma.etiqueta": "Language",
    "reaccion.good_hand": "Good hand!", "reaccion.good_luck": "Good luck!", "reaccion.nice_move": "Nice move!",
    "reaccion.well_played": "Well played!", "reaccion.one_more_hand": "One more hand?", "reaccion.thanks": "Thanks!",
    "crupier.nombre": "Dealer", "crupier.propina": "Tip · {fichas}",
    "crupier.propina_titulo": "Give the dealer {fichas} virtual chips from your wallet",
    "crupier.gracias": "Thanks for the tip! Good luck!",
    "crupier.sin_fichas": "You need at least {fichas} chips in your wallet to tip.",
    "mano.aria": "Your hand: {texto}. Strength {n} of 9.",
    "mano.high_card": "High Card", "mano.pair": "One Pair", "mano.two_pair": "Two Pair", "mano.trips": "Three of a Kind",
    "mano.straight": "Straight", "mano.flush": "Flush", "mano.full_house": "Full House", "mano.quads": "Four of a Kind",
    "mano.straight_flush": "Straight Flush", "mano.royal_flush": "Royal Flush",
    "mano.proyecto_flush": "Flush Draw", "mano.proyecto_straight": "Straight Draw",
    "mano.proyecto_gutshot": "Gutshot Draw", "mano.proyecto_flush_straight": "Flush + Straight Draw",
  },
  fr: {
    "idioma.nombre": "Français", "idioma.etiqueta": "Langue",
    "reaccion.good_hand": "Belle main !", "reaccion.good_luck": "Bonne chance !", "reaccion.nice_move": "Joli coup !",
    "reaccion.well_played": "Bien joué !", "reaccion.one_more_hand": "Encore une main ?", "reaccion.thanks": "Merci !",
  },
  de: {
    "idioma.nombre": "Deutsch", "idioma.etiqueta": "Sprache",
    "reaccion.good_hand": "Gute Hand!", "reaccion.good_luck": "Viel Glück!", "reaccion.nice_move": "Schöner Zug!",
    "reaccion.well_played": "Gut gespielt!", "reaccion.one_more_hand": "Noch eine Hand?", "reaccion.thanks": "Danke!",
  },
  it: {
    "idioma.nombre": "Italiano", "idioma.etiqueta": "Lingua",
    "reaccion.good_hand": "Bella mano!", "reaccion.good_luck": "Buona fortuna!", "reaccion.nice_move": "Bella mossa!",
    "reaccion.well_played": "Ben giocato!", "reaccion.one_more_hand": "Un'altra mano?", "reaccion.thanks": "Grazie!",
  },
  pt: {
    "idioma.nombre": "Português", "idioma.etiqueta": "Idioma",
    "reaccion.good_hand": "Boa mão!", "reaccion.good_luck": "Boa sorte!", "reaccion.nice_move": "Boa jogada!",
    "reaccion.well_played": "Bem jogado!", "reaccion.one_more_hand": "Mais uma mão?", "reaccion.thanks": "Obrigado!",
  },
};

// Idioma de esta persona: el que eligió (si existe), si no el primero de su navegador que tengamos, si no FUENTE.
// Siempre Object.hasOwn: un valor como "__proto__" o "constructor" no debe pasar por idioma o clave válidos.
const tiene = (obj, clave) => obj != null && Object.hasOwn(obj, clave);

function elegirIdioma(guardado, preferidos = []) {
  if (guardado && tiene(TEXTOS, guardado)) return guardado;
  for (const p of preferidos || []) {
    const base = String(p).toLowerCase().split("-")[0];
    if (tiene(TEXTOS, base)) return base;
  }
  return FUENTE;
}

let IDIOMA = elegirIdioma(
  typeof localStorage !== "undefined" ? localStorage.getItem("idioma") : null,
  typeof navigator !== "undefined" ? navigator.languages : []);

function cambiarIdioma(idioma) {
  IDIOMA = elegirIdioma(idioma);
  if (typeof localStorage !== "undefined") localStorage.setItem("idioma", IDIOMA);
  return IDIOMA;
}

// {texto, idioma}: el idioma es el del texto que se devuelve (para el atributo lang), que puede ser FUENTE.
function traducir(clave, idioma = IDIOMA) {
  if (tiene(TEXTOS, idioma) && tiene(TEXTOS[idioma], clave)) return {texto: TEXTOS[idioma][clave], idioma};
  return tiene(TEXTOS[FUENTE], clave) ? {texto: TEXTOS[FUENTE][clave], idioma: FUENTE} : null;
}

function tr(clave, vars = {}, idioma = IDIOMA) {
  const texto = traducir(clave, idioma)?.texto ?? clave;
  return texto.replace(/\{(\w+)\}/g, (_, k) => vars[k] ?? "");
}

// Textos fijos de index.html: <span data-i18n="clave">texto de reserva</span>
function aplicarTextos(raiz) {
  raiz.querySelectorAll("[data-i18n]").forEach(el => { el.textContent = tr(el.dataset.i18n); });
  raiz.querySelectorAll("[data-i18n-aria]").forEach(el => el.setAttribute("aria-label", tr(el.dataset.i18nAria)));
}

if (typeof module !== "undefined") {
  module.exports = {FUENTE, TEXTOS, elegirIdioma, cambiarIdioma, traducir, tr, idioma: () => IDIOMA};
}
