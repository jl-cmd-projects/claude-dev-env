const AgentHubCore = (() => {
  const ALL_BUCKETS = ["needs_you", "failed", "stale", "unchecked", "working", "idle", "done"];
  const BUCKET_LABELS = {
    needs_you: "Needs you", failed: "Failed", stale: "No recent update", unchecked: "Not checked",
    working: "Working", idle: "Stopped", done: "Done",
  };
  const ALL_SORTS = ["attention", "time_left", "recent", "title"];
  const SESSION_BUCKETS = {
    SESSION_STATUS_BUCKET_BLOCKED: "needs_you",
    SESSION_STATUS_BUCKET_FAILED: "failed",
    SESSION_STATUS_BUCKET_REVIEW_READY: "idle",
    SESSION_STATUS_BUCKET_WORKING: "working",
    SESSION_STATUS_BUCKET_COMPLETED: "done",
  };
  const STATUS_BUCKETS = {
    blocked: "needs_you", invalid: "failed", stale: "stale", unchecked: "unchecked",
    working: "working", idle: "idle", finished: "done", empty: "idle",
  };
  const SESSION_URL = "https://claude.ai/code/";
  const SESSION_ID_PATTERN = /^session_[A-Za-z0-9]{8,64}$/;
  const FINISHED_ARCHIVE_SECONDS = 86400;

  const parseTime = text => {
    const ms = Date.parse(text ?? "");
    return Number.isFinite(ms) ? ms : null;
  };

  const machineOf = session => {
    const tag = (session.tags ?? []).find(each => each.startsWith("machine-id:"));
    if (tag) return `PC ${tag.slice(11, 15)}`;
    return session.environment_kind === "anthropic_cloud" ? "Cloud" : session.environment_kind ?? "";
  };

  const blockedNote = status_view => {
    const blocked = status_view.tasks.find(task => task.state === "blocked");
    return blocked ? blocked.note || blocked.title : "";
  };

  function sessionBucket(session) {
    if (session.session_status === "SESSION_STATUS_ARCHIVED") return "done";
    if (session.session_status !== "SESSION_STATUS_RUNNING" && session.post_turn_summary?.needs_action) return "needs_you";
    return SESSION_BUCKETS[session.status_bucket] ?? (session.session_status === "SESSION_STATUS_IDLE" ? "idle" : "working");
  }

  function row(id, session, status_view, now_ms) {
    const has_status = status_view !== null && status_view.status !== "empty";
    const session_bucket = session ? sessionBucket(session) : null;
    const is_waiting_on_person = has_status && ["blocked", "stale"].includes(status_view.status) && status_view.tasks.some(task => task.state === "blocked") && !status_view.tasks.some(task => task.state === "active");
    const status_bucket = is_waiting_on_person ? "needs_you" : has_status ? STATUS_BUCKETS[status_view.status] : null;
    const is_session_decisive = !status_bucket || ["needs_you", "failed"].includes(session_bucket) || (session?.session_status === "SESSION_STATUS_ARCHIVED" && ["done", "idle"].includes(status_bucket));
    const bucket = (is_session_decisive ? session_bucket : status_bucket) ?? status_bucket ?? "idle";
    const needs_action = (session_bucket === "needs_you" ? session.post_turn_summary?.needs_action : null) ?? (is_waiting_on_person || status_view?.status === "blocked" ? blockedNote(status_view) : "");
    const session_updated_ms = parseTime(session?.updated_at);
    const updated_ms = Math.max(session_updated_ms ?? -Infinity, has_status ? status_view.updated_ms ?? -Infinity : -Infinity);
    const eta = has_status ? status_view.eta : null;
    return {
      id,
      title: (has_status && status_view.title) || session?.title || id,
      bucket,
      needs_action,
      activity: (has_status && status_view.activity) || session?.task_summary || session?.post_turn_summary?.recent_action || "",
      current_task: has_status && status_view.current ? status_view.current.title : "",
      progress_percent: has_status ? status_view.progress_percent : null,
      eta_seconds: eta && bucket !== "done" ? eta.seconds : null,
      eta_is_lower_bound: eta ? eta.is_lower_bound : false,
      finish_ms: eta && bucket !== "done" ? eta.finish_ms : null,
      counts: has_status ? status_view.counts : null,
      problems: has_status ? status_view.problems : [],
      updated_ms: Number.isFinite(updated_ms) ? updated_ms : null,
      status_updated_ms: has_status ? status_view.updated_ms ?? null : null,
      created_ms: parseTime(session?.created_at),
      machine: session ? machineOf(session) : "Status file",
      is_unread: Boolean(session?.unread),
      is_archived: session ? session.session_status === "SESSION_STATUS_ARCHIVED" && bucket === "done" : bucket === "done" && now_ms - (updated_ms ?? now_ms) > FINISHED_ARCHIVE_SECONDS * 1000,
      parent_id: session?.parent_session_id ?? null,
      url: SESSION_ID_PATTERN.test(id) ? SESSION_URL + id : null,
      links: has_status ? status_view.links : [],
      has_status,
      has_session: Boolean(session),
    };
  }

  function rows(all_sessions, statuses_by_id, now_ms, core) {
    const all_ids = new Set([...all_sessions.map(session => session.id), ...Object.keys(statuses_by_id)]);
    const sessions_by_id = new Map(all_sessions.map(session => [session.id, session]));
    return [...all_ids].map(id => {
      const state = statuses_by_id[id];
      return row(id, sessions_by_id.get(id) ?? null, state === undefined ? null : core.view(state, now_ms), now_ms);
    });
  }

  const byRecent = (a, b) => (b.updated_ms ?? 0) - (a.updated_ms ?? 0);
  const etaKey = item => item.eta_seconds ?? Infinity;
  const COMPARE = {
    attention: (a, b) => ALL_BUCKETS.indexOf(a.bucket) - ALL_BUCKETS.indexOf(b.bucket) || byRecent(a, b),
    time_left: (a, b) => etaKey(a) - etaKey(b) || ALL_BUCKETS.indexOf(a.bucket) - ALL_BUCKETS.indexOf(b.bucket) || byRecent(a, b),
    recent: byRecent,
    title: (a, b) => a.title.localeCompare(b.title),
  };

  function arrange(all_rows, { sort = "attention", buckets = null, query = "", show_archived = false } = {}) {
    const needle = query.trim().toLowerCase();
    return all_rows
      .filter(item => show_archived || !item.is_archived)
      .filter(item => !buckets || buckets.includes(item.bucket))
      .filter(item => !needle || `${item.title} ${item.activity} ${item.needs_action} ${item.machine}`.toLowerCase().includes(needle))
      .sort(COMPARE[sort] ?? COMPARE.attention);
  }

  function tally(all_rows, { show_archived = false } = {}) {
    const all_shown = all_rows.filter(item => show_archived || !item.is_archived);
    return Object.fromEntries(ALL_BUCKETS.map(bucket => [bucket, all_shown.filter(item => item.bucket === bucket).length]));
  }

  return { SESSION_ID_PATTERN, ALL_BUCKETS, BUCKET_LABELS, ALL_SORTS, sessionBucket, row, rows, arrange, tally };
})();
