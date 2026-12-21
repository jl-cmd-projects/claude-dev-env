import { existsSync, mkdirSync, readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs';
import { basename, join } from 'node:path';

import { CODEX_CONFIG_FILE_NAME, codexConfigDirectory } from './codex-trimmed-sol.mjs';

export const SKILL_DEDUP_BLOCK_START = '# claude-dev-env codex skill dedup: start';
export const SKILL_DEDUP_BLOCK_END = '# claude-dev-env codex skill dedup: end';
const SKILL_FILE_NAME = 'SKILL.md';
const ENABLED_PLUGIN_PATTERN = /^\[plugins\."([^"@]+)@([^"]+)"\]\s*\r?\nenabled\s*=\s*true\b/gmu;

function toPosixPath(filePath) {
    return filePath.replaceAll('\\', '/');
}

function collectSkillFiles(rootDirectory, followDirectories = true) {
    if (!existsSync(rootDirectory)) return [];
    const results = [];
    const visit = (directory, visited) => {
        let entries;
        try {
            entries = readdirSync(directory, { withFileTypes: true });
        } catch {
            return;
        }
        for (const entry of entries) {
            if (entry.name.startsWith('.')) continue;
            const fullPath = join(directory, entry.name);
            if (entry.isFile() && entry.name === SKILL_FILE_NAME) {
                results.push(fullPath);
                continue;
            }
            if (entry.isDirectory()) {
                if (visited.has(fullPath)) continue;
                visited.add(fullPath);
                visit(fullPath, visited);
                continue;
            }
            if (followDirectories && entry.isSymbolicLink()) {
                try {
                    if (statSync(fullPath).isDirectory()) {
                        if (visited.has(fullPath)) continue;
                        visited.add(fullPath);
                        visit(fullPath, visited);
                    }
                } catch {
                    continue;
                }
            }
        }
    };
    visit(rootDirectory, new Set());
    return results.sort((left, right) => toPosixPath(left).localeCompare(toPosixPath(right)));
}

function enabledCodexPlugins(configText) {
    const plugins = [];
    ENABLED_PLUGIN_PATTERN.lastIndex = 0;
    let match;
    while ((match = ENABLED_PLUGIN_PATTERN.exec(configText)) !== null) {
        plugins.push({ plugin: match[1], marketplace: match[2] });
    }
    return plugins;
}

function nativeCodexSkillNames(codexHome, configText) {
    const names = new Set();
    for (const skillFile of collectSkillFiles(join(codexHome, 'skills', '.system'))) {
        names.add(basename(join(skillFile, '..')));
    }
    const cacheRoot = join(codexHome, 'plugins', 'cache');
    for (const { plugin, marketplace } of enabledCodexPlugins(configText)) {
        const pluginRoot = join(cacheRoot, marketplace, plugin);
        if (!existsSync(pluginRoot)) continue;
        let versions;
        try {
            versions = readdirSync(pluginRoot, { withFileTypes: true })
                .filter(entry => entry.isDirectory())
                .map(entry => entry.name)
                .sort();
        } catch {
            continue;
        }
        const latestVersion = versions.at(-1);
        if (!latestVersion) continue;
        for (const skillFile of collectSkillFiles(join(pluginRoot, latestVersion, 'skills'))) {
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
    return disabledPaths.sort((left, right) => left.localeCompare(right));
}

function renderDedupBlock(disabledPaths) {
    if (disabledPaths.length === 0) return '';
    const entries = disabledPaths.map(
        skillPath => `[[skills.config]]\npath = ${JSON.stringify(skillPath)}\nenabled = false`,
    );
    return `${SKILL_DEDUP_BLOCK_START}\n${entries.join('\n\n')}\n${SKILL_DEDUP_BLOCK_END}\n`;
}

function stripDedupBlock(configText) {
    const startIndex = configText.indexOf(SKILL_DEDUP_BLOCK_START);
    if (startIndex === -1) return configText;
    const endIndex = configText.indexOf(SKILL_DEDUP_BLOCK_END, startIndex);
    if (endIndex === -1) return configText;
    let afterEnd = endIndex + SKILL_DEDUP_BLOCK_END.length;
    while (configText[afterEnd] === '\r' || configText[afterEnd] === '\n') afterEnd += 1;
    let beforeStart = startIndex;
    while (beforeStart > 0 && (configText[beforeStart - 1] === '\r' || configText[beforeStart - 1] === '\n')) {
        beforeStart -= 1;
    }
    const prefix = configText.slice(0, beforeStart);
    const suffix = configText.slice(afterEnd);
    if (!prefix) return suffix;
    if (!suffix) return `${prefix}\n`;
    return `${prefix}\n\n${suffix}`;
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
    const targetCodexHome = codexConfigDirectory(codexHome);
    const configPath = join(targetCodexHome, CODEX_CONFIG_FILE_NAME);
    const currentText = existsSync(configPath) ? readFileSync(configPath, 'utf8') : '';
    const strippedText = stripDedupBlock(currentText);
    const disabledPaths = findDuplicateCodexSkillPaths(targetCodexHome, agentsHome, strippedText);
    const block = renderDedupBlock(disabledPaths);
    const newline = currentText.includes('\r\n') ? '\r\n' : '\n';
    const normalizedBlock = newline === '\r\n' ? block.replaceAll('\n', '\r\n') : block;
    let updatedText = strippedText;
    if (normalizedBlock) {
        const trimmed = strippedText.replace(/[\r\n]+$/u, '');
        updatedText = trimmed ? `${trimmed}${newline}${newline}${normalizedBlock}` : normalizedBlock;
    }
    if (updatedText === currentText) return null;
    mkdirSync(targetCodexHome, { recursive: true });
    writeFileSync(configPath, updatedText, 'utf8');
    return { configPath, disabledCount: disabledPaths.length };
}

/**
 * Remove the managed [[skills.config]] deduplication block from
 * CODEX_HOME/config.toml while leaving surrounding TOML bytes intact.
 *
 * @param {string} codexHome
 * @returns {string | null}
 */
export function removeCodexSkillDedup(codexHome) {
    const targetCodexHome = codexConfigDirectory(codexHome);
    const configPath = join(targetCodexHome, CODEX_CONFIG_FILE_NAME);
    if (!existsSync(configPath)) return null;
    const currentText = readFileSync(configPath, 'utf8');
    const updatedText = stripDedupBlock(currentText);
    if (updatedText === currentText) return null;
    writeFileSync(configPath, updatedText, 'utf8');
    return configPath;
}
