// Local browser preview of the Ask contract. No account, service or model is contacted.
const KEY = "floodlight.ask.stub";
const params = new URLSearchParams(location.search);
const scenario = params.get("askCase");
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const json = (value, status = 200) => Response.json(value, { status });
const problem = (error, status) => json({ error }, status);
const authProblem = (message, status) => json({ message }, status);
let failed = false;

const example = {
  lead: "Both of our models leaned the same way. The goal model on its own gave Arsenal {{43.5%}} and Elo {{42.7%}}, so the forecast settled at {{43.4%}}, expecting {{1.40}} Arsenal goals to Liverpool's {{1.07}}.",
  evidence: [
    { label: "Arsenal win · published", value: "43.4%", source: "p" },
    { label: "Goal model alone", value: "43.5%", source: "derived" },
    { label: "Elo alone", value: "42.7%", source: "elo" },
    { label: "Expected goals · forecast", value: "1.07 – 1.40", source: "exp" },
  ],
  tag: "exact",
  chart: {
    type: "bar", title: "Liverpool v Arsenal · forecast", unit: "%", x: ["Liverpool win", "Draw", "Arsenal win"],
    series: [{ label: "Forecast", values: [27.72, 28.89, 43.39], display: ["27.7%", "28.9%", "43.4%"] }],
  },
  follow_ups: ["How do 1.40 expected goals become 43%?", "How likely was the 0–1 that happened?"],
};

const history = {
  lead: "Arsenal's title chance rose from {{63%}} on 21 Aug to {{81%}} on 6 Dec, while Man City's fell.",
  evidence: [
    { label: "Arsenal · title chance on 21 Aug", value: "63%", source: "title" },
    { label: "Arsenal · title chance on 6 Dec", value: "81%", source: "title" },
  ],
  tag: "evidence",
  chart: {
    type: "line", title: "Premier League · title chance", unit: "%", x: ["2026-08-21", "2026-08-29", "2026-09-06", "2026-09-19", "2026-10-13", "2026-10-25", "2026-11-08", "2026-11-28", "2026-12-06", "2026-12-06"],
    series: [{label: "Arsenal", id: 57, values: [63, 56, 61, 65, 46, 60, 82, 79, 81, 81]}, {label: "Man City", id: 65, values: [25, 36, 34, 33, 51, 37, 14, 12, 14, 14]}, {label: "Liverpool", id: 64, values: [4.4, 3.2, 1.4, 0.6, 0.5, 1.2, 0.7, 3.9, 2.2, 2.2]}],
    note: "Each point is that day's saved forecast, rounded to whole percentages.",
  },
  follow_ups: ["Who could still catch Arsenal?"],
};

const method = {
  lead: "Floodlight draws results and scorelines for each remaining fixture, then ranks the clubs by the competition's rules. A club's title chance is the share of simulations it wins.",
  evidence: [], tag: "method",
  follow_ups: ["How are scorelines forecast?", "What does Elo add?"],
};

function stream(type, data) {
  const encoder = new TextEncoder();
  let timer;
  const body = new ReadableStream({
    start(controller) {
      controller.enqueue(encoder.encode(": preview\r\n\r\nevent: stat"));
      timer = setTimeout(() => {
        controller.enqueue(encoder.encode('us\r\ndata: {"text":"Reading saved forecasts…"}\r\n\r\n'));
        timer = setTimeout(() => {
          controller.enqueue(encoder.encode(`event: ${type}\ndata: ${JSON.stringify(data)}\n\n`));
          controller.close();
        }, 550);
      }, 250);
    },
    cancel() { clearTimeout(timer); },
  });
  return new Response(body, { headers: { "Content-Type": "text/event-stream" } });
}

export async function stubFetch(url, options) {
  const path = new URL(url, location.origin).pathname;
  if (path === "/health") {
    if (["wake", "wake_timeout"].includes(scenario) && !failed) {
      await wait(2000);
      failed = true;
      if (scenario === "wake_timeout") throw new Error();
    }
    return json({ ok: true });
  }
  const body = options.body && JSON.parse(options.body);
  if (path.endsWith("/otp")) {
    if (scenario === "auth_network" && !failed) { failed = true; throw new Error(); }
    if (scenario === "auth_rate" && !failed) { failed = true; return authProblem("Too many attempts", 429); }
    return body.email.startsWith("uninvited") ? authProblem("Signups not allowed", 422) : json({});
  }
  if (path.endsWith("/verify")) {
    if (["000000", "00000000"].includes(body.token)) return authProblem("Code expired", 403);
    if (!["123456", "12345678"].includes(body.token)) return authProblem("Wrong code", 403);
    return json({ access_token: "stub-verified" });
  }

  let chats = {};
  try { chats = JSON.parse(sessionStorage.getItem(KEY)) || {}; } catch { /* Storage is optional in preview. */ }
  const left = (turns) => ({ chat: 5 - turns.length, day: scenario === "few" ? 5 - turns.length : 40 - turns.length });
  if (path.startsWith("/conversations/")) {
    const id = path.split("/").at(-1);
    const turns = chats[id];
    return turns ? json({ conversation_id: id, turns, remaining: left(turns) }) : problem("unknown_conversation", 404);
  }
  if (path !== "/ask") return problem("unavailable", 404);
  if (scenario === "signed_out" && options.headers.Authorization !== "Bearer stub-verified") return problem("signed_out", 401);
  if (["chat_limit", "day_limit"].includes(scenario)) return problem(scenario, 429);
  if (scenario === "unknown_subject" && body.subject) return problem(scenario, 404);
  if (scenario === "spend_limit" || (["ungrounded", "unavailable"].includes(scenario) && !failed)) {
    failed = true;
    return stream("error", { error: scenario });
  }
  const id = body.conversation_id || crypto.randomUUID();
  if (body.conversation_id && !chats[id]) return problem("unknown_conversation", 404);
  const turns = chats[id] ||= [];
  if (turns.length >= 5) return problem("chat_limit", 429);
  const answer = {
    ...(body.subject?.fixture_id === 560631 ? example : /moved|since|over the season/i.test(body.question) ? history : method),
    conversation_id: id, turn: turns.length + 1, data_refreshed: scenario === "refreshed" && turns.length > 0,
  };
  if (turns.length === 4) answer.follow_ups = [];
  turns.push({ question: body.question, subject: body.subject, answer });
  try { sessionStorage.setItem(KEY, JSON.stringify(chats)); } catch { /* Preview is still usable without persistence. */ }
  return stream("answer", { ...answer, remaining: left(turns) });
}
