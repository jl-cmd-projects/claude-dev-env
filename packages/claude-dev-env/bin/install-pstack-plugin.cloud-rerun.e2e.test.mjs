import { test } from 'node:test';
import { strict as assert } from 'node:assert';
import { chmodSync, existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { PSTACK_PLUGIN_IDENTIFIER, PSTACK_PLUGIN_SPEC, installMarketplacePlugins } from './install-pstack-plugin.mjs';

const STAND_IN_CLI = `
const { mkdirSync, rmSync, writeFileSync } = require('node:fs');
const { join } = require('node:path');
const [group, verb, identifier] = process.argv.slice(2);
const plugins = join(process.env.CLAUDE_CONFIG_DIR, 'plugins');
if (group === 'plugin' && (verb === 'install' || verb === 'uninstall')) {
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
    const root = mkdtempSync(join(tmpdir(), 'cloud-rerun-'));
    context.after(() => rmSync(root, { recursive: true, force: true }));
    const script = join(root, 'claude-stand-in.cjs');
    writeFileSync(script, STAND_IN_CLI);
    const isWindows = process.platform === 'win32';
    const executable = join(root, isWindows ? 'claude.cmd' : 'claude');
    writeFileSync(executable, isWindows
        ? `@"${process.execPath}" "${script}" %*\r\n`
        : `#!/bin/sh\nexec "${process.execPath}" "${script}" "$@"\n`);
    chmodSync(executable, 0o755);
    return { claudeRoot: join(root, '.claude'), executable };
}

function writeAccountSyncedPstack(claudeRoot) {
    const synced = join(claudeRoot, 'plugins', 'synced', 'org_account');
    mkdirSync(join(synced, 'pstack', 'skills'), { recursive: true });
    writeFileSync(join(synced, 'manifest.json'), JSON.stringify({
        plugins: [{ name: 'pstack', marketplaceName: 'pstack-claude' }],
    }));
}

function runSetup({ claudeRoot, executable }, environment) {
    return installMarketplacePlugins(
        [PSTACK_PLUGIN_SPEC],
        { claudeRoot, hosts: ['claude'], environment: { CDE_CLAUDE_EXECUTABLE: executable, ...environment } },
        { writeLine: () => {} },
    );
}

const INSTALLED_VERSION = ['plugins', 'cache', 'pstack-claude', 'pstack', '0.9.155'];

for (const [label, environment, expectedStatus] of [
    ['a cloud rerun keeps the installed pstack', { CLAUDE_CODE_REMOTE: 'true' }, 'installed'],
    ['a rerun outside the cloud leaves pstack to the account sync', { CLAUDE_CODE_REMOTE: '' }, 'skipped'],
]) {
    test(label, (context) => {
        const home = standInHome(context);
        assert.equal(runSetup(home, environment).status, 'installed');
        writeAccountSyncedPstack(home.claudeRoot);
        assert.equal(runSetup(home, environment).status, expectedStatus);
        assert.equal(existsSync(join(home.claudeRoot, ...INSTALLED_VERSION)), expectedStatus === 'installed');
    });
}

test('a cloud rerun leaves a cache folder with no install record to the account sync', (context) => {
    const home = standInHome(context);
    mkdirSync(join(home.claudeRoot, ...INSTALLED_VERSION), { recursive: true });
    writeAccountSyncedPstack(home.claudeRoot);
    assert.equal(runSetup(home, { CLAUDE_CODE_REMOTE: 'true' }).status, 'skipped', PSTACK_PLUGIN_IDENTIFIER);
});
