import { deepStrictEqual } from "node:assert/strict";
import { test } from "node:test";
import worker from "./index.js";
import { tennisDue } from "./tennis.mjs";

const empty = { tours: { atp: [], wta: [] } };
const asb = { tz: "Pacific/Auckland", level: "250", start: "2027-01-04", end: "2027-01-17" };
const indexed = { tours: { atp: [asb], wta: [asb] } };

function ticks(index, date) {
  const midnight = Date.parse(date + "T00:00:00+13:00");
  return Array.from({ length: 48 }, (_, i) => new Date(midnight + i * 1_800_000))
    .filter(tick => tennisDue(index, tick))
    .map(tick => tick.toISOString().slice(11, 16));
}

test("qualifying runs on Auckland local dates with or without an ASB entry", () => {
  for (const date of ["2027-01-02", "2027-01-03", "2027-01-09", "2027-01-10"]) {
    for (const index of [empty, indexed]) {
      deepStrictEqual(ticks(index, date), ["19:00", "22:00", "01:00", "04:00", "07:00", "10:00"]);
    }
  }
  for (const date of ["2027-01-01", "2027-01-04", "2027-01-08", "2027-01-11", "2028-01-02"]) {
    deepStrictEqual(ticks(empty, date), ["06:00"]);
  }
});

test("one tennis dispatch per due tick, none before bootstrap, football independent", async t => {
  const calls = [];
  let bootstrapped = false;
  t.mock.method(globalThis, "fetch", async (url, options) => {
    if (options.method === "POST") {
      calls.push(new URL(url).pathname.split("/").at(-2));
      return new Response(null, { status: 204 });
    }
    return bootstrapped ? Response.json(indexed) : new Response(null, { status: 404 });
  });
  const tick = cron => worker.scheduled({ cron, scheduledTime: Date.parse("2027-01-09T01:00:00Z") }, {});
  await tick("*/30 * * * *");
  await tick("0 1 * * *");
  deepStrictEqual(calls, ["site.yml"]);
  bootstrapped = true;
  await tick("*/30 * * * *");
  deepStrictEqual(calls, ["site.yml", "tennis.yml"]);
});
