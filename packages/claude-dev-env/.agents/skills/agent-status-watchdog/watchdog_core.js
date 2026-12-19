const AgentStatusWatchdog = (() => {
  const FINISHED_STATES = ["done", "skipped"];
  const ALL_STATES = ["todo", "active", "done", "blocked", "skipped"];
  const CLOCK_SKEW_SECONDS = 300;
  const TIME_PATTERN = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d{1,9})?)?(Z|[+-]\d{2}:\d{2})$/;
  const DEFAULTS = Object.freeze({
    nudge_ratio: 0.6,
    first_nudge_gap_seconds: 60,
    max_nudge_gap_seconds: 600,
    alert_repeat_seconds: 1800,
    poll_seconds: 60,
  });
  const CLEAR_INVALID = Object.freeze({ invalid_key: null, invalid_nudges: 0, invalid_last_nudge_ms: null });
  const EMPTY_MEMORY = Object.freeze({ seen_updated_at: null, nudges: 0, last_nudge_ms: null, alerts: 0, last_alert_ms: null, ...CLEAR_INVALID });

  const parseTime = text => (typeof text === "string" && TIME_PATTERN.test(text) ? Date.parse(text) : NaN);
  const isPlainObject = candidate => candidate !== null && typeof candidate === "object" && !Array.isArray(candidate);

  function settings(overrides) {
    const merged = { ...DEFAULTS, ...(overrides ?? {}) };
    if (!(merged.nudge_ratio > 0 && merged.nudge_ratio < 1)) throw new Error("nudge_ratio must be above 0 and below 1");
    for (const name of ["first_nudge_gap_seconds", "max_nudge_gap_seconds", "alert_repeat_seconds", "poll_seconds"]) {
      if (!(Number.isFinite(merged[name]) && merged[name] > 0)) throw new Error(`${name} must be a positive number`);
    }
    if (merged.max_nudge_gap_seconds < merged.first_nudge_gap_seconds) throw new Error("max_nudge_gap_seconds must be at least first_nudge_gap_seconds");
    return merged;
  }

  function readProblems(state, now_ms) {
    if (!isPlainObject(state)) return ["the status is not a JSON object"];
    const all_problems = [];
    const updated_ms = parseTime(state.updated_at);
    if (Number.isNaN(updated_ms)) all_problems.push("updated_at must be an ISO 8601 time with a zone");
    else if (updated_ms > now_ms + CLOCK_SKEW_SECONDS * 1000) all_problems.push("updated_at is in the future");
    const heartbeat = state.heartbeat_seconds;
    if (!(Number.isInteger(heartbeat) && heartbeat >= 30 && heartbeat <= 86400)) all_problems.push("heartbeat_seconds must be a whole number from 30 to 86400");
    const is_task_list = Array.isArray(state.tasks) && state.tasks.length > 0;
    if (!is_task_list || !state.tasks.every(task => isPlainObject(task) && ALL_STATES.includes(task.state))) {
      all_problems.push("tasks must be a non-empty list of tasks with a known state");
    }
    return all_problems;
  }

  function nudgeGapMs(nudges_so_far, config) {
    const doubled_seconds = config.first_nudge_gap_seconds * 2 ** Math.max(0, nudges_so_far - 1);
    return Math.min(config.max_nudge_gap_seconds, doubled_seconds) * 1000;
  }

  function loadMemory(memory) {
    return isPlainObject(memory) ? { ...EMPTY_MEMORY, ...memory } : { ...EMPTY_MEMORY };
  }

  function freshMemory(memory, updated_at) {
    const known = { ...loadMemory(memory), ...CLEAR_INVALID };
    return known.seen_updated_at === updated_at ? known : { ...EMPTY_MEMORY, seen_updated_at: updated_at };
  }

  function invalidMemory(memory, invalid_key) {
    const known = loadMemory(memory);
    return known.invalid_key === invalid_key ? known : { ...known, ...CLEAR_INVALID, invalid_key };
  }

  function nextNudgeMs(memory, nudge_at_ms, config) {
    if (memory.last_nudge_ms === null) return nudge_at_ms;
    return Math.max(nudge_at_ms, memory.last_nudge_ms + nudgeGapMs(memory.nudges, config));
  }

  function nextAlertMs(memory, red_at_ms, config) {
    if (memory.last_alert_ms === null) return red_at_ms;
    return Math.max(red_at_ms, memory.last_alert_ms + config.alert_repeat_seconds * 1000);
  }

  function checkResult(fields) {
    const { level, action, memory, next_check_ms } = fields;
    const age_seconds = fields.age_seconds ?? null;
    const nudge_at_ms = fields.nudge_at_ms ?? null;
    const red_at_ms = fields.red_at_ms ?? null;
    const problems = fields.problems ?? [];
    return { level, action, age_seconds, nudge_at_ms, red_at_ms, problems, memory, next_check_ms };
  }

  function decide(state, memory, now_ms, overrides) {
    const config = settings(overrides);
    const poll_ms = now_ms + config.poll_seconds * 1000;
    if (state === null || state === undefined) {
      return checkResult({ level: "empty", action: "none", memory: loadMemory(memory), next_check_ms: poll_ms });
    }
    const all_problems = readProblems(state, now_ms);
    if (all_problems.length) {
      const remembered = invalidMemory(memory, `invalid:${typeof state?.updated_at === "string" ? state.updated_at : ""}`);
      const due_ms = remembered.invalid_last_nudge_ms === null ? now_ms : remembered.invalid_last_nudge_ms + nudgeGapMs(remembered.invalid_nudges, config);
      const is_due = now_ms >= due_ms;
      const next_memory = is_due ? { ...remembered, invalid_nudges: remembered.invalid_nudges + 1, invalid_last_nudge_ms: now_ms } : remembered;
      const next_due_ms = is_due ? now_ms + nudgeGapMs(next_memory.invalid_nudges, config) : due_ms;
      return checkResult({ level: "invalid", problems: all_problems, action: is_due ? "nudge" : "none", memory: next_memory, next_check_ms: Math.min(poll_ms, next_due_ms) });
    }
    const updated_ms = parseTime(state.updated_at);
    const age_seconds = Math.max(0, (now_ms - updated_ms) / 1000);
    const remembered = freshMemory(memory, state.updated_at);
    if (state.tasks.every(task => FINISHED_STATES.includes(task.state))) {
      return checkResult({ level: "finished", action: "none", age_seconds, memory: remembered, next_check_ms: null });
    }
    const heartbeat_ms = state.heartbeat_seconds * 1000;
    const nudge_at_ms = updated_ms + Math.floor(heartbeat_ms * config.nudge_ratio) + 1;
    const red_at_ms = updated_ms + heartbeat_ms + 1;
    const located = { age_seconds, nudge_at_ms, red_at_ms };
    if (now_ms >= red_at_ms) {
      const due_ms = nextAlertMs(remembered, red_at_ms, config);
      const is_due = now_ms >= due_ms;
      const next_memory = is_due ? { ...remembered, alerts: remembered.alerts + 1, last_alert_ms: now_ms } : remembered;
      const next_due_ms = nextAlertMs(next_memory, red_at_ms, config);
      return checkResult({ ...located, level: "red", action: is_due ? "alert" : "none", memory: next_memory, next_check_ms: Math.min(poll_ms, next_due_ms) });
    }
    if (now_ms < nudge_at_ms) {
      return checkResult({ ...located, level: "fresh", action: "none", memory: remembered, next_check_ms: Math.min(poll_ms, nudge_at_ms) });
    }
    const due_ms = nextNudgeMs(remembered, nudge_at_ms, config);
    const is_due = now_ms >= due_ms;
    const next_memory = is_due ? { ...remembered, nudges: remembered.nudges + 1, last_nudge_ms: now_ms } : remembered;
    const next_due_ms = Math.min(nextNudgeMs(next_memory, nudge_at_ms, config), red_at_ms);
    return checkResult({ ...located, level: next_memory.nudges > 0 ? "nudged" : "aging", action: is_due ? "nudge" : "none", memory: next_memory, next_check_ms: Math.min(poll_ms, next_due_ms) });
  }

  function sleepSeconds(decision, now_ms, overrides) {
    const config = settings(overrides);
    if (decision.next_check_ms === null) return null;
    return Math.max(1, Math.min(config.poll_seconds, Math.ceil((decision.next_check_ms - now_ms) / 1000)));
  }

  return { DEFAULTS, EMPTY_MEMORY, settings, decide, sleepSeconds, nudgeGapMs, readProblems };
})();
