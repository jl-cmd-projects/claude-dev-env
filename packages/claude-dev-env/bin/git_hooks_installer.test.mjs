import { test } from 'node:test';
import { strict as assert } from 'node:assert';
import { copyFileSync, mkdtempSync, rmSync, existsSync, readFileSync, mkdirSync, statSync, symlinkSync, writeFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { execFileSync, spawnSync } from 'node:child_process';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import {
    writeGitHookShim,
    writeAllGitHookShims,
    configureGlobalGitHooksPath,
    GIT_HOOKS_OPT_OUT_FLAG,
    KNOWN_GIT_HOOK_NAMES,
    renameSyncRetryingWhileBusy,
    shouldInstallGitHooks,
} from './git_hooks_installer.mjs';


function makeTemporaryGitHooksDirectory() {
    const temporaryRoot = mkdtempSync(join(tmpdir(), 'cdev-git-hooks-test-'));
    const gitHooksDirectory = join(temporaryRoot, 'git-hooks');
    mkdirSync(gitHooksDirectory, { recursive: true });
    return { temporaryRoot, gitHooksDirectory };
}


test('writeGitHookShim creates a file with the git-native name and imports the matching module', () => {
    const { temporaryRoot, gitHooksDirectory } = makeTemporaryGitHooksDirectory();
    try {
        const shimPath = writeGitHookShim({
            gitHooksDirectory,
            gitNativeHookName: 'pre-commit',
            pythonModuleName: 'pre_commit',
        });
        assert.equal(shimPath, join(gitHooksDirectory, 'pre-commit'));
        assert.ok(existsSync(shimPath));
        const shimContent = readFileSync(shimPath, 'utf8');
        assert.ok(shimContent.startsWith('#!/usr/bin/env python3\n'));
        assert.match(shimContent, /import\s+pre_commit/);
        assert.match(shimContent, /pre_commit\.main\(\)/);
    } finally {
        rmSync(temporaryRoot, { recursive: true, force: true });
    }
});


test('writeAllGitHookShims creates one shim per known hook name', () => {
    const { temporaryRoot, gitHooksDirectory } = makeTemporaryGitHooksDirectory();
    try {
        const createdShimPaths = writeAllGitHookShims({ gitHooksDirectory });
        assert.equal(createdShimPaths.length, KNOWN_GIT_HOOK_NAMES.length);
        for (const gitNativeHookName of KNOWN_GIT_HOOK_NAMES) {
            const expectedShimPath = join(gitHooksDirectory, gitNativeHookName);
            assert.ok(
                existsSync(expectedShimPath),
                `missing shim at ${expectedShimPath}`,
            );
        }
    } finally {
        rmSync(temporaryRoot, { recursive: true, force: true });
    }
});


test('known git hooks include post-commit for current-head notices', () => {
    assert.deepEqual(KNOWN_GIT_HOOK_NAMES, ['pre-commit', 'pre-push', 'post-commit']);
});


test('writeAllGitHookShims creates the post-commit shim', () => {
    const { temporaryRoot, gitHooksDirectory } = makeTemporaryGitHooksDirectory();
    try {
        writeAllGitHookShims({ gitHooksDirectory });
        assert.equal(existsSync(join(gitHooksDirectory, 'post-commit')), true);
    } finally {
        rmSync(temporaryRoot, { recursive: true, force: true });
    }
});


test('configureGlobalGitHooksPath sets the path when nothing is currently configured', () => {
    const commandsRun = [];
    const gitConfigReaderReturningEmpty = () => '';
    const gitConfigWriter = (value) => {
        commandsRun.push(['set', value]);
    };

    const result = configureGlobalGitHooksPath({
        targetGitHooksDirectory: '/home/example/.claude/hooks/git-hooks',
        readCurrentHooksPath: gitConfigReaderReturningEmpty,
        writeHooksPath: gitConfigWriter,
    });

    assert.equal(result.action, 'set');
    assert.deepEqual(commandsRun, [['set', '/home/example/.claude/hooks/git-hooks']]);
});


test('configureGlobalGitHooksPath reports already-set when the current value matches the target', () => {
    const commandsRun = [];
    const gitConfigReaderReturningOurPath = () => '/home/example/.claude/hooks/git-hooks';
    const gitConfigWriter = (value) => {
        commandsRun.push(['set', value]);
    };

    const result = configureGlobalGitHooksPath({
        targetGitHooksDirectory: '/home/example/.claude/hooks/git-hooks',
        readCurrentHooksPath: gitConfigReaderReturningOurPath,
        writeHooksPath: gitConfigWriter,
    });

    assert.equal(result.action, 'already-set');
    assert.deepEqual(commandsRun, []);
});


test('configureGlobalGitHooksPath skips and reports reason when a foreign path is already configured', () => {
    const commandsRun = [];
    const gitConfigReaderReturningHuskyPath = () => '/home/example/project/.husky';
    const gitConfigWriter = (value) => {
        commandsRun.push(['set', value]);
    };

    const result = configureGlobalGitHooksPath({
        targetGitHooksDirectory: '/home/example/.claude/hooks/git-hooks',
        readCurrentHooksPath: gitConfigReaderReturningHuskyPath,
        writeHooksPath: gitConfigWriter,
    });

    assert.equal(result.action, 'skip');
    assert.match(result.reason, /\.husky/);
    assert.deepEqual(commandsRun, []);
});


test('configureGlobalGitHooksPath normalizes trailing whitespace before comparing current to target', () => {
    const gitConfigReaderReturningOurPathWithNewline = () => '/home/example/.claude/hooks/git-hooks\n';
    const gitConfigWriter = () => {};

    const result = configureGlobalGitHooksPath({
        targetGitHooksDirectory: '/home/example/.claude/hooks/git-hooks',
        readCurrentHooksPath: gitConfigReaderReturningOurPathWithNewline,
        writeHooksPath: gitConfigWriter,
    });

    assert.equal(result.action, 'already-set');
});


test('configureGlobalGitHooksPath detects already-set when target has Windows backslashes and stored value has forward slashes', () => {
    const commandsRun = [];
    const gitConfigReaderReturningForwardSlashPath = () => 'C:/Users/example/.claude/hooks/git-hooks';
    const gitConfigWriter = (value) => {
        commandsRun.push(value);
    };

    const result = configureGlobalGitHooksPath({
        targetGitHooksDirectory: 'C:\\Users\\example\\.claude\\hooks\\git-hooks',
        readCurrentHooksPath: gitConfigReaderReturningForwardSlashPath,
        writeHooksPath: gitConfigWriter,
    });

    assert.equal(result.action, 'already-set');
    assert.deepEqual(commandsRun, []);
});


test('configureGlobalGitHooksPath writes forward-slash path when setting on Windows', () => {
    const writtenPaths = [];
    const gitConfigReaderReturningEmpty = () => '';
    const gitConfigWriter = (value) => {
        writtenPaths.push(value);
    };

    configureGlobalGitHooksPath({
        targetGitHooksDirectory: 'C:\\Users\\example\\.claude\\hooks\\git-hooks',
        readCurrentHooksPath: gitConfigReaderReturningEmpty,
        writeHooksPath: gitConfigWriter,
    });

    assert.deepEqual(writtenPaths, ['C:/Users/example/.claude/hooks/git-hooks']);
});


test('writeGitHookShim output is executable on POSIX (mode includes user-execute bit)', () => {
    if (process.platform === 'win32') {
        return;
    }
    const { temporaryRoot, gitHooksDirectory } = makeTemporaryGitHooksDirectory();
    try {
        const shimPath = writeGitHookShim({
            gitHooksDirectory,
            gitNativeHookName: 'pre-commit',
            pythonModuleName: 'pre_commit',
        });
        const stats = statSync(shimPath);
        const userExecuteBit = 0o100;
        assert.ok((stats.mode & userExecuteBit) !== 0, 'shim missing user-execute bit');
    } finally {
        rmSync(temporaryRoot, { recursive: true, force: true });
    }
});

test('a native Git shim forwards the selected Python interpreter on each fallback path', { skip: process.platform === 'win32' }, t => {
    const { temporaryRoot, gitHooksDirectory } = makeTemporaryGitHooksDirectory();
    t.after(() => rmSync(temporaryRoot, { recursive: true, force: true }));
    const binary = join(temporaryRoot, 'cde-hooks');
    writeFileSync(binary, '#!/bin/sh\nif [ "${CDE_TEST_NATIVE_FALLBACK:-}" ]; then\n  python=$4\n  shim=$6\n  shift 7\n  exec "$python" "$shim" "$@"\nfi\nprintf "native"\n', { mode: 0o755 });
    const pythonExecutable = join(temporaryRoot, `selected 'python' "launcher" \\`);
    writeFileSync(pythonExecutable, '#!/bin/sh\nprintf "selected interpreter\\n"\nif [ "$1" = -3 ]; then printf "prefix -3\\n"; shift; fi\nexec python3 "$@"\n', { mode: 0o755 });
    const digest = createHash('sha256').update(readFileSync(binary)).digest('hex');
    copyFileSync(new URL('../hooks/managed_native_hook_launcher.sh', import.meta.url), join(temporaryRoot, 'managed_native_hook_launcher.sh'));
    const writeShim = (prefixArguments) => writeGitHookShim({
        gitHooksDirectory,
        gitNativeHookName: 'pre-commit',
        pythonModuleName: 'pre_commit',
        nativeHookBinary: { path: binary, digest },
        python: { file: pythonExecutable, prefixArguments },
    });
    writeFileSync(join(gitHooksDirectory, 'pre_commit.py'), 'import sys\n\ndef main():\n    print(*sys.argv[1:])\n');
    const run = (shim, target, nativeFallback = '') => spawnSync(shim, ['Git argument'], {
        encoding: 'utf8',
        env: { ...process.env, CLAUDE_VERIFICATION_TARGET_REPOSITORY: target, CDE_TEST_NATIVE_FALLBACK: nativeFallback },
    });
    for (const prefixArguments of [[], ['-3']]) {
        const shim = writeShim(prefixArguments);
        const expectedOutput = prefixArguments.length === 0
            ? 'selected interpreter\nGit argument\n'
            : 'selected interpreter\nprefix -3\nGit argument\n';
        const native = run(shim, '');
        assert.equal(native.status, 0, native.stderr);
        assert.equal(native.stdout, 'native');
        const targeted = run(shim, 'owner/repository');
        assert.equal(targeted.status, 0, targeted.stderr);
        assert.equal(targeted.stdout, expectedOutput);
        const nativeFallback = run(shim, '', '1');
        assert.equal(nativeFallback.status, 0, nativeFallback.stderr);
        assert.equal(nativeFallback.stdout, expectedOutput);
    }
    const shim = writeShim(['-3']);
    rmSync(binary);
    const missingBinary = run(shim, '');
    assert.equal(missingBinary.status, 0, missingBinary.stderr);
    assert.equal(missingBinary.stdout, 'selected interpreter\nprefix -3\nGit argument\n');
});


test('writeGitHookShim rejects hooks directory that is a symlink (loopP5c-5)', () => {
    if (process.platform === 'win32') {
        return;
    }
    const temporaryRoot = mkdtempSync(join(tmpdir(), 'cdev-git-hooks-test-'));
    try {
        const realDirectory = join(temporaryRoot, 'real-hooks');
        const symlinkPath = join(temporaryRoot, 'symlink-hooks');
        mkdirSync(realDirectory, { recursive: true });
        symlinkSync(realDirectory, symlinkPath);
        assert.throws(
            () => writeGitHookShim({
                gitHooksDirectory: symlinkPath,
                gitNativeHookName: 'pre-commit',
                pythonModuleName: 'pre_commit',
            }),
            (err) => err.message.includes('symlink'),
        );
    } finally {
        rmSync(temporaryRoot, { recursive: true, force: true });
    }
});


test('generated advisory shims keep temporary Git commit and push available after module failure', () => {
    const { temporaryRoot, gitHooksDirectory } = makeTemporaryGitHooksDirectory();
    const repositoryRoot = join(temporaryRoot, 'repository');
    const bareRepositoryRoot = join(temporaryRoot, 'remote.git');
    const targetRemote = 'https://github.com/example-owner/example-repo.git';
    try {
        writeFileSync(
            join(gitHooksDirectory, 'broken_advisory.py'),
            'def main():\n    raise RuntimeError("advisory failure")\n',
        );
        writeGitHookShim({
            gitHooksDirectory,
            gitNativeHookName: 'pre-commit',
            pythonModuleName: 'broken_advisory',
        });
        writeGitHookShim({
            gitHooksDirectory,
            gitNativeHookName: 'pre-push',
            pythonModuleName: 'broken_advisory',
        });
        mkdirSync(repositoryRoot);
        execFileSync('git', ['init', '--initial-branch=main', '--quiet'], { cwd: repositoryRoot });
        execFileSync('git', ['config', 'user.email', 'test@example.invalid'], { cwd: repositoryRoot });
        execFileSync('git', ['config', 'user.name', 'Verification Test'], { cwd: repositoryRoot });
        execFileSync('git', ['config', 'core.hooksPath', gitHooksDirectory], { cwd: repositoryRoot });
        writeFileSync(join(repositoryRoot, 'README.md'), 'check\n');
        execFileSync('git', ['add', 'README.md'], { cwd: repositoryRoot });

        const commitResult = spawnSync('git', ['commit', '-m', 'initial'], {
            cwd: repositoryRoot,
            encoding: 'utf8',
        });
        assert.equal(commitResult.status, 0);
        assert.match(commitResult.stderr, /advisory hook broken_advisory failed: advisory failure/);

        execFileSync('git', ['init', '--bare', '--quiet', bareRepositoryRoot], { cwd: temporaryRoot });
        execFileSync('git', ['remote', 'add', 'origin', targetRemote], { cwd: repositoryRoot });
        execFileSync('git', ['config', `url.${bareRepositoryRoot}.insteadOf`, targetRemote], {
            cwd: repositoryRoot,
        });
        const pushResult = spawnSync('git', ['push', 'origin', 'main'], {
            cwd: repositoryRoot,
            encoding: 'utf8',
        });
        assert.equal(pushResult.status, 0);
        assert.match(pushResult.stderr, /advisory hook broken_advisory failed: advisory failure/);
    } finally {
        rmSync(temporaryRoot, { recursive: true, force: true });
    }
});


test('generated advisory shim turns a nonzero module return into a success with a warning', () => {
    const { temporaryRoot, gitHooksDirectory } = makeTemporaryGitHooksDirectory();
    try {
        writeFileSync(
            join(gitHooksDirectory, 'nonzero_advisory.py'),
            'def main():\n    return 1\n',
        );
        const shimPath = writeGitHookShim({
            gitHooksDirectory,
            gitNativeHookName: 'pre-commit',
            pythonModuleName: 'nonzero_advisory',
        });
        const shimResult = spawnSync('python', [shimPath], {
            encoding: 'utf8',
        });
        assert.equal(shimResult.status, 0);
        assert.match(shimResult.stderr, /advisory hook nonzero_advisory returned non-zero: 1/);
    } finally {
        rmSync(temporaryRoot, { recursive: true, force: true });
    }
});


function runGeneratedAdvisoryModule(pythonModuleName, moduleSource) {
    const { temporaryRoot, gitHooksDirectory } = makeTemporaryGitHooksDirectory();
    try {
        if (moduleSource !== null) {
            writeFileSync(join(gitHooksDirectory, pythonModuleName + '.py'), moduleSource);
        }
        const shimPath = writeGitHookShim({
            gitHooksDirectory,
            gitNativeHookName: 'pre-commit',
            pythonModuleName,
        });
        return spawnSync('python', [shimPath], {
            encoding: 'utf8',
        });
    } finally {
        rmSync(temporaryRoot, { recursive: true, force: true });
    }
}


test('generated advisory shim reports a missing module and succeeds', () => {
    const shimResult = runGeneratedAdvisoryModule('missing_advisory', null);
    assert.equal(shimResult.status, 0);
    assert.match(shimResult.stderr, /advisory hook missing_advisory failed: No module named/);
});


test('generated advisory shim reports a syntax error and succeeds', () => {
    const shimResult = runGeneratedAdvisoryModule(
        'broken_syntax',
        'def main(:\n    return 1\n',
    );
    assert.equal(shimResult.status, 0);
    assert.match(shimResult.stderr, /advisory hook broken_syntax failed:/);
});


test('generated advisory shim reports ordinary SystemExit and succeeds', () => {
    const shimResult = runGeneratedAdvisoryModule(
        'ordinary_exit',
        'def main():\n    raise SystemExit(1)\n',
    );
    assert.equal(shimResult.status, 0);
    assert.match(shimResult.stderr, /advisory hook ordinary_exit failed: 1/);
});


test('generated advisory shim treats successful SystemExit as silent success', () => {
    for (const [pythonModuleName, moduleSource] of [
        ['zero_exit', 'def main():\n    raise SystemExit(0)\n'],
        ['empty_exit', 'def main():\n    raise SystemExit()\n'],
    ]) {
        const shimResult = runGeneratedAdvisoryModule(pythonModuleName, moduleSource);
        assert.equal(shimResult.status, 0);
        assert.equal(shimResult.stderr, '');
    }
});


test('generated advisory shim preserves cancellation SystemExit 130', () => {
    const shimResult = runGeneratedAdvisoryModule(
        'cancelled_exit',
        'def main():\n    raise SystemExit(130)\n',
    );
    assert.equal(shimResult.status, 130);
    assert.doesNotMatch(shimResult.stderr, /advisory hook cancelled_exit/);
});


test('generated advisory shim preserves KeyboardInterrupt cancellation', () => {
    const shimResult = runGeneratedAdvisoryModule(
        'keyboard_cancel',
        'def main():\n    raise KeyboardInterrupt()\n',
    );
    assert.notEqual(shimResult.status, 0);
    assert.match(shimResult.stderr, /KeyboardInterrupt/);
});


test('renameSyncRetryingWhileBusy should move the file over the destination', () => {
    const { temporaryRoot, gitHooksDirectory } = makeTemporaryGitHooksDirectory();
    try {
        const sourcePath = join(gitHooksDirectory, 'next.tmp');
        const destinationPath = join(gitHooksDirectory, 'current');
        writeFileSync(sourcePath, 'next');
        writeFileSync(destinationPath, 'prior');

        renameSyncRetryingWhileBusy(sourcePath, destinationPath);

        assert.equal(readFileSync(destinationPath, 'utf8'), 'next');
        assert.equal(existsSync(sourcePath), false);
    } finally {
        rmSync(temporaryRoot, { recursive: true, force: true });
    }
});


test('renameSyncRetryingWhileBusy should throw a missing source error without retrying it away', () => {
    const { temporaryRoot, gitHooksDirectory } = makeTemporaryGitHooksDirectory();
    try {
        const destinationPath = join(gitHooksDirectory, 'current');
        writeFileSync(destinationPath, 'prior');

        assert.throws(
            () => renameSyncRetryingWhileBusy(join(gitHooksDirectory, 'missing.tmp'), destinationPath),
            (error) => error.code === 'ENOENT',
        );
        assert.equal(readFileSync(destinationPath, 'utf8'), 'prior');
    } finally {
        rmSync(temporaryRoot, { recursive: true, force: true });
    }
});


test('the git hooks opt-out flag is --no-git-hooks', () => {
    assert.equal(GIT_HOOKS_OPT_OUT_FLAG, '--no-git-hooks');
});


test('shouldInstallGitHooks is true without the opt-out flag', () => {
    assert.equal(shouldInstallGitHooks([]), true);
    assert.equal(shouldInstallGitHooks(['--only', 'core', '--no-pstack']), true);
});


test('shouldInstallGitHooks is false when the opt-out flag is present', () => {
    assert.equal(shouldInstallGitHooks(['--no-git-hooks']), false);
    assert.equal(shouldInstallGitHooks(['--only', 'core', '--no-git-hooks']), false);
});
