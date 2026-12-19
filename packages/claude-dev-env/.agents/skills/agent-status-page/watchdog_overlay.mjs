import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

export const WATCHDOG_OVERLAY_PATH = fileURLToPath(new URL('./watchdog_overlay.js', import.meta.url));

export function loadWatchdogOverlay(overlay_source = readFileSync(WATCHDOG_OVERLAY_PATH, 'utf8')) {
    return new Function(`${overlay_source}\nreturn AgentStatusWatchdogOverlay;`)();
}
