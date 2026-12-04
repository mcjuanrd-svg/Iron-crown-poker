// Bono diario: textos de estado a partir de lo que dice el servidor. Sin DOM, para probarlo con node (tests/ui).
// El servidor decide si se puede recoger y cuándo; aquí solo se muestra. Usa tr() de i18n.js.

// Tiempo que falta según el reloj del servidor (server_now), no el del navegador, que puede ir mal.
function faltaBono(f) {
  const ms = Math.max(0, Date.parse(f.daily_next_at) - Date.parse(f.server_now));
  const min = Math.ceil(ms / 60000);
  return {h: Math.floor(min / 60), min: min % 60};
}

function estadoBono(f, fmt, local = d => d.toLocaleString()) {
  if (f.daily_available) return {boton: tr("bono.recoger", {fichas: fmt(f.daily_amount)}), texto: tr("bono.disponible"), activo: true};
  const {h, min} = faltaBono(f);
  return {boton: tr("bono.recogido_hoy"), activo: false,
          texto: tr("bono.proximo", {cuando: local(new Date(f.daily_next_at)), h, min})};
}

function resultadoBono(r, fmt, local = d => d.toLocaleString()) {
  return r.credited ? tr("bono.recibido", {fichas: fmt(r.amount)})
    : tr("bono.ya_recogido", {cuando: local(new Date(r.daily_next_at))});
}

if (typeof module !== "undefined") module.exports = {faltaBono, estadoBono, resultadoBono};
