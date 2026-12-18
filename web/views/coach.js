// Ask the coach: answers drawn from your own games, with the positions right there to try.
import { api, h, fill, button, pageHead, rich, loading, toast } from "../ui.js";
import { Board, lineView } from "../board.js";
import { GREEN, RED } from "../studio.js";

const GOOD = ["brilliant", "great", "best", "excellent", "book"];

// One position from an answer: find a better move on the spot, or see what should have happened.
function position(link, ctx) {
  const box = h("div.moment", loading("Setting up the position…"));

  async function build() {
    const m = await api(`/api/chat/moment/${link.game_id}/${link.ply}`);
    let token = 0;
    const board = new Board({ onMove: (uci) => attempt(uci).catch((e) => { toast(e.message, true); start(); }) });
    const side = h("div.moment-side", { "aria-live": "polite" });
    const show = (fen, extra) => board.set({ fen, orientation: m.orientation, legal: [], ...extra });
    const walk = (s) => { token++; show(s.fen, { last: s.uci }); };
    const open = () => h("a.btn.small", { href: `#/game/${m.game_id}/${m.ply}` }, "Open the game");
    const title = () => h("div", h("strong", m.headline), h("div.small.muted", `${m.mine ? "Your move" : "Your opponent's move"} · you ${m.game}`));

    function start() {
      if (!m.practise) return reveal();
      token++;
      show(m.fen, { legal: m.legal, last: m.last });
      fill(side,
        h("div", h("strong", "Your turn again"), h("div.small.muted", `you ${m.game}`)),
        h("p", `${m.side === "white" ? "White" : "Black"} to move. You played `, h("strong", m.san), " here. Find something better on the board."),
        h("div.row", button("Show answer", reveal, "small"), open()));
    }

    function reveal() {
      token++;
      const arrows = [{ move: m.best_uci, color: GREEN }];
      if (m.uci !== m.best_uci) arrows.push({ move: m.uci, color: RED });
      show(m.fen, { last: m.last, arrows });
      const add = m.card ? h("span.pill", "in your cards") : button("Add to blunder cards", async () => {
        await api("/api/cards/add", { game_id: m.game_id, ply: m.ply });
        m.card = true;
        add.replaceWith(h("span.pill", "in your cards"));
        ctx.refresh();
      }, "small");
      fill(side,
        title(),
        m.why ? h("p", m.why) : null,
        m.better ? h("p", m.better) : null,
        h("div.small.muted", m.uci === m.best_uci ? `Green: ${m.san}, the best move.` : `Green: ${m.best_san}. Red: ${m.san}, which was played.`),
        m.punish_line.length ? h("div", h("div.small.muted", `How ${m.san} gets punished`), lineView(m.punish_line, walk)) : null,
        m.best_line.length ? h("div", h("div.small.muted", m.uci === m.best_uci ? "Engine line" : "What should have happened"), lineView(m.best_line, walk)) : null,
        h("div.row", m.practise ? button("Try it again", start, "small") : null, m.mine && m.uci !== m.best_uci ? add : null, open()));
    }

    async function attempt(uci) {
      const mine = ++token;
      const next = await api("/api/position", { fen: m.fen, uci });
      if (mine !== token) return;
      show(next.fen, { last: uci, check: next.check });
      let verdict = { grade: "best", why: "", punish_line: [] };
      if (uci !== m.best_uci) {
        fill(side, loading("Stockfish is checking your move…"));
        verdict = await api("/api/judge", { fen: m.fen, uci });
        if (mine !== token) return;
      }
      const good = GOOD.includes(verdict.grade);
      const same = uci === m.uci;
      fill(side,
        h("div.moment-verdict", { class: good ? "good" : "bad" },
          h("strong", good ? `Yes: ${next.san}` : `Not ${next.san}`)),
        h("p", uci === m.best_uci ? "That is the engine's first choice."
          : good ? `A strong move. The engine's first choice is ${m.best_san}.`
          : same ? "That is the move you played in the game." : verdict.why || "There is something clearly better."),
        !good && verdict.punish_line.length ? h("div", h("div.small.muted", "What follows"), lineView(verdict.punish_line, walk)) : null,
        h("div.row", good ? null : button("Try again", start, "small primary"), button(good ? "Show the line" : "Show answer", reveal, "small"), open()));
    }

    fill(box, h("div.moment-board", board.el), side);
    start();
    box.scrollIntoView({ block: "nearest" });
  }

  build().catch((e) => fill(box, h("p", e.message)));
  return box;
}

export default async function coach(root, args, ctx) {
  const log = h("div.chat-log", { "aria-live": "polite" });
  const input = h("input", { type: "text", maxlength: "500", placeholder: "e.g. Why do I keep losing?", style: "flex:1;min-width:200px", "aria-label": "Your question" });
  const ideas = h("details.ideas", h("summary", "Things you can ask"));
  const chips = h("div.row", { style: "margin-top:8px" });
  ideas.append(chips);
  let data = await api("/api/chat");
  let context = null;
  let busy = false;

  function positionList(links) {
    return h("ul.examples", links.map((l) => {
      // Answers saved before positions could be opened here have no flag.
      if (!(l.board ?? l.ply > 0)) return h("li", h("a", { href: `#/game/${l.game_id}/${l.ply}` }, "→ ", l.label));
      let panel = null;
      const item = h("li");
      const toggle = h("button.moment-link", { type: "button", "aria-expanded": "false", onclick: () => {
        if (panel) { panel.remove(); panel = null; }
        else item.append((panel = position(l, ctx)));
        toggle.setAttribute("aria-expanded", String(!!panel));
      } }, h("span.moment-mark", { "aria-hidden": "true" }), l.label);
      item.append(toggle);
      return item;
    }));
  }

  function message(m, latest = false) {
    const body = h("div.msg", { class: m.role === "you" ? "you" : "" }, rich(m.text));
    const links = m.data?.links || [], actions = m.data?.actions || [], follow = m.data?.follow || [];
    if (links.length) body.append(positionList(links));
    if (actions.length) body.append(h("div.row", { style: "margin-top:8px" }, actions.map((a) =>
      a.href ? h("a.btn.small", { href: a.href }, a.label) : button(a.label, () => send(a.ask), "small"))));
    if (latest && follow.length) body.append(h("div.row.follow", follow.map((f) => h("button.chip", { type: "button", onclick: () => ask(f) }, f))));
    return body;
  }

  // The newest question goes to the top, so a long answer is read from its beginning.
  function toLatest() {
    const mine = [...log.querySelectorAll(".msg.you")].pop();
    log.scrollTop = mine ? mine.getBoundingClientRect().top - log.getBoundingClientRect().top + log.scrollTop - 4 : 0;
  }

  function draw() {
    const list = data.messages.length ? data.messages : data.briefing ? [data.briefing] : [];
    fill(log, list.map((m, i) => message(m, i === list.length - 1)));
    fill(chips, data.suggestions.map((s) => h("button.chip", { type: "button", onclick: () => ask(s) }, s)));
    ideas.open = !data.messages.length;
    toLatest();
  }

  async function send(text) {
    const question = (text || input.value).trim();
    if (!question || busy) return;
    busy = true;
    input.value = "";
    log.querySelector(".follow")?.remove();
    const waiting = h("div.msg", loading("Looking through your games…"));
    log.append(message({ role: "you", text: question }), waiting);
    toLatest();
    try {
      data = await api("/api/chat", { text: question, context: context || {} });
      draw();
    } catch (error) {
      waiting.remove();
      input.value = question;
      throw error;
    } finally {
      busy = false;
    }
  }

  const ask = (text) => send(text).catch((e) => toast(e.message, true));

  input.addEventListener("keydown", (e) => { if (e.key === "Enter") ask(); });
  fill(root,
    pageHead("coach", "Ask the coach", "Questions about your own games, answered from your analysed moves. Open any position to try it again.",
      button("Clear chat", async () => { data = await api("/api/chat/clear", {}); context = null; draw(); }, "small")),
    h("div.card.stack", log, h("div.row", input, button("Ask", () => send(), "primary")), ideas));
  draw();

  const asked = JSON.parse(sessionStorage.getItem("ask") || "null");
  if (asked) {
    sessionStorage.removeItem("ask");
    context = { game_id: asked.game_id, ply: asked.ply };
    ask(asked.text);
  }
  requestAnimationFrame(toLatest);
  input.focus({ preventScroll: true });
  return {};
}
