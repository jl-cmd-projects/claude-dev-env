const AgentHubLocalSessions = (() => {
  const ASK_TOOLS = ["AskUserQuestion", "ExitPlanMode"];
  const TITLE_TYPES = ["custom-title", "ai-title", "summary"];
  const TITLE_KEYS = ["customTitle", "aiTitle", "title", "summary"];
  const SILENT_SECONDS = 600;
  const ARCHIVE_SECONDS = 43200;
  const TEXT_LIMIT = 160;

  const isObject = value => value !== null && typeof value === "object" && !Array.isArray(value);
  const clip = text => (typeof text === "string" ? text.replace(/\s+/g, " ").trim().slice(0, TEXT_LIMIT) : "");
  const blocksOf = message => (Array.isArray(message?.content) ? message.content.filter(isObject) : typeof message?.content === "string" ? [{ type: "text", text: message.content }] : []);
  const textOf = message => clip(blocksOf(message).filter(block => block.type === "text").map(block => block.text).join(" "));

  function titleOf(all_records) {
    for (let index = all_records.length - 1; index >= 0; index -= 1) {
      const record = all_records[index];
      if (!TITLE_TYPES.includes(record.type)) continue;
      const key = TITLE_KEYS.find(each => typeof record[each] === "string" && record[each].trim());
      if (key) return clip(record[key]);
    }
    const first_user = all_records.find(record => record.type === "user" && record.isSidechain !== true && /^[^<]/.test(textOf(record.message)));
    if (first_user) return textOf(first_user.message);
    const last_prompt = [...all_records].reverse().find(record => record.type === "last-prompt" && typeof record.lastPrompt === "string");
    return last_prompt ? clip(last_prompt.lastPrompt) : "";
  }

  function pendingAsk(all_turns) {
    const all_answered = new Set();
    for (const record of all_turns) {
      if (record.type === "user") for (const block of blocksOf(record.message)) if (block.type === "tool_result") all_answered.add(block.tool_use_id);
    }
    const last = all_turns[all_turns.length - 1];
    if (last?.type !== "assistant") return null;
    const ask = blocksOf(last.message).find(block => block.type === "tool_use" && ASK_TOOLS.includes(block.name) && !all_answered.has(block.id));
    if (!ask) return null;
    const question = Array.isArray(ask.input?.questions) ? ask.input.questions.find(isObject)?.question : null;
    return clip(question) || (ask.name === "ExitPlanMode" ? "A plan waits for your approval." : "A question waits for you.");
  }

  function fromTranscript(all_records, modified_ms, now_ms, machine = "", waiting = null) {
    const records = (Array.isArray(all_records) ? all_records : []).filter(isObject);
    const id = [...records].reverse().find(record => typeof record.sessionId === "string")?.sessionId;
    if (!id || !Number.isFinite(modified_ms)) return null;
    const all_turns = records.filter(record => (record.type === "user" || record.type === "assistant") && record.isSidechain !== true && isObject(record.message));
    if (!all_turns.length) return null;
    const last = all_turns[all_turns.length - 1];
    const silent_seconds = (now_ms - modified_ms) / 1000;
    const is_local_note = last.type === "user" && /^(\[Request interrupted|<)/.test(textOf(last.message)) && !blocksOf(last.message).some(block => block.type === "tool_result");
    const is_mid_turn = !is_local_note && (last.type === "user" || blocksOf(last.message).some(block => block.type === "tool_use"));
    const is_prompt_open = is_mid_turn && isObject(waiting) && Number.isFinite(waiting.at_ms) && waiting.at_ms >= modified_ms && silent_seconds < ARCHIVE_SECONDS;
    const question = pendingAsk(all_turns) ?? (is_prompt_open ? clip(waiting.message) || "A permission prompt waits for you." : null);
    const is_working = !question && is_mid_turn && silent_seconds < SILENT_SECONDS;
    const last_reply = [...all_turns].reverse().find(record => record.type === "assistant" && textOf(record.message));
    const where = [...records].reverse().find(record => typeof record.cwd === "string");
    return {
      id,
      title: titleOf(records) || id,
      session_status: is_working ? "SESSION_STATUS_RUNNING" : !question && silent_seconds > ARCHIVE_SECONDS ? "SESSION_STATUS_ARCHIVED" : "SESSION_STATUS_IDLE",
      status_bucket: question ? "SESSION_STATUS_BUCKET_BLOCKED" : is_working ? "SESSION_STATUS_BUCKET_WORKING" : "SESSION_STATUS_BUCKET_REVIEW_READY",
      updated_at: new Date(modified_ms).toISOString(),
      post_turn_summary: { needs_action: question ?? "", recent_action: last_reply ? textOf(last_reply.message) : "" },
      environment_kind: machine,
      cwd: where ? where.cwd : "",
    };
  }

  function parseLines(text) {
    const all_records = [];
    for (const line of String(text).split("\n")) {
      if (!line.trim()) continue;
      try { all_records.push(JSON.parse(line)); } catch { continue; }
    }
    return all_records;
  }

  return { SILENT_SECONDS, ARCHIVE_SECONDS, fromTranscript, parseLines };
})();
