import { tennisDue } from "./tennis.mjs";

const WORKFLOWS = "https://api.github.com/repos/hediblk/floodlight/actions/workflows";
// Written by `scripts/state.sh push tennis` after each tennis refresh.
const TENNIS_INDEX = "https://state.floodlightstats.com/tennis/index.json";

async function dispatch(env, workflow) {
  const response = await fetch(`${WORKFLOWS}/${workflow}/dispatches`, {
    method: "POST",
    headers: {
      Accept: "application/vnd.github+json",
      Authorization: `Bearer ${env.GITHUB_TOKEN}`,
      "User-Agent": "floodlight-cron",
      "X-GitHub-Api-Version": "2022-11-28",
    },
    body: JSON.stringify({ ref: "main" }),
  });
  // A thrown error marks the cron run failed in the Workers dashboard.
  if (!response.ok) throw new Error(`${workflow} dispatch returned ${response.status}: ${await response.text()}`);
}

export default {
  async scheduled(controller, env) {
    if (controller.cron === "0 1 * * *") return dispatch(env, "site.yml");
    // Every half hour: tennis, once its first run has stored an index (a manual bootstrap).
    const response = await fetch(TENNIS_INDEX, { cf: { cacheTtl: 0 } });
    if (response.status === 404) return;
    if (!response.ok) throw new Error(`tennis index returned ${response.status}`);
    // Judge the tick it was scheduled for, not when the Worker woke.
    if (tennisDue(await response.json(), new Date(controller.scheduledTime))) await dispatch(env, "tennis.yml");
  },
};
