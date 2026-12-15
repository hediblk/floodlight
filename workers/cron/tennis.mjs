// Planning only. Not imported by the production entrypoint, and no triggers
// change. Evaluate at scheduled time, not the Worker's eventual wake time.
export function tennisDue({ tours }, tick) {
  let active = false;
  for (const { tz, start, end, level } of [...tours.atp, ...tours.wta]) {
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
