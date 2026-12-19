// Small shared helpers: calls into the app, DOM building, formatting.
import { icon } from "./icons.js";
import { CHESSCOM_ART } from "./edition.js";

// The page runs inside the app window and calls the program directly; there is no server.
const connected = new Promise((resolve) => {
  if (window.pywebview?.api?.call) resolve();
  else window.addEventListener("pywebviewready", () => resolve(), { once: true });
});

export async function api(path, body) {
  await connected;
  let reply;
  try {
    reply = await window.pywebview.api.call(body === undefined ? "GET" : "POST", path, body ?? null);
  } catch {
    throw new Error("That did not work. Close Chess Coach and open it again.");
  }
  if (reply.status !== 200) throw new Error(reply.data?.error || `Request failed (${reply.status})`);
  return reply.data;
}

// h("div.card", {onclick}, child, "text", [more]) — text is always inserted safely.
export function h(spec, props, ...children) {
  const [tag, ...classes] = spec.split(".");
  const el = document.createElement(tag || "div");
  if (classes.length) el.className = classes.join(" ");
  if (props !== null && props !== undefined && (props instanceof Node || typeof props !== "object" || Array.isArray(props))) {
    children.unshift(props);
    props = null;
  }
  for (const [key, value] of Object.entries(props || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (key === "class") el.className += " " + value;
    else if (key === "style") el.style.cssText = value;
    else if (key in el && key !== "list" && typeof value !== "string") el[key] = value;
    else el.setAttribute(key, value === true ? "" : value);
  }
  add(el, children);
  return el;
}

export function add(el, children) {
  for (const child of [children].flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return el;
}

export function fill(el, ...children) {
  el.replaceChildren();
  return add(el, children);
}

// The heading every screen shares: its icon, name, one line of context and its actions.
export function pageHead(name, title, subtitle, ...actions) {
  return h("div.page-head",
    h("div.page-title", icon(name, 44), h("div", h("h1", title), subtitle ? h("div.muted", subtitle) : null)),
    actions.length ? h("div.row", actions) : null);
}

export function toast(message, bad = false) {
  const el = h("div.toast", { class: bad ? "bad" : "", role: "status" }, message);
  document.getElementById("toasts").append(el);
  setTimeout(() => el.remove(), bad ? 7000 : 3500);
}

export function guard(fn) {
  return async (...args) => {
    try {
      return await fn(...args);
    } catch (error) {
      toast(error.message, true);
    }
  };
}

// A button that disables itself while its action runs.
export function button(label, action, cls = "") {
  const el = h("button", { type: "button", class: cls }, label);
  el.addEventListener("click", async (event) => {
    el.disabled = true;
    try {
      await action(event);
    } catch (error) {
      toast(error.message, true);
    } finally {
      el.disabled = false;
    }
  });
  return el;
}

export function segmented(options, value, onChange) {
  const el = h("div.seg", { role: "group" });
  const draw = (current) => fill(el, options.map(([v, label]) =>
    h("button", { type: "button", "aria-pressed": String(v === current), onclick: () => { draw(v); onChange(v); } }, label)));
  draw(value);
  return el;
}

export const GRADES = {
  brilliant: ["!!", "Brilliant"], great: ["!", "Great"], best: ["★", "Best"], excellent: ["✓", "Excellent"],
  good: ["·", "Good"], book: ["B", "Book"], inaccuracy: ["?!", "Inaccuracy"], miss: ["×", "Miss"],
  mistake: ["?", "Mistake"], blunder: ["??", "Blunder"], tricky: ["!?", "Tricky"],
};

// The badge art: chess.com's own badges, cropped from a Game Review screenshot. A copy without
// chess.com's artwork draws plain round badges instead: [colour, symbol, symbol colour].
const BADGES = {
  brilliant: ["#1baca6", "!!"], great: ["#5c8bb0", "!"], best: ["#7aa33d", "★"], excellent: ["#7aa33d", "✓"],
  good: ["#8d9b78", "·"], book: ["#a88865", "B"], inaccuracy: ["#f2c230", "?!", "#3b2f00"], miss: ["#e0584c", "×"],
  mistake: ["#e58f2a", "?"], blunder: ["#c93a36", "??"], tricky: ["#7b5cd6", "!?"],
};
function drawnBadge(name) {
  const [fill, text, ink = "#fff"] = BADGES[name] || ["#777", ""];
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><circle cx="50" cy="50" r="46" fill="${fill}"/>`
    + `<text x="50" y="52" text-anchor="middle" dominant-baseline="central" font-family="Segoe UI,Arial,sans-serif" `
    + `font-weight="800" font-size="${text.length > 1 ? 44 : 56}" fill="${ink}">${text}</text></svg>`;
  return `data:image/svg+xml;utf8,${encodeURIComponent(svg)}`;
}
export const gradeArt = (name) => (CHESSCOM_ART && name !== "tricky" ? `icons/grades/${name}.png` : drawnBadge(name)); // no artwork file for Tricky

export function grade(name) {
  if (!name) return null;
  const label = (GRADES[name] || ["", name])[1];
  return h("img.g", { src: gradeArt(name), alt: label, title: label });
}

export function date(ts) {
  if (!ts) return "";
  const d = new Date(ts * 1000);
  const opts = { day: "numeric", month: "short" };
  if (d.getFullYear() !== new Date().getFullYear()) opts.year = "numeric";
  return d.toLocaleDateString("en-GB", opts);
}

export function dayLabel(iso) {
  return new Date(iso + "T12:00:00").toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
}

export function resultPill(result) {
  const text = { win: "Won", loss: "Lost", draw: "Draw" }[result] || "—";
  return h("span.pill.res-" + result, h("span.dot"), text);
}

export function clockText(ms) {
  const total = Math.max(0, ms) / 1000;
  if (total < 20) return total.toFixed(1);
  const m = Math.floor(total / 60), s = Math.floor(total % 60);
  return `${m}:${String(s).padStart(2, "0")}`;
}

// **bold** only; everything else stays plain text.
export function rich(text) {
  return text.split("\n").filter(Boolean).map((lineText) =>
    h("p", lineText.split("**").map((part, i) => (i % 2 ? h("strong", part) : part))));
}

export function empty(title, text, ...actions) {
  return h("div.card.stack", h("div", h("h2", title), h("p.muted", text)), h("div.row", actions));
}

export function loading(text = "Loading…") {
  return h("div.row.muted", h("span.spinner"), text);
}

export function examples(list) {
  return h("ul.examples", list.map((e) => h("li",
    h("a", { href: `#/game/${e.game_id}/${e.ply}` },
      grade(e.grade), h("span.num", `${e.move_number}${e.color === "white" ? "." : "…"} ${e.san}`),
      h("span.muted", e.game)))));
}
