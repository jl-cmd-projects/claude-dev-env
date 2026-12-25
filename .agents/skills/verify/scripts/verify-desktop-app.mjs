#!/usr/bin/env node
/**
 * Shows what the Claude desktop app itself draws above the message box for one mod.
 *
 * Runs Anthropic's own Linux releases of the app in a throwaway home with no account and no model
 * that answers, loads the mod, and saves the app's window. Then it counts every word, mark and
 * filled bar the mod asks for in each color, and the ones on screen.
 *
 * The tool calls a mod needs before it has something to draw are in its own e2e/desktop-app.json.
 * With no --mod, every package that has that file runs.
 *
 * Usage: node .agents/skills/verify/scripts/verify-desktop-app.mjs doctor
 *        node .agents/skills/verify/scripts/verify-desktop-app.mjs run [--mod <folder>] [--app <version>]... [--out <folder>]
 */

import { spawnSync } from 'node:child_process';
import { existsSync, globSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { basename, dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';

import { capture, EDGE_COLOR, engineFor, readPicture, releases, TOOLS, unpack } from './desktop-app/app.mjs';
import { bandRows, countAsked, countShown } from './desktop-app/colors.mjs';

/** The last release of each earlier way the app drew a Button: its label alone, then its Text children alone. The newest release joins them. */
const EARLIER_RELEASES = ['6.28899.6', '18.35363.2'];
const PACKAGES = join(dirname(fileURLToPath(import.meta.url)), '../../../../packages');
const CALLS_FILE = join('e2e', 'desktop-app.json');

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

/** Runs one release and answers what it showed, or what stopped it, so that the other releases still run. */
async function check(release, findEngine, options) {
    const { picture } = options;
    let isCleared = false;
    try {
        rmSync(picture, { force: true });
        isCleared = true;
        const engineCache = await findEngine();
        const { engine, isStill, tree } = await capture({ app: unpack(release), engineCache, ...options });
        console.log(`App ${release.version}, Claude Code ${engine}: ${picture}`);
        if (!isStill) console.log('  The mod kept changing, so the tree in proof.json can be a moment older or newer than the picture');
        return { engine, isStill, picture, problems: judge(tree, picture), tree };
    } catch (error) {
        console.log(`App ${release.version}: stopped`);
        return { ...(isCleared && existsSync(picture) && { picture }), problems: [error.message] };
    }
}

async function run(mod, versions, folder) {
    const callsFile = join(mod, CALLS_FILE);
    const calls = existsSync(callsFile) ? JSON.parse(readFileSync(callsFile, 'utf8')) : [];
    const proof = join(folder, 'proof.json');
    mkdirSync(folder, { recursive: true });
    rmSync(proof, { force: true });
    const all = releases();
    const newest = all.at(-1);
    const chosen = (versions ?? [...EARLIER_RELEASES, newest.version]).map(version => {
        const release = all.find(each => each.version === version);
        if (!release) throw new Error(`${version} is not in the package index`);
        return release;
    });
    let engine;
    const findEngine = () => (engine ??= engineFor(newest, mod));
    const results = [];
    for (const release of chosen) {
        const shown = await check(release, findEngine, { mod, calls, picture: join(folder, `${release.version}.png`) });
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
    const mods = values.mod ? [resolve(values.mod)] : globSync(join(PACKAGES, '*', CALLS_FILE)).map(file => resolve(file, '../..'));
    const out = values.out ? resolve(values.out) : mkdtempSync(join(tmpdir(), 'desktop-app-proof-'));
    let isShown = mods.length > 0;
    for (const mod of mods) isShown = (await run(mod, values.app, join(out, basename(mod)))) && isShown;
    process.exitCode = isShown ? 0 : 1;
} else {
    console.error('Usage: verify-desktop-app.mjs <doctor | run [--mod <folder>] [--app <version>]... [--out <folder>]>');
    process.exitCode = 2;
}
