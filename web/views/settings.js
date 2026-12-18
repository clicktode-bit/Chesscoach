import { api, h, fill, button, segmented, toast, date, pageHead } from "../ui.js";
import { pieceSets, pieceSrc, activePieces } from "../board.js";
import { VOICES } from "../voice.js";

const PLATFORM = { chesscom: "Chess.com", lichess: "Lichess" };

export default async function settings(root, args, ctx) {
  let alive = true;

  async function save(change, message = "Saved") {
    ctx.setState(await api("/api/settings", change));
    toast(message);
  }

  function draw() {
    const st = ctx.state, s = st.settings;
    let platform = "chesscom";
    const username = h("input", { type: "text", placeholder: "Username", autocomplete: "off", spellcheck: "false", "aria-label": "Username" });
    const select = (key, options, parse = (v) => v) => {
      const el = h("select", options.map(([v, l]) => h("option", { value: String(v), selected: s[key] === v }, l)));
      el.addEventListener("change", () => save({ [key]: parse(el.value) }).catch((e) => toast(e.message, true)));
      return el;
    };
    const checkbox = (label, checked, onChange) => {
      const box = h("input", { type: "checkbox", checked });
      box.addEventListener("change", () => onChange(box.checked).catch((e) => { toast(e.message, true); draw(); }));
      return h("label.check", box, label);
    };
    const engine = h("input", { type: "text", value: s.engine_path, placeholder: st.engine.path || "Path to stockfish.exe", style: "flex:1;min-width:240px", "aria-label": "Stockfish path" });

    const accounts = st.accounts.map((a) => h("div.spread",
      h("div", h("strong", a.username), " ", h("span.pill", PLATFORM[a.platform]),
        h("div.small.muted", `${a.games} games · ${a.last_sync ? `checked ${date(a.last_sync)} ${new Date(a.last_sync * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}` : "not synced yet"}`),
        a.last_error ? h("div.small", { style: "color:var(--critical)" }, a.last_error) : null),
      h("div.row",
        button("Unlink", async () => {
          if (!confirm(`Unlink ${a.username}? Imported games are kept.`)) return;
          ctx.setState(await api("/api/accounts/remove", { id: a.id }));
          draw();
        }, "small"),
        button("Unlink and delete games", async () => {
          if (!confirm(`Delete all ${a.games} games from ${a.username}, including their blunder cards? This cannot be undone.`)) return;
          ctx.setState(await api("/api/accounts/remove", { id: a.id, delete_games: true }));
          draw();
        }, "small danger"))));

    const classes = ["rapid", "blitz", "bullet", "daily"].map((c) => checkbox(c[0].toUpperCase() + c.slice(1), s.time_classes.includes(c), async (on) => {
      const next = on ? [...ctx.state.settings.time_classes, c] : ctx.state.settings.time_classes.filter((x) => x !== c);
      if (!next.length) throw new Error("Keep at least one game type.");
      await save({ time_classes: next });
    }));

    fill(root,
      pageHead("settings", "Settings"),
      h("div.card.stack",
        h("h2", { style: "margin:0" }, "Accounts"),
        accounts.length ? accounts : h("p.muted", { style: "margin:0" }, "No account linked."),
        h("div.row",
          segmented([["chesscom", "Chess.com"], ["lichess", "Lichess"]], platform, (v) => { platform = v; }),
          username,
          button("Link account", async () => {
            ctx.setState(await api("/api/accounts", { platform, username: username.value.trim() }));
            toast("Linked. Downloading games…");
            ctx.refresh();
            draw();
          }, "primary")),
        h("div.row", button("Sync now", async () => { await api("/api/sync", {}); toast("Checking for new games…"); ctx.refresh(); }, "small"),
          h("label.check", "Check automatically ", select("sync_hours", [[0, "only when I ask"], [1, "every hour"], [3, "every 3 hours"], [6, "every 6 hours"], [12, "every 12 hours"], [24, "daily"]], Number))),
        h("div.row", h("span.muted.small", "Game types to import:"), classes),
        h("label.check", "First import: ", select("backfill", [[30, "30 games"], [60, "60 games"], [100, "100 games"], [200, "200 games"], [500, "500 games"]], Number))),
      h("div.card.stack",
        h("h2", { style: "margin:0" }, "Training"),
        h("div", h("div.small.muted", "Daily time budget"), segmented([[10, "10 min"], [15, "15 min"], [30, "30 min"]], s.budget, (v) => save({ budget: v }).catch((e) => toast(e.message, true)))),
        checkbox("Also fetch fresh puzzles from lichess.org (needs internet; thousands are already built in)", s.online_puzzles, (on) => save({ online_puzzles: on }))),
      h("div.card.stack",
        h("h2", { style: "margin:0" }, "Analysis"),
        h("div.row", h("label.field", "Depth", select("quality", [["fast", "Fast"], ["standard", "Standard"], ["deep", "Deep (about 4× slower)"]])),
          h("label.field", "Games analysed at once", select("workers", [[0, `Automatic (${st.auto_workers})`], ...[1, 2, 4, 6, 8, 12].map((n) => [n, String(n)])], Number))),
        checkbox("Pause analysis (for example while the computer is busy)", s.paused, (on) => save({ paused: on })),
        h("div.row", engine, button("Use this engine", async () => { await save({ engine_path: engine.value.trim() }); draw(); }, "small")),
        h("div.small", st.engine.ok ? h("span.muted", `Using ${st.engine.path}`) : h("span", { style: "color:var(--critical)" }, st.engine.error)),
        h("div.row", button("Re-analyse all games", async () => {
          if (!confirm("Analyse every game again? This can take a while. Your training history is kept.")) return;
          await api("/api/analysis/redo", {});
          toast("All games queued");
          ctx.refresh();
        }, "small"))),
      h("div.card.stack",
        h("h2", { style: "margin:0" }, "App"),
        h("div", h("div.small.muted", "Theme"), segmented([["dark", "Dark"], ["light", "Light"], ["auto", "Match Windows"]], s.theme, (v) => save({ theme: v }).catch((e) => toast(e.message, true)))),
        h("div", h("div.small.muted", "Board colours"), segmented([["slate", "Slate"], ["green", "Green"], ["walnut", "Walnut"], ["blue", "Blue"]], s.board, (v) => save({ board: v }).catch((e) => toast(e.message, true)))),
        h("div", h("div.small.muted", "Pieces"), h("div.piece-sets", pieceSets().map(([id, label]) =>
          h("button", { type: "button", "aria-pressed": String(activePieces(s.pieces) === id), onclick: async () => {
            try { await save({ pieces: id }); draw(); } catch (e) { toast(e.message, true); }
          } }, h("span", ["wN", "bQ"].map((p) => h("img", { src: pieceSrc(p, id), alt: "" }))), h("small", label))))),
        checkbox("Board sounds", s.sounds, (on) => save({ sounds: on })),
        checkbox("Colour-blind friendly colours (blue and orange instead of green and red for good and bad)", s.colorblind, (on) => save({ colorblind: on })),
        VOICES.length > 1 ? h("div", h("div.small.muted", "Coach voice in game review"), segmented(VOICES, s.coach_voice || "coach", (v) => save({ coach_voice: v }).catch((e) => toast(e.message, true))),
          h("div.small.muted", { style: "margin-top:4px" }, "Hikaru uses chess.com's coach picture. His lines are written for this app, not said by him.")) : null,
        h("p.muted.small", { style: "margin:0" }, `Chess Coach ${st.version}. The only network requests fetch your public games and optional puzzles.`),
        h("p.muted.small", { style: "margin:0" }, "Includes Stockfish, Leela Chess Zero and python-chess (GPL v3; sources at stockfishchess.org, lczero.org and github.com/niklasf/python-chess), the Maia networks by CSSLab (GPL v3), openings and puzzles from lichess.org (public domain, CC0), and piece sets by Colin M.L. Burnett (GPL), Alexis Luengas (Apache 2.0), Armando H. Marroquin (GPL), Maurizio Monge (MIT), RhosGFX (CC0) and Nikolay Anzarov (CC BY 4.0)."),
        h("p.muted.small", { style: "margin:0" }, `Your data is stored in ${st.data_folder}`)));
  }

  draw();
  let seen = JSON.stringify(ctx.state.accounts.map((a) => [a.id, a.games, a.last_sync, a.last_error]));
  return {
    destroy() { alive = false; },
    onState(state) {
      const now = JSON.stringify(state.accounts.map((a) => [a.id, a.games, a.last_sync, a.last_error]));
      if (alive && now !== seen && !root.contains(document.activeElement)) { seen = now; draw(); }
    },
  };
}
