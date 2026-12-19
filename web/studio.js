// The analysis setup shared by game review and the free board: board, evaluation bar,
// best-move card, depth slider and the engine's top lines drawn as arrows, strongest the most solid.
import { api, h, fill, grade, toast } from "./ui.js";
import { icon } from "./icons.js";
import { reactTo } from "./voice.js";
import { Board, evalBar, evalChip, evalText, lineView, pieceSrc, START_FEN } from "./board.js";

export const GREEN = "#96bc4b", RED = "#e0483e", BLUE = "#3b8ee8";
const BOARDS = [["slate", "Slate"], ["green", "Green"], ["walnut", "Walnut"], ["blue", "Blue"]];
const view = { arrows: true, engine: true, lines: 3, human: true, threats: true };
let lastTicket = 0;
const newTicket = () => (lastTicket = Math.max(Date.now(), lastTicket + 1));

export const threatArrows = (moves) => (moves || []).map((move) => ({ move, color: BLUE, opacity: 0.7 }));

// Everything there is to say about one move the engine has just judged.
export function moveTalk(verdict, san, onStep) {
  const text = (value, strong, cls = "") => (value ? h("p", { class: cls, style: "margin:0" }, strong ? h("strong", strong) : null, value) : null);
  return [
    reactTo(verdict.grade),
    h("h3", { style: "display:flex;gap:8px;align-items:center;margin:0" }, grade(verdict.grade), verdict.headline),
    text(verdict.why),
    text(verdict.better, "Better: "),
    text(verdict.does, "What it does: "),
    text(verdict.idea, null, "small"),
    verdict.better ? null : text(verdict.reply, null, "small"),
    verdict.threats.length ? h("div.small.muted.blue-key", `Blue: what ${san} now threatens.`) : null,
    verdict.punish_line.length ? h("div", h("div.small.muted", "Likely continuation"), lineView(verdict.punish_line, onStep)) : null,
    h("div.small.muted.mono", evalText(verdict.cp)),
  ];
}

export function studio({ ctx, onMove, onStep, onReset }) {
  let orientation = "white";
  let depth = ctx.state.settings.depth || 20;
  let pos = { fen: START_FEN, last: null, legal: [], check: false, pinned: null, result: null, cp: null, extra: [], quiet: false };
  let ticket = newTicket();
  let alive = true;

  const board = new Board({
    onMove: (uci) => { ticket = newTicket(); onMove?.(uci, board.state.fen); },
  });
  const bar = evalBar();
  const best = h("div.best", { "aria-live": "polite" });
  const lines = h("div.engine-lines");
  const people = h("div.card.human", { hidden: true });
  const knob = h("span.knob", String(depth));
  const rail = h("i");
  const range = h("input", { type: "range", min: "10", max: "30", value: String(depth), "aria-label": "Search depth" });
  const placeKnob = () => {
    const part = (Number(range.value) - 10) / 20;
    knob.textContent = range.value;
    knob.style.left = `calc(18px + (100% - 36px) * ${part})`;
    rail.style.width = `${part * 100}%`;
  };
  range.addEventListener("input", placeKnob);
  range.addEventListener("change", async () => {
    depth = Number(range.value);
    try { ctx.setState(await api("/api/settings", { depth })); } catch (e) { toast(e.message, true); }
    search();
  });
  placeKnob();
  const more = h("button.primary.square", { type: "button", title: "Show more engine lines", "aria-label": "Show more engine lines", onclick: () => {
    view.lines = view.lines >= 5 ? 1 : view.lines + 1;
    toast(`Showing ${view.lines} engine line${view.lines > 1 ? "s" : ""}`);
    search();
  } }, icon("plus", 18));
  const depthRow = h("div.depth", { title: "How deep the engine looks" }, h("div.track", h("div.rail", rail), range, knob), more);

  // Flip, reset and display options beside the board.
  const options = h("div.card.stack", { style: "gap:10px", hidden: true });
  function drawOptions() {
    const check = (label, key) => {
      const box = h("input", { type: "checkbox", checked: view[key] });
      box.addEventListener("change", () => { view[key] = box.checked; if (key === "engine") search(); if (key === "human") humans(); paint(); drawPanel(); });
      return h("label.check", box, label);
    };
    fill(options,
      h("div.row", check("Engine", "engine"), check("Arrows", "arrows"), check("Threats", "threats"), ctx.state.engine.human ? check("Human moves", "human") : null),
      h("div", h("div.small.muted", "Board colour"), h("div.seg", BOARDS.map(([id, label]) => h("button.small", { type: "button", "aria-pressed": String(ctx.state.settings.board === id), onclick: async () => {
        ctx.setState(await api("/api/settings", { board: id }));
        drawOptions();
      } }, label)))));
  }
  const tool = (name, label, action) => h("button.square", { type: "button", title: label, "aria-label": label, onclick: action }, icon(name, 20));
  const tools = h("div.tool-col",
    tool("flip", "Flip the board (F)", () => flip()),
    tool("reset", "Back to the start", () => onReset?.()),
    h("button.square", { type: "button", title: "Board options", "aria-label": "Board options", onclick: () => { options.hidden = !options.hidden; drawOptions(); } }, icon("settings", 22)));

  function engineArrows() {
    if (!view.arrows || !view.engine || !pos.result) return [];
    return pos.result.lines.slice(0, 3).filter((l) => l.steps.length)
      .map((l, i) => ({ move: l.steps[0].uci, color: GREEN, opacity: [0.8, 0.5, 0.38][i] }));
  }

  function paint() {
    // Threats go underneath, so the engine's arrows stay readable.
    const arrows = pos.pinned || [...engineArrows(), ...(view.threats && !pos.quiet ? pos.extra : [])];
    const badge = pos.grade && pos.last && !pos.pinned && !pos.quiet ? { square: pos.last.slice(2, 4), grade: pos.grade } : null;
    board.set({ fen: pos.fen, orientation, last: pos.last, legal: pos.legal, check: pos.check, arrows, badge });
  }

  function currentEval() {
    return pos.result?.lines.length && view.engine ? pos.result.lines[0].cp : pos.cp;
  }

  function drawPanel(thinking = false) {
    if (pos.quiet) {
      // A position to solve: nothing that would give the answer away.
      bar.set(null, orientation);
      fill(best, h("span.tag", "YOUR TURN"), h("span.move", "Find a better move"));
      return fill(lines);
    }
    bar.set(currentEval(), orientation);
    const result = pos.result;
    const top = result?.lines[0];
    const side = pos.fen.split(" ")[1];
    if (result?.over) {
      fill(best, h("span.tag", "GAME OVER"), h("span.move", result.over === "1-0" ? "White wins" : result.over === "0-1" ? "Black wins" : "Draw"), h("span.evalchip", result.over));
    } else if (top?.steps.length && view.engine) {
      const san = top.steps[0].san;
      const piece = { K: "K", Q: "Q", R: "R", B: "B", N: "N", O: "K" }[san[0]] || "P";
      fill(best, h("span.tag", thinking ? `BEST MOVE · DEPTH ${result.depth}…` : "BEST MOVE"),
        h("span.move", h("img", { src: pieceSrc(side + piece), alt: "" }), san), evalChip(top.cp));
    } else {
      fill(best, h("span.tag", "BEST MOVE"),
        pos.failed ? h("span.muted", "Engine unavailable") : view.engine ? h("span.row.muted", h("span.spinner"), "Thinking…") : h("span.muted", "Engine is off"),
        pos.cp !== null && pos.cp !== undefined ? evalChip(pos.cp) : null);
    }
    if (!result || !view.engine || result.over) return fill(lines);
    const open = [...lines.children].map((el) => el.classList.contains("open"));
    fill(lines, result.lines.map((line, i) => {
      const row = h("div.eline", { class: open[i] ? "open" : "" });
      row.append(h("div.eline-head", h("span.rank-dot", String(i + 1)), evalChip(line.cp),
        h("div.pv", line.steps.map((s, n) => [
          s.number.endsWith("...") && n ? null : h("span", s.number),
          h("button", { type: "button", onclick: () => onStep?.(line.steps.slice(0, n + 1)) }, s.san)])),
        h("button", { type: "button", "aria-label": "Show the whole line", onclick: () => row.classList.toggle("open") }, icon("down", 16))));
      return row;
    }));
  }

  async function search() {
    if (!alive || pos.quiet) return;
    const mine = (ticket = newTicket());
    pos.failed = false; // a retry shows the spinner again
    if (!view.engine) { pos.result = null; paint(); drawPanel(); return; }
    const fen = pos.fen;
    const steps = [...new Set([Math.min(12, depth), Math.min(17, depth), depth])];
    try {
      for (const target of steps) {
        const result = await api("/api/search", { fen, depth: target, lines: view.lines, ticket: mine });
        if (mine !== ticket || !alive || result.stale) return;
        pos.result = result;
        paint();
        // The engine may stop on its time limit before reaching the depth asked for.
        const more = target !== depth && result.depth >= target;
        drawPanel(more && !result.over);
        if (!more) return;
      }
    } catch (error) {
      if (mine === ticket && alive) {
        pos.failed = true; // otherwise the panel keeps spinning "Thinking…" beside the error
        drawPanel();
        fill(lines, h("div.card.muted", error.message));
      }
    }
  }

  // What players around the user's rating usually do here, next to what the engine wants.
  async function humans() {
    if (!view.human || !ctx.state.engine.human || pos.quiet) { people.hidden = true; return; }
    const at = pos;
    try {
      const reply = await api("/api/human", at.history || { start: at.fen, history: [] });
      if (at !== pos || !alive) return;
      people.hidden = !reply.moves.length;
      fill(people,
        h("div.small.muted", `What players around ${reply.rating} usually play here`),
        h("div.human-moves", reply.moves.map((m) => h("button.small", { type: "button", title: `${m.share}% would play ${m.san}`, onclick: () => onStep?.([m]) },
          h("strong", m.san), h("span", `${m.share}%`), h("i", { style: `width:${m.share}%` })))));
    } catch {
      people.hidden = true;
    }
  }

  // Put a position on the board. `cp` is a known evaluation to show until the engine answers.
  // `history` ({start, history: [uci]}) is how the position arose; it helps predict human moves.
  // `extra` arrows are shown beside the engine's; `quiet` hides everything the engine knows;
  // `locked` shows the position without letting a piece be moved.
  async function open(fen, { last = null, pinned = null, cp = null, history = null, extra = [], quiet = false, locked = false, grade = null } = {}) {
    const mine = (ticket = newTicket());
    pos = { fen, last, legal: [], check: false, pinned, result: null, cp, history, extra, quiet, grade };
    if (quiet) api("/api/search/stop", { ticket: mine }).catch(() => {});
    people.hidden = true;
    paint();
    drawPanel();
    try {
      const info = await api("/api/position", { fen });
      if (mine !== ticket || !alive) return;
      pos.legal = locked ? [] : info.legal;
      pos.check = info.check;
      paint();
      humans();
      await search();
    } catch (error) {
      if (mine === ticket && alive) toast(error.message, true);
    }
  }

  // Add arrows to the position already shown, without starting the search again.
  // The grade of the move just played, if any, shows as a badge on its square.
  function mark(extra, grade) {
    pos.extra = extra;
    if (grade !== undefined) pos.grade = grade;
    paint();
  }

  function flip(to) {
    orientation = to || (orientation === "white" ? "black" : "white");
    paint();
    drawPanel();
  }

  // Forget whatever is being worked on, and tell the engine to stop.
  function pause() {
    ticket = newTicket();
    api("/api/search/stop", { ticket }).catch(() => {});
  }

  return {
    board, bar, tools, options, panel: [best, depthRow, lines, people], open, mark, flip, pause,
    get fen() { return pos.fen; },
    get orientation() { return orientation; },
    setOrientation(o) { orientation = o; },
    destroy() { alive = false; pause(); },
  };
}
