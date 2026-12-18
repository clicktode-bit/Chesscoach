// The chessboard. Rules live in the program: the board is given the legal moves it may offer.
import { h, GRADES, gradeArt } from "./ui.js";
import { sound } from "./sound.js";
import { CHESSCOM_ART } from "./edition.js";

const FILES = "abcdefgh";
const SVG = "http://www.w3.org/2000/svg";
const NAMES = { P: "pawn", N: "knight", B: "bishop", R: "rook", Q: "queen", K: "king" };
const SLIDE_MS = 190;
// Arrows and squares drawn by hand with the right mouse button, in chess.com's colours:
// plain is orange, with Shift green, with Ctrl red, with Alt blue.
const DRAW = { plain: "rgb(255, 170, 0)", shift: "rgb(159, 207, 63)", ctrl: "rgb(248, 85, 63)", alt: "rgb(72, 193, 249)" };
const SQUARE_DRAW = { plain: "rgba(235, 97, 80, .8)", shift: "rgba(172, 206, 89, .8)", ctrl: "rgba(235, 97, 80, .8)", alt: "rgba(82, 176, 220, .8)" };
const drawKind = (e) => (e.shiftKey ? "shift" : e.ctrlKey ? "ctrl" : e.altKey ? "alt" : "plain");
// Grades that get a badge on the square the move landed on. A good move gets none, as on the big sites.
const BADGED = ["brilliant", "great", "best", "excellent", "book", "inaccuracy", "miss", "mistake", "blunder"];
export const START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

export function parseFen(fen) {
  const squares = {};
  fen.split(" ")[0].split("/").forEach((row, i) => {
    let file = 0;
    for (const c of row) {
      if (/\d/.test(c)) file += Number(c);
      else {
        squares[FILES[file] + (8 - i)] = (c === c.toUpperCase() ? "w" : "b") + c.toUpperCase();
        file++;
      }
    }
  });
  return squares;
}

const calm = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

export const PIECE_SETS = [["chesscom", "chess.com"], ["classic", "Classic"], ["chessnut", "Chessnut"], ["merida", "Merida"], ["fantasy", "Fantasy"], ["rhosgfx", "RhosGFX"], ["papercut", "Papercut"]]
  .filter(([id]) => CHESSCOM_ART || id !== "chesscom");
// Sets drawn as pictures rather than as SVG files.
const PNG_SETS = ["chesscom"];
const DEFAULT_SET = PIECE_SETS[0][0]; // a saved choice that is not in this copy falls back to it
let pieceSet = DEFAULT_SET;
export function pieceSets() {
  return PIECE_SETS;
}
export function setPieces(name) {
  pieceSet = activePieces(name);
}
// The set really used for a saved choice: a copy without chess.com's pieces falls back to its first one.
export function activePieces(saved) {
  return PIECE_SETS.some(([id]) => id === saved) ? saved : DEFAULT_SET;
}
export function pieceSrc(piece, set = pieceSet) {
  if (set === "classic") return `pieces/${piece}.svg`;
  return `sets/${set}/${piece}.${PNG_SETS.includes(set) ? "png" : "svg"}`;
}

// Which noise a move makes, judged from the pieces that were on the board before it.
function soundFor(pieces, uci, check) {
  if (check) return "check";
  if (uci.length > 4) return "promote";
  const from = uci.slice(0, 2), to = uci.slice(2, 4), piece = pieces[from];
  if (pieces[to] && pieces[to][0] !== piece?.[0]) return "capture";
  if (piece?.[1] === "K" && Math.abs(from.charCodeAt(0) - to.charCodeAt(0)) > 1) return "castle";
  if (piece?.[1] === "P" && from[0] !== to[0]) return "capture"; // en passant
  return "move";
}

// One arrow as a single outline, in squares: a flat shaft and a wide head, as on chess.com.
// Knight moves bend once, going the long way first.
const SHAFT = 0.22 / 2, HEAD = 0.5 / 2, HEAD_LONG = 0.36, START = 0.28;
export function arrowShape([fx, fy], [tx, ty]) {
  const a = [fx + 0.5, fy + 0.5], b = [tx + 0.5, ty + 0.5];
  const dx = Math.abs(tx - fx), dy = Math.abs(ty - fy);
  const knight = (dx === 1 && dy === 2) || (dx === 2 && dy === 1);
  const path = knight ? [a, dy === 2 ? [a[0], b[1]] : [b[0], a[1]], b] : [a, b];
  const unit = (p, q) => { const l = Math.hypot(q[0] - p[0], q[1] - p[1]) || 1; return [(q[0] - p[0]) / l, (q[1] - p[1]) / l]; };
  const u0 = unit(path[0], path[1]);
  path[0] = [path[0][0] + u0[0] * START, path[0][1] + u0[1] * START];
  const n = path.length;
  const ul = unit(path[n - 2], path[n - 1]);
  const tip = path[n - 1];
  const neck = [tip[0] - ul[0] * HEAD_LONG, tip[1] - ul[1] * HEAD_LONG];
  const side = (u, w) => [-u[1] * w, u[0] * w];
  const left = [], right = [];
  const add = (p, u, w) => { const s = side(u, w); left.push([p[0] + s[0], p[1] + s[1]]); right.push([p[0] - s[0], p[1] - s[1]]); };
  add(path[0], u0, SHAFT);
  if (knight) {
    // The outer and inner corners of the bend.
    const c = path[1], s0 = side(u0, SHAFT), s1 = side(ul, SHAFT);
    left.push([c[0] + s0[0] + s1[0], c[1] + s0[1] + s1[1]]);
    right.push([c[0] - s0[0] - s1[0], c[1] - s0[1] - s1[1]]);
  }
  add(neck, ul, SHAFT);
  const hl = side(ul, HEAD);
  return [...left, [neck[0] + hl[0], neck[1] + hl[1]], tip, [neck[0] - hl[0], neck[1] - hl[1]], ...right.reverse()];
}

export class Board {  constructor({ onMove, onSquare } = {}) {
    this.onMove = onMove;
    this.onSquare = onSquare; // used instead of moving while a position is being edited
    this.state = { fen: "8/8/8/8/8/8/8/8 w - - 0 1", orientation: "white", legal: [], last: null, arrows: [], check: false, hint: null, edit: false };
    this.selected = null;
    this.drawn = { arrows: new Map(), squares: new Map() }; // drawn by hand, gone when the position changes
    this.shown = null; // the pieces currently on screen, to know what slid where
    this.cells = Array.from({ length: 64 }, () => h("button", { type: "button", class: "sq", tabindex: "-1" }));
    this.grid = h("div.board", { role: "grid", "aria-label": "Chessboard" }, this.cells);
    this.arrows = document.createElementNS(SVG, "svg");
    this.arrows.setAttribute("class", "arrows");
    this.arrows.setAttribute("viewBox", "0 0 8 8");
    this.el = h("div.board-wrap", this.grid);
    this.el.append(this.arrows);
    this.grid.addEventListener("pointerdown", (e) => this.down(e));
    this.grid.addEventListener("contextmenu", (e) => e.preventDefault());
    this.grid.addEventListener("keydown", (e) => {
      if (e.key !== "Enter" && e.key !== " ") return;
      const sq = e.target.dataset?.sq;
      if (sq) { e.preventDefault(); this.click(sq); }
    });
  }

  set(changes) {
    if (changes.fen && changes.fen !== this.state.fen) {
      this.selected = null;
      this.drawn.arrows.clear();
      this.drawn.squares.clear();
    }
    const played = changes.last && changes.fen && changes.fen !== this.state.fen && changes.last !== this.state.last;
    const before = this.shown?.pieces;
    this.state = { ...this.state, arrows: [], hint: null, marks: null, ...changes };
    if (played && before) {
      if (changes.last !== this.heard) sound(soundFor(before, changes.last, changes.check));
      this.heard = null;
    }
    this.draw();
  }

  coords(square) {
    const f = FILES.indexOf(square[0]), r = Number(square[1]) - 1;
    return this.state.orientation === "white" ? [f, 7 - r] : [7 - f, r];
  }

  cell(square) {
    const [x, y] = this.coords(square);
    return this.cells[y * 8 + x];
  }

  movesFrom(square) {
    return (this.state.legal || []).filter((m) => m.startsWith(square));
  }

  place(cell, piece) {
    let img = cell.querySelector("img");
    if (!piece) return img?.remove();
    if (!img) cell.append((img = h("img", { alt: "", draggable: "false" })));
    const src = pieceSrc(piece);
    if (img.getAttribute("src") !== src) img.setAttribute("src", src);
    img.style.opacity = "";
  }

  draw() {
    const { fen, orientation, last, check, hint, edit, marks, badge } = this.state;
    const pieces = parseFen(fen);
    const turn = fen.split(" ")[1];
    const targets = this.selected ? this.movesFrom(this.selected).map((m) => m.slice(2, 4)) : [];
    for (let y = 0; y < 8; y++) {
      for (let x = 0; x < 8; x++) {
        const f = orientation === "white" ? x : 7 - x;
        const r = orientation === "white" ? 7 - y : y;
        const sq = FILES[f] + (r + 1);
        const piece = pieces[sq];
        const usable = edit || this.movesFrom(sq).length > 0 || targets.includes(sq);
        const cell = this.cells[y * 8 + x];
        cell.className = ["sq", (f + r) % 2 === 0 ? "dark" : "",
          last && (last.slice(0, 2) === sq || last.slice(2, 4) === sq) ? "last" : "",
          this.selected === sq ? "sel" : "", hint === sq ? "hint" : "",
          check && piece === turn + "K" ? "check" : "",
          targets.includes(sq) ? "target" : "", piece ? "occupied" : "", usable ? "can" : "",
          marks?.[sq] ? `mark ${marks[sq]}` : ""].filter(Boolean).join(" ");
        cell.dataset.sq = sq;
        cell.tabIndex = usable ? 0 : -1;
        cell.setAttribute("aria-label", sq + (piece ? ` ${piece[0] === "w" ? "white" : "black"} ${NAMES[piece[1]]}` : ""));
        this.label(cell, "rank", x === 0 ? String(r + 1) : null);
        this.label(cell, "file", y === 7 ? FILES[f] : null);
        this.place(cell, piece);
        this.badge(cell, badge?.square === sq ? badge.grade : null);
        this.paintSquare(cell, this.drawn.squares.get(sq));
      }
    }
    const before = this.shown;
    this.shown = { pieces, orientation };
    if (before && before.orientation === orientation && !edit) this.slide(before.pieces, pieces);
    this.drawArrows();
  }

  label(cell, kind, text) {
    let el = cell.querySelector(`.coord.${kind}`);
    if (text === null) return el?.remove();
    if (!el) cell.append((el = h("span.coord", { class: kind })));
    el.textContent = text;
  }

  paintSquare(cell, color) {
    let el = cell.querySelector(".drawn");
    if (!color) return el?.remove();
    if (!el) cell.prepend((el = h("span.drawn")));
    el.style.background = color;
  }

  badge(cell, grade) {
    let el = cell.querySelector(".sqbadge");
    if (!grade || !BADGED.includes(grade)) { delete cell.dataset.grade; cell.querySelector(".grade-bubble")?.remove(); return el?.remove(); }
    if (!el) cell.append((el = h("img.sqbadge", { alt: "" })));
    el.src = gradeArt(grade);
    el.title = GRADES[grade][1];
    cell.dataset.grade = grade;
    // chess.com's "Brilliant!" speech bubble, on the square the brilliant move lands on.
    let bubble = cell.querySelector(".grade-bubble");
    if (grade === "brilliant") {
      if (!bubble) cell.append((bubble = h("span.grade-bubble", "Brilliant!")));
    } else bubble?.remove();
    el.setAttribute("aria-label", GRADES[grade][1]);
  }

  // Pieces that appear on a new square slide there from where one of their kind vanished.
  slide(old, next) {
    const left = Object.keys(old).filter((sq) => old[sq] !== next[sq]);
    const came = Object.keys(next).filter((sq) => old[sq] !== next[sq]);
    if (!came.length || came.length > 3) return;
    for (const to of came) {
      const [tx, ty] = this.coords(to);
      const sources = left.filter((sq) => old[sq] === next[to] || (old[sq] === next[to][0] + "P" && /[18]/.test(to[1])));
      sources.sort((a, b) => {
        const [ax, ay] = this.coords(a), [bx, by] = this.coords(b);
        return Math.hypot(ax - tx, ay - ty) - Math.hypot(bx - tx, by - ty);
      });
      if (!sources.length) continue;
      left.splice(left.indexOf(sources[0]), 1);
      this.animate(sources[0], to);
    }
  }

  animate(from, to) {
    const img = this.cell(to).querySelector("img");
    const size = this.grid.clientWidth / 8;
    if (!img || !size || calm()) return;
    const [fx, fy] = this.coords(from), [tx, ty] = this.coords(to);
    img.classList.add("moving");
    const motion = img.animate([{ transform: `translate(${(fx - tx) * size}px, ${(fy - ty) * size}px)` }, { transform: "none" }],
      { duration: SLIDE_MS, easing: "cubic-bezier(.25, .75, .35, 1)" });
    motion.onfinish = motion.oncancel = () => img.classList.remove("moving");
  }

  drawArrows() {
    this.arrows.replaceChildren();
    const make = (tag, attrs) => {
      const el = document.createElementNS(SVG, tag);
      for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
      return el;
    };
    const hand = [...this.drawn.arrows].map(([move, color]) => ({ move, color, opacity: 0.8 }));
    // Drawn weakest first, so the main arrow lies on top; hand-drawn arrows go over everything.
    const labels = [];
    for (const { move, color, opacity = 0.8, label } of [...[...(this.state.arrows || [])].reverse(), ...hand]) {
      if (!move) continue;
      const [from, to] = [this.coords(move.slice(0, 2)), this.coords(move.slice(2, 4))];
      const points = arrowShape(from, to);
      this.arrows.append(make("polygon", { points: points.map((p) => p.map((v) => v.toFixed(4)).join(",")).join(" "), fill: color, opacity }));
      // A letter, where a choice between arrows has to be named.
      if (label) labels.push({ at: [(from[0] + to[0]) / 2 + 0.5, (from[1] + to[1]) / 2 + 0.5], label, color });
    }
    for (const { at, label, color } of labels) {
      const text = make("text", { x: at[0], y: at[1] + 0.067 });
      text.textContent = label;
      this.arrows.append(make("circle", { cx: at[0], cy: at[1], r: 0.15, fill: color, stroke: "rgba(0,0,0,.45)", "stroke-width": 0.02 }), text);
    }
  }
  squareAt(x, y) {
    const sq = document.elementFromPoint(x, y)?.closest?.(".sq[data-sq]");
    return sq && this.grid.contains(sq) ? sq.dataset.sq : undefined;
  }

  click(square) {
    if (this.state.edit) return this.onSquare?.(square);
    if (this.selected && this.movesFrom(this.selected).some((m) => m.slice(2, 4) === square)) {
      this.play(this.selected, square);
    } else {
      this.selected = this.selected !== square && this.movesFrom(square).length ? square : null;
      this.draw();
    }
  }

  // Right button: drag to draw an arrow, click to colour a square; the same again removes it.
  drawStart(event) {
    const from = this.squareAt(event.clientX, event.clientY);
    if (!from) return;
    event.preventDefault();
    const kind = drawKind(event);
    const up = (e) => {
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", up);
      if (e.type !== "pointerup") return;
      const to = this.squareAt(e.clientX, e.clientY);
      if (!to) return;
      const [store, key, color] = to === from ? [this.drawn.squares, from, SQUARE_DRAW[kind]] : [this.drawn.arrows, from + to, DRAW[kind]];
      if (store.get(key) === color) store.delete(key);
      else store.set(key, color);
      this.draw();
    };
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", up);
  }

  clearDrawn() {
    if (!this.drawn.arrows.size && !this.drawn.squares.size) return false;
    this.drawn.arrows.clear();
    this.drawn.squares.clear();
    return true;
  }

  down(event) {
    if (event.button === 2) return this.drawStart(event);
    if (event.button !== 0) return;
    const square = this.squareAt(event.clientX, event.clientY);
    if (!square) return;
    event.preventDefault();
    if (this.clearDrawn()) this.draw();
    if (this.state.edit) return this.onSquare?.(square);
    if (this.selected && this.movesFrom(this.selected).some((m) => m.slice(2, 4) === square)) {
      this.play(this.selected, square);
      return;
    }
    if (!this.movesFrom(square).length) {
      this.selected = null;
      this.draw();
      return;
    }
    const wasSelected = this.selected === square;
    this.selected = square;
    this.draw();
    const img = this.cell(square).querySelector("img");
    const size = this.grid.clientWidth / 8;
    let ghost = null;
    const start = [event.clientX, event.clientY];
    const move = (e) => {
      if (!ghost && Math.hypot(e.clientX - start[0], e.clientY - start[1]) < 5) return;
      if (!ghost) {
        ghost = h("img.drag-ghost", { src: img.getAttribute("src"), alt: "", style: `width:${size}px;height:${size}px` });
        document.body.append(ghost);
        img.style.opacity = "0.28";
      }
      ghost.style.left = `${e.clientX - size / 2}px`;
      ghost.style.top = `${e.clientY - size / 2}px`;
    };
    const up = (e) => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", up);
      const target = this.squareAt(e.clientX, e.clientY);
      if (ghost) {
        ghost.remove();
        if (target && this.movesFrom(square).some((m) => m.slice(2, 4) === target)) this.play(square, target, true);
        else this.draw();
      } else if (wasSelected) {
        this.selected = null;
        this.draw();
      }
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", up);
  }

  play(from, to, dragged = false) {
    const options = this.movesFrom(from).filter((m) => m.slice(2, 4) === to);
    this.selected = null;
    if (options.length > 1) {
      const color = this.state.fen.split(" ")[1];
      const overlay = h("div.promo", { role: "dialog", "aria-label": "Choose a piece" }, ["q", "r", "b", "n"].map((p) =>
        h("button", { type: "button", onclick: () => { overlay.remove(); this.send(from + to + p); } },
          h("img", { src: pieceSrc(color + p.toUpperCase()), alt: NAMES[p.toUpperCase()] }))));
      overlay.addEventListener("click", (e) => { if (e.target === overlay) { overlay.remove(); this.draw(); } });
      this.el.append(overlay);
      return;
    }
    this.send(options[0], dragged);
  }

  send(uci, dragged = false) {
    // Show the move immediately; the caller replaces the position with the program's answer.
    this.state.legal = [];
    this.state.arrows = [];
    this.draw();
    const from = uci.slice(0, 2), to = uci.slice(2, 4);
    sound(soundFor(this.shown.pieces, uci, false));
    this.heard = uci; // the caller's answer shows this move again; it has been heard
    const pieces = { ...this.shown.pieces };
    if (pieces[from]) {
      pieces[to] = uci.length > 4 ? pieces[from][0] + uci[4].toUpperCase() : pieces[from];
      delete pieces[from];
      this.place(this.cell(from), null);
      this.place(this.cell(to), pieces[to]);
      this.cell(from).classList.add("last");
      this.cell(to).classList.add("last");
      this.shown = { ...this.shown, pieces };
      if (!dragged) this.animate(from, to);
    }
    this.onMove?.(uci);
  }
}

// Evaluation bar: White's share grows from White's side of the board.
export function evalBar() {
  const fillEl = h("i", { style: "height:50%" });
  const label = h("span");
  const el = h("div.evalbar", { title: "Evaluation" }, fillEl, h("u"), label);
  return {
    el,
    set(cp, orientation = "white") {
      const known = cp !== null && cp !== undefined;
      el.classList.toggle("flipped", orientation === "black");
      fillEl.style.height = `${known ? Math.max(3, Math.min(97, winPercent(cp))) : 50}%`;
      if (known && Math.abs(cp) >= 9400 && cp !== 0) fillEl.style.height = cp > 0 ? "100%" : "0%";
      label.textContent = known ? evalShort(cp).replace(/^[+-]/, "") : "";
      label.classList.toggle("top", known && cp < 0);
    },
  };
}

export function winPercent(cp) {
  if (cp >= 9400) return 100;
  if (cp <= -9400) return 0;
  return 50 + 50 * (2 / (1 + Math.exp(-0.00368208 * cp)) - 1);
}

export function evalText(cp) {
  if (Math.abs(cp) >= 9400) {
    const n = 10000 - Math.abs(cp);
    return n === 0 ? (cp > 0 ? "1-0" : "0-1") : `${cp > 0 ? "+" : "-"}M${n}`;
  }
  return (cp >= 0 ? "+" : "") + (cp / 100).toFixed(2);
}

// One decimal, as shown on the evaluation chips.
export function evalShort(cp) {
  if (Math.abs(cp) >= 9400) return evalText(cp);
  const v = Math.round(cp / 10) / 10;
  return (v > 0 ? "+" : v < 0 ? "-" : "") + Math.abs(v).toFixed(1);
}

export function evalChip(cp) {
  return h("span.evalchip", { class: cp < 0 ? "black" : "" }, evalShort(cp));
}

// A clickable variation, e.g. "How it gets punished".
export function lineView(steps, onStep) {
  const el = h("div.line");
  let current = -1;
  const draw = () => el.replaceChildren(...steps.map((s, i) => h("button", { type: "button", "aria-current": String(i === current),
    onclick: () => { current = i; draw(); onStep(s, i); } }, `${s.number.endsWith("...") && i ? "" : s.number + " "}${s.san}`)));
  draw();
  return el;
}
