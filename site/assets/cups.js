import { game, tie, rake, markets } from "./matchup-engine.js";

const PENDING = { POSTPONED: 1, SUSPENDED: 1, CANCELLED: 1 };
const NEUTRAL_FINAL_CUPS = new Set([
  "supercopa-de-espana", "supercoppa-italiana", "fa-cup", "carabao-cup",
  "copa-del-rey", "coupe-de-france", "dfb-pokal", "europa-league", "conference-league", "fifa-club-world-cup",
]);
const DIRECT_PEN_CUPS = new Set(["community-shield", "trophee-des-champions", "german-supercup", "uefa-super-cup"]);
const TWO_LEG_SEMI_DIRECT_EARLY = new Set(["carabao-cup", "coppa-italia"]);

const normStage = (s) => (s || "").trim().toLowerCase();
export const isFinalStage = (s) => /^final$/i.test((s || "").trim());
export const isSemiStage = (s) => /semi-?finals?/i.test(s || "");
const isKoStage = (s) => /qual|play-?off|round of \d+|last \d+|quarter-?final|semi-?final|^final$/i.test((s || "").trim());
const isFinished = (m) => m.status === "FINISHED" && Array.isArray(m.score);
const canForecast = (m, now) => !m.score && m.status !== "IN_PLAY" && !PENDING[m.reported || m.status] && Date.parse(m.kickoff) > now;
const outcomeOf = ([h, a]) => (h > a ? 0 : h === a ? 1 : 2);
const sideKey = (id, name) => (id != null ? `id:${id}` : `nm:${(name || "").trim().toLowerCase()}`);
const ruleSummary = (extra, legs = 1) => `${legs === 2 ? "two legs · " : ""}${extra ? "extra time, then penalties" : "direct penalties"}`;

export function tieRule(comp, stage, compMatches = []) {
  if (/league phase|group/i.test(stage || "")) return null;
  const fin = isFinalStage(stage), semi = isSemiStage(stage);
  if (comp === "supercopa-de-espana") return { legs: 1, extra: false, finalMatch: fin };
  if (comp === "supercoppa-italiana") {
    // Lega Serie A 2026/27 §23.1 col B: two-team edition plays ET then pens; four-team edition goes straight to pens.
    return compMatches.some((x) => isSemiStage(x.stage))
      ? { legs: 1, extra: false, finalMatch: fin }
      : { legs: 1, extra: true, finalMatch: true };
  }
  if (DIRECT_PEN_CUPS.has(comp)) return { legs: 1, extra: false, finalMatch: true };
  if (comp === "fifa-intercontinental-cup") return { legs: 1, extra: true, finalMatch: !stage || fin };
  if (comp === "fifa-club-world-cup") return isKoStage(stage) ? { legs: 1, extra: true, finalMatch: fin } : null;
  if (comp === "fa-cup") return /qual/i.test(stage || "") ? null : { legs: 1, extra: true, finalMatch: fin };
  if (comp === "dfb-pokal") return { legs: 1, extra: true, finalMatch: fin };
  if (comp === "coupe-de-france") return { legs: 1, extra: fin, finalMatch: fin };
  if (comp === "copa-del-rey") return { legs: semi ? 2 : 1, extra: true, finalMatch: fin };
  if (TWO_LEG_SEMI_DIRECT_EARLY.has(comp)) return { legs: semi ? 2 : 1, extra: fin || semi, finalMatch: fin };
  if (comp === "europa-league" || comp === "conference-league") {
    return isKoStage(stage) ? { legs: fin ? 1 : 2, extra: true, finalMatch: fin } : null;
  }
  if (comp === "champions-league-qualifying") return { legs: 2, extra: true, finalMatch: false };
  return null;
}

export function pickEngine(home, away, neutral, matchups) {
  const europe = matchups?.engines?.europe;
  if (!home || !away || !europe?.clubs[home.slug] || !europe?.clubs[away.slug]) return null;
  const lg = !neutral && home.league && home.league === away.league ? matchups.engines[home.league] : null;
  return lg?.clubs[home.slug] && lg.clubs[away.slug] ? lg : europe;
}

function predict90(m, byId, matchups, now) {
  if (!canForecast(m, now)) return null;
  const home = byId.get(m.home_id), away = byId.get(m.away_id);
  const engine = pickEngine(home, away, Boolean(m.neutral), matchups);
  if (!engine || Date.parse(engine.generated_at) >= Date.parse(m.kickoff)) return null;
  const g = game(engine, home.slug, away.slug, { neutral: Boolean(m.neutral) });
  const raked = rake(g.grid, engine.goal_calibration || matchups.goal_calibration), mk = markets(raked);
  const fav = g.p.indexOf(Math.max(...g.p));
  let call = null;
  raked.forEach((row, i) => row.forEach((q, j) => { if (outcomeOf([i, j]) === fav && (!call || q > call[2])) call = [i, j, q]; }));
  return { p: g.p, exp: mk.exp, top: mk.top.slice(0, 4), call: call || mk.top[0], btts: mk.btts, o25: mk.over, at: engine.generated_at };
}

export function pairTwoLegs(compMatches, comp) {
  const buckets = new Map(), pairs = new Map();
  for (const m of compMatches) {
    if (m.status === "CANCELLED" || tieRule(comp, m.stage, compMatches)?.legs !== 2) continue;
    const k = `${normStage(m.stage)}|${[sideKey(m.home_id, m.home), sideKey(m.away_id, m.away)].sort().join("|")}`;
    (buckets.get(k) || buckets.set(k, []).get(k)).push(m);
  }
  for (const list of buckets.values()) {
    if (list.length !== 2) continue;
    const [a, b] = list.sort((x, y) => Date.parse(x.kickoff) - Date.parse(y.kickoff));
    if (Date.parse(a.kickoff) === Date.parse(b.kickoff)) continue;
    if (sideKey(a.home_id, a.home) !== sideKey(b.away_id, b.away) || sideKey(a.away_id, a.away) !== sideKey(b.home_id, b.home)) continue;
    pairs.set(a.id, list);
    pairs.set(b.id, list);
  }
  return pairs;
}

export function winnerOf(tieMatches) {
  if (!tieMatches.every(isFinished)) return null;
  const [m0, m1] = tieMatches;
  if (tieMatches.length === 1) {
    const [h, a] = m0.score;
    if (h !== a) return h > a ? { id: m0.home_id, name: m0.home } : { id: m0.away_id, name: m0.away };
    return Array.isArray(m0.pens) && m0.pens[0] !== m0.pens[1]
      ? (m0.pens[0] > m0.pens[1] ? { id: m0.home_id, name: m0.home } : { id: m0.away_id, name: m0.away }) : null;
  }
  const a1 = m0.score[0] + m1.score[1], a2 = m0.score[1] + m1.score[0];
  if (a1 !== a2) return a1 > a2 ? { id: m0.home_id, name: m0.home } : { id: m0.away_id, name: m0.away };
  return Array.isArray(m1.pens) && m1.pens[0] !== m1.pens[1]
    ? (m1.pens[0] > m1.pens[1] ? { id: m1.home_id, name: m1.home } : { id: m1.away_id, name: m1.away }) : null;
}

function makeKo(res, { flip = false, legs, extra, finalMatch, ruleText, shortRule, firstLeg = null, leg1Slugs = null }) {
  return {
    homeP: flip ? 1 - res.p : res.p,
    awayP: flip ? res.p : 1 - res.p,
    splitHome: flip ? res.split.team2 : res.split.team1,
    splitAway: flip ? res.split.team1 : res.split.team2,
    legs, extra, finalMatch, ruleText, shortRule, firstLeg, leg1Slugs,
  };
}

function buildTournament(compMeta, compMatches, enrichedById, pairs, byId, europe, now) {
  const comp = compMeta.slug;
  const nonCancelled = compMatches.filter((m) => m.status !== "CANCELLED");
  const active = nonCancelled.filter((m) => !isFinished(m));
  if (!active.length) return null;

  if (active.length === 1) {
    const m = enrichedById.get(active[0].id);
    if (tieRule(comp, m.stage, compMatches)?.finalMatch && m.ko) {
      const home = byId.get(m.home_id), away = byId.get(m.away_id);
      const contenders = [
        { id: home.id, slug: home.slug, name: home.name, trophy: m.ko.homeP, reg90: m.p[0], final: 1, inFinal: true, opp: away.name },
        { id: away.id, slug: away.slug, name: away.name, trophy: m.ko.awayP, reg90: m.p[2], final: 1, inFinal: true, opp: home.name },
      ].sort((a, b) => b.trophy - a.trophy);
      return {
        comp, label: compMeta.label, format: "final", nextKickoff: m.kickoff,
        rules: `${m.neutral ? "Neutral ground" : `At ${home.name}`} · ${ruleSummary(m.ko.extra)} (50/50 shootout)`,
        matches: [m], contenders,
      };
    }
  }

  if (!NEUTRAL_FINAL_CUPS.has(comp) || nonCancelled.some((m) => isFinalStage(m.stage)) || !active.every((m) => isSemiStage(m.stage))) return null;
  const semiMatches = nonCancelled.filter((m) => isSemiStage(m.stage));
  const sfRule = tieRule(comp, "Semifinals", compMatches), finalRule = tieRule(comp, "Final", compMatches);
  if (!sfRule || !finalRule) return null;

  const ties = [], seen = new Set();
  for (const raw of semiMatches) {
    if (seen.has(raw.id)) continue;
    if (sfRule.legs === 2) {
      const pair = pairs.get(raw.id);
      if (!pair) return null;
      pair.forEach((x) => seen.add(x.id));
      ties.push(pair);
    } else {
      seen.add(raw.id);
      ties.push([raw]);
    }
  }
  if (ties.length !== 2) return null;
  const sideKeys = new Set(ties.flatMap(([m0]) => [sideKey(m0.home_id, m0.home), sideKey(m0.away_id, m0.away)]));
  if (sideKeys.size !== 4) return null;

  const branches = [];
  for (const rawTie of ties) {
    if (rawTie.every(isFinished)) {
      const w = winnerOf(rawTie), club = w && byId.get(w.id);
      if (!club || !europe.clubs[club.slug]) return null;
      branches.push({ decided: true, raw: rawTie, dist: [{ club, p: 1, inFinal: true }] });
    } else {
      const matches = rawTie.map((x) => enrichedById.get(x.id));
      const nextLeg = matches.find((x) => canForecast(x, now) && x.ko);
      if (!nextLeg) return null;
      const h = byId.get(nextLeg.home_id), a = byId.get(nextLeg.away_id);
      if (!h || !a || !europe.clubs[h.slug] || !europe.clubs[a.slug] || Date.parse(europe.generated_at) >= Date.parse(nextLeg.kickoff)) return null;
      branches.push({ decided: false, raw: rawTie, matches, match: nextLeg, dist: [{ club: h, p: nextLeg.ko.homeP, inFinal: false }, { club: a, p: nextLeg.ko.awayP, inFinal: false }] });
    }
  }

  const upcomingMatches = branches.filter((b) => !b.decided).flatMap((b) => b.matches.filter((m) => canForecast(m, now)));
  if (!upcomingMatches.length) return null;
  const nextKickoff = upcomingMatches.map((m) => m.kickoff).sort()[0];

  const finalWin = new Map();
  for (const x of branches[0].dist) for (const y of branches[1].dist) {
    const p = tie(europe, x.club.slug, y.club.slug, { final: true, neutral: true, extra: finalRule.extra }).p;
    finalWin.set(`${x.club.id}:${y.club.id}`, p);
    finalWin.set(`${y.club.id}:${x.club.id}`, 1 - p);
  }

  const contenders = branches.flatMap((b, i) => b.dist.map((x) => ({
    id: x.club.id, slug: x.club.slug, name: x.club.name, final: x.p, inFinal: x.inFinal,
    trophy: x.p * branches[1 - i].dist.reduce((s, y) => s + y.p * finalWin.get(`${x.club.id}:${y.club.id}`), 0),
  }))).sort((a, b) => b.trophy - a.trophy);
  if (new Set(contenders.map((c) => c.id)).size !== contenders.length) return null;

  const sameRules = sfRule.extra === finalRule.extra && sfRule.legs === 1;
  const rules = sameRules
    ? `${semiMatches.every((m) => m.neutral) ? "Neutral ground" : "Neutral final"} · ${ruleSummary(finalRule.extra)} (50/50 shootout)`
    : `Semis: ${ruleSummary(sfRule.extra, sfRule.legs)} · Neutral final: ${ruleSummary(finalRule.extra)} (50/50 shootout)`;

  return { comp, label: compMeta.label, format: "semis", nextKickoff, rules, branches, matches: upcomingMatches, contenders };
}

export function enrichSchedule(sched, clubsList, matchups, now = Date.now()) {
  const comps = sched?.competitions || [];
  const rawMatches = sched?.matches || [];
  const europe = matchups?.engines?.europe;
  if (!europe) return { comps, matches: rawMatches.map((m) => ({ ...m, extra: true })), tournaments: [], tournamentsByClub: new Map() };

  const byId = new Map((clubsList || []).map((c) => [c.id, c]));
  const compMetaBySlug = new Map(comps.map((c) => [c.slug, c]));
  const isRated = (id) => { const c = byId.get(id); return Boolean(c && europe.clubs[c.slug]); };
  const byComp = new Map();
  for (const m of rawMatches) (byComp.get(m.comp) || byComp.set(m.comp, []).get(m.comp)).push(m);

  const enrichedById = new Map(), tournaments = [];
  for (const [comp, compMatches] of byComp) {
    const compMeta = compMetaBySlug.get(comp) || { slug: comp, label: comp, short: comp.slice(0, 4).toUpperCase() };
    const pairs = pairTwoLegs(compMatches, comp);

    for (const m of compMatches) {
      const pred = predict90(m, byId, matchups, now);
      const out = pred ? { ...m, ...pred, extra: true } : { ...m, extra: true };
      const rule = tieRule(comp, m.stage, compMatches);

      if (rule && canForecast(m, now)) {
        const home = byId.get(m.home_id), away = byId.get(m.away_id);
        if (!isRated(m.home_id) || !isRated(m.away_id)) {
          const missing = [!isRated(m.home_id) && m.home, !isRated(m.away_id) && m.away].filter(Boolean);
          out.trophyNote = `${rule.finalMatch ? "No match or trophy forecast" : "No forecast"}: ${missing.join(" and ")} ${missing.length > 1 ? "aren't" : "isn't"} in Floodlight's rated club pool.`;
        } else if (rule.legs === 1) {
          const neutral = Boolean(m.neutral), engine = pickEngine(home, away, neutral, matchups);
          if (engine && Date.parse(engine.generated_at) < Date.parse(m.kickoff)) {
            const res = tie(engine, home.slug, away.slug, { final: true, neutral, extra: rule.extra });
            out.ko = makeKo(res, {
              legs: 1, extra: rule.extra, finalMatch: rule.finalMatch,
              ruleText: rule.extra ? "Extra time, then penalties" : "Penalties if level after 90 min",
              shortRule: rule.extra ? "ET, then pens" : "direct pens",
            });
          }
        } else {
          const pair = pairs.get(m.id);
          if (!pair) {
            out.koNote = "Two-leg tie: progression needs both legs or the first-leg score.";
          } else {
            const [leg1, leg2] = pair, l1h = byId.get(leg1.home_id), l1a = byId.get(leg1.away_id);
            const legNeutral = [Boolean(leg1.neutral), Boolean(leg2.neutral)];
            const leg1Slugs = !legNeutral[0] && !legNeutral[1] ? [l1h.slug, l1a.slug] : null;
            // Two-leg ties use the European engine to match What if's two-leg mode.
            if (isFinished(leg1) && m.id === leg2.id && Date.parse(europe.generated_at) < Date.parse(leg2.kickoff)) {
              const res = tie(europe, l1h.slug, l1a.slug, { final: false, neutral: legNeutral, extra: rule.extra, secondHome: l1a.slug, firstLeg: leg1.score });
              out.ko = makeKo(res, {
                flip: true, legs: 2, extra: rule.extra, finalMatch: false, firstLeg: leg1.score, leg1Slugs,
                ruleText: `Aggregate after ${leg1.home} ${leg1.score[0]}–${leg1.score[1]} ${leg1.away} · ${ruleSummary(rule.extra)}`,
                shortRule: `agg after ${leg1.score[0]}–${leg1.score[1]}`,
              });
            } else if (canForecast(leg1, now) && canForecast(leg2, now) && Date.parse(europe.generated_at) < Date.parse(leg1.kickoff)) {
              const res = tie(europe, l1h.slug, l1a.slug, { final: false, neutral: legNeutral, extra: rule.extra, secondHome: l1a.slug, firstLeg: null });
              out.ko = makeKo(res, {
                flip: m.id === leg2.id, legs: 2, extra: rule.extra, finalMatch: false, leg1Slugs,
                ruleText: `Over two legs · ${leg2.neutral ? "neutral 2nd leg" : `2nd leg at ${leg2.home}`} · ${ruleSummary(rule.extra)}`,
                shortRule: "over two legs",
              });
            } else {
              out.koNote = "Two-leg tie: progression waits for the first-leg result.";
            }
          }
        }
      }
      enrichedById.set(m.id, out);
    }

    const tourney = buildTournament(compMeta, compMatches, enrichedById, pairs, byId, europe, now);
    if (tourney) {
      tournaments.push(tourney);
      const byClub = new Map(tourney.contenders.map((c) => [c.id, c]));
      const field = tourney.contenders.map(({ name, trophy }) => ({ name, trophy }));
      for (const m of tourney.matches) {
        if (!m.ko) continue;
        const hc = byClub.get(m.home_id), ac = byClub.get(m.away_id);
        if (hc && ac) m.ko.trophy = { home: hc.trophy, away: ac.trophy, label: tourney.label, contenders: field };
      }
    } else {
      const active = compMatches.filter((m) => !isFinished(m) && m.status !== "CANCELLED");
      const hasUnrated = active.some((x) => !isRated(x.home_id) || !isRated(x.away_id));
      for (const raw of active) {
        const out = enrichedById.get(raw.id);
        if (!out?.ko) continue;
        out.ko.trophyNote = hasUnrated
          ? `Trophy odds aren't available for the ${compMeta.label} while unrated clubs remain.`
          : `Trophy odds aren't available for the ${compMeta.label} until the remaining draw is set.`;
      }
    }
  }

  tournaments.sort((a, b) => a.nextKickoff.localeCompare(b.nextKickoff) || a.label.localeCompare(b.label));
  const tournamentsByClub = new Map();
  for (const t of tournaments) {
    for (const c of t.contenders) (tournamentsByClub.get(c.id) || tournamentsByClub.set(c.id, []).get(c.id)).push({ tournament: t, contender: c });
  }
  return { comps, matches: rawMatches.map((m) => enrichedById.get(m.id)), tournaments, tournamentsByClub };
}
