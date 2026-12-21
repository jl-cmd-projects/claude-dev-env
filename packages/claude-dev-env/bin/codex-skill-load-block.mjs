import { lstatSync, mkdirSync, readdirSync, readFileSync, readlinkSync, unlinkSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';

export const SKILL_LOAD_BLOCK_START = '<!-- claude-dev-env skill load: start -->';
export const SKILL_LOAD_BLOCK_END = '<!-- claude-dev-env skill load: end -->';
export const PACKAGE_GUIDANCE_BLOCK_START = '<!-- claude-dev-env package guidance: start -->';
export const PACKAGE_GUIDANCE_BLOCK_END = '<!-- claude-dev-env package guidance: end -->';
export const QUESTION_PRESENTATION_BLOCK_START = '<!-- claude-dev-env question presentation: start -->';
export const QUESTION_PRESENTATION_BLOCK_END = '<!-- claude-dev-env question presentation: end -->';
export const DEEPEN_GUIDANCE_BLOCK_START = '<!-- claude-dev-env deepen: start -->';
export const DEEPEN_GUIDANCE_BLOCK_END = '<!-- claude-dev-env deepen: end -->';

const WINDOWS_LONG_PATH_PREFIX = '\\\\?\\';
const UNATTENDED_SOURCE_URL = new URL('../_shared/unattended-adapter/unattended.json', import.meta.url);
const ATTENDED_RULES_HEADING = '## Rules for attended sessions';
const ATTENDED_RULES_SCOPE = 'A run nobody watches, such as `codex exec` or a headless Antigravity run, skips this section and the question presentation block.';

function managedBlock(blockStart, blockBody, blockEnd) {
    const terminatedBody = blockBody.endsWith('\n') ? blockBody : `${blockBody}\n`;
    return `${blockStart}\n${terminatedBody}${blockEnd}\n`;
}

function withBlockReplaced(guidanceText, blockStart, blockEnd, block) {
    const firstStartIndex = guidanceText.indexOf(blockStart);
    const endIndex = firstStartIndex === -1 ? -1 : guidanceText.indexOf(blockEnd, firstStartIndex);
    if (endIndex === -1) return null;
    const startIndex = guidanceText.lastIndexOf(blockStart, endIndex);
    let afterBlockIndex = endIndex + blockEnd.length;
    if (guidanceText[afterBlockIndex] === '\n') afterBlockIndex += 1;
    return guidanceText.slice(0, startIndex) + block + guidanceText.slice(afterBlockIndex);
}

/**
 * Return guidance text with every complete skill-load block removed.
 *
 * When a block is the start of the remaining text, one following blank line is
 * removed with it. A start marker with no end marker stays.
 */
export function withoutSkillLoadBlock(guidanceText) {
    let remainingText = guidanceText;
    let removedBlockCount = 0;
    while (remainingText.includes(SKILL_LOAD_BLOCK_START)) {
        const blockStartsAtTop = remainingText.startsWith(SKILL_LOAD_BLOCK_START);
        const replacedText = withBlockReplaced(remainingText, SKILL_LOAD_BLOCK_START, SKILL_LOAD_BLOCK_END, '');
        if (replacedText === null || replacedText === remainingText) break;
        removedBlockCount += 1;
        remainingText = blockStartsAtTop && replacedText.startsWith('\n')
            ? replacedText.slice(1)
            : replacedText;
    }
    return removedBlockCount === 0 ? guidanceText : remainingText;
}

function withPackageGuidanceBlock(guidanceText, packageGuidanceText) {
    const block = managedBlock(PACKAGE_GUIDANCE_BLOCK_START, packageGuidanceText, PACKAGE_GUIDANCE_BLOCK_END);
    const replacedText = withBlockReplaced(
        guidanceText,
        PACKAGE_GUIDANCE_BLOCK_START,
        PACKAGE_GUIDANCE_BLOCK_END,
        block,
    );
    if (replacedText !== null) return replacedText;
    return guidanceText ? `${guidanceText}\n${block}` : block;
}

function comparablePath(filePath) {
    const withoutPrefix = filePath.startsWith(WINDOWS_LONG_PATH_PREFIX)
        ? filePath.slice(WINDOWS_LONG_PATH_PREFIX.length)
        : filePath;
    const resolvedPath = resolve(withoutPrefix);
    return process.platform === 'win32' ? resolvedPath.toLowerCase() : resolvedPath;
}

function linksToPackageGuidance(agentsPath, allPackageGuidancePaths) {
    const linkTarget = comparablePath(resolve(dirname(agentsPath), readlinkSync(agentsPath)));
    return allPackageGuidancePaths.some(eachPath => comparablePath(eachPath) === linkTarget);
}

function writeCodexGuidanceFile(codexHome, allPackageGuidancePaths, transformGuidance) {
    const agentsPath = join(codexHome, 'AGENTS.md');
    const agentsEntry = lstatSync(agentsPath, { throwIfNoEntry: false });
    if (agentsEntry && !agentsEntry.isFile() && !agentsEntry.isSymbolicLink()) return null;
    const isPackageGuidanceLink = agentsEntry?.isSymbolicLink() ?? false;
    if (isPackageGuidanceLink && !linksToPackageGuidance(agentsPath, allPackageGuidancePaths)) return null;
    const currentText = agentsEntry && !isPackageGuidanceLink ? readFileSync(agentsPath, 'utf8') : '';
    const updatedText = transformGuidance(withoutSkillLoadBlock(currentText));
    if (!isPackageGuidanceLink && updatedText === currentText) return null;
    mkdirSync(codexHome, { recursive: true });
    if (isPackageGuidanceLink) unlinkSync(agentsPath);
    writeFileSync(agentsPath, updatedText, 'utf8');
    return agentsPath;
}

/**
 * Remove a skill-load block and write package guidance into CODEX_HOME/AGENTS.md.
 *
 * Link handling matches writeCodexPackageGuidance. Returns the file path when
 * the file changed, and null otherwise.
 */
export function writeCodexAgentsGuidance(codexHome, packageGuidanceText, allPackageGuidancePaths) {
    return writeCodexPackageGuidance(codexHome, packageGuidanceText, allPackageGuidancePaths);
}

/**
 * Keep AGENTS.md in one agent home carrying the package guidance, with no skill-load block.
 *
 * The home is CODEX_HOME for Codex and ~/.gemini for Antigravity.
 *
 * An existing skill-load block is removed. A symbolic link that points at the
 * package guidance, the shared agents-home copy or the retired copy under the
 * Claude home, is replaced by a regular file. A link to any other file is left
 * alone.
 *
 * Returns the file path when the file changed, and null otherwise.
 */
export function writeCodexPackageGuidance(codexHome, packageGuidanceText, allPackageGuidancePaths) {
    return writeCodexGuidanceFile(
        codexHome,
        allPackageGuidancePaths,
        currentText => withPackageGuidanceBlock(currentText, packageGuidanceText),
    );
}

function hasCurrentQuestionBlock(codexHome, policyText) {
    if (!codexHome) return false;
    const agentsPath = join(codexHome, 'AGENTS.md');
    if (!lstatSync(agentsPath, { throwIfNoEntry: false })?.isFile()) return false;
    const current = withoutSkillLoadBlock(readFileSync(agentsPath, 'utf8'));
    const retained = withBlockReplaced(current, PACKAGE_GUIDANCE_BLOCK_START, PACKAGE_GUIDANCE_BLOCK_END, '') ?? current;
    const block = managedBlock(QUESTION_PRESENTATION_BLOCK_START, policyText, QUESTION_PRESENTATION_BLOCK_END);
    return retained.replaceAll('\r\n', '\n').includes(block.trimEnd().replaceAll('\r\n', '\n'));
}

/**
 * Render the rules folder as one guidance text for a host that loads a single AGENTS.md.
 *
 * Rules every session needs come first in full. Rules that only an attended
 * session needs, as unattended.json lists them, follow under a heading that
 * tells an unattended run to skip them. File-scoped rules are listed by path.
 */
export function renderCodexRuleGuidance(sourceDirectory, installedDirectory, { codexHome, shouldWriteQuestionBlock } = {}) {
    const ruleFiles = readdirSync(sourceDirectory, { withFileTypes: true })
        .filter(entry => entry.isFile() && entry.name.endsWith('.md'))
        .map(entry => entry.name)
        .sort();
    const attendedOnlyRuleFiles = JSON.parse(readFileSync(UNATTENDED_SOURCE_URL, 'utf8')).attended_only_rule_files;
    const globalRules = [];
    const attendedRules = [];
    const scopedRuleNamesByPaths = new Map();
    for (const name of ruleFiles) {
        const sourceText = readFileSync(join(sourceDirectory, name), 'utf8');
        const hasSeparatePolicy = name === 'question-presentation.md'
            && (shouldWriteQuestionBlock || hasCurrentQuestionBlock(codexHome, sourceText));
        const rule = hasSeparatePolicy
            ? `- [Question presentation guide](../docs/rule-guides/${name})`
            : sourceText.trim();
        const scope = /^---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)/u.exec(rule);
        if (!scope) {
            const targetRules = attendedOnlyRuleFiles.includes(name) ? attendedRules : globalRules;
            targetRules.push(rule.replace(/\]\((\.\.?\/[^)\s]+)\)/gu, (_, target) => {
                const installedTarget = resolve(installedDirectory, target).replaceAll('\\', '/');
                return `](<${installedTarget}>)`;
            }));
            continue;
        }
        const patterns = scope[1].replace(/^paths:\s*/mu, '').replace(/^\s*-\s*/gmu, '').split(/\r?\n/u);
        const pathsText = patterns.map(pattern => `\`${pattern.trim().replace(/^["']|["']$/gu, '')}\``).join(', ');
        const group = scopedRuleNamesByPaths.get(pathsText) ?? [];
        group.push(name);
        scopedRuleNamesByPaths.set(pathsText, group);
    }
    const installedRoot = installedDirectory.replaceAll('\\', '/').replace(/\/+$/u, '');
    const scopedRules = [...scopedRuleNamesByPaths.entries()].map(
        ([pathsText, names]) => `- ${pathsText}: ${names.map(name => `\`${name}\``).join(', ')}.`,
    );
    return [
        '## Shared rules',
        ...globalRules,
        ...(attendedRules.length > 0 ? [ATTENDED_RULES_HEADING, ATTENDED_RULES_SCOPE, ...attendedRules] : []),
        `## File-scoped rules (under \`${installedRoot}/\`)`,
        scopedRules.join('\n'),
    ].join('\n\n');
}

export function writeCodexQuestionGuidance(codexHome, policyText) {
    const agentsPath = join(codexHome, 'AGENTS.md');
    const agentsEntry = lstatSync(agentsPath, { throwIfNoEntry: false });
    if (agentsEntry && !agentsEntry.isFile()) return null;
    const currentText = agentsEntry ? readFileSync(agentsPath, 'utf8') : '';
    const block = managedBlock(QUESTION_PRESENTATION_BLOCK_START, policyText, QUESTION_PRESENTATION_BLOCK_END);
    const replacedText = withBlockReplaced(
        currentText, QUESTION_PRESENTATION_BLOCK_START, QUESTION_PRESENTATION_BLOCK_END, block,
    );
    const separator = currentText && !currentText.endsWith('\n') ? '\n\n' : currentText ? '\n' : '';
    const updatedText = replacedText ?? `${currentText}${separator}${block}`;
    if (updatedText === currentText) return null;
    mkdirSync(codexHome, { recursive: true });
    writeFileSync(agentsPath, updatedText, 'utf8');
    return agentsPath;
}

const ALL_PACKAGE_MANAGED_BLOCK_MARKERS = [
    [SKILL_LOAD_BLOCK_START, SKILL_LOAD_BLOCK_END],
    [PACKAGE_GUIDANCE_BLOCK_START, PACKAGE_GUIDANCE_BLOCK_END],
    [QUESTION_PRESENTATION_BLOCK_START, QUESTION_PRESENTATION_BLOCK_END],
    [DEEPEN_GUIDANCE_BLOCK_START, DEEPEN_GUIDANCE_BLOCK_END],
];

/**
 * Report whether the guidance holds at least one package-managed block and
 * nothing else but blank lines.
 */
export function hasOnlyPackageManagedBlocks(guidanceText) {
    let remainingText = guidanceText;
    let removedBlockCount = 0;
    for (const [blockStart, blockEnd] of ALL_PACKAGE_MANAGED_BLOCK_MARKERS) {
        const withoutBlock = withBlockReplaced(remainingText, blockStart, blockEnd, '');
        if (withoutBlock === null) continue;
        remainingText = withoutBlock;
        removedBlockCount += 1;
    }
    return removedBlockCount > 0 && remainingText.trim() === '';
}

function removeCodexGuidanceBlock(codexHome, blockStart, blockEnd) {
    const agentsPath = join(codexHome, 'AGENTS.md');
    const agentsEntry = lstatSync(agentsPath, { throwIfNoEntry: false });
    if (!agentsEntry?.isFile()) return null;
    const currentText = readFileSync(agentsPath, 'utf8');
    const updatedText = withBlockReplaced(currentText, blockStart, blockEnd, '');
    if (updatedText === null) return null;
    const isLeftEmpty = updatedText.trim() === '';
    if (isLeftEmpty) unlinkSync(agentsPath);
    if (!isLeftEmpty) writeFileSync(agentsPath, updatedText, 'utf8');
    return agentsPath;
}

/**
 * Remove the managed question block while keeping surrounding guidance bytes.
 *
 * A file left holding only blank lines is deleted.
 *
 * @param {string} codexHome
 * @returns {string|null} The changed path, or null when no block was removed.
 */
export function removeCodexQuestionGuidance(codexHome) {
    return removeCodexGuidanceBlock(
        codexHome, QUESTION_PRESENTATION_BLOCK_START, QUESTION_PRESENTATION_BLOCK_END,
    );
}

export function removeCodexDeepenGuidance(codexHome) {
    return removeCodexGuidanceBlock(codexHome, DEEPEN_GUIDANCE_BLOCK_START, DEEPEN_GUIDANCE_BLOCK_END);
}

/**
 * Remove the managed package-guidance block while keeping surrounding guidance bytes.
 *
 * A file left holding only blank lines is deleted.
 *
 * @param {string} codexHome
 * @returns {string|null} The changed path, or null when no block was removed.
 */
export function removeCodexPackageGuidance(codexHome) {
    return removeCodexGuidanceBlock(codexHome, PACKAGE_GUIDANCE_BLOCK_START, PACKAGE_GUIDANCE_BLOCK_END);
}
