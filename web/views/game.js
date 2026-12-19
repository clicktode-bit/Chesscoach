// Reviewing one of your games.
import { api, h, fill, button, date, grade, toast, rich, segmented, GRADES, loading, resultPill } from "../ui.js";
import { icon } from "../icons.js";
import { lineView, START_FEN } from "../board.js";
import { studio, moveTalk, threatArrows, GREEN, RED } from "../studio.js";
import { evalGraph, clockBars } from "../charts.js";
import { sound } from "../sound.js";
import { bubble, face, says, opening, react, voiceNow } from "../voice.js";

// Moves that count as solving a position again.
const GOOD = ["brilliant", "great", "best", "excellent", "book"];
// Which list sits under the review, and which tab of the side panel is open; remembered while the app is open.
let listTab = "moves";
let sideTab = "review";
const SIDE_TABS = [["review", "Review"], ["engine", "Engine"], ["moves", "Moves"]];
// The grades in the report, in chess.com's order.
const REPORT = ["brilliant", "great", "tricky", "book", "best", "excellent", "good", "inaccuracy", "mistake", "miss", "blunder"];
// The short list, for people who fold the table up.
const MAIN_GRADES = ["brilliant", "great", "tricky", "best", "mistake", "miss", "blunder"];
let allGrades = true; // chess.com's screenshots show the whole table

const label = (m) => `${m.number}${m.color === "white" ? "." : "…"} ${m.san}`;

export default async function gameView(root, args, ctx) {
  const id = Number(args[0]);
  let data = await api(`/api/games/${id}`);
  const { game } = data;
  let moves = data.moves;
  const analysed = () => data.game.status === "done" && moves[0]?.grade;
  let index = 0;            // number of game moves shown on the board
  let explored = [];        // moves tried away from the game
  let walk = null;          // { timer, paused } while the coach is walking through the game
  let retry = null;         // { plies, at, solved, missed, tried, done } while mistakes are being replayed
  let alive = true;
  let token = 0;
  const seen = new Set();   // your mistakes that have been on screen
  // A link to a move opens the position just after it.
  if (args[1] !== undefined) index = Math.max(0, Math.min(moves.length, (Number(args[1]) || 0) + 1));

  const kit = studio({ ctx, onMove: (uci, before) => (retry ? attempt(uci) : explore(uci, before)).catch((e) => toast(e.message, true)),
    onStep: followLine, onReset: () => go(0) });
  kit.setOrientation(game.user_color);
  const detail = h("div.card.stack", { style: "gap:10px", "aria-live": "polite" });
  const coachBar = h("div.coach-bar");
  const list = h("div");
  const listHead = h("div");
  let graph = null, mini = null; // mini: the small copy in the Game Review card
  let clock = null; // seconds per move, under the move list
  const graphHost = h("div");
  const topName = h("div.player.ana-top"), bottomName = h("div.player");
  const summary = h("div");

  const fenAt = (i) => (i < moves.length ? moves[i].fen : data.final_fen) || START_FEN;
  const myMistake = (m) => m && m.color === game.user_color && m.loss >= 10 && m.uci !== m.best_uci;
  const voice = voiceNow;
  const history = (i) => (moves.length ? { start: moves[0].fen, history: moves.slice(0, i).map((m) => m.uci) } : null);

  function names() {
    const me = { name: game.user_name || "You", rating: game.user_rating, acc: game.user_accuracy };
    const them = { name: game.opp_name || "Opponent", rating: game.opp_rating, acc: game.opp_accuracy };
    const bottom = kit.orientation === game.user_color ? me : them;
    const top = bottom === me ? them : me;
    const row = (p) => [h("span.row", { style: "gap:9px" }, h("span.avatar", (p.name || "?")[0]), h("span", p.name), p.rating ? h("span.muted.mono.small", String(p.rating)) : null),
      p.acc != null ? h("span.pill.mono", `${p.acc}% accuracy`) : null];
    fill(topName, row(top));
    fill(bottomName, row(bottom));
  }

  function flip() {
    kit.flip();
    names();
  }

  // Keep the current move in view without scrolling the whole page.
  function highlight(i) {
    for (const el of list.querySelectorAll("button[data-i]")) {
      const active = Number(el.dataset.i) === i;
      el.setAttribute("aria-current", String(active));
      if (!active) continue;
      if (el.offsetTop < list.scrollTop) list.scrollTop = el.offsetTop;
      else if (el.offsetTop + el.offsetHeight > list.scrollTop + list.clientHeight) list.scrollTop = el.offsetTop + el.offsetHeight - list.clientHeight;
    }
  }

  function show(next) {
    const from = index;
    index = Math.max(0, Math.min(moves.length, next));
    explored = [];
    token++;
    const move = moves[index - 1];
    kit.open(fenAt(index), { last: move?.uci || null, cp: analysed() ? (move ? move.eval : moves[0].eval_before) : null,
      history: history(index), extra: threatArrows(move?.explain?.threats), grade: move?.grade || null });
    // Only on arriving at the move, not when the same position is drawn again.
    if (index > from && move?.grade === "brilliant") sound("brilliant");
    graph?.set(analysed() ? index : -1);
    clock?.set(analysed() ? index : -1);
    highlight(index);
    drawDetail(move);
    drawBar();
  }

  // Any step the user takes themselves ends a walkthrough or a retry.
  function go(next) {
    stopWalk();
    retry = null;
    show(next);
  }

  // Looking at a line stops a running walkthrough, but not one waiting at a mistake.
  function halt() {
    if (!walk || walk.paused) return;
    stopWalk();
    drawBar();
  }

  function showBetter(move) {
    halt();
    const arrows = [{ move: move.best_uci, color: GREEN }];
    if (move.uci !== move.best_uci) arrows.push({ move: move.uci, color: RED });
    kit.open(move.fen, { pinned: arrows, cp: move.eval_before });
    toast(`Green: ${move.best_san}. Red: ${move.san}, which was played.`);
  }

  const lineStep = (step) => { halt(); kit.open(step.fen, { last: step.uci }); };

  // ------------------------------------------------------------ keeping track of what you have reviewed
  const mistakePlies = () => data.overview?.mistakes || [];

  async function markReviewed(score = {}) {
    data.review = { found: data.review?.found ?? null, total: data.review?.total ?? null, ...score };
    try {
      data.review = (await api(`/api/games/${id}/reviewed`, score)).review;
    } catch (error) {
      toast(error.message, true);
    }
  }

  function saw(move) {
    const all = mistakePlies();
    if (!all.includes(move.ply)) return;
    seen.add(move.ply);
    if (!data.review && all.every((ply) => seen.has(ply))) markReviewed();
  }

  function reviewNote() {
    const all = mistakePlies(), r = data.review;
    if (r) return h("div.small.reviewed-note", "✓ Reviewed", r.found != null ? ` · replayed: ${r.found} of ${r.total} found at the first try` : "");
    if (!all.length) return null;
    return h("div.small.muted", `This game counts as reviewed once you have looked at ${all.length === 1 ? "your mistake" : `all ${all.length} of your mistakes`} or replayed ${all.length === 1 ? "it" : "them"}.`);
  }

  // ------------------------------------------------------------ the coach's overview and each move
  // Chess.com's Game Review card: the coach, the graph, both players' accuracy, how many moves of
  // each kind they made, and the button that starts the review. White is on the left, as there.
  function report() {
    const counts = data.game.summary;
    const o = data.overview;
    const side = (c) => (c === game.user_color
      ? { name: game.user_name || "You", rating: game.user_rating, phase: "you" }
      : { name: game.opp_name || "Opponent", rating: game.opp_rating, phase: "them" });
    const w = side("white"), b = side("black");
    const cells = [h("span"), h("strong.cr-name", { title: w.name }, w.name), h("span"), h("strong.cr-name", { title: b.name }, b.name),
      h("span.cr-label", "Players"), h("span.avatar.big", w.name[0]), h("span"), h("span.avatar.big", b.name[0])];
    if (counts) {
      const acc = (c) => counts[c].accuracy != null ? String(counts[c].accuracy) : "—";
      cells.push(h("span.cr-label", "Accuracy"), h("span.cr-box.white", acc("white")), h("span"), h("span.cr-box.black", acc("black")),
        h("hr.cr-line"));
      for (const k of REPORT) {
        if (!allGrades && !MAIN_GRADES.includes(k)) continue;
        // A Tricky move is counted as Tricky, not again as the Good move or Inaccuracy it also is.
        const hidden = (c) => o.tricky?.[c] || {};
        const total = (c) => (k === "tricky" ? Object.values(hidden(c)).reduce((a, b) => a + b, 0) : (counts[c].counts[k] || 0) - (hidden(c)[k] || 0));
        const n = (c) => h("span.cr-num", { class: "c-" + k }, String(total(c)));
        cells.push(h("span.cr-label", GRADES[k][1]), n("white"), h("span.cr-icon", grade(k)), n("black"));
      }
      cells.push(h("button.cr-more", { type: "button", title: allGrades ? "Show fewer" : "Show every kind of move", "aria-expanded": String(allGrades),
        onclick: (e) => { allGrades = !allGrades; const card = report(); e.currentTarget.closest(".cr-card").replaceWith(card); card.querySelector(".cr-more").focus(); } }, h("span", { style: `display:inline-block;transform:rotate(${allGrades ? -90 : 90}deg)` }, icon("chevron", 18))));
    }
    if (o.phases.length) {
      cells.push(h("hr.cr-line"));
      for (const p of o.phases) {
        const pct = (s) => { const v = p[s.phase]; return h("span.cr-phase", v == null ? "—" : `${v}%`); };
        cells.push(h("span.cr-label", p.phase[0].toUpperCase() + p.phase.slice(1)), pct(w), h("span"), pct(b));
      }
    }
    return h("div.cr-card",
      h("div.cr-head", "★ Game Review"),
      h("div.cr-coach", face(voice()), h("div.cr-bubble", voice() === "hikaru" ? opening(voice()) + " " : "", o.headline.replace(/\.$/, "") + ".")),
      h("div.cr-graph", mini.el),
      o.opening_record ? h("div.small.muted", { style: "margin:2px 2px 8px" }, o.opening_record) : null,
      h("div.cr-grid", cells),
      button("Start Review", startReview, "primary cr-start"),
      mistakePlies().length ? button(`Retry my mistakes (${mistakePlies().length})`, () => startRetry(mistakePlies(), true), "small") : null);
  }

  function startReview() {
    retry = null;
    stopWalk();
    index = 0;
    toggleWalk();
  }

  function drawOverview() {
    const o = data.overview;
    // The card is the whole start screen, as on chess.com; the coach's longer notes fold away under it.
    fill(detail,
      report(),
      reviewNote(),
      h("details.cr-notes", h("summary", "More from the coach"),
        h("div.stack", { style: "gap:10px;margin-top:10px" },
          h("div.story", o.story.map((s) => rich(s))),
          o.moments.length ? h("div", h("div.small.muted", "Key moments: press one to see it"), o.moments.map((m) =>
            h("button.moment-row", { type: "button", onclick: () => go(m.ply + 1) }, grade(m.grade),
              h("span", h("strong.mono", m.title), h("span.small.muted", m.text))))) : null,
          o.lesson ? h("div.lesson", h("strong", o.lesson.title), h("p", o.lesson.tip),
            h("div.row", button(`See ${o.lesson.move}`, () => go(o.lesson.ply + 1), "small"),
              o.lesson.links.map((l) => h("a.btn.small", { href: l.href }, l.label)))) : null)));
  }

  function drawDetail(move) {
    if (!analysed()) {
      const status = data.game.status;
      fill(detail,
        status === "error" ? [h("h2", "Analysis failed"), h("p", data.game.error || ""), button("Try again", async () => { await api(`/api/games/${id}/analyze`, {}); await reload(); await ctx.refresh(); }, "primary")]
          : [h("h2", "Waiting for the full review"), loading(status === "running" ? "Stockfish is working on this game…" : "This game is next in the queue."),
             ctx.state.jobs.paused ? h("p.muted", "Analysis is paused. Resume it from the sidebar.") : h("p.muted.small", "You can already step through the moves.")]);
      return;
    }
    if (!move) return drawOverview();
    saw(move);
    const e = move.explain;
    const mine = move.color === game.user_color;
    const bad = move.loss >= 5 && move.uci !== move.best_uci;
    const text = (value, strong, cls = "") => (value ? h("p", { class: cls, style: "margin:0" }, strong ? h("strong", strong) : null, value) : null);
    const paused = walk?.paused ? h("div.feedback.no", h("strong", "Stop here: this one cost you."),
      h("div.row", { style: "margin-top:8px" }, button("Find something better", () => startRetry([move.ply]), "small primary"), button("Continue the walk", resumeWalk, "small"))) : null;
    fill(detail,
      h("div.spread",
        h("h2", { style: "margin:0;display:flex;gap:9px;align-items:center" }, grade(move.explain.tricky ? "tricky" : move.grade), h("span.mono", label(move))),
        h("span.small.muted", `${GRADES[e.tricky ? "tricky" : move.grade]?.[1] || ""}${mine ? "" : " · opponent"}`)),
      paused,
      bubble(voice(), says(voice(), move, mine), ...(bad ? [text(e.why), text(e.better, "Better: "), text(e.does, "What it does: ", "small")]
        : [text(e.does, "What it does: "), text(e.why), text(e.idea, null, "small"), text(e.reply, null, "small")]).filter(Boolean)),
      e.tricky ? h("p.small", { style: "margin:0" }, h("strong", "Tricky: "), e.tricky) : null,
      e.threats.length ? h("div.small.muted.blue-key", `Blue: what ${move.san} now threatens.`) : null,
      move.peers ? h("p.small.crowd", { style: "margin:0" }, move.peers) : null,
      h("p.small.muted.mono", { style: "margin:0" }, `${e.eval_before} → ${e.eval_after}`,
        move.time_spent != null ? ` · ${move.time_spent}s spent` : "", e.swing ? ` · ${e.swing}` : ""),
      bad && e.punish_line.length ? h("div", h("div.small.muted", "How it gets punished"), lineView(e.punish_line, lineStep)) : null,
      e.best_line.length ? h("div", h("div.small.muted", bad ? "What should have happened" : "Engine line from before this move"), lineView(e.best_line, lineStep)) : null,
      h("div.row",
        index < moves.length ? button("Next", () => go(index + 1), "small primary") : null,
        move.uci !== move.best_uci ? button("Show the better move", () => showBetter(move), bad ? "primary small" : "small") : null,
        myMistake(move) ? button("Retry this position", () => startRetry([move.ply]), "small") : null,
        mine && move.uci !== move.best_uci ? button(move.card ? "In your cards" : "Add to blunder cards", async () => {
          await api("/api/cards/add", { game_id: id, ply: move.ply });
          move.card = true;
          toast("Added. It will appear in today’s card queue.");
          drawDetail(move);
          ctx.refresh();
        }, "small") : null,
        button("Play it out", () => { sessionStorage.setItem("practice", JSON.stringify({ fen: move.fen, label: `From your game vs ${game.opp_name}` })); ctx.go("#/play/position"); }, "small"),
        button("Ask coach", () => { sessionStorage.setItem("ask", JSON.stringify({ text: "Explain this move", game_id: id, ply: move.ply })); ctx.go("#/coach"); }, "small")));
  }

  function drawBar() {
    panes.review.classList.toggle("overview", !!analysed() && index === 0 && !retry && !walk);
    coachBar.hidden = !analysed();
    if (!analysed()) return;
    const mistakes = data.overview?.mistakes || [];
    fill(coachBar,
      button("Overview", () => go(0), index === 0 && !retry ? "small selected-3d" : "small"),
      button(!walk ? "▶ Walk me through" : walk.paused ? "▶ Continue" : "❚❚ Pause", toggleWalk, "small"),
      mistakes.length ? button(retry ? "Stop retrying" : `Retry my mistakes (${mistakes.length})`, () => (retry ? go(index) : startRetry(mistakes, true)), "small primary") : null);
  }

  // ------------------------------------------------------------ walking through the game
  function readingTime(move) {
    const e = move.explain;
    const length = (e.does + e.why + e.better + e.idea).length;
    return Math.max(2600, Math.min(12000, 1800 + length * 32));
  }

  function stopWalk() {
    if (!walk) return;
    clearTimeout(walk.timer);
    walk = null;
  }

  function walkOn() {
    if (!walk || !alive) return;
    show(index + 1);
    const move = moves[index - 1];
    if (myMistake(move)) {
      walk.paused = true;
      drawDetail(move);
    } else if (index >= moves.length) {
      walk = null;
      toast("That was the whole game.");
    } else {
      walk.timer = setTimeout(walkOn, readingTime(move));
    }
    drawBar();
  }

  function resumeWalk() {
    if (!walk) return;
    walk.paused = false;
    if (index >= moves.length) {
      walk = null;
      show(index);
    } else walkOn();
  }

  function toggleWalk() {
    if (walk?.paused) return resumeWalk();
    if (walk) {
      stopWalk();
      return drawBar();
    }
    if (retry || explored.length || index >= moves.length) {
      retry = null;
      show(index >= moves.length ? 0 : index);
    }
    walk = { timer: 0, paused: false };
    toReview();
    walkOn();
  }

  // ------------------------------------------------------------ replaying your mistakes
  function startRetry(plies, whole = false) {
    stopWalk();
    toReview();
    retry = { plies, whole, at: 0, solved: 0, tries: 0, missed: [], found: [] };
    ask();
  }

  function retryHead(move) {
    return h("div", h("div.small.muted", retry.plies.length > 1 ? `Retry my mistakes · ${retry.at + 1} of ${retry.plies.length}` : "Retry this position"),
      h("h2", { style: "margin:0" }, `Move ${move.number}: find something better`));
  }

  const current = () => moves[retry.plies[retry.at]];
  const missed = () => { if (!retry.tried) { retry.tried = true; retry.missed.push(current().ply); } };

  function ask() {
    const move = current();
    retry.tried = false;
    explored = [];
    token++;
    index = move.ply;
    graph?.set(index);
    clock?.set(index);
    highlight(index);
    question();
    drawBar();
  }

  // The position before the mistake, with nothing from the engine on show.
  function question() {
    const move = current();
    token++;
    retry.done = false;
    kit.open(move.fen, { last: moves[move.ply - 1]?.uci || null, quiet: true });
    fill(detail, retryHead(move),
      h("p", { style: "margin:0" }, `${move.color === "white" ? "White" : "Black"} to move. In the game you played `, h("strong", move.san), ` (${(GRADES[move.grade]?.[1] || "a slip").toLowerCase()}). Make your move on the board.`),
      h("div.row", button("Show the answer", answer, "small"), skipButton()));
  }

  const skipButton = (primary = false) => button(retry.at + 1 < retry.plies.length ? (retry.done ? "Next one" : "Skip") : "Finish",
    () => { if (!retry.done) missed(); nextOne(); }, primary ? "small primary" : "small");

  function nextOne() {
    retry.at++;
    if (retry.at < retry.plies.length) ask();
    else finishRetry();
  }

  async function attempt(uci) {
    const move = current();
    const mine = ++token;
    const next = await api("/api/position", { fen: move.fen, uci });
    if (mine !== token || !alive || !retry) return;
    kit.open(next.fen, { last: uci, quiet: true, locked: true });
    fill(detail, retryHead(move), loading("Stockfish is checking your move…"));
    const prior = moves[move.ply - 1];
    let verdict;
    try {
      verdict = await api("/api/judge", { fen: move.fen, uci, previous: prior ? { fen: prior.fen, uci: prior.uci } : null });
    } catch (error) {
      if (mine === token && retry) question();
      throw error;
    }
    if (mine !== token || !alive || !retry) return;
    retry.tries++;
    const good = uci === move.best_uci || GOOD.includes(verdict.grade);
    if (good) {
      if (!retry.tried) { retry.tried = true; retry.solved++; retry.found.push(move.ply); }
      retry.done = true;
    } else missed();
    fill(detail, retryHead(move),
      h("div.feedback", { class: good ? "ok" : "no" }, react(good),
        h("h3", good ? `Yes: ${next.san}` : `Not ${next.san}`),
        good ? h("p", { style: "margin:0" }, verdict.does, uci === move.best_uci ? " That is the engine's first choice." : ` The engine's first choice was ${move.best_san}.`)
          : h("p", { style: "margin:0" }, uci === move.uci ? "That is the move you played in the game. " : "", verdict.why || "Better than the game, but there is something stronger.")),
      !good && verdict.punish_line.length ? h("div", h("div.small.muted", "What follows"), lineView(verdict.punish_line, (s) => kit.open(s.fen, { last: s.uci, quiet: true, locked: true }))) : null,
      h("div.row", good ? [skipButton(true), button("Show the line", answer, "small")]
        : [button("Try again", question, "small primary"), button("Show the answer", answer, "small"), skipButton()]));
  }

  function answer() {
    const move = current();
    retry.tries++;
    missed();
    retry.done = true;
    token++;
    const arrows = [{ move: move.best_uci, color: GREEN }, { move: move.uci, color: RED }];
    kit.open(move.fen, { pinned: arrows, cp: move.eval_before, locked: true });
    fill(detail, retryHead(move),
      h("p", { style: "margin:0" }, `Green: ${move.best_san}. Red: ${move.san}, which you played.`),
      move.explain.better ? h("p", { style: "margin:0" }, move.explain.better) : null,
      move.explain.why ? h("p.small", { style: "margin:0" }, move.explain.why) : null,
      move.explain.best_line.length ? h("div", h("div.small.muted", "What should have happened"), lineView(move.explain.best_line, (s) => kit.open(s.fen, { last: s.uci, locked: true }))) : null,
      h("div.row", skipButton(true), button("Try it again", question, "small")));
  }

  function finishRetry() {
    const done = retry;
    retry = null;
    // Only a replay of every mistake gives the game a score; a second round on the missed ones does not.
    const all = mistakePlies();
    if (done.whole && done.tries) markReviewed({ found: done.solved, total: done.plies.length });
    else if (!data.review && all.every((ply) => done.plies.includes(ply) || seen.has(ply))) markReviewed();
    const waiting = () => done.missed.filter((ply) => !moves[ply].card);
    const add = waiting().length ? button(`Add ${waiting().length} missed position${waiting().length === 1 ? "" : "s"} to blunder cards`, async () => {
      for (const ply of waiting()) {
        await api("/api/cards/add", { game_id: id, ply });
        moves[ply].card = true;
      }
      add.replaceWith(h("span.pill", "in your cards"));
      ctx.refresh();
    }, "small") : null;
    drawBar();
    const would = h("p.small", { style: "margin:0" });
    if (done.found.length) api(`/api/games/${id}/accuracy_if`, { plies: done.found }).then((a) => {
      if (a.if_found > a.now) would.textContent = `Had you played the engine's choice ${done.found.length === 1 ? "there" : "in those positions"}, your accuracy would have been ${a.if_found}% instead of ${a.now}%.`;
    }).catch(() => {});
    fill(detail,
      h("h2", { style: "margin:0" }, "Retry finished"),
      h("p", { style: "margin:0" }, `You found a strong move at the first try in ${done.solved} of ${done.plies.length} position${done.plies.length === 1 ? "" : "s"}.`),
      would,
      done.missed.length ? h("p.muted.small", { style: "margin:0" }, waiting().length ? "Blunder cards bring positions back on later days." : "The ones you missed are already in your blunder cards.") : null,
      h("div.row", add, button("Back to the overview", () => go(0), "primary small"),
        done.missed.length ? button("Retry the missed ones", () => startRetry(done.missed), "small") : null));
  }

  // ------------------------------------------------------------ trying your own moves
  function exploring(verdictBox) {
    fill(detail,
      h("h2", { style: "margin:0" }, "Trying your own line"),
      h("div.small.muted.mono", explored.map((m) => m.san).join(" ")),
      verdictBox,
      h("div.row",
        button("Undo", () => {
          explored.pop();
          if (!explored.length) return go(index);
          const last = explored[explored.length - 1];
          token++;
          kit.open(last.after, { last: last.uci });
          exploring(h("p.muted", "Move undone."));
        }, "small"),
        button("Analysis board", () => { sessionStorage.setItem("analyse", kit.fen); ctx.go("#/analysis"); }, "small"),
        button("Back to the game", () => go(index), "primary small")));
  }

  function followLine(steps) {
    stopWalk();
    retry = null;
    token++;
    explored = steps.map((s) => ({ uci: s.uci, san: s.san, after: s.fen }));
    const last = steps[steps.length - 1];
    kit.open(last.fen, { last: last.uci });
    exploring(h("p.muted", "Following a suggested line."));
    drawBar();
  }

  // The move that led to a position, so that taking back on that square is described as such.
  function leadingTo(fen) {
    const tried = explored[explored.length - 1];
    if (tried) return tried.after === fen && tried.before ? { fen: tried.before, uci: tried.uci } : null;
    const played = moves.find((m) => fenAt(m.ply + 1) === fen);
    return played ? { fen: played.fen, uci: played.uci } : null;
  }

  async function explore(uci, before) {
    if (!alive) return;
    stopWalk();
    retry = null;
    const mine = ++token;
    const previous = leadingTo(before);
    const next = await api("/api/position", { fen: before, uci });
    if (mine !== token || !alive) return;
    explored.push({ uci, san: next.san, before, after: next.fen });
    kit.open(next.fen, { last: uci });
    const verdictBox = h("div.stack", { style: "gap:8px" }, loading("Judging your move…"));
    exploring(verdictBox);
    drawBar();
    try {
      const verdict = await api("/api/judge", { fen: before, uci, previous });
      if (mine !== token || !alive || !verdictBox.isConnected) return;
      kit.mark(threatArrows(verdict.threats), verdict.grade);
      fill(verdictBox, moveTalk(verdict, next.san, lineStep));
    } catch (error) {
      fill(verdictBox, h("p", error.message));
    }
  }

  // ------------------------------------------------------------ move list and summary
  function buildList() {
    const talk = listTab === "talk" && analysed();
    fill(listHead, analysed() ? segmented([["moves", "Moves"], ["talk", "Every move explained"]], listTab, (value) => { listTab = value; buildList(); highlight(index); }) : null);
    list.className = talk ? "talk" : "moves";
    if (talk) {
      fill(list, moves.map((m, i) => {
        const bad = m.loss >= 5 && m.uci !== m.best_uci;
        return h("button", { type: "button", "data-i": String(i + 1), onclick: () => go(i + 1) },
          h("span.talk-head", grade(m.grade), h("span.mono", label(m)), m.color === game.user_color ? h("span.pill", "you") : null),
          h("span.small", bad ? `${m.explain.why} ${m.explain.better}` : m.explain.does));
      }));
      return;
    }
    const cells = [];
    let number = null;
    moves.forEach((m, i) => {
      if (m.number !== number) {
        number = m.number;
        cells.push(h("span.no", `${number}.`));
        if (m.color === "black") cells.push(h("span", "…"));
      }
      cells.push(h("button", { type: "button", "data-i": String(i + 1), onclick: () => go(i + 1) }, m.san,
        m.grade && !["good", "excellent", "book"].includes(m.grade) ? grade(m.grade) : null));
    });
    fill(list, cells);
  }

  // The eval graph, plus the average centipawn loss, which the report on the start screen leaves out.
  function buildSummary() {
    graph = mini = clock = null;
    if (!analysed()) { fill(graphHost); fill(summary); return; }
    graph = evalGraph(moves, go);
    mini = evalGraph(moves, go);
    fill(graphHost, graph.el);
    const counts = data.game.summary;
    const me = game.user_color, them = me === "white" ? "black" : "white";
    clock = clockBars(moves, me, go);
    fill(summary,
      clock ? h("div", { style: "margin-top:8px" }, h("div.small.muted", "Time spent per move: yours green, your costly moves highlighted, your opponent's grey."), clock.el) : null,
      h("p.small.muted", { style: "margin:4px 2px 0" }, `Average centipawn loss: you ${counts[me].acpl}, opponent ${counts[them].acpl}.`));
  }

  function mistakeJump(direction) {
    const errors = moves.filter((m) => m.color === game.user_color && m.loss >= 10).map((m) => m.ply + 1);
    const next = direction > 0 ? errors.find((i) => i > index) : [...errors].reverse().find((i) => i < index);
    if (next === undefined) toast(direction > 0 ? "No later mistakes." : "No earlier mistakes.");
    else go(next);
  }

  async function reload() {
    data = await api(`/api/games/${id}`);
    Object.assign(game, data.game);
    moves = data.moves;
    seen.clear();
    names();
    buildList();
    buildSummary();
    go(index);
  }

  const step = (name, title, action) => h("button.square", { type: "button", title, "aria-label": title, onclick: action }, icon(name, 20));
  // The flip button beside the board keeps the player names the right way round.
  kit.tools.firstChild.replaceWith(h("button.square", { type: "button", title: "Flip the board (F)", "aria-label": "Flip the board", onclick: flip }, icon("flip", 20)));

  // The side panel has tabs, as on chess.com: the review with the coach, the engine, and the moves.
  const [best, depthRow, lines, people] = kit.panel;
  const panes = {
    review: h("div.stack.pane", { style: "gap:12px" }, best, coachBar, detail),
    engine: h("div.stack.pane", { style: "gap:12px" }, depthRow, lines, people, kit.options),
    moves: h("div.stack.pane", { style: "gap:8px" }, h("div.card.stack", { style: "padding:10px;gap:8px" }, listHead, list), summary),
  };
  const tabBar = h("div.side-tabs", { role: "tablist" });
  function drawTabs() {
    if (!panes[sideTab]) sideTab = "review";
    fill(tabBar, SIDE_TABS.map(([id, label]) => h("button", { type: "button", role: "tab", "aria-selected": String(sideTab === id),
      onclick: () => { sideTab = id; drawTabs(); if (id === "moves") highlight(index); } }, label)));
    for (const [id, pane] of Object.entries(panes)) pane.hidden = id !== sideTab;
  }
  drawTabs();
  // A walk or a retry talks in the review tab, so it is brought to the front.
  const toReview = () => { if (sideTab !== "review") { sideTab = "review"; drawTabs(); } };
  root.classList.add("wide");
  fill(root,
    h("div.page-head",
      h("div", h("h1", `vs ${game.opp_name || "Unknown"}`),
        h("div.row.muted.small", resultPill(game.result), game.termination ? `by ${game.termination}` : null,
          h("span", [game.opening, game.time_class, game.time_control, date(game.end_time)].filter(Boolean).join(" · ")))),
      h("div.row",
        game.url ? h("a.btn.small", { href: game.url, target: "_blank", rel: "noreferrer" }, "Open on site ↗") : null,
        button("Re-analyse", async () => { await api(`/api/games/${id}/analyze`, {}); await reload(); await ctx.refresh(); }, "small"),
        button("Delete", async () => {
          if (!confirm("Delete this game and its blunder cards from Chess Coach?")) return;
          await api(`/api/games/${id}/delete`, {});
          ctx.go("#/games");
        }, "small danger"))),
    h("div.ana.game",
      topName, kit.bar.el, kit.board.el, kit.tools,
      h("div.ana-bottom",
        bottomName,
        h("div.navbar",
          step("first", "First move", () => go(0)), step("left", "Previous move", () => go(index - 1)),
          h("div.middle", button("‹ Previous mistake", () => mistakeJump(-1), "small"), button("Next mistake ›", () => mistakeJump(1), "small")),
          step("chevron", "Next move", () => go(index + 1)), step("last", "Last move", () => go(moves.length))),
        graphHost),
      h("div.side", tabBar, panes.review, panes.engine, panes.moves)));
  names();
  buildList();
  buildSummary();
  show(index);

  return {
    destroy() { alive = false; stopWalk(); kit.destroy(); },
    onKey(e) {
      const keys = { ArrowLeft: () => go(index - 1), ArrowRight: () => go(index + 1), Home: () => go(0), End: () => go(moves.length), f: flip };
      if (keys[e.key]) { e.preventDefault(); keys[e.key](); }
    },
    onState(state) {
      if (!analysed() && state.jobs.version !== this.version) {
        this.version = state.jobs.version;
        reload().catch(() => {});
      }
    },
  };
}
