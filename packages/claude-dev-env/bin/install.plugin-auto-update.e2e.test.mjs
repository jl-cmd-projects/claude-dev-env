/**
 * Drives the installer the way a person runs it and reads the plugin update switch and plugin options a Claude home holds.
 */

import { test } from 'node:test';
import { strict as assert } from 'node:assert';
import { spawnSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const PACKAGE_ROOT = dirname(dirname(fileURLToPath(import.meta.url)));
const INSTALLER_PATH = join(PACKAGE_ROOT, 'bin', 'install.mjs');
const OTHER_MARKETPLACE = { source: { source: 'github', repo: 'owner/other' } };
const CURRENT_SOURCE = { source: 'github', repo: 'jl-cmd-projects/claude-dev-env' };
const OLD_SPARSE_SOURCE = { ...CURRENT_SOURCE, sparsePaths: ['.claude-plugin', 'packages/deepen-first-prompt'] };

/**
 * A `claude` that refuses to add a store recorded with an older source, and drops the store's entry and
 * the saved options of its plugins on remove, and a plugin's saved options on uninstall.
 */
function rebuildingClaude(settingsPath, canAddAgain) {
    return `
import { readFileSync, writeFileSync } from 'node:fs';
const settingsPath = ${JSON.stringify(settingsPath)};
const [, area, verb, target] = process.argv.slice(2);
const settings = JSON.parse(readFileSync(settingsPath, 'utf8'));
const stores = settings.extraKnownMarketplaces;
const save = () => writeFileSync(settingsPath, JSON.stringify(settings, null, 4));
if (area === 'uninstall') {
    delete settings.pluginConfigs[verb];
    save();
}
if (area === 'marketplace' && verb === 'remove') {
    delete stores[target];
    for (const eachIdentifier of Object.keys(settings.pluginConfigs ?? {})) {
        if (eachIdentifier.endsWith('@' + target)) delete settings.pluginConfigs[eachIdentifier];
    }
    save();
}
if (area === 'marketplace' && verb === 'add' && target.includes('claude-dev-env')) {
    if (stores['claude-dev-env']) {
        console.error("its source doesn't match its extraKnownMarketplaces entry");
        process.exit(1);
    }
    if (!${canAddAgain}) process.exit(1);
    stores['claude-dev-env'] = { source: ${JSON.stringify(CURRENT_SOURCE)} };
    save();
}
`;
}

function homeWithSettings(context, extraEnvironment = {}) {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-plugin-auto-update-'));
    context.after(() => rmSync(homeDirectory, { recursive: true, force: true }));
    const claudeHome = join(homeDirectory, '.claude');
    const settingsPath = join(claudeHome, 'settings.json');
    const isWindows = process.platform === 'win32';
    const executable = join(homeDirectory, isWindows ? 'claude.cmd' : 'claude');
    const useClaudeStandIn = (scriptText = '') => {
        const scriptPath = join(homeDirectory, 'claude-stand-in.mjs');
        writeFileSync(scriptPath, scriptText);
        const command = `"${process.execPath}" "${scriptPath}"`;
        writeFileSync(
            executable,
            isWindows ? `@echo off\r\n${command} %*\r\n` : `#!/bin/sh\nexec ${command} "$@"\n`,
            { mode: 0o755 },
        );
    };
    useClaudeStandIn();
    mkdirSync(claudeHome, { recursive: true });
    const writeSettings = settings => writeFileSync(settingsPath, JSON.stringify(settings, null, 4) + '\n');
    writeSettings({ model: 'opus', extraKnownMarketplaces: { other: OTHER_MARKETPLACE } });
    const runInstaller = (...extraArguments) => {
        const installerRun = spawnSync(process.execPath, [INSTALLER_PATH, ...extraArguments], {
            cwd: PACKAGE_ROOT,
            encoding: 'utf8',
            env: {
                ...process.env,
                LLM_SETTINGS_PROFILES_ROOT: undefined,
                HOME: homeDirectory,
                USERPROFILE: homeDirectory,
                CODEX_HOME: join(homeDirectory, '.codex'),
                CLAUDE_CONFIG_DIR: claudeHome,
                GIT_CONFIG_GLOBAL: join(homeDirectory, '.gitconfig'),
                CDE_CLAUDE_EXECUTABLE: executable,
                CDE_INSTALL_PSTACK: '0',
                CDE_INSTALL_DEEPSTACK: '0',
                CDE_INSTALL_PELE: '0',
                CDE_INSTALL_USAGE_WRAPUP: '0',
                CDE_INSTALL_SUBAGENT_MODELS: '0',
                CDE_INSTALL_SECURITY_GUIDANCE: '0',
                CDE_INSTALL_IBELICK_SKILLS: '0',
                CDE_INSTALL_SESSION_STRIP: '1',
                ...extraEnvironment,
            },
        });
        assert.equal(installerRun.status, 0, installerRun.stderr);
        return installerRun.stdout;
    };
    const readSettings = () => JSON.parse(readFileSync(settingsPath, 'utf8'));
    return { claudeHome, runInstaller, readSettings, useClaudeStandIn, writeSettings };
}

test('install switches plugin updates on once, and a switch turned off by hand stays off', (context) => {
    const home = homeWithSettings(context);

    assert.match(home.runInstaller(), /plugin auto-update: extraKnownMarketplaces\.claude-dev-env\.autoUpdate/);
    const settings = home.readSettings();
    assert.equal(settings.model, 'opus');
    assert.deepEqual(settings.extraKnownMarketplaces.other, OTHER_MARKETPLACE);
    assert.deepEqual(settings.extraKnownMarketplaces['claude-dev-env'], {
        source: { source: 'github', repo: 'jl-cmd-projects/claude-dev-env' },
        autoUpdate: true,
    });

    settings.extraKnownMarketplaces['claude-dev-env'].autoUpdate = false;
    home.writeSettings(settings);
    assert.doesNotMatch(home.runInstaller(), /plugin auto-update/);
    assert.equal(home.readSettings().extraKnownMarketplaces['claude-dev-env'].autoUpdate, false);
});

test('install keeps updates off for a user who switched them off in the plugin menu', (context) => {
    const home = homeWithSettings(context);
    const pluginsDirectory = join(home.claudeHome, 'plugins');
    mkdirSync(pluginsDirectory, { recursive: true });
    writeFileSync(
        join(pluginsDirectory, 'known_marketplaces.json'),
        JSON.stringify({ 'claude-dev-env': { autoUpdate: false } }),
    );

    home.runInstaller();
    assert.equal(home.readSettings().extraKnownMarketplaces['claude-dev-env'].autoUpdate, false);
});

for (const canAddAgain of [true, false]) {
    test(`updates stay off when the store is rebuilt and the add ${canAddAgain ? 'succeeds' : 'fails'}`, (context) => {
        const home = homeWithSettings(context);
        home.writeSettings({
            extraKnownMarketplaces: {
                other: OTHER_MARKETPLACE,
                'claude-dev-env': { source: OLD_SPARSE_SOURCE, autoUpdate: false },
            },
        });
        home.useClaudeStandIn(rebuildingClaude(join(home.claudeHome, 'settings.json'), canAddAgain));

        home.runInstaller();
        home.useClaudeStandIn();
        home.runInstaller();

        const { extraKnownMarketplaces } = home.readSettings();
        assert.deepEqual(extraKnownMarketplaces.other, OTHER_MARKETPLACE);
        assert.deepEqual(extraKnownMarketplaces['claude-dev-env'], { source: CURRENT_SOURCE, autoUpdate: false });
    });
}

for (const canAddAgain of [true, false]) {
    test(`saved plugin options stay when the store is rebuilt and the add ${canAddAgain ? 'succeeds' : 'fails'}`, (context) => {
        const home = homeWithSettings(context);
        const pluginConfigs = {
            'session-strip@claude-dev-env': { options: { theme: 'dark' } },
            'chosen-by-hand@claude-dev-env': { options: { level: 2 } },
            'notes@other': { options: { size: 3 } },
        };
        home.writeSettings({
            pluginConfigs,
            extraKnownMarketplaces: { 'claude-dev-env': { source: OLD_SPARSE_SOURCE } },
        });
        home.useClaudeStandIn(rebuildingClaude(join(home.claudeHome, 'settings.json'), canAddAgain));

        home.runInstaller();

        assert.deepEqual(home.readSettings().pluginConfigs, pluginConfigs);
    });
}

test('install without this marketplace\'s plugins leaves plugin updates as they were', (context) => {
    const home = homeWithSettings(context);

    assert.doesNotMatch(home.runInstaller('--no-session-strip', '--no-standing-rules'), /plugin auto-update/);
    assert.deepEqual(home.readSettings().extraKnownMarketplaces, { other: OTHER_MARKETPLACE });
});

test('options of replaced plugin copies move to the replacement, newest first, unless it has its own', (context) => {
    const home = homeWithSettings(context, {
        CDE_INSTALL_USAGE_WRAPUP: '1', CDE_INSTALL_SUBAGENT_MODELS: '1', CDE_INSTALL_SESSION_STRIP: '0', CDE_INSTALL_STANDING_RULES: '0',
    });
    const configsByOldCopy = {
        'subagent-models@claude-dev-env': { options: { effort: 'low' } },
        'subagent-models@claude-mods-framework': { options: { fable: 'on', effort: 'high' } },
        'usage-wrapup@claude-dev-env': { options: { minutes: 1 } },
    };
    const ownConfigs = { 'usage-wrapup@mod-deck': { options: { minutes: 9 } } };
    home.writeSettings({ pluginConfigs: { ...configsByOldCopy, ...ownConfigs } });
    mkdirSync(join(home.claudeHome, 'plugins'));
    writeFileSync(join(home.claudeHome, 'plugins', 'installed_plugins.json'), JSON.stringify({
        plugins: Object.fromEntries(Object.keys(configsByOldCopy).map(eachCopy => [eachCopy, [{ scope: 'user' }]])),
    }));
    home.useClaudeStandIn(rebuildingClaude(join(home.claudeHome, 'settings.json'), true));

    assert.match(home.runInstaller(), /Retired plugin uninstalled: subagent-models@claude-dev-env/);

    assert.deepEqual(home.readSettings().pluginConfigs, {
        ...ownConfigs, 'subagent-models@mod-deck': configsByOldCopy['subagent-models@claude-mods-framework'],
    });
});
