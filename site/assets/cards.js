import { crestPath, num, pct, pct1, dec, xgBy, outcome, pick, utcDate } from "./core.js";

const SIZES = { portrait: [1080, 1350], landscape: [1200, 675] }, SITE = "floodlightstats.com";
const TOKENS = ["bg", "bulb-off", "rule", "rule-2", "ink", "ink-2", "dim", "amber", "amber-t", "red", "green", "green-t", "draw", "sign", "mono"];
const KINDS = [["called", "Called", "green"], ["draw", "Draw", "draw"], ["upset", "Upset", "red"]];
const builders = {};

export const cardChips = (kind, what) => `<div class="card-dl" role="group" aria-label="Download ${what} card"><span class="card-dl-lbl" aria-hidden="true">Download card</span>${Object.entries(SIZES).map(([sz, [w, h]]) => `<button type="button" class="chip" data-card="${kind}" data-size="${sz}" aria-label="Download ${what} card, ${sz}, ${w} by ${h} PNG">${sz === "portrait" ? "Portrait" : "Landscape"}</button>`).join("")}</div>`;
export const offerCard = (kind, build) => { builders[kind] = build; };
export const fileName = (...parts) => ["floodlight", ...parts].join("-").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9-]+/g, "-").replace(/-+/g, "-");

document.addEventListener("click", async (e) => {
  const b = e.target.closest("button[data-card]");
  if (!b || !builders[b.dataset.card] || b.getAttribute("aria-busy") === "true") return;
  b.setAttribute("aria-busy", "true");
  try {
    const card = builders[b.dataset.card](), blob = await draw(card, b.dataset.size), a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = `${card.file}-${b.dataset.size}.png`;
    document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 10000);
  } catch (err) { console.error(`Card not drawn: ${err.message}`); } finally { b.removeAttribute("aria-busy"); }
});

const OUT = (m) => [`${m.home} win`, "Draw", `${m.away} win`];
const kDay = (iso) => utcDate(iso, { weekday: "long", day: "numeric", month: "long" });
const kTime = (iso) => `${new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: "UTC" })} UTC`;
const pair = (p, d) => `${dec(p[0], d)}–${dec(p[1], d)}`;

function onChances([a, b]) {
  const pois = (m) => { const p = [Math.exp(-m)]; for (let k = 1; k <= 15; k++) p.push((p[k - 1] * m) / k); return p; };
  const [ph, pa] = [pois(a), pois(b)], r = [0, 0, 0];
  ph.forEach((x, i) => pa.forEach((y, j) => { r[i > j ? 0 : i === j ? 1 : 2] += x * y; }));
  const tot = r[0] + r[1] + r[2];
  return r.map((x) => x / tot);
}

export function matchCard(m, o) {
  const labels = OUT(m), crests = [m.home_id, m.away_id], made = note(`${m.score && !m.published ? "Reconstructed" : "Forecast made"} ${utcDate(m.at)}, ${kTime(m.at)}.`);
  if (o.mode !== "after") {
    const [race, range] = (o.stake || "").split(": ");
    return {
      file: fileName(m.home, m.away, m.kickoff.slice(0, 10), "preview"), legend: o.legend, crests,
      hero: [text(`${o.pending ? `${o.pending} · was set for ` : ""}${kDay(m.kickoff)} · ${kTime(m.kickoff)}`, { center: true, caps: true }), teams(m), chances(m.p)],
      detail: [heading("Likeliest scores"), rows(m.top.slice(0, 3).map(([h, a, p]) => [`${h}–${a}`, pct1(p)])), rows([["Expected goals", pair(m.exp, 1)]]), range ? tag(race, `${range} by result`) : null, made],
      sources: "Fixtures: football-data.org · xG: Understat, ESPN · Forecast: Floodlight model",
    };
  }
  const actual = outcome(m.score), hit = pick(m.p) === actual, [word, clause] = (o.verdict || (hit ? "Called" : "Missed")).split("; ");
  return {
    file: fileName(m.home, m.away, m.kickoff.slice(0, 10), "full-time"), legend: o.legend, crests,
    hero: [text(`Full time · ${kDay(m.kickoff)}`, { center: true, caps: true }), teams(m), numeral("", [[`${m.score[0]}–${m.score[1]}`]])],
    detail: [
      heading(`Our forecast · ${m.published ? "published before kickoff" : "reconstructed"}`), bulbs(m.p, labels, actual),
      lamp(hit, word, clause || ""), rows([["Expected goals", pair(m.exp, 1)]]),
      ...(m.xg ? [heading("From match xG"), bulbs(m.xg_p || onChances(m.xg), labels, -1, true), rows([[`xG (${xgBy(m)})`, pair(m.xg, 2)]])] : []),
      m.published ? made : note("Uses only results from before match day."),
    ],
    sources: `Results: football-data.org${m.xg ? ` · xG: ${xgBy(m)}` : ""} · Forecast: Floodlight model`,
  };
}

export function roundCard(games, { day, scope }) {
  const rs = games.map((m) => { const actual = outcome(m.score); return { m, actual, given: m.p[actual], kind: pick(m.p) === actual ? "called" : actual === 1 ? "draw" : "upset" }; });
  const n = rs.length, cnt = (k) => rs.filter((r) => r.kind === k).length, rated = rs.filter((r) => r.m.elo);
  const ll = (ls, k) => ls.reduce((t, r) => t - Math.log(Math.max(1e-12, r.m[k][r.actual])), 0) / ls.length;
  const [model, elo] = rated.length ? [ll(rated, "p"), ll(rated, "elo")] : [ll(rs, "p"), null];
  const best = rs.reduce((a, b) => (b.given > a.given ? b : a)), upsets = rs.filter((r) => r.kind === "upset"), worst = upsets.length ? upsets.reduce((a, b) => (b.given < a.given ? b : a)) : null;
  const pub = rs.filter((r) => r.m.published).length, said = (r) => `We gave ${[r.m.home, "the draw", r.m.away][r.actual]} ${pct1(r.given)}`;
  return {
    file: fileName(day.key, scope, "round"), legend: `How we did · ${scope}`, crests: [best, worst].filter(Boolean).flatMap((r) => [r.m.home_id, r.m.away_id]),
    hero: [text(day.label, { center: true, caps: true }), numeral("Called", [[cnt("called")], [`/${n}`, 0.45, false, "ink-2"]]), dots(rs.map((r) => r.kind))],
    detail: [
      heading("Log loss · lower is better"), rows([["Floodlight", dec(model, 3), elo != null && model <= elo], ...(elo != null ? [["Elo", dec(elo, 3), elo < model]] : []), ["Equal chances", "1.099"]]),
      game("Best call", best.m, said(best)), worst ? game("Biggest upset", worst.m, said(worst)) : cnt("draw") ? text("No upsets: every miss was a draw.", { size: 24 }) : null,
      note(`${pub === n ? "Forecasts published before kickoff." : pub ? `${pub} of ${n} forecasts published before kickoff, the rest reconstructed.` : "Forecasts reconstructed from results before match day."}${rated.length && rated.length < n ? ` Log loss covers the ${rated.length} games with an Elo forecast.` : ""}`),
    ],
    sources: "Results: football-data.org · Forecasts: Floodlight model and its Elo ratings",
  };
}

export function raceCard({ name, slug, date, runs, since, races }) {
  const [first] = races, lead = first.rows[0], arrows = since && races.some((r) => r.rows.some(swung));
  return {
    file: fileName(slug, date, "race"), legend: `${name} · The race`, crests: races.flatMap((r) => r.rows.map((x) => x.id)),
    hero: [text(`${date} · ${runs}`, { center: true, caps: true }), lead ? numeral(`${lead.name} · ${first.label}`, [[num(lead.now)], ["%", 0.3, true]], first.red ? "red" : "amber") : null, heading(first.label), race(first, arrows)],
    detail: [...races.slice(1).flatMap((r) => [heading(r.label), race(r, arrows)]), arrows ? note(`Arrows show changes of 3 points or more since ${since}.`) : null],
    sources: "Results: football-data.org · xG: Understat, ESPN · Chances: Floodlight model",
  };
}

let ctx, T, S;
const image = (src) => new Promise((ok) => { if (!src) return ok(null); const img = new Image(); img.onload = () => ok(img); img.onerror = () => ok(null); img.src = src; });

async function draw(card, size) {
  const [W, H] = SIZES[size], css = getComputedStyle(document.documentElement);
  T = Object.fromEntries(TOKENS.map((k) => [k, css.getPropertyValue(`--${k}`).trim()]));
  await Promise.all([...["800", "900"].map((w) => document.fonts.load(`${w} 40px ${T.sign}`)), ...["400", "700"].map((w) => document.fonts.load(`${w} 20px ${T.mono}`))]).catch(() => {});
  await document.fonts.ready;
  S = new Map(await Promise.all([...new Set(card.crests)].map(async (id) => [id, await image(crestPath(id))])));
  const canvas = Object.assign(document.createElement("canvas"), { width: W, height: H });
  ctx = canvas.getContext("2d");
  const portrait = H > W, s = portrait ? 1 : 0.6, pad = portrait ? 64 : 40, foot = portrait ? 120 : 80;
  ctx.fillStyle = T.bg; ctx.fillRect(0, 0, W, H);
  const box = { x: pad, y: pad, w: W - 2 * pad, h: H - 2 * pad - foot };
  ctx.strokeStyle = T.rule; ctx.lineWidth = 2; ctx.strokeRect(box.x, box.y, box.w, box.h);
  const lo = { size: 28 * s, weight: 800, sign: true, track: 0.2, caps: true, color: "ink-2", max: box.w - 120 * s };
  ctx.fillStyle = T.bg; ctx.fillRect(box.x + 26 * s, box.y - 20 * s, fit(card.legend.toUpperCase(), lo).width + 32 * s, 40 * s);
  put(card.legend, box.x + 42 * s, box.y + 10 * s, lo);
  const inner = { x: box.x + 44 * s, y: box.y + 52 * s, w: box.w - 88 * s, h: box.h - 92 * s };
  if (portrait) column([...card.hero, ...card.detail], inner, s);
  else {
    const gap = 64, w = (inner.w - gap) / 2;
    column(card.hero, { ...inner, w }, s); column(card.detail, { ...inner, x: inner.x + w + gap, w }, s);
    line(inner.x + w + gap / 2, inner.y, inner.x + w + gap / 2, inner.y + inner.h, T["rule-2"]);
  }
  const fx = pad, fy = box.y + box.h + 30 * s, m = 44 * s, r = (1.6 / 16) * m;
  [[4, 4], [8, 4], [12, 4], [12, 8], [8, 12]].forEach(([cx, cy]) => circle(fx + (cx / 16) * m, fy + (cy / 16) * m, r, T.amber));
  [[4, 8], [8, 8], [4, 12], [12, 12]].forEach(([cx, cy]) => circle(fx + (cx / 16) * m, fy + (cy / 16) * m, r, T.rule));
  const mark = put("Floodlight", fx + m + 14 * s, fy + m * 0.86, { size: 42 * s, weight: 900, sign: true, track: 0.04, caps: true, max: box.w * 0.4 });
  put(SITE, fx + box.w, fy + m * 0.8, { size: 24 * s, weight: 500, color: "amber-t", align: "right", max: box.w - m - mark - 60 * s });
  put(card.sources, fx, fy + m + 44 * s, { size: 20 * s, color: "dim", max: box.w });
  return new Promise((ok, fail) => canvas.toBlob((b) => (b ? ok(b) : fail(new Error("empty canvas"))), "image/png"));
}

function column(blocks, { x, y, w, h }, s) {
  blocks = blocks.filter(Boolean);
  // A heading sits closer to what it names than to the block above it.
  const gap = 30, after = blocks.map((b, i) => (i === blocks.length - 1 ? 0 : b.tight ? 0.3 : 1)), gaps = after.reduce((a, b) => a + b, 0);
  const need = (k) => blocks.reduce((t, b) => t + b.h(w, k), 0) + gap * k * gaps;
  for (let i = 0; i < 4 && need(s) > h; i++) s *= (h / need(s)) * 0.99;
  const hs = blocks.map((b) => b.h(w, s)), sum = hs.reduce((a, b) => a + b, 0);
  const spread = gaps ? Math.min(gap * s * 2.2, (h - sum) / gaps) : 0;
  let at = y + Math.max(0, (h - sum - spread * gaps) / 2);
  blocks.forEach((b, i) => { b.draw(x, at, w, s); at += hs[i] + spread * after[i]; });
}

function fit(str, { size, weight = 400, sign = false, track = 0, max = Infinity }) {
  str = String(str);
  const set = (px) => { ctx.font = `${weight} ${px}px ${sign ? T.sign : T.mono}`; if ("letterSpacing" in ctx) ctx.letterSpacing = `${track * px}px`; };
  let px = size; set(px);
  while (ctx.measureText(str).width > max && px > size * 0.6) set(px *= 0.96);
  if (ctx.measureText(str).width > max) { while (str.length > 1 && ctx.measureText(`${str}…`).width > max) str = str.slice(0, -1); str = `${str.trimEnd()}…`; }
  return { str, width: ctx.measureText(str).width };
}
function put(str, x, y, o) {
  const f = fit(o.caps ? String(str).toUpperCase() : str, o);
  ctx.fillStyle = T[o.color || "ink"]; ctx.textAlign = o.align || "left"; ctx.textBaseline = "alphabetic"; ctx.fillText(f.str, x, y);
  return f.width;
}
function line(x1, y1, x2, y2, color, w = 2) { ctx.strokeStyle = color; ctx.lineWidth = w; ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke(); }
function circle(x, y, r, color, glow = 0) {
  ctx.save(); if (glow && document.documentElement.dataset.theme !== "light") { ctx.shadowColor = color; ctx.shadowBlur = glow; }
  ctx.fillStyle = color; ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fill(); ctx.restore();
}
function crest(id, x, y, size) {
  const img = S.get(id); if (!img) return;
  const [w, h] = img.naturalWidth && img.naturalHeight ? [img.naturalWidth, img.naturalHeight] : [1, 1], k = size / Math.max(w, h);
  ctx.drawImage(img, x + (size - w * k) / 2, y + (size - h * k) / 2, w * k, h * k);
}
function bulbColor(p, top) {
  const t = Math.min(1, Math.pow(Math.max(0, p) / top, 0.9));
  if (t < 0.02) return T["bulb-off"];
  const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16)), [a, b] = [rgb(T.amber), rgb(T["bulb-off"])];
  return `rgb(${a.map((v, i) => Math.round(v * t + b[i] * (1 - t))).join(",")})`;
}
const text = (str, { size = 26, color = "ink-2", center = false, caps = false } = {}) => ({
  h: (w, s) => size * s * 1.4,
  draw: (x, y, w, s) => put(str, center ? x + w / 2 : x, y + size * s, { size: size * s, color, caps, align: center ? "center" : "left", max: w, track: caps ? 0.06 : 0 }),
});
function note(str, size = 21) {
  const lines = (w, s) => {
    ctx.font = `400 ${size * s}px ${T.mono}`; if ("letterSpacing" in ctx) ctx.letterSpacing = "0px";
    return str.split(" ").reduce((out, wd) => { const last = out.at(-1); if (last && ctx.measureText(`${last} ${wd}`).width <= w) out[out.length - 1] = `${last} ${wd}`; else out.push(wd); return out; }, []);
  };
  return { h: (w, s) => lines(w, s).length * size * s * 1.5, draw: (x, y, w, s) => lines(w, s).forEach((l, i) => put(l, x, y + size * s * (1.1 + 1.5 * i), { size: size * s, color: "dim", max: w })) };
}
const heading = (str) => ({ tight: true, h: (w, s) => 46 * s, draw(x, y, w, s) { const wd = put(str, x, y + 30 * s, { size: 26 * s, weight: 800, sign: true, track: 0.2, caps: true, color: "ink-2", max: w - 40 * s }); line(x + wd + 14 * s, y + 21 * s, x + w, y + 21 * s, T.rule); } });
const teams = (m) => ({
  h: (w, s) => 226 * s,
  draw(x, y, w, s) {
    const half = (w - 70 * s) / 2;
    [[m.home_id, m.home, x + half / 2], [m.away_id, m.away, x + w - half / 2]].forEach(([id, nm, cx]) => { crest(id, cx - 75 * s, y, 150 * s); put(nm, cx, y + 216 * s, { size: 56 * s, weight: 900, sign: true, caps: true, align: "center", max: half }); });
    put("v", x + w / 2, y + 89 * s, { size: 40 * s, weight: 800, sign: true, caps: true, color: "dim", align: "center" });
  },
});
const numeral = (label, parts, color = "amber") => ({
  h: (w, s) => (label ? 275 : 230) * s,
  draw(x, y, w, s) {
    if (!label) y -= 45 * s;
    put(label, x + w / 2, y + 30 * s, { size: 30 * s, weight: 800, sign: true, track: 0.2, caps: true, color: "ink-2", align: "center", max: w });
    const widths = (px) => parts.map(([t, k = 1]) => fit(t, { size: px * k, weight: 900, sign: true }).width);
    let px = 250 * s; const tot = widths(px).reduce((a, b) => a + b, 0); if (tot > w) px *= w / tot;
    const ws = widths(px); let at = x + (w - ws.reduce((a, b) => a + b, 0)) / 2; const base = y + 255 * s;
    parts.forEach(([t, k = 1, raised = false, c = color], i) => { put(t, at, raised ? base - px * 0.5 : base, { size: px * k, weight: 900, sign: true, color: c }); at += ws[i]; });
  },
});
const chances = (p) => ({
  h: (w, s) => 202 * s,
  draw(x, y, w, s) {
    const cw = w / 3;
    p.forEach((v, i) => {
      const cx = x + cw * (i + .5);
      put(["Home win", "Draw", "Away win"][i], cx, y + 34 * s, { size: 29 * s, weight: 800, sign: true, track: .12, caps: true, color: "dim", align: "center" });
      put(pct1(v), cx, y + 184 * s, { size: 136 * s, weight: 900, sign: true, color: v === Math.max(...p) ? "amber" : "ink-2", align: "center", max: cw - 44 * s });
    });
  },
});
const bulbs = (p, labels, actual = -1, plain = false) => ({
  h: (w, s) => (plain ? 110 : 150) * s,
  draw(x, y, w, s) {
    const top = Math.max(...p), cw = w / 3;
    p.forEach((v, i) => {
      const cx = x + cw * i + cw / 2;
      if (i === actual) line(x + cw * i + 6 * s, y + 149 * s, x + cw * (i + 1) - 6 * s, y + 149 * s, T["ink-2"]);
      if (!plain) circle(cx, y + 34 * s, 18 * s, bulbColor(v, top));
      put(pct1(v), cx, y + (plain ? 56 : 102) * s, { size: 44 * s, weight: 700, color: v === top && !plain ? "ink" : "ink-2", align: "center", max: cw - 20 * s });
      put(labels[i], cx, y + (plain ? 94 : 134) * s, { size: 22 * s, weight: 800, sign: true, track: 0.12, caps: true, color: "dim", align: "center", max: cw - 40 * s });
    });
  },
});
const rows = (list) => ({
  h: (w, s) => list.length * 58 * s,
  draw(x, y, w, s) { list.forEach(([l, v, lit], i) => { const ry = y + i * 58 * s; put(l, x, ry + 38 * s, { size: 24 * s, color: "ink-2", max: w * 0.64 }); put(v, x + w, ry + 38 * s, { size: 28 * s, weight: 700, color: lit ? "amber" : "ink", align: "right", max: w * 0.34 }); line(x, ry + 57 * s, x + w, ry + 57 * s, T["rule-2"]); }); },
});
const tag = (word, detail) => ({
  h: (w, s) => 56 * s,
  draw(x, y, w, s) {
    const o = { size: 24 * s, weight: 800, sign: true, track: 0.14, caps: true, color: "ink-2" }, wd = fit(word.toUpperCase(), o).width;
    ctx.strokeStyle = T.rule; ctx.lineWidth = 2; ctx.strokeRect(x, y + 6 * s, wd + 24 * s, 42 * s);
    put(word, x + 12 * s, y + 36 * s, o); put(detail, x + wd + 44 * s, y + 36 * s, { size: 24 * s, color: "ink-2", max: w - wd - 44 * s });
  },
});
const lamp = (hit, word, detail) => ({
  h: (w, s) => 54 * s,
  draw(x, y, w, s) {
    circle(x + 10 * s, y + 26 * s, 10 * s, hit ? T.green : T.red, 14 * s);
    const wd = put(word, x + 34 * s, y + 38 * s, { size: 34 * s, weight: 800, sign: true, track: 0.14, caps: true, color: hit ? "green-t" : "red" });
    put(detail, x + 56 * s + wd, y + 37 * s, { size: 24 * s, color: "ink-2", max: w - wd - 60 * s });
  },
});
function dots(kinds) {
  const step = 46, per = (w, s) => Math.max(1, Math.floor(w / (step * s))), lines = (w, s) => Math.ceil(kinds.length / per(w, s));
  return {
    h: (w, s) => (lines(w, s) * step + 48) * s,
    draw(x, y, w, s) {
      const n = per(w, s), across = Math.min(n, kinds.length) * step * s;
      kinds.forEach((k, i) => circle(x + (w - across) / 2 + ((i % n) + 0.5) * step * s, y + (Math.floor(i / n) + 0.5) * step * s, 15 * s, T[KINDS.find(([kk]) => kk === k)[2]], 10 * s));
      const key = KINDS.map(([k, wd]) => [wd, kinds.filter((x) => x === k).length, k]), ky = y + (lines(w, s) * step + 36) * s;
      const o = { size: 22 * s, weight: 800, sign: true, track: 0.14, caps: true, color: "ink-2" };
      const ws = key.map(([wd, c]) => fit(`${wd} ${c}`.toUpperCase(), o).width + 26 * s);
      let at = x + (w - ws.reduce((a, b) => a + b, 0) - 30 * s * (key.length - 1)) / 2;
      key.forEach(([wd, c, k], i) => { circle(at + 8 * s, ky - 8 * s, 8 * s, T[KINDS.find(([kk]) => kk === k)[2]]); put(`${wd} ${c}`, at + 24 * s, ky, o); at += ws[i] + 30 * s; });
    },
  };
}
const game = (label, m, detail) => ({
  h: (w, s) => 136 * s,
  draw(x, y, w, s) {
    put(label, x, y + 24 * s, { size: 24 * s, weight: 800, sign: true, track: 0.2, caps: true, color: "dim", max: w });
    const c = 40 * s; crest(m.home_id, x, y + 38 * s, c);
    const wd = put(`${m.home} ${m.score[0]}–${m.score[1]} ${m.away}`, x + c + 14 * s, y + 72 * s, { size: 38 * s, weight: 800, sign: true, caps: true, max: w - 2 * c - 40 * s });
    crest(m.away_id, x + c + 26 * s + wd, y + 38 * s, c); put(detail, x, y + 118 * s, { size: 24 * s, color: "ink-2", max: w });
  },
});
const swung = (t) => t.d != null && Math.abs(t.d) >= 3;
const race = (r, arrows) => ({
  h: (w, s) => Math.max(1, r.rows.length) * 56 * s,
  draw(x, y, w, s) {
    if (!r.rows.length) return put(r.empty, x, y + 36 * s, { size: 24 * s, color: "dim", max: w });
    r.rows.forEach((t, i) => {
      const ry = y + i * 56 * s;
      crest(t.id, x, ry + 8 * s, 38 * s);
      put(t.name, x + 54 * s, ry + 40 * s, { size: 34 * s, weight: 800, sign: true, caps: true, max: w - 304 * s });
      put(pct(t.now), x + w - (arrows ? 130 * s : 0), ry + 40 * s, { size: 30 * s, weight: 700, align: "right", color: i || r.place ? "ink" : r.red ? "red" : "amber" });
      if (arrows && swung(t)) {
        const col = (t.d > 0) !== r.red ? "green-t" : "red", up = t.d > 0, sz = 16 * s;
        const tx = x + w - put(String(Math.abs(t.d)), x + w, ry + 39 * s, { size: 26 * s, weight: 700, align: "right", color: col }) - sz * 1.15 - 8 * s, ty = ry + 38 * s;
        ctx.fillStyle = T[col]; ctx.beginPath(); ctx.moveTo(tx, up ? ty : ty - sz); ctx.lineTo(tx + sz * 1.15, up ? ty : ty - sz); ctx.lineTo(tx + sz * 0.575, up ? ty - sz : ty); ctx.fill();
      } else if (arrows) put("–", x + w, ry + 39 * s, { size: 26 * s, align: "right", color: "dim" });
      line(x, ry + 55 * s, x + w, ry + 55 * s, T["rule-2"]);
    });
  },
});
