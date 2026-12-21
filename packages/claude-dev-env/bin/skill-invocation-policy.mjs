/**
 * Single policy and mirror-routing module for shipped skills across harnesses.
 *
 * A skill whose SKILL.md frontmatter sets `disable-model-invocation: true` is
 * reachable only when a person names it. Claude Code, Cursor, and Grok honor
 * that field under `~/.claude/skills`. Codex reads `~/.codex/skills` and hides
 * a skill from its prompt when `agents/openai.yaml` sets
 * `policy.allow_implicit_invocation: false`. Antigravity reads
 * `~/.agents/skills` and `~/.gemini/config/skills` with no prompt-hiding
 * switch, so named-only skills stay out of `~/.agents/skills`; only skills in
 * `ANTIGRAVITY_NAMED_SKILL_ALLOWLIST` link into `~/.gemini/config/skills`.
 */

import { existsSync, lstatSync, mkdirSync, readFileSync, readlinkSync, symlinkSync, unlinkSync } from 'node:fs';
import { basename, dirname, join, resolve } from 'node:path';
import {
    directoryPointerTypeForPlatform,
    isDirectoryPointerTo,
} from './publish-directory-pointer.mjs';
import { isPathWithinManagedRoot, normalizePathForComparison } from './resolve-install-root.mjs';

const SKILL_MANIFEST_FILE_NAME = 'SKILL.md';
const FRONTMATTER_FENCE = '---';
const MODEL_INVOCATION_OFF_LINE = /^disable-model-invocation:\s*true\s*$/;

export const CODEX_POLICY_RELATIVE_PATH = join('agents', 'openai.yaml');
export const CODEX_IMPLICIT_INVOCATION_OFF = 'policy:\n  allow_implicit_invocation: false\n';

export const ANTIGRAVITY_NAMED_SKILL_ALLOWLIST = Object.freeze(new Set([
    'target-sweep',
    'e-code-review',
    'e-simplify',
]));

/**
 * @param {string} skillDirectory A skill folder that may hold SKILL.md.
 * @returns {boolean} Whether SKILL.md frontmatter turns model invocation off.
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

/**
 * @param {string} skillDirectory A skill folder that may hold agents/openai.yaml.
 * @returns {boolean} Whether agents/openai.yaml disables implicit invocation in Codex.
 */
export function hasCodexImplicitInvocationDisabled(skillDirectory) {
    const policyPath = join(skillDirectory, CODEX_POLICY_RELATIVE_PATH);
    try {
        const normalized = readFileSync(policyPath, 'utf8').replace(/\r\n?/g, '\n');
        return normalized === CODEX_IMPLICIT_INVOCATION_OFF;
    } catch {
        return false;
    }
}

/**
 * Resolve every install destination for one shipped skill across harnesses.
 *
 * @param {string} skillSourceDirectory Source folder of the skill.
 * @param {string} skillName Directory name of the skill.
 * @param {{
 *   skillsInstallDirectory: string,
 *   skillsLookupDirectory: string,
 *   codexSkillsInstallDirectory?: string | null,
 *   antigravitySkillsInstallDirectory?: string | null,
 * }} roots Install roots returned by resolveInstallRoots.
 * @returns {{
 *   visibility: 'model-invocable' | 'named-only',
 *   copyDestination: string,
 *   codexLinkPath: string | null,
 *   antigravityLinkPath: string | null,
 *   withdrawFromAgentsHome: boolean,
 * }}
 */
export function resolveSkillMirrorTargets(skillSourceDirectory, skillName, roots) {
    if (!isModelInvocationDisabled(skillSourceDirectory)) {
        return {
            visibility: 'model-invocable',
            copyDestination: join(roots.skillsInstallDirectory, skillName),
            codexLinkPath: null,
            antigravityLinkPath: null,
            withdrawFromAgentsHome: false,
        };
    }
    const codexAllowsExplicitOnly = hasCodexImplicitInvocationDisabled(skillSourceDirectory);
    const antigravityAllowed = ANTIGRAVITY_NAMED_SKILL_ALLOWLIST.has(skillName);
    return {
        visibility: 'named-only',
        copyDestination: join(roots.skillsLookupDirectory, skillName),
        codexLinkPath: codexAllowsExplicitOnly && roots.codexSkillsInstallDirectory
            ? join(roots.codexSkillsInstallDirectory, skillName)
            : null,
        antigravityLinkPath: antigravityAllowed && roots.antigravitySkillsInstallDirectory
            ? join(roots.antigravitySkillsInstallDirectory, skillName)
            : null,
        withdrawFromAgentsHome: true,
    };
}

/**
 * Ensure a named-only skill link exists in a harness skills directory without clobbering user entries.
 *
 * @param {string} skillLookupPath The skill folder under ~/.claude/skills.
 * @param {string} harnessLinkPath The target link path under ~/.codex/skills or ~/.gemini/config/skills.
 * @param {string} skillsLookupDirectory The owning ~/.claude/skills directory.
 * @returns {{ action: 'created' | 'already-pointing' | 'repointed' | 'skipped-user-entry', linkPath: string }}
 */
export function ensureHarnessNamedSkillLink(skillLookupPath, harnessLinkPath, skillsLookupDirectory) {
    const resolvedTarget = resolve(skillLookupPath);
    const resolvedLink = resolve(harnessLinkPath);
    const existing = lstatSync(resolvedLink, { throwIfNoEntry: false });
    if (existing) {
        if (!existing.isSymbolicLink()) {
            return { action: 'skipped-user-entry', linkPath: resolvedLink };
        }
        if (isDirectoryPointerTo(resolvedLink, resolvedTarget)) {
            return { action: 'already-pointing', linkPath: resolvedLink };
        }
        if (!isOwnedHarnessSkillLink(resolvedLink, skillsLookupDirectory)) {
            return { action: 'skipped-user-entry', linkPath: resolvedLink };
        }
        unlinkSync(resolvedLink);
        symlinkSync(resolvedTarget, resolvedLink, directoryPointerTypeForPlatform());
        return { action: 'repointed', linkPath: resolvedLink };
    }
    mkdirSync(dirname(resolvedLink), { recursive: true });
    symlinkSync(resolvedTarget, resolvedLink, directoryPointerTypeForPlatform());
    return { action: 'created', linkPath: resolvedLink };
}

/**
 * Check whether harnessLinkPath is a symlink pointing to the same-named skill inside skillsLookupDirectory.
 *
 * @param {string} harnessLinkPath Candidate path under ~/.codex/skills or ~/.gemini/config/skills.
 * @param {string} skillsLookupDirectory The owning ~/.claude/skills directory.
 * @returns {boolean}
 */
export function isOwnedHarnessSkillLink(harnessLinkPath, skillsLookupDirectory) {
    const entry = lstatSync(harnessLinkPath, { throwIfNoEntry: false });
    if (!entry?.isSymbolicLink()) return false;
    const resolvedLookupRoot = resolve(skillsLookupDirectory);
    const expectedTarget = join(resolvedLookupRoot, basename(harnessLinkPath));
    if (isDirectoryPointerTo(harnessLinkPath, expectedTarget)) return true;
    const rawTarget = readlinkSync(harnessLinkPath);
    const normalizedTarget = resolve(dirname(harnessLinkPath), rawTarget);
    return isPathWithinManagedRoot(normalizedTarget, resolvedLookupRoot)
        && normalizePathForComparison(normalizedTarget) === normalizePathForComparison(expectedTarget);
}

/**
 * Remove a managed named-only skill link from a harness skills directory when present.
 *
 * @param {string} harnessLinkPath Candidate path under ~/.codex/skills or ~/.gemini/config/skills.
 * @param {string} skillsLookupDirectory The owning ~/.claude/skills directory.
 * @returns {boolean} Whether an owned link was removed.
 */
export function removeOwnedHarnessSkillLink(harnessLinkPath, skillsLookupDirectory) {
    if (!isOwnedHarnessSkillLink(harnessLinkPath, skillsLookupDirectory)) return false;
    unlinkSync(harnessLinkPath);
    return true;
}
