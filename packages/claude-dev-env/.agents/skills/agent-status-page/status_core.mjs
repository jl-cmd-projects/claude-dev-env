import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

export const STATUS_CORE_PATH = fileURLToPath(new URL('./status_core.js', import.meta.url));
export const STATUS_SCHEMA_PATH = fileURLToPath(new URL('./agent-status.schema.json', import.meta.url));

export function loadStatusCore(core_source = readFileSync(STATUS_CORE_PATH, 'utf8')) {
    return new Function(`${core_source}\nreturn AgentStatusCore;`)();
}
