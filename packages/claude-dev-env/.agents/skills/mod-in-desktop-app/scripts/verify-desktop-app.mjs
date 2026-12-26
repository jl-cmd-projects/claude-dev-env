#!/usr/bin/env node

import { spawnSync } from 'node:child_process';
import { existsSync, globSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { basename, join, resolve } from 'node:path';
import { parseArgs } from 'node:util';

import { capture, EDGE_COLOR, engineFor, readPicture, releases, TOOLS, unpack } from './desktop-app/app.mjs';
import { bandRows, countAsked, countChangedPixels, countShown, judgeDarkBand, wordsIn } from './desktop-app/colors.mjs';

/** The last release of each earlier way the app drew a Button: its label alone, then its Text children alone. The newest release joins them. */
const EARLIER_RELEASES = ['6.28899.6', '18.35363.2'];
const CALLS_FILE = join('e2e', 'desktop-app.json');
const EVIDENCE_FILE = /^(?:proof\.json|\d+\.\d+\.\d+(?:-(?:open|dark|extra-[a-z0-9-]+|(?:click|hover)-\d+-[a-z0-9-]+))?(?:-whole|-band)?\.png)$/;

function doctor() {
    const missing = TOOLS.filter(tool => spawnSync('which', [tool]).status !== 0);
    for (const tool of missing) console.log(`Missing: ${tool}`);
    const isReady = missing.length === 0 && process.platform === 'linux' && process.arch === 'x64';
    console.log(`Doctor command: ${isReady ? 'ready' : 'not ready, this needs 64-bit Linux and every tool above'}`);
    return isReady;
}

function judge(tree, picture) {
    const image = readPicture(picture);
    const band = bandRows(image, EDGE_COLOR);
    if (!band) return ['the app drew no band above the message box, or cut it off so that it scrolls; this command reads no other place'];
    const { asked, problems } = countAsked(tree);
    if (asked.size === 0) return [...problems, 'the mod asked for nothing this check can count'];
    const shown = countShown(image, band);
    for (const color of new Set([...asked.keys(), ...shown.keys()])) {
        const counts = `${color}: the mod asks for ${asked.get(color) ?? 0}, the app shows ${shown.get(color) ?? 0}`;
        console.log(`  ${counts}`);
        if (asked.get(color) !== shown.get(color)) problems.push(counts);
    }
    return problems;
}

function readScenario(callsFile) {
    if (!existsSync(callsFile)) return { prompt: 'hello', calls: [], press: [], dark: false };
    const parsed = JSON.parse(readFileSync(callsFile, 'utf8'));
    if (Array.isArray(parsed)) return { prompt: 'hello', calls: parsed, press: [], dark: false };
    const press = Array.isArray(parsed.press)
        ? parsed.press.filter(Boolean)
        : typeof parsed.press === 'string' && parsed.press
            ? [parsed.press]
            : [];
    return {
        prompt: parsed.prompt ?? 'hello',
        calls: Array.isArray(parsed.calls) ? parsed.calls : [],
        files: parsed.files,
        allow: parsed.allow,
        press,
        dark: Boolean(parsed.dark),
        extra: Array.isArray(parsed.extra) ? parsed.extra : [],
    };
}

function missingWords(expectedWords, actualWords) {
    const remaining = [...actualWords];
    const missing = [];
    for (const word of expectedWords) {
        const at = remaining.indexOf(word);
        if (at === -1) missing.push(word);
        else remaining.splice(at, 1);
    }
    return missing;
}

const BOTTOM_ACTION_LABELS = new Set(['Archive', 'Continue', 'Check status', 'Try another way']);

function hasButtonLabel(node, expectedLabel) {
    if (!node || typeof node !== 'object') return false;
    if (Array.isArray(node)) return node.some(each => hasButtonLabel(each, expectedLabel));
    if (node.props?.display === 'none') return false;
    if (node.type === 'Button' && node.props?.label === expectedLabel) return true;
    return hasButtonLabel(node.children, expectedLabel);
}

function hasBottomActionButton(node) {
    if (!node || typeof node !== 'object') return false;
    if (Array.isArray(node)) return node.some(hasBottomActionButton);
    if (node.props?.display === 'none') return false;
    if (node.type === 'Button' && BOTTOM_ACTION_LABELS.has(node.props?.label)) return true;
    return hasBottomActionButton(node.children);
}

function judgeClick(target, closedTree, prevTree, afterTree, afterPicture) {
    const problems = judge(afterTree, afterPicture).map(each => `${target}: ${each}`);
    const closedWords = wordsIn(closedTree).filter(word => word !== '▾');
    const prevRaw = wordsIn(prevTree);
    const afterRaw = wordsIn(afterTree);
    const prevWords = prevRaw.filter(word => word !== '▾');
    const afterWords = afterRaw.filter(word => word !== '▾');
    if (target !== 'bottom-action') {
        for (const word of missingWords(closedWords, afterWords)) {
            problems.push(`${target}: word "${word}" disappeared after pressing ${target}`);
        }
    }
    const expectsClose = target !== 'close' && target !== 'bottom-action';
    if (expectsClose && !afterWords.includes('Close')) problems.push(`${target}: Close button not visible after pressing ${target}`);
    if (target === 'close' && afterWords.includes('Close')) problems.push('close: Close button remained visible after pressing close');
    if (target === 'bottom-action') {
        if (!hasBottomActionButton(prevTree)) problems.push('bottom-action: no bottom action button was visible before pressing bottom-action');
        if (JSON.stringify(afterWords) === JSON.stringify(prevWords)) problems.push('bottom-action: pressing bottom action did not change the band');
    } else if (target === 'action-dot' && afterWords.length <= prevWords.length) {
        problems.push('action-dot: pressing action dot did not show an action label');
    } else if (target === 'step-title') {
        const prevCarets = prevRaw.filter(word => word === '▾').length;
        const afterCarets = afterRaw.filter(word => word === '▾').length;
        if (afterCarets <= prevCarets && afterWords.length <= prevWords.length) {
            problems.push('step-title: pressing step title did not expand step detail');
        }
    } else if (target === 'done-move' && missingWords(['Read', 'the', 'notes'], afterWords).length > 0) {
        problems.push('done-move: expected "Read the notes" to appear in the opened move');
    } else if (target === 'planned-move' && missingWords(['Check', 'the', 'page'], afterWords).length > 0) {
        problems.push('planned-move: expected "Check the page" to appear in the opened move');
    }
    return problems;
}

function judgeHover(target, beforePicture, afterPicture) {
    const changed = countChangedPixels(readPicture(beforePicture), readPicture(afterPicture));
    return changed >= 200 ? [] : [`${target}: hovering did not visibly paint a popover (${changed} changed pixels)`];
}

function judgeDark(darkTree, darkPicture) {
    return judgeDarkBand(darkTree, readPicture(darkPicture), EDGE_COLOR);
}

/** Runs one release and answers what it showed, or what stopped it, so that the other releases still run. */
async function check(release, findEngine, options) {
    const { picture, clicks, darkPicture, dark, ...rest } = options;
    try {
        const engineCache = await findEngine();
        const unpacked = unpack(release);
        const { engine, isStill, tree, clicks: clicked } = await capture({ app: unpacked, engineCache, picture, clicks, ...rest });
        console.log(`App ${release.version}, Claude Code ${engine}: ${picture}`);
        if (!isStill) console.log('  The mod kept changing, so the tree in proof.json can be a moment older or newer than the picture');
        const problems = judge(tree, picture);
        if (Array.isArray(clicked) && clicked.length > 0) {
            let prevTree = tree;
            for (const step of clicked) {
                if (step.target.startsWith('hover:')) {
                    console.log(`  Hover ${step.target.slice('hover:'.length)}: ${step.picture}`);
                    problems.push(...judgeHover(step.target, step.beforePicture ?? picture, step.picture));
                } else {
                    console.log(`  Click ${step.target}: ${step.picture}`);
                    problems.push(...judgeClick(step.target, tree, prevTree, step.tree, step.picture));
                    prevTree = step.tree;
                }
            }
        }
        let darkResult;
        if (dark && darkPicture) {
            const darkRun = await capture({ app: unpacked, engineCache, picture: darkPicture, dark: true, ...rest, press: undefined, clicks: undefined, openPicture: undefined });
            console.log(`  Dark theme: ${darkPicture}`);
            problems.push(...judgeDark(darkRun.tree, darkPicture));
            darkResult = { darkPicture, darkTree: darkRun.tree };
        }
        return {
            engine,
            isStill,
            picture,
            ...(Array.isArray(clicked) && clicked.length > 0 ? { clicks: clicked.map(({ target, picture: clickPic, isStill: clickStill, tree: clickTree }) => ({ target, picture: clickPic, isStill: clickStill, tree: clickTree })) } : {}),
            ...(darkResult ?? {}),
            problems,
            tree,
        };
    } catch (error) {
        console.log(`App ${release.version}: stopped`);
        return { ...(existsSync(picture) && { picture }), problems: [error.message] };
    }
}

function clearEvidence(folder) {
    mkdirSync(folder, { recursive: true });
    for (const file of readdirSync(folder)) if (EVIDENCE_FILE.test(file)) rmSync(join(folder, file));
}

async function run(mod, versions, folder) {
    const scenario = readScenario(join(mod, CALLS_FILE));
    const proof = join(folder, 'proof.json');
    const all = releases();
    const newest = all.at(-1);
    const chosen = [...new Set(versions ?? [...EARLIER_RELEASES, newest.version])].map(version => {
        const release = all.find(each => each.version === version);
        if (!release) throw new Error(`${version} is not in the package index`);
        return release;
    });
    let engine;
    const findEngine = () => (engine ??= engineFor(newest, mod));
    const results = [];
    for (const release of chosen) {
        const clicks = scenario.press.map((target, index) => ({
            target,
            picture: target.startsWith('hover:')
                ? join(folder, `${release.version}-hover-${index + 1}-${target.slice('hover:'.length)}.png`)
                : join(folder, `${release.version}-click-${index + 1}-${target}.png`),
        }));
        const shown = await check(release, findEngine, {
            mod,
            ...scenario,
            picture: join(folder, `${release.version}.png`),
            clicks,
            darkPicture: scenario.dark ? join(folder, `${release.version}-dark.png`) : undefined,
        });
        for (const problem of shown.problems) console.log(`  FAIL ${problem}`);
        results.push({ app: release.version, ...shown });
    }
    for (const item of scenario.extra ?? []) {
        const extraName = String(item.name ?? 'state');
        const shown = await check(newest, findEngine, {
            mod,
            prompt: item.prompt ?? scenario.prompt,
            calls: Array.isArray(item.calls) ? item.calls : [],
            files: item.files ?? scenario.files,
            allow: item.allow ?? scenario.allow,
            abortAfterCalls: Boolean(item.abortAfterCalls),
            press: [],
            clicks: [],
            dark: false,
            picture: join(folder, `${newest.version}-extra-${extraName}.png`),
        });
        if (item.expectButton && !hasButtonLabel(shown.tree, item.expectButton)) {
            shown.problems.push(`extra ${extraName}: expected button "${item.expectButton}" was not rendered`);
        }
        for (const problem of shown.problems) console.log(`  FAIL ${problem}`);
        results.push({ app: `${newest.version}-extra-${extraName}`, ...shown });
    }
    writeFileSync(proof, JSON.stringify(results, null, 2));
    const passed = results.filter(({ problems }) => problems.length === 0).length;
    console.log(`${basename(mod)}: ${passed}/${results.length} app releases show the words, marks and bars asked for in each color\nEvidence: ${folder}`);
    return passed === results.length;
}

for (const signal of ['SIGHUP', 'SIGINT', 'SIGTERM']) process.on(signal, () => process.exit(1));

const { positionals: [command], values } = parseArgs({
    allowPositionals: true,
    options: { mod: { type: 'string' }, app: { type: 'string', multiple: true }, out: { type: 'string' } },
});
if (command === 'doctor') process.exitCode = doctor() ? 0 : 1;
else if (command === 'run') {
    const mods = values.mod ? [resolve(values.mod)] : globSync(join('packages', '*', CALLS_FILE)).map(file => resolve(file, '../..'));
    const out = values.out ? resolve(values.out) : mkdtempSync(join(tmpdir(), 'desktop-app-proof-'));
    let isShown = mods.length > 0;
    if (!isShown) console.error(`No packages/*/${CALLS_FILE} under ${process.cwd()}. Name a mod with --mod <folder>.`);
    const folderFor = mod => join(out, basename(mod));
    for (const mod of mods) clearEvidence(folderFor(mod));
    for (const mod of mods) isShown = (await run(mod, values.app, folderFor(mod))) && isShown;
    process.exitCode = isShown ? 0 : 1;
} else {
    console.error('Usage: verify-desktop-app.mjs <doctor | run [--mod <folder>] [--app <version>]... [--out <folder>]>');
    process.exitCode = 2;
}
