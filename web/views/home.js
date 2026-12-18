// Home: the report on how you are playing, with one tab per skill.
import { api, h, fill, button, date, examples, empty, loading, rich, toast } from "../ui.js";
import { icon } from "../icons.js";
import { trendChart, gauge, compareBars, sparkline } from "../charts.js";

const TABS = [["", "report", "Overview"], ["blunders", "blunders", "Blunders"], ["tactics", "tactics", "Tactics"],
  ["openings", "openings", "Openings"], ["conversion", "conversion", "Conversion"], ["defence", "defence", "Defence"],
  ["endgames", "endgames", "Endgames"], ["clock", "clock", "Clock"]];
// What to practise for each skill.
const TRAINING = {
  blunders: ["Look at a move for a moment before you make it.", [["#/cards", "Blunder cards"], ["#/drills/pair", "Pick the safe move"], ["#/drills/check", "Safe or blunder?"], ["#/drills/vision", "Board vision"]]],
  tactics: ["Patterns, and the habit of looking when nobody tells you there is one.", [["#/puzzles", "Puzzles"], ["#/drills/slip", "Spot the slip"], ["#/drills/find", "Best move, no hints"], ["#/drills/mates", "Mate patterns"]]],
  openings: ["Fix the positions you actually reach.", [["#/drills/openings", "Opening fixer"], ["#/drills/play", "Trouble spots"]]],
  conversion: ["Replay the wins that got away until they are routine.", [["#/drills/play", "Win the won game"], ["#/drills/endgames", "Endgame essentials"]]],
  defence: ["Bad positions are saved by seeing what the other side wants.", [["#/drills/threat", "Stop the threat"], ["#/drills/play", "Hold the line"]]],
  endgames: ["A handful of positions decide a great many endgames.", [["#/drills/endgames", "Endgame essentials"], ["#/puzzles/endgame", "Endgame puzzles"]]],
  clock: ["Spend time where one move matters, and save it where many will do.", [["#/drills/clock", "Clock sense"], ["#/play", "Sparring with Think first"]]],
};
const trainCard = (id) => h("div.card.spread.train-card",
  h("div", h("h2", { style: "margin:0" }, "Train this"), h("div.small.muted", TRAINING[id][0])),
  h("div.row", TRAINING[id][1].map(([href, label], i) => h("a.btn", { href, class: i === 0 ? "primary" : "" }, label))));
const PERIODS = [["30", "Last 30 days"], ["90", "Last 90 days"], ["365", "Last year"], ["all", "All time"]];
const TREND = { improving: "▲ Improving", declining: "▼ Declining", flat: "▬ Flat", unknown: "Trend: not enough games" };
const SKILL_HELP = "Your rating moved up or down by how you compare with your own opponents in that skill. A rough guide, not an official rating.";
const choice = { pool: "", days: "", chart: "rating" };
const title = (s) => s[0].toUpperCase() + s.slice(1);

function areaCard(a, rank) {
  if (!a || a.rate === undefined) return h("div.card", h("h2", a?.label || "No data"), h("p.muted.small", "No data yet for this area."));
  const t = a.trend;
  return h("div.card",
    h("div.spread", h("h2", { style: "margin:0" }, a.label), rank === 0 ? h("span.badge", "FIX FIRST") : rank > 0 ? h("span.pill", `priority ${rank + 1}`) : h("span.pill", { title: "The sample is too small to rank" }, "early data")),
    h("div.score", { style: "margin-top:9px" }, h("b", a.score), h("span.muted.small", "/ 100 · 50 = level with your opponents")),
    h("div.meter", { role: "meter", "aria-valuenow": a.score, "aria-valuemin": 0, "aria-valuemax": 100, "aria-label": a.label }, h("i", { style: `width:${a.score}%` }), h("u")),
    h("p.small", { style: "margin:0" }, "You lose ", h("strong", a.rate), ` ${a.unit}. Opponents: ${a.benchmark}. You are ${a.verdict} them.`),
    h("div.spread", { style: "margin-top:8px" },
      h("span.small", { class: "trend-" + t.label, title: t.text }, TREND[t.label]),
      t.spark?.length > 1 ? sparkline(t.spark, `${a.label} loss over recent games, lower is better`) : null),
    a.examples.length ? h("details", h("summary", `Show the moves behind this (${a.examples.length})`), examples(a.examples)) : null);
}

const tile = (label, value, sub) => h("div.tile", h("div.label", label), h("div.value", value ?? "—"), sub ? h("div.sub", sub) : null);
const pct = (v) => (v === null || v === undefined ? "—" : `${v}%`);
const gameList = (items) => h("ul.examples", items.map((g) => h("li", h("a", { href: `#/game/${g.game_id}` }, g.game))));

export default async function home(root, args, ctx) {
  const tab = TABS.some(([id]) => id === args[0]) ? args[0] : "";
  let alive = true;
  let version = ctx.state.jobs.version;
  let data, peers, coach;

  async function load() {
    const params = new URLSearchParams();
    if (choice.pool) params.set("pool", choice.pool);
    if (choice.days) params.set("days", choice.days);
    const [next, level, told] = await Promise.all([api("/api/report?" + params), api("/api/level/brief").catch(() => null), api("/api/coach").catch(() => null)]);
    if (!alive) return;
    data = next;
    peers = level;
    coach = told;
    draw();
  }

  function pick(options, value, onChange, label) {
    const el = h("select", { "aria-label": label }, options.map(([v, text]) => h("option", { value: v, selected: v === value }, text)));
    el.addEventListener("change", () => { onChange(el.value); load().catch((e) => toast(e.message, true)); });
    return el;
  }

  function tabs() {
    const elo = Object.fromEntries(data.skills.map((s) => [s.id, s.elo]));
    return h("nav.tabs", { "aria-label": "Report sections" }, TABS.map(([id, ic, label]) =>
      h("a.btn.tab", { href: `#/home${id ? "/" + id : ""}`, "aria-current": id === tab ? "page" : null }, icon(ic, 29), label,
        elo[id] ? h("span.r", String(elo[id])) : null)));
  }

  function header() {
    const name = data.name || "Your games";
    const summary = () => [
      `Chess Coach report: ${name}`,
      `${data.games} games (${data.pools.find((p) => p.id === data.pool).label}, ${PERIODS.find(([v]) => v === data.period)[1].toLowerCase()})`,
      data.record.win_rate !== null ? `Win rate ${data.record.win_rate}%` : null,
      data.accuracy !== null ? `Accuracy ${data.accuracy}` : null,
      data.rating ? `Rating ${data.rating.now} (${data.rating.delta >= 0 ? "+" : ""}${data.rating.delta})` : null,
      data.estimate?.now ? `Estimated rating from results ${data.estimate.now}` : null,
      ...data.skills.filter((s) => s.elo).map((s) => `${s.label} about ${s.elo}`),
    ].filter(Boolean).join("\n");
    return h("div.who",
      h("div.id", h("span.avatar.big", name[0]),
        h("div",
          h("h1", name, h("a.btn.small.icon-btn", { href: "#/settings", title: "Manage accounts", "aria-label": "Manage accounts" }, icon("edit", 15))),
          h("div.meta", h("span", h("b", String(data.games)), ` game${data.games === 1 ? "" : "s"}`), "·",
            pick(data.pools.map((p) => [p.id, p.label]), data.pool, (v) => { choice.pool = v; }, "Which games"),
            data.opp_range ? h("span.row.help", { style: "gap:5px", title: "Rating range of most of your opponents" }, icon("users", 14), h("b", `${data.opp_range[0]}-${data.opp_range[1]}`)) : null))),
      h("div.row",
        pick(PERIODS, data.period, (v) => { choice.days = v; }, "Period"),
        button([icon("reset", 16), "Update report"], async () => {
          if (!ctx.state.accounts.length) return ctx.go("#/settings");
          await api("/api/sync", {});
          toast("Checking for new games…");
          await ctx.refresh();
        }),
        button([icon("copy", 16), "Copy summary"], () => {
          const box = h("textarea", { style: "position:fixed;opacity:0" });
          box.value = summary();
          document.body.append(box);
          box.select();
          document.execCommand("copy");
          box.remove();
          toast("Summary copied");
        })));
  }

  // What the coach would say first: where you stand, and what the latest game showed.
  function coachCard() {
    if (!coach?.text) return null;
    const last = coach.latest;
    const input = h("input", { type: "text", maxlength: "500", placeholder: "Ask your coach, e.g. How do I stop blundering?", "aria-label": "Ask your coach" });
    const ask = (text) => {
      if (!text.trim()) return input.focus();
      sessionStorage.setItem("ask", JSON.stringify({ text }));
      ctx.go("#/coach");
    };
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") ask(input.value); });
    const queue = coach.queue;
    const waiting = () => {
      const { left, of, next } = queue;
      if (!left) return h("div.small.reviewed-note", of === 1 ? "✓ You have reviewed your latest game with mistakes." : `✓ You have reviewed your last ${of} games with mistakes.`);
      return h("div.row.review-queue",
        h("span.small", of === 1 ? "Your latest game with mistakes is still to review." : `${left} of your last ${of} games with mistakes ${left === 1 ? "is" : "are"} still to review.`),
        next.id === last?.id ? null : h("a.btn.small", { href: `#/game/${next.id}` }, `Review next: vs ${next.opponent || "Unknown"}`));
    };
    return h("div.card.stack.coach-card",
      h("div.page-title", icon("coach", 40), h("div", h("h2", { style: "margin:0" }, "Coach overview"), h("div.small.muted", "Where you stand, from your analysed games"))),
      h("div.coach-cols",
        h("div.story", rich(coach.text), h("a.btn.small", { href: "#/today" }, "Today’s training")),
        last ? h("div.coach-last",
          h("div.small.muted", `Latest game · vs ${last.opponent || "Unknown"} · ${date(last.when)}`, last.reviewed ? " · ✓ reviewed" : ""),
          h("strong", last.headline),
          last.moment ? h("div.small", h("strong.mono", last.moment.title), ` ${last.moment.text}`) : null,
          h("div.small", last.lesson ? [h("strong", last.lesson.title), `. ${last.lesson.tip}`] : "No serious mistake by you in this one."),
          h("div.row",
            h("a.btn.small.primary", { href: `#/game/${last.id}` }, "Review with the coach"),
            last.moment ? h("a.btn.small", { href: `#/game/${last.id}/${last.moment.ply}` }, "See that move") : null,
            last.lesson ? h("a.btn.small", { href: last.lesson.links[0].href }, last.lesson.links[0].label) : null)) : null),
      queue ? waiting() : null,
      h("div.row", coach.questions.map((q) => h("button.chip", { type: "button", onclick: () => ask(q) }, q))),
      h("div.row.coach-ask", input, button("Ask", () => ask(input.value), "primary")));
  }

  function howCard() {
    const estimate = data.estimate, rating = data.rating;
    const dial = h("div.gauge", gauge(estimate?.now ?? null),
      h("div.mid", h("b", estimate?.now ?? "—"),
        h("small", { title: "The rating that would explain your results against these opponents (performance rating), from up to your last 100 games in this period." },
          h("span.help", "Estimated Elo"), icon("help", 14)),
        !estimate?.now ? h("div.small.muted", { style: "margin-top:4px" }, !estimate ? "Pick one site and time control" : `Needs ${estimate.need || "a few"} more games`) : null));

    const r = data.record;
    const total = r.win + r.draw + r.loss || 1;
    const stats = h("div.stats",
      h("div.stat", h("div.k", h("span", icon("trophy", 15), h("span.help", { title: `${r.win} won, ${r.draw} drawn, ${r.loss} lost` }, "Win rate")),
        h("div.winbar", { "aria-hidden": "true" }, [["win", r.win], ["draw", r.draw], ["loss", r.loss]].map(([k, n]) => h("i", { style: `width:${(100 * n) / total}%;background:var(--${k})` })))),
        h("div.v", pct(r.win_rate))),
      h("div.stat", h("div.k", h("span", icon("target", 15), h("span.help", { title: "Average accuracy of your analysed games, calculated by this app" }, "Accuracy"))),
        h("div.v", data.accuracy ?? "—")),
      h("div.stat", h("div.k", h("span", icon("bar", 15), "Rating")),
        h("div.v", rating?.now ?? "—", rating ? h("span.delta", { class: rating.delta < 0 ? "down" : "", title: "Change over this period" }, `${rating.delta < 0 ? "↓" : "↑"} ${rating.delta < 0 ? "" : "+"}${rating.delta}`) : null)));

    const chartSide = h("div");
    const toggle = h("div.seg");
    function drawChart() {
      const block = choice.chart === "estimate" ? estimate : rating;
      fill(toggle, [["estimate", "Estimated Elo"], ["rating", "Rating"]].map(([id, label]) =>
        h("button.small", { type: "button", "aria-pressed": String(choice.chart === id), onclick: () => { choice.chart = id; drawChart(); } }, label)));
      if (!block?.history.length) {
        fill(chartSide, h("div.chartbox", { style: "min-height:232px;display:grid;place-items:center" },
          h("span.muted.small", data.pool === "all" ? "Ratings from different sites cannot share one chart. Pick a site above." : "Not enough games in this period yet.")));
        return;
      }
      const now = choice.chart === "estimate" ? block.history[block.history.length - 1][1] : block.now;
      fill(chartSide,
        h("div.chartbox", trendChart(block.history, { label: choice.chart === "estimate" ? "Estimated rating over time" : "Rating over time", to: Math.floor(Date.now() / 1000) })),
        h("div.chart-foot", h("span", "Now ", h("b.hl", String(now))), h("span", "Highest ", h("b", String(block.high))), h("span", "Lowest ", h("b", String(block.low)))));
    }
    drawChart();
    return h("div.card", h("div.how-head", h("h2", "How you are playing"), toggle), h("div.how", dial, stats, chartSide));
  }

  function lastGames() {
    if (!data.recent.length) return null;
    const count = (k) => data.recent.filter((g) => g.result === k).length;
    return h("div.card",
      h("div.spread", { style: "margin-bottom:13px" },
        h("h2", { style: "margin:0" }, `Your last ${data.recent.length} game${data.recent.length > 1 ? "s" : ""}`),
        h("div.key",
          [["win", "won"], ["draw", "drawn"], ["loss", "lost"]].map(([k, word]) => h("span", h("i", { style: `background:var(--${k})` }), h("b", String(count(k))), word)),
          h("span.flame", { title: "Wins in a row, counting from your newest game" }, icon("flame", 15), h("b", String(data.streak))))),
      h("div.strip", data.recent.map((g) => {
        const word = { win: "Won", loss: "Lost", draw: "Drew" }[g.result] || "Played";
        const text = `${word} vs ${g.opp || "Unknown"}${g.opp_rating ? ` (${g.opp_rating})` : ""}, ${date(g.end_time)}`;
        return h("a", { href: `#/game/${g.id}`, class: g.result, title: text, "aria-label": text },
          g.streak ? icon("flame", 17) : ({ win: "W", loss: "L", draw: "D" })[g.result] || "?");
      })));
  }

  function skillCard() {
    const base = data.rating?.now ?? null;
    const columns = data.skills.map((s) => {
      const value = base ? s.elo : s.score;
      const share = value === null ? 0 : base ? 50 + ((value - base) / 900) * 100 : value;
      const detail = s.need || `You ${s.you} · them ${s.them}`;
      return h("a.skill", { href: `#/home/${s.id}`, title: s.need ? s.need : `${s.unit}: you ${s.you}, your opponents ${s.them}` },
        h("span.tagv", value === null ? "—" : base ? String(value) : `${value}/100`),
        h("span.track", h("i", { style: `bottom:0;height:${value === null ? 0 : Math.max(5, Math.min(96, share))}%` })),
        h("span.name", icon(s.id, 24), s.label, h("small", detail)));
    });
    const weakest = data.skills.filter((s) => s.score !== null).sort((a, b) => a.score - b.score)[0];
    return h("div.card",
      h("div.spread", { style: "margin-bottom:10px" }, h("h2", { style: "margin:0" }, base ? "Your Elos" : "Your skills"),
        h("span.small.muted.row", { style: "gap:5px", title: base ? SKILL_HELP : "50 means level with your opponents" }, h("span.help", "estimates"), icon("help", 14))),
      h("div.scroll-x", h("div.skills",
        h("div.axis", h("div.base-label", { style: "top:124px" }, base ? "Rating" : "Opponents", h("b", String(base ?? 50)))),
        columns,
        h("div.base-line", { style: "top:124px" }))),
      weakest && weakest.score < 50 ? h("div.spread", { style: "margin-top:12px" }, h("span.small", "Furthest behind your opponents: ", h("strong", weakest.label.toLowerCase())),
        h("a.btn.small", { href: `#/home/${weakest.id}` }, "Train it")) : null);
  }

  function activityCard() {
    const a = data.activity;
    const nice = (iso) => new Date(iso + "T12:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short" });
    const describe = (d) => `${nice(d.day)} · ${d.games ? `${d.games} game${d.games > 1 ? "s" : ""}` : "no games"}${d.trained ? " · trained" : ""}`;
    const today = a.days.find((d) => d.today);
    const note = h("div.heat-note", today ? describe(today) : "");
    const level = (n) => (n === 0 ? "" : n <= 2 ? "l1" : n <= 5 ? "l2" : n <= 10 ? "l3" : "l4");
    const months = [];
    let seen = "";
    for (let w = 0; w * 7 < a.days.length; w++) {
      const month = new Date(a.days[Math.min(a.days.length - 1, w * 7 + 6)].day + "T12:00:00").toLocaleDateString("en-GB", { month: "short" });
      months.push(h("span", month === seen ? "" : month));
      seen = month;
    }
    return h("div.card",
      h("div.spread", { style: "margin-bottom:8px" }, h("h2", { style: "margin:0" }, "Activity"),
        h("div.key", h("span", h("i", { style: "background:var(--accent)" }), h("b", String(a.games)), "games"),
          h("span", h("i", { style: "background:var(--win);border-radius:50%" }), h("b", String(a.trained)), a.trained === 1 ? "day trained" : "days trained"))),
      h("div.heat", h("div.months", months),
        h("div.cells", a.days.map((d) => h("i", { class: [level(d.games), d.trained ? "trained" : "", d.today ? "today" : "", d.future ? "blank" : ""].filter(Boolean).join(" "),
          title: describe(d), onmouseenter: () => { note.textContent = describe(d); }, onmouseleave: () => { note.textContent = today ? describe(today) : ""; } }))),
        note));
  }

  function focusCard() {
    const first = data.areas.find((a) => a.id === data.order[0]);
    const pattern = data.tabs.blunders.patterns[0];
    if (!first && !pattern) return null;
    return h("div.card.spread", { style: "border-color:var(--accent-line)" },
      h("div.page-title", icon("today", 40),
        h("div",
          h("h2", { style: "margin:0" }, first ? `Fix first: ${first.label.toLowerCase()}` : pattern.title),
          h("div.small.muted", first ? `You lose ${first.rate} ${first.unit}; your opponents lose ${first.benchmark}.` : `${pattern.count} times in ${pattern.games} games.`),
          first && pattern ? h("div.small", "Clearest habit: ", pattern.title.toLowerCase(), ".") : null)),
      h("a.btn.primary.big", { href: "#/today" }, "Today’s training"));
  }

  function levelCard() {
    if (!peers?.blind && !peers?.next) return null;
    const lv = peers.level;
    return h("div.card.spread",
      h("div.page-title", icon("level", 40),
        h("div",
          h("h2", { style: "margin:0" }, "Level up"),
          h("div.small.muted", peers.blind ? `${peers.blind} of your recent costly moves had a better one that most players around ${lv.you_rating} find.` : ""),
          h("div.small", peers.next ? `${peers.next} more are where players around ${lv.up_rating} pull ahead.` : ""))),
      h("a.btn.big", { href: "#/level" }, "See the gap"));
  }

  // ------------------------------------------------------------ one tab per skill
  const rankOf = (id) => data.order.indexOf(id);
  const area = (id) => data.areas.find((a) => a.id === id);

  const sections = {
    blunders() {
      const b = data.tabs.blunders;
      return [
        h("div.tiles", tile("Blunders", b.total), tile("Per game", b.per_game), tile("Per 100 moves", b.rate, b.opp_rate !== null ? `opponents ${b.opp_rate}` : null),
          tile("Played in 5 s or less", pct(b.fast_share), "of blunders, with time to spare")),
        h("div.card.spread", h("div.page-title", icon("cards", 40), h("div", h("h2", { style: "margin:0" }, "Blunder cards"), h("div.small.muted", ctx.state.cards_due ? `${ctx.state.cards_due} waiting, each a position you got wrong. A few a day is plenty.` : "Nothing due today."))),
          h("a.btn.primary.big", { href: "#/cards" }, "Fix them")),
        h("div.grid",
          h("div.card", h("h2", "Blunders per 100 moves, by phase"),
            compareBars({ series: [{ name: "You", color: "var(--series-1)" }, { name: "Your opponents", color: "var(--series-2)" }], rows: b.phases.map((p) => ({ label: title(p.phase), values: [p.you, p.them] })) })),
          h("div.card", h("h2", "Your worst moves"), b.worst.length ? examples(b.worst) : h("p.muted", "No blunders in this period."))),
        h("div.card", h("h2", "Blunder fingerprint"),
          b.patterns.length ? h("div.stack", b.patterns.map((f) => h("div",
            h("div.spread", h("h3", { style: "font-size:14.5px;margin:0" }, f.title), h("a.btn.small", { href: `#/puzzles/${f.theme}` }, `Drill ${f.theme_label.toLowerCase()}`)),
            h("div.small.muted", `${f.count} serious mistakes in ${f.games} games · ${f.share}% of all your serious mistakes`),
            h("details", h("summary", "Show examples"), examples(f.examples)))))
            : h("p.muted", "No repeating pattern yet. A pattern needs at least three similar mistakes.")),
        b.fast.length ? h("div.card", h("h2", "Blunders played too fast"), examples(b.fast)) : null,
      ];
    },
    tactics() {
      const motifs = data.tabs.tactics.motifs.filter((m) => m.allowed + m.missed);
      return [
        h("div.grid", areaCard(area("tactics"), rankOf("tactics")), areaCard(area("strategy"), rankOf("strategy"))),
        h("div.card", h("h2", "Which tactics get you"),
          motifs.length ? h("div.scroll-x", h("table",
            h("thead", h("tr", ["Pattern", "You allowed", "You missed", "", ""].map((t) => h("th", t)))),
            h("tbody", motifs.map((m) => h("tr", h("td", h("strong", m.name)), h("td.num", m.allowed), h("td.num", m.missed),
              h("td", h("details", { style: "margin:0" }, h("summary", { style: "margin:0" }, "Moves"), examples(m.examples))),
              h("td", h("a.btn.small", { href: `#/puzzles/${m.theme}` }, "Drill")))))))
            : h("p.muted", "No tactical mistakes found in this period yet.")),
      ];
    },
    conversion() {
      const c = data.tabs.conversion;
      return [
        h("div.tiles",
          tile("Winning positions converted", pct(c.pct), c.opp_pct !== null ? `opponents ${c.opp_pct}%` : null),
          tile("Clearly winning", c.winning, `${c.won} of them won`)),
        h("div.card", h("h2", "Wins that slipped away"), c.failed.length ? examples(c.failed) : h("p.muted", "None in this period. Well converted.")),
      ];
    },
    defence() {
      const c = data.tabs.conversion;
      return [
        h("div.tiles",
          tile("Lost positions saved", pct(c.saved_pct), c.opp_saved_pct !== null ? `opponents ${c.opp_saved_pct}%` : null),
          tile("Clearly losing", c.losing, `${c.saved} drawn or won`)),
        c.comebacks.length ? h("div.card", h("h2", "Games you rescued"), gameList(c.comebacks))
          : h("div.card.muted", "No clearly lost game was saved in this period."),
      ];
    },
    endgames() {
      const blunders = data.tabs.blunders;
      const phase = blunders.phases.find((p) => p.phase === "endgame");
      return [
        h("div.tiles", tile("Endgame blunders per 100 moves", phase?.you, phase?.them !== null ? `opponents ${phase.them}` : null)),
        h("div.grid", areaCard(area("endgame"), rankOf("endgame"))),
      ];
    },
    clock() {
      const c = data.tabs.clock;
      return [
        h("div.tiles", tile("Lost on time", c.lost_count), tile("Won on time", c.won_count), tile("Mistakes in time trouble", pct(c.pressure_share), "of your serious mistakes")),
        h("div.grid", areaCard(area("time"), rankOf("time")),
          h("div.card", h("h2", "Seconds per move"),
            compareBars({ suffix: " s", series: [{ name: "You", color: "var(--series-1)" }, { name: "Your opponents", color: "var(--series-2)" }], rows: c.phases.map((p) => ({ label: title(p.phase), values: [p.you, p.them] })) }))),
        c.worst.length ? h("div.card", h("h2", "Mistakes made in time trouble"), examples(c.worst)) : null,
        c.lost_on_time.length ? h("div.card", h("h2", "Games lost on time"), gameList(c.lost_on_time)) : null,
      ];
    },
    openings() {
      const table = data.tabs.openings.table;
      return [
        h("div.grid", areaCard(area("opening"), rankOf("opening"))),
        h("div.card", h("h2", "Your openings"),
          table.length ? h("div.scroll-x", h("table",
            h("thead", h("tr", ["Opening", "Colour", "Games", "W / D / L", "Score", "Opening loss (you / opp.)"].map((t) => h("th", t)))),
            h("tbody", table.slice(0, 25).map((x) => h("tr.link", { tabindex: "0", title: "Open the latest game in this opening", onclick: () => ctx.go(`#/game/${x.game_ids[x.game_ids.length - 1]}`) },
              h("td", x.name), h("td", x.color), h("td.num", x.games), h("td.num", `${x.wins} / ${x.draws} / ${x.losses}`),
              h("td.num", { style: x.games >= 5 && x.score < 40 ? "color:var(--critical);font-weight:700" : x.games >= 5 && x.score >= 60 ? "color:var(--good-text);font-weight:700" : "" }, `${x.score}%`),
              h("td.num", `${x.loss_rate} / ${x.opp_loss_rate}`))))))
            : h("p.muted", "No analysed games in this period yet.")),
      ];
    },
  };

  function draw() {
    const state = ctx.state;
    const j = state.jobs;
    const left = j.pending + j.running;
    const body = [header()];
    for (const n of state.notices) {
      body.push(h("div.card.notice.spread", h("div", h("h3", "The coach changed your plan"), n.text),
        button("Got it", async () => { await api("/api/notices/seen", {}); await ctx.refresh(); await load(); }, "small")));
    }
    if (!state.engine.ok) body.push(h("div.card.notice.bad", h("h3", "Stockfish is missing"), state.engine.error, " ", h("a", { href: "#/settings" }, "Open settings")));
    for (const a of state.accounts.filter((a) => a.last_error)) body.push(h("div.card.notice.warn", h("h3", `Could not sync ${a.username}`), a.last_error));
    if (j.sync.running) body.push(h("div.card.notice", loading(j.sync.message)));
    else if (left) {
      const games = `${left} game${left > 1 ? "s" : ""}`;
      body.push(h("div.card.notice.row", j.paused ? null : h("span.spinner"),
        h("span", j.paused ? `Analysis is paused with ${games} waiting.` : `Analysing ${games}. The report sharpens as results arrive.`)));
    }
    if (!state.games) {
      body.push(empty("No games yet", "Link your account or import a game, and your report appears here.", h("a.btn.primary", { href: "#/settings" }, "Link an account"), h("a.btn", { href: "#/games/import" }, "Import a PGN")));
    } else if (!data.games) {
      body.push(empty("No games in this period", "Choose a longer period or another time control above."));
    } else if (!tab) {
      body.push(coachCard(), howCard(), lastGames(), h("div.two", skillCard(), activityCard()), focusCard(), levelCard());
    } else {
      if (!data.analysed) body.push(h("div.card.muted", "None of these games have been analysed yet."));
      else body.push(trainCard(tab), ...sections[tab]());
      if (data.analysed && data.analysed < 15) body.push(h("div.card.notice.warn", `Based on ${data.analysed} analysed games, so treat these as first impressions.`));
    }
    fill(root, tabs(), h("div.report", body.filter(Boolean)));
  }

  root.className = "page bleed";
  await load();
  return {
    destroy() { alive = false; },
    onState(state, before) {
      const busy = state.jobs.sync.running !== before.jobs.sync.running || state.jobs.pending + state.jobs.running !== before.jobs.pending + before.jobs.running;
      if ((state.jobs.version !== version || busy) && !root.querySelector("details[open]") && !["SELECT", "INPUT"].includes(document.activeElement?.tagName)) {
        version = state.jobs.version;
        load().catch(() => {});
      }
    },
  };
}
