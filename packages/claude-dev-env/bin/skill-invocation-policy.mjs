/**
 * Read whether a shipped skill keeps the model from loading it on its own.
 *
 * A skill whose SKILL.md frontmatter sets `disable-model-invocation: true` is
 * reachable only when a person names it. Claude Code, Cursor, and Grok honor
 * that field, so the installer places such a skill under the Claude skills
 * lookup folder alone. Codex and Antigravity scan the agents skills folder and
 * have no equivalent switch Antigravity reads, so the skill stays out of it.
 * The frontmatter field is the one place that choice is written.
 */

import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

const SKILL_MANIFEST_FILE_NAME = 'SKILL.md';
const FRONTMATTER_FENCE = '---';
const MODEL_INVOCATION_OFF_LINE = /^disable-model-invocation:\s*true\s*$/;

/**
 * @param {string} skillDirectory A skill folder that may hold SKILL.md.
 * @returns {boolean} True when SKILL.md frontmatter sets `disable-model-invocation: true`.
 */
export function isModelInvocationDisabled(skillDirectory) {
    const manifestPath = join(skillDirectory, SKILL_MANIFEST_FILE_NAME);
    if (!existsSync(manifestPath)) return false;
    const allLines = readFileSync(manifestPath, 'utf8').split(/\r?\n/);
    if (allLines[0]?.trim() !== FRONTMATTER_FENCE) return false;
    const closingFenceIndex = allLines.indexOf(FRONTMATTER_FENCE, 1);
    if (closingFenceIndex === -1) return false;
    return allLines
        .slice(1, closingFenceIndex)
        .some(eachLine => MODEL_INVOCATION_OFF_LINE.test(eachLine.trimEnd()));
}
