// Short exercises: puzzle rush, "safe or blunder?", positions to play out again, opening trouble spots.
import { api, h, fill, button, empty, loading, pageHead, toast } from "../ui.js";
import { Board, lineView, evalShort } from "../board.js";
import { icon } from "../icons.js";
import { sound } from "../sound.js";
import room, { ROOM_IDS } from "./room.js";
import { react } from "../voice.js";

const GOOD = "#6aaa0a", BAD = "#e0493f", ASK = "#4a90d9";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const side = (s) => (s === "white" ? "White" : "Black");

export default async function drills(root, args, ctx) {
  if (args[0] === "rush") return rush(root, args[1] || "rush3", ctx);
  if (args[0] === "check") return check(root, ctx);
  if (ROOM_IDS.includes(args[0])) return room(root, args[0], args.slice(1), ctx);
  return menu(root, ctx, args[0]);
}

// ------------------------------------------------------------------ overview

const KIND_NAMES = { attack: "attacking", defence: "defending", quiet: "quiet" };

// One card per exercise, saying how it has gone lately.
function exercise(href, title, text, pills) {
  return h("a.card.exercise", { href }, h("strong", title), h("span.small.muted", text), h("div.pills", pills));
}

function standing(e) {
  const arrow = e.before === null || Math.abs(e.recent - e.before) < 5 ? "" : e.recent > e.before ? " ▲" : " ▼";
  return [
    h("span.pill", { title: e.before === null ? "Your latest answers" : `Your latest answers. Before that: ${e.before}%` },
      e.recent === null ? "Not tried yet" : `${e.recent}% lately${arrow}`),
    e.level ? h("span.pill", { title: "Rises and falls with your answers" }, `Level ${e.level}`) : null,
    e.ready ? null : h("span.pill", "Needs analysed games"),
    ...e.kinds.filter((k) => k.tries >= 4).map((k) => h("span.pill", `${KIND_NAMES[k.kind] || k.kind} ${k.share}%`)),
  ];
}

async function menu(root, ctx, section) {
  const [d, r] = await Promise.all([api("/api/drills"), api("/api/room")]);
  const by = Object.fromEntries(r.exercises.map((e) => [e.id, e]));
  const card = (id, href = `#/drills/${id}`) => exercise(href, by[id].label, by[id].text, standing(by[id]));
  const group = (title, text, ...cards) => h("section.stack", { style: "gap:10px" },
    h("div", h("h2", { style: "margin:0" }, title), h("div.muted.small", text)), h("div.exercises", cards));
  const checkCard = exercise("#/drills/check", "Safe or blunder?", "A move from your games: spot the bad ones.", [
    h("span.pill", d.check.accuracy === null ? "Not tried yet" : `${d.check.accuracy}% right`),
    d.check.best ? h("span.pill", `Best ${d.check.best} of ${d.check.size}`) : null]);
  const solved = r.endgames.filter((e) => e.solved).length;

  const mode = (m) => h("a.btn.drill-mode", { href: `#/drills/rush/${m.id}` },
    h("strong", m.label),
    h("span.small.muted", m.id === "streak" ? "One miss ends it" : m.seconds ? "Three misses end it" : "No clock, three misses"),
    h("span.pill", m.best ? `Best ${m.best}` : "Not tried yet"));

  const position = (s, kind) => {
    const board = new Board();
    board.set({ fen: s.fen, orientation: s.side, legal: [] });
    const standing = Math.abs(s.eval) >= 9400 ? "a forced mate" : evalShort(s.side === "white" ? s.eval : -s.eval);
    return h("div.scenario",
      board.el,
      h("div.small", h("strong", s.game)),
      h("div.small.muted", `Move ${s.move_number}: you stood at ${standing}`),
      h("div.row",
        button(s.tries ? "Play again" : "Play it out", async () => {
          const game = await api("/api/bots/new", { level: "rival", color: s.side, base: 0, inc: 0, fen: s.fen,
            label: kind === "convert" ? `Win the won game: ${s.game}` : `Hold the line: ${s.game}` });
          ctx.go(`#/play/${game.id}`);
        }, "small primary"),
        h("a.btn.small", { href: `#/game/${s.game_id}/${s.ply}` }, "Review"),
        s.solved ? h("span.pill.res-win", h("span.dot"), kind === "convert" ? "Won" : "Held") : null));
  };

  const shelf = (list, kind, title, text, none) => {
    const grid = h("div.scenarios");
    let all = false;
    const draw = () => fill(grid, list.slice(0, all ? list.length : 4).map((s) => position(s, kind)));
    draw();
    const more = list.length > 4 ? button(`Show all ${list.length}`, () => { all = true; draw(); more.remove(); }, "small ghost") : null;
    return h("div.card.stack", { style: "gap:12px" }, h("div", h("h2", { style: "margin:0" }, title), h("div.muted.small", text)),
      list.length ? grid : h("p.muted", { style: "margin:0" }, none), more ? h("div.row", more) : null);
  };

  const spot = (s) => {
    const add = s.card ? h("span.pill", "in your cards") : button("Add to cards", async () => {
      await api("/api/cards/add", { game_id: s.game_id, ply: s.ply });
      add.replaceWith(h("span.pill", "in your cards"));
      ctx.refresh();
    }, "small");
    return h("tr",
      h("td", h("div", s.opening || "Opening"), h("div.small.muted", `Move ${s.move_number} · you reached this ${s.reached} time${s.reached > 1 ? "s" : ""}`)),
      h("td.small", "You played ", h("strong", s.played), s.times > 1 ? ` (a poor choice ${s.times} times)` : ""),
      h("td.small", "Better ", h("strong", s.best)),
      h("td", h("div.row", { style: "justify-content:flex-end;flex-wrap:nowrap" }, h("a.btn.small", { href: `#/game/${s.game_id}/${s.ply}` }, "Show"), add)));
  };

  const playHead = h("div", h("h2", { style: "margin:0" }, "Play it out"), h("div.muted.small", "Positions to play to the end, from classic endings and your own games."));
  fill(root,
    pageHead("drills", "Drills", "Short exercises aimed at how games are actually lost."),
    group("Stop blundering", "See what is wrong with a move before it is played.", card("pair"), checkCard, card("slip"), card("vision")),
    group("Find the move", "Choose a move yourself, as you would in a game.", card("find"), card("threat"), card("openings"), card("clock")),
    group("Mates", "Patterns to know by sight.", card("mates"), card("blind")),
    h("div.card.stack", { style: "gap:12px" },
      h("div", h("h2", { style: "margin:0" }, "Puzzle rush"), h("div.muted.small", `Puzzles that get harder as you go. ${d.pack.toLocaleString("en-GB")} are built in, so it works offline.`)),
      h("div.drill-modes", d.modes.map(mode))),
    playHead,
    h("div.card.spread",
      h("div", h("h2", { style: "margin:0" }, "Endgame essentials"),
        h("div.muted.small", "Classic endings to win or hold against Stockfish at full strength.")),
      h("div.row", h("span.pill", `${solved} of ${r.endgames.length} done`), h("a.btn.primary", { href: "#/drills/endgames" }, icon("play", 14), "Open"))),
    shelf(d.convert, "convert", "Win the won game", "Games where you were clearly winning and did not win. Play the position again against a bot your strength.",
      "Nothing here: no analysed game got away from a winning position."),
    shelf(d.defend, "defend", "Hold the line", "Games you lost from a position that was bad but far from hopeless. Draw or win it this time.",
      "Nothing here yet. It fills up as games are analysed."),
    h("div.card", { style: "padding:10px" },
      h("div", { style: "padding:6px 10px" }, h("h2", { style: "margin:0" }, "Opening trouble spots"), h("div.muted.small", "Early positions where your move cost the most, repeated ones first.")),
      d.openings.length ? h("div.scroll-x", h("table", h("tbody", d.openings.map(spot)))) : h("p.muted", { style: "padding:0 10px" }, "Nothing here yet.")));
  if (section === "play") requestAnimationFrame(() => playHead.scrollIntoView({ block: "start" }));
  return {};
}

// ------------------------------------------------------------------ puzzle rush

async function rush(root, mode, ctx) {
  fill(root, loading("Choosing puzzles…"));
  const run = await api("/api/drills/rush", { mode });
  let alive = true, started = false, over = false, ticker = null;
  let index = 0, step = 0, score = 0, misses = 0, tried = 0, top = 0, busy = false, deadline = 0;
  const missed = [];
  const board = new Board({ onMove: move });
  const clock = h("span.clock", run.seconds ? time(run.seconds) : "∞");
  const scoreEl = h("div.rush-score", "0");
  const marks = h("div.rush-marks");
  const note = h("div", { "aria-live": "polite" });
  const info = h("div.muted.small");
  const panel = h("div.card.stack", { style: "gap:14px" });

  fill(root,
    pageHead("drills", run.label, run.strikes === 1 ? "One miss ends the run." : `${run.strikes} misses end the run.`, h("a.btn.small", { href: "#/drills" }, "All drills")),
    h("div.play", h("div.board-col", board.el), panel));

  const puzzle = () => run.puzzles[index];

  function time(s) {
    const n = Math.max(0, Math.ceil(s));
    return `${Math.floor(n / 60)}:${String(n % 60).padStart(2, "0")}`;
  }

  function drawMarks() {
    fill(marks, Array.from({ length: run.strikes }, (_, i) => h("i", { class: i < misses ? "used" : "" }, "✕")));
  }

  function position(extra = {}) {
    const p = puzzle(), s = p.steps[step];
    board.set({ fen: s.fen, orientation: p.side, legal: busy || over || !started ? [] : s.legal, check: s.check,
      last: step ? p.steps[step - 1].reply : p.last, ...extra });
  }

  function intro() {
    position();
    fill(panel,
      h("h2", { style: "margin:0" }, "Ready?"),
      h("p", { style: "margin:0" }, run.seconds ? `Solve as many as you can in ${run.seconds / 60} minutes.` : "Take your time and go as far as you can.",
        " Each puzzle is a little harder than the last."),
      run.best ? h("p.muted", { style: "margin:0" }, `Your best: ${run.best}`) : null,
      h("div.row", button("Start", begin, "primary big")));
    panel.querySelector("button")?.focus({ preventScroll: true });
  }

  function begin() {
    started = true;
    if (run.seconds) {
      deadline = performance.now() + run.seconds * 1000;
      ticker = setInterval(() => {
        const left = (deadline - performance.now()) / 1000;
        clock.textContent = time(left);
        clock.classList.toggle("low", left <= 20);
        if (left <= 0) end("Time!");
      }, 200);
    }
    clock.classList.add("on");
    drawMarks();
    fill(panel,
      h("div.spread", h("div", h("div.small.muted", "Solved"), scoreEl), h("div", { style: "text-align:right" }, clock, marks)),
      note, info,
      h("div.row", button("Give up", () => end("Run ended"), "small ghost")));
    show();
  }

  function show() {
    step = 0;
    busy = false;
    const p = puzzle();
    position();
    fill(note, h("h2", { style: "margin:0" }, `${side(p.side)} to move`));
    info.textContent = `Puzzle ${index + 1} · rated ${p.rating}`;
  }

  async function move(uci) {
    if (!started || over || busy) return;
    const p = puzzle(), s = p.steps[step];
    const mate = s.mates[uci];
    if (!mate && uci !== s.move) return wrong(uci);
    busy = true;
    const after = mate || s.after;
    board.set({ fen: after, orientation: p.side, legal: [], last: uci });
    if (!mate && s.reply && step + 1 < p.steps.length) {
      await sleep(260);
      if (!alive || over) return;
      step++;
      busy = false;
      position();
      return;
    }
    score++;
    tried++;
    top = Math.max(top, p.rating);
    scoreEl.textContent = String(score);
    sound("right");
    fill(note, h("div.feedback.ok", react(true), h("h3", { style: "margin:0" }, `Solved · ${p.theme_label}`)));
    await sleep(520);
    advance();
  }

  async function wrong(uci) {
    const p = puzzle(), s = p.steps[step];
    busy = true;
    misses++;
    tried++;
    missed.push({ puzzle: p, step });
    drawMarks();
    sound("wrong");
    board.set({ fen: s.fen, orientation: p.side, legal: [], arrows: [{ move: s.move, color: GOOD }, { move: uci, color: BAD }] });
    fill(note, h("div.feedback.no", react(false), h("h3", { style: "margin:0" }, "Missed"), h("div.small", "The green arrow was the move.")));
    await sleep(1500);
    if (misses >= run.strikes) return end("Out of lives");
    advance();
  }

  function advance() {
    if (!alive || over) return;
    index++;
    if (index >= run.puzzles.length) return end("You reached the end!");
    show();
  }

  async function end(title) {
    if (over || !alive) return;
    over = true;
    clearInterval(ticker);
    clock.classList.remove("on");
    let result = { best: Math.max(run.best, score), record: false };
    try {
      result = await api("/api/drills/finish", { kind: run.mode, score, total: tried, top });
    } catch (error) {
      toast(error.message, true);
    }
    if (!alive) return;
    ctx.refresh();
    board.set({ ...board.state, legal: [] });
    const review = (m) => {
      const s = m.puzzle.steps[m.step];
      board.set({ fen: s.fen, orientation: m.puzzle.side, legal: [], check: s.check, arrows: [{ move: s.move, color: GOOD }] });
    };
    fill(panel,
      h("h2", { style: "margin:0" }, title),
      h("div.rush-score", String(score)),
      h("p", { style: "margin:0" }, result.record ? "A new personal best." : `Your best: ${result.best}.`, top ? ` Hardest solved: ${top}.` : ""),
      missed.length ? h("div", h("div.small.muted", "Look again at the ones you missed"),
        h("div.line", missed.map((m, i) => h("button", { type: "button", onclick: () => review(m) }, `${i + 1}. ${m.puzzle.theme_label} (${m.puzzle.rating})`)))) : null,
      h("div.row", button("Again", () => ctx.rerender(), "primary"), h("a.btn", { href: "#/drills" }, "All drills")));
  }

  drawMarks();
  intro();
  return { destroy() { alive = false; clearInterval(ticker); } };
}

// ------------------------------------------------------------------ safe or blunder?

async function check(root, ctx) {
  fill(root, loading("Picking positions from your games…"));
  const data = await api("/api/drills/check", {});
  const list = data.questions;
  if (!list.length) {
    fill(root, pageHead("drills", "Safe or blunder?"), empty("Not enough analysed games yet",
      "This drill is made from your own games. Link an account or import games, and let the analysis run for a while.",
      h("a.btn.primary", { href: "#/games" }, "My games"), h("a.btn", { href: "#/drills" }, "All drills")));
    return {};
  }
  let alive = true, i = 0, score = 0, answered = false, shownAt = 0;
  const times = [];
  const board = new Board();
  const panel = h("div.card.stack", { style: "gap:12px", "aria-live": "polite" });
  const counter = h("span.pill");
  const bar = h("i", { style: "width:0%" });
  fill(root,
    pageHead("drills", "Safe or blunder?", "Before you decide, ask what the other side can do: checks, captures, threats.", counter),
    h("div.progress", bar),
    h("div.play", h("div.board-col", board.el), panel));

  function ask() {
    const q = list[i];
    answered = false;
    shownAt = performance.now();
    counter.textContent = `${i + 1} of ${list.length}`;
    bar.style.width = `${(100 * i) / list.length}%`;
    board.set({ fen: q.fen, orientation: q.side, legal: [], arrows: [{ move: q.uci, color: ASK }], last: null });
    fill(panel,
      h("h2", { style: "margin:0" }, `${side(q.side)} plays ${q.san}`),
      h("p.muted.small", { style: "margin:0" }, `${q.yours ? "You" : "Your opponent"} faced this at move ${q.number}, in the game you ${q.game}.`),
      h("div.verdicts",
        button("Safe", () => answer("safe"), "big"),
        button("Blunder", () => answer("blunder"), "big")),
      h("p.muted.small", { style: "margin:0" }, "Keys: S for safe, B for blunder."));
  }

  function answer(choice) {
    if (answered) return;
    answered = true;
    const q = list[i];
    const right = choice === q.answer;
    times.push((performance.now() - shownAt) / 1000);
    if (right) score++;
    sound(right ? "right" : "wrong");
    const reply = q.line[0];
    board.set({ fen: q.after, orientation: q.side, legal: [], last: q.uci,
      arrows: reply && q.answer === "blunder" ? [{ move: reply.uci, color: BAD }] : [] });
    const walk = (s) => board.set({ fen: s.fen, orientation: q.side, legal: [], last: s.uci });
    fill(panel,
      h("div.feedback", { class: right ? "ok" : "no" },
        h("h3", { style: "margin:0 0 4px" }, `${right ? "Right" : "Wrong"}: ${q.san} was ${q.answer === "blunder" ? "a blunder" : "safe"}`),
        h("div.small", q.why)),
      q.line.length ? h("div", h("div.small.muted", q.answer === "blunder" ? "How it gets punished" : "How it can go on"), lineView(q.line, walk)) : null,
      q.answer === "blunder" && q.best_uci !== q.uci ? h("div.row",
        h("span", "Better was ", h("strong", q.best_san)),
        button("Show it", () => board.set({ fen: q.fen, orientation: q.side, legal: [], arrows: [{ move: q.best_uci, color: GOOD }] }), "small")) : null,
      h("div.row",
        button(i + 1 < list.length ? "Next" : "Finish", next, "primary"),
        h("a.btn.small", { href: `#/game/${q.game_id}/${q.ply}` }, "See it in the game")));
    panel.querySelector("button.primary")?.focus({ preventScroll: true });
  }

  async function next() {
    i++;
    if (i < list.length) return ask();
    const result = await api("/api/drills/finish", { kind: "check", score, total: list.length });
    if (!alive) return;
    ctx.refresh();
    bar.style.width = "100%";
    answered = false;
    i = list.length;
    const seconds = Math.max(1, Math.round(times.reduce((a, b) => a + b, 0) / times.length));
    fill(panel,
      h("h2", { style: "margin:0" }, "Set complete"),
      h("div.rush-score", `${score} / ${list.length}`),
      h("p", { style: "margin:0" }, result.record ? "A new personal best. " : "", `You took ${seconds} second${seconds === 1 ? "" : "s"} a position.`),
      h("p.muted", { style: "margin:0" }, score >= list.length - 1 ? "Sharp. Do the same check before every move in your games."
        : "Before each move: what can they check, capture or threaten once I have played it?"),
      h("div.row", button("Another set", () => ctx.rerender(), "primary"), h("a.btn", { href: "#/drills" }, "All drills")));
  }

  ask();
  return {
    destroy() { alive = false; },
    onKey(e) {
      const key = e.key.toLowerCase();
      if (i < list.length && !answered && (key === "s" || key === "b")) answer(key === "s" ? "safe" : "blunder");
      else if (answered && e.key === "ArrowRight") { answered = false; next().catch((error) => toast(error.message, true)); }
    },
  };
}
