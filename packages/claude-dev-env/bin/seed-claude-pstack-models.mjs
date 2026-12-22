import { copyFileSync, lstatSync, constants as filesystemConstants } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

export const CLAUDE_PSTACK_SHEET_NAME = 'pstack-models.md';

const CLAUDE_PRESET_PATH = fileURLToPath(new URL('../pstack-claude-models.md', import.meta.url));

/**
 * Give a Claude home the packaged pstack model sheet when it holds none.
 *
 * @param {string} claudeHome The managed Claude root, which already exists.
 * @returns {string|null} The sheet path when this call wrote it, or null when a sheet was already there.
 */
export function seedClaudePstackModels(claudeHome) {
    const sheetPath = join(claudeHome, CLAUDE_PSTACK_SHEET_NAME);
    if (lstatSync(sheetPath, { throwIfNoEntry: false })) return null;
    copyFileSync(CLAUDE_PRESET_PATH, sheetPath, filesystemConstants.COPYFILE_EXCL);
    return sheetPath;
}
