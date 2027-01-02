import { test } from 'node:test';
import { strict as assert } from 'node:assert';
import { spawn, spawnSync } from 'node:child_process';
import { once } from 'node:events';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

import { installLockPath } from './install-lock.mjs';
import { FAULT_PHASES, INSTALL_FAULT_ENV } from './install-transaction.mjs';

const WAITING_LINE_PATTERN = /Waiting for another claude-dev-env run \(process (\d+)\)/;

/** A run that holds the root for a moment, with file steps slow enough for two runs to meet between them. */
const HOLDING_RUN = `
import fs from 'node:fs';
import { syncBuiltinESMExports } from 'node:module';
const [managedRoot, waitMilliseconds, logPath, runIndex] = process.argv.slice(1);
const pause = milliseconds => Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, milliseconds);
for (const [name, before, after] of [['renameSync', 200 + runIndex * 100, 300], ['readdirSync', 0, 50]]) {
    const original = fs[name];
    fs[name] = (...allArguments) => {
        pause(before);
        const outcome = original(...allArguments);
        pause(after);
        return outcome;
    };
}
syncBuiltinESMExports();
const { holdInstallLock } = await import(${JSON.stringify(new URL('./install-lock.mjs', import.meta.url))});
holdInstallLock(managedRoot, Number(waitMilliseconds));
fs.appendFileSync(logPath, 'start ');
pause(300);
fs.appendFileSync(logPath, 'end ');
`;

function temporaryFolder(context) {
    const folder = mkdtempSync(join(tmpdir(), 'cde-install-lock-'));
    context.after(() => rmSync(folder, { recursive: true, force: true }));
    return folder;
}

function lockNames(managedRoot) {
    return readdirSync(managedRoot).filter(eachName => eachName.endsWith('.lock'));
}

async function finishRun(allArguments, extraEnvironment = {}, onWaiting = () => {}) {
    const run = spawn(process.execPath, allArguments, { env: { ...process.env, ...extraEnvironment } });
    let printedText = '';
    for (const eachStream of [run.stdout, run.stderr]) {
        eachStream.on('data', chunk => {
            printedText += chunk;
            if (WAITING_LINE_PATTERN.test(printedText)) onWaiting();
        });
    }
    const [exitCode] = await once(run, 'close');
    return { exitCode, printedText };
}

const finishHoldingRun = (...allRunArguments) => finishRun(['--input-type=module', '-e', HOLDING_RUN, ...allRunArguments]);

function finishInstaller(homeDirectory, extraArguments, extraEnvironment, onWaiting) {
    return finishRun([fileURLToPath(new URL('./install.mjs', import.meta.url)), ...extraArguments], {
        CLAUDE_CONFIG_DIR: undefined,
        LLM_SETTINGS_PROFILES_ROOT: undefined,
        ...Object.fromEntries(
            ['PSTACK', 'DEEPSTACK', 'PELE', 'USAGE_WRAPUP', 'SUBAGENT_MODELS', 'SECURITY_GUIDANCE', 'IBELICK_SKILLS', 'SESSION_STRIP', 'STANDING_RULES']
                .map(eachName => [`CDE_INSTALL_${eachName}`, '0']),
        ),
        HOME: homeDirectory,
        USERPROFILE: homeDirectory,
        GIT_CONFIG_GLOBAL: join(homeDirectory, '.gitconfig'),
        CODEX_HOME: join(homeDirectory, '.codex'),
        ...extraEnvironment,
    }, onWaiting);
}

/** List the installed files that are gone, or return null when no install is recorded. */
function missingInstalledFiles(homeDirectory) {
    const manifestPath = join(homeDirectory, '.claude', '.claude-dev-env-manifest.json');
    if (!existsSync(manifestPath)) return null;
    return JSON.parse(readFileSync(manifestPath, 'utf8')).files.filter(eachPath => !existsSync(eachPath));
}

test('runs that meet at leftover locks clear them and hold the root one at a time', async (context) => {
    const managedRoot = temporaryFolder(context);
    const logPath = join(managedRoot, 'log');
    writeFileSync(installLockPath(managedRoot, spawnSync(process.execPath, ['-e', '']).pid), '');
    writeFileSync(installLockPath(managedRoot, process.pid, 0), '');

    await Promise.all([0, 1, 2, 3].map(eachIndex => finishHoldingRun(managedRoot, 60000, logPath, eachIndex)));

    assert.equal(readFileSync(logPath, 'utf8'), 'start end '.repeat(4));
    assert.deepEqual(lockNames(managedRoot), []);
});

test('a run whose wait runs out names the run in its way and leaves that lock', async (context) => {
    const managedRoot = temporaryFolder(context);
    writeFileSync(installLockPath(managedRoot, process.pid), '');
    const allNamesBefore = readdirSync(managedRoot);

    const { exitCode, printedText } = await finishHoldingRun(managedRoot, 300, join(managedRoot, 'log'));

    assert.equal(exitCode, 1, printedText);
    assert.match(printedText, new RegExp(`ERROR: another claude-dev-env run \\(process ${process.pid}\\)`));
    assert.deepEqual(readdirSync(managedRoot), allNamesBefore);
});

test('an install and an uninstall each wait while another run holds the home, then go ahead', async (context) => {
    const homeDirectory = temporaryFolder(context);
    const claudeDirectory = join(homeDirectory, '.claude');
    mkdirSync(claudeDirectory);
    for (const [eachArguments, missingBefore, missingAfter] of [[[], null, []], [['--uninstall'], [], null]]) {
        const holder = spawn(process.execPath, ['-e', 'setInterval(() => {}, 1000)'], { stdio: 'ignore' });
        context.after(() => holder.kill());
        writeFileSync(installLockPath(claudeDirectory, holder.pid), '');
        let missingWhileHeld = 'the run never waited';

        const { exitCode, printedText } = await finishInstaller(homeDirectory, eachArguments, {}, () => {
            if (!holder.killed) missingWhileHeld = missingInstalledFiles(homeDirectory);
            holder.kill();
        });

        assert.deepEqual(missingWhileHeld, missingBefore, printedText);
        assert.equal(WAITING_LINE_PATTERN.exec(printedText)[1], String(holder.pid));
        assert.equal(exitCode, 0, printedText);
        assert.deepEqual(missingInstalledFiles(homeDirectory), missingAfter, printedText);
        assert.deepEqual(lockNames(claudeDirectory), []);
    }
});

test('a run that fails beside a finished install leaves that install whole', async (context) => {
    const homeDirectory = temporaryFolder(context);

    const [finishedRun, failedRun] = await Promise.all([
        finishInstaller(homeDirectory, []),
        finishInstaller(homeDirectory, [], { [INSTALL_FAULT_ENV]: FAULT_PHASES.AFTER_MANIFEST_WRITE }),
    ]);

    assert.equal(finishedRun.exitCode, 0, finishedRun.printedText);
    assert.equal(failedRun.exitCode, 1, failedRun.printedText);
    assert.deepEqual(missingInstalledFiles(homeDirectory), [], failedRun.printedText);
    assert.ok(existsSync(join(homeDirectory, '.claude', 'settings.json')));
    assert.deepEqual(lockNames(join(homeDirectory, '.claude')), []);
});

test('a home whose managed root is a file gets the plain refusal', async (context) => {
    const homeDirectory = temporaryFolder(context);
    writeFileSync(join(homeDirectory, '.claude'), '');

    const installRun = await finishInstaller(homeDirectory, []);
    const uninstallRun = await finishInstaller(homeDirectory, ['--uninstall']);

    assert.match(installRun.printedText, /ERROR: install managed root is not a directory/);
    assert.match(uninstallRun.printedText, /Nothing to uninstall/);
});
