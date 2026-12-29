import { COMPS, $, clearStatus, clearTip, currentRoute, forecastHref, forecastPages, loadCrests } from "./core.js";
import { BACKTEST_ENABLED, TENNIS } from "./features.js";
import { showTables } from "./tables.js";
import { EUROPE, showEurope } from "./europe.js";
import { CUPS, SUPER_CUPS, showCup } from "./cup-pages.js";
import { showMatches } from "./matches.js";
import { showModel } from "./scorecard.js";

const VIEWS = ["home", "tables", "matches", "clubs", "model", "match", "backtest", "whatif"];
const local = ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname);
const query = new URLSearchParams(location.search);
// ENABLE_TENNIS: "live" shows the switch to everyone; "preview" (the hidden
// rehearsal) and a local checkout show it only with ?tennis=1.
const tennisDemo = query.get("tennis") === "demo";
const tennisOn = tennisDemo || TENNIS === "live" || (query.get("tennis") === "1" && (local || TENNIS === "preview"));
if (tennisOn) VIEWS.push("tennis");
$("sports").hidden = !tennisOn;
const THEME_KEY = "floodlight-theme";
let lastComp = COMPS[0].slug, lastView = null, lastArg = null;

function themeColor() {
  document.querySelector('meta[name="theme-color"]').content = getComputedStyle(document.documentElement).getPropertyValue("--bg").trim();
}

function setTheme(theme, save = false) {
  const resolved = theme === "light" ? "light" : "dark";
  document.documentElement.dataset.theme = resolved;
  document.documentElement.style.colorScheme = resolved;
  themeColor();
  const action = resolved === "light" ? "Switch to dark mode" : "Switch to light mode";
  $("theme-toggle").setAttribute("aria-label", action);
  $("theme-toggle").dataset.tip = action;
  if (save) try { localStorage.setItem(THEME_KEY, resolved); } catch {}
  dispatchEvent(new CustomEvent("floodlight-theme-change", { detail: { theme: resolved } }));
}

$("theme-toggle").addEventListener("click", () => setTheme(document.documentElement.dataset.theme === "light" ? "dark" : "light", true));
addEventListener("storage", (e) => { if (e.key === THEME_KEY) setTheme(e.newValue, false); });
setTheme(document.documentElement.dataset.theme);
$("tabs").querySelector('[data-view="backtest"]').hidden = !BACKTEST_ENABLED;

const askPreview = local && query.get("ask") === "1";
const loadAsk = () => import("./ask.js");
$("ask-launch").addEventListener("click", () => loadAsk().then(({ toggle }) => toggle()));
try { if (askPreview || localStorage.getItem("floodlight.ask.session")) loadAsk(); } catch { if (askPreview) loadAsk(); }

function switchSport(tennis) {
  document.documentElement.dataset.sport = tennis ? "tennis" : "football";
  $("tabs").hidden = tennis;
  $("tennis-tabs").hidden = !tennis;
  $("tn-players").hidden = tennisDemo;
  $("tn-preview").hidden = !tennis || (!tennisDemo && TENNIS === "live");
  $("tn-preview").textContent = tennisDemo ? "Design demo · not live" : "Preview";
  $("sport-football").setAttribute("aria-current", String(!tennis));
  $("sport-tennis").setAttribute("aria-current", String(tennis));
  $(tennis ? "sport-tennis" : "sport-football").href = location.hash || location.pathname;
  document.querySelector(".top .logo").href = tennis ? forecastHref("tennis") : "/";
  if (tennis && $("ask-launch").getAttribute("aria-expanded") === "true") $("ask-launch").click();
  themeColor();
}

// Keep the selected tab visible after rotation without moving the page vertically.
function revealTab(nav) {
  if (nav.scrollWidth <= nav.clientWidth) return;
  const tab = nav.querySelector('[aria-current="true"]');
  if (!tab) return;
  const box = nav.getBoundingClientRect(), item = tab.getBoundingClientRect();
  if (item.left < box.left || item.right > box.right) nav.scrollLeft += (item.left + item.right - box.left - box.right) / 2;
}
const navObserver = new ResizeObserver((entries) => entries.forEach(({ target }) => revealTab(target)));
navObserver.observe($("tabs"));
navObserver.observe($("nav"));

const others = $("others"), toggle = $("others-toggle"), list = $("others-list");
const tableGroups = [["Europe", EUROPE], ["Cups", CUPS], ["Super cups", SUPER_CUPS]];
const cups = [...CUPS, ...SUPER_CUPS];
list.innerHTML = tableGroups.map(([title, entries]) => `<section><h3>${title}</h3>
  ${entries.map((c) => `<a href="#${c.slug}">${c.label}</a>`).join("")}</section>`).join("");
let hovering = false;
function openOthers(open, hover = false) {
  hovering = hover;
  list.hidden = !open;
  toggle.setAttribute("aria-expanded", String(open));
}
others.addEventListener("pointerenter", (e) => {
  if (e.pointerType === "mouse" && list.hidden) openOthers(true, true);
});
others.addEventListener("pointerleave", () => { if (hovering) openOthers(false); });
toggle.onclick = () => openOthers(hovering || list.hidden);
list.onclick = (e) => {
  if (!e.target.closest("a")) return;
  openOthers(false);
  toggle.focus({ preventScroll: true });
};
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !list.hidden) { openOthers(false); toggle.focus(); }
  if (e.key === "ArrowDown" && e.target === toggle) {
    e.preventDefault();
    openOthers(true);
    list.querySelector("a").focus();
  }
});
for (const event of ["pointerdown", "focusin"]) document.addEventListener(event, (e) => {
  if (!list.hidden && !others.contains(e.target)) openOthers(false);
});

const homeTitle = forecastPages.home?.title || document.title;
function pageInfo(slug) {
  const page = Object.hasOwn(forecastPages, slug) ? forecastPages[slug] : forecastPages.home;
  document.title = page?.title || homeTitle;
  if (!page) return;
  const url = page === forecastPages.home ? "/" : forecastHref(slug);
  const canonical = document.querySelector('link[rel="canonical"]');
  canonical.href = new URL(url, canonical.href);
  document.querySelector('meta[property="og:url"]').content = canonical.href;
  document.querySelector('meta[property="og:title"]').content = page.title;
  document.querySelector('meta[property="og:description"]').content = page.description;
  document.querySelector('meta[name="description"]').content = page.description;
}

let lastURL;
function route() {
  clearTip();
  clearStatus("Loading");
  $("route-error")?.remove();
  // Upgrade old bookmarks in place and keep deeper links at /#… from any page.
  if (location.hash) {
    const href = forecastHref(location.hash.slice(1));
    const url = href.startsWith("/") ? href + location.search : "/" + location.search + href;
    history.replaceState(history.state, "", url);
  }
  lastURL = location.href;
  const parts = currentRoute().split("/");
  const [head = "", arg = "", sub = "", extra = ""] = parts;
  if (head === "backtest" && !BACKTEST_ENABLED) { history.replaceState(null, "", `#${lastComp}`); return route(); }
  const isComp = [...COMPS, ...EUROPE, ...cups].some((c) => c.slug === head);
  const view = isComp || head === "tables" ? "tables" : VIEWS.includes(head) ? head : "home";
  if (tennisOn) switchSport(view === "tennis");
  const changedComp = isComp && lastComp !== head;
  if (isComp) lastComp = head;
  pageInfo(view === "tables" ? lastComp : view);
  const european = view === "tables" && EUROPE.find((c) => c.slug === lastComp);
  const cup = view === "tables" && cups.find((c) => c.slug === lastComp);
  for (const v of VIEWS) $(`view-${v}`).hidden = v !== view;
  $("europe").hidden = !european;
  $("cup-view").hidden = !cup;
  if (european || cup) $("view-tables").hidden = true;
  const tab = view === "match" ? "matches" : view;
  $("tabs").querySelectorAll("a").forEach((a) => a.setAttribute("aria-current", String(a.dataset.view === tab)));
  revealTab($("tabs"));
  $("tabs").querySelector('[data-view="tables"]').href = forecastHref(lastComp);
  $("subnav").hidden = view !== "tables";
  openOthers(false);
  if (view === "tables") {
    toggle.textContent = european?.label || cup?.label || "Others";
    for (const a of list.querySelectorAll("a")) a.setAttribute("aria-current", String(a.hash === `#${lastComp}`));
    $("nav").innerHTML = COMPS.map((c) => `<a href="${forecastHref(c.slug)}" aria-current="${c.slug === lastComp}">${c.label}</a>`).join("");
    revealTab($("nav"));
  }
  const key = view === "clubs" ? arg : `${arg}/${sub}/${extra}`;
  if (changedComp || view !== lastView || ((["clubs", "model", "match", "backtest"].includes(view) || view === "tennis" && arg === "players") && key !== lastArg)) scrollTo(0, 0);
  lastView = view; lastArg = key;
  const url = location.href;
  const loadView = (module, render) => module.then((loaded) => {
    if (location.href === url) return render(loaded);
  }, () => {
    if (location.href !== url) return;
    clearStatus();
    $("view-" + view).insertAdjacentHTML("afterbegin", '<p id="route-error" class="note" role="alert">This page could not be loaded. Reload to try again.</p>');
  });
  if (view === "tennis") {
    import("./tennis.js").then(({ showTennis }) => {
      if (location.href === url) return showTennis(parts.slice(1), { demo: tennisDemo });
    }).catch(() => {
      if (location.href === url) $("view-tennis").innerHTML = '<p class="note" role="alert">No tennis data available yet. <a href="/">Return to Football</a>.</p>';
    });
  } else if (view === "home") loadView(import("./home.js"), ({ showHome }) => showHome());
  else if (european) showEurope(european);
  else if (cup) showCup(cup);
  else if (view === "tables") showTables(lastComp);
  else if (view === "matches") showMatches(arg);
  else if (view === "match") loadView(import("./match.js"), ({ showMatch }) => showMatch(arg, sub));
  else if (view === "clubs") loadView(import("./clubs.js"), ({ showClubs }) => showClubs(arg, sub === "vs" ? extra : "", sub === "squad"));
  else if (view === "whatif") loadView(import("./whatif.js"), ({ showWhatIf }) => showWhatIf(parts.slice(1)));
  else if (view === "backtest") loadView(import("./backtest.js"), ({ showBacktest }) => showBacktest());
  else showModel(arg);
}

loadCrests().catch(() => {}).finally(() => {
  // A regular click keeps the current session and cached data. New tabs use the static HTML.
  document.addEventListener("click", (e) => {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    const link = e.target.closest('a[href^="/"]');
    if (!link || link.origin !== location.origin || link.target || link.hasAttribute("download")) return;
    if (link.pathname !== "/" && !Object.keys(forecastPages).some((slug) => link.pathname === forecastHref(slug))) return;
    e.preventDefault();
    if (location.pathname === link.pathname && !location.hash) return;
    history.pushState(null, "", link.pathname + location.search);
    route();
  });
  addEventListener("popstate", route);
  // Fragment navigation can fire both events for a single history entry.
  addEventListener("hashchange", () => { if (lastURL !== location.href) route(); });
  route();
});
