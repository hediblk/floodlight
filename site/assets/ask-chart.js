// Ask answer charts. The service builds each chart from published values and the model only picks one, so the
// chart never shows a number the data does not hold. A line follows saved chances day by day; bars are chance meters.
import { esc } from "./core.js";
import { clubColors } from "./colors.js";

const dayOf = (iso) => Date.parse(`${iso}T00:00:00Z`);
const dayText = (iso, opts) => new Date(dayOf(iso)).toLocaleDateString("en-GB", { ...opts, timeZone: "UTC" }).replace("Sept", "Sep");
const shown = (value, unit) => `${Math.round(value * 10) / 10}${unit}`;

export function chartHTML(chart, width) {
  const body = chart?.type === "line" ? line(chart, width) : chart?.type === "bar" ? bars(chart) : "";
  if (!body) return "";
  return `<figure class="ask-chart"${chart.type === "line" ? " data-series" : ""}><figcaption>${esc(chart.title)}</figcaption>
    ${body}${chart.note ? `<p class="ask-chart-note">${esc(chart.note)}</p>` : ""}</figure>`;
}

function bars({ x, series, unit }) {
  const [s] = series;
  return `<ul class="ask-bars${s.tone === "red" ? " red" : ""}">${x.map((label, i) => `<li><span>${esc(label)}</span><b>${esc(s.display?.[i] ?? shown(s.values[i], unit))}</b>
    <i class="meter big"><i style="width:${Math.max(0, Math.min(100, s.values[i]))}%"></i></i></li>`).join("")}</ul>`;
}

function line({ title, x: dates, series, unit }, width) {
  if (dates.length < 2 || !series.length) return "";
  const W = Math.round(Math.max(280, width)), H = Math.round(Math.min(230, Math.max(170, W * 0.5)));
  const pad = { l: 34, r: 8, t: 10, b: 24 };
  const peak = Math.max(...series.flatMap((s) => s.values.filter((v) => v != null)));
  const top = peak > 50 ? 100 : peak > 25 ? 50 : peak > 10 ? 25 : 10;
  const ticks = top >= 50 ? [0, top / 4, top / 2, (3 * top) / 4, top] : [0, top / 2, top];
  const times = dates.map(dayOf), t0 = times[0], t1 = times.at(-1);
  const px = (ms) => pad.l + ((ms - t0) / (t1 - t0)) * (W - pad.l - pad.r);
  const py = (v) => H - pad.b - (v / top) * (H - pad.t - pad.b);
  const colors = clubColors(series.map((s) => s.id));

  const grid = ticks.map((v) => `<line class="grid" x1="${pad.l}" x2="${W - pad.r}" y1="${py(v)}" y2="${py(v)}"/><text class="tick" x="${pad.l - 6}" y="${py(v) + 4}" text-anchor="end">${v}${unit}</text>`).join("");
  const months = [];
  const d0 = new Date(t0);
  for (let m = Date.UTC(d0.getUTCFullYear(), d0.getUTCMonth() + (d0.getUTCDate() === 1 ? 0 : 1), 1); m <= t1; m = Date.UTC(new Date(m).getUTCFullYear(), new Date(m).getUTCMonth() + 1, 1)) months.push(m);
  const axis = months.map((ms) => `<text class="tick" x="${px(ms)}" y="${H - 8}" text-anchor="middle">${new Date(ms).toLocaleDateString("en-GB", { month: "short", timeZone: "UTC" }).replace("Sept", "Sep")}</text>`).join("");

  // lines break at days without a saved value; a lone point becomes a dot
  const lines = series.map((s, n) => {
    let d = "", dots = "", run = 0;
    s.values.forEach((v, i) => {
      if (v == null) { run = 0; return; }
      if (!run && s.values[i + 1] == null) dots += `<circle cx="${px(times[i])}" cy="${py(v)}" r="2"/>`;
      d += `${run ? "L" : "M"}${px(times[i]).toFixed(1)} ${py(v).toFixed(1)}`;
      run++;
    });
    return `<g class="ln${n ? "" : " first"}" data-s="${n}" style="--c:${colors[n]}"><path d="${d}"/>${dots}</g>`;
  }).reverse().join("");

  // one hover column per saved day, carrying that day's values for the shared tooltip
  const hits = dates.map((iso, i) => {
    const x0 = i ? (px(times[i - 1]) + px(times[i])) / 2 : pad.l;
    const x1 = i < times.length - 1 ? (px(times[i]) + px(times[i + 1])) / 2 : W - pad.r;
    const rows = series.map((s, n) => [s, n]).filter(([s]) => s.values[i] != null).sort(([a], [b]) => b.values[i] - a.values[i]);
    const tip = `<b>${dayText(iso, { weekday: "short", day: "numeric", month: "short" })}</b>${rows.map(([s, n]) => `<br><i class="tip-sw" style="background:${colors[n]}"></i>${esc(s.label)} <b>${shown(s.values[i], unit)}</b>`).join("")}`;
    return `<rect class="hit" x="${x0.toFixed(1)}" y="${pad.t}" width="${(x1 - x0).toFixed(1)}" height="${H - pad.t - pad.b}" data-tip="${esc(tip)}"/>`;
  }).join("");

  const last = (s) => s.values.findLast((v) => v != null);
  const aria = `${title} from ${dayText(dates[0], { day: "numeric", month: "short" })} to ${dayText(dates.at(-1), { day: "numeric", month: "short" })}: ${series.map((s) => `${s.label} ${shown(last(s), unit)} now`).join(", ")}. The evidence table lists the quoted values.`;
  const legend = `<ul class="race-legend">${series.map((s, n) => `<li class="${n ? "" : "first"}" data-s="${n}" tabindex="0"><i class="sw" style="background:${colors[n]}"></i><span>${esc(s.label)}</span> <b>${shown(last(s), unit)}</b></li>`).join("")}</ul>`;
  return `<div class="race-chart"><svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${esc(aria)}">${grid}${axis}${lines}${hits}</svg></div>${legend}`;
}
