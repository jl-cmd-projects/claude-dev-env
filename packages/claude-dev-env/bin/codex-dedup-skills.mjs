import {
    lstatSync,
    mkdirSync,
    readdirSync,
    readFileSync,
    realpathSync,
    statSync,
    unlinkSync,
    writeFileSync,
} from 'node:fs';
import { basename, join } from 'node:path';

import { CODEX_CONFIG_FILE_NAME, codexConfigIsBorrowed } from './codex-trimmed-sol.mjs';

export const SKILL_DEDUP_BLOCK_START = '# claude-dev-env codex skill dedup: start';
export const SKILL_DEDUP_BLOCK_END = '# claude-dev-env codex skill dedup: end';
const SKILL_FILE_NAME = 'SKILL.md';
const PLUGIN_TABLE_HEADER_PATTERN = /^\s*\[\s*plugins\s*\.\s*(?:"([^"@]+@[^"]+)"|'([^'@]+@[^']+)')\s*\]\s*(?:#.*)?$/u;
const DOTTED_PLUGIN_ENABLED_PATTERN = /^\s*plugins\s*\.\s*(?:"([^"@]+@[^"]+)"|'([^'@]+@[^']+)')\s*\.\s*enabled\s*=\s*true\b(?:\s*#.*)?\s*$/u;
const INLINE_PLUGIN_TABLE_PATTERN = /^\s*plugins\s*\.\s*(?:"([^"@]+@[^"]+)"|'([^'@]+@[^']+)')\s*=\s*\{([^}]*)\}\s*(?:#.*)?$/u;
const PLUGIN_ENABLED_KEY_PATTERN = /^\s*enabled\s*=\s*true\b(?:\s*#.*)?\s*$/u;
const ANY_TABLE_HEADER_PATTERN = /^\s*\[/u;
const UNSAFE_SEGMENT_PATTERN = /[/\\]|\.\./u;

function compareCodeUnits(left, right) {
    if (left < right) return -1;
    if (left > right) return 1;
    return 0;
}

function toPosixPath(filePath) {
    return filePath.replaceAll('\\', '/');
}

function isSafeSegment(segment) {
    return Boolean(segment) && segment !== '.' && segment !== '..' && !UNSAFE_SEGMENT_PATTERN.test(segment);
}

function readRegularConfig(configPath) {
    const entry = lstatSync(configPath, { throwIfNoEntry: false });
    if (!entry) return { isWritable: true, currentText: null };
    if (entry.isDirectory()) return { isWritable: false, currentText: null };
    if (entry.isSymbolicLink()) {
        const target = statSync(configPath, { throwIfNoEntry: false });
        if (!target || target.isDirectory()) return { isWritable: false, currentText: null };
    }
    return { isWritable: true, currentText: readFileSync(configPath, 'utf8') };
}

function safeRealpath(filePath) {
    try {
        return realpathSync(filePath);
    } catch {
        return null;
    }
}

function collectSkillFiles(rootDirectory) {
    const rootEntry = statSync(rootDirectory, { throwIfNoEntry: false });
    if (!rootEntry || !rootEntry.isDirectory()) return [];
    const results = [];
    const ancestors = new Set();
    const visit = (directory) => {
        const canonical = safeRealpath(directory);
        if (!canonical || ancestors.has(canonical)) return;
        ancestors.add(canonical);
        try {
            let entries;
            try {
                entries = readdirSync(directory, { withFileTypes: true });
            } catch {
                return;
            }
            const sortedEntries = [...entries].sort((left, right) => compareCodeUnits(left.name, right.name));
            for (const entry of sortedEntries) {
                if (entry.name.startsWith('.')) continue;
                const fullPath = join(directory, entry.name);
                if (entry.name === SKILL_FILE_NAME) {
                    if (entry.isFile()) {
                        results.push(fullPath);
                        continue;
                    }
                    if (entry.isSymbolicLink()) {
                        const target = statSync(fullPath, { throwIfNoEntry: false });
                        if (target?.isFile()) results.push(fullPath);
                    }
                    continue;
                }
                if (entry.isDirectory()) {
                    visit(fullPath);
                    continue;
                }
                if (entry.isSymbolicLink()) {
                    const target = statSync(fullPath, { throwIfNoEntry: false });
                    if (target?.isDirectory()) visit(fullPath);
                }
            }
        } finally {
            ancestors.delete(canonical);
        }
    };
    visit(rootDirectory);
    return results.sort((left, right) => compareCodeUnits(toPosixPath(left), toPosixPath(right)));
}

function parsePluginSpec(rawSpec) {
    const separatorIndex = rawSpec.indexOf('@');
    if (separatorIndex <= 0 || separatorIndex === rawSpec.length - 1) return null;
    const plugin = rawSpec.slice(0, separatorIndex);
    const marketplace = rawSpec.slice(separatorIndex + 1);
    if (!isSafeSegment(plugin) || !isSafeSegment(marketplace)) return null;
    return { plugin, marketplace };
}

function enabledCodexPlugins(configText) {
    const pluginsByKey = new Map();
    let activePluginKey = null;
    let isRootSection = true;
    for (const rawLine of configText.split(/\r?\n/u)) {
        const tableMatch = PLUGIN_TABLE_HEADER_PATTERN.exec(rawLine);
        if (tableMatch) {
            activePluginKey = tableMatch[1] ?? tableMatch[2];
            isRootSection = false;
            continue;
        }
        if (ANY_TABLE_HEADER_PATTERN.test(rawLine)) {
            activePluginKey = null;
            isRootSection = false;
            continue;
        }
        if (isRootSection) {
            const dottedMatch = DOTTED_PLUGIN_ENABLED_PATTERN.exec(rawLine);
            if (dottedMatch) {
                const spec = parsePluginSpec(dottedMatch[1] ?? dottedMatch[2]);
                if (spec) pluginsByKey.set(`${spec.plugin}@${spec.marketplace}`, spec);
                continue;
            }
            const inlineMatch = INLINE_PLUGIN_TABLE_PATTERN.exec(rawLine);
            if (inlineMatch) {
                if (/(?:^|,)\s*enabled\s*=\s*true\b/u.test(inlineMatch[3])) {
                    const spec = parsePluginSpec(inlineMatch[1] ?? inlineMatch[2]);
                    if (spec) pluginsByKey.set(`${spec.plugin}@${spec.marketplace}`, spec);
                }
                continue;
            }
        }
        if (activePluginKey && PLUGIN_ENABLED_KEY_PATTERN.test(rawLine)) {
            const spec = parsePluginSpec(activePluginKey);
            if (spec) pluginsByKey.set(`${spec.plugin}@${spec.marketplace}`, spec);
        }
    }
    return [...pluginsByKey.values()];
}

export function parseSemver(versionName) {
    const match = /^(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?$/u.exec(versionName);
    if (!match) return null;
    return {
        numbers: [Number(match[1]), Number(match[2]), Number(match[3])],
        prerelease: match[4] ?? null,
    };
}

export function compareVersions(left, right) {
    const leftSemver = parseSemver(left);
    const rightSemver = parseSemver(right);
    if (leftSemver && rightSemver) {
        for (let i = 0; i < 3; i += 1) {
            if (leftSemver.numbers[i] !== rightSemver.numbers[i]) {
                return leftSemver.numbers[i] - rightSemver.numbers[i];
            }
        }
        if (leftSemver.prerelease === rightSemver.prerelease) return 0;
        if (leftSemver.prerelease === null) return 1;
        if (rightSemver.prerelease === null) return -1;
        return compareCodeUnits(leftSemver.prerelease, rightSemver.prerelease);
    }
    return compareCodeUnits(left, right);
}

function latestPluginSkillsDirectory(pluginRoot) {
    const rootEntry = statSync(pluginRoot, { throwIfNoEntry: false });
    if (!rootEntry || !rootEntry.isDirectory()) return null;
    let entries;
    try {
        entries = readdirSync(pluginRoot, { withFileTypes: true });
    } catch {
        return null;
    }
    const candidates = entries
        .filter(entry => {
            if (entry.name.startsWith('.')) return false;
            if (entry.isDirectory()) return true;
            if (entry.isSymbolicLink()) return Boolean(statSync(join(pluginRoot, entry.name), { throwIfNoEntry: false })?.isDirectory());
            return false;
        })
        .map(entry => entry.name)
        .sort(compareVersions);
    for (let i = candidates.length - 1; i >= 0; i -= 1) {
        const skillsDirectory = join(pluginRoot, candidates[i], 'skills');
        if (statSync(skillsDirectory, { throwIfNoEntry: false })?.isDirectory()) return skillsDirectory;
    }
    return null;
}

function nativeCodexSkillNames(codexHome, configText) {
    const names = new Set();
    for (const skillFile of collectSkillFiles(join(codexHome, 'skills', '.system'))) {
        names.add(basename(join(skillFile, '..')));
    }
    const cacheRoot = join(codexHome, 'plugins', 'cache');
    for (const { plugin, marketplace } of enabledCodexPlugins(configText)) {
        const skillsDirectory = latestPluginSkillsDirectory(join(cacheRoot, marketplace, plugin));
        if (!skillsDirectory) continue;
        for (const skillFile of collectSkillFiles(skillsDirectory)) {
            names.add(basename(join(skillFile, '..')));
        }
    }
    return names;
}

/**
 * Return sorted SKILL.md paths under agentsHome/skills that Codex would load
 * more than once because an enabled Codex plugin, Codex .system skills, or an
 * earlier sorted path under agentsHome/skills already supplies the same name.
 *
 * @param {string} codexHome
 * @param {string} agentsHome
 * @param {string} configText
 * @returns {string[]}
 */
export function findDuplicateCodexSkillPaths(codexHome, agentsHome, configText) {
    const nativeNames = nativeCodexSkillNames(codexHome, configText);
    const seenSharedNames = new Set();
    const disabledPaths = [];
    for (const skillFile of collectSkillFiles(join(agentsHome, 'skills'))) {
        const skillName = basename(join(skillFile, '..'));
        const posixPath = toPosixPath(skillFile);
        if (nativeNames.has(skillName) || seenSharedNames.has(skillName)) {
            disabledPaths.push(posixPath);
            continue;
        }
        seenSharedNames.add(skillName);
    }
    return disabledPaths.sort(compareCodeUnits);
}

function renderDedupBlock(disabledPaths, newline) {
    if (disabledPaths.length === 0) return '';
    const entries = disabledPaths.map(
        skillPath => `[[skills.config]]${newline}path = ${JSON.stringify(skillPath)}${newline}enabled = false`,
    );
    return `${SKILL_DEDUP_BLOCK_START}${newline}${entries.join(`${newline}${newline}`)}${newline}${SKILL_DEDUP_BLOCK_END}${newline}`;
}

function splitLinesWithEndings(text) {
    return text.match(/[^\r\n]*(?:\r\n|\n|\r|$)/gu)?.filter((part, index, all) => part !== '' || index < all.length - 1) ?? [];
}

function stripDedupBlock(configText) {
    const lines = splitLinesWithEndings(configText);
    let startIndex = -1;
    let endIndex = -1;
    for (let i = 0; i < lines.length; i += 1) {
        const trimmed = lines[i].replace(/\r?\n$|\r$/u, '');
        if (startIndex === -1 && trimmed === SKILL_DEDUP_BLOCK_START) {
            startIndex = i;
            continue;
        }
        if (startIndex !== -1 && trimmed === SKILL_DEDUP_BLOCK_END) {
            endIndex = i;
            break;
        }
    }
    if (startIndex === -1 || endIndex === -1) return configText;
    let beforeStart = startIndex;
    while (beforeStart > 0 && lines[beforeStart - 1].replace(/\r?\n$|\r$/u, '') === '') {
        beforeStart -= 1;
    }
    let afterEnd = endIndex + 1;
    while (afterEnd < lines.length && lines[afterEnd].replace(/\r?\n$|\r$/u, '') === '') {
        afterEnd += 1;
    }
    const prefix = lines.slice(0, beforeStart).join('');
    const suffix = lines.slice(afterEnd).join('');
    if (!prefix) return suffix;
    if (!suffix) return prefix;
    const separator = lines[beforeStart]?.match(/\r\n|\n|\r/u)?.[0] ?? (configText.includes('\r\n') ? '\r\n' : '\n');
    return `${prefix}${separator}${suffix}`;
}

/**
 * Write or update the managed [[skills.config]] deduplication block in
 * CODEX_HOME/config.toml so Codex loads shared skills once without changing
 * ~/.agents/skills for any other harness.
 *
 * @param {string} codexHome
 * @param {string} agentsHome
 * @returns {{ configPath: string, disabledCount: number } | null}
 */
export function writeCodexSkillDedup(codexHome, agentsHome) {
    const configPath = join(codexHome, CODEX_CONFIG_FILE_NAME);
    const { isWritable, currentText } = readRegularConfig(configPath);
    if (!isWritable) return null;
    const baseText = currentText ?? '';
    const strippedText = stripDedupBlock(baseText);
    const disabledPaths = findDuplicateCodexSkillPaths(codexHome, agentsHome, strippedText);
    const newline = baseText.includes('\r\n') ? '\r\n' : '\n';
    const block = renderDedupBlock(disabledPaths, newline);
    let updatedText = strippedText;
    if (block) {
        if (strippedText === '') {
            updatedText = block;
        } else {
            const withTrailingNewline = strippedText.endsWith('\n') || strippedText.endsWith('\r')
                ? strippedText
                : `${strippedText}${newline}`;
            updatedText = `${withTrailingNewline}${newline}${block}`;
        }
    }
    if (updatedText === baseText && currentText !== null) return null;
    if (updatedText === '' && currentText === null) return null;
    mkdirSync(codexHome, { recursive: true });
    if (updatedText === '') {
        if (codexConfigIsBorrowed(codexHome)) return null;
        unlinkSync(configPath);
    } else {
        writeFileSync(configPath, updatedText, 'utf8');
    }
    return { configPath, disabledCount: disabledPaths.length };
}

/**
 * Remove the managed [[skills.config]] deduplication block from
 * CODEX_HOME/config.toml while leaving surrounding TOML bytes intact.
 * Borrowed account homes leave the shared main config unchanged.
 *
 * @param {string} codexHome
 * @returns {string | null}
 */
export function removeCodexSkillDedup(codexHome) {
    if (codexConfigIsBorrowed(codexHome)) return null;
    const configPath = join(codexHome, CODEX_CONFIG_FILE_NAME);
    const { isWritable, currentText } = readRegularConfig(configPath);
    if (!isWritable || currentText === null) return null;
    const updatedText = stripDedupBlock(currentText);
    if (updatedText === currentText) return null;
    if (updatedText.trim() === '') {
        unlinkSync(configPath);
    } else {
        writeFileSync(configPath, updatedText, 'utf8');
    }
    return configPath;
}
