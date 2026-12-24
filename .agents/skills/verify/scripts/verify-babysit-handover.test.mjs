import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { copyFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { delimiter, dirname, join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const REPOSITORY = join(dirname(fileURLToPath(import.meta.url)), '..', '..', '..', '..');
const DRIVER_PATH = ['.agents', 'skills', 'verify', 'scripts', 'verify-babysit-handover.mjs'];
const HOOKS_PATH = ['packages', 'claude-dev-env', 'hooks', 'hooks.json'];
const SKIP_ON_WINDOWS = { skip: process.platform === 'win32' && 'the stand-in claude is a shell script' };

/** Copies the driver and the hooks it reads into a checkout whose path the driver accepts. */
function copyCheckout(checkout) {
    for (const parts of [DRIVER_PATH, HOOKS_PATH]) {
        mkdirSync(join(checkout, ...parts.slice(0, -1)), { recursive: true });
        copyFileSync(join(REPOSITORY, ...parts), join(checkout, ...parts));
    }
    return join(checkout, ...DRIVER_PATH);
}

/** Runs the driver against a stand-in claude with the given sign-in exit code and session output. */
function runDriver(command, { signInExitCode = 0, sessionOutput = '', temporaryName = 'tmp' } = {}) {
    const sandbox = mkdtempSync(join(tmpdir(), 'babysit-handover-test-'));
    try {
        const programs = join(sandbox, 'bin');
        const temporary = join(sandbox, temporaryName);
        const signInFolder = join(sandbox, 'sign-in-folder');
        mkdirSync(programs);
        mkdirSync(temporary);
        const signInToken = join(sandbox, 'sign-in-token');
        const output = join(sandbox, 'session-output');
        writeFileSync(output, sessionOutput);
        writeFileSync(join(programs, 'claude'), `#!/bin/sh\ncase "$*" in\n*"auth status"*) pwd > "${signInFolder}"; printf %s "$CLAUDE_CODE_OAUTH_TOKEN" > "${signInToken}"; exit ${signInExitCode} ;;\n"-p "*) cat > /dev/null; cat "${output}"; exit 1 ;;\nesac\necho stand-in\n`, { mode: 0o755 });
        const doctor = spawnSync(process.execPath, [copyCheckout(join(sandbox, 'checkout')), command], {
            encoding: 'utf8',
            env: { ...process.env, PATH: `${programs}${delimiter}${process.env.PATH}`, TMPDIR: temporary, CLAUDE_CODE_OAUTH_TOKEN: 'another-account' },
        });
        const folder = existsSync(signInFolder) ? readFileSync(signInFolder, 'utf8').trim() : '';
        const evidence = /^Evidence: (.+)$/m.exec(doctor.stdout)?.[1];
        const events = evidence ? readFileSync(join(evidence, 'plain-events.jsonl'), 'utf8').split('\n').map(line => JSON.parse(line)) : [];
        const token = existsSync(signInToken) ? readFileSync(signInToken, 'utf8') : null;
        return { doctor, events, token, folder, temporary: realpathSync(temporary), isFolderLeft: folder !== '' && existsSync(folder) };
    } finally {
        rmSync(sandbox, { recursive: true, force: true });
    }
}

test('doctor is not ready when claude is signed out', SKIP_ON_WINDOWS, () => {
    const { doctor } = runDriver('doctor', { signInExitCode: 1 });

    assert.equal(doctor.status, 1);
    assert.match(doctor.stdout, /FAIL claude signed in/);
});

test('doctor checks sign-in from a private folder and removes it', SKIP_ON_WINDOWS, () => {
    const { doctor, folder, temporary, isFolderLeft } = runDriver('doctor');

    assert.equal(doctor.status, 0, doctor.stdout);
    assert.match(folder, /babysit-handover-doctor-/);
    assert.equal(dirname(folder), temporary);
    assert.equal(isFolderLeft, false);
});

test('a failed session keeps a last event that has no newline', SKIP_ON_WINDOWS, () => {
    const { events } = runDriver('run', { sessionOutput: '{"type":"system"}\n{"type":"result"}' });

    assert.deepEqual(events, [{ type: 'system' }, { type: 'result' }]);
});

test('a failed session keeps the text of a cut-off event', SKIP_ON_WINDOWS, () => {
    const { events } = runDriver('run', { sessionOutput: '{"type":"system"}\n{"type":"res' });

    assert.deepEqual(events, [{ type: 'system' }, { type: 'unparsed', line: '{"type":"res' }]);
});

test('doctor keeps another account token away from claude', SKIP_ON_WINDOWS, () => {
    const { token } = runDriver('doctor');

    assert.equal(token, '');
});

test('doctor is not ready with a temporary folder path that holds a backslash', SKIP_ON_WINDOWS, () => {
    const { doctor } = runDriver('doctor', { temporaryName: 't\\mp' });

    assert.equal(doctor.status, 1);
    assert.match(doctor.stdout, /FAIL checkout and temp paths are shell safe/);
});

test('doctor is ready with accented letters and plain marks in the temporary folder path', SKIP_ON_WINDOWS, () => {
    const { doctor } = runDriver('doctor', { temporaryName: 'Jos\u00e9+a@b' });

    assert.equal(doctor.status, 0, doctor.stdout);
});
