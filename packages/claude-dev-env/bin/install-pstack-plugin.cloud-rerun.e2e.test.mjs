/**
 * Runs the installer twice the way a setup rerun does, with the account sync folder arriving in between.
 */

import { test } from 'node:test';
import { strict as assert } from 'node:assert';
import { spawnSync } from 'node:child_process';
import { chmodSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { PSTACK_PLUGIN_IDENTIFIER } from './install-pstack-plugin.mjs';

const PACKAGE_ROOT = dirname(dirname(fileURLToPath(import.meta.url)));
const INSTALLER_PATH = join(PACKAGE_ROOT, 'bin', 'install.mjs');
const INSTALLED_VERSION = ['plugins', 'cache', 'pstack-claude', 'pstack', '0.9.155'];

const STAND_IN_CLI = `
const { appendFileSync, mkdirSync, rmSync, writeFileSync } = require('node:fs');
const { join } = require('node:path');
const [group, verb, identifier] = process.argv.slice(2);
const isPstack = identifier === '${PSTACK_PLUGIN_IDENTIFIER}';
if (isPstack && ['install', 'update', 'uninstall'].includes(verb)) appendFileSync(join(process.env.HOME, 'pstack-commands.log'), verb + '\\n');
if (group === 'plugin' && isPstack && (verb === 'install' || verb === 'uninstall')) {
    const plugins = join(process.env.CLAUDE_CONFIG_DIR, 'plugins');
    const [name, marketplace] = identifier.split('@');
    const installPath = join(plugins, 'cache', marketplace, name, '0.9.155');
    const entries = verb === 'install' ? { [identifier]: [{ scope: 'user', installPath, version: '0.9.155' }] } : {};
    if (verb === 'install') mkdirSync(installPath, { recursive: true });
    else rmSync(installPath, { recursive: true, force: true });
    mkdirSync(plugins, { recursive: true });
    writeFileSync(join(plugins, 'installed_plugins.json'), JSON.stringify({ version: 2, plugins: entries }));
}
`;

function standInHome(context) {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cloud-rerun-'));
    context.after(() => rmSync(homeDirectory, { recursive: true, force: true }));
    const script = join(homeDirectory, 'claude-stand-in.cjs');
    writeFileSync(script, STAND_IN_CLI);
    const isWindows = process.platform === 'win32';
    const executable = join(homeDirectory, isWindows ? 'claude.cmd' : 'claude');
    writeFileSync(executable, isWindows
        ? `@"${process.execPath}" "${script}" %*\r\n`
        : `#!/bin/sh\nexec "${process.execPath}" "${script}" "$@"\n`);
    chmodSync(executable, 0o755);
    const claudeRoot = join(homeDirectory, '.claude');
    const environment = {
        ...process.env,
        LLM_SETTINGS_PROFILES_ROOT: undefined,
        HOME: homeDirectory,
        USERPROFILE: homeDirectory,
        CODEX_HOME: join(homeDirectory, '.codex'),
        CLAUDE_CONFIG_DIR: claudeRoot,
        GIT_CONFIG_GLOBAL: join(homeDirectory, '.gitconfig'),
        CDE_CLAUDE_EXECUTABLE: executable,
        CDE_CODEX_EXECUTABLE: executable,
        CDE_INSTALL_PSTACK: '1',
        CDE_INSTALL_DEEPSTACK: '0',
        CDE_INSTALL_PELE: '0',
        CDE_INSTALL_USAGE_WRAPUP: '0',
        CDE_INSTALL_SUBAGENT_MODELS: '0',
        CDE_INSTALL_SECURITY_GUIDANCE: '0',
        CDE_INSTALL_IBELICK_SKILLS: '0',
        CDE_INSTALL_SESSION_STRIP: '0',
        CDE_INSTALL_STANDING_RULES: '0',
    };
    const runSetup = (cloudFlag) => {
        const run = spawnSync(process.execPath, [INSTALLER_PATH], {
            cwd: PACKAGE_ROOT,
            encoding: 'utf8',
            env: { ...environment, CLAUDE_CODE_REMOTE: cloudFlag },
        });
        assert.equal(run.status, 0, run.stderr);
    };
    const pstackCommands = () => readFileSync(join(homeDirectory, 'pstack-commands.log'), 'utf8').trim().split('\n');
    return { claudeRoot, runSetup, pstackCommands };
}

function writeAccountSyncedPstack(claudeRoot) {
    const synced = join(claudeRoot, 'plugins', 'synced', 'org_account');
    mkdirSync(join(synced, 'pstack', 'skills'), { recursive: true });
    writeFileSync(join(synced, 'manifest.json'), JSON.stringify({
        plugins: [{ name: 'pstack', marketplaceName: 'pstack-claude' }],
    }));
}

function recordsPstack(claudeRoot) {
    const recordPath = join(claudeRoot, 'plugins', 'installed_plugins.json');
    if (!existsSync(recordPath)) return false;
    return PSTACK_PLUGIN_IDENTIFIER in JSON.parse(readFileSync(recordPath, 'utf8')).plugins;
}

for (const [label, cloudFlag, keepsCopy] of [
    ['a cloud rerun keeps the installed pstack', ' TRUE ', true],
    ['a rerun outside the cloud leaves pstack to the account sync', '', false],
]) {
    test(label, (context) => {
        const home = standInHome(context);
        home.runSetup(cloudFlag);
        assert.equal(recordsPstack(home.claudeRoot), true);
        writeAccountSyncedPstack(home.claudeRoot);
        const firstRunCommandCount = home.pstackCommands().length;
        home.runSetup(cloudFlag);
        assert.deepEqual(home.pstackCommands().slice(firstRunCommandCount), keepsCopy ? ['install', 'update'] : ['uninstall']);
        assert.equal(recordsPstack(home.claudeRoot), keepsCopy);
        assert.equal(existsSync(join(home.claudeRoot, ...INSTALLED_VERSION)), keepsCopy);
    });
}

test('a cloud rerun leaves a cache folder with no install record to the account sync', (context) => {
    const home = standInHome(context);
    mkdirSync(join(home.claudeRoot, ...INSTALLED_VERSION), { recursive: true });
    writeAccountSyncedPstack(home.claudeRoot);
    home.runSetup('true');
    assert.equal(recordsPstack(home.claudeRoot), false);
});
