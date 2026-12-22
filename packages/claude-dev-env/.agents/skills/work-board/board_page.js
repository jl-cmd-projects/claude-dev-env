{
const $ = id => document.getElementById(id);
const { count, duration, ago, clock } = BoardWords;
const page_title = document.title;
let embedded_state = null;
try { embedded_state = JSON.parse($("board-state").textContent); } catch { embedded_state = "unreadable"; }
let live_state = null;
let source = "embedded";
let comments = null;
let close_thread_id = null;
let is_sending = false;

const STAMP_STATE = { working: "moving", attention: "you", quiet: "idle", stale: "stuck", invalid: "stuck", empty: "idle" };
const ITEM_STATE = { failed: "stuck", waiting: "you", review: "you", silent: "stuck", working: "moving", done: "done" };
const STATE_WORDS = { failed: "Stuck", waiting: "Needs your answer", review: "Needs your review", silent: "Not updating", working: "Moving", done: "Done" };
const SOURCE_WORDS = { live: "Live from this page's database", embedded: "Snapshot inside this file", connecting: "Connecting to live updates", lost: "Live connection lost, showing the last data received" };
const GUIDE = {
  title: "For agents: how to keep this page current",
  items: [
    "The page shows one JSON record that follows <code>work-board/1</code>: <code>schema</code>, <code>title</code>, <code>updater</code>, <code>updated_at</code>, <code>heartbeat_seconds</code>, <code>quiet_seconds</code> and <code>channels</code>. Each channel sits under its id with <code>position</code>, <code>name</code>, an optional <code>main</code>, an optional <code>focus</code> and <code>items</code>. Each item sits under its thread or task id with <code>kind</code> (thread or task), <code>title</code>, <code>state</code> and optional <code>last_activity_at</code>, <code>stands</code> and <code>needs</code>.",
    "One collector writes it. Each round, read every channel and its threads, then write the record with a new <code>updated_at</code>, at least once every <code>heartbeat_seconds</code>. Past that, the page says \"Not updating\".",
    "A thread marked working with no activity for longer than <code>quiet_seconds</code> before <code>updated_at</code> shows as not updating.",
    "Write no links: the page builds each one from the ids and refuses a record that carries a link. An item that is waiting, ready for review or failed must say what it needs.",
    "On claude.ai, write the record to this page's database at <code>board/current</code> with the latest version: op set with the whole record the first time, then op merge with only the fields that changed. To remove a channel or item, merge <code>{\"__delete__\": true}</code> in its place. Anywhere else, replace the JSON in the script tag with id <code>board-state</code>.",
  ],
};

const currentView = () => WorkBoardCore.view(live_state ?? embedded_state, Date.now());
const headlineFor = board_view => {
  const counts = board_view.counts;
  switch (board_view.status) {
    case "attention": return counts.needs_you ? `${count(counts.needs_you, "item")} need${counts.needs_you === 1 ? "s" : ""} you` : `${count(counts.silent, "thread")} not updating`;
    case "working": return "All moving";
    case "quiet": return "Nothing running";
    case "stale": return "Not updating";
    case "invalid": return "Cannot trust this data";
    default: return "Waiting for the first update";
  }
};

const isClosable = item => comments && item.kind === "thread" && item.flag !== "done";
const closeAction = (label, subject) => ({ key: "close", label, aria: `Close ${subject}` });
const waitFor = (item, now_ms) => (item.last_activity_ms === null ? "" : `last activity ${ago((now_ms - item.last_activity_ms) / 1000)}`);
const whenFor = (item, now_ms) => {
  if (item.needs_you) return [STATE_WORDS[item.flag], waitFor(item, now_ms)].filter(Boolean).join(", ");
  if (item.flag === "silent") return `Not updating for ${duration(item.silent_seconds)}`;
  return item.last_activity_ms === null ? "" : `Active ${ago((now_ms - item.last_activity_ms) / 1000)}`;
};
const rowKey = (channel_id, item) => `${channel_id}/${item.id}`;
const rowFor = (item, channel_id, channel_name, now_ms) => ({
  id: rowKey(channel_id, item), group: channel_id, title: item.title, url: item.url, state: ITEM_STATE[item.flag], label: STATE_WORDS[item.flag],
  needs_you: item.needs_you, is_done: item.flag === "done",
  need: item.needs_you ? item.needs : "", doing: item.needs_you ? "" : item.stands, place: item.needs_you ? channel_name : "",
  when: whenFor(item, now_ms),
  links: item.needs_you ? [{ label: "Open", url: item.url, is_button: true }] : [],
  actions: isClosable(item) ? [closeAction("Close", item.title)] : [],
});

const alertFor = (board_view, now_ms) => {
  if (board_view.status === "invalid") return { state: "stuck", title: "This record failed its checks", text: "The board stays hidden until the collector fixes:", items: board_view.problems.slice(0, 12).map(problem => ({ text: problem.message })) };
  if (board_view.status !== "stale") return null;
  return { state: "stuck", title: `No update for ${duration(board_view.age_seconds)}`, text: `${board_view.updater} should write at least every ${duration(board_view.heartbeat_seconds)}. This is what it last saw, at ${clock(board_view.updated_ms)}. The next update was due by ${clock(board_view.stale_at_ms)}, so it is overdue by ${duration((now_ms - board_view.stale_at_ms) / 1000)}.` };
};

const paint = () => {
  const now_ms = Date.now();
  const board_view = currentView();
  const { status, counts } = board_view;
  const title = board_view.title || page_title;
  if (document.title !== title) document.title = title;
  const fresh = board_view.updated_ms === null ? "Channels and threads appear here when the collector writes its first record." : `Updated ${ago(board_view.age_seconds)} by ${board_view.updater}. Next update due by ${clock(board_view.stale_at_ms)}.`;
  const row_of = new Map(board_view.channels.flatMap(channel => channel.items.map(item => [rowKey(channel.id, item), rowFor(item, channel.id, channel.name, now_ms)])));
  BoardView.draw({
    status,
    stamp: { state: STAMP_STATE[status], text: title },
    headline: headlineFor(board_view),
    figures: counts ? [{ value: counts.silent, label: "not updating" }, { value: counts.working, label: "moving" }, { value: counts.channels, label: "channels" }] : [],
    lines: status === "stale" || status === "invalid" ? [] : [fresh],
    alert: alertFor(board_view, now_ms),
    arrange: "group",
    groups: board_view.channels.map(channel => ({ key: channel.id, title: channel.name, url: channel.url, focus: channel.focus, actions: channel.items.some(isClosable) ? [{ key: "close", label: "Close all", aria: `Close every open thread in ${channel.name}` }] : [] })),
    rows: [...board_view.needs_you.map(item => row_of.get(rowKey(item.channel_id, item))), ...[...row_of.values()].filter(row => !row.needs_you)],
    source: SOURCE_WORDS[source],
  });
};

const closeRequest = (channel, thread) => thread
  ? `Please close this thread from the board: "${thread.title}" in ${channel.name}. Thread id ${thread.id}, channel id ${channel.id}, link ${thread.url}.`
  : `Please close every open thread in ${channel.name} from the board. Channel id ${channel.id}, link ${channel.url}.`;
const sendClose = async text => {
  if (close_thread_id) {
    try { return await comments.sendToClaude({ threadId: close_thread_id, text }); } catch (error) { if (error?.code !== "reply_limit") throw error; }
  }
  return comments.sendToClaude({ anchor: await comments.anchorFor($("rest")), text });
};
const askToClose = async (_, row_id) => {
  if (is_sending || !comments) return;
  const all_channels = currentView().channels;
  const channel = all_channels.find(each => each.id === row_id.split("/")[0]);
  if (!channel) return;
  const thread = channel.items.find(each => rowKey(channel.id, each) === row_id);
  if (!thread && row_id !== channel.id) return;
  is_sending = true;
  $("note").textContent = "Asking Claude to close it.";
  try {
    close_thread_id = (await sendClose(closeRequest(channel, thread))).threadId;
    $("note").textContent = "Sent. Claude closes it and answers in this page's comments, and the board shows it closed on its next update.";
  } catch (error) {
    $("note").textContent = error?.code === "consent_required" ? "Allow this page to comment for you, then press Close again." : "That request did not send. You can still close the thread from its own page.";
  } finally { is_sending = false; }
};

addEventListener("claude:export", event => {
  event.detail.setRows("#rest", currentView().channels.flatMap(channel => channel.items.map(item => ({ Channel: channel.name, Item: item.title, State: STATE_WORDS[item.flag], "Where it stands": item.stands, "Needs from you": item.needs, Link: item.url }))));
});

BoardView.start({ guide: GUIDE, onAction: askToClose });
paint();
setInterval(paint, 15000);
if (window.claude && typeof window.claude.use === "function") {
  window.claude.use("comments").then(async namespace => {
    if (namespace && await namespace.canSendToClaude() === "available") { comments = namespace; paint(); }
  }).catch(() => {});
  source = "connecting";
  paint();
  window.claude.use("db").then(database => {
    if (!database) { source = "embedded"; paint(); return; }
    database.doc("board/current").onSnapshot(snapshot => {
      if (snapshot.exists) { live_state = snapshot.data(); source = "live"; }
      else if (!snapshot.metadata?.fromCache) { live_state = null; source = "embedded"; }
      paint();
    }, () => { source = live_state ? "lost" : "embedded"; paint(); });
  }).catch(() => { source = "embedded"; paint(); });
}
}
