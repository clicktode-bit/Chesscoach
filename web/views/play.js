// Sparring against bots around your rating.
import { sound } from "../sound.js";
import { api, h, fill, button, segmented, date, grade, loading, resultPill, clockText, pageHead, toast } from "../ui.js";
import { Board } from "../board.js";

const CONTROLS = [["180+2", "3 min + 2s"], ["300+3", "5 min + 3s"], ["600+0", "10 min"], ["900+10", "15 min + 10s"], ["0+0", "No clock"]];
const choice = { level: "rival", color: "random", control: "300+3" };

export default async function play(root, args, ctx) {
  if (args[0] && /^\d+$/.test(args[0])) return table(root, Number(args[0]), ctx);
  return lobby(root, args[0], ctx);
}

async function lobby(root, mode, ctx) {
  const data = await api("/api/bots");
  let preset = null;

  if (mode === "plan") {
    const plan = await api("/api/today");
    const item = plan.items.find((i) => i.kind === "game");
    if (item) preset = { title: item.title, text: item.detail, fen: item.params.fen, color: item.params.color, base: item.params.base, inc: item.params.inc, level: item.params.level, plan_day: plan.day, plan_item: item.id };
  } else if (mode === "position") {
    const saved = JSON.parse(sessionStorage.getItem("practice") || "null");
    if (saved) preset = { title: "Play it out from this position", text: saved.label, fen: saved.fen, color: saved.fen.split(" ")[1] === "w" ? "white" : "black", base: 0, inc: 0, level: "rival" };
  }

  async function start(options) {
    const game = await api("/api/bots/new", options);
    sound("start");
    ctx.go(`#/play/${game.id}`);
  }

  const levelButtons = h("div.grid", { style: "grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:8px" });
  const drawLevels = () => fill(levelButtons, data.levels.map((l) => h("button", {
    type: "button", "aria-pressed": String(choice.level === l.id), class: choice.level === l.id ? "primary" : "",
    style: "flex-direction:column;gap:2px;padding:12px", onclick: () => { choice.level = l.id; drawLevels(); },
  }, h("strong", l.name), h("span.small.num", `about ${l.elo}`), h("span.small", { style: "opacity:.8;font-weight:400" }, l.blurb))));
  drawLevels();

  let presetCard = null;
  if (preset) {
    const preview = new Board();
    preview.set({ fen: preset.fen || "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1", orientation: preset.color === "black" ? "black" : "white", legal: [] });
    const bot = data.levels.find((l) => l.id === preset.level);
    presetCard = h("div.card", h("div.row", { style: "gap:20px;align-items:flex-start" },
      h("div", { style: "width:240px;display:flex" }, preview.el),
      h("div.stack", { style: "flex:1;min-width:220px;gap:10px" },
        h("h2", { style: "margin:0" }, preset.title),
        h("p", { style: "margin:0" }, preset.text),
        h("p.muted.small", { style: "margin:0" }, `Opponent: ${bot.name} (about ${bot.elo}) · ${preset.base ? `${preset.base / 60} min + ${preset.inc}s` : "no clock"}`),
        h("div.row", button("Start game", () => start(preset), "primary big")))));
  }

  const thinkBox = h("input", { type: "checkbox", checked: data.think_first });
  thinkBox.addEventListener("change", async () => {
    try {
      ctx.setState(await api("/api/settings", { think_first: thinkBox.checked }));
    } catch (error) {
      thinkBox.checked = !thinkBox.checked;
      toast(error.message, true);
    }
  });

  fill(root,
    pageHead("spar", "Sparring", "Bots near your rating that slip up about as often, and as badly, as players of that level do. Each game is reviewed and counts, at lower weight, in your report."),
    data.playing ? h("div.card.notice.spread", "You have a game in progress.", h("a.btn.primary", { href: `#/play/${data.playing}` }, "Resume")) : null,
    presetCard,
    h("div.card.stack", { style: "gap:14px" },
      h("h2", { style: "margin:0" }, preset ? "Or set up a free game" : "New game"),
      levelButtons,
      h("div.row",
        h("div", h("div.small.muted", "You play"), segmented([["white", "White"], ["random", "Random"], ["black", "Black"]], choice.color, (v) => { choice.color = v; })),
        h("div", h("div.small.muted", "Time control"), segmented(CONTROLS, choice.control, (v) => { choice.control = v; }))),
      h("label.check", thinkBox, h("span", "Think first: after move 5, a move made within 3 seconds is held until you move again")),
      h("div.row", button("Play", () => {
        const [base, inc] = choice.control.split("+").map(Number);
        return start({ level: choice.level, color: choice.color, base, inc });
      }, preset ? "" : "primary big"))),
    data.recent.length ? h("div.card", { style: "padding:10px" }, h("h2", { style: "margin:6px 10px 8px" }, "Recent sparring"),
      h("div.scroll-x", h("table", h("tbody", data.recent.map((g) => h("tr.link", { tabindex: "0", onclick: () => ctx.go(`#/play/${g.id}`), onkeydown: (e) => { if (e.key === "Enter") ctx.go(`#/play/${g.id}`); } },
        h("td", g.status === "playing" ? h("span.pill", "in progress") : resultPill(g.result)),
        h("td", `${data.levels.find((l) => l.id === g.level)?.name || g.level} (${g.elo})`),
        h("td.small.muted", `as ${g.user_color} · ${g.base_sec ? `${g.base_sec / 60}+${g.inc_sec}` : "no clock"}`),
        h("td.num", g.user_accuracy != null ? `${g.user_accuracy}%` : ""),
        h("td.small.muted", date(g.ts)))))))) : null);
  return {};
}

async function table(root, id, ctx) {
  let game = await api(`/api/bots/${id}`);
  let alive = true, busy = false, view = null, ticker = null, reviewTimer = null, thinking = null;
  let received = performance.now();
  const board = new Board({ onMove: move });
  const topLine = h("div.player"), bottomLine = h("div.player");
  const panel = h("div.stack", { "aria-live": "polite" });
  const moveList = h("div.moves");
  const status = h("div.card.stack", { style: "gap:10px" });
  const reviewBox = h("div");
  let resignArmed = false;
  let turnBegan = performance.now(), paused = false, held = null; // for "think first"

  fill(root,
    pageHead("spar", `Sparring vs ${game.bot_name}`, game.label || `About ${game.elo} · ${game.base ? `${game.base / 60} min + ${game.inc}s` : "no clock"}`),
    h("div.play.spar", h("div.board-col", topLine, board.el, bottomLine,
      h("div.controls", button("⏮", () => look(0)), button("◀", () => look((view ?? game.moves.length) - 1)), button("▶", () => look((view ?? game.moves.length) + 1)), button("⏭", () => look(game.moves.length)))),
      panel));
  fill(panel, status, h("div.card", { style: "padding:10px" }, moveList), reviewBox);

  function look(i) {
    const n = Math.max(0, Math.min(game.moves.length, i));
    view = n === game.moves.length ? null : n;
    drawBoard();
    drawMoves();
  }

  function drawBoard() {
    const i = view ?? game.moves.length;
    const live = view === null;
    board.set({ fen: game.fens[i], orientation: game.user_color, legal: live && !busy ? game.legal : [], last: game.moves[i - 1] || null, check: live && game.check,
      arrows: live && held ? [{ move: held, color: "#4a90d9" }] : [] });
  }

  // One pause a turn, and none where speed is right: the opening, forced moves, recaptures, time trouble.
  function tooQuick(uci) {
    if (!game.think_first || paused || !game.user_turn || game.legal.length < 2) return false;
    if (Number(game.fen.split(" ")[5]) <= 5 || performance.now() - turnBegan >= 3000) return false;
    if (game.base && game[`${game.user_color}_ms`] - (performance.now() - received) < 20000) return false;
    const last = game.moves.length - 1;
    return !(last >= 0 && game.sans[last].includes("x") && game.moves[last].slice(2, 4) === uci.slice(2, 4));
  }

  const clocks = {};
  function drawPlayers() {
    const mine = game.user_color, theirs = mine === "white" ? "black" : "white";
    for (const [line, color, name] of [[topLine, theirs, `${game.bot_name} bot`], [bottomLine, mine, "You"]]) {
      clocks[color] = game.base ? h("span.clock") : null;
      fill(line, h("span", name), clocks[color] || h("span"));
    }
    tick();
  }

  function tick() {
    if (!game.base) return;
    const elapsed = game.status === "playing" ? performance.now() - received : 0;
    for (const color of ["white", "black"]) {
      const el = clocks[color];
      if (!el) continue;
      const active = game.status === "playing" && game.turn === color && (!busy || thinking !== null);
      const ms = game[`${color}_ms`] - (active ? elapsed : 0);
      el.textContent = clockText(ms);
      el.classList.toggle("on", active);
      el.classList.toggle("low", ms < 20000);
      if (active && ms <= 0 && game.user_turn) {
        busy = true;
        api(`/api/bots/${id}`).then((g) => { busy = false; apply(g); }).catch(() => { busy = false; });
      }
    }
  }

  function drawMoves() {
    const startBlack = game.fens[0].split(" ")[1] === "b";
    const first = Number(game.fens[0].split(" ")[5] || 1);
    const cells = [];
    game.sans.forEach((san, i) => {
      const ply = i + (startBlack ? 1 : 0);
      if (ply % 2 === 0 || i === 0) cells.push(h("span.no", `${first + Math.floor(ply / 2)}.`));
      if (i === 0 && startBlack) cells.push(h("span", "…"));
      cells.push(h("button", { type: "button", "aria-current": String((view ?? game.moves.length) === i + 1), onclick: () => look(i + 1) }, san));
    });
    fill(moveList, cells.length ? cells : h("span.muted.small", { style: "grid-column:1/-1" }, "No moves yet."));
    moveList.scrollTop = moveList.scrollHeight;
  }

  function drawStatus() {
    if (game.status === "playing") {
      resignArmed = false;
      const resign = h("button.small", { type: "button" }, "Resign");
      resign.addEventListener("click", async () => {
        if (!resignArmed) { resignArmed = true; resign.textContent = "Click again to resign"; return; }
        apply(await api(`/api/bots/${id}/resign`, {}));
      });
      fill(status,
        h("h2", { style: "margin:0" }, busy ? "Bot is thinking…" : game.user_turn ? "Your move" : "Waiting…"),
        held ? h("div.feedback.no", h("h3", { style: "margin:0 0 4px" }, "Hold on, that was quick"),
          h("div.small", "Once it is played, what can they check, capture or attack? Now make your move: the same one or a better one."))
          : h("p.muted.small", { style: "margin:0" }, "Ask before every move: what does my opponent threaten? What checks, captures and attacks do I have?"),
        h("div.row", resign, game.moves.length < 4 ? button("Cancel game", async () => { await api(`/api/bots/${id}/abort`, {}); ctx.go("#/play"); }, "small ghost") : null));
      return;
    }
    const title = game.status === "aborted" ? "Game cancelled" : { win: "You won!", loss: "You lost", draw: "Draw" }[game.result];
    fill(status,
      h("h2", { style: "margin:0" }, title),
      game.reason ? h("p.muted", { style: "margin:0" }, `by ${game.reason}`) : null,
      h("div.row",
        h("a.btn.primary", { href: "#/play" }, "New game"),
        h("a.btn", { href: "#/today" }, "Today’s plan"),
        game.game_id ? h("a.btn", { href: `#/game/${game.game_id}` }, "Full analysis") : null));
  }

  async function review() {
    clearTimeout(reviewTimer);
    if (!alive || game.status !== "finished") return;
    const r = await api(`/api/bots/${id}/review`);
    if (!alive) return;
    if (r.status === "pending" || r.status === "running") {
      fill(reviewBox, h("div.card", loading("The coach is reviewing your game…")));
      reviewTimer = setTimeout(() => review().catch(() => {}), 2000);
      return;
    }
    if (r.status !== "done") {
      fill(reviewBox, h("div.card.muted", r.text));
      return;
    }
    fill(reviewBox, h("div.card.stack", { style: "gap:12px" },
      h("div", h("h2", { style: "margin:0" }, "Coach’s notes"), h("div.muted.small", `Accuracy ${r.accuracy}% (bot ${r.opp_accuracy}%)`)),
      h("p", { style: "margin:0" }, r.note),
      r.moments.map((m) => h("div.feedback",
        h("h3", { style: "display:flex;gap:8px;align-items:center;font-size:14px" }, grade(m.grade), m.headline),
        h("p.small", m.why), m.better ? h("p.small", m.better) : null,
        button("Show on board", () => {
          view = m.ply;
          board.set({ fen: m.fen, orientation: game.user_color, legal: [], arrows: m.uci === m.best_uci ? [{ move: m.uci, color: "#6aaa0a" }] : [{ move: m.best_uci, color: "#6aaa0a" }, { move: m.uci, color: "#e0493f" }] });
          drawMoves();
          window.scrollTo({ top: 0, behavior: "smooth" });
        }, "small")))));
    ctx.refresh();
  }

  function apply(next) {
    clearTimeout(thinking);
    thinking = null;
    busy = false;
    const was = game.status;
    if (next.moves.length !== game.moves.length) {
      turnBegan = performance.now();
      paused = false;
      held = null;
    }
    game = next;
    received = performance.now();
    view = null;
    drawBoard();
    drawPlayers();
    drawMoves();
    drawStatus();
    if (game.status === "finished" && was !== "finished") {
      sound("end");
      ctx.refresh();
      review().catch(() => {});
    }
  }

  // While the bot is "thinking", show the position before its move and let its clock run.
  function receive(next) {
    if (!(next.wait_ms > 0) || !next.moves.length) return apply(next);
    const n = next.moves.length - 1;
    const bot = next.user_color === "white" ? "black" : "white";
    apply({
      ...next, moves: next.moves.slice(0, n), sans: next.sans.slice(0, n), fens: next.fens.slice(0, n + 1),
      status: "playing", result: null, reason: null, turn: bot, user_turn: false, legal: [], check: next.prev_check,
      [`${bot}_ms`]: next.base ? next[`${bot}_ms`] - next.inc * 1000 + next.wait_ms : next[`${bot}_ms`],
    });
    busy = true;
    thinking = setTimeout(() => { if (alive) apply({ ...next, wait_ms: 0 }); }, next.wait_ms);
    drawBoard();
    drawStatus();
    tick();
  }

  async function move(uci) {
    if (busy) return;
    if (tooQuick(uci)) {
      paused = true;
      held = uci;
      drawBoard();
      drawStatus();
      return;
    }
    held = null;
    busy = true;
    drawStatus();
    try {
      const next = await api(`/api/bots/${id}/move`, { uci });
      if (alive) receive(next);
    } catch (error) {
      busy = false;
      toast(error.message, true);
      receive(await api(`/api/bots/${id}`));
    }
  }

  const first = game;
  if (first.wait_ms > 0) receive(first);
  else {
    drawBoard();
    drawPlayers();
    drawMoves();
    drawStatus();
  }
  ticker = setInterval(tick, 200);
  if (game.status === "finished") review().catch(() => {});
  return {
    destroy() { alive = false; clearInterval(ticker); clearTimeout(reviewTimer); clearTimeout(thinking); },
    onKey(e) {
      if (e.key === "ArrowLeft") look((view ?? game.moves.length) - 1);
      if (e.key === "ArrowRight") look((view ?? game.moves.length) + 1);
    },
  };
}
