import { esc, clubCrest, clubName, dayMs, utcDate } from "./core.js";

export const SERIES = ["var(--amber)", "var(--series-2)", "var(--series-3)"];

const CLUB = {
  57: ["#ef3b33", "#e8c35a"], 65: ["#6cabdd", "#f2f2f2"], 64: ["#d6232f", "#1fbf8f"], 66: ["#e0301e", "#f7d83b"],
  61: ["#3f6fe0", "#d1d3d4"], 73: ["#f2f2f2", "#7d8fd6"], 67: ["#c8c8c8", "#41b6e6"], 58: ["#b8406a", "#95bfe5"],
  397: ["#3d7fdb", "#f2f2f2"], 1044: ["#e0301e", "#c8c8c8"], 402: ["#ea2a2a", "#fbb800"], 354: ["#3b6fd8", "#e3263a"],
  62: ["#3f6ad8", "#f2f2f2"], 63: ["#f2f2f2", "#e04040"], 341: ["#f2f2f2", "#ffcd00"], 351: ["#e52222", "#f2f2f2"],
  71: ["#eb2a3b", "#f2f2f2"], 322: ["#f5a12d", "#f2f2f2"], 1076: ["#59cbe8", "#f2f2f2"], 349: ["#4a6fd2", "#f2f2f2"],
  81: ["#b4448f", "#3f86e0"], 86: ["#f2f2f2", "#9b7ce0"], 78: ["#e03a3e", "#4a78d8"], 77: ["#ee2523", "#f2f2f2"],
  92: ["#3d78dc", "#f2f2f2"], 94: ["#ffe667", "#3f78d8"], 90: ["#2fb36b", "#f2f2f2"], 559: ["#f2f2f2", "#e0303a"],
  95: ["#f2f2f2", "#ff8a1f"], 558: ["#8ac3ee", "#e5254e"], 79: ["#e02a30", "#5a7fd0"], 87: ["#f2f2f2", "#e53027"],
  82: ["#4a78d8", "#f2f2f2"], 80: ["#3d84dc", "#f2f2f2"], 263: ["#3d78dc", "#f2f2f2"], 285: ["#2fa84f", "#f2f2f2"],
  88: ["#c03a66", "#4a6fd2"], 560: ["#4a78d8", "#f2f2f2"], 5335: ["#2f9e5a", "#f2f2f2"], 84: ["#4a90d9", "#f2f2f2"],
  5: ["#e3263a", "#4a78d8"], 3: ["#e32221", "#c8c8c8"], 4: ["#fde100", "#c8c8c8"], 721: ["#e0284f", "#f2f2f2"],
  10: ["#e32219", "#f2f2f2"], 19: ["#e3141e", "#c8c8c8"], 17: ["#e2001a", "#c8c8c8"], 2: ["#3d78dc", "#f2f2f2"],
  15: ["#ed1c24", "#f2f2f2"], 18: ["#2fa84f", "#f2f2f2"], 28: ["#eb1923", "#ffe500"], 12: ["#2fa05f", "#f2f2f2"],
  16: ["#c84a46", "#5fa06a"], 1: ["#ed1c24", "#f2f2f2"], 7: ["#4a78d8", "#f2f2f2"], 6: ["#3f6ad8", "#f2f2f2"],
  29: ["#4a6fd2", "#c8c8c8"], 719: ["#c8c8c8", "#f2f2f2"],
  108: ["#3d84dc", "#c8c8c8"], 98: ["#e03030", "#f2f2f2"], 109: ["#f2f2f2", "#f4a6c8"], 113: ["#3ab0e6", "#f2f2f2"],
  100: ["#c4404a", "#f0bc42"], 110: ["#87d8f7", "#f2f2f2"], 102: ["#3d78dc", "#c8c8c8"], 99: ["#9a63d6", "#f2f2f2"],
  103: ["#d0263b", "#5a78d0"], 586: ["#b84050", "#f2f2f2"], 107: ["#c8263d", "#5a78d0"], 7397: ["#3d84dc", "#f2f2f2"],
  115: ["#f2f2f2", "#c8c8c8"], 104: ["#c8263d", "#5a78d0"], 5890: ["#ffd200", "#e3263a"], 112: ["#f2f2f2", "#ffd200"],
  471: ["#2fa84f", "#c8c8c8"], 454: ["#f07c1f", "#2fa84f"], 470: ["#ffd200", "#4a6fd2"], 5911: ["#e3263a", "#f2f2f2"],
  524: ["#3b6fd8", "#e3423f"], 516: ["#3cb4e6", "#f2f2f2"], 548: ["#e5242f", "#f2f2f2"], 523: ["#f2f2f2", "#4a6fd2"],
  521: ["#e0261d", "#5a78d0"], 546: ["#ffd100", "#e3263a"], 522: ["#e3263a", "#c8c8c8"], 529: ["#e2001a", "#c8c8c8"],
  576: ["#3a8be0", "#f2f2f2"], 512: ["#e3263a", "#f2f2f2"], 511: ["#9a63d6", "#f2f2f2"], 525: ["#f58220", "#c8c8c8"],
  1045: ["#4a6fd2", "#8ac3ee"], 519: ["#f2f2f2", "#3a7bd5"], 533: ["#6fb6e8", "#4a6fd2"], 532: ["#f2f2f2", "#c8c8c8"],
  535: ["#e3263a", "#ffd200"], 531: ["#3a7bd5", "#f2f2f2"],
  498: ["#2fa84f", "#f2f2f2"], 503: ["#3d78dc", "#f2f2f2"], 674: ["#e3263a", "#f2f2f2"], 675: ["#e3263a", "#f2f2f2"],
  851: ["#3a7bd5", "#c8c8c8"], 610: ["#f2a900", "#c8304a"], 613: ["#f2d300", "#3f6ad8"], 1887: ["#f58220", "#c8c8c8"],
  5721: ["#ffe100", "#c8c8c8"], 930: ["#e3263a", "#f2f2f2"], 1899: ["#ffd200", "#c8c8c8"], 5720: ["#3d78dc", "#f2f2f2"],
  2016: ["#f2f2f2", "#c8c8c8"], 7509: ["#6fb6e8", "#f2f2f2"],
};
const SPARE = ["#4a8fe0", "#d55fa0", "#2fb36b", "#f07c1f", "#9a63d6", "#3cb4e6", "#e3263a", "#ffd200", "#f2f2f2", "#c8c8c8"];

const lin = (c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
const channels = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
function oklab(hex) {
  const [r, g, b] = channels(hex).map((v) => lin(v / 255));
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  return [0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s, 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s, 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s];
}
const apart = (a, b) => Math.hypot(...oklab(a).map((v, i) => v - oklab(b)[i])) * 100;
const chroma = (hex) => Math.hypot(...oklab(hex).slice(1)) * 100;
const luminance = (hex) => channels(hex).map((v) => lin(v / 255)).reduce((s, v, i) => s + v * [0.2126, 0.7152, 0.0722][i], 0);
const contrast = (a, b) => { const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x); return (hi + 0.05) / (lo + 0.05); };

function darker(hex, bg) {
  const [r, g, b] = channels(hex).map((v) => v / 255);
  const max = Math.max(r, g, b), min = Math.min(r, g, b), d = max - min;
  let h = 0, s = 0, l = (max + min) / 2;
  if (d) {
    s = d / (1 - Math.abs(2 * l - 1));
    h = (((max === r ? (g - b) / d % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4) * 60) + 360) % 360;
  }
  for (; l >= 0; l -= 0.01) {
    const c = (1 - Math.abs(2 * l - 1)) * s, x = c * (1 - Math.abs((h / 60) % 2 - 1)), m = l - c / 2;
    const rgb = h < 60 ? [c, x, 0] : h < 120 ? [x, c, 0] : h < 180 ? [0, c, x] : h < 240 ? [0, x, c] : h < 300 ? [x, 0, c] : [c, 0, x];
    const cand = `#${rgb.map((v) => Math.round((v + m) * 255).toString(16).padStart(2, "0")).join("")}`;
    if (contrast(cand, bg) >= 3) return cand;
  }
  return "#24211d";
}

export function clubColors(ids) {
  const light = document.documentElement.dataset.theme === "light";
  const bg = light && getComputedStyle(document.documentElement).getPropertyValue("--bg").trim();
  const taken = [], nearest = (c) => Math.min(Infinity, ...taken.map((t) => apart(c, t)));
  return ids.map((id) => {
    const hash = Math.abs(Number(id) || 0) % SPARE.length;
    const own = CLUB[id] || [SPARE[hash]], spare = [...SPARE.slice(hash), ...SPARE.slice(0, hash)];
    const opts = light ? [...new Set([own, spare].flatMap((set) => {
      const hues = set.filter((c) => chroma(c) >= 4);
      return [...hues.filter((c) => contrast(c, bg) >= 3), ...hues.map((c) => darker(c, bg))];
    }))] : [...own, ...spare];
    const color = opts.find((c) => nearest(c) >= 15) || (light ? opts.reduce((a, b) => (nearest(b) > nearest(a) ? b : a)) : opts[0]);
    taken.push(color);
    return color;
  });
}

const watchers = [];
let resizeTimer;
addEventListener("resize", () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(() => watchers.forEach((w) => w.onResize?.()), 150); });
addEventListener("floodlight-theme-change", () => watchers.forEach((w) => w.onTheme?.()));
export function watchChart(onResize, onTheme = onResize) { watchers.push({ onResize, onTheme }); }

// Tick labels are 10px mono, end labels 11px mono.
const TICK = 6.05, END = 6.65;

export const yGrid = ({ W, pad, y, ticks, fmt }) =>
  ticks.map((v) => `<line class="grid" x1="${pad.l}" x2="${W - pad.r}" y1="${y(v)}" y2="${y(v)}"/><text class="tick" x="${pad.l - 8}" y="${y(v) + 3.5}" text-anchor="end">${fmt(v)}</text>`).join("");

// Label as many positions as fit. Edge labels stay inside the drawing.
export function xAxis({ W, H, pad, ticks, line = false }) {
  let end = -Infinity;
  return ticks.map(([x, text], i) => {
    const w = String(text).length * TICK;
    let x0 = Math.min(W - w, Math.max(0, x - w / 2));
    // Let a mid-month start date shift a few pixels to keep the first month visible.
    if (!i && ticks.length > 1) {
      const room = ticks[1][0] - String(ticks[1][1]).length * TICK / 2 - 6 - w;
      if (room >= 0 && room > x0 - 10) x0 = Math.min(x0, room);
    }
    if (x0 < end + 6) return "";
    end = x0 + w;
    return `<line class="grid" x1="${x}" x2="${x}" y1="${line ? pad.t : H - pad.b}" y2="${H - pad.b + 4}"/><text class="tick" x="${x0.toFixed(1)}" y="${H - pad.b + 17}">${esc(text)}</text>`;
  }).join("");
}

export function monthTicks(t0, t1) {
  const out = [], d0 = new Date(t0);
  for (let m = Date.UTC(d0.getUTCFullYear(), d0.getUTCMonth() + (d0.getUTCDate() === 1 ? 0 : 1), 1); m <= t1;
    m = Date.UTC(new Date(m).getUTCFullYear(), new Date(m).getUTCMonth() + 1, 1)) out.push(m);
  return out;
}

export function linePath(xs, vals, x, y, loneDots = true) {
  let d = "", dots = "", run = 0;
  vals.forEach((v, i) => {
    if (!Number.isFinite(v)) { run = 0; return; }
    const px = x(xs[i]), py = y(v);
    if (loneDots && !run && !Number.isFinite(vals[i + 1])) dots += `<circle cx="${px}" cy="${py}" r="2"/>`;
    d += `${run ? "L" : "M"}${px.toFixed(1)} ${py.toFixed(1)}`;
    run++;
  });
  return [d, dots];
}

export function spreadLabels(items, gap, lo, hi) {
  const sorted = [...items].sort((a, b) => a.y0 - b.y0);
  sorted.forEach((l, k) => { l.y = k ? Math.max(l.y0, sorted[k - 1].y + gap) : l.y0; });
  for (let k = sorted.length - 1; k >= 0; k--) sorted[k].y = Math.min(sorted[k].y, k === sorted.length - 1 ? hi : sorted[k + 1].y - gap);
  if (lo != null) sorted.forEach((l, k) => { l.y = Math.max(lo + k * gap, l.y); });
  return sorted;
}

export function placeLabel(boxes, candidates, [x0, y0, x1, y1]) {
  const free = (b) => b[0] >= x0 && b[2] <= x1 && b[1] >= y0 && b[3] <= y1 && boxes.every((o) => b[2] < o[0] || b[0] > o[2] || b[3] < o[1] || b[1] > o[3]);
  const hit = candidates.find((c) => free(c.box));
  if (hit) boxes.push(hit.box);
  return hit || null;
}

/* The one line chart. xs are numbers (times, games); every series has one value
   per x, null where missing. The hover column, its points and the tooltip come
   with the markup, so callers only insert the returned HTML. */
export function lineChart({
  xs, series, W, H, top, bottom = 0, ticks, fmt = (v) => v, xTicks = [], refs = [], aria,
  ends = true, legend = false, crest = false, step = false, over, formatEnd = fmt, tipHead, tipValue = formatEnd,
  colors = clubColors(series.map((s) => s.id)),
}) {
  const now = series.map((s) => s.now ?? s.values.findLast((v) => v != null));
  const wide = Math.max(0, ...series.map((s, i) => `${s.label} ${formatEnd(now[i])}`.length));
  const cut = Math.max(8, Math.floor((W * 0.34 - 25) / END) - 5);
  const pad = {
    t: 12, b: 26, l: Math.ceil(Math.max(...ticks.map((v) => String(fmt(v)).length)) * TICK) + 10,
    r: ends ? Math.ceil(Math.min(wide, cut + 5) * END) + 25 : 8,
  };
  const x0 = xs[0], x1 = xs.at(-1);
  const x = (v) => pad.l + ((v - x0) / (x1 - x0 || 1)) * (W - pad.l - pad.r);
  const y = (v) => H - pad.b - ((v - bottom) / (top - bottom)) * (H - pad.t - pad.b);
  const lines = series.map((s, i) => {
    const [d, lone] = step ? [s.values.map((v, j) => (j ? `H${x(xs[j]).toFixed(1)}V${y(v).toFixed(1)}` : `M${x(x0)} ${y(v).toFixed(1)}`)).join(""), ""] : linePath(xs, s.values, x, y);
    return `<g class="ln${i ? "" : " first"}" data-s="${i}" style="--c:${colors[i]}"><path d="${d}"/>${lone}</g>`;
  }).reverse().join("");
  const marks = refs.map((r) => (r.x != null
    ? `<line class="ref" x1="${x(r.x)}" x2="${x(r.x)}" y1="${pad.t}" y2="${H - pad.b}"/>${r.label ? `<text class="tick" x="${x(r.x) - 5}" y="${pad.t + 8}" text-anchor="end">${esc(r.label)}</text>` : ""}`
    : `<line class="ref" x1="${pad.l}" x2="${W - pad.r}" y1="${y(r.y)}" y2="${y(r.y)}"/>${r.label ? `<text class="tick" x="${pad.l + 5}" y="${y(r.y) - 5}">${esc(r.label)}</text>` : ""}`)).join("");
  const xe = W - pad.r;
  const endLabels = !ends ? "" : spreadLabels(series.map((s, i) => ({ s, i, y0: y(now[i]) })), 15, pad.t + 4, H - pad.b).map(({ s, i, y0, y: ly }) => {
    const name = s.label.length > cut ? `${s.label.slice(0, cut - 1)}…` : s.label;
    const lead = Math.abs(ly - y0) > 1 ? `<line class="lead" x1="${xe + 2}" y1="${y0}" x2="${xe + 9}" y2="${ly}"/>` : "";
    return `<g class="end-lbl${i ? "" : " first"}" data-s="${i}" tabindex="0"${name !== s.label ? ` data-tip="${esc(esc(s.label))}"` : ""}>${lead}<circle cx="${xe + 13}" cy="${ly}" r="4" fill="${colors[i]}"/><text x="${xe + 21}" y="${ly + 4}">${esc(name)} <tspan>${formatEnd(now[i])}</tspan></text></g>`;
  }).join("");
  const hits = xs.map((v, i) => {
    const l = i ? (x(xs[i - 1]) + x(v)) / 2 : pad.l, r = i < xs.length - 1 ? (x(v) + x(xs[i + 1])) / 2 : xe;
    const rows = series.map((s, n) => [s, n]).filter(([s]) => s.values[i] != null).sort(([a], [b]) => b.values[i] - a.values[i]);
    const tip = `<b>${tipHead(i)}</b>${rows.map(([s, n]) => `<span class="tip-row"><i style="background:${colors[n]}"></i><span>${crest ? clubName(s.id, s.label, "inline") : esc(s.label)}</span><b>${tipValue(s.values[i])}</b></span>`).join("")}`;
    const at = rows.map(([s, n]) => `${y(s.values[i]).toFixed(1)},${colors[n]}`).join(";");
    return `<rect class="hit"${i === xs.length - 1 ? ' tabindex="0"' : ""} x="${l.toFixed(1)}" y="${pad.t}" width="${Math.max(0, r - l).toFixed(1)}" height="${H - pad.t - pad.b}" data-x="${x(v).toFixed(1)}" data-at="${at}" data-tip="${esc(tip)}"/>`;
  }).join("");
  const key = legend ? `<ul class="race-legend">${series.map((s, i) =>
    `<li class="${i ? "" : "first"}" data-s="${i}" tabindex="0"><i class="sw" style="background:${colors[i]}"></i>${crest ? clubCrest(s.id, "inline") : ""}<span>${esc(s.label)}</span> <b>${formatEnd(now[i])}</b></li>`).join("")}</ul>` : "";
  return `<svg class="lc" viewBox="0 0 ${W} ${H}" role="group" aria-label="${esc(aria)}">${yGrid({ W, pad, y, ticks, fmt })}${xAxis({ W, H, pad, ticks: xTicks.map(([v, t]) => [x(v), t]) })}${marks}${lines}${endLabels}<g class="hov"></g><g>${hits}</g>${over ? over({ x, y, right: xe }) : ""}</svg>${key}`;
}

// Keep one tab stop per chart, starting with the latest value.
document.addEventListener("keydown", (e) => {
  const hit = e.target;
  if (!hit.matches?.(".lc .hit") || e.altKey || e.ctrlKey || e.metaKey) return;
  const next = { ArrowLeft: hit.previousElementSibling, ArrowRight: hit.nextElementSibling,
    Home: hit.parentElement.firstElementChild, End: hit.parentElement.lastElementChild }[e.key];
  if (next === undefined) return;
  e.preventDefault();
  if (!next || next === hit) return;
  hit.removeAttribute("tabindex");
  next.setAttribute("tabindex", "0");
  next.focus({ preventScroll: true });
});

document.addEventListener("tip-change", ({ detail: el }) => {
  document.querySelectorAll(".lc .hov:not(:empty)").forEach((g) => { g.innerHTML = ""; });
  if (!el?.matches(".lc .hit")) return;
  if (el === document.activeElement) el.setAttribute("aria-label", document.getElementById("tip").innerText.replaceAll("\n", " "));
  const { x, at } = el.dataset, top = Number(el.getAttribute("y")), h = Number(el.getAttribute("height"));
  el.ownerSVGElement.querySelector(".hov").innerHTML = `<line x1="${x}" x2="${x}" y1="${top}" y2="${top + h}"/>${at.split(";").filter(Boolean).map((p) => {
    const [cy, fill] = p.split(/,(.*)/s);
    return `<circle cx="${x}" cy="${cy}" r="4" fill="${fill}"/>`;
  }).join("")}`;
});

/* Round, even steps that hold every value. */
export function niceAxis(lo, hi, parts = 4) {
  if (hi === lo) hi = lo + 1;
  const raw = (hi - lo) / parts, mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((k) => k * mag).find((s) => s >= raw * 0.999);
  const from = Math.floor(lo / step + 1e-6), to = Math.ceil(hi / step - 1e-6);
  const ticks = Array.from({ length: to - from + 1 }, (_, i) => Number(((from + i) * step).toPrecision(8)));
  return { bottom: ticks[0], top: ticks.at(-1), ticks };
}
export function percentAxis(max) {
  const top = [10, 20, 40, 60, 80, 100].find((t) => t >= max) || 100;
  return { top, ticks: top === 10 ? [0, 5, 10] : [0, 1, 2, 3, 4].map((i) => (i * top) / 4) };
}

export function timeSeriesChart({ dates, daily = false, since = "", ...rest }) {
  const xs = dates.map(dayMs), [t0, t1] = [xs[0], xs.at(-1)];
  const day = (ms) => utcDate(new Date(ms).toISOString());
  const months = daily ? [] : monthTicks(t0, t1).map((ms) => [ms, utcDate(new Date(ms).toISOString(), { month: "short" })]);
  const gap = (months[0]?.[0] ?? t1) - t0, every = Math.ceil((xs.length * 64) / rest.W);
  const xTicks = months.length > 1 ? [...(gap > 12 * 864e5 ? [[t0, day(t0)]] : []), ...months] : xs.filter((_, i) => i % every === 0).map((ms) => [ms, day(ms)]);
  const refs = since && dayMs(since) > t0 && dayMs(since) <= t1 ? [{ x: dayMs(since), label: day(dayMs(since)) }] : [];
  return lineChart({
    xs, xTicks, refs, fmt: (v) => `${v}%`,
    tipHead: (i) => utcDate(dates[i], { weekday: "short", day: "numeric", month: "short" }), ...rest,
  });
}

/* Attack against defence: lit clubs get their crest, the rest a dot. */
export function strengthMap(clubs, lit, W, H, average = clubs) {
  const axis = (k, label) => {
    const v = clubs.map((c) => c[k]), step = Math.max(...v) - Math.min(...v) > 45 ? 10 : 5;
    return { lo: Math.floor(Math.min(...v) / step) * step, hi: Math.ceil(Math.max(...v) / step) * step, step, label };
  };
  const mean = (k) => average.reduce((s, c) => s + c[k], 0) / average.length;
  return crestPlot({
    rows: clubs.map((c) => ({ ...c, x: c.attack, y: c.defense, href: `#clubs/${c.slug}`, dot: !lit.has(c.id) })),
    W, H, x: axis("attack", "Attack"), y: axis("defense", "Defence"),
    refs: [{ x: mean("attack"), label: "average" }, { y: mean("defense"), label: "average" }],
    corners: ["Built on defence", "Complete", "", "Built on attack"],
    tip: (c) => `<b>${clubName(c.id, c.name, "inline")}</b>${[["Rating", "rating"], ["Attack", "attack"], ["Defence", "defense"]].map(([l, k]) => `<span class="tip-row"><span>${l}</span><b>${c[k].toFixed(1)}</b></span>`).join("")}`,
    aria: "Attack rating against defence rating; the ranking table lists the same values",
  });
}

/* Clubs on two axes: crests with names where they fit, plain dots for the rest.
   Every mark carries its tooltip, so callers only insert the returned HTML. */
export function crestPlot({ rows, W, H, x: ax, y: ay, refs = [], corners = [], tip, aria }) {
  const phone = W < 560, size = phone ? 18 : 24;
  const steps = ({ lo, hi, step }) => Array.from({ length: Math.round((hi - lo) / step) + 1 }, (_, i) => lo + i * step);
  const pad = { t: 24, r: 10, b: 40, l: Math.ceil(Math.max(...steps(ay).map((v) => String(v).length)) * TICK) + 10 };
  const right = W - pad.r, bottom = H - pad.b;
  const x = (v) => pad.l + ((v - ax.lo) / (ax.hi - ax.lo)) * (right - pad.l);
  const y = (v) => bottom - ((v - ay.lo) / (ay.hi - ay.lo)) * (bottom - pad.t);
  const lines = refs.map((r) => (r.x != null
    ? `<line class="ref" x1="${x(r.x)}" x2="${x(r.x)}" y1="${pad.t}" y2="${bottom}"/><text class="tick" x="${x(r.x)}" y="${pad.t - 6}" text-anchor="middle">${esc(r.label)}</text>`
    : `<line class="ref" x1="${pad.l}" x2="${right}" y1="${y(r.y)}" y2="${y(r.y)}"/><text class="tick" x="${right}" y="${y(r.y) - 5}" text-anchor="end">${esc(r.label)}</text>`)).join("");
  const boxes = refs.filter((r) => r.y != null).map((r) => [right - r.label.length * TICK - 8, y(r.y) - 14, right, y(r.y) - 3]);

  // Crowded crests spiral outward and keep a leader to their exact point.
  const dots = rows.filter((r) => r.dot), clubs = rows.filter((r) => !r.dot).map((r) => ({ ...r, cx: x(r.x), cy: y(r.y) }));
  const half = size / 2, placed = [];
  let leaders = "";
  for (const c of clubs) {
    let px = Math.max(pad.l + half, Math.min(right - half, c.cx)), py = Math.max(pad.t + half, Math.min(bottom - half, c.cy));
    for (let i = 1; i < 500 && (placed.some((p) => Math.hypot(px - p.px, py - p.py) < size + 1) || clubs.some((o) => o !== c && Math.hypot(px - o.cx, py - o.cy) < half + 3)); i++) {
      const r = (size * Math.sqrt(i + 3)) / 2;
      px = Math.max(pad.l + half, Math.min(right - half, c.cx + r * Math.cos(i * 2.4)));
      py = Math.max(pad.t + half, Math.min(bottom - half, c.cy + r * Math.sin(i * 2.4)));
    }
    if (px !== c.cx || py !== c.cy) {
      leaders += `<line class="lead" x1="${c.cx}" y1="${c.cy}" x2="${px}" y2="${py}"/><circle class="spot" cx="${c.cx}" cy="${c.cy}" r="2.5"/>`;
      boxes.push([c.cx - 3, c.cy - 3, c.cx + 3, c.cy + 3]);
    }
    placed.push({ ...c, px, py });
  }
  // Crests are round or tapered, so a name may cut 2px into the corner of their box.
  placed.forEach((c) => boxes.push([c.px - half + 2, c.py - half + 2, c.px + half - 2, c.py + half - 2]));
  // A crest beats a corner label, and a corner label beats a name.
  const zones = corners.map((text, i) => {
    const w = text.length * 7.2, end = i % 2, cx = end ? right - 8 : pad.l + 8, cy = i < 2 ? pad.t + 16 : bottom - 8;
    return text && placeLabel(boxes, [{ box: [end ? cx - w : cx, cy - 11, end ? cx : cx + w, cy + 3] }], [0, 0, W, H])
      ? `<text class="zone" x="${cx}" y="${cy}" text-anchor="${end ? "end" : "start"}">${esc(text)}</text>` : "";
  }).join("");
  const names = phone ? "" : placed.map((c) => {
    const w = c.name.length * 5.3 + 2, { px, py } = c, gap = half + 4;
    const hit = placeLabel(boxes, [
      { x: px + gap, y: py + 4, a: "start", box: [px + gap, py - 7, px + gap + w, py + 6] },
      { x: px - gap, y: py + 4, a: "end", box: [px - gap - w, py - 7, px - gap, py + 6] },
      { x: px, y: py + gap + 9, a: "middle", box: [px - w / 2, py + gap - 2, px + w / 2, py + gap + 11] },
      { x: px, y: py - gap - 1, a: "middle", box: [px - w / 2, py - gap - 12, px + w / 2, py - gap + 1] },
    ], [pad.l, pad.t, right, bottom]);
    return hit ? `<text class="name" x="${hit.x.toFixed(1)}" y="${hit.y.toFixed(1)}" text-anchor="${hit.a}">${esc(c.name)}</text>` : "";
  }).join("");
  const spots = dots.map((r) => `<a href="${r.href}" tabindex="-1" data-tip="${esc(tip(r))}"><circle class="hit" cx="${x(r.x)}" cy="${y(r.y)}" r="11"/><circle class="dot" cx="${x(r.x)}" cy="${y(r.y)}" r="3.5"/></a>`).join("");
  const marks = placed.map((c) => {
    const at = `class="cp-club" style="left:${c.px.toFixed(1)}px;top:${c.py.toFixed(1)}px;width:${size}px;height:${size}px" aria-label="${esc(c.name)}" data-tip="${esc(tip(c))}"`;
    const crest = clubCrest(c.id) || `<b>${esc(c.name.slice(0, 3))}</b>`;
    return c.href ? `<a href="${c.href}" ${at}>${crest}</a>` : `<button type="button" ${at}>${crest}</button>`;
  }).join("");
  return `<div class="cp" style="height:${H}px"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(aria)}">${yGrid({ W, pad, y, ticks: steps(ay), fmt: (v) => v })}${xAxis({ W, H, pad, ticks: steps(ax).map((v) => [x(v), v]), line: true })}
    <text class="axis" x="0" y="10">${esc(ay.label)} <tspan>↑</tspan></text><text class="axis" x="${right}" y="${H - 4}" text-anchor="end">${esc(ax.label)} <tspan>→</tspan></text>${lines}${zones}${spots}${leaders}${names}</svg>${marks}</div>`;
}

/* Chance given against how often it happened. */
export function calibrationChart(bins, W, H) {
  const pad = { l: 42, r: 12, t: 24, b: 40 }, right = W - pad.r, bottom = H - pad.b, most = Math.max(1, ...bins.map((b) => b.n));
  const x = (p) => pad.l + p * (right - pad.l), y = (p) => bottom - p * (bottom - pad.t), ticks = W < 360 ? [0, 0.5, 1] : [0, 0.2, 0.4, 0.6, 0.8, 1];
  const pc = (p, d = 0) => `${(100 * p).toFixed(d)}%`, row = (l, v) => `<span class="tip-row"><span>${l}</span><b>${v}</b></span>`;
  const dots = bins.filter((b) => b.n).map((b) => `<circle class="bin" tabindex="0" cx="${x(b.probability).toFixed(1)}" cy="${y(b.observed).toFixed(1)}" r="${(3 + 7 * Math.sqrt(b.n / most)).toFixed(1)}" data-tip="${esc(row("Chance given", pc(b.probability, 1)) + row("Happened", pc(b.observed, 1)) + row("Forecasts", b.n.toLocaleString("en-GB")))}"/>`).join("");
  return `<svg class="lc" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(`Chance given against how often it happened: ${bins.filter((b) => b.n).map((b) => `${pc(b.probability)}, ${pc(b.observed)}`).join("; ")}`)}">${yGrid({ W, pad, y, ticks, fmt: pc })}${xAxis({ W, H, pad, ticks: ticks.map((p) => [x(p), pc(p)]), line: true })}
    <text class="axis" x="0" y="10">Happened <tspan>↑</tspan></text><text class="axis" x="${right}" y="${H - 4}" text-anchor="end">Chance given <tspan>→</tspan></text>
    <line class="ref" x1="${x(0)}" y1="${y(0)}" x2="${x(1)}" y2="${y(1)}"/>${dots}</svg>`;
}
