import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { delimiter, dirname, join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const DRIVER = join(dirname(fileURLToPath(import.meta.url)), 'verify-babysit-handover.mjs');
const SKIP_ON_WINDOWS = { skip: process.platform === 'win32' && 'the stand-in claude is a shell script' };

/** Runs doctor against a stand-in claude whose sign-in check exits with the given code. */
function runDoctor(signInExitCode) {
    const sandbox = mkdtempSync(join(tmpdir(), 'babysit-handover-test-'));
    try {
        const programs = join(sandbox, 'bin');
        const temporary = join(sandbox, 'tmp');
        const signInFolder = join(sandbox, 'sign-in-folder');
        mkdirSync(programs);
        mkdirSync(temporary);
        writeFileSync(join(programs, 'claude'), `#!/bin/sh\ncase "$*" in\n*"auth status"*) pwd > "${signInFolder}"; exit ${signInExitCode} ;;\nesac\necho stand-in\n`, { mode: 0o755 });
        const doctor = spawnSync(process.execPath, [DRIVER, 'doctor'], {
            encoding: 'utf8',
            env: { ...process.env, PATH: `${programs}${delimiter}${process.env.PATH}`, TMPDIR: temporary },
        });
        const folder = existsSync(signInFolder) ? readFileSync(signInFolder, 'utf8').trim() : '';
        return { doctor, folder, temporary: realpathSync(temporary), isFolderLeft: folder !== '' && existsSync(folder) };
    } finally {
        rmSync(sandbox, { recursive: true, force: true });
    }
}

test('doctor is not ready when claude is signed out', SKIP_ON_WINDOWS, () => {
    const { doctor } = runDoctor(1);

    assert.equal(doctor.status, 1);
    assert.match(doctor.stdout, /FAIL claude signed in/);
});

test('doctor checks sign-in from a private folder and removes it', SKIP_ON_WINDOWS, () => {
    const { doctor, folder, temporary, isFolderLeft } = runDoctor(0);

    assert.equal(doctor.status, 0, doctor.stdout);
    assert.match(folder, /babysit-handover-doctor-/);
    assert.equal(dirname(folder), temporary);
    assert.equal(isFolderLeft, false);
});
