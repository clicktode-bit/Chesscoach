import { api, h, fill, button, date, resultPill, toast, grade, pageHead } from "../ui.js";

const PLATFORM = { chesscom: "Chess.com", lichess: "Lichess", pgn: "PGN", sparring: "Sparring" };
const filters = { result: "", time: "", review: "", q: "", offset: 0 };

// Whether you have been through your mistakes in a game.
function reviewCell(g) {
  if (g.reviewed) return h("span.pill.done", { title: g.found != null ? "Mistakes found at the first try when you replayed them" : "You have been through your mistakes" },
    g.found != null ? `✓ ${g.found}/${g.total} found` : "✓ reviewed");
  return h("span.small.muted", g.has_mistakes ? "to review" : "—");
}

export default async function games(root, args, ctx) {
  let alive = true;
  let lastKey = "";
  const list = h("div.card", { style: "padding:6px 8px" });

  async function load() {
    const params = new URLSearchParams(Object.entries(filters).filter(([, v]) => v !== "" && v !== 0));
    const data = await api("/api/games?" + params);
    if (!alive) return;
    if (!data.games.length) {
      fill(list, h("p.muted", { style: "margin:14px" }, filters.result || filters.time || filters.review || filters.q ? "No games match these filters." : "No games yet. Sync an account or import a PGN."));
      return;
    }
    const rows = data.games.map((g) => {
      const analysed = g.status === "done";
      return h("tr.link", { tabindex: "0", onclick: () => ctx.go(`#/game/${g.id}`), onkeydown: (e) => { if (e.key === "Enter") ctx.go(`#/game/${g.id}`); } },
        h("td", resultPill(g.result)),
        h("td", h("div", h("strong", g.opp_name || "Unknown"), g.opp_rating ? h("span.muted", ` (${g.opp_rating})`) : null),
          h("div.small.muted", g.opening || "")),
        h("td.small", `${g.time_class}`, h("div.muted", `as ${g.user_color}`)),
        h("td.num", analysed && g.user_accuracy !== null ? `${g.user_accuracy}%` : h("span.small.muted", { title: g.error || "" }, ({ pending: "queued", running: "analysing…", error: "failed" })[g.status] || "—")),
        h("td", analysed ? h("div.row", { style: "gap:5px;flex-wrap:nowrap" },
          g.brilliant ? [grade("brilliant"), h("span.small.num", g.brilliant)] : null,
          g.blunders ? [grade("blunder"), h("span.small.num", g.blunders)] : null,
          g.mistakes ? [grade("mistake"), h("span.small.num", g.mistakes)] : null,
          !g.brilliant && !g.blunders && !g.mistakes ? h("span.small.muted", "clean") : null) : null),
        h("td", reviewCell(g)),
        h("td.small.muted", date(g.end_time), h("div", PLATFORM[g.platform] || g.platform)));
    });
    const from = data.offset + 1, to = data.offset + data.games.length;
    fill(list,
      h("div.scroll-x", h("table",
        h("thead", h("tr", ["Result", "Opponent", "Type", "Accuracy", "Your errors", "Review", "Played"].map((t) => h("th", t)))),
        h("tbody", rows))),
      h("div.spread", { style: "padding:10px" }, h("span.small.muted", `${from}–${to} of ${data.total}`),
        h("div.row",
          h("button.small", { disabled: data.offset === 0, onclick: () => { filters.offset = Math.max(0, data.offset - 50); load(); } }, "Newer"),
          h("button.small", { disabled: to >= data.total, onclick: () => { filters.offset = data.offset + 50; load(); } }, "Older"))));
  }

  const text = h("textarea", { placeholder: "Paste one or more games in PGN format here…", "aria-label": "PGN text" });
  const file = h("input", { type: "file", accept: ".pgn,.txt", "aria-label": "PGN file" });
  file.addEventListener("change", async () => {
    const f = file.files[0];
    if (!f) return;
    if (f.size > 4 * 1024 * 1024) return toast("That file is too large (4 MB at most).", true);
    text.value = await f.text();
  });
  const color = h("select", [["auto", "Detect my side"], ["white", "I played White"], ["black", "I played Black"]].map(([v, l]) => h("option", { value: v }, l)));
  const importer = h("details.card", { open: args[0] === "import" },
    h("summary", { style: "margin:0;font-size:14px" }, "Import a PGN (over-the-board games, other sites)"),
    h("div.stack", { style: "margin-top:12px;gap:10px" }, text, h("div.row", file, color,
      button("Import and analyse", async () => {
        const result = await api("/api/pgn", { pgn: text.value, color: color.value });
        toast(result.added ? `${result.added} game${result.added > 1 ? "s" : ""} added` : "Those games are already imported");
        text.value = "";
        file.value = "";
        await ctx.refresh();
        if (result.ids.length === 1) ctx.go(`#/game/${result.ids[0]}`);
        else load();
      }, "primary"))));

  const select = (key, options) => {
    const el = h("select", { "aria-label": key }, options.map(([v, l]) => h("option", { value: v, selected: filters[key] === v }, l)));
    el.addEventListener("change", () => { filters[key] = el.value; filters.offset = 0; load(); });
    return el;
  };
  const search = h("input", { type: "search", placeholder: "Opponent or opening", value: filters.q, "aria-label": "Search" });
  let wait;
  search.addEventListener("input", () => { clearTimeout(wait); wait = setTimeout(() => { filters.q = search.value.trim(); filters.offset = 0; load(); }, 250); });

  fill(root,
    pageHead("games", "My games", "Click a game to review it move by move.",
      ctx.state.accounts.length ? button("Sync now", async () => { await api("/api/sync", {}); toast("Checking for new games…"); await ctx.refresh(); }, "primary")
        : h("a.btn.primary", { href: "#/settings" }, "Link an account")),
    importer,
    h("div.row",
      select("result", [["", "All results"], ["win", "Wins"], ["loss", "Losses"], ["draw", "Draws"]]),
      select("time", [["", "All types"], ["rapid", "Rapid"], ["blitz", "Blitz"], ["bullet", "Bullet"], ["daily", "Daily"], ["otb", "PGN"], ["sparring", "Sparring"]]),
      select("review", [["", "Reviewed or not"], ["todo", "To review"], ["done", "Reviewed"]]),
      search,
      ctx.state.jobs.failed ? button(`Retry ${ctx.state.jobs.failed} failed`, async () => { await api("/api/analysis/retry", {}); await ctx.refresh(); load(); }, "small") : null),
    list);
  await load();
  return {
    destroy() { alive = false; },
    onState(state) {
      const key = `${state.jobs.version}:${state.games}:${state.jobs.running}`;
      if (key !== lastKey) { lastKey = key; if (!list.contains(document.activeElement)) load().catch(() => {}); }
    },
  };
}
