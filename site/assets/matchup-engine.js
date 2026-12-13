const LOG_FACT = [0];
const logFact = (k) => { for (let i = LOG_FACT.length; i <= k; i++) LOG_FACT[i] = LOG_FACT[i - 1] + Math.log(i); return LOG_FACT[k]; };
const poissonPmf = (rate, k) => Math.exp(k * Math.log(rate) - rate - logFact(k));
const shape = (engine) => engine.goal_shape || { shrink: 1, trials: null };
const goalCell = (i, j) => 4 * (i > j ? 0 : i === j ? 1 : 2) + 2 * (i + j >= 3) + (i > 0 && j > 0 ? 1 : 0);
const CELLS = [...Array(12).keys()];
const GOAL_GROUPS = [CELLS.filter((c) => c & 2), CELLS.filter((c) => !(c & 2)), CELLS.filter((c) => c & 1), CELLS.filter((c) => !(c & 1))];

export const NO_TWEAKS = Object.freeze({ clubs: {}, home: 1, pens: 0.5 });
export const isTweaked = (t) => t.home !== 1 || t.pens !== 0.5 || Object.values(t.clubs).some((c) => c.attack || c.defense);

export function rates(engine, home, away, { neutral = false, tweaks = NO_TWEAKS } = {}) {
  const h = engine.clubs[home] || { attack: 0, defense: 0 }, a = engine.clubs[away] || { attack: 0, defense: 0 };
  const advantage = neutral ? 0 : engine.home_advantage * tweaks.home, clip = (x) => Math.min(15, Math.max(-15, x));
  const pull = (1 - shape(engine).shrink) * (h.attack + h.defense + a.attack + a.defense) / 2;
  let lh = Math.exp(clip(engine.intercept + advantage + h.attack + a.defense - pull));
  let la = Math.exp(clip(engine.intercept + a.attack + h.defense - pull));
  const th = tweaks.clubs[home] || {}, ta = tweaks.clubs[away] || {};
  lh *= (1 + (th.attack || 0)) * (1 - (ta.defense || 0));
  la *= (1 + (ta.attack || 0)) * (1 - (th.defense || 0));
  if (engine.rate_bounds) {
    const [lo, hi] = engine.rate_bounds;
    lh = Math.min(hi, Math.max(lo, lh)); la = Math.min(hi, Math.max(lo, la));
  }
  return [lh, la];
}

function goalProbs(mean, n, trials = null) {
  const m = Math.max(mean, 1e-9), q = trials ? Math.min(m / trials, 1 - 1e-12) : 0, log = [];
  for (let k = 0; k <= n; k++) {
    log.push(trials && k > trials ? -Infinity : trials ? logFact(trials) - logFact(k) - logFact(trials - k) + k * Math.log(q) + (trials - k) * Math.log1p(-q) : k * Math.log(m) - m - logFact(k));
  }
  const top = Math.max(...log), p = log.map((x) => Math.exp(x - top)), total = p.reduce((s, x) => s + x, 0);
  return p.map((x) => x / total);
}

export function scoreMatrix(lh, la, rho, n = 10, trials = null) {
  const hp = goalProbs(lh, n, trials), ap = goalProbs(la, n, trials), a = hp[1] / hp[0], b = ap[1] / ap[0];
  const tau = [[Math.max(0, 1 - a * b * rho), Math.max(0, 1 + a * rho)], [Math.max(0, 1 + b * rho), Math.max(0, 1 - rho)]];
  let m = hp.map((x, i) => ap.map((y, j) => x * y * (i < 2 && j < 2 ? tau[i][j] : 1)));
  let total = m.flat().reduce((s, x) => s + x, 0);
  if (total <= 0) { m = hp.map((x) => ap.map((y) => x * y)); total = m.flat().reduce((s, x) => s + x, 0); }
  return m.map((row) => row.map((x) => x / total));
}

export function outcomes(m) {
  let w = 0, d = 0, l = 0;
  m.forEach((row, i) => row.forEach((p, j) => { if (i > j) w += p; else if (i === j) d += p; else l += p; }));
  const total = w + d + l;
  return total > 0 ? [w / total, d / total, l / total] : [1 / 3, 1 / 3, 1 / 3];
}

export function eloProbs(engine, home, away, { neutral = false, tweaks = NO_TWEAKS } = {}) {
  const { home_advantage, draw_base, draw_scale } = engine.elo;
  const diff = (engine.clubs[home]?.elo ?? 1500) + (neutral ? 0 : home_advantage * tweaks.home) - (engine.clubs[away]?.elo ?? 1500);
  const two = 1 / (1 + 10 ** (-diff / 400));
  const draw = Math.min(0.35, Math.max(0.05, draw_base * Math.exp(-Math.abs(diff) / Math.max(draw_scale, 1e-6))));
  const p = [(1 - draw) * two, draw, (1 - draw) * (1 - two)], total = p[0] + p[1] + p[2];
  return total > 0 ? p.map((x) => x / total) : [1 / 3, 1 / 3, 1 / 3];
}

export function blend(main, elo, weights) {
  const total = weights.main + weights.elo, wm = weights.main / total, we = weights.elo / total;
  const log = (p) => Math.log(Math.min(1, Math.max(1e-12, p)));
  const p = main.map((x, k) => Math.exp(wm * log(x) + we * log(elo[k]))), sum = p[0] + p[1] + p[2];
  return p.map((x) => x / sum);
}

export function rescale(m, p) {
  const mass = [0, 0, 0];
  m.forEach((row, i) => row.forEach((x, j) => { mass[i > j ? 0 : i === j ? 1 : 2] += x; }));
  const out = m.map((row, i) => row.map((x, j) => x * (p[i > j ? 0 : i === j ? 1 : 2] / mass[i > j ? 0 : i === j ? 1 : 2])));
  const total = out.flat().reduce((s, x) => s + x, 0);
  return out.map((row) => row.map((x) => x / total));
}

export function game(engine, home, away, opts = {}) {
  const r = rates(engine, home, away, opts), m = scoreMatrix(r[0], r[1], engine.rho, engine.max_goals, shape(engine).trials);
  const p = blend(outcomes(m), eloProbs(engine, home, away, opts), engine.weights);
  return { p, rates: r, grid: rescale(m, p) };
}

export function difference(grid) {
  const n = grid.length - 1, out = new Array(2 * n + 1).fill(0);
  grid.forEach((row, i) => row.forEach((p, j) => { out[i - j + n] += p; }));
  return out;
}

function convolve(a, b) {
  const out = new Array(a.length + b.length - 1).fill(0);
  a.forEach((x, i) => b.forEach((y, j) => { out[i + j] += x * y; }));
  return out;
}

function extraTime([lh, la]) {
  let win = 0, level = 0, loss = 0;
  const hp = [], ap = [];
  for (let k = 0; k <= 60; k++) { hp.push(poissonPmf(lh / 3, k)); ap.push(poissonPmf(la / 3, k)); }
  hp.forEach((x, i) => ap.forEach((y, j) => { if (i > j) win += x * y; else if (i === j) level += x * y; else loss += x * y; }));
  return [win, level, loss];
}

export function tie(engine, team1, team2, { final = false, neutral = final, extra = true, secondHome = team1, firstLeg = null, tweaks = NO_TWEAKS } = {}) {
  const other = secondHome === team1 ? team2 : team1, legs = final ? [[team1, team2]] : [[other, secondHome], [secondHome, other]], games = [];
  let mass = [1], origin = 0;
  legs.forEach(([home, away], k) => {
    const sign = home === team1 ? 1 : -1, g = game(engine, home, away, { neutral: Array.isArray(neutral) ? neutral[k] : neutral, tweaks });
    games.push({ home, away, ...g });
    if (k === 0 && firstLeg && !final) { origin += (firstLeg[0] - firstLeg[1]) * sign; games[0].played = firstLeg; return; }
    const d = difference(g.grid);
    mass = convolve(mass, sign > 0 ? d : d.slice().reverse()); origin -= engine.max_goals;
  });
  const aggregate = new Map();
  let win = 0, level = 0, loss = 0;
  mass.forEach((p, i) => {
    const d = i + origin; aggregate.set(d, (aggregate.get(d) || 0) + p);
    if (d > 0) win += p; else if (d === 0) level += p; else loss += p;
  });
  const last = games.at(-1), [ew, el, eloss] = extra ? extraTime(last.rates) : [0, 1, 0], lastHome = last.home === team1;
  const etWin = lastHome ? ew : eloss, etLoss = lastHome ? eloss : ew, team1Pens = tweaks.pens;
  return {
    p: win + level * (etWin + el * team1Pens), aggregate, games, level,
    split: { team1: [win, level * etWin, level * el * team1Pens], team2: [loss, level * etLoss, level * el * (1 - team1Pens)] },
  };
}

function calibrate(p, c) {
  if (!c) return p;
  const q = Math.min(Math.max(p, 1e-9), 1 - 1e-9);
  return 1 / (1 + Math.exp(-(c.intercept + c.slope * Math.log(q / (1 - q)))));
}

export function rake(grid, calibration) {
  if (!calibration?.over_2_5 && !calibration?.btts) return grid;
  const mass = new Array(12).fill(0), sum = (q, g) => g.reduce((s, c) => s + q[c], 0);
  grid.forEach((row, i) => row.forEach((p, j) => { mass[goalCell(i, j)] += p; }));
  const [overCells, underCells, bothCells, notBothCells] = GOAL_GROUPS;
  const over = calibrate(sum(mass, overCells), calibration.over_2_5), both = calibrate(sum(mass, bothCells), calibration.btts);
  const steps = [[overCells, over], [underCells, 1 - over], [bothCells, both], [notBothCells, 1 - both], ...[[0, 1, 2, 3], [4, 5, 6, 7], [8, 9, 10, 11]].map((g) => [g, sum(mass, g)])];
  const q = mass.slice();
  for (let sweep = 0; sweep < 1000; sweep++) {
    for (const [group, target] of steps) { const total = sum(q, group); if (total > 0) for (const c of group) q[c] *= target / total; }
    if (Math.max(Math.abs(sum(q, overCells) - over), Math.abs(sum(q, bothCells) - both)) <= 1e-12) break;
  }
  const factor = q.map((x, c) => (mass[c] > 0 ? x / mass[c] : 0));
  const out = grid.map((row, i) => row.map((p, j) => p * factor[goalCell(i, j)])), total = out.flat().reduce((s, x) => s + x, 0);
  return out.map((row) => row.map((x) => x / total));
}

export function markets(grid) {
  let over = 0, btts = 0, eh = 0, ea = 0;
  const scores = [];
  grid.forEach((row, i) => row.forEach((p, j) => { if (i + j >= 3) over += p; if (i && j) btts += p; eh += i * p; ea += j * p; scores.push([i, j, p]); }));
  scores.sort((x, y) => y[2] - x[2]);
  return { over, btts, exp: [eh, ea], top: scores.slice(0, 5), clean: [grid.reduce((s, row) => s + row[0], 0), grid[0].reduce((s, p) => s + p, 0)] };
}

export function sampleScore(grid, rng = Math.random) {
  let u = rng();
  for (let i = 0; i < grid.length; i++) for (let j = 0; j < grid.length; j++) { u -= grid[i][j]; if (u <= 0) return [i, j]; }
  return [0, 0];
}

export function samplePoisson(rate, rng = Math.random) {
  let k = 0, p = Math.exp(-rate), s = p;
  const u = rng();
  while (u > s && k < 30) { k += 1; p *= rate / k; s += p; }
  return k;
}
