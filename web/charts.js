// Hand-drawn SVG charts: one axis, thin marks, hover tooltips, and a table view.
import { h } from "./ui.js";
import { winPercent, evalText } from "./board.js";

const NS = "http://www.w3.org/2000/svg";

function s(tag, attrs, parent) {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  parent?.append(el);
  return el;
}

function niceTicks(min, max, count = 4) {
  const span = max - min || 1;
  const raw = span / count;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((v) => v >= raw);
  const lo = Math.floor(min / step) * step;
  const ticks = [];
  for (let v = lo; v < max + step * 0.999; v += step) ticks.push(Math.round(v * 100) / 100);
  return ticks;
}

function table(labels, series) {
  return h("details", h("summary", "Show as table"),
    h("div.scroll-x", h("table",
      h("thead", h("tr", h("th", ""), series.map((x) => h("th", x.name)))),
      h("tbody", labels.map((label, i) => h("tr", h("td", label), series.map((x) => h("td.num", x.values[i] ?? "—"))))))));
}

function legend(series) {
  if (series.length < 2) return null;
  return h("div.legend", series.map((x) => h("span", h("i", { style: `background:${x.color}` }), x.name)));
}

// Redraws whenever the container changes width, so text never scales.
function responsive(host, draw) {
  let width = 0;
  const observer = new ResizeObserver(() => {
    const w = Math.round(host.clientWidth);
    if (w && Math.abs(w - width) > 2) { width = w; draw(w); }
  });
  observer.observe(host);
}

// series: [{name, color, values: [number|null]}]
export function lineChart({ labels, series, height = 180, min, max, suffix = "", onPick, label = "Line chart" }) {
  const host = h("div.chart");
  const tip = h("div.tooltip", { hidden: true });
  const wrap = h("div", legend(series), host, table(labels, series));
  const all = series.flatMap((x) => x.values).filter((v) => v !== null && v !== undefined);
  if (!all.length) return h("p.muted", "Not enough data yet.");
  responsive(host, (width) => {
    const pad = { l: 40, r: 14, t: 10, b: 22 };
    const ticks = niceTicks(min ?? Math.min(...all), max ?? Math.max(...all));
    const lo = min ?? ticks[0], hi = max ?? ticks[ticks.length - 1];
    const x = (i) => pad.l + (labels.length === 1 ? 0.5 : i / (labels.length - 1)) * (width - pad.l - pad.r);
    const y = (v) => pad.t + (1 - (v - lo) / (hi - lo || 1)) * (height - pad.t - pad.b);
    const svg = s("svg", { width, height, role: "img", "aria-label": label }, null);
    for (const t of ticks.filter((t) => t >= lo && t <= hi)) {
      s("line", { x1: pad.l, x2: width - pad.r, y1: y(t), y2: y(t), class: t === lo ? "base" : "grid-line" }, svg);
      s("text", { x: pad.l - 7, y: y(t) + 4, "text-anchor": "end" }, svg).textContent = t;
    }
    const every = Math.max(1, Math.ceil(labels.length / Math.max(2, Math.floor(width / 75))));
    let shown; // many games on one day would print the same date over and over
    labels.forEach((l, i) => {
      if (i % every === 0 && l !== shown) { s("text", { x: x(i), y: height - 6, "text-anchor": i === 0 ? "start" : "middle" }, svg).textContent = l; shown = l; }
    });
    const cross = s("line", { y1: pad.t, y2: height - pad.b, class: "base", visibility: "hidden" }, svg);
    for (const line of series) {
      let d = "", pen = false;
      line.values.forEach((v, i) => {
        if (v === null || v === undefined) return;
        d += `${pen ? "L" : "M"}${x(i)},${y(v)}`;
        pen = true;
      });
      s("path", { d, fill: "none", stroke: line.color, "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }, svg);
      line.values.forEach((v, i) => {
        if (v === null || v === undefined) return;
        if (labels.length <= 24 || i === line.values.length - 1) s("circle", { cx: x(i), cy: y(v), r: 4, fill: line.color, stroke: "var(--surface)", "stroke-width": 2 }, svg);
      });
    }
    const nearest = (e) => {
      const px = e.clientX - svg.getBoundingClientRect().left;
      return Math.max(0, Math.min(labels.length - 1, Math.round(((px - pad.l) / (width - pad.l - pad.r)) * (labels.length - 1))));
    };
    svg.addEventListener("pointermove", (e) => {
      const i = nearest(e);
      cross.setAttribute("x1", x(i));
      cross.setAttribute("x2", x(i));
      cross.setAttribute("visibility", "visible");
      const parts = series.filter((q) => q.values[i] !== null && q.values[i] !== undefined)
        .map((q) => `${series.length > 1 ? q.name + " " : ""}${q.values[i]}${suffix}`);
      tip.textContent = `${labels[i]}: ${parts.join(" · ") || "no data"}`;
      tip.hidden = false;
      tip.style.left = `${Math.max(70, Math.min(width - 70, x(i)))}px`;
      tip.style.top = "14px";
    });
    svg.addEventListener("pointerleave", () => { tip.hidden = true; cross.setAttribute("visibility", "hidden"); });
    if (onPick) { svg.style.cursor = "pointer"; svg.addEventListener("click", (e) => onPick(nearest(e))); }
    host.replaceChildren(svg, tip);
  });
  return wrap;
}

// Grouped horizontal comparison, e.g. you against your opponents.
export function compareBars({ rows, series, suffix = "" }) {
  const max = Math.max(1e-9, ...rows.flatMap((r) => r.values.filter((v) => v !== null)));
  return h("div",
    legend(series.map((x) => ({ ...x }))),
    h("div.stack", { style: "gap:12px" }, rows.map((row) => h("div",
      h("div.small", row.label),
      series.map((ser, i) => {
        const v = row.values[i];
        return h("div.row", { style: "gap:8px;flex-wrap:nowrap;margin-top:2px", title: `${ser.name}: ${v ?? "no data"}${v === null ? "" : suffix}` },
          h("div", { style: "flex:1;min-width:0" },
            h("div", { style: `height:10px;border-radius:0 4px 4px 0;width:${v === null ? 0 : Math.max(1, (v / max) * 100)}%;background:${ser.color}` })),
          h("span.num.small", { style: "width:52px;text-align:right" }, v === null ? "—" : v + suffix));
      })))));
}

// White's winning chances through a game; click to jump to a move.
export function evalGraph(moves, onPick) {
  const host = h("div.chart.evalgraph");
  const tip = h("div.tooltip", { hidden: true });
  let current = -1, marker = null, xAt = null;
  const values = [50, ...moves.map((m) => winPercent(m.eval))];
  const height = 84;
  responsive(host, (width) => {
    const x = (i) => (i / Math.max(1, values.length - 1)) * width;
    const y = (v) => height - (v / 100) * height;
    xAt = x;
    const svg = s("svg", { width, height, role: "img", "aria-label": "Evaluation graph" }, null);
    const path = values.map((v, i) => `L${x(i)},${y(v)}`).join("");
    s("path", { d: `M0,${height}${path}L${width},${height}Z`, fill: "#f1f1ee" }, svg);
    s("line", { x1: 0, x2: width, y1: height / 2, y2: height / 2, stroke: "#8a8a84", "stroke-width": 1 }, svg);
    marker = s("line", { y1: 0, y2: height, stroke: "#257de0", "stroke-width": 2 }, svg);
    moves.forEach((m, i) => {
      if (["blunder", "mistake", "miss", "brilliant"].includes(m.grade)) {
        s("circle", { cx: x(i + 1), cy: y(values[i + 1]), r: 4, stroke: "#fff", "stroke-width": 1.5,
          fill: m.grade === "brilliant" ? "#1baca6" : m.grade === "blunder" ? "var(--blunder-dot, #ca3431)" : "#ffa459" }, svg);
      }
    });
    const nearest = (e) => Math.round(((e.clientX - svg.getBoundingClientRect().left) / width) * (values.length - 1));
    svg.addEventListener("pointermove", (e) => {
      const i = Math.max(1, Math.min(moves.length, nearest(e)));
      const m = moves[i - 1];
      tip.textContent = `${m.number}${m.color === "white" ? "." : "…"} ${m.san}  ${evalText(m.eval)}`;
      tip.hidden = false;
      tip.style.left = `${Math.max(60, Math.min(width - 60, x(i)))}px`;
      tip.style.top = "30px";
    });
    svg.addEventListener("pointerleave", () => { tip.hidden = true; });
    svg.addEventListener("click", (e) => onPick(Math.max(0, Math.min(moves.length, nearest(e)))));
    host.replaceChildren(svg, tip);
    place();
  });
  function place() {
    if (!marker || !xAt) return;
    marker.setAttribute("x1", xAt(current));
    marker.setAttribute("x2", xAt(current));
    marker.setAttribute("visibility", current < 0 ? "hidden" : "visible");
  }
  return { el: host, set(index) { current = index; place(); } };
}

// Seconds spent on each move, as bars: yours in the accent colour, your opponent's grey, and your
// costly moves (10 or more win-chance points lost) in the warning colour. Click a bar to jump there.
// Null when the game has no clock times.
export function clockBars(moves, mine, onPick) {
  const spent = moves.map((m) => (typeof m.time_spent === "number" ? m.time_spent : null));
  if (spent.filter((t) => t !== null).length < 4) return null;
  const sorted = spent.filter((t) => t !== null).sort((a, b) => a - b);
  const top = Math.max(5, sorted[Math.floor(sorted.length * 0.95)]); // one long think does not flatten the rest
  const host = h("div.chart.clockbars");
  const tip = h("div.tooltip", { hidden: true });
  const height = 56;
  let current = -1, marker = null, xAt = null;
  responsive(host, (width) => {
    const slot = width / moves.length;
    const x = (i) => (i + 0.5) * slot;
    xAt = x;
    const svg = s("svg", { width, height, role: "img", "aria-label": "Seconds spent on each move" }, null);
    s("line", { x1: 0, x2: width, y1: height - 0.5, y2: height - 0.5, stroke: "var(--axis)", "stroke-width": 1 }, svg);
    moves.forEach((m, i) => {
      if (spent[i] === null) return;
      const bar = Math.max(1, (Math.min(spent[i], top) / top) * (height - 4));
      const yours = m.color === mine;
      const costly = yours && m.loss >= 10 && m.uci !== m.best_uci;
      s("rect", { x: i * slot + Math.min(1, slot * 0.15), y: height - bar, width: Math.max(1, slot - Math.min(2, slot * 0.3)), height: bar,
        fill: costly ? "var(--critical)" : yours ? "var(--accent)" : "var(--ink-3)", opacity: yours ? 1 : 0.55 }, svg);
    });
    marker = s("line", { y1: 0, y2: height, stroke: "#257de0", "stroke-width": 2 }, svg);
    const nearest = (e) => Math.max(0, Math.min(moves.length - 1, Math.floor(((e.clientX - svg.getBoundingClientRect().left) / width) * moves.length)));
    svg.addEventListener("pointermove", (e) => {
      const i = nearest(e), m = moves[i];
      tip.textContent = `${m.number}${m.color === "white" ? "." : "…"} ${m.san} · ${spent[i] === null ? "no time recorded" : `${spent[i]}s`}`;
      tip.hidden = false;
      tip.style.left = `${Math.max(70, Math.min(width - 70, x(i)))}px`;
      tip.style.top = "-4px";
    });
    svg.addEventListener("pointerleave", () => { tip.hidden = true; });
    svg.addEventListener("click", (e) => onPick(nearest(e) + 1));
    host.replaceChildren(svg, tip);
    place();
  });
  function place() {
    if (!marker || !xAt) return;
    marker.setAttribute("x1", xAt(current - 1));
    marker.setAttribute("x2", xAt(current - 1));
    marker.setAttribute("visibility", current < 1 ? "hidden" : "visible");
  }
  return { el: host, set(index) { current = index; place(); } };
}

// A smooth curve through the points that never overshoots them.
function curve(points) {
  if (points.length < 3) return "M" + points.map((p) => p.join(",")).join("L");
  const slope = points.slice(1).map((p, i) => (p[1] - points[i][1]) / (p[0] - points[i][0] || 1));
  const tangent = points.map((p, i) => {
    if (i === 0) return slope[0];
    if (i === points.length - 1) return slope[i - 1];
    return slope[i - 1] * slope[i] <= 0 ? 0 : 2 / (1 / slope[i - 1] + 1 / slope[i]);
  });
  let d = `M${points[0]}`;
  for (let i = 0; i < points.length - 1; i++) {
    const [x0, y0] = points[i], [x1, y1] = points[i + 1], third = (x1 - x0) / 3;
    d += `C${x0 + third},${y0 + tangent[i] * third} ${x1 - third},${y1 - tangent[i + 1] * third} ${x1},${y1}`;
  }
  return d;
}

// A rating over time, drawn from [[unix seconds, value]] points: one value per day.
export function trendChart(history, { height = 190, label = "Rating over time", from, to }) {
  const day = (ts) => new Date(ts * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
  const daily = new Map();
  for (const [ts, v] of history) daily.set(new Date(ts * 1000).toDateString(), [ts, v]);
  const points = [...daily.values()];
  const host = h("div.chart", { style: `height:${height}px` });
  const tip = h("div.tooltip", { hidden: true });
  const start = from ?? points[0][0], end = to ?? points[points.length - 1][0];
  responsive(host, (width) => {
    const pad = { l: 44, r: 10, t: 12, b: 22 };
    const values = points.map((p) => p[1]);
    let lo = Math.min(...values), hi = Math.max(...values);
    const room = Math.max(20, (hi - lo) * 0.14);
    lo = Math.floor((lo - room) / 5) * 5;
    hi = Math.ceil((hi + room * 0.4) / 5) * 5;
    const x = (ts) => pad.l + ((ts - start) / (end - start || 1)) * (width - pad.l - pad.r);
    const y = (v) => pad.t + (1 - (v - lo) / (hi - lo || 1)) * (height - pad.t - pad.b);
    const svg = s("svg", { width, height, role: "img", "aria-label": label }, null);
    for (let i = 0; i <= 4; i++) {
      const v = Math.round(lo + ((hi - lo) * i) / 4);
      if (i === 0 || i === 4) s("line", { x1: pad.l, x2: width - pad.r, y1: y(v), y2: y(v), class: "grid-line" }, svg);
      s("text", { x: 4, y: y(v) + 4 }, svg).textContent = v;
    }
    s("text", { x: pad.l - 16, y: height - 5 }, svg).textContent = day(start);
    s("text", { x: width - pad.r, y: height - 5, "text-anchor": "end" }, svg).textContent = day(end);
    const xy = points.map(([ts, v]) => [x(ts), y(v)]);
    // The last rating holds until today.
    const held = [width - pad.r, xy[xy.length - 1][1]];
    const path = curve(xy) + (held[0] - xy[xy.length - 1][0] > 1 ? `L${held}` : "");
    s("path", { d: `${path}L${held[0]},${height - pad.b}L${xy[0][0]},${height - pad.b}Z`, fill: "var(--accent)", opacity: 0.08 }, svg);
    s("path", { d: path, fill: "none", stroke: "var(--accent)", "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }, svg);
    for (const p of [xy[0], xy[xy.length - 1]]) s("circle", { cx: p[0], cy: p[1], r: 4.5, fill: "#fff", stroke: "var(--surface-3)", "stroke-width": 2 }, svg);
    const dot = s("circle", { r: 4.5, fill: "var(--accent)", stroke: "#fff", "stroke-width": 1.5, visibility: "hidden" }, svg);
    const cross = s("line", { y1: pad.t, y2: height - pad.b, class: "base", visibility: "hidden" }, svg);
    svg.addEventListener("pointermove", (e) => {
      const px = e.clientX - svg.getBoundingClientRect().left;
      let i = 0;
      xy.forEach((p, k) => { if (Math.abs(p[0] - px) < Math.abs(xy[i][0] - px)) i = k; });
      dot.setAttribute("cx", xy[i][0]);
      dot.setAttribute("cy", xy[i][1]);
      cross.setAttribute("x1", xy[i][0]);
      cross.setAttribute("x2", xy[i][0]);
      dot.setAttribute("visibility", "visible");
      cross.setAttribute("visibility", "visible");
      tip.textContent = `${day(points[i][0])}: ${points[i][1]}`;
      tip.hidden = false;
      tip.style.left = `${Math.max(55, Math.min(width - 55, xy[i][0]))}px`;
      tip.style.top = `${Math.max(34, xy[i][1])}px`;
    });
    svg.addEventListener("pointerleave", () => { tip.hidden = true; dot.setAttribute("visibility", "hidden"); cross.setAttribute("visibility", "hidden"); });
    host.replaceChildren(svg, tip);
  });
  return host;
}

// The estimated-rating dial, 0 to 3000.
export function gauge(value) {
  const cx = 130, cy = 130, r = 88, sweep = 244, first = -sweep / 2;
  const at = (v, radius) => {
    const a = ((first + (Math.max(0, Math.min(3000, v)) / 3000) * sweep - 90) * Math.PI) / 180;
    return [cx + radius * Math.cos(a), cy + radius * Math.sin(a)];
  };
  const arc = (a, b, radius) => `M${at(a, radius)}A${radius},${radius} 0 ${((b - a) / 3000) * sweep > 180 ? 1 : 0} 1 ${at(b, radius)}`;
  const svg = s("svg", { viewBox: "0 0 260 208", role: "img", "aria-label": value === null ? "No estimate yet" : `Estimated rating ${value} on a scale to 3000` }, null);
  s("path", { d: arc(0, 3000, r), fill: "none", stroke: "var(--surface-3)", "stroke-width": 17, "stroke-linecap": "round" }, svg);
  if (value !== null) s("path", { d: arc(0, Math.max(1, value), r), fill: "none", stroke: "var(--accent)", "stroke-width": 7, "stroke-linecap": "round" }, svg);
  for (let v = 0; v <= 3000; v += 500) {
    s("line", Object.fromEntries([["x1", at(v, r + 11)[0]], ["y1", at(v, r + 11)[1]], ["x2", at(v, r + 16)[0]], ["y2", at(v, r + 16)[1]], ["stroke", "var(--axis)"], ["stroke-width", 1.5]]), svg);
    const [x, y] = at(v, r + 28);
    s("text", { x, y: y + 3, "text-anchor": "middle" }, svg).textContent = v;
  }
  if (value !== null) {
    const a = at(value, r - 11), b = at(value, r + 10);
    s("line", { x1: a[0], y1: a[1], x2: b[0], y2: b[1], stroke: "var(--ink)", "stroke-width": 3.5, "stroke-linecap": "round" }, svg);
  }
  return svg;
}

export function sparkline(values, label) {
  if (values.length < 2) return null;
  const w = 96, hgt = 26;
  const lo = Math.min(...values), hi = Math.max(...values);
  const svg = s("svg", { width: w, height: hgt, role: "img", "aria-label": label }, null);
  const pts = values.map((v, i) => [3 + (i / (values.length - 1)) * (w - 6), 3 + (1 - (v - lo) / (hi - lo || 1)) * (hgt - 6)]);
  s("path", { d: "M" + pts.map((p) => p.join(",")).join("L"), fill: "none", stroke: "var(--series-1)", "stroke-width": 2, "stroke-linejoin": "round" }, svg);
  const end = pts[pts.length - 1];
  s("circle", { cx: end[0], cy: end[1], r: 3, fill: "var(--series-1)" }, svg);
  return svg;
}
