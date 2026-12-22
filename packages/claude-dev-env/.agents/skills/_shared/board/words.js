const BoardWords = (() => {
  const ENTITIES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const escapeHtml = text => String(text ?? "").replace(/[&<>"']/g, character => ENTITIES[character]);
  const count = (number, unit) => `${number} ${unit}${number === 1 ? "" : "s"}`;
  const duration = (seconds, has_seconds) => {
    const whole = Math.max(0, Math.round(seconds));
    const days = Math.floor(whole / 86400), hours = Math.floor((whole % 86400) / 3600), minutes = Math.floor((whole % 3600) / 60), rest = whole % 60;
    if (!has_seconds && whole < 60) return whole === 0 ? "0 seconds" : "under 1 minute";
    return [days ? count(days, "day") : "", hours ? count(hours, "hour") : "", !days && minutes ? count(minutes, "minute") : "", !days && has_seconds && (rest || whole === 0) ? count(rest, "second") : ""].filter(Boolean).join(" ");
  };
  const ago = seconds => (seconds < 60 ? "just now" : `${duration(seconds)} ago`);
  const clock = ms => {
    const moment = new Date(ms);
    return moment.toLocaleString([], moment.toDateString() === new Date().toDateString() ? { hour: "numeric", minute: "2-digit" } : { weekday: "long", month: "long", day: "numeric", hour: "numeric", minute: "2-digit" });
  };
  return { escapeHtml, count, duration, ago, clock };
})();
