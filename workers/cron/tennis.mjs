// ESPN can omit qualifiers or list only the main draw's dates. Poll both official
// ASB Classic qualifying weekends even before Auckland enters the stored index.
// These are refresh windows only: never add them to the data or infer match times.
// https://www.asbclassic.co.nz/en/information/frequently-asked-questions
const qualifyingWindows = [
  { tz: "Pacific/Auckland", level: "250", start: "2027-01-02", end: "2027-01-03" },
  { tz: "Pacific/Auckland", level: "250", start: "2027-01-09", end: "2027-01-10" },
];

// When a tennis refresh is due, from the stored index's tournament dates and time zones.
// Half-hour ticks; local 08:00-23:00, hourly for a Slam or 1000, every three hours otherwise;
// 06:00 UTC once a day when nothing is on.
export function tennisDue({ tours }, tick) {
  let active = false;
  for (const { tz, start, end, level } of [...tours.atp, ...tours.wta, ...qualifyingWindows]) {
    if (!tz || !start || !end) continue;
    const local = new Intl.DateTimeFormat("en-CA", {
      timeZone: tz, year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", hourCycle: "h23",
    }).formatToParts(tick);
    const { year, month, day, hour, minute } = Object.fromEntries(local.map(p => [p.type, p.value]));
    const date = `${year}-${month}-${day}`;
    if (date < start || date > end) continue;
    active = true;
    const every = ["grand_slam", "1000"].includes(level) ? 1 : 3;
    if (minute === "00" && Number(hour) >= 8 && (Number(hour) - 8) % every === 0) return true;
  }
  return !active && tick.getUTCHours() === 6 && tick.getUTCMinutes() === 0;
}
