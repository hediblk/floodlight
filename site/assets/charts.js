import { esc, clubCrest, dayMs, utcDate } from "./core.js";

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

export const yGrid = ({ W, pad, y, ticks, fmt, cls = "grid", tickCls = "tick", offset = 8, dy = 4 }) =>
  ticks.map((v) => `<line class="${cls}" x1="${pad.l}" x2="${W - pad.r}" y1="${y(v)}" y2="${y(v)}"/><text class="${tickCls}" x="${pad.l - offset}" y="${y(v) + dy}" text-anchor="end">${fmt(v)}</text>`).join("");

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

export function timeSeriesChart({
  dates, series, W, H, pad, top = 100, bottom = 0, ticks = [0, 25, 50, 75, 100], unit = "%", firstLabel = "",
  baseMs = NaN, endLabels = false, legend = false, crosshair = false, tipRow, formatEnd, aria, showCrest = false, tickMarks = false,
  colors = clubColors(series.map((s) => s.id)), daily = false,
}) {
  const times = dates.map(dayMs), t0 = times[0], t1 = times.at(-1);
  const x = (ms) => pad.l + ((ms - t0) / (t1 - t0)) * (W - pad.l - pad.r);
  const y = (v) => H - pad.b - ((v - bottom) / (top - bottom)) * (H - pad.t - pad.b);
  const grid = yGrid({ W, pad, y, ticks, fmt: (v) => `${v}${unit}`, offset: tickMarks ? 8 : 6 });
  const axis = [], months = daily ? [] : monthTicks(t0, t1);
  if (daily) {
    const step = Math.max(1, Math.ceil(times.length * 58 / (W - pad.l - pad.r)));
    for (let i = 0; i < times.length; i += step) {
      axis.push(`<text class="tick" x="${x(times[i])}" y="${H - 8}" text-anchor="middle">${utcDate(dates[i])}</text>`);
    }
  }
  if (firstLabel && (months.length ? x(months[0]) - pad.l : Infinity) >= 64) {
    axis.push(`<text class="tick" x="${pad.l}" y="${H - 8}" text-anchor="start">${firstLabel}</text>`);
  }
  for (const ms of months) {
    if (tickMarks) axis.push(`<line class="grid" x1="${x(ms)}" x2="${x(ms)}" y1="${H - pad.b}" y2="${H - pad.b + 4}"/>`);
    axis.push(`<text class="tick" x="${x(ms)}" y="${H - 8}" text-anchor="middle">${utcDate(new Date(ms).toISOString(), { month: "short" })}</text>`);
  }
  const lines = series.map((s, i) => {
    const [d, dots] = linePath(times, s.values, x, y);
    return `<g class="ln${i ? "" : " first"}" data-s="${i}" style="--c:${colors[i]}"><path d="${d}"/>${dots}</g>`;
  }).reverse().join("");
  const baseLine = Number.isFinite(baseMs) && baseMs > t0 && baseMs <= t1
    ? `<line class="base-ln" x1="${x(baseMs)}" x2="${x(baseMs)}" y1="${pad.t}" y2="${H - pad.b}"/>` : "";
  let ends = "";
  if (endLabels) {
    const xe = W - pad.r;
    const L = spreadLabels(series.map((s, i) => ({ s, i, y0: y(s.now) })), 14, null, H - pad.b);
    ends = L.map(({ s, i, y0, y: ly }) => {
      const name = s.label.length > 12 ? `${s.label.slice(0, 11)}…` : s.label;
      const mover = Math.abs(ly - y0) > 1 ? `<line class="lead-ln" x1="${xe + 2}" y1="${y0}" x2="${xe + 8}" y2="${ly}"/>` : "";
      return `<g class="end-lbl${i ? "" : " first"}" data-s="${i}">${mover}<circle cx="${xe + 15}" cy="${ly}" r="4" fill="${colors[i]}"/><text x="${xe + 23}" y="${ly + 4}">${esc(name)} ${formatEnd(s.now)}</text></g>`;
    }).join("");
  }
  const hits = dates.map((iso, i) => {
    const x0 = i ? (x(times[i - 1]) + x(times[i])) / 2 : pad.l;
    const x1 = i < times.length - 1 ? (x(times[i]) + x(times[i + 1])) / 2 : W - pad.r;
    const rows = series.map((s, n) => [s, n]).filter(([s]) => s.values[i] != null).sort(([a], [b]) => b.values[i] - a.values[i]);
    const tip = `<b>${utcDate(iso, { weekday: "short", day: "numeric", month: "short" })}</b>${rows.map(([s, n]) => `<br><i class="tip-sw" style="background:${colors[n]}"></i>${tipRow(s, s.values[i])}`).join("")}`;
    return `<rect class="hit" data-i="${i}" x="${x0.toFixed(1)}" y="${pad.t}" width="${(x1 - x0).toFixed(1)}" height="${H - pad.t - pad.b}" data-tip="${esc(tip)}"/>`;
  }).join("");
  const xhair = crosshair ? `<line class="xhair" y1="${pad.t}" y2="${H - pad.b}" hidden/><g class="hov"></g>` : "";
  const leg = legend ? `<ul class="race-legend">${series.map((s, i) =>
    `<li class="${i ? "" : "first"}" data-s="${i}" tabindex="0"><i class="sw" style="background:${colors[i]}"></i>${showCrest ? clubCrest(s.id, "inline") : ""}<span>${esc(s.label)}</span> <b>${formatEnd(s.now)}</b></li>`).join("")}</ul>` : "";
  const svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(aria)}">${grid}${axis.join("")}${baseLine}${lines}${ends}${xhair}${hits}</svg>`;
  return {
    html: svg + leg,
    bind: (root) => {
      if (!crosshair) return;
      const el = root.querySelector("svg"), line = el.querySelector(".xhair"), hov = el.querySelector(".hov");
      const clear = () => { line.setAttribute("hidden", ""); hov.innerHTML = ""; };
      const track = (e) => {
        const i = e.target.dataset?.i;
        if (i == null) return clear();
        const cx = x(times[i]);
        line.setAttribute("x1", cx); line.setAttribute("x2", cx); line.removeAttribute("hidden");
        hov.innerHTML = series.map((s, n) => s.values[i] == null ? "" : `<circle cx="${cx}" cy="${y(s.values[i])}" r="3.5" fill="${colors[n]}"/>`).join("");
      };
      el.addEventListener("pointermove", track);
      el.addEventListener("pointerdown", track);
      el.addEventListener("pointerleave", clear);
    },
  };
}

export function opponentChart(rows, w) {
  const size = w < 480 ? 18 : 26, h = w < 480 ? 410 : 480, font = Math.min(12, w / 30);
  let grid = "";
  const line = (x1, y1, x2, y2, kind = "") => {
    if (kind === "leader") grid += `<circle cx="${x1}" cy="${y1}" r="2.5"/>`;
    grid += `<line class="${kind}" x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}"/>`;
  };
  const label = (text, x, y, align) => {
    grid += `<text x="${x}" y="${y}" text-anchor="${align}">${text}</text>`;
  };
  const left = 2.4 * font, right = w - 1.5 * font, top = 3 * font, bottom = h - 4 * font;
  const ratings = rows.map(t => t.rating), points = rows.map(t => t.points);
  const lo = Math.floor(Math.min(...ratings)) - 1, hi = Math.ceil(Math.max(...ratings)) + 1;
  const step = Math.max(1, Math.ceil(Math.max(...points) / 6));
  const max = Math.max(step, Math.ceil(Math.max(...points) / step) * step);
  const x = v => left + (v - lo) / (hi - lo) * (right - left);
  const y = v => bottom - v / max * (bottom - top);
  const mean = a => a.reduce((sum, v) => sum + v, 0) / a.length;
  label("POINTS", left, font, "start");
  label("EASIER", left, h - 3, "start");
  label("HARDER", right, h - 3, "end");
  label("AVG OPPONENT RATING", (left + right) / 2, h - 3, "middle");
  for (let v = 0; v <= max; v += step) {
    line(left, y(v), right, y(v));
    label(v, left - font, y(v) + font / 3, "end");
  }
  const tick = Math.max(1, Math.ceil((hi - lo) * 4 * font / (right - left)));
  for (let v = Math.ceil(lo / tick) * tick; v <= hi; v += tick) {
    line(x(v), top, x(v), bottom);
    label(v, x(v), bottom + 2.3 * font, "middle");
  }
  line(left, y(mean(points)), right, y(mean(points)), "average");
  line(x(mean(ratings)), top, x(mean(ratings)), bottom, "average");

  // Keep a leader to the exact result when nearby crests would overlap.
  const anchors = rows.map(t => ({ ...t, cx: x(t.rating), cy: y(t.points) }));
  const placed = [];
  for (const t of anchors) {
    const { cx, cy } = t;
    let px = cx, py = cy;
    for (let i = 1; i < 500; i++) {
      const nearDot = anchors.some(a => a !== t && Math.hypot(px - a.cx, py - a.cy) < size / 2 + 4);
      if (!nearDot && !placed.some(p => Math.hypot(px - p.x, py - p.y) < size + 2)) break;
      const r = size * Math.sqrt(i + 3) / 2;
      px = Math.max(left, Math.min(right, cx + r * Math.cos(i * 2.4)));
      py = Math.max(top, Math.min(bottom, cy + r * Math.sin(i * 2.4)));
    }
    if (px !== cx || py !== cy) line(cx, cy, px, py, "leader");
    placed.push({ ...t, x: px, y: py });
  }
  return `<svg width="100%" height="${h}" font-size="${font}" aria-hidden="true">${grid}</svg>` + placed.map(t =>
    `<button type="button" style="left:${t.x}px;top:${t.y}px;width:${size}px;height:${size}px" aria-label="${esc(t.name)} · ${t.points} pts in ${t.played} games · Avg opponent rating ${t.rating.toFixed(1)}">${clubCrest(t.id) || esc(t.name.slice(0, 3))}</button>`).join("");
}
