/**
 * Drives the installer the way a person runs it and reads the plugin update switch a Claude home holds.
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

function homeWithSettings(context) {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-plugin-auto-update-'));
    context.after(() => rmSync(homeDirectory, { recursive: true, force: true }));
    const claudeHome = join(homeDirectory, '.claude');
    const settingsPath = join(claudeHome, 'settings.json');
    const isWindows = process.platform === 'win32';
    const executable = join(homeDirectory, isWindows ? 'claude.cmd' : 'claude');
    writeFileSync(executable, isWindows ? '@echo off\r\n' : '#!/bin/sh\n', { mode: 0o755 });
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
            },
        });
        assert.equal(installerRun.status, 0, installerRun.stderr);
        return installerRun.stdout;
    };
    const readSettings = () => JSON.parse(readFileSync(settingsPath, 'utf8'));
    return { claudeHome, runInstaller, readSettings, writeSettings };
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

    assert.doesNotMatch(home.runInstaller(), /plugin auto-update/);
    assert.deepEqual(home.readSettings().extraKnownMarketplaces, { other: OTHER_MARKETPLACE });
});

test('install without the session strip leaves plugin updates as they were', (context) => {
    const home = homeWithSettings(context);

    assert.doesNotMatch(home.runInstaller('--no-session-strip'), /plugin auto-update/);
    assert.deepEqual(home.readSettings().extraKnownMarketplaces, { other: OTHER_MARKETPLACE });
});
