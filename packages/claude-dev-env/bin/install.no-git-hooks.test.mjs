import { test } from 'node:test';
import { strict as assert } from 'node:assert';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { execFileSync, spawnSync } from 'node:child_process';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

import { FAULT_PHASES, INSTALL_FAULT_ENV } from './install-transaction.mjs';
import '../tests/standing-rules-off.mjs';

const THIS_DIRECTORY = dirname(fileURLToPath(import.meta.url));
const INSTALLER_PATH = join(THIS_DIRECTORY, 'install.mjs');
const NO_GIT_HOOKS_FLAG = '--no-git-hooks';
const INSTALLED_SHIM_NAMES = ['pre-commit', 'pre-push', 'post-commit'];

function makeSandboxHome() {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-no-git-hooks-'));
    writeFileSync(join(homeDirectory, '.gitconfig'), '');
    return homeDirectory;
}

function runInstaller(homeDirectory, extraArguments, faultPhase = null, environmentOverrides = {}) {
    const childEnvironment = {
        ...process.env,
        CLAUDE_CONFIG_DIR: undefined,
        LLM_SETTINGS_PROFILES_ROOT: undefined,
        CDE_INSTALL_PSTACK: '0',
        CDE_INSTALL_DEEPSTACK: '0',
        CDE_INSTALL_PELE: '0',
        CDE_INSTALL_USAGE_WRAPUP: '0',
        CDE_INSTALL_SUBAGENT_MODELS: '0',
        CDE_INSTALL_SECURITY_GUIDANCE: '0',
        CDE_INSTALL_IBELICK_SKILLS: '0',
        CDE_INSTALL_SESSION_STRIP: '0',
        HOME: homeDirectory,
        USERPROFILE: homeDirectory,
        GIT_CONFIG_GLOBAL: join(homeDirectory, '.gitconfig'),
        CODEX_HOME: join(homeDirectory, '.codex'),
        ...environmentOverrides,
    };
    if (faultPhase) {
        childEnvironment[INSTALL_FAULT_ENV] = faultPhase;
    } else {
        delete childEnvironment[INSTALL_FAULT_ENV];
    }
    return spawnSync(process.execPath, [INSTALLER_PATH, ...extraArguments], {
        cwd: THIS_DIRECTORY,
        encoding: 'utf8',
        env: childEnvironment,
    });
}

function readSandboxHooksPath(homeDirectory) {
    try {
        return execFileSync(
            'git',
            ['config', '--file', join(homeDirectory, '.gitconfig'), '--get', 'core.hooksPath'],
            { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] },
        ).trim();
    } catch (readError) {
        if (readError.status === 1) {
            return null;
        }
        throw readError;
    }
}

function setSandboxHooksPath(homeDirectory, hooksPath) {
    execFileSync(
        'git',
        ['config', '--file', join(homeDirectory, '.gitconfig'), 'core.hooksPath', hooksPath],
        { stdio: 'ignore' },
    );
}

function shimPathsIn(homeDirectory) {
    return INSTALLED_SHIM_NAMES.map(
        (shimName) => join(homeDirectory, '.claude', 'hooks', 'git-hooks', shimName),
    );
}

function combinedOutput(installerRun) {
    return `${installerRun.stdout}${installerRun.stderr}`;
}

function withSandboxHome(testBody) {
    const homeDirectory = makeSandboxHome();
    try {
        testBody(homeDirectory);
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
}

test('an install without the flag writes the git hook shims and sets core.hooksPath', () => {
    withSandboxHome((homeDirectory) => {
        const installerRun = runInstaller(homeDirectory, ['--only', 'core']);

        assert.equal(installerRun.status, 0, combinedOutput(installerRun));
        for (const eachShimPath of shimPathsIn(homeDirectory)) {
            assert.equal(existsSync(eachShimPath), true, `${eachShimPath} should exist`);
        }
        assert.match(
            readSandboxHooksPath(homeDirectory),
            /\.claude\/hooks\/git-hooks$/,
        );
        if (process.platform === 'win32') {
            const preCommitShim = readFileSync(shimPathsIn(homeDirectory)[0], 'utf8');
            assert.doesNotMatch(preCommitShim, /^#!\/usr\/bin\/env python3\n|'python3' "\$0"/);
        }
        assert.doesNotMatch(combinedOutput(installerRun), /left out/i);
    });
});

for (const pythonCommand of ['python', 'py -3', 'aliased py -3']) {
    const skip = process.platform === 'win32' || (pythonCommand === 'aliased py -3' && !existsSync('/bin/bash'));
    test(`installed Git hooks use the Python command found by the installer (${pythonCommand})`, { skip }, () => {
        withSandboxHome((homeDirectory) => {
            const binDirectory = join(homeDirectory, 'bin');
            const repositoryDirectory = join(homeDirectory, 'repository');
            const installedHooksDirectory = join(homeDirectory, '.claude', 'hooks', 'git-hooks');
            mkdirSync(binDirectory);
            mkdirSync(repositoryDirectory);
            const executablePath = (name) => execFileSync('/bin/sh', ['-c', 'command -v "$1"', 'sh', name], { encoding: 'utf8' }).trim();
            for (const name of ['git', 'sh']) {
                symlinkSync(executablePath(name), join(binDirectory, name));
            }
            if (pythonCommand === 'python') {
                symlinkSync(executablePath('python3'), join(binDirectory, 'python'));
            } else {
                const interpreterName = 'Python \\ Runner ';
                symlinkSync(executablePath('python3'), join(binDirectory, interpreterName));
                const shell = pythonCommand === 'aliased py -3' ? '/bin/bash' : '/bin/sh';
                const execPrefix = pythonCommand === 'aliased py -3' ? 'exec -a cde-fixture-alias' : 'exec';
                writeFileSync(
                    join(binDirectory, 'py'),
                    `#!${shell}\n[ "$1" = -3 ] || exit 1\nshift\n${execPrefix} "\${0%/*}/${interpreterName}" "$@"\n`,
                    { mode: 0o755 },
                );
            }
            const hookEnvironment = {
                PATH: binDirectory,
                GIT_CONFIG_GLOBAL: join(homeDirectory, '.gitconfig'),
                GIT_CONFIG_NOSYSTEM: '1',
                CLAUDE_VERIFICATION_TARGET_REPOSITORY: 'example/isolated-repository',
            };
            const installed = runInstaller(homeDirectory, ['--only', 'core'], null, hookEnvironment);
            assert.equal(installed.status, 0, combinedOutput(installed));
            assert.equal(readSandboxHooksPath(homeDirectory), installedHooksDirectory);
            writeFileSync(join(installedHooksDirectory, 'pre_commit.py'), 'def main():\n    return 1\n');
            writeFileSync(join(installedHooksDirectory, 'post_commit.py'), 'def main():\n    return 0\n');
            const runGit = (args) => spawnSync(join(binDirectory, 'git'), args, {
                cwd: repositoryDirectory, encoding: 'utf8', env: hookEnvironment,
            });
            const commit = () => runGit([
                '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid', 'commit', '--allow-empty', '-qm', 'fixture',
            ]);
            assert.equal(runGit(['init', '--quiet']).status, 0);
            const advisory = commit();
            assert.equal(advisory.status, 0, advisory.stderr);
            assert.match(advisory.stderr, /advisory hook pre_commit returned non-zero: 1/);
            const previousHead = runGit(['rev-parse', 'HEAD']).stdout;
            writeFileSync(join(installedHooksDirectory, 'pre_commit.py'), 'def main():\n    raise SystemExit(130)\n');
            const cancelledShim = spawnSync(join(installedHooksDirectory, 'pre-commit'), [], { env: hookEnvironment });
            assert.equal(cancelledShim.status, 130);
            assert.notEqual(commit().status, 0);
            assert.equal(runGit(['rev-parse', 'HEAD']).stdout, previousHead);
        });
    });
}

test('an install with --no-git-hooks writes no shim, leaves core.hooksPath unset, and says so', () => {
    withSandboxHome((homeDirectory) => {
        const installerRun = runInstaller(homeDirectory, ['--only', 'core', NO_GIT_HOOKS_FLAG]);

        assert.equal(installerRun.status, 0, combinedOutput(installerRun));
        for (const eachShimPath of shimPathsIn(homeDirectory)) {
            assert.equal(existsSync(eachShimPath), false, `${eachShimPath} should be absent`);
        }
        assert.equal(readSandboxHooksPath(homeDirectory), null);
        assert.match(installerRun.stdout, /Git hooks: left out \(--no-git-hooks\)/);
        assert.match(installerRun.stdout, /core\.hooksPath was not set/);
        assert.match(installerRun.stdout, /git hooks: left out \(--no-git-hooks\)/);
    });
});

test('an install with --no-git-hooks unsets a core.hooksPath that points at its own git-hooks folder', () => {
    withSandboxHome((homeDirectory) => {
        const priorRun = runInstaller(homeDirectory, ['--only', 'core']);
        assert.equal(priorRun.status, 0, combinedOutput(priorRun));
        assert.notEqual(readSandboxHooksPath(homeDirectory), null);

        const flaggedRun = runInstaller(homeDirectory, ['--only', 'core', NO_GIT_HOOKS_FLAG]);

        assert.equal(flaggedRun.status, 0, combinedOutput(flaggedRun));
        assert.equal(readSandboxHooksPath(homeDirectory), null);
        assert.match(flaggedRun.stdout, /Git hooks: left out \(--no-git-hooks\); core\.hooksPath unset/);
        assert.match(flaggedRun.stdout, /git hooks: left out \(--no-git-hooks\), core\.hooksPath unset/);
    });
});

test('an install with --no-git-hooks leaves a core.hooksPath that points elsewhere untouched', () => {
    withSandboxHome((homeDirectory) => {
        const foreignHooksPath = join(homeDirectory, 'project', '.husky').replaceAll('\\', '/');
        mkdirSync(foreignHooksPath, { recursive: true });
        setSandboxHooksPath(homeDirectory, foreignHooksPath);

        const installerRun = runInstaller(homeDirectory, ['--only', 'core', NO_GIT_HOOKS_FLAG]);

        assert.equal(installerRun.status, 0, combinedOutput(installerRun));
        assert.equal(readSandboxHooksPath(homeDirectory), foreignHooksPath);
        assert.match(installerRun.stdout, /Git hooks: left out \(--no-git-hooks\); core\.hooksPath points elsewhere and was left unchanged/);
        for (const eachShimPath of shimPathsIn(homeDirectory)) {
            assert.equal(existsSync(eachShimPath), false, `${eachShimPath} should be absent`);
        }
    });
});

test('a failed install with --no-git-hooks does not put the core.hooksPath it unset back', () => {
    withSandboxHome((homeDirectory) => {
        const priorRun = runInstaller(homeDirectory, ['--only', 'core']);
        assert.equal(priorRun.status, 0, combinedOutput(priorRun));
        assert.notEqual(readSandboxHooksPath(homeDirectory), null);

        const failedRun = runInstaller(
            homeDirectory,
            ['--only', 'core', NO_GIT_HOOKS_FLAG],
            FAULT_PHASES.AFTER_GIT_CONFIG,
        );

        assert.notEqual(failedRun.status, 0, combinedOutput(failedRun));
        assert.match(combinedOutput(failedRun), /prior installation restored/);
        assert.equal(readSandboxHooksPath(homeDirectory), null);
    });
});

test('the help output lists --no-git-hooks', () => {
    const helpRun = spawnSync(process.execPath, [INSTALLER_PATH, '--help'], {
        encoding: 'utf8',
        env: { ...process.env, CLAUDE_CONFIG_DIR: undefined, LLM_SETTINGS_PROFILES_ROOT: undefined },
    });

    assert.equal(helpRun.status, 0, helpRun.stderr);
    assert.match(helpRun.stdout, /--no-git-hooks\s+\S/);
});
