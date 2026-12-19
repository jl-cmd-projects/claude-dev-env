import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

export const WATCHDOG_CORE_PATH = fileURLToPath(new URL('./watchdog_core.js', import.meta.url));

export function loadWatchdogCore(core_source = readFileSync(WATCHDOG_CORE_PATH, 'utf8')) {
    return new Function(`${core_source}\nreturn AgentStatusWatchdog;`)();
}
