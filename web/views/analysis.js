// The free analysis board: try anything from any position and see what the engine thinks.
import { api, h, fill, button, toast, loading } from "../ui.js";
import { icon } from "../icons.js";
import { START_FEN, parseFen, pieceSrc } from "../board.js";
import { studio, moveTalk, threatArrows } from "../studio.js";

// Kept while the app is open, so leaving the page does not lose the line being studied.
const session = { start: START_FEN, steps: [], index: 0, orientation: "white" };
const PIECES = ["K", "Q", "R", "B", "N", "P"];
const explained = new Map(); // what has already been said about a move

export default async function analysis(root, args, ctx) {
  let editing = null; // { squares, side, pick } while the position is being edited
  const kit = studio({ ctx, onMove: played, onStep: follow, onReset: () => go(0) });
  kit.setOrientation(session.orientation);
  const side = h("div.side");
  const moves = h("div.middle");
  const fen = h("input", { type: "text", spellcheck: "false", "aria-label": "Position (FEN)" });
  const turn = h("button.square", { type: "button" });
  const talk = h("div.card.stack", { style: "gap:8px", "aria-live": "polite", hidden: true });
  let wait = 0, asked = 0;

  const fenAt = (i) => (i ? session.steps[i - 1].fen : session.start);

  function go(i) {
    if (editing) return;
    session.index = Math.max(0, Math.min(session.steps.length, i));
    const here = fenAt(session.index);
    kit.open(here, { last: session.steps[session.index - 1]?.uci || null,
      history: { start: session.start, history: session.steps.slice(0, session.index).map((s) => s.uci) } });
    drawLine();
    explainMove();
    fen.value = here;
    const color = here.split(" ")[1] === "w" ? "white" : "black";
    fill(turn, h("img", { src: pieceSrc(color[0] + "K"), alt: "", style: "width:30px;height:30px" }));
    turn.title = `${color === "white" ? "White" : "Black"} to move. Click to give the other side the move.`;
    turn.setAttribute("aria-label", turn.title);
  }

  // Explain the move that led to the position on the board.
  function explainMove() {
    clearTimeout(wait);
    const mine = ++asked;
    const i = session.index;
    talk.hidden = !i;
    if (!i) return;
    const step = session.steps[i - 1], before = fenAt(i - 1);
    const previous = i > 1 ? { fen: fenAt(i - 2), uci: session.steps[i - 2].uci } : null;
    const key = [before, step.uci, previous?.uci || ""].join("|");
    const show = (verdict) => {
      kit.mark(threatArrows(verdict.threats));
      fill(talk, moveTalk(verdict, step.san, (s) => kit.open(s.fen, { last: s.uci })));
    };
    if (explained.has(key)) return show(explained.get(key));
    fill(talk, loading(`Looking at ${step.san}…`));
    // Wait a moment, so that stepping quickly through a line does not queue every move.
    wait = setTimeout(async () => {
      try {
        const verdict = await api("/api/judge", { fen: before, uci: step.uci, previous });
        explained.set(key, verdict);
        if (mine === asked) show(verdict);
      } catch (error) {
        if (mine === asked) fill(talk, h("p.muted", { style: "margin:0" }, error.message));
      }
    }, 350);
  }

  function add(steps) {
    session.steps = session.steps.slice(0, session.index).concat(steps);
    go(session.index + steps.length);
  }

  async function played(uci, before) {
    const next = await api("/api/position", { fen: before, uci });
    // Replaying the move that is already next keeps the rest of the line.
    if (session.steps[session.index]?.uci === uci) return go(session.index + 1);
    const number = before.split(" ")[5] + (before.split(" ")[1] === "w" ? "." : "...");
    add([{ uci, san: next.san, fen: next.fen, number }]);
  }

  function follow(steps) { add(steps); }

  function drawLine() {
    const chips = session.steps.map((s, i) => h("button.small", { type: "button", class: i + 1 === session.index ? "selected-3d mono" : "mono", onclick: () => go(i + 1) },
      `${i === 0 || !s.number.endsWith("...") ? s.number + " " : ""}${s.san}`));
    fill(moves, chips.length ? chips : h("span.muted.small", "Move a piece, or paste a position or game with Ctrl+V."));
    moves.querySelector(".selected-3d")?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }

  function load(start, steps = [], index = 0) {
    session.start = start;
    session.steps = steps;
    go(index);
  }

  async function paste(text) {
    const value = String(text || "").trim();
    if (!value) return;
    if (/^([pnbrqkPNBRQK1-8]+\/){7}[pnbrqkPNBRQK1-8]+(\s|$)/.test(value)) {
      const parts = value.split(/\s+/);
      const full = [parts[0], parts[1] || "w", parts[2] || "-", parts[3] || "-", parts[4] || "0", parts[5] || "1"].join(" ");
      const info = await api("/api/position", { fen: full });
      load(info.fen);
      toast("Position loaded");
    } else {
      const game = await api("/api/moves", { pgn: value });
      load(game.fen, game.steps, 0);
      toast(`Game loaded: ${game.steps.length} half-moves. Use the arrow keys.`);
    }
  }

  // ------------------------------------------------------------ position editor
  function castling(squares) {
    let out = "";
    if (squares.e1 === "wK") out += (squares.h1 === "wR" ? "K" : "") + (squares.a1 === "wR" ? "Q" : "");
    if (squares.e8 === "bK") out += (squares.h8 === "bR" ? "k" : "") + (squares.a8 === "bR" ? "q" : "");
    return out || "-";
  }

  function toFen(squares, color) {
    const rows = [];
    for (let rank = 8; rank >= 1; rank--) {
      let row = "", gap = 0;
      for (const file of "abcdefgh") {
        const p = squares[file + rank];
        if (!p) { gap++; continue; }
        if (gap) { row += gap; gap = 0; }
        row += p[0] === "w" ? p[1] : p[1].toLowerCase();
      }
      rows.push(row + (gap || ""));
    }
    return `${rows.join("/")} ${color} ${castling(squares)} - 0 1`;
  }

  function showEdit() {
    kit.board.set({ fen: toFen(editing.squares, editing.side), orientation: kit.orientation, legal: [], last: null, check: false, edit: true });
  }

  function startEdit() {
    kit.pause();
    clearTimeout(wait);
    asked++;
    editing = { squares: parseFen(fenAt(session.index)), side: fenAt(session.index).split(" ")[1], pick: "wP" };
    kit.board.onSquare = (sq) => {
      if (!editing.pick || editing.squares[sq] === editing.pick) delete editing.squares[sq];
      else editing.squares[sq] = editing.pick;
      showEdit();
    };
    showEdit();
    drawSide();
  }

  function endEdit() {
    editing = null;
    kit.board.set({ edit: false });
    drawSide();
  }

  function editorPanel() {
    const palette = h("div.editor-palette");
    const drawPalette = () => fill(palette, ["w", "b"].map((c) => [
      ...PIECES.map((p) => h("button", { type: "button", "aria-pressed": String(editing.pick === c + p), "aria-label": c + p, onclick: () => { editing.pick = c + p; drawPalette(); } },
        h("img", { src: pieceSrc(c + p), alt: "" }))),
      h("button", { type: "button", "aria-pressed": String(editing.pick === null), title: "Erase", "aria-label": "Erase", onclick: () => { editing.pick = null; drawPalette(); } }, icon("trash", 22)),
    ]));
    drawPalette();
    const color = h("div.seg", [["w", "White to move"], ["b", "Black to move"]].map(([v, label]) =>
      h("button", { type: "button", "aria-pressed": String(editing.side === v), onclick: (e) => {
        editing.side = v;
        for (const el of color.children) el.setAttribute("aria-pressed", String(el === e.currentTarget));
      } }, label)));
    return h("div.card.stack",
      h("div", h("h2", { style: "margin:0" }, "Edit the board"), h("div.muted.small", "Pick a piece, then click squares. Click the same piece again to remove it.")),
      palette, color,
      h("div.row",
        button("Start position", () => { editing.squares = parseFen(START_FEN); showEdit(); }, "small"),
        button("Empty board", () => { editing.squares = { e1: "wK", e8: "bK" }; showEdit(); }, "small")),
      h("div.row",
        button("Analyse this", async () => {
          const info = await api("/api/position", { fen: toFen(editing.squares, editing.side) });
          endEdit();
          load(info.fen);
        }, "primary"),
        button("Cancel", () => { endEdit(); go(session.index); })));
  }

  function drawSide() {
    kit.tools.hidden = !!editing;
    kit.bar.el.style.visibility = editing ? "hidden" : "";
    if (editing) return fill(side, editorPanel());
    const [best, depthRow, lines, people] = kit.panel;
    fill(side,
      best, depthRow, talk, lines, people,
      kit.options,
      h("p.muted.small", { style: "margin:6px 0 0;text-align:center" }, h("strong", { style: "color:var(--accent)" }, "Tip: "), "press Ctrl+V to paste a FEN or PGN"),
      h("div.row", { style: "flex-wrap:nowrap" },
        h("button.big", { type: "button", style: "flex:1;border-color:var(--accent-line)", onclick: startEdit }, icon("edit", 18), "Edit board"),
        h("button.big.primary", { type: "button", style: "flex:1", onclick: async () => {
          try { await paste(await navigator.clipboard.readText()); }
          catch (e) { toast(e.name === "NotAllowedError" ? "Press Ctrl+V to paste." : e.message, true); }
        } }, icon("copy", 18), "Paste")),
      h("div.fen-row", turn, fen, h("button.square", { type: "button", title: "Copy this position", "aria-label": "Copy this position", onclick: () => {
        fen.select();
        document.execCommand("copy");
        toast("Position copied");
      } }, icon("copy", 18))));
  }

  fen.addEventListener("change", () => paste(fen.value).catch((e) => toast(e.message, true)));
  turn.addEventListener("click", async () => {
    const parts = fenAt(session.index).split(" ");
    parts[1] = parts[1] === "w" ? "b" : "w";
    parts[3] = "-";
    try { load((await api("/api/position", { fen: parts.join(" ") })).fen); }
    catch { toast("The other side cannot have the move here.", true); }
  });
  const onPaste = (e) => {
    if (editing || e.target.matches?.("input, textarea")) return;
    e.preventDefault();
    paste(e.clipboardData.getData("text")).catch((error) => toast(error.message, true));
  };
  window.addEventListener("paste", onPaste);

  root.classList.add("wide");
  fill(root, h("div.ana",
    kit.bar.el, kit.board.el, kit.tools,
    h("div.ana-bottom", h("div.navbar",
      h("button.square", { type: "button", "aria-label": "Previous move", onclick: () => go(session.index - 1) }, icon("left", 20)),
      moves,
      h("button.square", { type: "button", "aria-label": "Next move", onclick: () => go(session.index + 1) }, icon("chevron", 20)))),
    side));
  drawSide();

  const handed = sessionStorage.getItem("analyse");
  if (handed) {
    sessionStorage.removeItem("analyse");
    load(handed);
  } else go(session.index);

  return {
    destroy() {
      session.orientation = kit.orientation;
      clearTimeout(wait);
      asked++;
      window.removeEventListener("paste", onPaste);
      kit.destroy();
    },
    onKey(e) {
      const keys = { ArrowLeft: () => go(session.index - 1), ArrowRight: () => go(session.index + 1), Home: () => go(0), End: () => go(session.steps.length), f: () => kit.flip() };
      if (!editing && keys[e.key]) { e.preventDefault(); keys[e.key](); }
    },
  };
}
