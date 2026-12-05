// Textos de la sala por idioma. Toda frase nueva que vea una persona va aquí, nunca escrita en el código.
// FUENTE es el idioma de origen: si una clave falta en el idioma elegido, se usa la de FUENTE.
// shortcut: la interfaz solo está escrita en español (las reacciones, en seis idiomas) y aún quedan textos
// antiguos en index.html y sala.js; se irán moviendo aquí.
const FUENTE = "es";
const TEXTOS = {
  es: {
    "idioma.nombre": "Español",
    "idioma.etiqueta": "Idioma",
    "turno.estado": "Te toca · {tiempo} s.",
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
    "reacciones.abrir": "Mostrar u ocultar las reacciones",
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
    "reaccion.celebrate": "¡A celebrar!",
    "reaccion.cool": "¡Qué estilo!",
    "reaccion.surprised": "¡No me lo esperaba!",
    "reaccion.nervous": "¡Qué nervios!",
    "reaccion.thinking": "Déjame pensar…",
    "reaccion.facepalm": "¡Ay, qué despiste!",
    "reaccion.strong_hand": "¡Mano fuerte!",
    "reaccion.unlucky": "¡Qué mala suerte!",
    "reaccion.winner": "¡Corona para el ganador!",
    "reaccion.nice_bluff": "¡Buen farol!",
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
    "eventos.titulo": "Eventos de la mano", "eventos.vacio": "Aún no ha pasado nada en esta mano",
    "perfil.boton": "Perfil", "perfil.titulo": "Tu perfil", "perfil.volver": "← Volver",
    "perfil.nombre": "Nombre visible", "perfil.guardar": "Guardar", "perfil.guardado": "Guardado",
    "perfil.elige_avatar": "Elige tu avatar", "perfil.avatar_tienda": "El de la tienda", "perfil.avatares_aria": "Avatares",
    "perfil.estadisticas": "Estadísticas", "perfil.nivel": "Nivel {n}",
    "perfil.progreso": "{won} de {next} fichas ganadas para el nivel {sig}",
    "perfil.nivel_nota": "El nivel sube con las fichas que ganas en manos cash. Perder o gastar fichas no lo baja.",
    "perfil.mesas": "Mesas jugadas", "perfil.mejores": "Mejores jugadas ganadas", "perfil.perdidas": "Manos perdidas",
    "perfil.perdidas_de": "{n} de {total} manos", "perfil.registro": "Fecha de registro", "perfil.mayor": "Mayor bote ganado en una mano",
    "perfil.sin_datos": "Aún sin datos", "perfil.desde_ahora": "Se apunta desde ahora: aparecerá al ganar una mano enseñando cartas.",
    "nivel.corto": "Nv {n}", "nivel.bot": "Nv —", "nivel.bot_titulo": "Los bots no suben de nivel", "nivel.titulo": "Nivel {n}",
    "avatar.rey": "Rey", "avatar.reina": "Reina", "avatar.caballero": "Caballero", "avatar.mago": "Mago", "avatar.bufon": "Bufón",
    "avatar.mercader": "Mercader", "avatar.tabernero": "Tabernero", "avatar.verdugo": "Verdugo", "avatar.dragon": "Dragón",
    "intro.cargando": "Cargando Reyes Poker",
    "intro.edad": "Solo +{edad}", "intro.bots": "Los rivales pueden incluir bots",
    "intro.acepta": "Al continuar, aceptas los", "intro.terminos": "Términos y condiciones",
    "terminos.titulo": "Términos y condiciones", "terminos.cerrar": "Cerrar",
    "terminos.t1": "Qué es Reyes Poker",
    "terminos.p1": "Reyes Poker es un juego social de póker para entretenerse. Se juega con fichas virtuales y no se apuesta dinero real.",
    "terminos.t2": "Edad",
    "terminos.p2": "Solo pueden jugar mayores de {edad} años, o de la edad mínima que fije la ley de tu país si es mayor. Al entrar confirmas que la cumples.",
    "terminos.t3": "Fichas virtuales",
    "terminos.p3": "Las fichas y los cosméticos no tienen valor real: no se pueden canjear por dinero ni por premios, no se pueden retirar y no se pueden transferir a otras personas. Solo sirven dentro del juego.",
    "terminos.t4": "Bots",
    "terminos.p4": "Muchos rivales son bots: programas de inteligencia artificial. Siempre llevan la marca «bot» debajo de su nombre y nunca se presentan como personas. En una mesa también pueden coincidir otras personas.",
    "terminos.t5": "Conducta",
    "terminos.p5": "Una persona, una cuenta. No uses programas que jueguen por ti, no te pongas de acuerdo para pasar fichas a otra cuenta y no uses las reacciones para molestar. Podemos silenciar o suspender las cuentas que no cumplan estas normas.",
    "terminos.t6": "El servicio",
    "terminos.p6": "El juego se ofrece tal cual y puede cambiar, interrumpirse o reiniciar saldos. Una cuenta de invitado se pierde si borras los datos del navegador; crea una cuenta para conservar tus fichas.",
    "terminos.t7": "Dónde vives",
    "terminos.p7": "Estos términos no garantizan que el juego esté permitido donde vives: compruébalo tú. Nada de lo que dicen limita los derechos que te reconozca la ley de tu país.",
    "terminos.t8": "Cambios",
    "terminos.p8": "Podemos actualizar estos términos. La versión vigente es siempre la que ves aquí.",
  },
  en: {
    "idioma.nombre": "English", "idioma.etiqueta": "Language",
    "reaccion.good_hand": "Good hand!", "reaccion.good_luck": "Good luck!", "reaccion.nice_move": "Nice move!",
    "reaccion.well_played": "Well played!", "reaccion.one_more_hand": "One more hand?", "reaccion.thanks": "Thanks!",
    "reaccion.celebrate": "Let's celebrate!", "reaccion.cool": "Cool!", "reaccion.surprised": "Didn't see that coming!", "reaccion.nervous": "So nervous!", "reaccion.thinking": "Let me think…",
    "reaccion.facepalm": "Oops, my bad!", "reaccion.strong_hand": "Strong hand!", "reaccion.unlucky": "Unlucky!", "reaccion.winner": "Crown the winner!", "reaccion.nice_bluff": "Nice bluff!",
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
    "eventos.titulo": "Hand events", "eventos.vacio": "Nothing has happened in this hand yet",
    "perfil.boton": "Profile", "perfil.titulo": "Your profile", "perfil.volver": "← Back",
    "perfil.nombre": "Display name", "perfil.guardar": "Save", "perfil.guardado": "Saved",
    "perfil.elige_avatar": "Choose your avatar", "perfil.avatar_tienda": "From the store", "perfil.avatares_aria": "Avatars",
    "perfil.estadisticas": "Statistics", "perfil.nivel": "Level {n}",
    "perfil.progreso": "{won} of {next} chips won for level {sig}",
    "perfil.nivel_nota": "Your level grows with the chips you win in cash hands. Losing or spending chips never lowers it.",
    "perfil.mesas": "Tables played", "perfil.mejores": "Best hands won", "perfil.perdidas": "Hands lost",
    "perfil.perdidas_de": "{n} of {total} hands", "perfil.registro": "Registration date", "perfil.mayor": "Biggest win in a single hand",
    "perfil.sin_datos": "No data yet", "perfil.desde_ahora": "Tracked from now on: shows up when you win a hand at showdown.",
    "nivel.corto": "Lv {n}", "nivel.bot": "Lv —", "nivel.bot_titulo": "Bots don't level up", "nivel.titulo": "Level {n}",
    "avatar.rey": "King", "avatar.reina": "Queen", "avatar.caballero": "Knight", "avatar.mago": "Wizard", "avatar.bufon": "Jester",
    "avatar.mercader": "Merchant", "avatar.tabernero": "Innkeeper", "avatar.verdugo": "Executioner", "avatar.dragon": "Dragon",
    "intro.cargando": "Loading Reyes Poker",
    "intro.edad": "{edad}+ only", "intro.bots": "Opponents may include bots",
    "intro.acepta": "By continuing, you agree to the", "intro.terminos": "Terms and Conditions",
    "terminos.titulo": "Terms and Conditions", "terminos.cerrar": "Close",
    "terminos.t1": "What Reyes Poker is",
    "terminos.p1": "Reyes Poker is a social poker game for entertainment. It is played with virtual chips and no real money is wagered.",
    "terminos.t2": "Age",
    "terminos.p2": "You must be {edad} or older, or the minimum age set by the law where you live if that is higher. By entering you confirm that you are.",
    "terminos.t3": "Virtual chips",
    "terminos.p3": "Chips and cosmetics have no real value: they cannot be exchanged for money or prizes, withdrawn, or transferred to other people. They only work inside the game.",
    "terminos.t4": "Bots",
    "terminos.p4": "Many opponents are bots: artificial intelligence programs. They are always marked «bot» under their name and never pose as people. Other people may also sit at a table.",
    "terminos.t5": "Conduct",
    "terminos.p5": "One person, one account. Do not use programs that play for you, do not team up to pass chips to another account, and do not use reactions to harass. We may mute or suspend accounts that break these rules.",
    "terminos.t6": "The service",
    "terminos.p6": "The game is provided as is and may change, be interrupted, or reset balances. A guest account is lost if you clear your browser data; create an account to keep your chips.",
    "terminos.t7": "Where you live",
    "terminos.p7": "These terms do not guarantee that the game is allowed where you live: please check. Nothing in them limits the rights the law of your country gives you.",
    "terminos.t8": "Changes",
    "terminos.p8": "We may update these terms. The current version is always the one shown here.",
  },
  fr: {
    "idioma.nombre": "Français", "idioma.etiqueta": "Langue",
    "reaccion.good_hand": "Belle main !", "reaccion.good_luck": "Bonne chance !", "reaccion.nice_move": "Joli coup !",
    "reaccion.well_played": "Bien joué !", "reaccion.one_more_hand": "Encore une main ?", "reaccion.thanks": "Merci !",
    "reaccion.celebrate": "On fête ça !", "reaccion.cool": "La classe !", "reaccion.surprised": "Je ne m'y attendais pas !", "reaccion.nervous": "Quel suspense !", "reaccion.thinking": "Laisse-moi réfléchir…",
    "reaccion.facepalm": "Oups, quelle bourde !", "reaccion.strong_hand": "Main solide !", "reaccion.unlucky": "Pas de chance !", "reaccion.winner": "Couronne au gagnant !", "reaccion.nice_bluff": "Beau bluff !",
  },
  de: {
    "idioma.nombre": "Deutsch", "idioma.etiqueta": "Sprache",
    "reaccion.good_hand": "Gute Hand!", "reaccion.good_luck": "Viel Glück!", "reaccion.nice_move": "Schöner Zug!",
    "reaccion.well_played": "Gut gespielt!", "reaccion.one_more_hand": "Noch eine Hand?", "reaccion.thanks": "Danke!",
    "reaccion.celebrate": "Zum Feiern!", "reaccion.cool": "Cool!", "reaccion.surprised": "Hätte ich nicht gedacht!", "reaccion.nervous": "So nervös!", "reaccion.thinking": "Lass mich überlegen…",
    "reaccion.facepalm": "Ups, mein Fehler!", "reaccion.strong_hand": "Starke Hand!", "reaccion.unlucky": "Pech gehabt!", "reaccion.winner": "Krone für den Sieger!", "reaccion.nice_bluff": "Schöner Bluff!",
  },
  it: {
    "idioma.nombre": "Italiano", "idioma.etiqueta": "Lingua",
    "reaccion.good_hand": "Bella mano!", "reaccion.good_luck": "Buona fortuna!", "reaccion.nice_move": "Bella mossa!",
    "reaccion.well_played": "Ben giocato!", "reaccion.one_more_hand": "Un'altra mano?", "reaccion.thanks": "Grazie!",
    "reaccion.celebrate": "Si festeggia!", "reaccion.cool": "Che stile!", "reaccion.surprised": "Non me l'aspettavo!", "reaccion.nervous": "Che ansia!", "reaccion.thinking": "Fammi pensare…",
    "reaccion.facepalm": "Ops, che svista!", "reaccion.strong_hand": "Mano forte!", "reaccion.unlucky": "Che sfortuna!", "reaccion.winner": "Corona al vincitore!", "reaccion.nice_bluff": "Bel bluff!",
  },
  pt: {
    "idioma.nombre": "Português", "idioma.etiqueta": "Idioma",
    "reaccion.good_hand": "Boa mão!", "reaccion.good_luck": "Boa sorte!", "reaccion.nice_move": "Boa jogada!",
    "reaccion.well_played": "Bem jogado!", "reaccion.one_more_hand": "Mais uma mão?", "reaccion.thanks": "Obrigado!",
    "reaccion.celebrate": "Vamos comemorar!", "reaccion.cool": "Que estilo!", "reaccion.surprised": "Não esperava essa!", "reaccion.nervous": "Que nervoso!", "reaccion.thinking": "Deixa-me pensar…",
    "reaccion.facepalm": "Ops, que descuido!", "reaccion.strong_hand": "Mão forte!", "reaccion.unlucky": "Que azar!", "reaccion.winner": "Coroa para o vencedor!", "reaccion.nice_bluff": "Belo blefe!",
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
