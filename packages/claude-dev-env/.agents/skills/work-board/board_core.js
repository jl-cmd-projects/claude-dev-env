const WorkBoardCore = (() => {
  const SCHEMA = "work-board/1";
  const ALL_STATES = ["working", "waiting", "review", "failed", "done"];
  const NEEDS_YOU_STATES = ["failed", "waiting", "review"];
  const ALL_KINDS = ["thread", "task"];
  const MAX_CHANNELS = 50;
  const MAX_ITEMS = 200;
  const MIN_HEARTBEAT_SECONDS = 60;
  const MAX_HEARTBEAT_SECONDS = 3600;
  const MIN_QUIET_SECONDS = 60;
  const MAX_QUIET_SECONDS = 86400;
  const CLOCK_SKEW_SECONDS = 300;
  const TIME_PATTERN = /^([1-9]\d{3})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2})(\.\d{3})?)?(Z|[+-]\d{2}:\d{2})$/;
  const CHANNEL_ID_PATTERN = /^chan_[A-Za-z0-9]{1,80}$/;
  const ITEM_ID_PATTERNS = { thread: /^cmsg_[A-Za-z0-9]{1,120}$/, task: /^u[0-9a-f]{8,64}$/ };
  const MAIN_CHANNEL_LINK = "https://claude.ai/messages";
  const TEXT_LIMITS = { title: 80, updater: 80, name: 80, focus: 200, item_title: 200, stands: 200, needs: 200 };
  const FLAG_ORDER = { failed: 0, waiting: 1, review: 2, silent: 3, working: 4, done: 5 };
  const BOARD_KEYS = ["schema", "title", "updater", "updated_at", "heartbeat_seconds", "quiet_seconds", "channels"];
  const CHANNEL_KEYS = ["position", "name", "main", "focus", "items"];
  const ITEM_KEYS = ["kind", "title", "state", "last_activity_at", "stands", "needs"];
  const LINK_KEY = "url";

  const isPlainObject = candidate => candidate !== null && typeof candidate === "object" && !Array.isArray(candidate);
  const isCalendarDate = (year, month, day, hour, minute, second) => {
    const moment = new Date(Date.UTC(year, month - 1, day));
    return moment.getUTCMonth() === month - 1 && moment.getUTCDate() === day && hour < 24 && minute < 60 && second < 60;
  };
  const parseTime = text => {
    const match = typeof text === "string" ? TIME_PATTERN.exec(text) : null;
    if (!match || !isCalendarDate(...match.slice(1, 6).map(Number), Number(match[6] ?? 0))) return NaN;
    return Date.parse(text);
  };
  const isText = (candidate, limit, is_required) =>
    candidate === undefined ? !is_required : typeof candidate === "string" && [...candidate].length <= limit && (!is_required || candidate.trim().length > 0);
  const channelLink = (channel_id, channel) => (channel.main === true ? MAIN_CHANNEL_LINK : `${MAIN_CHANNEL_LINK}/${channel_id}`);
  const itemLink = (channel_id, item_id, board_item) =>
    board_item.kind === "thread" ? `https://claude.ai/code/project/${channel_id}?thread=${item_id}` : `aibo://task/${item_id}`;
  const reportUnknownKeys = (record, allowed_keys, say) => {
    for (const key of Object.keys(record)) {
      if (key === LINK_KEY) say("carries a link of its own, but the board builds every link from ids", key);
      else if (!allowed_keys.includes(key)) say("has a field the page does not know", key);
    }
  };
  const needsYou = board_item => NEEDS_YOU_STATES.includes(board_item.state);

  function checkItem(item_id, board_item, channel_number, item_number, context, all_problems) {
    const where = `channels.${context.channel_id}.items.${item_id}`;
    const who = `Item ${item_number} in channel ${channel_number}`;
    const report = (message, field) => all_problems.push({ message: `${who} ${message}.`, where: field ? `${where}.${field}` : where });
    if (!isPlainObject(board_item)) return void report("is not a record");
    if (!ALL_KINDS.includes(board_item.kind)) report("is neither a thread nor a task", "kind");
    else if (!ITEM_ID_PATTERNS[board_item.kind].test(item_id)) report(`has an id that is not a ${board_item.kind} id, so no link can open it`);
    if (!isText(board_item.title, TEXT_LIMITS.item_title, true)) report(`needs a title of up to ${TEXT_LIMITS.item_title} characters`, "title");
    if (!ALL_STATES.includes(board_item.state)) report("has a state the page does not know", "state");
    if (!isText(board_item.stands, TEXT_LIMITS.stands, false)) report(`has a progress line that is not text of up to ${TEXT_LIMITS.stands} characters`, "stands");
    if (!isText(board_item.needs, TEXT_LIMITS.needs, false)) report(`has a request line that is not text of up to ${TEXT_LIMITS.needs} characters`, "needs");
    if (needsYou(board_item) && (board_item.needs === undefined || (isText(board_item.needs, TEXT_LIMITS.needs, false) && !board_item.needs.trim()))) report("needs you but does not say what it needs", "needs");
    const activity_ms = parseTime(board_item.last_activity_at);
    if (board_item.last_activity_at !== undefined && Number.isNaN(activity_ms)) report("has a last activity time that is not a full time with a zone", "last_activity_at");
    else if (!Number.isNaN(activity_ms) && !Number.isNaN(context.updated_ms) && activity_ms > context.updated_ms + CLOCK_SKEW_SECONDS * 1000) {
      report("claims activity after the snapshot was taken", "last_activity_at");
    }
    if (board_item.kind === "thread" && board_item.last_activity_at === undefined) report("is a thread with no last activity time", "last_activity_at");
    reportUnknownKeys(board_item, ITEM_KEYS, (message, field) => report(message, field));
  }

  const byPosition = ([left_id, left], [right_id, right]) =>
    (isPlainObject(left) && Number.isInteger(left.position) ? left.position : Infinity) - (isPlainObject(right) && Number.isInteger(right.position) ? right.position : Infinity) || (left_id < right_id ? -1 : left_id > right_id ? 1 : 0);
  const sortedEntries = map => Object.entries(map).sort(byPosition);

  function validate(board, now_ms) {
    const all_problems = [];
    const report = (message, where) => all_problems.push({ message, where });
    if (!Number.isFinite(now_ms)) return [{ message: "There is no clock to judge freshness by.", where: "(clock)" }];
    if (!isPlainObject(board)) return [{ message: "The board is not a record.", where: "(root)" }];
    if (board.schema !== SCHEMA) report(`The board does not say it follows ${SCHEMA}.`, "schema");
    if (!isText(board.title, TEXT_LIMITS.title, true)) report(`The board needs a title of up to ${TEXT_LIMITS.title} characters.`, "title");
    if (!isText(board.updater, TEXT_LIMITS.updater, true)) report(`The board needs a writer name of up to ${TEXT_LIMITS.updater} characters.`, "updater");
    const updated_ms = parseTime(board.updated_at);
    if (Number.isNaN(updated_ms)) report("The snapshot time is not a full time with a zone.", "updated_at");
    else if (updated_ms > now_ms + CLOCK_SKEW_SECONDS * 1000) report("The snapshot time is in the future, so its freshness cannot be trusted.", "updated_at");
    const heartbeat = board.heartbeat_seconds;
    if (!(Number.isInteger(heartbeat) && heartbeat >= MIN_HEARTBEAT_SECONDS && heartbeat <= MAX_HEARTBEAT_SECONDS)) {
      report(`The update interval must be a whole number of seconds from ${MIN_HEARTBEAT_SECONDS} to ${MAX_HEARTBEAT_SECONDS}.`, "heartbeat_seconds");
    }
    const quiet = board.quiet_seconds;
    if (!(Number.isInteger(quiet) && quiet >= MIN_QUIET_SECONDS && quiet <= MAX_QUIET_SECONDS)) {
      report(`The quiet limit must be a whole number of seconds from ${MIN_QUIET_SECONDS} to ${MAX_QUIET_SECONDS}.`, "quiet_seconds");
    }
    for (const key of Object.keys(board)) if (!BOARD_KEYS.includes(key)) report("The board has a field the page does not know.", key);
    if (!isPlainObject(board.channels) || Object.keys(board.channels).length > MAX_CHANNELS) {
      report(`The board must hold up to ${MAX_CHANNELS} channels, each under its own id.`, "channels");
      return all_problems;
    }
    const main_count = Object.values(board.channels).filter(channel => isPlainObject(channel) && channel.main === true).length;
    if (main_count > 1) report("Only one channel can be the main channel.", "channels");
    sortedEntries(board.channels).forEach(([channel_id, channel], index) => {
      const channel_number = index + 1;
      const where = `channels.${channel_id}`;
      const say = (message, field) => report(`Channel ${channel_number} ${message}.`, field ? `${where}.${field}` : where);
      if (!CHANNEL_ID_PATTERN.test(channel_id)) say("has an id that is not a channel id, so no link can open it");
      if (!isPlainObject(channel)) return void say("is not a record");
      if (!Number.isInteger(channel.position) || channel.position < 0 || channel.position > 1000) say("needs a place in the order from 0 to 1000", "position");
      if (!isText(channel.name, TEXT_LIMITS.name, true)) say(`needs a name of up to ${TEXT_LIMITS.name} characters`, "name");
      if (channel.main !== undefined && channel.main !== true) say("can only be marked as the main channel with true", "main");
      if (!isText(channel.focus, TEXT_LIMITS.focus, false)) say(`has a purpose line that is not text of up to ${TEXT_LIMITS.focus} characters`, "focus");
      reportUnknownKeys(channel, CHANNEL_KEYS, say);
      if (!isPlainObject(channel.items) || Object.keys(channel.items).length > MAX_ITEMS) return void say(`must hold up to ${MAX_ITEMS} items, each under its own id`, "items");
      Object.keys(channel.items).sort().forEach((item_id, item_index) =>
        checkItem(item_id, channel.items[item_id], channel_number, item_index + 1, { updated_ms, channel_id }, all_problems));
    });
    return all_problems;
  }

  function itemView(channel_id, id, board_item, updated_ms, quiet_seconds) {
    const activity_ms = parseTime(board_item.last_activity_at);
    const silent_seconds = Number.isNaN(activity_ms) ? null : Math.max(0, (updated_ms - activity_ms) / 1000);
    const is_silent = board_item.state === "working" && board_item.kind === "thread" && silent_seconds !== null && silent_seconds > quiet_seconds;
    const flag = is_silent ? "silent" : board_item.state;
    return {
      id, kind: board_item.kind, title: board_item.title, state: board_item.state, flag,
      needs_you: needsYou(board_item), stands: board_item.stands ?? "", needs: board_item.needs ?? "", url: itemLink(channel_id, id, board_item),
      last_activity_ms: Number.isNaN(activity_ms) ? null : activity_ms, silent_seconds,
    };
  }

  const byFlag = (left, right) =>
    FLAG_ORDER[left.flag] - FLAG_ORDER[right.flag] ||
    (left.flag === "silent" ? left.last_activity_ms - right.last_activity_ms : (right.last_activity_ms ?? -Infinity) - (left.last_activity_ms ?? -Infinity)) || (left.id < right.id ? -1 : left.id > right.id ? 1 : 0);

  function emptyView(status, all_problems) {
    return {
      status, animate: false, problems: all_problems, title: "", updater: "", updated_ms: null, age_seconds: null,
      heartbeat_seconds: null, quiet_seconds: null, stale_at_ms: null, counts: null, needs_you: [], channels: [],
    };
  }

  function view(board, now_ms) {
    if (!Number.isFinite(now_ms)) return emptyView("invalid", [{ message: "There is no clock to judge freshness by.", where: "(clock)" }]);
    if (board === null || board === undefined) return emptyView("empty", []);
    const all_problems = validate(board, now_ms);
    if (all_problems.length) return emptyView("invalid", all_problems);
    const updated_ms = parseTime(board.updated_at);
    const age_seconds = Math.max(0, (now_ms - updated_ms) / 1000);
    const is_stale = age_seconds > board.heartbeat_seconds;
    const all_channels = sortedEntries(board.channels);
    const counts = { channels: all_channels.length, items: 0, needs_you: 0, silent: 0, working: 0, done: 0 };
    const all_needs_you = [];
    const all_channel_views = all_channels.map(([channel_id, channel]) => {
      const all_items = Object.entries(channel.items).map(([item_id, board_item]) => itemView(channel_id, item_id, board_item, updated_ms, board.quiet_seconds)).sort(byFlag);
      const channel_counts = { items: all_items.length, needs_you: 0, silent: 0, working: 0, done: 0 };
      for (const item_view of all_items) {
        if (item_view.needs_you) channel_counts.needs_you += 1;
        else if (item_view.flag === "silent") channel_counts.silent += 1;
        else if (item_view.flag === "working") channel_counts.working += 1;
        else channel_counts.done += 1;
        if (item_view.needs_you) all_needs_you.push({ ...item_view, channel_id, channel_name: channel.name });
      }
      for (const key of Object.keys(channel_counts)) counts[key] += channel_counts[key];
      return { id: channel_id, name: channel.name, url: channelLink(channel_id, channel), focus: channel.focus ?? "", counts: channel_counts, items: all_items };
    });
    all_needs_you.sort((left, right) => FLAG_ORDER[left.flag] - FLAG_ORDER[right.flag]);
    const status = is_stale ? "stale" : counts.needs_you || counts.silent ? "attention" : counts.working ? "working" : "quiet";
    return {
      status, animate: !is_stale && counts.working > 0, problems: [], title: board.title, updater: board.updater, updated_ms, age_seconds,
      heartbeat_seconds: board.heartbeat_seconds, quiet_seconds: board.quiet_seconds, stale_at_ms: updated_ms + board.heartbeat_seconds * 1000,
      counts, needs_you: all_needs_you, channels: all_channel_views,
    };
  }

  return { SCHEMA, ALL_STATES, NEEDS_YOU_STATES, CLOCK_SKEW_SECONDS, MIN_HEARTBEAT_SECONDS, MAX_HEARTBEAT_SECONDS, parseTime, channelLink, itemLink, validate, view };
})();
