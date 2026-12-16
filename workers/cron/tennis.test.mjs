import { strictEqual } from "node:assert";
import { test } from "node:test";
import { tennisDue } from "./tennis.mjs";

test("poll Auckland qualifying even before ESPN lists the draw", () => {
  const index = { tours: { atp: [], wta: [] } };
  const due = date => tennisDue(index, new Date(date + "T08:00:00+13:00"));
  strictEqual(due("2027-01-02"), true);
  strictEqual(due("2027-01-09"), true);
  strictEqual(due("2027-01-11"), false);
});
