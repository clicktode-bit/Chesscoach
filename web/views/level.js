// Level up: how you handle positions compared with players around your rating and a step above it,
// and the positions to practise that follow from it.
import { api, h, fill, button, empty, loading, pageHead, toast } from "../ui.js";
import { Board, lineView } from "../board.js";
import { icon } from "../icons.js";
import { sound } from "../sound.js";
import { react } from "../voice.js";

const GOOD = "#6aaa0a", BAD = "#e0493f", PLAYED = "#4a90d9";
const side = (s) => (s === "white" ? "White" : "Black");
const dots = (color) => (color === "white" ? "." : "…");

export default async function level(root, args, ctx) {
  if (args[0] === "train") return train(root, ctx, { group: args[1] || null });
  if (args[0] === "plan") return train(root, ctx, { plan: true });
  return summary(root, ctx);
}

function note(lv) {
  if (lv.reach === "above") return `The networks cover players up to about ${lv.up_rating} on ${lv.site}, so at your level the comparison sits close to your own. Treat it as a floor.`;
  if (lv.reach === "below") return `The networks start at about ${lv.you_rating} on ${lv.site}, so you are compared with those players.`;
  return null;
}

// ------------------------------------------------------------------ what separates the levels

async function summary(root, ctx) {
  let alive = true, timer = null;
  fill(root, loading("Comparing your moves with other players’…"));

  const tile = (label, value, sub) => h("div.tile", h("div.label", label), h("div.value", value), sub ? h("div.sub", sub) : null);

  function group(g) {
    return h("div.card.stack.level-group", { class: g.id, style: "gap:9px" },
      h("div.spread", h("h2", { style: "margin:0" }, g.label), h("div.level-count", String(g.count))),
      h("p.small.muted", { style: "margin:0" }, g.text),
      g.themes.length ? h("div.row", { style: "gap:6px" }, g.themes.map((t) => h("span.pill", `${t.label} ${t.count}`))) : null,
      g.examples.length ? h("details", h("summary", "Your latest ones"),
        h("ul.examples", g.examples.map((e) => h("li",
          h("a", { href: `#/game/${e.game_id}/${e.ply}` }, h("strong.mono", `${e.move_number}${dots(e.color)} ${e.san}`), " ", h("span.muted", e.game)),
          h("div.small.muted", `${e.best} was the move: found by ${e.find}% at your level`, e.find_up >= e.find - 5 ? `, ${e.find_up}% a step up` : ""))))) : null,
      g.count ? h("div.row", h("a.btn.small", { href: `#/level/train/${g.id}` }, "Practise these")) : null);
  }

  function score(d) {
    const s = d.score;
    if (!s) return null;
    const row = (label, value, kind) => h("div.level-bar",
      h("span.small", label), h("div.track", h("i", { class: kind, style: `width:${(100 * value) / s.tries}%` })), h("b.num", `${value}`));
    return h("div.card.stack", { style: "gap:9px" },
      h("div", h("h2", { style: "margin:0" }, `Your last ${s.tries} first tries`),
        h("div.small.muted", "Solved, next to what the networks expect from each level in the same positions.")),
      row("You", s.solved, "me"), row(`Typical at ${d.level.you_rating}`, s.you, "same"), row(`Typical at ${d.level.up_rating}`, s.up, "above"),
      h("p.small.muted", { style: "margin:0" }, "Here you can think as long as you like; players in real games could not. The aim is to carry these into your own games."));
  }

  function draw(d) {
    const lv = d.level;
    const blocks = [pageHead("level", "Level up", "What separates you from stronger players, found in your own games.",
      d.ready.new + d.ready.due ? h("a.btn.primary.big", { href: "#/level/train" }, icon("play", 15), "Practise 10 positions") : null)];

    if (!d.available) {
      blocks.push(h("div.card.notice.bad", h("h3", "The neural networks could not start on this computer"),
        "The comparison needs them. Everything else in the app works without. Details are in coach.log in the data folder."));
    }
    if (!d.games) {
      blocks.push(empty("No analysed games yet", "This page is built from your own games. Link an account or import games, and let the analysis run for a while.",
        h("a.btn.primary", { href: "#/settings" }, "Add games"), h("a.btn", { href: "#/games" }, "My games")));
      fill(root, blocks);
      return;
    }
    blocks.push(h("div.tiles",
      tile("Your level", String(lv.you_rating), `${lv.site} players around your rating`),
      tile("A step up", String(lv.up_rating), "what you are training towards"),
      tile("Costly moves compared", String(d.mistakes), `from your last ${d.games} games`),
      tile("Positions ready", String(d.ready.new + d.ready.due), d.ready.due ? `${d.ready.due} to try again` : "yours and your opponents’")));
    if (d.pending && d.available) {
      blocks.push(h("div.card.notice.row", h("span.spinner"),
        h("span", `Still comparing ${d.pending} position${d.pending === 1 ? "" : "s"}. The picture fills in as it goes.`)));
    }
    if (note(lv)) blocks.push(h("div.card.notice.warn", note(lv)));
    if (d.coaching.length) {
      blocks.push(h("div.card.stack", { style: "gap:8px;border-color:var(--accent-line)" },
        h("h2", { style: "margin:0" }, "What your coach sees"),
        d.coaching.map((line) => h("p", { style: "margin:0" }, line))));
    }
    if (score(d)) blocks.push(score(d));
    if (d.mistakes) blocks.push(h("div.grid", d.groups.map(group)));
    blocks.push(h("details.card",
      h("summary", { style: "margin:0" }, "How this works"),
      h("p.small", "Small neural networks (Maia, from the University of Toronto), trained on millions of human games, are built into the app. For any position they say how likely a player of a given rating is to choose each move. Stockfish says which move is best; the networks say who finds it."),
      h("p.small", { style: "margin-bottom:0" }, "The percentages are estimates for moves made in real games, mostly blitz. Nothing is sent anywhere: it all runs on your computer.")));
    fill(root, blocks);
  }

  async function load() {
    const d = await api("/api/level");
    if (!alive) return;
    if (!root.querySelector("details[open]")) draw(d);
    if (d.pending && d.available) timer = setTimeout(() => load().catch(() => {}), 2500);
  }

  await load();
  return { destroy() { alive = false; clearTimeout(timer); } };
}

// ------------------------------------------------------------------ positions to solve

async function train(root, ctx, { group = null, plan = false }) {
  fill(root, loading("Choosing positions…"));
  let ids = null;
  if (plan) {
    const today = await api("/api/today");
    ids = today.items.find((i) => i.kind === "level")?.remaining || [];
  }
  const data = plan && !ids.length ? { positions: [] } : await api("/api/level/positions", plan ? { ids } : { group });
  const list = data.positions;
  const back = plan ? "#/today" : "#/level";

  if (!list.length) {
    fill(root, pageHead("level", "Level up"),
      empty(plan ? "Plan positions finished" : "Nothing to practise here yet",
        plan ? "Nice work." : "Positions come from your analysed games. Play and analyse more, or look at another group.",
        h("a.btn.primary", { href: back }, plan ? "Back to today’s plan" : "Back")));
    return {};
  }

  let alive = true, i = 0, p = null, answered = false, hinted = false, tried = false;
  const run = { tries: 0, solved: 0, you: 0, up: 0 };
  const board = new Board();
  const panel = h("div.card.stack", { style: "gap:12px", "aria-live": "polite" });
  const counter = h("span.pill");
  const bar = h("i", { style: "width:0%" });
  fill(root,
    pageHead("level", "Level up", "Positions where players around your rating often go wrong. Find the strongest move.", counter),
    h("div.progress", bar),
    h("div.play", h("div.board-col", board.el), panel));

  function position(extra = {}) {
    board.set({ fen: p.fen, orientation: p.side, legal: p.legal, check: p.check, last: p.last, ...extra });
  }

  function show() {
    p = list[i];
    answered = false;
    hinted = false;
    tried = false;
    counter.textContent = `${i + 1} of ${list.length}`;
    bar.style.width = `${(100 * i) / list.length}%`;
    ask();
  }

  function ask() {
    answered = false;
    board.onMove = (uci) => answer(uci);
    position();
    fill(panel,
      h("h2", { style: "margin:0" }, `${side(p.side)} to move. Find the strongest move.`),
      h("p", { style: "margin:0" }, p.odds),
      h("p.muted.small", { style: "margin:0" }, `${p.yours ? "You were" : "Your opponent was"} here at move ${p.number}, in the game you ${p.game}.`),
      h("div.row", h("span.pill", p.label), p.again ? h("span.pill", "again") : null),
      h("div.row",
        button("Hint", () => { hinted = true; position({ hint: p.hint }); }, "small"),
        button("Show answer", () => answer(null), "small"),
        button("Skip", () => next(), "small ghost")));
  }

  async function answer(uci) {
    fill(panel, loading("Checking your move with the engine…"));
    let r;
    try {
      r = await api("/api/level/answer", { id: p.id, uci, hinted });
    } catch (error) {
      toast(error.message, true);
      return alive ? ask() : null;
    }
    if (!alive) return;
    if (!tried) {
      tried = true;
      run.tries++;
      run.you += p.find / 100;
      run.up += p.find_up / 100;
      if (r.correct && !r.hinted) run.solved++;
    }
    answered = true;
    if (uci) sound(r.correct ? "right" : "wrong");
    feedback(uci, r);
  }

  function feedback(uci, r) {
    const arrows = [{ move: r.best_uci, color: GOOD }];
    if (uci && !r.correct) arrows.push({ move: uci, color: BAD });
    position({ legal: [], arrows });
    const walk = (s) => board.set({ fen: s.fen, orientation: p.side, legal: [], last: s.uci });
    const title = r.correct ? (r.also_good ? `Correct: ${r.your.san} works too` : "Correct!") : uci ? "Not this one" : "Here is the answer";
    const game = r.game;
    const who = game.yours ? "you" : "your opponent";
    const yours = r.your && !r.correct ? r.your : null;
    fill(panel,
      h("div.feedback", { class: r.correct ? "ok" : "no" }, uci ? react(r.correct) : null,
        h("h3", title), h("div.small", r.verdict),
        r.hinted ? h("div.small", "Solved with a hint, so it will come back.") : !r.correct && r.counted ? h("div.small", "It comes back another day.") : null),
      yours ? h("div", h("p", { style: "margin:0" }, h("strong", `${yours.san}: `), yours.why),
        yours.in_game ? h("p.small.muted", { style: "margin:4px 0 0" }, "That is the move that was played in the game.")
          : yours.share ? h("p.small.muted", { style: "margin:4px 0 0" }, `Played by ${yours.share} at your level.`) : null) : null,
      yours?.line?.length ? h("div", h("div.small.muted", "What happens after your move"), lineView(yours.line, walk)) : null,
      h("p", { style: "margin:0" }, h("strong", "Best: "), r.best_why || `${r.best_san} was the move.`),
      r.best_line?.length ? h("div", h("div.small.muted", "Best line (click to play through)"), lineView(r.best_line, walk)) : null,
      h("details", h("summary", `In the game ${who} played ${game.san} (${game.share} at your level do)`),
        h("p.small", game.why),
        game.line?.length ? lineView(game.line, walk) : null,
        h("div.row", button("Show it on the board", () => position({ legal: [], arrows: [{ move: game.uci, color: PLAYED }, { move: r.best_uci, color: GOOD }] }), "small"))),
      h("div.row",
        button(i + 1 < list.length ? "Next position" : "Finish", () => next(), "primary"),
        r.correct ? null : button("Try again", () => ask()),
        h("a.btn.small", { href: `#/game/${p.game_id}/${p.ply}` }, "See it in the game")));
    panel.querySelector("button.primary")?.focus({ preventScroll: true });
  }

  function next() {
    answered = false;
    i++;
    if (i < list.length) return show();
    ctx.refresh();
    counter.textContent = `${list.length} of ${list.length}`;
    bar.style.width = "100%";
    board.set({ ...board.state, legal: [] });
    const you = Math.round(run.you), up = Math.round(run.up);
    const lv = data.level;
    fill(panel,
      h("h2", { style: "margin:0" }, "Set complete"),
      run.tries ? [
        h("div.rush-score", `${run.solved} / ${run.tries}`),
        h("p", { style: "margin:0" }, `In the same position${run.tries === 1 ? "" : "s"} a typical player around ${lv.you_rating} would solve about ${you}, one around ${lv.up_rating} about ${up}.`),
        h("p.muted", { style: "margin:0" }, run.solved > up ? "Ahead of the level above, with time to think. Now take that care into your games."
          : run.solved >= you ? "At or above your level. The ones you missed will come back."
            : "Below what is typical this time. Look at what the best move attacked or defended, and try them again when they return."),
      ] : h("p", { style: "margin:0" }, "You skipped every position, so there is nothing to score."),
      h("div.row",
        h("a.btn.primary", { href: back }, plan ? "Back to today’s plan" : "Back to Level up"),
        plan ? null : button("Another set", () => ctx.rerender())));
  }

  show();
  return {
    destroy() { alive = false; ctx.refresh(); },
    onKey(e) { if (answered && e.key === "ArrowRight" && i < list.length) next(); },
  };
}
