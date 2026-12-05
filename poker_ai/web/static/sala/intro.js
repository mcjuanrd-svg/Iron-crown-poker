// Intro de arranque: el vídeo de la marca (sin sonido) se ve mientras la sala carga de verdad.
// La barra solo avanza cuando termina una tarea real (sesión y primera vista, fuentes, imágenes de la mesa).

// Edad del aviso y de los términos. Cambiarla aquí para una región con otra edad mínima,
// junto con la comprobación del servidor al entrar (online/app.py, «18 años o más»).
const EDAD_MINIMA = 18;
// La intro se queda al menos esto aunque la sala cargue antes (la barra sigue contando solo la carga real).
const INTRO_MIN_MS = 4000;

function progresoIntro(hechas, total) {
  return total ? Math.round(hechas / total * 100) : 100;
}

// Espera todas las tareas (las que fallan también cuentan: la sala enseña sus propios errores)
// y avisa con (hechas, total) cada vez que una termina.
function seguirCarga(tareas, alAvanzar) {
  let hechas = 0;
  return Promise.allSettled(tareas.map(t => Promise.resolve(t).finally(() => alAvanzar(++hechas, tareas.length))));
}

if (typeof module !== "undefined") module.exports = {EDAD_MINIMA, INTRO_MIN_MS, progresoIntro, seguirCarga};
