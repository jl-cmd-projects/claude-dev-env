/**
 * Single policy and mirror-routing module for shipped skills across harnesses.
 *
 * A skill whose SKILL.md frontmatter sets `disable-model-invocation: true` is
 * reachable only when a person names it. Claude Code, Cursor, and Grok honor
 * that field under `~/.claude/skills`. Codex reads `~/.codex/skills` and hides
 * a skill from its prompt when `agents/openai.yaml` sets
 * `policy.allow_implicit_invocation: false`. Antigravity Desktop `hub-2.42.0`
 * omits skills with `disable-model-invocation: true` from `<skills>` and reads
 * `~/.gemini/config/skills.json` without symlinks or junctions, so named-only
 * skills stay out of `~/.agents/skills` for Codex and other scanners while
 * skills in `ANTIGRAVITY_NAMED_SKILL_ALLOWLIST` are listed in `skills.json`.
 */

import { existsSync, lstatSync, mkdirSync, readFileSync, readlinkSync, symlinkSync, unlinkSync } from 'node:fs';
import { basename, dirname, join, resolve } from 'node:path';
import { ANTIGRAVITY_SKILLS_MANIFEST_FILE_NAME } from './install-constants.mjs';
import { writeFileAtomically } from './write-file-atomically.mjs';
import {
    directoryPointerTypeForPlatform,
    isDirectoryPointerTo,
} from './publish-directory-pointer.mjs';
import { isPathWithinManagedRoot, normalizePathForComparison } from './resolve-install-root.mjs';

const SKILL_MANIFEST_FILE_NAME = 'SKILL.md';
const FRONTMATTER_FENCE = '---';
const MODEL_INVOCATION_OFF_LINE = /^disable-model-invocation:\s*true\s*$/;
const WINDOWS_UNC_PREFIX = '\\\\?\\UNC\\';
const WINDOWS_EXTENDED_PREFIX = '\\\\?\\';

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

function stripWindowsExtendedPrefix(pathText) {
    if (pathText.startsWith(WINDOWS_UNC_PREFIX)) {
        return `\\\\${pathText.slice(WINDOWS_UNC_PREFIX.length)}`;
    }
    if (pathText.startsWith(WINDOWS_EXTENDED_PREFIX)) {
        return pathText.slice(WINDOWS_EXTENDED_PREFIX.length);
    }
    return pathText;
}

function isDistinctFromClaudeAndAgents(candidateDirectory, roots) {
    if (!candidateDirectory) return false;
    const candidateKey = normalizePathForComparison(candidateDirectory);
    if (roots.skillsInstallDirectory && candidateKey === normalizePathForComparison(roots.skillsInstallDirectory)) {
        return false;
    }
    if (roots.skillsLookupDirectory && candidateKey === normalizePathForComparison(roots.skillsLookupDirectory)) {
        return false;
    }
    return true;
}

/**
 * Return the harness skill directories eligible for named-only links in this install run.
 *
 * @param {{
 *   source?: string,
 *   skillsInstallDirectory?: string,
 *   skillsLookupDirectory?: string,
 *   codexSkillsInstallDirectory?: string | null,
 *   antigravitySkillsInstallDirectory?: string | null,
 * }} roots Install roots returned by resolveInstallRoot.
 * @param {NodeJS.ProcessEnv | Record<string, string | undefined>} [environment]
 * @returns {{ codexSkillsInstallDirectory: string | null, antigravitySkillsInstallDirectory: string | null }}
 */
export function activeHarnessNamedSkillDirectories(roots, environment = process.env) {
    const isDefaultHome = !roots.source || roots.source === 'default-home';
    const hasExplicitCodexHome = Boolean(environment?.CODEX_HOME?.trim());
    const defaultCodexSkills = roots.homeDirectory
        ? join(roots.homeDirectory, '.codex', 'skills')
        : null;
    const isDefaultCodexTarget = Boolean(
        defaultCodexSkills
        && roots.codexSkillsInstallDirectory
        && normalizePathForComparison(roots.codexSkillsInstallDirectory) === normalizePathForComparison(defaultCodexSkills),
    );
    const codexCandidate = (isDefaultHome || (hasExplicitCodexHome && !isDefaultCodexTarget))
        ? (roots.codexSkillsInstallDirectory ?? null)
        : null;
    const antigravityCandidate = isDefaultHome
        ? (roots.antigravitySkillsInstallDirectory ?? null)
        : null;
    const resolvedCodex = isDistinctFromClaudeAndAgents(codexCandidate, roots)
        ? codexCandidate
        : null;
    const resolvedAntigravity = isDistinctFromClaudeAndAgents(antigravityCandidate, roots)
        ? antigravityCandidate
        : null;
    if (
        resolvedCodex
        && resolvedAntigravity
        && normalizePathForComparison(resolvedCodex) === normalizePathForComparison(resolvedAntigravity)
    ) {
        return { codexSkillsInstallDirectory: null, antigravitySkillsInstallDirectory: null };
    }
    return {
        codexSkillsInstallDirectory: resolvedCodex,
        antigravitySkillsInstallDirectory: resolvedAntigravity,
    };
}

/**
 * Resolve every install destination for one shipped skill across harnesses.
 *
 * @param {string} skillSourceDirectory Source folder of the skill.
 * @param {string} skillName Directory name of the skill.
 * @param {{
 *   source?: string,
 *   skillsInstallDirectory: string,
 *   skillsLookupDirectory: string,
 *   codexSkillsInstallDirectory?: string | null,
 *   antigravitySkillsInstallDirectory?: string | null,
 * }} roots Install roots returned by resolveInstallRoot.
 * @param {NodeJS.ProcessEnv | Record<string, string | undefined>} [environment]
 * @returns {{
 *   visibility: 'model-invocable' | 'named-only',
 *   copyDestination: string,
 *   codexLinkPath: string | null,
 *   includeInAntigravityManifest: boolean,
 *   withdrawFromAgentsHome: boolean,
 * }}
 */
export function resolveSkillMirrorTargets(skillSourceDirectory, skillName, roots, environment = process.env) {
    if (!isModelInvocationDisabled(skillSourceDirectory)) {
        return {
            visibility: 'model-invocable',
            copyDestination: join(roots.skillsInstallDirectory, skillName),
            codexLinkPath: null,
            includeInAntigravityManifest: false,
            withdrawFromAgentsHome: false,
        };
    }
    const activeDirectories = activeHarnessNamedSkillDirectories(roots, environment);
    const codexAllowsExplicitOnly = hasCodexImplicitInvocationDisabled(skillSourceDirectory);
    const antigravityAllowed = ANTIGRAVITY_NAMED_SKILL_ALLOWLIST.has(skillName);
    return {
        visibility: 'named-only',
        copyDestination: join(roots.skillsLookupDirectory, skillName),
        codexLinkPath: codexAllowsExplicitOnly && activeDirectories.codexSkillsInstallDirectory
            ? join(activeDirectories.codexSkillsInstallDirectory, skillName)
            : null,
        includeInAntigravityManifest: antigravityAllowed && Boolean(activeDirectories.antigravitySkillsInstallDirectory),
        withdrawFromAgentsHome: true,
    };
}

/**
 * Ensure a named-only skill link exists in a harness skills directory without clobbering user entries.
 *
 * @param {string} skillLookupPath The skill folder under ~/.claude/skills.
 * @param {string} harnessLinkPath The target link path under ~/.codex/skills.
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
 * @param {string} harnessLinkPath Candidate path under ~/.codex/skills or a legacy link under ~/.gemini/config/skills.
 * @param {string} skillsLookupDirectory The owning ~/.claude/skills directory.
 * @returns {boolean}
 */
export function isOwnedHarnessSkillLink(harnessLinkPath, skillsLookupDirectory) {
    const entry = lstatSync(harnessLinkPath, { throwIfNoEntry: false });
    if (!entry?.isSymbolicLink()) return false;
    const resolvedLookupRoot = resolve(skillsLookupDirectory);
    const expectedTarget = join(resolvedLookupRoot, basename(harnessLinkPath));
    if (isDirectoryPointerTo(harnessLinkPath, expectedTarget)) return true;
    const rawTarget = stripWindowsExtendedPrefix(readlinkSync(harnessLinkPath));
    const normalizedTarget = resolve(dirname(harnessLinkPath), rawTarget);
    return isPathWithinManagedRoot(normalizedTarget, resolvedLookupRoot)
        && normalizePathForComparison(normalizedTarget) === normalizePathForComparison(expectedTarget);
}

/**
 * Remove a managed named-only skill link from a harness skills directory when present.
 *
 * @param {string} harnessLinkPath Candidate path under ~/.codex/skills or a legacy link under ~/.gemini/config/skills.
 * @param {string} skillsLookupDirectory The owning ~/.claude/skills directory.
 * @returns {boolean} Whether an owned link was removed.
 */
export function removeOwnedHarnessSkillLink(harnessLinkPath, skillsLookupDirectory) {
    if (!isOwnedHarnessSkillLink(harnessLinkPath, skillsLookupDirectory)) return false;
    unlinkSync(harnessLinkPath);
    return true;
}

function readSkillsManifestObject(manifestPath) {
    const entry = lstatSync(manifestPath, { throwIfNoEntry: false });
    if (!entry) return {};
    if (!entry.isFile()) return null;
    try {
        const parsed = JSON.parse(readFileSync(manifestPath, 'utf8').replace(/^\uFEFF/, ''));
        if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return null;
        if ('entries' in parsed && !Array.isArray(parsed.entries)) return null;
        return parsed;
    } catch {
        return null;
    }
}

function manifestPathMatches(entryPath, targetKey) {
    if (typeof entryPath !== 'string' || !entryPath.trim()) return false;
    return normalizePathForComparison(stripWindowsExtendedPrefix(entryPath)) === targetKey;
}

/**
 * Check whether Antigravity skills.json is absent or holds a readable manifest object.
 *
 * @param {string} antigravityConfigDirectory Target Antigravity config directory.
 * @returns {boolean} Whether stale owned links may be safely removed.
 */
export function hasValidAntigravitySkillsManifest(antigravityConfigDirectory) {
    const manifestPath = join(antigravityConfigDirectory, ANTIGRAVITY_SKILLS_MANIFEST_FILE_NAME);
    return readSkillsManifestObject(manifestPath) !== null;
}

/**
 * Merge the allowlisted named-only skills entry into Antigravity skills.json.
 *
 * @param {{
 *   antigravityConfigDirectory: string,
 *   skillsLookupDirectory: string,
 *   includeOnlySkillNames: Iterable<string>,
 * }} options Target config directory, Claude skills folder, and allowed names.
 * @returns {string | null} The manifest path when changed, or null otherwise.
 */
export function writeAntigravitySkillsManifest({
    antigravityConfigDirectory,
    skillsLookupDirectory,
    includeOnlySkillNames,
}) {
    const sortedNames = [...new Set(includeOnlySkillNames)].sort();
    if (sortedNames.length === 0) {
        return removeAntigravitySkillsManifestEntry({
            antigravityConfigDirectory,
            skillsLookupDirectory,
        });
    }
    const manifestPath = join(antigravityConfigDirectory, ANTIGRAVITY_SKILLS_MANIFEST_FILE_NAME);
    const current = readSkillsManifestObject(manifestPath);
    if (current === null) return null;
    const existingEntries = Array.isArray(current.entries) ? current.entries : [];
    const targetKey = normalizePathForComparison(stripWindowsExtendedPrefix(skillsLookupDirectory));
    const retainedEntries = existingEntries.filter(
        eachEntry => !manifestPathMatches(eachEntry?.path, targetKey),
    );
    const updatedEntries = [
        ...retainedEntries,
        {
            path: stripWindowsExtendedPrefix(resolve(skillsLookupDirectory)).replaceAll('\\', '/'),
            include_only: sortedNames,
        },
    ];
    const updated = { ...current, entries: updatedEntries };
    const updatedText = `${JSON.stringify(updated, null, 2)}\n`;
    const currentText = existsSync(manifestPath) ? readFileSync(manifestPath, 'utf8') : null;
    if (currentText === updatedText) return null;
    mkdirSync(antigravityConfigDirectory, { recursive: true });
    writeFileAtomically(manifestPath, updatedText);
    return manifestPath;
}

/**
 * Remove the managed Claude skills entry from Antigravity skills.json when present.
 *
 * @param {{
 *   antigravityConfigDirectory: string,
 *   skillsLookupDirectory: string,
 * }} options Target config directory and Claude skills folder.
 * @returns {string | null} The manifest path when changed, or null otherwise.
 */
export function removeAntigravitySkillsManifestEntry({
    antigravityConfigDirectory,
    skillsLookupDirectory,
}) {
    const manifestPath = join(antigravityConfigDirectory, ANTIGRAVITY_SKILLS_MANIFEST_FILE_NAME);
    if (!existsSync(manifestPath)) return null;
    const current = readSkillsManifestObject(manifestPath);
    if (current === null) return null;
    const existingEntries = Array.isArray(current.entries) ? current.entries : [];
    const targetKey = normalizePathForComparison(stripWindowsExtendedPrefix(skillsLookupDirectory));
    const retainedEntries = existingEntries.filter(
        eachEntry => !manifestPathMatches(eachEntry?.path, targetKey),
    );
    if (retainedEntries.length === existingEntries.length) return null;
    const hasOtherTopLevelKeys = Object.keys(current).some(eachKey => eachKey !== 'entries');
    if (retainedEntries.length === 0 && !hasOtherTopLevelKeys) {
        unlinkSync(manifestPath);
        return manifestPath;
    }
    writeFileAtomically(manifestPath, `${JSON.stringify({ ...current, entries: retainedEntries }, null, 2)}\n`);
    return manifestPath;
}
