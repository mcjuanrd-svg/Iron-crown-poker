// Anuncio de quien gana la mano: «Nombre» en acero (como IRON del logo) y «WINS» en oro (como CROWN), en el centro de
// la mesa, y un halo celeste en su avatar. Sin DOM, para probarlo con node (tests/ui). El ganador lo dice el servidor
// (t.result.winners: quien cobra algún bote); aquí no se calcula nada. Dura hasta que empieza la mano siguiente.

const FIN_MANO_GANADOR = ["between", "finished", "closed"];

// null si no hay nada que anunciar; si no, {clave, asientos, nombres}. La clave (mesa:mano:asientos) evita repetir
// la entrada cuando el servidor manda varios estados con el mismo resultado o al reconectar.
function anuncioGanador(t) {
  if (!t || !t.result || !FIN_MANO_GANADOR.includes(t.status)) return null;
  const asientos = [...new Set((t.result.winners || []).filter(w => w.amount > 0).map(w => w.seat))]
    .filter(i => t.players[i] && !t.players[i].empty);
  if (!asientos.length) return null;
  return {clave: `${t.table_id}:${t.hand_number}:${asientos.join(",")}`, asientos, nombres: asientos.map(i => t.players[i].name)};
}

// tr: traducción; esc: escapar HTML (los nombres los escribe cada persona)
function anuncioGanadorHTML(a, tr, esc) {
  const wins = esc(tr("ganador.wins"));
  return `<div class="ganador-velo"></div>
    <span class="ganador-nombre">${a.nombres.map(esc).join(" &amp; ")}</span>
    <span class="ganador-wins" data-texto="${wins}">${wins}</span>`;
}

// Halo celeste: rayos que giran despacio, aro de luz y chispas que suben (las posiciones, fijas: igual en cada cliente).
function haloGanadorHTML() {
  const chispas = Array.from({length: 10}, (_, i) => {
    const a = i * 36 + (i % 2 ? 14 : 0), r = i % 3 === 0 ? 46 : 38;
    return `<i class="chispa-celeste" style="--a:${a}deg;--r:${r}%;--d:${((i * 0.37) % 2.4).toFixed(2)}s"></i>`;
  }).join("");
  return `<span class="halo-rayos"></span><span class="halo-aro"></span>${chispas}`;
}

if (typeof module !== "undefined") module.exports = {anuncioGanador, anuncioGanadorHTML, haloGanadorHTML};
