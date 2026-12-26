#!/usr/bin/env node

import { spawnSync } from 'node:child_process';
import { existsSync, globSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { basename, join, resolve } from 'node:path';
import { parseArgs } from 'node:util';

import { capture, EDGE_COLOR, engineFor, readPicture, releases, TOOLS, unpack } from './desktop-app/app.mjs';
import { bandRows, countAsked, countShown, wordsIn } from './desktop-app/colors.mjs';

/** The last release of each earlier way the app drew a Button: its label alone, then its Text children alone. The newest release joins them. */
const EARLIER_RELEASES = ['6.28899.6', '18.35363.2'];
const CALLS_FILE = join('e2e', 'desktop-app.json');
const EVIDENCE_FILE = /^(?:proof\.json|\d+\.\d+\.\d+(?:-(?:open|dark))?(?:-whole|-band)?\.png)$/;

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
    if (!existsSync(callsFile)) return { prompt: 'hello', calls: [], dark: false };
    const parsed = JSON.parse(readFileSync(callsFile, 'utf8'));
    if (Array.isArray(parsed)) return { prompt: 'hello', calls: parsed, dark: false };
    return {
        prompt: parsed.prompt ?? 'hello',
        calls: Array.isArray(parsed.calls) ? parsed.calls : [],
        files: parsed.files,
        allow: parsed.allow,
        press: parsed.press,
        dark: Boolean(parsed.dark),
    };
}

function judgeOpen(closedTree, openTree, openPicture) {
    const problems = judge(openTree, openPicture).map(each => `open: ${each}`);
    const afterWords = wordsIn(openTree).filter(word => word !== '▾');
    const remaining = [...afterWords];
    for (const word of wordsIn(closedTree).filter(each => each !== '▾')) {
        const at = remaining.indexOf(word);
        if (at === -1) problems.push(`open: word "${word}" disappeared after pressing the move`);
        else remaining.splice(at, 1);
    }
    if (!afterWords.includes('Close')) problems.push('open: pressed move did not open a Close button');
    return problems;
}

function judgeDark(darkPicture) {
    const band = bandRows(readPicture(darkPicture), EDGE_COLOR);
    return band ? [] : ['dark: the app drew no band above the message box in dark mode'];
}

/** Runs one release and answers what it showed, or what stopped it, so that the other releases still run. */
async function check(release, findEngine, options) {
    const { picture, openPicture, darkPicture, dark, ...rest } = options;
    try {
        const engineCache = await findEngine();
        const unpacked = unpack(release);
        const { engine, isStill, tree, open } = await capture({ app: unpacked, engineCache, picture, openPicture, ...rest });
        console.log(`App ${release.version}, Claude Code ${engine}: ${picture}`);
        if (!isStill) console.log('  The mod kept changing, so the tree in proof.json can be a moment older or newer than the picture');
        const problems = judge(tree, picture);
        if (open) {
            console.log(`  Open move: ${open.picture}`);
            problems.push(...judgeOpen(tree, open.tree, open.picture));
        }
        let darkResult;
        if (dark && darkPicture) {
            await capture({ app: unpacked, engineCache, picture: darkPicture, dark: true, ...rest, press: undefined, openPicture: undefined });
            console.log(`  Dark theme: ${darkPicture}`);
            problems.push(...judgeDark(darkPicture));
            darkResult = { darkPicture };
        }
        return { engine, isStill, picture, ...(open ? { openPicture: open.picture, openTree: open.tree } : {}), ...(darkResult ?? {}), problems, tree };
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
        const shown = await check(release, findEngine, {
            mod,
            ...scenario,
            picture: join(folder, `${release.version}.png`),
            openPicture: scenario.press ? join(folder, `${release.version}-open.png`) : undefined,
            darkPicture: scenario.dark ? join(folder, `${release.version}-dark.png`) : undefined,
        });
        for (const problem of shown.problems) console.log(`  FAIL ${problem}`);
        results.push({ app: release.version, ...shown });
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
