const AgentStatusCore = (() => {
  const SCHEMA = "agent-status/1";
  const ALL_STATES = ["todo", "active", "done", "blocked", "skipped"];
  const FINISHED_STATES = ["done", "skipped"];
  const MAX_TASKS = 500;
  const MIN_HEARTBEAT_SECONDS = 30;
  const MAX_HEARTBEAT_SECONDS = 86400;
  const MAX_ESTIMATE_SECONDS = 2592000;
  const CLOCK_SKEW_SECONDS = 300;
  const ACTIVE_CREDIT_CAP = 0.95;
  const TIME_PATTERN = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d{1,9})?)?(Z|[+-]\d{2}:\d{2})$/;
  const TASK_ID_PATTERN = /^[A-Za-z0-9_.-]{1,64}$/;
  const TEXT_LIMITS = { title: 120, goal: 400, activity: 300, updater: 80, task_title: 200, note: 300, label: 60 };

  const isPlainObject = candidate => candidate !== null && typeof candidate === "object" && !Array.isArray(candidate);
  const parseTime = text => (typeof text === "string" && TIME_PATTERN.test(text) ? Date.parse(text) : NaN);
  const isText = (candidate, limit, is_required) =>
    candidate === undefined ? !is_required : typeof candidate === "string" && candidate.length <= limit && (!is_required || candidate.trim().length > 0);
  const isFinished = task => FINISHED_STATES.includes(task.state);

  function checkTask(task, index, now_ms, all_seen_ids, all_problems) {
    const where = `tasks[${index}]`;
    if (!isPlainObject(task)) return void all_problems.push(`${where} is not an object`);
    if (typeof task.id !== "string" || !TASK_ID_PATTERN.test(task.id)) all_problems.push(`${where}.id must be 1-64 letters, digits, _ . or -`);
    else if (all_seen_ids.has(task.id)) all_problems.push(`${where}.id "${task.id}" is used twice`);
    else all_seen_ids.add(task.id);
    if (!isText(task.title, TEXT_LIMITS.task_title, true)) all_problems.push(`${where}.title must be text up to ${TEXT_LIMITS.task_title} characters`);
    if (!ALL_STATES.includes(task.state)) all_problems.push(`${where}.state must be one of ${ALL_STATES.join(", ")}`);
    if (!isText(task.note, TEXT_LIMITS.note, false)) all_problems.push(`${where}.note must be text up to ${TEXT_LIMITS.note} characters`);
    const has_estimate = task.estimate_seconds !== undefined;
    if (has_estimate && !(Number.isFinite(task.estimate_seconds) && task.estimate_seconds >= 1 && task.estimate_seconds <= MAX_ESTIMATE_SECONDS)) {
      all_problems.push(`${where}.estimate_seconds must be a number from 1 to ${MAX_ESTIMATE_SECONDS}`);
    }
    const started_ms = parseTime(task.started_at);
    const finished_ms = parseTime(task.finished_at);
    for (const [field, parsed_ms] of [["started_at", started_ms], ["finished_at", finished_ms]]) {
      if (task[field] === undefined) continue;
      if (Number.isNaN(parsed_ms)) all_problems.push(`${where}.${field} must be an ISO 8601 time with a zone`);
      else if (parsed_ms > now_ms + CLOCK_SKEW_SECONDS * 1000) all_problems.push(`${where}.${field} is in the future`);
    }
    if (task.state === "done" && task.finished_at === undefined) all_problems.push(`${where} is done but has no finished_at`);
    if (task.state === "active" && task.started_at === undefined) all_problems.push(`${where} is active but has no started_at`);
    if ((task.state === "active" || task.state === "todo" || task.state === "blocked") && task.finished_at !== undefined) {
      all_problems.push(`${where} is ${task.state} but has a finished_at`);
    }
    if (!Number.isNaN(started_ms) && !Number.isNaN(finished_ms) && finished_ms < started_ms) all_problems.push(`${where} finished before it started`);
  }

  function validate(state, now_ms) {
    const all_problems = [];
    if (!isPlainObject(state)) return ["the state is not a JSON object"];
    if (state.schema !== SCHEMA) all_problems.push(`schema must be "${SCHEMA}"`);
    if (!isText(state.title, TEXT_LIMITS.title, true)) all_problems.push(`title must be text up to ${TEXT_LIMITS.title} characters`);
    if (!isText(state.goal, TEXT_LIMITS.goal, true)) all_problems.push(`goal must be text up to ${TEXT_LIMITS.goal} characters`);
    if (!isText(state.activity, TEXT_LIMITS.activity, true)) all_problems.push(`activity must be text up to ${TEXT_LIMITS.activity} characters`);
    if (!isText(state.updater, TEXT_LIMITS.updater, true)) all_problems.push(`updater must be text up to ${TEXT_LIMITS.updater} characters`);
    const updated_ms = parseTime(state.updated_at);
    if (Number.isNaN(updated_ms)) all_problems.push("updated_at must be an ISO 8601 time with a zone");
    else if (updated_ms > now_ms + CLOCK_SKEW_SECONDS * 1000) all_problems.push("updated_at is in the future, so freshness cannot be trusted");
    const heartbeat = state.heartbeat_seconds;
    if (!(Number.isInteger(heartbeat) && heartbeat >= MIN_HEARTBEAT_SECONDS && heartbeat <= MAX_HEARTBEAT_SECONDS)) {
      all_problems.push(`heartbeat_seconds must be a whole number from ${MIN_HEARTBEAT_SECONDS} to ${MAX_HEARTBEAT_SECONDS}`);
    }
    if (!Array.isArray(state.tasks) || state.tasks.length === 0 || state.tasks.length > MAX_TASKS) {
      all_problems.push(`tasks must be a list of 1 to ${MAX_TASKS} tasks`);
    } else {
      const all_seen_ids = new Set();
      state.tasks.forEach((task, index) => checkTask(task, index, now_ms, all_seen_ids, all_problems));
      if (state.current_task_id !== undefined) {
        const current = state.tasks.find(task => isPlainObject(task) && task.id === state.current_task_id);
        if (!current || current.state !== "active") all_problems.push("current_task_id must name an active task");
      }
    }
    if (state.links !== undefined) {
      const is_valid_links = Array.isArray(state.links) && state.links.length <= 10 && state.links.every(link =>
        isPlainObject(link) && isText(link.label, TEXT_LIMITS.label, true) && typeof link.url === "string" && /^https:\/\/[^\s"'<>]+$/.test(link.url));
      if (!is_valid_links) all_problems.push("links must be up to 10 {label, url} pairs with https urls");
    }
    return all_problems;
  }

  function median(all_numbers) {
    if (all_numbers.length === 0) return null;
    const all_sorted = [...all_numbers].sort((left, right) => left - right);
    const middle = Math.floor(all_sorted.length / 2);
    return all_sorted.length % 2 ? all_sorted[middle] : (all_sorted[middle - 1] + all_sorted[middle]) / 2;
  }

  function measuredDurations(all_tasks) {
    return all_tasks
      .filter(task => task.state === "done" && task.started_at !== undefined)
      .map(task => (parseTime(task.finished_at) - parseTime(task.started_at)) / 1000)
      .filter(seconds => seconds > 0);
  }

  function progressFraction(all_tasks, now_ms) {
    const all_estimates = all_tasks.map(task => task.estimate_seconds).filter(seconds => seconds !== undefined);
    const default_weight = all_estimates.length ? all_estimates.reduce((sum, seconds) => sum + seconds, 0) / all_estimates.length : 1;
    let total_weight = 0;
    let earned_weight = 0;
    for (const task of all_tasks) {
      const weight = task.estimate_seconds ?? default_weight;
      total_weight += weight;
      if (isFinished(task)) earned_weight += weight;
      else if (task.state === "active" && task.estimate_seconds !== undefined) {
        const elapsed_seconds = Math.max(0, (now_ms - parseTime(task.started_at)) / 1000);
        earned_weight += weight * Math.min(ACTIVE_CREDIT_CAP, elapsed_seconds / task.estimate_seconds);
      }
    }
    if (all_tasks.every(isFinished)) return 1;
    return Math.min(1, Math.max(0, earned_weight / total_weight));
  }

  function taskView(task, now_ms, measured_seconds) {
    const basis_seconds = task.estimate_seconds ?? measured_seconds;
    const eta_basis = task.estimate_seconds !== undefined ? "estimate" : measured_seconds !== null ? "measured" : "none";
    const started_ms = parseTime(task.started_at);
    const finished_ms = parseTime(task.finished_at);
    const elapsed_seconds = task.state === "active" ? Math.max(0, (now_ms - started_ms) / 1000) : null;
    const duration_seconds = !Number.isNaN(started_ms) && !Number.isNaN(finished_ms) ? (finished_ms - started_ms) / 1000 : null;
    let remaining_seconds = null;
    let overrun_seconds = 0;
    if (isFinished(task)) remaining_seconds = 0;
    else if (basis_seconds !== null) {
      if (task.state === "active") {
        remaining_seconds = Math.max(0, basis_seconds - elapsed_seconds);
        overrun_seconds = Math.max(0, elapsed_seconds - basis_seconds);
      } else remaining_seconds = basis_seconds;
    }
    return {
      id: task.id, title: task.title, state: task.state, note: task.note ?? "",
      remaining_seconds, eta_basis, overrun_seconds, elapsed_seconds, duration_seconds,
    };
  }

  function emptyView(status, all_problems) {
    return {
      status, animate: false, problems: all_problems, title: "", goal: "", activity: "", updater: "", links: [],
      updated_ms: null, age_seconds: null, heartbeat_seconds: null, stale_at_ms: null,
      progress_fraction: null, progress_percent: null, counts: null, tasks: [], current: null,
      eta: { seconds: null, is_lower_bound: false, finish_ms: null, measured_count: 0 },
    };
  }

  function view(state, now_ms) {
    if (state === null || state === undefined) return emptyView("empty", []);
    const all_problems = validate(state, now_ms);
    if (all_problems.length) return emptyView("invalid", all_problems);
    const updated_ms = parseTime(state.updated_at);
    const age_seconds = Math.max(0, (now_ms - updated_ms) / 1000);
    const all_durations = measuredDurations(state.tasks);
    const measured_seconds = median(all_durations);
    const known_until_ms = Math.min(now_ms, updated_ms + state.heartbeat_seconds * 1000);
    const all_task_views = state.tasks.map(task => taskView(task, known_until_ms, measured_seconds));
    const counts = Object.fromEntries(ALL_STATES.map(name => [name, state.tasks.filter(task => task.state === name).length]));
    counts.total = state.tasks.length;
    const is_finished = state.tasks.every(isFinished);
    const is_stale = !is_finished && age_seconds > state.heartbeat_seconds;
    const status = is_finished ? "finished" : is_stale ? "stale" : counts.active ? "working" : counts.blocked ? "blocked" : "idle";
    const current = all_task_views.find(task => task.id === state.current_task_id) ?? all_task_views.find(task => task.state === "active") ?? null;
    const all_open = all_task_views.filter(task => !FINISHED_STATES.includes(task.state));
    const all_known = all_open.filter(task => task.remaining_seconds !== null);
    let eta = { seconds: null, is_lower_bound: false, finish_ms: null, measured_count: all_durations.length };
    if (is_finished) eta = { ...eta, seconds: 0, finish_ms: Math.max(...state.tasks.map(task => parseTime(task.finished_at)).filter(Number.isFinite), -Infinity) };
    if (is_finished && !Number.isFinite(eta.finish_ms)) eta.finish_ms = updated_ms;
    else if (!is_stale && all_known.length) {
      const seconds = all_known.reduce((sum, task) => sum + task.remaining_seconds, 0);
      const is_lower_bound = all_known.length < all_open.length || all_open.some(task => task.overrun_seconds > 0) || counts.active === 0;
      eta = { ...eta, seconds, is_lower_bound, finish_ms: now_ms + seconds * 1000 };
    }
    const progress_fraction = progressFraction(state.tasks, known_until_ms);
    return {
      status, animate: status === "working", problems: [], title: state.title, goal: state.goal, activity: state.activity,
      updater: state.updater, links: state.links ?? [], updated_ms, age_seconds, heartbeat_seconds: state.heartbeat_seconds,
      stale_at_ms: is_finished ? null : updated_ms + state.heartbeat_seconds * 1000,
      progress_fraction, progress_percent: is_finished ? 100 : Math.min(99, Math.floor(progress_fraction * 100)), counts, tasks: all_task_views, current, eta,
    };
  }

  return { SCHEMA, ALL_STATES, FINISHED_STATES, CLOCK_SKEW_SECONDS, MIN_HEARTBEAT_SECONDS, MAX_HEARTBEAT_SECONDS, ACTIVE_CREDIT_CAP, parseTime, validate, view };
})();
