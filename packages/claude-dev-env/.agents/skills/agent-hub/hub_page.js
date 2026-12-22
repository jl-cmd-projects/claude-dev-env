{
const $ = id => document.getElementById(id);
const { count, duration, ago, clock } = BoardWords;
const SORT_LABELS = { attention: "Needs you first", time_left: "Least time left", recent: "Newest update", title: "Name" };
const STATE_CLASS = { needs_you: "you", failed: "stuck", stale: "stuck", unchecked: "idle", working: "moving", idle: "idle", done: "done" };
const WAITING = ["needs_you", "failed"];
const GUIDE = {
  title: "For agents: how to show up here",
  items: [
    "Send your <code>agent-status/1</code> object, the one the agent status page uses, as JSON with <code>POST /api/status/&lt;your session id&gt;</code> and the header <code>Authorization: Bearer &lt;token&gt;</code>. The hub joins it to your session and shows your progress and time left.",
    "<code>status_update.mjs</code> sends it on each step when you pass <code>--hub</code> and <code>--hub-id</code>, or set <code>AGENT_HUB_URL</code> and <code>AGENT_HUB_ID</code>. Either way, set <code>AGENT_HUB_TOKEN</code> when the hub uses a token.",
    "A status that fails its checks is refused, and the answer lists each problem.",
    "A collector sends the <code>list_sessions</code> result with <code>POST /api/sessions</code> each round.",
  ],
};
const { ALL_BUCKETS, ALL_SORTS, BUCKET_LABELS } = AgentHubCore;
const saved = JSON.parse(localStorage.getItem("agent-hub") ?? "{}");
const ui = { sort: saved.sort ?? "attention", buckets: null, query: "", show_archived: saved.show_archived ?? false, theme: saved.theme ?? null };
const save = () => localStorage.setItem("agent-hub", JSON.stringify({ sort: ui.sort, show_archived: ui.show_archived, theme: ui.theme }));
const nudges = new Map();
let board = null;
let link = "connecting";
let peers_words = null;

const sinceWords = ms => (ms === null ? "never" : ago((Date.now() - ms) / 1000));
const timeFor = item => {
  if (item.bucket === "done") return item.updated_ms ? `Finished ${clock(item.updated_ms)}` : "";
  const updated = `Updated ${sinceWords(item.updated_ms)}`;
  if (item.bucket === "stale") return `Silent for ${duration((Date.now() - (item.status_updated_ms ?? item.updated_ms)) / 1000)}. ${updated}`;
  if (item.eta_seconds === 0 && item.eta_is_lower_bound) return `Past its estimate. ${updated}`;
  if (item.eta_seconds !== null) return `${item.eta_is_lower_bound ? "At least " : "About "}${duration(item.eta_seconds)} left. ${updated}`;
  return updated;
};
const needFor = item => [item.needs_action, item.problems.length ? `Its status failed the checks: ${item.problems[0].text}` : ""].filter(Boolean).join(" ");
const pageFor = item => `/agent/${encodeURIComponent(item.id)}`;
const rowFor = item => {
  const needs_you = WAITING.includes(item.bucket);
  return {
    id: item.id, group: item.bucket, title: item.title, url: pageFor(item), badge: item.is_unread ? "New" : "",
    state: STATE_CLASS[item.bucket], label: BUCKET_LABELS[item.bucket], needs_you, is_done: item.bucket === "done",
    need: needFor(item), doing: [item.current_task, item.activity].filter(Boolean).join(": "),
    progress: item.progress_percent === null || item.bucket === "done" ? null : { percent: item.progress_percent },
    place: [item.machine, item.counts ? `${item.counts.done} of ${count(item.counts.total, "task")} done` : "", item.parent_id ? "worker" : ""].filter(Boolean).join(", "),
    when: needs_you || ui.sort !== "attention" ? [BUCKET_LABELS[item.bucket], timeFor(item)].filter(Boolean).join(". ") : timeFor(item),
    links: [item.url ? { label: "Open session", url: item.url } : null, ...item.links].filter(Boolean).map(each => ({ ...each, is_button: needs_you })),
    actions: item.has_session && item.bucket !== "done" ? [{ key: "nudge", label: nudges.get(item.id) ?? "Nudge", disabled: nudges.has(item.id) }] : [],
  };
};

const headlineFor = (tally, open_count) => {
  if (link !== "live") return "Not updating";
  const waiting = tally.needs_you + tally.failed;
  if (waiting) return `${count(waiting, "agent")} need${waiting === 1 ? "s" : ""} you`;
  const quiet = tally.stale + tally.unchecked;
  if (quiet) return `${count(quiet, "agent")} went quiet`;
  if (tally.working && tally.working < open_count) return `${tally.working} of ${count(open_count, "agent")} moving`;
  return tally.working ? "All moving" : "Nothing running";
};

const finishLine = open => {
  const timed = open.filter(item => item.eta_seconds > 0).sort((a, b) => a.eta_seconds - b.eta_seconds);
  const partial = timed.filter(item => item.eta_is_lower_bound);
  const lastOf = all_items => Math.max(0, ...all_items.map(item => item.finish_ms ?? 0));
  const full = timed.filter(item => !item.eta_is_lower_bound);
  const next = full[0];
  const last_finish_ms = lastOf(full);
  const overdue = open.filter(item => item.eta_seconds === 0 && item.eta_is_lower_bound).length;
  return [
    overdue ? `${count(overdue, "agent")} ${overdue === 1 ? "is past its estimate" : "are past their estimates"}.` : "",
    next ? `Earliest full estimate: ${next.title}, about ${duration(next.eta_seconds)} left.` : "",
    partial.length ? `${count(partial.length, "agent")} ${partial.length === 1 ? "has a partial estimate and finishes" : "have a partial estimate, and the last finishes"} no earlier than ${clock(lastOf(partial))}.` : "",
    last_finish_ms ? `${overdue || partial.length ? "The others" : "All agents with an estimate"} finish around ${clock(last_finish_ms)}.` : "",
  ].filter(Boolean).join(" ");
};

let all_waiting = [];
const announce = all_items => {
  const now_waiting = all_items.filter(item => WAITING.includes(item.bucket)).map(item => ({ key: `${item.id} ${item.bucket}`, words: `${item.title} ${item.bucket === "failed" ? "is stuck" : "needs you"}.` }));
  const all_keys = now_waiting.map(({ key }) => key);
  if (all_keys.length === all_waiting.length && all_keys.every(key => all_waiting.includes(key))) return;
  $("announce").textContent = now_waiting.filter(({ key }) => !all_waiting.includes(key)).map(({ words }) => words).join(" ");
  all_waiting = all_keys;
};

const paint = () => {
  const buttons = [{ key: "archived", label: "Show archived", pressed: ui.show_archived }, { key: "peers", label: peers_words ?? "Refresh cloud", disabled: peers_words !== null }, { key: "theme", label: `Theme: ${ui.theme ?? "system"}` }];
  if (!board) {
    const is_down = link === "down";
    BoardView.draw({ stamp: { text: is_down ? "Agent hub, reconnecting" : "Connecting" }, headline: is_down ? "Not updating" : "Agent hub", buttons });
    return;
  }
  const all_rows = AgentHubCore.rows(board.sessions, board.statuses, Date.now(), AgentStatusCore);
  const tally = AgentHubCore.tally(all_rows, ui);
  const shown = AgentHubCore.arrange(all_rows, ui);
  const open = all_rows.filter(item => (ui.show_archived || !item.is_archived) && item.bucket !== "done");
  announce(open);
  const waiting = tally.needs_you + tally.failed;
  document.title = waiting ? `(${waiting}) Agent hub` : "Agent hub";
  const fetched = board.sessions_fetched_at ? Date.parse(board.sessions_fetched_at) : null;
  const hidden_waiting = open.filter(item => WAITING.includes(item.bucket) && !shown.includes(item));
  const finish_line = link === "live" ? finishLine(open) : "";
  const is_done_filter = Boolean(ui.buckets?.includes("done"));
  const query = ui.query.trim();
  BoardView.draw({
    stamp: { text: link === "live" ? `Agent hub, live${fetched ? `, sessions read ${sinceWords(fetched)}` : ""}` : `Agent hub, reconnecting. This is the last list it sent${fetched ? `, from ${clock(fetched)}` : ""}.` },
    headline: headlineFor(tally, open.length),
    figures: open.length ? [{ value: open.length, label: `open agent${open.length === 1 ? "" : "s"}` }] : [],
    lines: finish_line ? [finish_line] : [],
    alert: hidden_waiting.length ? { state: "you", title: `Your filter hides ${count(hidden_waiting.length, "agent")} that need${hidden_waiting.length === 1 ? "s" : ""} you.`, items: hidden_waiting.map(item => ({ id: item.id, text: [item.title, needFor(item)].filter(Boolean).join(": "), url: pageFor(item) })) } : null,
    tools: all_rows.length ? { filters: ALL_BUCKETS.filter(bucket => tally[bucket] || ui.buckets?.includes(bucket)).map(bucket => ({ key: bucket, label: `${BUCKET_LABELS[bucket]} ${tally[bucket] ?? 0}`, state: STATE_CLASS[bucket], pressed: ui.buckets?.includes(bucket) })) } : null,
    arrange: ui.sort === "attention" ? "state" : "flat",
    groups: ALL_BUCKETS.map(bucket => ({ key: bucket, title: BUCKET_LABELS[bucket], state: STATE_CLASS[bucket] })),
    rows: shown.map(rowFor),
    is_done_open: (is_done_filter || query !== "") && JSON.stringify([is_done_filter, query]),
    empty: shown.length ? "" : all_rows.length ? "No agent matches." : "Agents appear here as soon as a session runs on this machine.",
    buttons,
  });
};

const applyTheme = () => { if (ui.theme) document.documentElement.dataset.theme = ui.theme; else delete document.documentElement.dataset.theme; };
const post = (path, body) => fetch(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
const refreshPeers = async () => {
  peers_words = "Reading cloud sessions";
  paint();
  try {
    const reply = await post("/api/peers/refresh", {});
    const answer = await reply.json();
    peers_words = reply.ok ? count(answer.saved, "cloud session") : answer.error;
  } catch (error) {
    peers_words = "Refresh failed";
  }
  paint();
  setTimeout(() => { peers_words = null; paint(); }, 6000);
};
const nudge = async id => {
  if (nudges.has(id)) return;
  nudges.set(id, "Nudging");
  paint();
  try {
    const reply = await post("/api/nudge", { id });
    const answer = await reply.json();
    nudges.set(id, !reply.ok ? answer.error : answer.delivered ? "Nudged" : answer.result);
  } catch (error) {
    nudges.set(id, "Nudge failed");
  }
  paint();
  setTimeout(() => { nudges.delete(id); paint(); }, 8000);
};
const ACTIONS = {
  nudge,
  peers: refreshPeers,
  archived: () => { ui.show_archived = !ui.show_archived; save(); paint(); },
  theme: () => { ui.theme = ui.theme === "dark" ? "light" : ui.theme === "light" ? null : "dark"; applyTheme(); save(); paint(); },
};

BoardView.start({
  guide: GUIDE,
  sorts: ALL_SORTS.map(sort => ({ key: sort, label: SORT_LABELS[sort] })),
  sort: ui.sort,
  onSort: sort => { ui.sort = sort; save(); paint(); },
  onQuery: query => { ui.query = query; paint(); },
  onFilter: bucket => { ui.buckets = ui.buckets?.[0] === bucket ? null : [bucket]; paint(); },
  onAction: (action, id) => ACTIONS[action](id),
});

const events = new EventSource("/api/events");
events.onmessage = event => { link = "live"; board = JSON.parse(event.data); paint(); };
events.onerror = () => { link = "down"; paint(); };
$("stamp").setAttribute("role", "status");
$("alert").removeAttribute("role");
applyTheme();
paint();
setInterval(paint, 15000);
}
