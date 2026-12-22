{
const $ = id => document.getElementById(id);
const { count, clock } = BoardWords;
const TRACKER = JSON.parse($("board-state").textContent) ?? {};
const LANES = [["you", "Needs you"], ["stuck", "Stuck"], ["moving", "Moving"], ["idle", "Not started"], ["done", "Done"]];
const TRACK = ["Card", "Builder", "Pull request", "Merged"];
const REMOVED_WORDS = { next: "Next step removed", links: "Links removed", steps: "Steps removed", summary: "Summary removed" };
const ROW_PARTS = { title: "title", next: "doing", links: "links" };
const when = iso => (iso ? clock(Date.parse(iso)) : "");
const sentence = text => text.charAt(0).toUpperCase() + text.slice(1);

const ITEMS = Object.entries(TRACKER.items ?? {}).map(([key, item]) => ({ key, ...item }));
const OWNERS = Object.fromEntries((TRACKER.owners || []).map(owner => [owner.key, owner.name]));
const state = { tab: "", tab_round: 0, owner: "all", query: "", is_search_folded: false };
try { Object.assign(state, JSON.parse(localStorage.getItem("work-tracker-view") || "{}")); } catch {}
const save = () => { try { localStorage.setItem("work-tracker-view", JSON.stringify({ tab: state.tab, tab_round: state.tab_round, owner: state.owner })); } catch {} };
const copy_words = new Map();

const laneOf = item => {
  if (item.status === "done") return "done";
  if (item.status === "blocked") return "stuck";
  if (item.needs_you) return "you";
  return item.status === "doing" ? "moving" : "idle";
};

const REVIEW_ROUND = Number(TRACKER.round) || 0;
if (state.tab === "open" && state.tab_round !== REVIEW_ROUND) state.tab = "";
const changeBaseline = () => {
  try {
    const held = JSON.parse(sessionStorage.getItem("work-tracker-baseline") || "null");
    if (held && held.round === REVIEW_ROUND) return held.baseline;
  } catch {}
  let baseline = REVIEW_ROUND - 1;
  try {
    const seen = localStorage.getItem("work-tracker-seen-round");
    if (seen !== null && Number.isFinite(Number(seen))) baseline = Math.min(Number(seen), REVIEW_ROUND);
  } catch {}
  try { sessionStorage.setItem("work-tracker-baseline", JSON.stringify({ round: REVIEW_ROUND, baseline })); } catch {}
  try { localStorage.setItem("work-tracker-seen-round", String(REVIEW_ROUND)); } catch {}
  return baseline;
};
const CHANGE_BASELINE = changeBaseline();
const changedParts = item => [].concat(item.changed_parts || []);
const isUnread = item => Number(item.changed_round) > CHANGE_BASELINE && changedParts(item).length > 0;
if (ITEMS.some(item => isUnread(item) && item.owner !== state.owner)) state.owner = "all";

const isWebAddress = address => { try { return ["http:", "https:"].includes(new URL(address, "https://page.invalid/").protocol); } catch { return false; } };

const rowFor = item => {
  const lane = laneOf(item);
  const step = item.status === "doing" ? 2 : item.card ? 1 : 0;
  const stamps = Object.fromEntries((item.changed_round ? changedParts(item) : []).map(part => [ROW_PARTS[part] ?? part, item.changed_round]));
  const points = [].concat(item.summary || []);
  const owner_steps = item.proposal && (lane !== "done" || (isUnread(item) && changedParts(item).includes("steps"))) ? item.owner_steps || [] : [];
  const links = (item.links || []).filter(each => isWebAddress(each.url));
  const is_shown = { next: item.next, links: links.length, steps: owner_steps.length, summary: points.length };
  const removed = isUnread(item) ? changedParts(item).filter(part => REMOVED_WORDS[part] && !is_shown[part]) : [];
  return {
    id: item.key, group: lane, title: item.title, state: lane === "done" ? "done" : lane, label: LANES.find(([key]) => key === lane)[1],
    needs_you: lane === "you", is_done: lane === "done", stamps,
    doing: item.next ? sentence(item.next) : "", place: OWNERS[item.owner] || item.owner || "",
    progress: lane === "done" ? null : { percent: (step + 1) * 25, label: lane === "idle" ? (item.card ? "Card made, waiting for a builder" : "No card yet") : `${TRACK[step]}, step ${step + 1} of ${TRACK.length}` },
    links: links.map(each => ({ ...each, is_button: true })),
    actions: lane === "done" ? [] : [{ key: "copy", label: copy_words.get(item.key) ?? "Copy starter", aria: `Copy the starter for ${item.title}` }],
    more: [
      ...(owner_steps.length ? [{ summary: `Your ${owner_steps.length} steps to create ${item.proposal.name}`, items: owner_steps, ordered: true, part: "steps" }] : []),
      ...removed.map(part => ({ text: REMOVED_WORDS[part], part: ROW_PARTS[part] ?? part })),
      { summary: "What it delivers", items: points, text: lane === "done" ? `Done ${when(item.done_at)}` : `Added ${when(item.added)}`, part: points.length ? "summary" : "", open: points.length > 0 && isUnread(item) && changedParts(item).includes("summary") },
    ],
  };
};

const headline = counts => {
  const things = (number, verbs) => `${count(number, "thing")} ${number === 1 ? verbs[0] : verbs[1]}`;
  if (!ITEMS.length) return "Nothing tracked yet";
  if (counts.you) return things(counts.you, ["needs you", "need you"]);
  if (counts.stuck) return `Nothing needs you, ${things(counts.stuck, ["is stuck", "are stuck"])}`;
  if (counts.moving) return `Nothing needs you, ${things(counts.moving, ["is moving", "are moving"])}`;
  return counts.idle ? `${things(counts.idle, ["is", "are"])} waiting to start` : "Everything is done";
};

const markChanges = () => {
  for (const node of document.querySelectorAll("[data-changed-round]")) {
    if (Number(node.dataset.changedRound) <= CHANGE_BASELINE || node.classList.contains("changed")) continue;
    node.classList.add("changed");
    const pill = document.createElement("span");
    pill.className = "pill-changed";
    pill.textContent = "Changed";
    (node.querySelector(":scope > summary") || node).prepend(pill);
  }
};

const render = () => {
  const counts = Object.fromEntries(LANES.map(([key]) => [key, ITEMS.filter(item => laneOf(item) === key).length]));
  const all_owners = (TRACKER.owners || []).filter(owner => ITEMS.some(item => item.owner === owner.key));
  if (all_owners.length < 2 || !all_owners.some(owner => owner.key === state.owner)) state.owner = "all";
  const query = state.query.trim().toLowerCase();
  const shown = ITEMS.filter(item => (state.owner === "all" || item.owner === state.owner)
    && (!query || [item.title, item.next || "", ...[].concat(item.summary || [])].join(" ").toLowerCase().includes(query)))
    .sort((a, b) => (laneOf(a) === "done" && laneOf(b) === "done" ? (b.done_at || "").localeCompare(a.done_at || "") : (a.added || "").localeCompare(b.added || "")));
  const finished = shown.filter(item => laneOf(item) === "done");
  const opens_itself = finished.length === shown.length || finished.some(isUnread);
  BoardView.draw({
    stamp: { text: `${TRACKER.title || document.title}, updated ${when(TRACKER.updated)}` },
    headline: headline(counts),
    figures: LANES.filter(([key]) => counts[key]).map(([key, label]) => ({ value: counts[key], label })),
    tools: ITEMS.length ? { filters: (all_owners.length > 1 ? all_owners : []).map(owner => ({ key: owner.key, label: owner.name, pressed: state.owner === owner.key })) } : null,
    arrange: "state",
    groups: LANES.map(([key, title]) => ({ key, title, state: key })),
    rows: shown.map(rowFor),
    is_done_open: query ? !state.is_search_folded : state.tab ? state.tab === "done" : opens_itself,
    empty: shown.length ? "" : ITEMS.length ? "No item matches." : "The first item shows up here when its work starts.",
  });
  markChanges();
};

const copyStarter = async (_, key) => {
  const copied = ITEMS.find(each => each.key === key);
  const text = copied.starter || copied.title;
  let words = "Copied";
  try { await navigator.clipboard.writeText(text); } catch {
    const area = document.createElement("textarea"); area.value = text; area.style.position = "fixed"; area.style.opacity = "0";
    document.body.append(area); area.select();
    let is_copied = false; try { is_copied = document.execCommand("copy"); } catch {}
    area.remove();
    if (!is_copied) words = "Copy blocked";
  }
  copy_words.set(key, words);
  render();
  setTimeout(() => { copy_words.delete(key); render(); }, 1800);
};

$("done").addEventListener("click", event => {
  const fold = event.target.closest("summary")?.parentElement;
  if (fold !== $("done").firstElementChild) return;
  if (state.query.trim()) { state.is_search_folded = fold.open; return; }
  Object.assign(state, { tab: fold.open ? "open" : "done", tab_round: REVIEW_ROUND });
  save();
});
BoardView.start({
  onAction: copyStarter,
  onFilter: owner => { state.owner = state.owner === owner ? "all" : owner; save(); render(); },
  onQuery: query => { Object.assign(state, { query, is_search_folded: false }); render(); },
});
render();
}
