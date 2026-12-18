// The exercises beyond puzzles: one frame (position on the left, coach on the right) and a player for each.
import { api, h, fill, button, empty, loading, pageHead, toast } from "../ui.js";
import { Board, lineView, parseFen } from "../board.js";
import { sound } from "../sound.js";

const GOOD = "#6aaa0a", BAD = "#e0493f", ASK = "#4a90d9", OTHER = "#8b6fd0";
const EMPTY = "8/8/8/8/8/8/8/8 w - - 0 1";
const side = (s) => (s === "white" ? "White" : "Black");
const title = (text) => h("h2", { style: "margin:0" }, text);
const line = (text) => h("p", { style: "margin:0" }, text);
const small = (text) => h("p.muted.small", { style: "margin:0" }, text);
const verdict = (right, head, ...rest) => h("div.feedback", { class: right ? "ok" : "no" }, h("h3", { style: "margin:0 0 4px" }, head), rest);
const clockFace = (s) => {
  const n = Math.max(0, Math.ceil(s));
  return `${Math.floor(n / 60)}:${String(n % 60).padStart(2, "0")}`;
};

export const ROOM_IDS = ["pair", "slip", "find", "threat", "openings", "mates", "vision", "blind", "clock", "endgames"];

export default async function room(root, id, rest, ctx) {
  if (id === "endgames") return endgames(root, ctx);
  if (id === "mates" && !rest[0]) return patterns(root, ctx);
  let planned = rest[0] === "plan", count, left = null;
  if (planned) {
    const plan = await api("/api/today");
    const item = plan.items.find((i) => i.kind === "workout" && i.params.exercise === id);
    left = item ? item.target - item.progress : 0;
    if (left > 0) count = left;
    else planned = false;
  }
  return session(root, id, ctx, { pattern: id === "mates" ? rest[0] : null, count, planned });
}

// ------------------------------------------------------------------ the frame

async function session(root, id, ctx, { pattern, count, planned }) {
  fill(root, loading("Choosing positions…"));
  const data = await api("/api/room/start", { exercise: id, pattern, count });
  const back = h("a.btn.small", { href: "#/drills" }, "All drills");
  if (!data.items.length) {
    fill(root, pageHead("drills", data.label, data.text, back), empty("Not enough analysed games yet",
      "This exercise is made from your own games. Link an account or import games, and let the analysis run for a while.",
      h("a.btn.primary", { href: "#/games" }, "My games"), h("a.btn", { href: "#/drills" }, "All drills")));
    return {};
  }

  let alive = true, index = 0, score = 0, answered = 0, over = false, waiting = false, player;
  const timers = new Set();
  const counter = h("span.pill");
  const bar = h("i", { style: "width:0%" });
  const panel = h("div.card.stack", { style: "gap:12px", "aria-live": "polite" });
  const board = new Board({ onMove: (uci) => player.move?.(uci), onSquare: (sq) => player.square?.(sq) });

  const run = {
    id, data, ctx, panel, board, planned,
    get alive() { return alive; },
    get over() { return over; },
    later(fn, ms) {
      const t = setTimeout(() => { timers.delete(t); if (alive && !over) fn(); }, ms);
      timers.add(t);
      return t;
    },
    mark(right) {
      answered++;
      if (right) score++;
      sound(right ? "right" : "wrong");
      bar.style.width = `${(100 * (index + 1)) / data.items.length}%`;
    },
    keep(item, right, extra = {}) {
      api("/api/room/answer", { exercise: id, ref: item.ref, correct: right, ...extra }).catch((error) => toast(error.message, true));
    },
    onward(...others) {
      waiting = true;
      const go = button(index + 1 < data.items.length ? "Next" : "Finish", () => run.next(), "primary");
      queueMicrotask(() => go.focus({ preventScroll: true }));
      return h("div.row", go, others);
    },
    next() {
      if (over) return;
      waiting = false;
      for (const t of timers) clearTimeout(t);
      timers.clear();
      index++;
      if (index >= data.items.length) return run.end();
      show();
    },
    async end(heading = "Set complete") {
      if (over || !alive) return;
      over = true;
      waiting = false;
      for (const t of timers) clearTimeout(t);
      player.stop?.();
      const total = player.counts === "all" ? data.items.length : answered;
      let result = {};
      try {
        result = await api("/api/room/finish", { exercise: id, score, total, pattern, seconds: player.seconds?.() ?? null });
      } catch (error) {
        toast(error.message, true);
      }
      if (!alive) return;
      ctx.refresh();
      bar.style.width = "100%";
      board.set({ ...board.state, legal: [], edit: false, marks: board.state.marks, arrows: board.state.arrows });
      fill(panel,
        title(heading),
        h("div.rush-score", `${score} / ${total}`),
        result.record ? line("A new personal best.") : null,
        player.summary?.(result, { score, total }),
        h("div.row",
          planned ? h("a.btn.primary", { href: "#/today" }, "Back to today’s plan") : button("Another set", () => ctx.rerender(), "primary"),
          h("a.btn", { href: id === "mates" ? "#/drills/mates" : "#/drills" }, id === "mates" ? "All patterns" : "All drills")));
    },
  };

  function show() {
    waiting = false;
    counter.textContent = `${index + 1} of ${data.items.length}`;
    bar.style.width = `${(100 * index) / data.items.length}%`;
    player.show(data.items[index], index);
  }

  player = PLAYERS[id](run);
  fill(root,
    pageHead("drills", data.label, data.text, player.head || null, counter, back),
    h("div.progress", bar),
    h("div.play", h("div.board-col", board.el), panel));
  if (player.intro) player.intro(show);
  else show();

  return {
    destroy() {
      alive = false;
      for (const t of timers) clearTimeout(t);
      player.stop?.();
    },
    onKey(e) {
      if (over) return;
      if (waiting && (e.key === "ArrowRight" || e.key === "Enter")) {
        if (e.key === "Enter" && e.target.closest?.("button, a")) return; // the button handles it
        e.preventDefault();
        run.next();
      } else if (!waiting) player.key?.(e);
    },
  };
}

// ------------------------------------------------------------------ pick the safe move

function pair(run) {
  const { board, panel } = run;
  const letters = ["A", "B"], colours = [ASK, OTHER];
  let item, done, began;

  function choose(uci) {
    if (done) return;
    done = true;
    const right = uci === item.safe;
    run.mark(right);
    run.keep(item, right, { seconds: (performance.now() - began) / 1000 });
    const safe = item.options.find((o) => o.uci === item.safe), bad = item.options.find((o) => o.uci === item.bad);
    const marked = [{ move: item.safe, color: GOOD }, { move: item.bad, color: BAD }];
    const walk = (s) => board.set({ fen: s.fen, orientation: item.side, legal: [], last: s.uci });
    board.set({ fen: item.fen, orientation: item.side, legal: [], last: item.last, check: item.check, arrows: marked });
    fill(panel,
      verdict(right, `${right ? "Right" : "Not that one"}: ${bad.san} was the blunder`, h("div.small", item.why)),
      h("div", h("div.small.muted", `How ${bad.san} gets punished`),
        lineView(item.line, walk)),
      item.best_line.length ? h("div", h("div.small.muted", `How ${safe.san} goes on`), lineView(item.best_line, walk)) : null,
      run.onward(button("Both moves", () => board.set({ fen: item.fen, orientation: item.side, legal: [], arrows: marked }), "small"),
        h("a.btn.small", { href: `#/game/${item.game_id}/${item.ply}` }, "See it in the game")));
  }

  return {
    show(it) {
      item = it;
      done = false;
      began = performance.now();
      board.set({ fen: it.fen, orientation: it.side, legal: it.options.map((o) => o.uci), last: it.last, check: it.check, edit: false,
        arrows: it.options.map((o, k) => ({ move: o.uci, color: colours[k], label: letters[k] })) });
      fill(panel,
        title(`${side(it.side)} to move`),
        small(`${it.yours ? "You" : "Your opponent"} faced this at move ${it.number}, in the game you ${it.game}.`),
        line("One of these two moves is a blunder. Play the other one."),
        h("div.verdicts", it.options.map((o, k) => button(`${letters[k]}: ${o.san}`, () => choose(o.uci), "big"))),
        small("Keys: A or B. You can also move the piece."));
    },
    move: choose,
    key(e) {
      const k = letters.indexOf(e.key.toUpperCase());
      if (k >= 0) choose(item.options[k].uci);
    },
  };
}

// ------------------------------------------------------------------ spot the slip

function slip(run) {
  const { board, panel } = run;
  let item, at, done, began;
  const list = h("div.line.slip-moves");
  const pick = button("This move was the mistake", () => choose(), "primary big");

  function draw() {
    const m = at < 0 ? null : item.moves[at];
    board.set({ fen: m ? m.fen : item.fen, orientation: item.side, legal: [], last: m ? m.uci : item.last, check: m ? m.check : item.check, edit: false });
    fill(list, item.moves.map((mv, i) => h("button", { type: "button", "aria-current": String(i === at), class: done && item.answers[i] ? "slipped" : "",
      title: mv.yours ? "Your move" : "Your opponent’s move", onclick: () => { at = i; draw(); } }, `${mv.number} ${mv.san}`)));
    pick.disabled = at < 0;
    pick.textContent = at < 0 ? "Step to a move first" : `${item.moves[at].san} was the mistake`;
  }

  const step = (d) => { at = Math.max(-1, Math.min(item.moves.length - 1, at + d)); draw(); };

  function choose() {
    if (done || at < 0) return;
    done = true;
    const right = !!item.answers[at];
    const guess = item.moves[at];
    run.mark(right);
    run.keep(item, right, { seconds: (performance.now() - began) / 1000 });
    const hits = Object.entries(item.answers).map(([i, a]) => ({ i: Number(i), a, m: item.moves[Number(i)] }));
    const show = (hit) => {
      at = hit.i;
      draw();
      board.set({ fen: hit.a.fen, orientation: item.side, legal: [], arrows: [{ move: hit.a.best_uci, color: GOOD }, { move: hit.m.uci, color: BAD }] });
    };
    fill(panel,
      verdict(right, right ? "You found it" : `${guess.san} was not it`,
        h("div.small", hits.length > 1 ? "There were two mistakes here; either one counts." : "")),
      list,
      hits.map((hit) => h("div.stack", { style: "gap:6px" },
        h("div", h("strong", `${hit.m.number} ${hit.m.san}`), h("span.muted.small", hit.m.yours ? " · your move" : " · your opponent’s move")),
        h("div.small", hit.a.why),
        hit.a.line.length ? h("div", h("div.small.muted", `How ${hit.m.san} gets punished`),
          lineView(hit.a.line, (s) => board.set({ fen: s.fen, orientation: item.side, legal: [], last: s.uci }))) : null,
        h("div.small", "Better was ", h("strong", hit.a.best_san)),
        h("div.row", button("Show on board", () => show(hit), "small")))),
      run.onward(h("a.btn.small", { href: `#/game/${item.game_id}/${item.ply}` }, "See the game")));
    show(hits.find((x) => x.i === at) || hits[0]);
  }

  return {
    show(it) {
      item = it;
      at = -1;
      done = false;
      began = performance.now();
      fill(panel,
        title("Which move went wrong?"),
        small(`From the game you ${it.game}. Step through the moves of both sides and stop at a blunder.`),
        list,
        h("div.row", button("◀ Back", () => step(-1)), button("Forward ▶", () => step(1))),
        h("div.row", pick),
        small("Keys: left and right arrows to step, Enter to choose."));
      draw();
    },
    key(e) {
      if (done) return;
      if (e.key === "ArrowLeft") step(-1);
      else if (e.key === "ArrowRight") step(1);
      else if (e.key === "Enter" && !e.target.closest?.("button, a")) choose();
    },
  };
}

// ------------------------------------------------------------------ best move, opening fixer, clock sense

function solver(run) {
  const { board, panel, data, id } = run;
  const timed = id === "clock";
  let item, done, hinted, began, left = data.seconds || 0, ticker = null, last = 0;
  const face = timed ? h("span.clock.on", clockFace(left)) : null;
  const log = [];

  function tick() {
    const now = performance.now();
    if (!done) {
      left -= (now - last) / 1000;
      face.textContent = clockFace(left);
      face.classList.toggle("low", left <= 20);
      if (left <= 0) run.end("Time ran out");
    }
    last = now;
  }

  function position(extra = {}) {
    board.set({ fen: item.fen, orientation: item.side, legal: done ? [] : item.legal, last: item.last, check: item.check, edit: false, ...extra });
  }

  function ask() {
    position(hinted ? { hint: item.hint } : {});
    fill(panel,
      title(`${side(item.side)} to move`),
      id === "openings" ? small(`${item.opening || "Opening"}, move ${item.number}. You have reached this ${item.reached} time${item.reached > 1 ? "s" : ""} and gone wrong ${item.times}.`)
        : small(`${item.yours ? "You" : "Your opponent"} faced this at move ${item.number}, in the game you ${item.game}.`),
      line(id === "find" ? "Find the best move. It may attack, defend or just improve."
        : timed ? "Find a good move. Is this one worth a long think?" : "Find the better move."),
      h("div.row",
        timed ? null : button("Hint", () => { hinted = true; position({ hint: item.hint }); }),
        button(timed ? "Skip" : "Show answer", () => play(null), "ghost")));
  }

  async function play(uci) {
    if (done || run.over) return;
    done = true;
    const asked = item;
    const seconds = (performance.now() - began) / 1000;
    board.set({ ...board.state, legal: [] });
    fill(panel, loading("Checking…"));
    let out;
    try {
      out = await api("/api/room/move", { exercise: id, ref: asked.ref, uci, seconds, hinted });
    } catch (error) {
      if (!run.alive) return;
      toast(error.message, true);
      done = false;
      ask();
      return;
    }
    if (!run.alive || run.over || asked !== item) return;
    const right = out.correct && !out.hinted;
    log.push({ right, kind: out.kind, seconds });
    run.mark(right);
    const marks = () => position({ arrows: [{ move: out.best_uci, color: GOOD }, ...(uci && !out.correct ? [{ move: uci, color: BAD }] : [])] });
    marks();
    const walk = (s) => board.set({ fen: s.fen, orientation: item.side, legal: [], last: s.uci });
    const head = out.correct ? (out.hinted ? "Right, with a hint" : out.also_good ? "Good: that works too" : "Correct") : uci ? "Not this one" : "The answer";
    const card = id === "openings" && !right ? button("Add to blunder cards", async (event) => {
      await api("/api/cards/add", { game_id: item.game_id, ply: item.ply });
      event.target.replaceWith(h("span.pill", "in your cards"));
      run.ctx.refresh();
    }, "small") : null;
    fill(panel,
      verdict(out.correct, head, out.note ? h("div.small", out.note) : null, timed ? h("div.small.muted", `You took ${Math.max(1, Math.round(seconds))} s.`) : null),
      out.your && !out.correct ? h("div.stack", { style: "gap:6px" }, h("div.small", h("strong", `${out.your.san}: `), out.your.why),
        out.your.line.length ? lineView(out.your.line, walk) : null) : null,
      h("div.stack", { style: "gap:6px" }, h("div", "Best: ", h("strong", out.best_san)), out.best_why ? h("div.small", out.best_why) : null,
        out.best_line.length ? lineView(out.best_line, walk) : null),
      uci !== out.game.uci && out.game.uci !== out.best_uci ? small(`In the game ${out.game.yours ? "you" : "your opponent"} played ${out.game.san}${out.game.good ? ", which was fine too" : ""}.`)
        : uci && uci === out.game.uci && !out.correct ? small("That is the move from the game.") : null,
      run.onward(button("Arrows", marks, "small ghost"), card, h("a.btn.small", { href: `#/game/${item.game_id}/${item.ply}` }, "See it in the game")));
  }

  return {
    head: face,
    counts: timed ? "all" : "answered",
    intro: timed ? (begin) => {
      board.set({ fen: data.items[0].fen, orientation: data.items[0].side, legal: [] });
      board.el.classList.add("veiled");
      fill(panel,
        title("One clock for all of them"),
        line(`${data.items.length} positions, ${clockFace(data.seconds)} in total. Some need real thought; in others almost any sensible move will do.`),
        small("The clock stops while the coach checks your move and while you read the answer."),
        h("div.row", button("Start", () => {
          board.el.classList.remove("veiled");
          last = performance.now();
          ticker = setInterval(tick, 200);
          begin();
        }, "primary big")));
    } : null,
    show(it) {
      item = it;
      done = false;
      hinted = false;
      began = performance.now();
      last = began;
      ask();
    },
    move: play,
    stop() { clearInterval(ticker); },
    summary() {
      if (!timed) {
        if (id !== "find") return line("Play the good ones from memory next time you reach them.");
        const kinds = [["attack", "Attacking"], ["defence", "Defending"], ["quiet", "Quiet moves"]]
          .map(([k, name]) => [name, log.filter((x) => x.kind === k)]).filter(([, v]) => v.length);
        return h("div.stack", { style: "gap:4px" }, kinds.map(([name, v]) => h("div.spread.small", h("span", name), h("b", `${v.filter((x) => x.right).length} of ${v.length}`))));
      }
      const average = (k) => {
        const v = log.filter((x) => x.kind === k);
        return v.length ? v.reduce((a, x) => a + x.seconds, 0) / v.length : null;
      };
      const hard = average("critical"), easy = average("free");
      const text = hard === null || easy === null ? "Play a whole set to see how you split your time."
        : hard >= easy * 1.4 ? "You spent more time where it mattered. That is the habit."
        : easy >= hard * 1.2 ? "You thought longer on the easy ones than on the critical ones. When pieces can be taken or the king is in danger, stop and look."
        : "You gave the critical and the easy moments about the same time. Slow down when there is one move that matters.";
      return h("div.stack", { style: "gap:6px" },
        hard !== null ? h("div.spread.small", h("span", "Average on critical moments"), h("b", `${Math.round(hard)} s`)) : null,
        easy !== null ? h("div.spread.small", h("span", "Average on free moments"), h("b", `${Math.round(easy)} s`)) : null,
        line(text));
    },
  };
}

// ------------------------------------------------------------------ positions solved move by move

// The shared part of "stop the threat", mate patterns and blindfold mates.
function solving(item, onSolved, onMissed, run, paint) {
  let at = 0, busy = false, over = false;
  const draw = (extra = {}) => paint(item.steps[at], { last: at ? item.steps[at - 1].reply : item.last, live: !busy && !over, ...extra });
  return {
    draw,
    get over() { return over; },
    get at() { return at; },
    step: () => item.steps[at],
    play(uci) {
      if (busy || over) return;
      const s = item.steps[at];
      const mate = s.mates[uci];
      if (!mate && uci !== s.move) {
        over = true;
        return onMissed(uci, s);
      }
      busy = true;
      run.board.set({ fen: mate || s.after, orientation: item.side, legal: [], last: uci, edit: false });
      if (!mate && s.reply && at + 1 < item.steps.length) {
        run.later(() => { at++; busy = false; draw(); }, 320);
        return;
      }
      over = true;
      onSolved(uci);
    },
    giveUp() {
      if (over) return;
      over = true;
      onMissed(null, item.steps[at]);
    },
    // Plays the rest of the solution out on the board.
    replay(from) {
      const frames = [];
      for (let k = from; k < item.steps.length; k++) {
        const s = item.steps[k];
        if (k === from) frames.push({ fen: s.fen });
        frames.push({ fen: s.after, last: s.move });
        if (s.reply && item.steps[k + 1]) frames.push({ fen: item.steps[k + 1].fen, last: s.reply });
      }
      frames.forEach((f, i) => run.later(() => run.board.set({ fen: f.fen, orientation: item.side, legal: [], last: f.last || null, edit: false }), i * 650));
    },
  };
}

function threatPlayer(run) {
  const { board, panel } = run;
  let item, game, hinted, began;

  const paint = (s, { last, live, arrows }) => board.set({ fen: s.fen, orientation: item.side, legal: live ? s.legal : [], check: s.check, last, arrows, edit: false });

  function finish(right, uci, s) {
    run.mark(right);
    run.keep(item, right, { rating: item.rating, seconds: (performance.now() - began) / 1000 });
    const from = game.at;
    if (!right && s) paint(s, { last: item.last, live: false, arrows: [{ move: s.move, color: GOOD }, ...(uci ? [{ move: uci, color: BAD }] : [])] });
    fill(panel,
      verdict(right || !s, s ? (uci ? "Missed" : "The answer") : right ? "Held" : "Right, with the threat shown",
        h("div.small", s ? "The green arrow is the move that holds." : "That deals with it.")),
      item.game && item.played !== item.best_san ? small(`In the game ${item.yours ? "you" : "your opponent"} played ${item.played}.`) : null,
      run.onward(!right && s ? button("Play it through", () => game.replay(from), "small") : null,
        item.game ? h("a.btn.small", { href: `#/game/${item.game_id}/${item.ply}` }, "See it in the game") : null));
  }

  return {
    show(it) {
      item = it;
      hinted = false;
      began = performance.now();
      game = solving(it, () => finish(!hinted), (uci, s) => finish(false, uci, s), run, paint);
      game.draw();
      fill(panel,
        title(`${side(it.side)} to move`),
        small(it.game ? `From the game you ${it.game}.` : `Puzzle rated ${it.rating}.`),
        line("Your opponent has an idea. Work out what it is, then find the move that holds."),
        h("div.row",
          it.threat ? button("Show the threat", () => {
            if (game.over || game.at) return;
            hinted = true;
            game.draw({ arrows: [{ move: it.threat, color: BAD }] });
          }) : null,
          button("Show answer", () => game.giveUp(), "ghost")));
    },
    move: (uci) => game.play(uci),
    summary: () => small("In your games, ask this every move: if I did nothing, what would they play?"),
  };
}

function mates(run) {
  const { board, panel, data } = run;
  let item, game, began = null, spent = 0, penalty = 0, ticker = null;
  const face = h("span.clock.on", "0:00");
  const elapsed = () => spent + penalty + (began === null ? 0 : (performance.now() - began) / 1000);
  const note = h("div", { "aria-live": "polite" });
  const paint = (s, { last, live, arrows }) => board.set({ fen: s.fen, orientation: item.side, legal: live ? s.legal : [], check: s.check, last, arrows, edit: false });

  function stopClock() {
    if (began !== null) spent += (performance.now() - began) / 1000;
    began = null;
  }

  function finish(right, uci, s) {
    stopClock();
    if (!right) penalty += 10;
    face.textContent = clockFace(elapsed());
    run.mark(right);
    run.keep(item, right, { rating: item.rating });
    if (!right) paint(s, { last: item.last, live: false, arrows: [{ move: s.move, color: GOOD }, ...(uci ? [{ move: uci, color: BAD }] : [])] });
    fill(note, verdict(right, right ? "Mate" : "Missed: 10 seconds added"));
    run.later(() => run.next(), right ? 600 : 1900);
  }

  return {
    head: face,
    counts: "all",
    intro(begin) {
      board.set({ fen: EMPTY, orientation: "white", legal: [] });
      fill(panel,
        title(`${data.items.length} mates against the clock`),
        line(data.text),
        data.best ? small(`Your best clean time: ${data.best} s.`) : small("Solve every one to set a best time."),
        small("A wrong move shows the answer and adds 10 seconds."),
        h("div.row", button("Start", () => {
          ticker = setInterval(() => { face.textContent = clockFace(elapsed()); }, 250);
          begin();
        }, "primary big")));
    },
    show(it) {
      item = it;
      game = solving(it, () => finish(true), (uci, s) => finish(false, uci, s), run, paint);
      game.draw();
      began = performance.now();
      fill(note, title(`${side(it.side)} to move and mate`));
      fill(panel, note, small(`Rated ${it.rating}`), h("div.row", button("Show answer", () => game.giveUp(), "small ghost")));
    },
    move: (uci) => game.play(uci),
    seconds: () => Math.round(elapsed() * 10) / 10,
    stop() { stopClock(); clearInterval(ticker); },
    summary(result) {
      const time = Math.round(elapsed() * 10) / 10;
      return h("div.stack", { style: "gap:6px" },
        line(`Time: ${time} s${penalty ? `, including ${penalty} s of penalties` : ""}.`),
        small(result.time_best ? `Best clean time for this pattern: ${result.time_best} s.` : "A best time needs every one solved."));
    },
  };
}

// "Kg1, Qd1, Rf1, pawns f2 g2"
function written(fen, colour) {
  const pieces = Object.entries(parseFen(fen)).filter(([, p]) => p[0] === colour);
  const named = ["K", "Q", "R", "B", "N"].flatMap((k) => pieces.filter(([, p]) => p[1] === k).map(([sq]) => k + sq).sort());
  const pawns = pieces.filter(([, p]) => p[1] === "P").map(([sq]) => sq).sort();
  return [...named, ...(pawns.length ? [`pawns ${pawns.join(" ")}`] : [])].join(", ");
}

function blind(run) {
  const { board, panel } = run;
  let item, from, done, peeked, peeking, began;
  const note = h("div.small", { "aria-live": "polite" });

  function dark(marks = from ? { [from]: "mark-pick" } : null) {
    board.set({ fen: EMPTY, orientation: item.side, legal: [], last: null, check: false, edit: true, marks });
  }

  function finish(right, uci) {
    done = true;
    const s = item.steps[0];
    run.mark(right && !peeked);
    run.keep(item, right && !peeked, { rating: item.rating, seconds: (performance.now() - began) / 1000 });
    board.set({ fen: right ? s.mates[uci] || s.after : s.fen, orientation: item.side, legal: [], edit: false, last: right ? uci : null,
      arrows: right ? [] : [{ move: s.move, color: GOOD }, ...(uci ? [{ move: uci, color: BAD }] : [])] });
    fill(panel,
      verdict(right, right ? (peeked ? "Mate, after a look" : "Mate, without seeing it") : uci ? "Not mate" : "The answer",
        h("div.small", right ? "" : "The green arrow is the mate.")),
      run.onward());
  }

  return {
    show(it) {
      item = it;
      from = null;
      done = false;
      peeked = false;
      peeking = false;
      began = performance.now();
      const fen = it.steps[0].fen;
      const lists = [["w", "White"], ["b", "Black"]];
      fill(note);
      dark();
      fill(panel,
        title(`${side(it.side)} to move and mate in one`),
        h("div.stack.pieces-written", { style: "gap:6px" }, lists.map(([c, name]) => h("div", h("strong", `${name}: `), written(fen, c)))),
        small("Click the square the piece stands on, then the square it goes to."),
        note,
        h("div.row",
          button("Peek (3 s)", () => {
            if (done || peeking) return;
            peeked = peeking = true;
            board.set({ fen, orientation: item.side, legal: [], edit: false });
            run.later(() => { if (!done && item === it) { peeking = false; dark(); } }, 3000);
          }),
          button("Show answer", () => { if (!done) finish(false, null); }, "ghost")),
        small(`Rated ${it.rating} with the board in view.`));
    },
    square(sq) {
      if (done || peeking) return;
      if (!from || from === sq) {
        from = from === sq ? null : sq;
        fill(note, from ? `From ${from}. Now the target square.` : "");
        return dark();
      }
      const s = item.steps[0], move = from + sq;
      const options = s.legal.filter((m) => m.startsWith(move));
      from = null;
      if (!options.length) {
        fill(note, `${move.slice(0, 2)} to ${move.slice(2)} is not a legal move here. Try again.`);
        return dark();
      }
      const uci = options.find((m) => s.mates[m] || m === s.move) || options[0];
      finish(!!s.mates[uci] || uci === s.move, uci);
    },
    summary: () => small("Reading a list into a picture is what you do every time you calculate."),
  };
}

// ------------------------------------------------------------------ board vision

function vision(run) {
  const { board, panel } = run;
  let item, done, began, picked, hidden;
  const log = [];

  function finish(right, shown, extra) {
    done = true;
    run.mark(right);
    run.keep(item, right, { kind: item.kind, seconds: (performance.now() - began) / 1000 });
    log.push({ kind: item.kind, right });
    board.set({ orientation: item.side, legal: [], last: null, check: false, edit: false, ...shown });
    fill(panel, verdict(right, right ? "Right" : "Not quite", extra), run.onward());
  }

  const marksFor = (chosen) => {
    const out = {};
    for (const sq of chosen) out[sq] = "mark-bad";
    for (const sq of item.answer) out[sq] = "mark-good";
    return out;
  };

  function ask() {
    began = performance.now();
    if (item.kind === "where") {
      hidden = true;
      board.set({ fen: EMPTY, orientation: item.side, legal: [], last: null, edit: true });
      fill(panel, title(item.prompt), small("Click the square."));
    } else if (item.kind === "checks") {
      board.set({ fen: item.fen, orientation: item.side, legal: [], last: null, edit: false });
      fill(panel, title(item.prompt), h("div.row.counts", [0, 1, 2, 3, 4, 5].map((n) => button(String(n), () => count(n), "big"))),
        small("Count each piece-and-square once. Keys 0 to 5."));
    } else if (item.kind === "loose") {
      hidden = true;
      board.set({ fen: item.fen, orientation: item.side, legal: [], last: null, edit: true });
      fill(panel, title("Loose pieces"), line(item.prompt), h("div.row", button("Done", () => loose(), "primary big")));
    } else {
      hidden = true;
      board.set({ fen: item.fen, orientation: item.side, legal: [], last: null, edit: true });
      fill(panel, title("Follow the moves"), h("div.moves-written", item.moves.map((s, i) => `${i && s.number.endsWith("...") ? "" : s.number + " "}${s.san}`).join(" ")),
        line(item.prompt), small("The board shows the position before these moves. Click the square."));
    }
  }

  function count(n) {
    if (done) return;
    const right = n === item.answer;
    finish(right, { fen: item.fen, arrows: item.show.map((move) => ({ move, color: GOOD })) },
      h("div.small", `There ${item.answer === 1 ? "is 1 checking move" : `are ${item.answer} checking moves`}.`));
  }

  function loose() {
    if (done) return;
    const right = picked.size === item.answer.length && item.answer.every((sq) => picked.has(sq));
    finish(right, { fen: item.fen, marks: marksFor(picked) }, h("div.small", `Undefended: ${item.answer.join(", ")}.`));
  }

  return {
    show(it) {
      item = it;
      done = false;
      picked = new Set();
      hidden = false;
      if (it.kind !== "where") return ask();
      let left = it.seconds;
      const counting = h("div.rush-score", String(left));
      board.set({ fen: it.fen, orientation: it.side, legal: [], last: null, edit: false });
      const go = () => { if (!hidden && !done && item === it) ask(); };
      fill(panel, title("Memorise this position"), counting, small("Where is everything? One piece will be asked for."), h("div.row", button("I have it", go, "primary")));
      const tick = () => {
        if (hidden || done || item !== it) return;
        left--;
        counting.textContent = String(Math.max(0, left));
        if (left <= 0) go();
        else run.later(tick, 1000);
      };
      run.later(tick, 1000);
    },
    square(sq) {
      if (done) return;
      if (item.kind === "where") {
        const right = item.answer.includes(sq);
        finish(right, { fen: item.fen, marks: marksFor([sq]) }, h("div.small", `It was on ${item.answer[0]}.`));
      } else if (item.kind === "loose") {
        if (picked.has(sq)) picked.delete(sq);
        else picked.add(sq);
        board.set({ fen: item.fen, orientation: item.side, legal: [], edit: true, marks: Object.fromEntries([...picked].map((x) => [x, "mark-pick"])) });
      } else if (item.kind === "after") {
        const right = item.answer.includes(sq);
        finish(right, { fen: item.final, marks: marksFor([sq]) }, [h("div.small", `It ends on ${item.answer[0]}. The board now shows the position after the moves.`),
          lineView(item.moves, (s) => board.set({ fen: s.fen, orientation: item.side, legal: [], last: s.uci, edit: false }))]);
      }
    },
    key(e) {
      if (!done && item.kind === "checks" && /^[0-5]$/.test(e.key)) count(Number(e.key));
    },
    summary() {
      const names = { where: "Remembering a board", checks: "Counting checks", loose: "Finding loose pieces", after: "Following moves" };
      return h("div.stack", { style: "gap:4px" }, Object.entries(names).map(([k, name]) => {
        const v = log.filter((x) => x.kind === k);
        return v.length ? h("div.spread.small", h("span", name), h("b", `${v.filter((x) => x.right).length} of ${v.length}`)) : null;
      }));
    },
  };
}

const PLAYERS = { pair, slip, find: solver, openings: solver, clock: solver, threat: threatPlayer, mates, blind, vision };

// ------------------------------------------------------------------ menus

async function patterns(root, ctx) {
  const data = await api("/api/room");
  const info = data.exercises.find((e) => e.id === "mates");
  fill(root,
    pageHead("drills", "Mate patterns", "Flashcards against the clock. Learn the shape and you will see it coming, for you and against you.",
      info.level ? h("span.pill", `Level ${info.level}`) : null, h("a.btn.small", { href: "#/drills" }, "All drills")),
    h("div.exercises", data.patterns.map((p) => h("a.card.exercise", { href: `#/drills/mates/${p.id}` },
      h("strong", p.label),
      h("span.small.muted", p.text),
      h("div.pills", h("span.pill", `${p.count.toLocaleString("en-GB")} puzzles`), p.best ? h("span.pill", `Best ${p.best} s`) : null)))));
  return {};
}

async function endgames(root, ctx) {
  const data = await api("/api/room");
  const card = (e) => {
    const board = new Board();
    board.set({ fen: e.fen, orientation: e.side, legal: [] });
    const aim = e.goal === "win" ? "Win it" : "Hold the draw";
    return h("div.card.scenario.ending",
      board.el,
      h("strong", e.label),
      h("div.small.muted", `You play ${side(e.side)}. ${aim}.`),
      h("details", h("summary", "How to do it"), h("p.small", e.tip)),
      h("div.row",
        button(e.tries ? "Play again" : "Play it out", async () => {
          const game = await api("/api/bots/new", { level: "engine", color: e.side, base: 0, inc: 0, fen: e.fen, label: `${e.label}: ${aim.toLowerCase()}` });
          ctx.go(`#/play/${game.id}`);
        }, "small primary"),
        e.solved ? h("span.pill.res-win", h("span.dot"), "Done") : e.tries ? h("span.pill", `${e.tries} tr${e.tries > 1 ? "ies" : "y"}`) : null));
  };
  fill(root,
    pageHead("drills", "Endgame essentials", "Positions every player should be able to play, against Stockfish at full strength.", h("a.btn.small", { href: "#/drills" }, "All drills")),
    h("div.scenarios", data.endgames.map(card)));
  return {};
}
