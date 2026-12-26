import { spawn, spawnSync } from 'node:child_process';
import { createHash, randomUUID } from 'node:crypto';
import { cpSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { homedir, tmpdir } from 'node:os';
import { dirname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';
import { isDeepStrictEqual } from 'node:util';

import { countAsked, findClickPoint, wordsIn } from './colors.mjs';

const PRODUCT = 'claude-desktop';
const REPOSITORY = `https://downloads.claude.ai/${PRODUCT}/apt/stable`;
const INDEX = `${REPOSITORY}/dists/stable/main/binary-amd64/Packages`;
const CACHE = join(homedir(), '.cache', 'claude-desktop-app');
const OBSERVER = join(dirname(fileURLToPath(import.meta.url)), 'observer');
const CLOSED_PORT = 'http://127.0.0.1:9';
const PROXIES = ['HTTPS_PROXY', 'HTTP_PROXY', 'https_proxy', 'http_proxy'];
const CERTIFICATE_FILES = ['cert9.db', 'pkcs11.txt'];
const SCALE = 2;
const SCREEN = { width: 1400 * SCALE, height: 1000 * SCALE };
const COMPOSER = [String(850 * SCALE), String(937 * SCALE)];
const SPAWNED = /session spawn on [a-z_]+:([0-9.]+)/;
const START_LIMIT_MS = 120_000;
const CALLS_LIMIT_MS = 120_000;
const STILL_LIMIT_MS = 20_000;
const CARET_BYTES = 3_000;
const BAND_SETTLES_MS = 12_000;
const PAINT_MS = 1_500;
const GRAY_EDGES = '<fontconfig><include>/etc/fonts/fonts.conf</include><match target="font"><edit name="rgba" mode="assign"><const>none</const></edit></match></fontconfig>';
export const EDGE_COLOR = '#ff00aa';
export const TOOLS = ['claude', 'convert', 'curl', 'dbus-run-session', 'dpkg-deb', 'import', 'openbox', 'Xvfb', 'xdotool'];

const sleep = milliseconds => new Promise(done => setTimeout(done, milliseconds));

function run(command, commandArguments, options = {}) {
    const ran = spawnSync(command, commandArguments, { maxBuffer: 1 << 28, ...options });
    if (ran.error) throw new Error(`${command} ${commandArguments[0]}: ${ran.error.message}`);
    if (ran.status !== 0) throw new Error(`${command} ${commandArguments[0]} exited ${ran.status}: ${ran.stderr}`);
    return ran.stdout;
}

/** Reads the app releases in Anthropic's package index, oldest first. */
export function releases() {
    return run('curl', ['-fsS', INDEX]).toString().split('\n\n').filter(Boolean).map(entry => {
        const field = name => new RegExp(`^${name}: (.+)$`, 'm').exec(entry)?.[1];
        return { version: field('Version'), file: field('Filename'), sha256: field('SHA256') };
    }).sort((one, other) => one.version.localeCompare(other.version, 'en', { numeric: true }));
}

/** Fills a folder of this run's own, then moves it into the cache whole, so that a stopped run or two at once never leave half of one there. */
function keep(cached, fill) {
    mkdirSync(CACHE, { recursive: true });
    const partial = mkdtempSync(join(CACHE, 'partial-'));
    const remove = () => rmSync(partial, { recursive: true, force: true });
    process.once('exit', remove);
    try {
        renameSync(fill(partial), cached);
    } catch (error) {
        if (!existsSync(cached)) throw error;
    } finally {
        process.off('exit', remove);
        remove();
    }
    return cached;
}

/** Downloads one app release, checks it against the index, and unpacks it into the cache. */
export function unpack({ version, file, sha256 }) {
    const app = join(CACHE, version);
    if (existsSync(app)) return app;
    return keep(app, partial => {
        const archive = join(partial, 'app.deb');
        run('curl', ['-fsS', '-o', archive, `${REPOSITORY}/${file}`]);
        const digest = createHash('sha256').update(readFileSync(archive)).digest('hex');
        if (digest !== sha256) throw new Error(`${version}: the download does not match the package index`);
        run('dpkg-deb', ['-x', archive, join(partial, 'app')]);
        return join(partial, 'app');
    });
}

/** Passes on nothing of the caller's environment but the search path, and the proxy when the app has its engine to download. */
function cleanEnvironment(home, isOnline) {
    const proxies = PROXIES.map(name => [name, isOnline ? process.env[name] : CLOSED_PORT]).filter(([, address]) => address);
    return { FONTCONFIG_FILE: join(home, 'fonts.conf'), HOME: home, LANG: 'C.UTF-8', PATH: process.env.PATH, TMPDIR: join(home, 'tmp'), XDG_CONFIG_HOME: join(home, '.config'), XDG_RUNTIME_DIR: join(home, 'runtime'), ...Object.fromEntries(proxies) };
}

function writeJson(path, content) {
    mkdirSync(dirname(path), { recursive: true });
    writeFileSync(path, JSON.stringify(content));
}

function expandWork(value, workDir) {
    if (typeof value === 'string') return value.replaceAll('$WORK', workDir);
    if (Array.isArray(value)) return value.map(item => expandWork(item, workDir));
    if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, expandWork(v, workDir)]));
    return value;
}

/** Makes a throwaway home whose app has an earlier run on record, no account, a model address where nothing answers, letters with gray edges in place of colored ones, and only the mods named here. An app with its engine to download also gets the certificates this machine trusts, and none of its keys. */
function makeHome(home, mod, calls, isOnline, { files, allow } = {}) {
    const environment = cleanEnvironment(home, isOnline);
    const workDir = join(home, 'work');
    mkdirSync(environment.XDG_RUNTIME_DIR, { mode: 0o700 });
    mkdirSync(environment.TMPDIR);
    mkdirSync(workDir);
    for (const [name, content] of Object.entries(files ?? {})) {
        const target = join(workDir, name);
        mkdirSync(dirname(target), { recursive: true });
        writeFileSync(target, content);
    }
    writeFileSync(environment.FONTCONFIG_FILE, GRAY_EDGES);
    const certificates = join('.pki', 'nssdb');
    for (const file of isOnline ? CERTIFICATE_FILES.filter(each => existsSync(join(homedir(), certificates, each))) : []) cpSync(join(homedir(), certificates, file), join(home, certificates, file));

    const settings = randomUUID();
    const appData = join(home, '.config', 'Claude-3p');
    writeJson(join(appData, 'claude_desktop_config.json'), { deploymentMode: '3p' });
    writeJson(join(appData, 'local-agent-mode-sessions', randomUUID(), randomUUID(), 'cowork_account_settings.json'), { __created_at: new Date().toISOString() });
    writeJson(join(appData, 'configLibrary', '_meta.json'), { appliedId: settings, entries: [{ id: settings, name: 'capture' }] });
    writeJson(join(appData, 'configLibrary', `${settings}.json`), {
        inferenceProvider: 'gateway', inferenceGatewayBaseUrl: CLOSED_PORT, inferenceGatewayApiKey: 'placeholder', inferenceModels: ['claude-sonnet-5'],
        disableAutoUpdates: true, disableEssentialTelemetry: true, disableNonessentialTelemetry: true, disableNonessentialServices: true,
    });

    const { name } = JSON.parse(readFileSync(join(mod, '.claude-plugin', 'plugin.json'), 'utf8'));
    const market = join(home, 'market');
    const treeFile = join(home, 'tree.json');
    const refusalsFile = join(home, 'refusals.txt');
    cpSync(mod, join(market, 'mod'), { recursive: true, filter: from => !relative(mod, from).includes('node_modules') });
    cpSync(OBSERVER, join(market, 'observer'), { recursive: true });
    writeFileSync(join(market, 'observer', 'hooks', 'run.ts'), Object.entries({ CALLS: expandWork(calls, workDir), EDGE_COLOR, MOD: name, REFUSALS_FILE: refusalsFile, TREE_FILE: treeFile })
        .map(([constant, held]) => `export const ${constant} = ${JSON.stringify(held)}\n`).join(''));
    const plugins = [{ name: 'desktop-observer', source: './observer' }, { name, source: './mod' }];
    writeJson(join(market, '.claude-plugin', 'marketplace.json'), { name: 'capture', owner: { name: 'local' }, plugins });
    const offline = { env: { ...environment, ANTHROPIC_BASE_URL: CLOSED_PORT } };
    run('claude', ['plugin', 'marketplace', 'add', market], offline);
    for (const plugin of plugins) run('claude', ['plugin', 'install', `${plugin.name}@capture`], offline);
    if (Array.isArray(allow) && allow.length > 0) {
        const claudeSettingsPath = join(home, '.claude', 'settings.json');
        const currentSettings = existsSync(claudeSettingsPath) ? JSON.parse(readFileSync(claudeSettingsPath, 'utf8')) : {};
        writeJson(claudeSettingsPath, { ...currentSettings, permissions: { ...currentSettings.permissions, allow } });
    }
    return { environment, appData, treeFile, refusalsFile, log: join(appData, 'logs', 'main.log') };
}

function programsIn(home) {
    return readdirSync('/proc').filter(name => /^\d+$/.test(name)).filter(id => {
        try {
            return ['environ', 'cmdline'].some(held => readFileSync(`/proc/${id}/${held}`).includes(home));
        } catch {
            return false;
        }
    });
}

/** Stops every program that was started in one throwaway home, waits until none is left, then removes the home. */
function removeHome(home) {
    for (let left = programsIn(home); left.length > 0; left = programsIn(home)) spawnSync('sh', ['-c', `kill -KILL ${left.join(' ')}; sleep 0.2`]);
    rmSync(home, { recursive: true, force: true });
}

async function startDisplay(environment) {
    const server = spawn('Xvfb', ['-displayfd', '3', '-screen', '0', `${SCREEN.width}x${SCREEN.height}x24`], { env: environment, stdio: ['ignore', 'ignore', 'ignore', 'pipe'] });
    const number = await new Promise((done, failed) => {
        server.stdio[3].once('data', part => done(String(part).trim()));
        server.once('exit', code => failed(new Error(`Xvfb exited ${code}`)));
    });
    return `:${number}`;
}

/** Waits until two pictures in a row match, apart from a blinking caret, or until there is nothing left to wait for. */
async function waitForStillWindow(environment, isOver) {
    const deadline = Date.now() + STILL_LIMIT_MS;
    let before = Buffer.alloc(0);
    while (!isOver() && Date.now() < deadline) {
        const now = run('import', ['-window', 'root', '-depth', '8', 'rgb:-'], { env: environment });
        let changed = Math.abs(now.length - before.length);
        for (let at = 0; at < now.length && changed <= CARET_BYTES; at += 1) if (now[at] !== before[at]) changed += 1;
        if (changed <= CARET_BYTES) return;
        before = now;
        await sleep(1_500);
    }
}

/** Accepts the folder question, sends the prompt, and answers the version of Claude Code the session started on. */
async function sendPrompt(environment, log) {
    const press = (...steps) => run('xdotool', steps, { env: environment });
    const fill = ['search', '--onlyvisible', '--name', 'Claude', 'windowmove', '0', '0', 'windowsize', '100%', '100%'];
    const engine = () => (existsSync(log) ? SPAWNED.exec(readFileSync(log, 'utf8'))?.[1] : undefined);
    const deadline = Date.now() + START_LIMIT_MS;
    const steps = [['key', 'Tab', 'key', 'Return'], ['key', 'Return'], ['mousemove', ...COMPOSER, 'click', '1', 'key', 'Return'], ['key', 'Return']];
    while (!existsSync(log) && Date.now() < deadline) await sleep(500);
    while (spawnSync('xdotool', fill, { env: environment }).status !== 0) {
        if (Date.now() > deadline) throw new Error('the app opened no window');
        await sleep(1_000);
    }
    await sleep(10_000);
    for (const step of steps) {
        await waitForStillWindow(environment, engine);
        if (engine()) break;
        press(...step);
        await sleep(4_000);
    }
    while (!engine() && Date.now() < deadline) await sleep(500);
    press('mousemove', '5', '5');
    return engine();
}

/**
 * Saves the window at a moment when the tree is the same before and after, so that the picture and the tree belong together.
 *
 * A mod with a running clock never holds still that long. Its picture is taken once the wait is over, when both trees ask for the same counts.
 */
async function savePicture(environment, picture, treeFile) {
    const readTree = () => (existsSync(treeFile) ? JSON.parse(readFileSync(treeFile, 'utf8')) : undefined);
    const deadline = Date.now() + STILL_LIMIT_MS;
    while (Date.now() < deadline + STILL_LIMIT_MS) {
        const before = readTree();
        await sleep(PAINT_MS);
        run('import', ['-window', 'root', picture], { env: environment });
        const tree = readTree();
        const isStill = isDeepStrictEqual(before, tree);
        if (isStill || (Date.now() > deadline && isDeepStrictEqual(countAsked(before).asked, countAsked(tree).asked))) return { isStill, tree };
    }
    throw new Error(`the mod kept changing what it asks for; the last window is in ${picture}`);
}

function retryOffsetsFor(target) {
    if (target === 'action-dot') return [[0, -16], [0, 16], [12, 0]];
    if (target === 'close') return [[30, 0], [60, 0], [0, -8]];
    return [[30, 0], [-20, 0], [60, 0]];
}

async function hoverAndCapture(environment, picture, treeFile, target, outPicture) {
    const point = findClickPoint(target, readPicture(picture), EDGE_COLOR);
    if (!point) throw new Error(`no hover target "${target}" found in ${picture}`);
    const clampedX = Math.max(5, Math.min(SCREEN.width - 5, Math.round(point.x)));
    const clampedY = Math.max(5, Math.min(SCREEN.height - 5, Math.round(point.y)));
    run('xdotool', ['mousemove', String(clampedX), String(clampedY)], { env: environment });
    await sleep(300 + PAINT_MS);
    const saved = await savePicture(environment, outPicture, treeFile);
    run('xdotool', ['mousemove', '5', '5'], { env: environment });
    await sleep(300);
    return { ...saved, picture: outPicture };
}

async function clickAndCapture(environment, picture, treeFile, beforeTree, target, outPicture) {
    const point = findClickPoint(target, readPicture(picture), EDGE_COLOR);
    if (!point) throw new Error(`no click target "${target}" found in ${picture}`);
    const clickAt = (x, y) => {
        const clampedX = Math.max(5, Math.min(SCREEN.width - 5, Math.round(x)));
        const clampedY = Math.max(5, Math.min(SCREEN.height - 5, Math.round(y)));
        run('xdotool', ['mousemove', String(clampedX), String(clampedY), 'click', '1'], { env: environment });
        run('xdotool', ['mousemove', '5', '5'], { env: environment });
    };
    const readTree = () => (existsSync(treeFile) ? JSON.parse(readFileSync(treeFile, 'utf8')) : undefined);
    clickAt(point.x, point.y);
    const retries = retryOffsetsFor(target);
    let retryIndex = 0;
    const started = Date.now();
    const deadline = started + STILL_LIMIT_MS;
    while (Date.now() < deadline) {
        const current = readTree();
        if (current && !isDeepStrictEqual(wordsIn(current), wordsIn(beforeTree))) {
            await sleep(300);
            const px = Math.max(5, Math.min(SCREEN.width - 5, Math.round(point.x)));
            const py = Math.max(5, Math.min(SCREEN.height - 5, Math.round(point.y)));
            const blurX = Math.round(SCREEN.width / 2);
            const blurY = Math.min(SCREEN.height - 60, Math.round(point.y + 120));
            run('xdotool', ['mousemove', String(px), String(py)], { env: environment });
            await sleep(150);
            run('xdotool', ['mousemove', String(blurX), String(blurY), 'click', '1', 'mousemove', '5', '5'], { env: environment });
            await sleep(500 + PAINT_MS);
            const saved = await savePicture(environment, outPicture, treeFile);
            return { ...saved, picture: outPicture };
        }
        if (retryIndex < retries.length && Date.now() - started > (retryIndex + 1) * 2_500) {
            const [dx, dy] = retries[retryIndex];
            retryIndex += 1;
            clickAt(point.x + dx, point.y + dy);
        }
        await sleep(300);
    }
    throw new Error(`pressing "${target}" at (${point.x}, ${point.y}) did not change the band`);
}

/**
 * Runs one app release with one mod, sends a prompt, and saves the app's own window.
 *
 * @returns the tree the engine sent, whether it held still for the picture, and the version of Claude Code that sent it.
 */
export async function capture({ app, engineCache, mod, calls, picture, prompt = 'hello', files, allow, press, clicks, openPicture, dark = false }) {
    const home = mkdtempSync(join(tmpdir(), 'desktop-app-home-'));
    const remove = () => removeHome(home);
    process.once('exit', remove);
    try {
        const hasEngine = existsSync(engineCache);
        const box = makeHome(home, mod, calls, !hasEngine, { files, allow });
        const engineFolder = join(box.appData, 'claude-code');
        if (hasEngine) cpSync(engineCache, engineFolder, { recursive: true });
        const environment = { ...box.environment, DISPLAY: await startDisplay(box.environment), CLAUDE_CODE_ENABLE_TODO_TOOLS: '1', ...(dark ? { GTK_THEME: 'Adwaita:dark' } : {}) };
        const link = `claude://code/new?folder=${encodeURIComponent(join(home, 'work'))}&q=${encodeURIComponent(prompt)}`;
        spawn('openbox', [], { env: environment, stdio: 'ignore' });
        const binary = join(app, 'usr', 'lib', PRODUCT, PRODUCT);
        const binaryArgs = ['--', binary, '--no-sandbox', '--disable-gpu', `--force-device-scale-factor=${SCALE}`, ...(dark ? ['--force-dark-mode'] : []), link];
        spawn('dbus-run-session', binaryArgs, { env: environment, stdio: 'ignore' });
        const spawnedOn = await sendPrompt(environment, box.log);
        const deadline = Date.now() + CALLS_LIMIT_MS;
        while (spawnedOn && !existsSync(box.refusalsFile) && Date.now() < deadline) await sleep(500);
        const hasEnded = existsSync(box.refusalsFile);
        await sleep(BAND_SETTLES_MS);
        const { isStill, tree } = await savePicture(environment, picture, box.treeFile);
        if (!spawnedOn) throw new Error(`no session started; the window is in ${picture}`);
        if (!hasEnded) throw new Error(`the tool calls did not end; the window is in ${picture}`);
        const refusals = readFileSync(box.refusalsFile, 'utf8');
        if (refusals) throw new Error(`a tool call failed: ${refusals}`);
        if (tree === undefined) throw new Error(`the engine never asked for the band; the window is in ${picture}`);
        const clickSteps = Array.isArray(clicks) && clicks.length > 0
            ? clicks
            : press && openPicture
                ? [{ target: Array.isArray(press) ? press[0] : press, picture: openPicture }]
                : [];
        const clicked = [];
        let latestPicture = picture;
        let latestTree = tree;
        for (const step of clickSteps) {
            if (step.target.startsWith('hover:')) {
                const rawTarget = step.target.slice('hover:'.length);
                const captured = await hoverAndCapture(environment, latestPicture, box.treeFile, rawTarget, step.picture);
                clicked.push({ target: step.target, beforePicture: latestPicture, ...captured });
            } else {
                const captured = await clickAndCapture(environment, latestPicture, box.treeFile, latestTree, step.target, step.picture);
                clicked.push({ target: step.target, ...captured });
                latestPicture = captured.picture;
                latestTree = captured.tree;
            }
        }
        if (!hasEngine) keep(engineCache, partial => {
            run('cp', ['-r', engineFolder, join(partial, 'engine')]);
            return join(partial, 'engine');
        });
        return { engine: spawnedOn, isStill, tree, ...(clicked.length > 0 ? { clicks: clicked, open: clicked[0] } : {}) };
    } finally {
        process.off('exit', remove);
        remove();
    }
}

/**
 * Finds the Claude Code build that one app release downloads for itself, running the app once when the cache has none.
 *
 * Every release then runs this build with the network closed, so only the app differs between pictures.
 */
export async function engineFor(release, mod) {
    const engineCache = join(CACHE, `engine-${release.version}`);
    if (existsSync(engineCache)) return engineCache;
    await capture({ app: unpack(release), engineCache, mod, calls: [], picture: join(CACHE, 'engine-window.png') });
    return engineCache;
}

/** Reads a saved window as red, green and blue bytes. */
export function readPicture(picture) {
    return { ...SCREEN, pixels: run('convert', [picture, '-depth', '8', 'rgb:-']) };
}
