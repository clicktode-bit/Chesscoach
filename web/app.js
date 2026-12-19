// Router, navigation, and the heartbeat that keeps the interface current.
import { api, h, fill, toast, button, empty, loading } from "./ui.js";
import { icon } from "./icons.js";
import { setPieces } from "./board.js";
import { setVoice } from "./voice.js";
import home from "./views/home.js";
import today from "./views/today.js";
import games from "./views/games.js";
import game from "./views/game.js";
import analysis from "./views/analysis.js";
import { cards, puzzles } from "./views/train.js";
import play from "./views/play.js";
import progress from "./views/progress.js";
import coach from "./views/coach.js";
import settings from "./views/settings.js";
import welcome from "./views/welcome.js";
import drills from "./views/drills.js";
import level from "./views/level.js";
import { setSound } from "./sound.js";
import { CHESSCOM_ART } from "./edition.js";

const ROUTES = { home, today, games, game, analysis, cards, puzzles, drills, level, play, progress, coach, settings, welcome };
const NAV = [
  { id: "home", label: "Home", icon: "home" },
  { id: "today", label: "Today’s plan", icon: "today" },
  { group: "train", label: "Train", icon: "train", items: [["level", "level", "Level up"], ["cards", "cards", "Blunder cards"],["puzzles", "tactics", "Puzzles"], ["drills", "drills", "Drills"], ["play", "spar", "Sparring"]] },
  { group: "tools", label: "Tools", icon: "tools", items: [["analysis", "analysis", "Analysis board"], ["games", "games", "My games"], ["coach", "coach", "Ask coach"]] },
  null,
  { id: "progress", label: "Progress", icon: "progress" },
  { id: "settings", label: "Settings", icon: "settings" },
];

// Chess.com's own sidebar pictures for the sections that have one; the rest keep the app's icons.
const CHESSCOM_ICON = CHESSCOM_ART ? { train: "training", tools: "binoculars", level: "lessons", tactics: "puzzle-piece", spar: "play-white", analysis: "magnifier-star" } : {};
const navIcon = (name, size) => (CHESSCOM_ICON[name]
  ? h("img.cc-ic", { src: `icons/chesscom/${CHESSCOM_ICON[name]}.svg`, alt: "", width: size, height: size })
  : icon(name, size));

const main = document.getElementById("main");
const shell = document.getElementById("shell");
let state = null;
let view = null;
let renderId = 0;
let timer = null;
const opened = new Set();
let navKey = "";

export const ctx = {
  get state() { return state; },
  async refresh() { await poll(); },
  setState(next) { state = next; applyState(); },
  rerender() { render(); },
  go(hash) { if (location.hash === hash) render(); else location.hash = hash; },
};

function drawNav() {
  const route = location.hash.split("/")[1] || "home";
  const current = route === "game" ? "games" : route;
  const due = state?.cards_due ? String(Math.min(99, state.cards_due)) : null;
  const key = `${current}:${due}:${[...opened]}`;
  if (key === navKey) return; // leaves keyboard focus alone while nothing changes
  navKey = key;
  fill(document.getElementById("links"), NAV.map((entry) => {
    if (!entry) return h("div.nav-sep");
    if (entry.id) {
      return h("a.nav-item", { href: `#/${entry.id}`, title: entry.label, "aria-current": current === entry.id ? "page" : null },
        navIcon(entry.icon, 30), h("span.grow", entry.label));
    }
    const inside = entry.items.some(([id]) => id === current);
    const open = opened.has(entry.group);
    const head = h("button.nav-item", { type: "button", title: entry.label, class: inside ? "open" : "", "aria-expanded": String(open),
      onclick: () => { opened.clear(); if (!open) opened.add(entry.group); drawNav(); } },
      navIcon(entry.icon, 30), h("span.grow", entry.label),
      entry.group === "train" && due && !open ? h("span.badge", due) : null,
      h("span.line-ic", { style: open ? "transform:rotate(90deg)" : "" }, icon("chevron", 17)));
    return [head, open ? h("div.nav-sub", entry.items.map(([id, ic, label]) =>
      h("a", { href: `#/${id}`, title: label, "aria-current": current === id ? "page" : null }, navIcon(ic, 20), label,
        id === "cards" && due ? h("span.badge", { style: "margin-left:auto" }, due) : null))) : null];
  }));
}

function drawFoot() {
  const week = state.week;
  const box = document.getElementById("streak");
  fill(box, h("div.streak", { class: week.streak ? "lit" : "", title: week.streak ? `${week.streak} days in a row with training` : "Train today to start a streak" },
    h("div.streak-top", icon("flame", 25), h("b", String(week.streak)), h("span", "DAY STREAK")),
    h("div.week", week.days.map((d) => h("i", { class: [d.trained ? "on" : "", d.today ? "today" : ""].filter(Boolean).join(" "), title: `${d.day}${d.trained ? ": trained" : ""}` })),
      ["M", "T", "W", "T", "F", "S", "S"].map((d) => h("span", d)))));
  const account = state.accounts[0];
  const name = account?.username || "Link account";
  const light = document.documentElement.dataset.theme === "light";
  fill(document.getElementById("user"),
    h("a.nav-item.userchip", { href: "#/settings", title: name }, h("span.avatar", account ? name[0] : "+"), h("span.grow", name), h("span.line-ic", icon("chevron", 16))),
    h("div.foot-row", h("span", `${state.games} games`),
      h("button.square", { type: "button", title: light ? "Switch to dark" : "Switch to light", "aria-label": "Switch between dark and light",
        onclick: async () => ctx.setState(await api("/api/settings", { theme: light ? "dark" : "light" })) }, icon("half", 19))));
}

function eta(seconds) {
  if (!seconds) return "";
  return seconds < 90 ? " · about a minute" : ` · about ${Math.round(seconds / 60)} min`;
}

function drawJobs() {
  const box = document.getElementById("jobs");
  const j = state.jobs;
  const left = j.pending + j.running;
  const parts = [];
  if (j.sync.running) parts.push(h("div.row", { style: "gap:6px;flex-wrap:nowrap" }, h("span.spinner"), j.sync.message));
  if (left) {
    const total = left + j.done;
    parts.push(h("div", j.paused ? `Analysis paused · ${left} waiting` : `Analysing: ${left} game${left > 1 ? "s" : ""} left${eta(j.eta)}`));
    parts.push(h("div.progress", { style: "margin-top:5px" }, h("i", { style: `width:${(100 * j.done) / total}%` })));
    parts.push(button(j.paused ? "Resume analysis" : "Pause", async () => ctx.setState(await api("/api/settings", { paused: !j.paused })), "small"));
  } else if (j.done) {
    parts.push(h("div", `${j.done} game${j.done > 1 ? "s" : ""} analysed`));
  }
  if (j.engine_error) parts.push(h("div", { style: "color:var(--critical)" }, "Stockfish problem. See Settings."));
  if (j.sync.error && !j.sync.running) parts.push(h("div", { style: "color:var(--critical)", title: j.sync.error }, "Last sync had a problem."));
  fill(box, parts);
}

function applyTheme() {
  document.documentElement.dataset.theme = state.settings.theme;
  document.documentElement.dataset.board = state.settings.board;
  document.documentElement.dataset.cb = state.settings.colorblind ? "1" : "0";
  setPieces(state.settings.pieces);
  setVoice(state.settings.coach_voice);
  setSound(state.settings.sounds);
}

let footKey = "";
function applyState() {
  applyTheme();
  drawNav();
  drawJobs();
  const key = JSON.stringify([state.week, state.accounts[0]?.username, state.games, state.settings.theme]);
  if (key !== footKey) { footKey = key; drawFoot(); }
}

async function poll() {
  clearTimeout(timer);
  let delay = 20000;
  try {
    const before = state;
    state = await api("/api/state");
    applyState();
    if (state.jobs.pending + state.jobs.running || state.jobs.sync.running) delay = 2500;
    if (before) {
      if (before.jobs.sync.running && !state.jobs.sync.running) {
        if (state.jobs.sync.error) toast(state.jobs.sync.error, true);
        else if (state.jobs.sync.added) toast(`${state.jobs.sync.added} new games found`);
      }
      view?.onState?.(state, before);
    }
  } catch (error) {
    fill(document.getElementById("jobs"), h("div", { style: "color:var(--critical)" }, error.message));
    delay = 5000;
  }
  timer = setTimeout(poll, delay);
}

async function render() {
  const id = ++renderId;
  const [, name = "home", ...args] = location.hash.split("/");
  view?.destroy?.();
  view = null;
  const group = NAV.find((entry) => entry?.items?.some(([item]) => item === (name === "game" ? "games" : name)))?.group;
  if (group) { opened.clear(); opened.add(group); } // one open group keeps the sidebar short
  drawNav();
  const root = h("div.stack.page", loading());
  fill(main, root);
  window.scrollTo(0, 0);
  if (!state.onboarded && !["welcome", "settings", "games", "game", "play", "analysis"].includes(name)) {
    location.hash = "#/welcome";
    return;
  }
  const page = ROUTES[name] || home;
  try {
    const result = (await page(root, args.map(decodeURIComponent), ctx)) || {};
    if (id !== renderId) result.destroy?.();
    else view = result;
  } catch (error) {
    if (id === renderId) fill(root, empty("That did not work", error.message, button("Try again", () => render(), "primary")));
  }
}

window.addEventListener("hashchange", () => { if (state) render(); }); // startup renders once the state has loaded
window.addEventListener("keydown", (e) => {
  if (e.target.matches("input, textarea, select") || e.ctrlKey || e.metaKey || e.altKey) return;
  view?.onKey?.(e);
});
document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(); });

(async function boot() {
  fill(main, loading("Starting…"));
  try {
    state = await api("/api/state");
  } catch (error) {
    fill(main, empty("Cannot start", error.message, button("Try again", () => location.reload(), "primary")));
    return;
  }
  const collapse = document.getElementById("collapse");
  const setCollapsed = (on) => { shell.classList.toggle("collapsed", on); collapse.title = on ? "Open the sidebar" : "Collapse the sidebar"; };
  fill(collapse, icon("collapse", 20));
  collapse.addEventListener("click", () => {
    const on = !shell.classList.contains("collapsed");
    localStorage.setItem("collapsed", on ? "1" : "");
    setCollapsed(on);
  });
  // Until you choose, the sidebar shrinks to icons by itself on small screens such as a laptop,
  // so the board gets the room.
  const chosen = () => localStorage.getItem("collapsed");
  const fit = () => setCollapsed(chosen() === null ? window.innerWidth < 1280 : !!chosen());
  window.addEventListener("resize", () => { if (chosen() === null) fit(); });
  fit();
  applyState();
  if (!location.hash) history.replaceState(null, "", state.onboarded ? "#/home" : "#/welcome");
  await render();
  poll();
})();
