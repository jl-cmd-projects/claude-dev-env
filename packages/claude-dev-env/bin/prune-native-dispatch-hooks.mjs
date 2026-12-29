const NATIVE_DISPATCH_COMMAND_PATTERN = /(?:^|[\\/])cde-hooks(?:\.exe)?["']?\s+(?:call\s+)?(?:claude|codex)\s+[A-Za-z]+(?:\s+--(?:config-dir|hooks-dir|state-dir|scope)\s+(?:"[^"]*"|'[^']*'|\S+))*\s*$/;

/**
 * True when a hook command hands a whole Claude or Codex event to the native dispatcher.
 *
 *     <home>/.claude/bin/cde-hooks.exe claude Stop               -> true
 *     <home>/.claude/bin/cde-hooks.exe codex SubagentStop        -> true
 *     "<home>/.claude/hooks/cde-hooks" claude PreToolUse         -> true
 *     python3 <home>/.claude/hooks/blocking/final_reply_gate.py  -> false
 *     /bin/sh -c '...' cde-managed-launcher /x/cde-hooks <digest> managed-hook read-image python3 ... -> false
 *     <home>/.claude/hooks/cde-hooks bridge antigravity ...      -> false
 *
 * @param {unknown} command The `command` field of one host hook entry.
 * @returns {boolean} True when this entry runs every hook of one event through the dispatcher.
 */
export function isNativeDispatchHookCommand(command) {
    return typeof command === 'string' && NATIVE_DISPATCH_COMMAND_PATTERN.test(command.trim());
}

/**
 * Strip every whole-event native dispatcher registration from one host hook
 * configuration, in place, and drop a group or an event left with no entries.
 *
 * The install registers each hook as its own command, in the Claude settings
 * and in the Codex hooks file alike. A whole-event dispatcher entry beside
 * those commands runs every hook of the event a second time, so each hold
 * reaches the session twice. A grouped entry and a flat entry are both read.
 *
 * With `onlyBesideOtherCommands`, an event whose every command is a dispatcher
 * entry is left as it is, so a host the install wrote no single hook commands
 * for keeps its one runner.
 *
 * @param {object} configuration A parsed host hook configuration.
 * @param {{onlyBesideOtherCommands?: boolean}} [options] When to leave an event alone.
 * @returns {number} How many registrations this call removed.
 */
export function removeNativeDispatchHooks(configuration, options = {}) {
    let removedCount = 0;
    for (const [event, entries] of Object.entries(configuration.hooks || {})) {
        if (!Array.isArray(entries)) continue;
        const allCommands = entries.flatMap(entry => (
            Array.isArray(entry?.hooks) ? entry.hooks.map(hook => hook?.command) : [entry?.command]
        ));
        if (options.onlyBesideOtherCommands && allCommands.every(isNativeDispatchHookCommand)) continue;
        const kept = entries.flatMap(entry => {
            if (!Array.isArray(entry?.hooks)) {
                if (!isNativeDispatchHookCommand(entry?.command)) return [entry];
                removedCount += 1;
                return [];
            }
            const hooks = entry.hooks.filter(hook => !isNativeDispatchHookCommand(hook?.command));
            removedCount += entry.hooks.length - hooks.length;
            return hooks.length ? [{ ...entry, hooks }] : [];
        });
        if (kept.length) configuration.hooks[event] = kept;
        else delete configuration.hooks[event];
    }
    return removedCount;
}
