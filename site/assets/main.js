import { COMPS, $, loadCrests, loadRun } from "./core.js";
import { BACKTEST_ENABLED } from "./features.js";
import { showHome } from "./home.js";
import { showTables } from "./tables.js";
import { showMatches } from "./matches.js";
import { showClubs } from "./clubs.js";
import { showModel } from "./scorecard.js";
import { showMatch } from "./match.js";
import { showWhatIf } from "./whatif.js";

const VIEWS = ["home", "tables", "matches", "clubs", "model", "match", "backtest", "whatif"];
const THEME_KEY = "floodlight-theme";
let lastComp = COMPS[0].slug, lastView = null, lastArg = null;

function setTheme(theme, save = false) {
  const resolved = theme === "light" ? "light" : "dark";
  document.documentElement.dataset.theme = resolved;
  document.documentElement.style.colorScheme = resolved;
  document.querySelector('meta[name="theme-color"]').content = resolved === "light" ? "#F4F1EB" : "#131312";
  const action = resolved === "light" ? "Switch to dark mode" : "Switch to light mode";
  $("theme-toggle").setAttribute("aria-label", action);
  $("theme-toggle").title = action;
  if (save) try { localStorage.setItem(THEME_KEY, resolved); } catch {}
  dispatchEvent(new CustomEvent("floodlight-theme-change", { detail: { theme: resolved } }));
}

$("theme-toggle").addEventListener("click", () => setTheme(document.documentElement.dataset.theme === "light" ? "dark" : "light", true));
addEventListener("storage", (e) => { if (e.key === THEME_KEY) setTheme(e.newValue, false); });
setTheme(document.documentElement.dataset.theme);
$("tabs").querySelector('[data-view="backtest"]').hidden = !BACKTEST_ENABLED;

const askPreview = ["localhost", "127.0.0.1"].includes(location.hostname) && new URLSearchParams(location.search).get("ask") === "1";
const loadAsk = () => import("./ask.js");
$("ask-launch").addEventListener("click", () => loadAsk().then(({ toggle }) => toggle()));
try { if (askPreview || localStorage.getItem("floodlight.ask.session")) loadAsk(); } catch { if (askPreview) loadAsk(); }

function route() {
  const parts = location.hash.slice(1).split("/");
  const [head = "", arg = "", sub = "", extra = ""] = parts;
  if (head === "backtest" && !BACKTEST_ENABLED) { history.replaceState(null, "", `#${lastComp}`); return route(); }
  const isComp = COMPS.some((c) => c.slug === head);
  const view = isComp || head === "tables" ? "tables" : VIEWS.includes(head) ? head : "home";
  if (isComp) lastComp = head;
  for (const v of VIEWS) $(`view-${v}`).hidden = v !== view;
  const tab = view === "match" ? "matches" : view;
  $("tabs").querySelectorAll("a").forEach((a) => a.setAttribute("aria-current", String(a.dataset.view === tab)));
  $("tabs").querySelector('[data-view="tables"]').href = `#${lastComp}`;
  $("subnav").hidden = view !== "tables";
  if (view === "tables") {
    $("nav").innerHTML = COMPS.map((c) => `<a href="#${c.slug}" aria-current="${c.slug === lastComp}">${c.label}</a>`).join("");
    $("nav").querySelector('[aria-current="true"]')?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }
  const key = view === "clubs" ? arg : `${arg}/${sub}/${extra}`;
  if (view !== lastView || (["clubs", "model", "match", "backtest"].includes(view) && key !== lastArg)) scrollTo(0, 0);
  lastView = view; lastArg = key;
  if (view === "home") showHome();
  else if (view === "tables") showTables(lastComp);
  else if (view === "matches") showMatches(arg);
  else if (view === "match") showMatch(arg, sub);
  else if (view === "clubs") showClubs(arg, sub === "vs" ? extra : "", sub === "squad");
  else if (view === "whatif") showWhatIf(parts.slice(1));
  else if (view === "backtest") import("./backtest.js").then(({ showBacktest }) => { if (location.hash.split("/")[0] === "#backtest") showBacktest(); });
  else showModel(arg);
}

Promise.all([loadCrests().catch(() => {}), loadRun().catch(() => {})]).finally(() => {
  addEventListener("hashchange", route);
  route();
});
