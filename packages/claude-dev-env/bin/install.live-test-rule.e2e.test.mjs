/**
 * Installing the package gives a profile the auto mode rule that allows live
 * tests for a task the user set out, once, and keeps the profile's own rules.
 */

import { test } from 'node:test';
import { strict as assert } from 'node:assert';
import { join } from 'node:path';
import { mkdtempSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';

const INSTALLER_PATH = fileURLToPath(new URL('./install.mjs', import.meta.url));

function runCoreInstall(homeDirectory, profileRoot) {
    const installRun = spawnSync(
        process.execPath,
        [INSTALLER_PATH, '--only', 'core', '--target', profileRoot],
        {
            encoding: 'utf8',
            env: {
                ...process.env,
                CLAUDE_CONFIG_DIR: undefined,
                LLM_SETTINGS_PROFILES_ROOT: undefined,
                HOME: homeDirectory,
                USERPROFILE: homeDirectory,
                GIT_CONFIG_GLOBAL: join(homeDirectory, '.gitconfig'),
                CODEX_HOME: join(homeDirectory, '.codex'),
                CDE_INSTALL_PSTACK: '0',
                CDE_INSTALL_DEEPSTACK: '0',
                CDE_INSTALL_PELE: '0',
                CDE_INSTALL_USAGE_WRAPUP: '0',
            },
        },
    );
    assert.equal(installRun.status, 0, installRun.stdout + installRun.stderr);
}

test('two installs leave one live test rule beside the rules the profile already had', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-live-test-rule-'));
    try {
        writeFileSync(join(homeDirectory, '.gitconfig'), '');
        const profileRoot = join(homeDirectory, '.claude-profiles', 'work');
        mkdirSync(profileRoot, { recursive: true });
        const settingsPath = join(profileRoot, 'settings.json');
        writeFileSync(settingsPath, JSON.stringify({
            autoMode: { allow: ['$defaults', 'My own allow rule'], soft_deny: ['$defaults', 'My own deny rule'] },
        }));

        runCoreInstall(homeDirectory, profileRoot);
        runCoreInstall(homeDirectory, profileRoot);

        const { autoMode } = JSON.parse(readFileSync(settingsPath, 'utf8'));
        const allLiveTestRules = autoMode.allow.filter((eachRule) => /every live test an agent runs/.test(eachRule));
        assert.equal(allLiveTestRules.length, 1);
        assert.ok(autoMode.allow.includes('$defaults'));
        assert.ok(autoMode.allow.includes('My own allow rule'));
        assert.deepEqual(autoMode.soft_deny, ['$defaults', 'My own deny rule']);
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});
