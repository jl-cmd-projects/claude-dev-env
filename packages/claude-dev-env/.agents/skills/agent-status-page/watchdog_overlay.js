const AgentStatusWatchdogOverlay = (() => {
  const SCHEMA = "agent-status-watchdog/1";
  const QUIET_AFTER_SECONDS = 180;
  const OPEN_STATUSES = ["working", "idle", "blocked"];
  const WATCHED_STATUSES = [...OPEN_STATUSES, "stale"];
  const TIME_PATTERN = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,9})?(Z|[+-]\d{2}:\d{2})$/;
  const NONE = Object.freeze({ nudged_at_ms: null, flagged_at_ms: null, is_watchdog_quiet: false });

  const isPlainObject = candidate => candidate !== null && typeof candidate === "object" && !Array.isArray(candidate);
  const parseTime = text => (typeof text === "string" && TIME_PATTERN.test(text) ? Date.parse(text) : NaN);
  const isCount = candidate => Number.isInteger(candidate) && candidate >= 0;

  function readReport(report, now_ms) {
    if (!isPlainObject(report) || report.schema !== SCHEMA) return null;
    const checked_ms = parseTime(report.checked_at);
    if (Number.isNaN(checked_ms) || checked_ms > now_ms + QUIET_AFTER_SECONDS * 1000) return null;
    if (typeof report.watched_updated_at !== "string" || !isCount(report.nudges) || !isCount(report.alerts)) return null;
    const last_nudge_ms = parseTime(report.last_nudge_at);
    const last_alert_ms = parseTime(report.last_alert_at);
    if (report.nudges > 0 && Number.isNaN(last_nudge_ms)) return null;
    if (report.alerts > 0 && Number.isNaN(last_alert_ms)) return null;
    return { checked_ms, watched_updated_at: report.watched_updated_at, nudges: report.nudges, alerts: report.alerts, last_nudge_ms, last_alert_ms };
  }

  function overlay(status_view, state, report, now_ms) {
    if (!isPlainObject(status_view) || !WATCHED_STATUSES.includes(status_view.status) || !isPlainObject(state)) return NONE;
    const read = readReport(report, now_ms);
    if (!read) return NONE;
    const is_same_update = read.watched_updated_at === state.updated_at;
    return {
      nudged_at_ms: is_same_update && read.nudges > 0 && OPEN_STATUSES.includes(status_view.status) ? read.last_nudge_ms : null,
      flagged_at_ms: is_same_update && read.alerts > 0 && status_view.status === "stale" ? read.last_alert_ms : null,
      is_watchdog_quiet: now_ms - read.checked_ms > QUIET_AFTER_SECONDS * 1000,
    };
  }

  return { SCHEMA, QUIET_AFTER_SECONDS, OPEN_STATUSES, overlay };
})();
