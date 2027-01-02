/**
 * Managed permission defaults: pack inclusion, install merge, idempotence, uninstall.
 */

import { test } from 'node:test';
import { strict as assert } from 'node:assert';
import {
    mkdirSync,
    mkdtempSync,
    rmSync,
    writeFileSync,
    readFileSync,
    existsSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';

import {
    managedPermissionsFromPackageSettings,
    mergeManagedPermissionsIntoSettings,
    pruneManagedPermissionsFromSettings,
} from './merge_managed_permissions.mjs';
import {
    mergeMissingSettingsDefaults,
    settingsDefaultsFromPackageSettings,
} from './merge_settings_defaults.mjs';
import { DECLARED_PROFILE_SETTINGS } from './merge_profile_settings.mjs';

const PACKAGE_ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const PACKAGE_SETTINGS_PATH = join(PACKAGE_ROOT, 'settings.json');
const INSTALL_ENTRY = join(PACKAGE_ROOT, 'bin', 'install.mjs');

const EXPECTED_DENY_ENTRIES = [];
const EXPECTED_ALLOW_ENTRIES = [
    'WebFetch(domain:docs.github.com)',
    'WebFetch(domain:claude.com)',
    'WebFetch(domain:*.claude.com)',
    'WebFetch(domain:claude.dev)',
    'WebFetch(domain:*.claude.dev)',
    'WebFetch(domain:www.anthropic.com)',
    'Read(~/.claude/docs/**)',
    'mcp__claude-code-remote__add_repo',
    'mcp__claude-code-remote__register_repo_root',
];
const PROFILE_ALLOW_ENTRIES = DECLARED_PROFILE_SETTINGS
    .find((eachEntry) => eachEntry.keyPath.join('.') === 'permissions.allow').items;
const SAMPLE_MANAGED_DENY_ENTRIES = ['Edit($HOME/.claude/managed-test/**)'];
const SAMPLE_MANAGED_PERMISSIONS = { allow: [], deny: SAMPLE_MANAGED_DENY_ENTRIES };
const SAMPLE_MANAGED_ALLOW_PERMISSIONS = { allow: ['WebFetch(domain:example.com)'], deny: [] };
const LEGACY_MANAGED_DENY_ENTRIES = [
    'Edit($HOME/.claude/verification/**)',
    'Write($HOME/.claude/code-review-stamps/**)',
    'Edit($HOME/.claude/code-review-stamps/**)',
    'MultiEdit($HOME/.claude/code-review-stamps/**)',
];
const USER_OWNED_DENY_ENTRY = 'Bash(rm -rf /)';
const REMINDER_OFF_ENV = {
    CLAUDE_CODE_TODO_REMINDER_MODE: 'off',
    CLAUDE_CODE_SILENT_TURN_REMINDER: '0',
    CLAUDE_CODE_SILENT_TURN_REMINDER_TURNS: '100000',
};
const PACKAGE_ENV_DEFAULTS = {
    CLAUDE_CODE_IDLE_COMPACT_MIN_TOKENS: '100000',
    PYTHONUTF8: '1',
    ...REMINDER_OFF_ENV,
};

function packageManagedPermissions() {
    const packageSettings = JSON.parse(readFileSync(PACKAGE_SETTINGS_PATH, 'utf8'));
    return managedPermissionsFromPackageSettings(packageSettings);
}

function runInstallerInSandbox(sandboxHome, installerArguments = []) {
    const gitConfigGlobal = join(sandboxHome, '.gitconfig-sandbox');
    writeFileSync(gitConfigGlobal, '[safe]\n\tdirectory = *\n');
    return spawnSync(process.execPath, [INSTALL_ENTRY, ...installerArguments], {
        cwd: PACKAGE_ROOT,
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
            HOME: sandboxHome,
            USERPROFILE: sandboxHome,
            GIT_CONFIG_GLOBAL: gitConfigGlobal,
        },
    });
}

test('package settings.json publishes the managed allows and no managed deny entries', () => {
    assert.deepEqual(packageManagedPermissions(), {
        allow: EXPECTED_ALLOW_ENTRIES,
        deny: EXPECTED_DENY_ENTRIES,
    });
});

test('an array-valued permissions field is replaced so managed denies survive a round trip', () => {
    const targetSettings = { permissions: [] };
    const result = mergeManagedPermissionsIntoSettings(targetSettings, SAMPLE_MANAGED_PERMISSIONS);
    assert.equal(result.addedCount, SAMPLE_MANAGED_DENY_ENTRIES.length);
    assert.equal(Array.isArray(targetSettings.permissions), false);
    const roundTripped = JSON.parse(JSON.stringify(targetSettings));
    assert.deepEqual(roundTripped.permissions.deny, SAMPLE_MANAGED_DENY_ENTRIES);
});

test('npm pack includes package settings.json in the published artifact', () => {
    const packResult = spawnSync('npm', ['pack', '--dry-run', '--json'], {
        cwd: PACKAGE_ROOT,
        encoding: 'utf8',
        shell: process.platform === 'win32',
    });
    assert.equal(packResult.status, 0, packResult.stderr || packResult.stdout);
    const packPayload = JSON.parse(packResult.stdout);
    const files = Array.isArray(packPayload)
        ? packPayload[0]?.files ?? []
        : packPayload.files ?? [];
    const paths = files.map((eachFile) => (
        typeof eachFile === 'string' ? eachFile : eachFile.path
    ));
    assert.ok(
        paths.some((eachPath) => eachPath === 'settings.json' || eachPath.endsWith('/settings.json')),
        `settings.json missing from pack files: ${paths.filter((p) => String(p).includes('settings')).join(', ') || 'none'}`,
    );
});

test('mergeManagedPermissionsIntoSettings adds each managed deny exactly once', () => {
    const target = {
        permissions: {
            allow: ['Bash(git status)'],
            deny: ['Bash(rm -rf /)'],
        },
    };
    const first = mergeManagedPermissionsIntoSettings(target, SAMPLE_MANAGED_PERMISSIONS);
    assert.equal(first.addedCount, SAMPLE_MANAGED_DENY_ENTRIES.length);
    assert.equal(first.alreadyPresentCount, 0);
    const managedDenyCount = target.permissions.deny.filter((each) => (
        SAMPLE_MANAGED_DENY_ENTRIES.includes(each)
    )).length;
    assert.equal(managedDenyCount, SAMPLE_MANAGED_DENY_ENTRIES.length);
    assert.ok(target.permissions.deny.includes('Bash(rm -rf /)'));
    assert.deepEqual(target.permissions.allow, ['Bash(git status)']);

    const second = mergeManagedPermissionsIntoSettings(target, SAMPLE_MANAGED_PERMISSIONS);
    assert.equal(second.addedCount, 0);
    assert.equal(second.alreadyPresentCount, SAMPLE_MANAGED_DENY_ENTRIES.length);
    assert.equal(
        target.permissions.deny.filter((each) => each === SAMPLE_MANAGED_DENY_ENTRIES[0]).length,
        1,
    );
});

test('pruneManagedPermissionsFromSettings removes only package-owned deny entries', () => {
    const target = {
        permissions: {
            allow: ['Bash(git status)'],
            ask: ['Edit(./**)'],
            deny: [
                'Bash(rm -rf /)',
                ...SAMPLE_MANAGED_DENY_ENTRIES,
            ],
        },
    };
    const outcome = pruneManagedPermissionsFromSettings(target, SAMPLE_MANAGED_PERMISSIONS);
    assert.equal(outcome.removedCount, SAMPLE_MANAGED_DENY_ENTRIES.length);
    assert.deepEqual(target.permissions.deny, ['Bash(rm -rf /)']);
    assert.deepEqual(target.permissions.allow, ['Bash(git status)']);
    assert.deepEqual(target.permissions.ask, ['Edit(./**)']);
});

test('mergeManagedPermissionsIntoSettings adds a managed allow once and prune removes only it', () => {
    const target = { permissions: { allow: ['Bash(git status)'] } };
    const first = mergeManagedPermissionsIntoSettings(target, SAMPLE_MANAGED_ALLOW_PERMISSIONS);
    assert.equal(first.addedCount, 1);
    const second = mergeManagedPermissionsIntoSettings(target, SAMPLE_MANAGED_ALLOW_PERMISSIONS);
    assert.equal(second.addedCount, 0);
    assert.deepEqual(target.permissions.allow, ['Bash(git status)', 'WebFetch(domain:example.com)']);
    assert.equal(Object.hasOwn(target.permissions, 'deny'), false);

    const outcome = pruneManagedPermissionsFromSettings(target, SAMPLE_MANAGED_ALLOW_PERMISSIONS);
    assert.equal(outcome.removedCount, 1);
    assert.deepEqual(target.permissions.allow, ['Bash(git status)']);
});

test('sandbox install keeps default managed denies empty on repeat', () => {
    const sandboxHome = mkdtempSync(join(tmpdir(), 'cde-settings-defaults-'));
    try {
        const firstInstall = runInstallerInSandbox(sandboxHome, []);
        assert.equal(firstInstall.status, 0, firstInstall.stderr || firstInstall.stdout);

        const settingsPath = join(sandboxHome, '.claude', 'settings.json');
        assert.ok(existsSync(settingsPath), 'settings.json written');
        const firstSettings = JSON.parse(readFileSync(settingsPath, 'utf8'));
        const firstDeny = firstSettings.permissions?.deny ?? [];
        assert.deepEqual(firstDeny, EXPECTED_DENY_ENTRIES);
        assert.deepEqual(firstSettings.permissions?.allow, [...EXPECTED_ALLOW_ENTRIES, ...PROFILE_ALLOW_ENTRIES]);

        const manifestPath = join(sandboxHome, '.claude', '.claude-dev-env-manifest.json');
        const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
        assert.deepEqual(manifest.managedPermissions?.deny ?? [], EXPECTED_DENY_ENTRIES);
        assert.deepEqual(manifest.managedPermissions?.allow, EXPECTED_ALLOW_ENTRIES);

        const secondInstall = runInstallerInSandbox(sandboxHome, []);
        assert.equal(secondInstall.status, 0, secondInstall.stderr || secondInstall.stdout);
        const secondSettings = JSON.parse(readFileSync(settingsPath, 'utf8'));
        const secondDeny = secondSettings.permissions?.deny ?? [];
        assert.deepEqual(secondDeny, EXPECTED_DENY_ENTRIES);
        assert.deepEqual(secondSettings.permissions?.allow, [...EXPECTED_ALLOW_ENTRIES, ...PROFILE_ALLOW_ENTRIES]);
    } finally {
        rmSync(sandboxHome, { recursive: true, force: true });
    }
});

test('a normal upgrade retires manifest-owned denies and preserves user entries', () => {
    const sandboxHome = mkdtempSync(join(tmpdir(), 'cde-settings-upgrade-'));
    try {
        const initialInstall = runInstallerInSandbox(sandboxHome, []);
        assert.equal(initialInstall.status, 0, initialInstall.stderr || initialInstall.stdout);

        const settingsPath = join(sandboxHome, '.claude', 'settings.json');
        const settings = JSON.parse(readFileSync(settingsPath, 'utf8'));
        settings.permissions = {
            allow: ['Bash(git status)'],
            ask: ['Edit(./**)'],
            deny: [USER_OWNED_DENY_ENTRY, ...LEGACY_MANAGED_DENY_ENTRIES],
        };
        writeFileSync(settingsPath, JSON.stringify(settings, null, 4) + '\n');

        const manifestPath = join(sandboxHome, '.claude', '.claude-dev-env-manifest.json');
        const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
        manifest.managedPermissions = { deny: LEGACY_MANAGED_DENY_ENTRIES };
        writeFileSync(manifestPath, JSON.stringify(manifest, null, 2) + '\n');

        const upgradedInstall = runInstallerInSandbox(sandboxHome, []);
        assert.equal(upgradedInstall.status, 0, upgradedInstall.stderr || upgradedInstall.stdout);

        const upgradedSettings = JSON.parse(readFileSync(settingsPath, 'utf8'));
        assert.deepEqual(upgradedSettings.permissions?.deny, [USER_OWNED_DENY_ENTRY]);
        assert.deepEqual(upgradedSettings.permissions?.allow, ['Bash(git status)', ...EXPECTED_ALLOW_ENTRIES, ...PROFILE_ALLOW_ENTRIES]);
        assert.deepEqual(upgradedSettings.permissions?.ask, ['Edit(./**)']);

        const upgradedManifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
        assert.deepEqual(upgradedManifest.managedPermissions, { allow: EXPECTED_ALLOW_ENTRIES });
    } finally {
        rmSync(sandboxHome, { recursive: true, force: true });
    }
});

test('sandbox uninstall removes only package-owned permission entries and keeps user entries', () => {
    const sandboxHome = mkdtempSync(join(tmpdir(), 'cde-settings-uninstall-'));
    try {
        const install = runInstallerInSandbox(sandboxHome, []);
        assert.equal(install.status, 0, install.stderr || install.stdout);

        const settingsPath = join(sandboxHome, '.claude', 'settings.json');
        const settings = JSON.parse(readFileSync(settingsPath, 'utf8'));
        settings.permissions = settings.permissions ?? {};
        settings.permissions.allow = [...(settings.permissions.allow ?? []), 'Bash(git status)'];
        settings.permissions.ask = [...(settings.permissions.ask ?? []), 'Edit(./**)'];
        settings.permissions.deny = [...(settings.permissions.deny ?? []), 'Bash(rm -rf /)'];
        writeFileSync(settingsPath, JSON.stringify(settings, null, 4) + '\n');

        const uninstall = runInstallerInSandbox(sandboxHome, ['--uninstall']);
        assert.equal(uninstall.status, 0, uninstall.stderr || uninstall.stdout);

        assert.ok(existsSync(settingsPath), 'settings.json remains for user entries');
        const after = JSON.parse(readFileSync(settingsPath, 'utf8'));
        const denyAfter = after.permissions?.deny ?? [];
        for (const eachEntry of EXPECTED_DENY_ENTRIES) {
            assert.ok(!denyAfter.includes(eachEntry), `managed deny still present: ${eachEntry}`);
        }
        for (const eachEntry of EXPECTED_ALLOW_ENTRIES) {
            assert.ok(!(after.permissions?.allow ?? []).includes(eachEntry), `managed allow still present: ${eachEntry}`);
        }
        assert.ok(denyAfter.includes('Bash(rm -rf /)'), 'user deny preserved');
        assert.ok((after.permissions?.allow ?? []).includes('Bash(git status)'), 'user allow preserved');
        assert.ok((after.permissions?.ask ?? []).includes('Edit(./**)'), 'user ask preserved');
    } finally {
        rmSync(sandboxHome, { recursive: true, force: true });
    }
});

test('package settings.json publishes the session agent, auto-compact, auto mode, idle compaction, Python UTF-8 and reminder-off defaults', () => {
    const packageSettings = JSON.parse(readFileSync(PACKAGE_SETTINGS_PATH, 'utf8'));
    const settingsDefaults = settingsDefaultsFromPackageSettings(packageSettings);
    assert.deepEqual(
        Object.keys(settingsDefaults).sort(),
        ['agent', 'autoCompactWindow', 'autoMode', 'env', 'modelSettings'],
    );
    assert.equal(settingsDefaults.autoCompactWindow, 350000);
    assert.deepEqual(settingsDefaults.env, PACKAGE_ENV_DEFAULTS);
    assert.deepEqual(settingsDefaults.modelSettings, {
        'claude-haiku-5-5': { autoCompactWindow: 250000 },
        'claude-haiku-4-5': { autoCompactWindow: 250000 },
    });
    assert.equal(settingsDefaults.agent, 'dev-env-session');
    assert.ok(
        existsSync(join(PACKAGE_ROOT, '.agents', 'agents', `${settingsDefaults.agent}.md`)),
        'the session agent named by the agent default ships with the package',
    );
    const [firstAllowRule, ...allCustomAllowRules] = settingsDefaults.autoMode.allow;
    assert.equal(firstAllowRule, '$defaults');
    assert.equal(allCustomAllowRules.length, 2);
    assert.match(allCustomAllowRules[0], /npx claude-dev-env@latest --update/);
    assert.match(allCustomAllowRules[1], /claude-dev-env repository/);
});

test('a missing default is added and a user-set value is kept', () => {
    const emptySettings = {};
    assert.deepEqual(mergeMissingSettingsDefaults(emptySettings, { advisorModel: 'fable' }), {
        addedKeys: ['advisorModel'],
    });
    assert.equal(emptySettings.advisorModel, 'fable');
    const userSettings = { advisorModel: 'sonnet' };
    assert.deepEqual(mergeMissingSettingsDefaults(userSettings, { advisorModel: 'fable' }), {
        addedKeys: [],
    });
    assert.equal(userSettings.advisorModel, 'sonnet');
});

test('install adds the idle compaction, Python UTF-8 and reminder-off variables to an env block and keeps a user value on rerun', () => {
    const sandboxHome = mkdtempSync(join(tmpdir(), 'cde-settings-defaults-'));
    try {
        const settingsPath = join(sandboxHome, '.claude', 'settings.json');
        mkdirSync(join(sandboxHome, '.claude'), { recursive: true });
        writeFileSync(settingsPath, JSON.stringify({ env: { EDITOR: 'vim' } }, null, 4) + '\n');
        const firstRun = runInstallerInSandbox(sandboxHome);
        assert.equal(firstRun.status, 0, firstRun.stderr);
        assert.deepEqual(JSON.parse(readFileSync(settingsPath, 'utf8')).env, {
            EDITOR: 'vim',
            ...PACKAGE_ENV_DEFAULTS,
        });
        const userChoice = JSON.parse(readFileSync(settingsPath, 'utf8'));
        userChoice.env.CLAUDE_CODE_IDLE_COMPACT_MIN_TOKENS = '300000';
        writeFileSync(settingsPath, JSON.stringify(userChoice, null, 4) + '\n');
        const secondRun = runInstallerInSandbox(sandboxHome);
        assert.equal(secondRun.status, 0, secondRun.stderr);
        assert.equal(JSON.parse(readFileSync(settingsPath, 'utf8')).env.CLAUDE_CODE_IDLE_COMPACT_MIN_TOKENS, '300000');
    } finally {
        rmSync(sandboxHome, { recursive: true, force: true });
    }
});

test('a fresh install writes the three reminder-off variables into the user settings env block', () => {
    const sandboxHome = mkdtempSync(join(tmpdir(), 'cde-settings-defaults-'));
    try {
        const install = runInstallerInSandbox(sandboxHome);
        assert.equal(install.status, 0, install.stderr);
        const settingsPath = join(sandboxHome, '.claude', 'settings.json');
        const installedEnv = JSON.parse(readFileSync(settingsPath, 'utf8')).env;
        for (const [variableName, variableValue] of Object.entries(REMINDER_OFF_ENV)) {
            assert.equal(installedEnv[variableName], variableValue, variableName);
        }
    } finally {
        rmSync(sandboxHome, { recursive: true, force: true });
    }
});

test('install leaves reminder-off variables the user already set in place and adds the missing ones', () => {
    const sandboxHome = mkdtempSync(join(tmpdir(), 'cde-settings-defaults-'));
    try {
        const settingsPath = join(sandboxHome, '.claude', 'settings.json');
        mkdirSync(join(sandboxHome, '.claude'), { recursive: true });
        const userEnv = {
            CLAUDE_CODE_TODO_REMINDER_MODE: 'off',
            CLAUDE_CODE_SILENT_TURN_REMINDER: 'false',
            EDITOR: 'vim',
        };
        writeFileSync(settingsPath, JSON.stringify({ env: userEnv }, null, 4) + '\n');
        const install = runInstallerInSandbox(sandboxHome);
        assert.equal(install.status, 0, install.stderr);
        assert.deepEqual(JSON.parse(readFileSync(settingsPath, 'utf8')).env, {
            ...PACKAGE_ENV_DEFAULTS,
            ...userEnv,
        });
    } finally {
        rmSync(sandboxHome, { recursive: true, force: true });
    }
});

test('install does not add advisorModel and keeps a user choice on rerun', () => {
    const sandboxHome = mkdtempSync(join(tmpdir(), 'cde-settings-defaults-'));
    try {
        const firstRun = runInstallerInSandbox(sandboxHome);
        assert.equal(firstRun.status, 0, firstRun.stderr);
        const settingsPath = join(sandboxHome, '.claude', 'settings.json');
        assert.equal(Object.hasOwn(JSON.parse(readFileSync(settingsPath, 'utf8')), 'advisorModel'), false);
        const userChoice = JSON.parse(readFileSync(settingsPath, 'utf8'));
        userChoice.advisorModel = 'sonnet';
        writeFileSync(settingsPath, JSON.stringify(userChoice, null, 4) + '\n');
        const secondRun = runInstallerInSandbox(sandboxHome);
        assert.equal(secondRun.status, 0, secondRun.stderr);
        assert.equal(JSON.parse(readFileSync(settingsPath, 'utf8')).advisorModel, 'sonnet');
    } finally {
        rmSync(sandboxHome, { recursive: true, force: true });
    }
});
