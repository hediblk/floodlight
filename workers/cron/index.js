const DISPATCH = "https://api.github.com/repos/hediblk/floodlight/actions/workflows/site.yml/dispatches";

export default {
  async scheduled(controller, env) {
    const response = await fetch(DISPATCH, {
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
    if (!response.ok) throw new Error(`workflow_dispatch returned ${response.status}: ${await response.text()}`);
  },
};
