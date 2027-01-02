/**
 * An installer older than the installed version stops before it changes anything.
 *
 * Each run is the installer itself in a throwaway home. The recorded version is
 * raised above this package's own, which makes this package the older one.
 */

import { test } from 'node:test';
import { strict as assert } from 'node:assert';
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const INSTALLER_PATH = join(dirname(fileURLToPath(import.meta.url)), 'install.mjs');
const NEWER_VERSION = '9999.0.0';

function runInstaller(homeDirectory, extraArguments = []) {
    return spawnSync(process.execPath, [INSTALLER_PATH, ...extraArguments], {
        encoding: 'utf8',
        env: {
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
            CDE_INSTALL_STANDING_RULES: '0',
            HOME: homeDirectory,
            USERPROFILE: homeDirectory,
            GIT_CONFIG_GLOBAL: join(homeDirectory, '.gitconfig'),
            CODEX_HOME: join(homeDirectory, '.codex'),
        },
    });
}

function seedInstall(homeDirectory, recordedVersion) {
    const claudeDirectory = join(homeDirectory, '.claude');
    const unshippedRulePath = join(claudeDirectory, 'rules', 'newer-only-rule.md');
    const manifestPath = join(claudeDirectory, '.claude-dev-env-manifest.json');
    mkdirSync(dirname(unshippedRulePath), { recursive: true });
    writeFileSync(unshippedRulePath, 'a rule this package does not ship\n');
    writeFileSync(manifestPath, JSON.stringify({
        package: 'claude-dev-env',
        version: recordedVersion,
        files: [unshippedRulePath],
        skills: [],
    }));
    return { unshippedRulePath, manifestPath };
}

function recordedVersionAt(manifestPath) {
    return JSON.parse(readFileSync(manifestPath, 'utf8')).version;
}

function listTree(directory) {
    return readdirSync(directory, { recursive: true }).map(String).sort();
}

function withHome(runCase) {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-older-package-'));
    try {
        runCase(homeDirectory);
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
}

for (const eachArguments of [[], ['--update'], ['--only', 'core']]) {
    test(`an older installer changes nothing: ${['install', ...eachArguments].join(' ')}`, () => {
        withHome((homeDirectory) => {
            const { unshippedRulePath, manifestPath } = seedInstall(homeDirectory, NEWER_VERSION);
            const treeBefore = listTree(homeDirectory);
            const manifestBefore = readFileSync(manifestPath, 'utf8');

            const olderRun = runInstaller(homeDirectory, eachArguments);

            assert.equal(olderRun.status, 1, olderRun.stdout + olderRun.stderr);
            assert.equal(existsSync(unshippedRulePath), true, 'the newer file stays in place');
            assert.deepEqual(listTree(homeDirectory), treeBefore);
            assert.equal(readFileSync(manifestPath, 'utf8'), manifestBefore);
            assert.match(olderRun.stderr, /npx claude-dev-env@latest/);
            assert.match(olderRun.stderr, /--allow-downgrade/);
        });
    });
}

test('--allow-downgrade lets an older installer replace a newer install', () => {
    withHome((homeDirectory) => {
        const { unshippedRulePath, manifestPath } = seedInstall(homeDirectory, NEWER_VERSION);

        const downgradeRun = runInstaller(homeDirectory, ['--allow-downgrade']);

        assert.equal(downgradeRun.status, 0, downgradeRun.stdout + downgradeRun.stderr);
        assert.notEqual(recordedVersionAt(manifestPath), NEWER_VERSION);
        assert.equal(existsSync(unshippedRulePath), false);
    });
});

for (const eachVersion of ['0.0.1', 'unknown']) {
    test(`an install recorded as ${eachVersion} is replaced without the flag`, () => {
        withHome((homeDirectory) => {
            const { manifestPath } = seedInstall(homeDirectory, eachVersion);

            const installRun = runInstaller(homeDirectory);

            assert.equal(installRun.status, 0, installRun.stdout + installRun.stderr);
            assert.notEqual(recordedVersionAt(manifestPath), eachVersion);
        });
    });
}
