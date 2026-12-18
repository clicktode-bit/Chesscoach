// Blunder cards and puzzles share one training screen.
import { api, h, fill, button, date, empty, loading, pageHead, toast } from "../ui.js";
import { Board, lineView } from "../board.js";
import { icon } from "../icons.js";
import { react } from "../voice.js";

const GOOD = "#6aaa0a", BAD = "#e0493f";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function layout(root, name, title, subtitle) {
  const board = new Board();
  const panel = h("div.card.stack", { style: "gap:12px", "aria-live": "polite" });
  const counter = h("span.pill");
  const bar = h("i", { style: "width:0%" });
  fill(root,
    pageHead(name, title, subtitle, counter),
    h("div.progress", bar),
    h("div.play", h("div.board-col", board.el), panel));
  return {
    board, panel,
    step(i, n) { counter.textContent = `${Math.min(i + 1, n)} of ${n}`; bar.style.width = `${(100 * i) / n}%`; },
    complete(n) { counter.textContent = `${n} of ${n}`; bar.style.width = "100%"; },
  };
}

function finished(ui, score, total, fromPlan, again) {
  ui.complete(total);
  ui.board.set({ ...ui.board.state, legal: [] });
  fill(ui.panel,
    h("h2", { style: "margin:0" }, "Set complete"),
    h("p", { style: "margin:0;font-size:18px" }, `${score} of ${total} solved on the first try.`),
    h("p.muted", { style: "margin:0" }, score === total ? "Excellent. These patterns are sticking." : "The ones you missed will come back. That repetition is what fixes them."),
    h("div.row",
      fromPlan ? h("a.btn.primary", { href: "#/today" }, "Back to today’s plan") : h("a.btn", { href: "#/today" }, "Today’s plan"),
      again));
}

// ------------------------------------------------------------------ blunder cards

export async function cards(root, args, ctx) {
  const fromPlan = args[0] === "plan";
  let alive = true;
  let queue;
  let overview = await api("/api/cards" + (!fromPlan && args[0] ? `?theme=${encodeURIComponent(args[0])}` : ""));
  if (fromPlan) {
    const plan = await api("/api/today");
    queue = plan.items.find((i) => i.kind === "cards")?.remaining || [];
  } else queue = overview.queue;

  if (!queue.length) {
    const none = !overview.total;
    fill(root,
      pageHead("cards", "Blunder cards", "Your own mistakes, repeated until you stop making them."),
      tiles(overview),
      empty(none ? "No cards yet" : fromPlan ? "Plan cards finished" : "Nothing due right now",
        none ? "A card is created for every blunder found in your games. Once games are analysed they appear here."
          : "Cards come back on a schedule: tomorrow if missed, later if solved. Try some puzzles in the meantime.",
        h("a.btn.primary", { href: fromPlan ? "#/today" : "#/puzzles" }, fromPlan ? "Back to today’s plan" : "Solve puzzles"),
        none ? h("a.btn", { href: "#/games" }, "See my games") : null));
    return {};
  }

  const ui = layout(root, "cards", "Fix your blunders", "A card retires after you solve it on three different days.");
  let i = 0, score = 0, card = null, answered = false, hinted = false;

  async function show() {
    hinted = false;
    ui.step(i, queue.length);
    fill(ui.panel, loading());
    try {
      card = await api(`/api/cards/${queue[i]}`);
    } catch {
      return next();
    }
    if (!alive) return;
    answered = false;
    ask();
  }

  function position(extra = {}) {
    ui.board.set({ fen: card.fen, orientation: card.side, legal: card.legal, check: card.check, last: null, ...extra });
  }

  function ask() {
    position({ arrows: [{ move: card.played_uci, color: BAD }] });
    ui.board.onMove = (uci) => answer(uci);
    const standing = card.win_before >= 80 ? "You were winning here." : card.win_before >= 60 ? "You had the better game here." : card.win_before >= 40 ? "The game was balanced here." : "You were under pressure, but not lost.";
    fill(ui.panel,
      h("h2", { style: "margin:0" }, `${card.side === "white" ? "White" : "Black"} to move. Find a better move.`),
      h("p", { style: "margin:0" }, "In the game you played ", h("strong", card.played_san), " (red arrow). ", standing),
      h("p.muted.small", { style: "margin:0" }, `vs ${card.opp_name || "Unknown"}${card.opp_rating ? ` (${card.opp_rating})` : ""} · ${date(card.end_time)} · move ${card.move_number} · ${card.phase}`),
      h("div.row", h("span.pill", `${card.success_days} of ${card.required_days} days solved`), card.attempts ? null : h("span.pill", "new")),
      h("div.row",
        button("Hint", () => { hinted = true; position({ hint: card.hint }); }, "small"),
        button("Show answer", () => answer(null), "small"),
        button("Skip", () => next(), "small ghost"),
        button("Remove card", async () => { await api(`/api/cards/${card.id}/delete`, {}); toast("Card removed"); next(); }, "small ghost")));
  }

  async function answer(uci) {
    fill(ui.panel, loading("Checking your move with the engine…"));
    let result;
    try {
      result = await api(`/api/cards/${card.id}/answer`, { uci, hinted });
    } catch (error) {
      toast(error.message, true);
      return ask();
    }
    if (!alive) return;
    if (result.counted && result.correct && !result.hinted) score++;
    answered = true;
    feedback(uci, result);
  }

  function feedback(uci, r) {
    const arrows = [{ move: r.best_uci, color: GOOD }];
    if (uci && !r.correct) arrows.push({ move: uci, color: BAD });
    position({ legal: [], arrows });
    const walk = (step) => ui.board.set({ fen: step.fen, orientation: card.side, legal: [], last: step.uci });
    const title = r.correct ? (r.also_good ? `Correct — ${r.your_san} works too` : "Correct!") : uci ? "Not this one" : "Here is the answer";
    const schedule = !r.counted ? "Practice retry: the schedule was set by your first try today."
      : r.hinted ? "Solved with a hint: it comes back tomorrow and does not count towards the three days."
      : r.retired ? "Solved on three different days. This card is retired."
      : r.correct ? `It comes back on ${new Date(r.due + "T12:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short" })}.` : "It comes back tomorrow.";
    fill(ui.panel,
      h("div.feedback", { class: r.correct ? "ok" : "no" }, react(r.correct), h("h3", title), h("div.small", schedule)),
      !r.correct && uci && r.your_why ? h("p", { style: "margin:0" }, h("strong", `${r.your_san}: `), r.your_why) : null,
      !r.correct && r.your_line?.length ? h("div", h("div.small.muted", "What happens after your move"), lineView(r.your_line, walk)) : null,
      r.best_why ? h("p", { style: "margin:0" }, h("strong", "Best: "), r.best_why) : null,
      r.peers ? h("p.small.crowd", { style: "margin:0" }, r.peers) : null,
      r.best_line?.length ? h("div", h("div.small.muted", "Best line (click to play through)"), lineView(r.best_line, walk)) : null,
      r.original ? h("p.small.muted", { style: "margin:0" }, h("strong", `Why ${r.original.san} was wrong: `), r.original.why) : null,
      r.original?.line?.length ? h("div", h("div.small.muted", `How ${r.original.san} gets punished`), lineView(r.original.line, walk)) : null,
      h("div.row",
        button(i + 1 < queue.length ? "Next card" : "Finish", () => next(), "primary"),
        r.correct ? null : button("Try again", () => ask()),
        h("a.btn.small", { href: `#/game/${card.game_id}/${card.ply}` }, "See it in the game")));
    ui.panel.querySelector("button.primary")?.focus({ preventScroll: true });
  }

  async function next() {
    i++;
    if (i >= queue.length) {
      ctx.refresh();
      return finished(ui, score, queue.length, fromPlan, fromPlan ? null : button("More cards", () => ctx.rerender()));
    }
    await show();
  }

  await show();
  return {
    destroy() { alive = false; ctx.refresh(); },
    onKey(e) { if (answered && e.key === "ArrowRight") { answered = false; next(); } },
  };
}

function tiles(s) {
  const tile = (label, value, sub) => h("div.tile", h("div.label", label), h("div.value", value), sub ? h("div.sub", sub) : null);
  return h("div.tiles", tile("Due today", s.due), tile("In training", s.learning), tile("Retired", s.retired, "solved on 3 days"), tile("All cards", s.total));
}

// ------------------------------------------------------------------ puzzles

export async function puzzles(root, args, ctx) {
  const fromPlan = args[0] === "plan";
  let alive = true;
  let queue = [], timerSeconds = 0, clock = null;

  if (!args[0]) return menu(root, ctx);
  fill(root, loading("Choosing puzzles…"));
  if (fromPlan) {
    const plan = await api("/api/today");
    const item = plan.items.find((i) => i.kind === "puzzles");
    queue = item?.remaining || [];
    timerSeconds = item?.params.timer || 0;
  } else queue = (await api("/api/puzzles/set", { theme: args[0], count: 8 })).ids;
  if (!alive) return {};

  if (!queue.length) {
    fill(root, pageHead("tactics", "Puzzles"), empty(fromPlan ? "Plan puzzles finished" : "No puzzles available yet",
      fromPlan ? "Nice work." : "You have solved everything on offer for this theme today.",
      h("a.btn.primary", { href: fromPlan ? "#/today" : "#/puzzles" }, fromPlan ? "Back to today’s plan" : "Back")));
    return {};
  }

  const ui = layout(root, "tactics", "Puzzles", timerSeconds ?`Decide within ${timerSeconds} seconds: this trains your clock.` : "Look for checks, captures and threats before you move.");
  let i = 0, score = 0, p = null, played = [], failed = false, done = false, hinted = false, run = 0;

  function stopClock() { clearInterval(clock); clock = null; }

  async function show() {
    stopClock();
    ui.step(i, queue.length);
    fill(ui.panel, loading());
    try {
      p = await api(`/api/puzzles/${queue[i]}`);
    } catch {
      return next();
    }
    if (!alive) return;
    played = [];
    failed = false;
    done = false;
    hinted = false;
    start();
  }

  function start() {
    played = [];
    run++;
    ui.board.set({ fen: p.fen, orientation: p.side, legal: p.legal, last: p.last_move, check: p.check });
    ui.board.onMove = move;
    prompt(`${p.side === "white" ? "White" : "Black"} to move. Find the best move.`);
  }

  function prompt(text) {
    const timerEl = h("span.clock.on");
    const themeSlot = h("span");
    fill(ui.panel,
      h("h2", { style: "margin:0" }, text),
      h("p.muted.small", { style: "margin:0" }, p.origin, p.difficulty && p.origin.startsWith("Lichess") ? ` · rated ${p.difficulty}` : "", p.steps > 1 ? ` · ${p.steps} moves` : ""),
      timerSeconds && !failed ? h("div", timerEl) : null,
      themeSlot,
      h("div.row",
        button("Hint", () => {
          if (played.length) return;
          hinted = true;
          ui.board.set({ ...ui.board.state, hint: p.hint });
        }, "small"),
        button("Show theme", () => { themeSlot.replaceChildren(h("span.pill", p.theme_label)); }, "small"),
        button("Show solution", () => reveal(), "small"),
        button("Skip", () => next(), "small ghost")));
    if (timerSeconds && !failed) {
      stopClock();
      let left = timerSeconds;
      timerEl.textContent = `0:${String(left).padStart(2, "0")}`;
      clock = setInterval(() => {
        left--;
        timerEl.textContent = `0:${String(Math.max(0, left)).padStart(2, "0")}`;
        timerEl.classList.toggle("low", left <= 5);
        if (left <= 0) { stopClock(); reveal("Time is up"); }
      }, 1000);
    }
  }

  async function move(uci) {
    stopClock();
    const mine = run;
    const before = ui.board.state.fen;
    played.push(uci);
    let r;
    try {
      r = await api(`/api/puzzles/${p.id}/move`, { moves: played, hinted });
    } catch (error) {
      toast(error.message, true);
      return start();
    }
    if (!alive || mine !== run) return;
    if (r.status === "continue") {
      await sleep(300);
      if (!alive || mine !== run) return;
      ui.board.set({ fen: r.fen, orientation: p.side, legal: r.legal, last: r.reply });
      prompt("Good. Now finish it.");
    } else if (r.status === "solved") {
      if (r.counted && !hinted) score++;
      done = true;
      ui.board.set({ fen: r.fen, orientation: p.side, legal: [], last: uci });
      result(true, r.alternative ? "Solved — your move is just as strong" : "Solved!", r);
    } else {
      failed = true;
      played.pop();
      const pos = await api("/api/position", { fen: before, uci });
      if (!alive || mine !== run) return;
      ui.board.set({ fen: pos.fen, orientation: p.side, legal: [], last: uci, check: pos.check });
      const walk = (s) => ui.board.set({ fen: s.fen, orientation: p.side, legal: [], last: s.uci });
      fill(ui.panel,
        h("div.feedback.no", h("h3", "Not quite"), h("div", r.why)),
        r.line.length ? h("div", h("div.small.muted", "What happens next"), lineView(r.line, walk)) : null,
        h("div.row",
          button("Try again", async () => {
            const keep = [...played];
            ui.board.set({ fen: before, orientation: p.side, legal: (await api("/api/position", { fen: before })).legal });
            played = keep;
            run++;
            ui.board.onMove = move;
            prompt("Have another look.");
          }, "primary"),
          button("Show solution", () => reveal()),
          button("Next puzzle", () => next(), "ghost")));
    }
  }

  async function reveal(title = "Solution") {
    stopClock();
    run++;
    const r = await api(`/api/puzzles/${p.id}/move`, { giveup: true });
    if (!alive) return;
    done = true;
    ui.board.set({ fen: p.fen, orientation: p.side, legal: [], arrows: [{ move: r.line[0].uci, color: GOOD }] });
    result(false, title, r);
  }

  function result(ok, title, r) {
    const walk = (s) => ui.board.set({ fen: s.fen, orientation: p.side, legal: [], last: s.uci });
    fill(ui.panel,
      h("div.feedback", { class: ok ? "ok" : "" }, h("h3", title), h("div.small", `Theme: ${p.theme_label}`)),
      h("div", h("div.small.muted", "Click through the line"), lineView(r.line, walk)),
      h("div.row",
        button(i + 1 < queue.length ? "Next puzzle" : "Finish", () => next(), "primary"),
        p.game_id ? h("a.btn.small", { href: `#/game/${p.game_id}/${Math.max(0, p.ply - 1)}` }, "See the game") : null));
    ui.panel.querySelector("button.primary")?.focus({ preventScroll: true });
  }

  async function next() {
    stopClock();
    run++;
    i++;
    if (i >= queue.length) {
      done = false;
      return finished(ui, score, queue.length, fromPlan, fromPlan ? null : button("Another set", () => ctx.rerender()));
    }
    await show();
  }

  await show();
  return {
    destroy() { alive = false; stopClock(); ctx.refresh(); },
    onKey(e) { if (done && e.key === "ArrowRight") { done = false; next(); } },
  };
}

async function menu(root) {
  const s = await api("/api/puzzles");
  const rate = s.attempted ? Math.round((100 * s.correct) / s.attempted) : null;
  const have = Object.fromEntries(s.themes.map((t) => [t.theme, t]));
  const order = ["fork", "hanging", "mate", "pin", "discovered", "material", "defence", "endgame", "opening", "positional"];
  const you = s.you;
  fill(root,
    pageHead("tactics", "Puzzles", "From your own games and thousands of built-in Lichess puzzles, matched to your level and your weak spots.",
      h("a.btn.primary.big", { href: "#/puzzles/mix" }, icon("play", 15), "Start a set for you")),
    h("div.tiles",
      h("div.tile", h("div.label", "Your puzzle rating"), h("div.value", you.rating),
        h("div.sub", you.performance === null ? `from your rating of ${you.game_rating}` : `recent games perform at ${you.performance}`)),
      h("div.tile", h("div.label", "Solved first try"), h("div.value", rate === null ? "—" : `${rate}%`), h("div.sub", `${s.correct} of ${s.attempted}`)),
      h("div.tile", h("div.label", "Done today"), h("div.value", s.today)),
      h("div.tile", h("div.label", "From your games"), h("div.value", s.own), h("div.sub", `${s.pack.toLocaleString("en-GB")} more built in`))),
    you.focus.length ? h("div.card.stack", { style: "gap:10px" },
      h("div", h("h2", { style: "margin:0" }, "Where you need work"), h("div.muted.small", "A set made for you leans towards these.")),
      h("div.theme-grid", you.focus.map((f) => h("a.btn.focus-theme", { href: `#/puzzles/${f.theme}` },
        h("strong", f.label), h("span.small.muted", f.why), h("span.small.muted", `puzzles around ${f.target}`))))) : null,
    h("div.card", h("h2", "Practise a theme"),
      h("div.theme-grid", order.map((t) => {
        const info = have[t];
        return h("a.btn", { href: `#/puzzles/${t}` }, s.labels[t],
          h("span.small.muted", info?.tried ? `${Math.round((100 * info.solved) / info.tried)}%` : info ? `${info.n} ready` : "built in"));
      }))));
  return {};
}
