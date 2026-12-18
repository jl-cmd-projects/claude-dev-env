import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

export const BOARD_CORE_PATH = fileURLToPath(new URL('./board_core.js', import.meta.url));
export const BOARD_SCHEMA_PATH = fileURLToPath(new URL('./work-board.schema.json', import.meta.url));

export function loadBoardCore(core_source = readFileSync(BOARD_CORE_PATH, 'utf8')) {
    return new Function(`${core_source}\nreturn WorkBoardCore;`)();
}
