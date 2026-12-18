import { api, h, fill, button, dayLabel, examples, loading, pageHead } from "../ui.js";
import { icon } from "../icons.js";

const START = { cards: "#/cards/plan", puzzles: "#/puzzles/plan", level: "#/level/plan", game: "#/play/plan" };
const KIND_ICON = { cards: "cards", puzzles: "tactics", level: "level", workout: "drills", game: "spar" };
const startOf = (entry) => (entry.kind === "workout" ? `#/drills/${entry.params.exercise}/plan` : START[entry.kind]);

function weekCard(week) {
  return h("div.card.stack", { style: "gap:10px" },
    h("div.spread", h("h2", { style: "margin:0" }, "This week"), h("span.small.muted", "Monday to Sunday")),
    week.items.map((g) => h("div.goal", { class: g.done >= g.target ? "met" : "" },
      h("span.small", g.label),
      h("div.progress", h("i", { style: `width:${Math.min(100, (100 * g.done) / g.target)}%` })),
      h("span.small.num", `${g.done} / ${g.target}`))));
}

export default async function today(root, args, ctx) {
  let alive = true;
  let lastVersion = ctx.state.jobs.version;

  async function load() {
    const plan = await api("/api/today");
    if (alive) draw(plan);
  }

  function item(entry, nextId) {
    const label = entry.done ? "Done" : entry.progress ? "Continue" : "Start";
    return h("div.card.plan-item", { class: entry.done ? "done" : "" },
      h("div.num-badge", icon(entry.done ? "today" : KIND_ICON[entry.kind] || "train", 32)),
      h("div",
        h("h3", { style: "font-size:16px;margin:0" }, entry.title, " ", h("span.pill", `${entry.minutes} min`),
          entry.carried ? h("span.pill", { title: "Left over from your last session. It carries over once." }, "carried over") : null),
        h("div.muted.small", entry.detail),
        entry.target > 1 ? h("div.row", { style: "margin-top:6px;gap:8px;flex-wrap:nowrap" },
          h("div.progress", { style: "flex:1;max-width:260px" }, h("i", { style: `width:${(100 * entry.progress) / entry.target}%` })),
          h("span.small.muted.num", `${entry.progress} / ${entry.target}`)) : null),
      entry.done ? h("span.pill", "Complete")
        : h("a.btn.big", { href: startOf(entry), class: entry.id === nextId ? "primary" : "" }, label));
  }

  function draw(plan) {
    const state = ctx.state;
    const j = state.jobs;
    const left = j.pending + j.running;
    const focus = plan.focus;
    const info = focus.info;
    const done = plan.items.filter((i) => i.done).length;
    const next = plan.items.find((i) => !i.done);
    const blocks = [];

    blocks.push(pageHead("today", "Today’s plan", `${dayLabel(plan.day)} · ${plan.minutes} minutes`,
      button([icon("reset", 16), "New set"], async () => draw(await api("/api/today/new", {})))));

    for (const n of state.notices) {
      blocks.push(h("div.card.notice.spread", h("div", h("h3", "The coach changed your plan"), n.text),
        button("Got it", async () => { await api("/api/notices/seen", {}); await ctx.refresh(); await load(); }, "small")));
    }
    if (!state.engine.ok) blocks.push(h("div.card.notice.bad", h("h3", "Stockfish is missing"), state.engine.error, " ", h("a", { href: "#/settings" }, "Open settings")));
    for (const a of state.accounts.filter((a) => a.last_error)) {
      blocks.push(h("div.card.notice.warn", h("h3", `Could not sync ${a.username}`), a.last_error));
    }
    if (j.sync.running) blocks.push(h("div.card.notice", loading(j.sync.message)));
    if (left) {
      blocks.push(h("div.card.notice",
        h("h3", j.done ? `Still analysing ${left} games` : `Analysing your first games (${left} to go)`),
        h("p.muted.small", { style: "margin:0" }, j.done < 10
          ? "The plan gets sharper as results arrive. You can start training with what is ready, or play a sparring game meanwhile."
          : "You can train now; the profile updates as more games finish.")));
    }

    blocks.push(h("div.card",
      h("div.muted.small", focus.provisional ? "Starting focus (until enough games are analysed)" : "This block’s focus"),
      h("h2", { style: "margin:2px 0 4px;font-size:20px" }, focus.label,
        focus.strategy === "intensive" ? h("span.pill", { style: "margin-left:8px" }, "intensive") : null),
      h("p", { style: "margin:0" }, focus.why),
      info && info.rate !== undefined ? h("p.muted.small", { style: "margin:6px 0 0" },
        `You lose ${info.rate} ${info.unit}; your opponents lose ${info.benchmark}. `,
        Number(info.rate) < Number(info.benchmark) ? "You are ahead of them here, but it still costs you the most points. " : "",
        h("a", { href: "#/home" }, "See why")) : null,
      focus.note ? h("p.small", { style: "margin:6px 0 0" }, focus.note) : null));

    blocks.push(h("div.stack", { style: "gap:10px" }, plan.items.map((e) => item(e, next?.id))));

    if (done === plan.items.length && done) {
      blocks.push(h("div.card.notice", h("h3", "Today’s training is done"),
        h("p", { style: "margin:0" }, "Now play real games. The coach will measure whether this shows up. Extra practice is available under Puzzles and Sparring.")));
    }
    if (!plan.games && !left && !state.accounts.length) {
      blocks.push(h("div.card.spread", h("div", h("h3", "No games yet"), "Link an account so the plan is built from your own mistakes."),
        h("a.btn.primary", { href: "#/settings" }, "Add games")));
    }
    blocks.push(weekCard(plan.week));
    if (plan.pattern) {
      blocks.push(h("div.card",
        h("div.muted.small", "Your clearest mistake pattern"),
        h("h2", { style: "margin:2px 0 6px" }, plan.pattern.title),
        h("div.small.muted", `${plan.pattern.count} times in ${plan.pattern.games} games. The worst examples:`),
        examples(plan.pattern.examples.slice(0, 3))));
    }
    fill(root, blocks);
  }

  await load();
  return {
    destroy() { alive = false; },
    onState(state, before) {
      const busyChanged = state.jobs.sync.running !== before.jobs.sync.running || state.jobs.pending + state.jobs.running !== before.jobs.pending + before.jobs.running;
      if (state.jobs.version !== lastVersion || busyChanged) {
        lastVersion = state.jobs.version;
        load().catch(() => {});
      }
    },
  };
}
