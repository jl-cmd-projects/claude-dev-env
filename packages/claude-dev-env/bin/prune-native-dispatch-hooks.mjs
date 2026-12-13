const NATIVE_DISPATCH_COMMAND_PATTERN = /(?:^|[\\/])cde-hooks(?:\.exe)?["']?\s+claude\s+[A-Za-z]+\s*$/;

/**
 * True when a hook command hands a whole Claude event to the native dispatcher.
 *
 *     <home>/.claude/bin/cde-hooks.exe claude Stop               -> true
 *     "<home>/.claude/hooks/cde-hooks" claude PreToolUse         -> true
 *     python3 <home>/.claude/hooks/blocking/final_reply_gate.py  -> false
 *     /bin/sh -c '...' cde-managed-launcher /x/cde-hooks <digest> managed-hook read-image python3 ... -> false
 *
 * @param {unknown} command The `command` field of one host hook entry.
 * @returns {boolean} True when this entry runs every hook of one event through the dispatcher.
 */
export function isNativeDispatchHookCommand(command) {
    return typeof command === 'string' && NATIVE_DISPATCH_COMMAND_PATTERN.test(command.trim());
}

/**
 * Strip every whole-event native dispatcher registration from one Claude
 * settings object, in place, and drop a group or an event left with no entries.
 *
 * The install registers each hook as its own command. A whole-event dispatcher
 * entry beside those commands runs every hook of the event a second time, so
 * each hold reaches the session twice.
 *
 * @param {object} configuration A parsed Claude settings object.
 * @returns {number} How many registrations this call removed.
 */
export function removeNativeDispatchHooks(configuration) {
    let removedCount = 0;
    for (const [event, entries] of Object.entries(configuration.hooks || {})) {
        if (!Array.isArray(entries)) continue;
        const kept = entries.flatMap(entry => {
            if (!Array.isArray(entry?.hooks)) return [entry];
            const hooks = entry.hooks.filter(hook => !isNativeDispatchHookCommand(hook?.command));
            removedCount += entry.hooks.length - hooks.length;
            return hooks.length ? [{ ...entry, hooks }] : [];
        });
        if (kept.length) configuration.hooks[event] = kept;
        else delete configuration.hooks[event];
    }
    return removedCount;
}
