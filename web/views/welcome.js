import { api, h, fill, button, segmented, toast, pageHead } from "../ui.js";

export default async function welcome(root, args, ctx) {
  let platform = "chesscom";
  let budget = ctx.state.settings.budget;
  const suggestion = ctx.state.suggestion;
  const name = h("input", { type: "text", id: "username", autocomplete: "off", spellcheck: "false", placeholder: "Your username", value: suggestion || "", style: "flex:1;min-width:200px;font-size:17px" });
  const count = h("select", [30, 60, 100, 200].map((n) => h("option", { value: String(n), selected: n === ctx.state.settings.backfill }, `${n} recent games`)));
  const status = h("p.muted.small", { role: "status" });

  const start = button("Import my games", async () => {
    if (!name.value.trim()) { name.focus(); throw new Error("Type your username first."); }
    status.textContent = "Checking the account…";
    try {
      await api("/api/settings", { backfill: Number(count.value), budget });
      ctx.setState(await api("/api/accounts", { platform, username: name.value.trim() }));
    } finally {
      status.textContent = "";
    }
    toast("Account linked. Your games are on the way.");
    ctx.refresh();
    ctx.go("#/home");
  }, "primary big");
  name.addEventListener("keydown", (e) => { if (e.key === "Enter") start.click(); });

  fill(root, h("div.welcome.stack",
    pageHead("report", "Get better from your own games"),
    h("p.muted", { style: "margin:0" }, "Link your account once. The coach finds your mistakes, builds a short daily plan around them, and checks whether your next games improve. Everything is analysed on this computer."),
    h("div.steps",
      h("div", h("b", "1 · Import"), "Your games arrive automatically."),
      h("div", h("b", "2 · Analyse"), "Stockfish checks every move."),
      h("div", h("b", "3 · Train"), "Fix your own blunders daily."),
      h("div", h("b", "4 · Measure"), "See if it shows up in new games.")),
    h("div.card.stack",
      h("h2", { style: "margin:0" }, "Link your account"),
      segmented([["chesscom", "Chess.com"], ["lichess", "Lichess"]], platform, (v) => { platform = v; }),
      h("label.field", { for: "username" }, "Username (no password needed: only public games are read)"),
      h("div.row", name),
      h("div.row",
        h("label.field", "How far back", count),
        h("div.field", h("div.small.muted", "Daily training time"),
          segmented([[10, "10 min"], [15, "15 min"], [30, "30 min"]], budget, (v) => { budget = v; }))),
      h("div.row", start, status),
      suggestion ? h("p.muted.small", `“${suggestion}” was filled in from your Weakness Finder settings. Change it if that is not you.`) : null),
    h("div.row",
      h("span.muted.small", "No online account?"),
      button("Import a PGN file", async () => { ctx.setState(await api("/api/settings", { onboarded: true })); ctx.go("#/games/import"); }, "small"),
      button("Just play a sparring game", async () => { ctx.setState(await api("/api/settings", { onboarded: true })); ctx.go("#/play"); }, "small"))));
  name.focus();
}
