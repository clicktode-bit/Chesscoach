// Does the training work? Weekly summary and trends.
import { api, h, fill, date, empty, pageHead, rich } from "../ui.js";
import { lineChart, compareBars } from "../charts.js";

function delta(now, before, unit, higherIsBetter) {
  if (now === null || before === null || now === undefined || before === undefined) return null;
  const d = Math.round((now - before) * 10) / 10;
  if (!d) return h("div.sub", "same as the week before");
  const good = d > 0 === higherIsBetter;
  return h("div.sub", { style: `color:var(${good ? "--good-text" : "--critical"})` }, `${d > 0 ? "▲" : "▼"} ${Math.abs(d)}${Math.abs(d) === 1 ? unit.replace(/s$/, "") : unit} vs the week before`);
}

const shortDate = (iso) => new Date(iso + "T12:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short" });

export default async function progress(root) {
  const r = await api("/api/progress");
  const w = r.weekly;
  const g = w.games, p = w.previous, t = w.training;
  const tile = (label, value, extra) => h("div.tile", h("div.label", label), h("div.value", value), extra);
  const dash = (v, unit = "") => (v === null || v === undefined ? "—" : v + unit);

  const blocks = [
    pageHead("progress", "Progress", `This week: ${shortDate(w.start)} – ${shortDate(w.end)}`),
    h("div.card.notice", h("h2", "Weekly summary"), w.summary.map((s) => rich(s))),
    h("div.tiles",
      tile("Games played", g.games, delta(g.games, p.games, "", true)),
      tile("Accuracy", dash(g.accuracy, "%"), delta(g.accuracy, p.accuracy, " pts", true)),
      tile("Blunders per 100 moves", dash(g.blunder_rate), delta(g.blunder_rate, p.blunder_rate, "", false)),
      tile("Puzzle success", dash(t.puzzle_rate, "%"), h("div.sub", `${t.puzzles_correct} of ${t.puzzles}`)),
      tile("Cards retired", t.retired, h("div.sub", `${t.cards} reviewed`)),
      tile("Days trained", `${t.days} / 7`, h("div.sub", `${t.sparring} sparring game${t.sparring === 1 ? "" : "s"}`))),
    g.games || p.games ? h("div.card", h("h2", "Blunders per 100 moves this week"),
      compareBars({
        series: [{ name: "This week", color: "var(--series-1)" }, { name: "Week before", color: "var(--series-2)" }],
        rows: ["opening", "middlegame", "endgame"].map((k) => ({ label: k[0].toUpperCase() + k.slice(1), values: [g.phases[k].rate, p.phases[k].rate] })),
      })) : null,
  ].filter(Boolean);

  const weeks = r.series;
  if (weeks.filter((x) => x.games).length > 1) {
    const labels = weeks.map((x) => shortDate(x.week));
    blocks.push(h("div.grid",
      h("div.card", h("h2", "Blunder rate by phase, weekly"),
        lineChart({
          labels, min: 0, label: "Blunders per 100 moves by phase per week",
          series: [
            { name: "Opening", color: "var(--series-1)", values: weeks.map((x) => x.opening) },
            { name: "Middlegame", color: "var(--series-2)", values: weeks.map((x) => x.middlegame) },
            { name: "Endgame", color: "var(--series-3)", values: weeks.map((x) => x.endgame) },
          ],
        })),
      h("div.card", h("h2", "Accuracy, weekly average (%)"),
        lineChart({ labels, suffix: "%", label: "Average accuracy per week", series: [{ name: "Accuracy", color: "var(--series-1)", values: weeks.map((x) => x.accuracy) }] })),
      h("div.card", h("h2", "Puzzles solved first try (%)"),
        lineChart({ labels, suffix: "%", min: 0, max: 100, label: "Puzzle success per week", series: [{ name: "Success", color: "var(--series-1)", values: weeks.map((x) => x.puzzle_rate) }] }))));
  }

  if (r.games.length > 1) {
    blocks.push(h("div.card", h("h2", "Accuracy in your recent games (%)"), h("div.small.muted", "Click a point to open the game."),
      lineChart({
        labels: r.games.map((x) => date(x.end_time)), suffix: "%", label: "Accuracy per game",
        series: [{ name: "Accuracy", color: "var(--series-1)", values: r.games.map((x) => x.accuracy) }],
        onPick: (i) => { location.hash = `#/game/${r.games[i].id}`; },
      })));
  }

  const s = r.since_training;
  if (s) {
    blocks.push(h("div.card", h("h2", `Before and after you started training (${shortDate(s.since)})`),
      s.enough ? h("table", h("thead", h("tr", h("th", ""), h("th", "90 days before"), h("th", "Since"))),
        h("tbody",
          h("tr", h("td", "Games"), h("td.num", s.before.games), h("td.num", s.after.games)),
          h("tr", h("td", "Accuracy"), h("td.num", dash(s.before.accuracy, "%")), h("td.num", dash(s.after.accuracy, "%"))),
          h("tr", h("td", "Blunders per 100 moves"), h("td.num", dash(s.before.blunder_rate)), h("td.num", dash(s.after.blunder_rate))),
          h("tr", h("td", "Score"), h("td.num", dash(s.before.score, "%")), h("td.num", dash(s.after.score, "%")))))
        : h("p.muted", `A fair comparison needs at least 5 games on each side. So far: ${s.before.games} before, ${s.after.games} since.`)));
  }

  if (r.focus_history.length) {
    blocks.push(h("div.card", h("h2", "What the coach has been training"),
      h("table", h("thead", h("tr", ["Focus", "Method", "From", "To", "Outcome"].map((x) => h("th", x)))),
        h("tbody", r.focus_history.map((f) => h("tr", h("td", f.label), h("td", f.strategy), h("td.num", shortDate(f.started)), h("td.num", f.ended ? shortDate(f.ended) : "now"),
          h("td.small", f.note || (f.ended ? "" : "Judged after four weeks."))))))));
  }
  if (!r.games.length && !t.days) blocks.push(empty("Nothing measured yet", "Progress appears once games are analysed and you start training.", h("a.btn.primary", { href: "#/today" }, "Today’s plan")));
  fill(root, blocks);
  return {};
}
