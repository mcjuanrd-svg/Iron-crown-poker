/* Gráficos SVG sin dependencias: línea con crosshair y barras divergentes con tooltip. */
const SVGNS = "http://www.w3.org/2000/svg";

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
}

function svgEl(tag, attrs = {}, parent) {
  const el = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  if (parent) parent.appendChild(el);
  return el;
}

const tip = {
  show(evt, html) {
    const t = document.getElementById("tooltip");
    t.innerHTML = html;
    t.hidden = false;
    const pad = 14, w = t.offsetWidth, h = t.offsetHeight;
    let x = evt.clientX + pad, y = evt.clientY + pad;
    if (x + w > innerWidth - 8) x = evt.clientX - w - pad;
    if (y + h > innerHeight - 8) y = evt.clientY - h - pad;
    t.style.left = x + "px";
    t.style.top = y + "px";
  },
  hide() { document.getElementById("tooltip").hidden = true; },
};

function niceTicks(min, max, count = 5) {
  if (min === max) { min -= 1; max += 1; }
  const raw = (max - min) / count;
  const mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 2.5, 5, 10].map(m => m * mag).find(s => s >= raw);
  const lo = Math.floor(min / step) * step, hi = Math.ceil(max / step) * step;
  const ticks = [];
  for (let v = lo; v <= hi + step / 2; v += step) ticks.push(+v.toFixed(10));
  return ticks;
}

function fmtNum(v, digits = 1) {
  return (v > 0 ? "+" : "") + v.toLocaleString("es", {maximumFractionDigits: digits, minimumFractionDigits: digits});
}

function dataTable(head, rows) {
  return `<details><summary>Ver tabla</summary><div class="table-wrap"><table class="table"><thead><tr>${
    head.map(h => `<th>${esc(h)}</th>`).join("")}</tr></thead><tbody>${
    rows.map(r => `<tr>${r.map(c => `<td>${esc(c)}</td>`).join("")}</tr>`).join("")}</tbody></table></div></details>`;
}

/** series: [{name, color, points: [{x, y}]}] con los mismos x en todas. */
function lineChart(el, {series, xLabel = "", yFormat = v => fmtNum(v), height = 240}) {
  el.classList.add("chart");
  const all = series.flatMap(s => s.points);
  if (!all.length) { el.innerHTML = `<div class="empty">Todavía no hay datos.</div>`; return; }
  const W = Math.max(320, el.clientWidth || 640), H = height;
  const m = {l: 54, r: 96, t: 10, b: 30};
  const xs = all.map(p => p.x), ys = all.map(p => p.y);
  const xMin = Math.min(...xs), xMax = Math.max(...xs);
  const ticks = niceTicks(Math.min(0, ...ys), Math.max(0, ...ys));
  const yMin = ticks[0], yMax = ticks[ticks.length - 1];
  const X = x => m.l + (xMax === xMin ? 0.5 : (x - xMin) / (xMax - xMin)) * (W - m.l - m.r);
  const Y = y => m.t + (1 - (y - yMin) / (yMax - yMin)) * (H - m.t - m.b);

  el.innerHTML = `<div class="legend">${series.map(s => `<span><i style="background:${s.color}"></i>${esc(s.name)}</span>`).join("")}</div>`;
  const svg = svgEl("svg", {viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": series.map(s => s.name).join(" y ")}, el);
  const axis = svgEl("g", {class: "axis"}, svg);
  for (const t of ticks) {
    svgEl("line", {x1: m.l, x2: W - m.r, y1: Y(t), y2: Y(t), class: t === 0 ? "zero" : "gridline"}, axis);
    svgEl("text", {x: m.l - 8, y: Y(t) + 4, "text-anchor": "end"}, axis).textContent = yFormat(t);
  }
  for (const x of [xMin, Math.round((xMin + xMax) / 2), xMax]) {
    svgEl("text", {x: X(x), y: H - 8, "text-anchor": "middle"}, axis).textContent =
      (x === xMax && xLabel ? `${xLabel} ` : "") + x.toLocaleString("es");
  }

  // líneas + etiquetas directas al final (separadas si chocan)
  const ends = [];
  for (const s of series) {
    const d = s.points.map((p, i) => `${i ? "L" : "M"}${X(p.x).toFixed(1)},${Y(p.y).toFixed(1)}`).join("");
    svgEl("path", {d, fill: "none", stroke: s.color, "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round"}, svg);
    const last = s.points[s.points.length - 1];
    ends.push({s, y: Y(last.y), v: last.y});
  }
  ends.sort((a, b) => a.y - b.y);
  for (let i = 1; i < ends.length; i++) if (ends[i].y - ends[i - 1].y < 15) ends[i].y = ends[i - 1].y + 15;
  for (const e of ends) {
    const t = svgEl("text", {x: W - m.r + 8, y: e.y + 4, class: "series-label"}, svg);
    t.textContent = `${e.s.name.split(" ")[0]} ${yFormat(e.v)}`;
  }

  // crosshair
  const cross = svgEl("line", {y1: m.t, y2: H - m.b, stroke: "var(--text-muted)", "stroke-width": 1, visibility: "hidden"}, svg);
  const dots = series.map(s => svgEl("circle", {r: 4, fill: s.color, stroke: "var(--surface-1)", "stroke-width": 2, visibility: "hidden"}, svg));
  const hit = svgEl("rect", {x: m.l, y: m.t, width: W - m.l - m.r, height: H - m.t - m.b, fill: "transparent"}, svg);
  const base = series[0].points;
  hit.addEventListener("mousemove", evt => {
    const box = svg.getBoundingClientRect();
    const px = (evt.clientX - box.left) * (W / box.width);
    let i = 0, best = Infinity;
    base.forEach((p, k) => { const d = Math.abs(X(p.x) - px); if (d < best) { best = d; i = k; } });
    const x = X(base[i].x);
    cross.setAttribute("x1", x); cross.setAttribute("x2", x); cross.setAttribute("visibility", "visible");
    series.forEach((s, k) => {
      const p = s.points[i];
      dots[k].setAttribute("cx", X(p.x)); dots[k].setAttribute("cy", Y(p.y)); dots[k].setAttribute("visibility", "visible");
    });
    tip.show(evt, `<b>${esc(xLabel)} ${base[i].x.toLocaleString("es")}</b><br>` +
      series.map(s => `<span style="color:${s.color}">●</span> ${esc(s.name)}: <b>${yFormat(s.points[i].y)}</b>`).join("<br>"));
  });
  hit.addEventListener("mouseleave", () => {
    tip.hide();
    cross.setAttribute("visibility", "hidden");
    dots.forEach(d => d.setAttribute("visibility", "hidden"));
  });
  el.insertAdjacentHTML("beforeend", dataTable([xLabel, ...series.map(s => s.name)],
    base.map((p, i) => [p.x, ...series.map(s => yFormat(s.points[i].y))])));
}

/** items: [{label, value, note}]. Barras horizontales desde cero: azul ganancia, rojo pérdida. */
function barChart(el, items, {format = v => fmtNum(v), unit = ""} = {}) {
  el.classList.add("chart");
  if (!items.length) { el.innerHTML = `<div class="empty">Todavía no hay datos.</div>`; return; }
  const W = Math.max(320, el.clientWidth || 520), row = 28, barH = 18, labelW = 150, valueW = 70;
  const H = items.length * row + 8;
  const vals = items.map(i => i.value);
  const lo = Math.min(0, ...vals), hi = Math.max(0, ...vals);
  const span = (hi - lo) || 1;
  const a = labelW + 4, b = W - valueW;  // a la derecha queda sitio para las etiquetas de valor
  const X = v => a + (v - lo) / span * (b - a);
  el.innerHTML = "";
  const svg = svgEl("svg", {viewBox: `0 0 ${W} ${H}`, role: "img"}, el);
  const x0 = X(0);
  items.forEach((it, i) => {
    const y = 4 + i * row + (row - barH) / 2;
    svgEl("text", {x: labelW - 10, y: y + barH / 2 + 4, "text-anchor": "end", class: "lbl"}, svg).textContent = it.label;
    const x1 = X(it.value), r = Math.min(4, Math.abs(x1 - x0));
    const pos = it.value >= 0, left = Math.min(x0, x1), w = Math.abs(x1 - x0);
    // extremo de datos redondeado; el lado de la línea base queda recto
    const d = pos
      ? `M${left},${y} H${left + w - r} Q${left + w},${y} ${left + w},${y + r} V${y + barH - r} Q${left + w},${y + barH} ${left + w - r},${y + barH} H${left} Z`
      : `M${left + w},${y} H${left + r} Q${left},${y} ${left},${y + r} V${y + barH - r} Q${left},${y + barH} ${left + r},${y + barH} H${left + w} Z`;
    const bar = svgEl("path", {d, fill: pos ? "var(--pos)" : "var(--neg)"}, svg);
    // el valor va siempre a la derecha (del extremo si es positivo, de la línea base si es negativo)
    const t = svgEl("text", {x: (pos ? x1 : x0) + 6, y: y + barH / 2 + 4, "text-anchor": "start", class: "lbl"}, svg);
    t.textContent = format(it.value) + unit;
    const hit = svgEl("rect", {x: 0, y: y - 4, width: W, height: barH + 8, fill: "transparent"}, svg);
    const html = `<b>${esc(it.label)}</b><br>${format(it.value)}${esc(unit)}${it.note ? "<br>" + esc(it.note) : ""}`;
    hit.addEventListener("mousemove", evt => { bar.setAttribute("opacity", ".8"); tip.show(evt, html); });
    hit.addEventListener("mouseleave", () => { bar.removeAttribute("opacity"); tip.hide(); });
  });
  svgEl("line", {x1: x0, x2: x0, y1: 0, y2: H, class: "zero"}, svg);
  el.insertAdjacentHTML("beforeend", dataTable(["", "Valor", ""], items.map(i => [i.label, format(i.value) + unit, i.note || ""])));
}
