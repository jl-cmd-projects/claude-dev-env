import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../', import.meta.url));
const source = join(root, '.agents', 'skills');
const names = readdirSync(source).filter(name => existsSync(join(source, name, 'SKILL.md')));

function sandbox(t) {
    const home = mkdtempSync(join(tmpdir(), 'cde-cloud-'));
    t.after(() => rmSync(home, { recursive: true, force: true }));
    const env = {
        ...process.env, HOME: home, USERPROFILE: home, CODEX_HOME: join(home, '.codex'),
        CLAUDE_CONFIG_DIR: join(home, '.claude'), GIT_CONFIG_GLOBAL: join(home, '.gitconfig'),
        PATH: home, CDE_INSTALL_PELE: '0',
    };
    const run = (...flags) => spawnSync(process.execPath, [join(root, 'bin', 'install.mjs'), '--cloud-plugin', ...flags], {
        cwd: home, env, encoding: 'utf8', timeout: 15000,
    });
    return { home, run, env };
}

test('personal skills read their instructions and sibling files without installing anything', t => {
    const { home, run } = sandbox(t);
    for (const [name, support] of [
        ['cleanup', 'reference/full-mode.md'],
        ['target-sweep', 'scripts/classify_target.mjs'],
    ]) {
        const result = run('--read', name);
        assert.equal(result.status, 0, result.stderr);
        const directory = join(source, name);
        assert.equal(result.stdout, directory + '\n' + readFileSync(join(directory, 'SKILL.md'), 'utf8'));
        assert.ok(existsSync(join(result.stdout.split('\n')[0], support)));
    }
    for (const args of [[], ['missing'], ['../skills/cleanup'], ['cleanup', '--export', 'copy']]) {
        assert.notEqual(run('--read', ...args).status, 0);
    }
    assert.deepEqual(readdirSync(home), []);
});

test('export builds a standalone plugin and leaves existing destinations and clients alone', t => {
    const { home, run } = sandbox(t);
    const plugin = join(home, 'plugin');
    const result = run('--export', plugin);
    assert.equal(result.status, 0, result.stderr);
    assert.deepEqual(readdirSync(home), ['plugin']);
    const manifest = JSON.parse(readFileSync(join(plugin, '.codex-plugin', 'plugin.json')));
    assert.equal(manifest.name, 'claude-dev-env');
    assert.equal(manifest.version, JSON.parse(readFileSync(join(root, 'package.json'))).version);
    assert.equal(manifest.skills, './skills/');
    assert.deepEqual(readdirSync(plugin).sort(), ['.codex-plugin', 'skills']);
    for (const name of [...names.map(name => name + '/SKILL.md'), 'target-sweep/agents/openai.yaml',
        'target-sweep/scripts/classify_target.mjs', 'cleanup/reference/full-mode.md']) {
        assert.deepEqual(readFileSync(join(plugin, 'skills', name)), readFileSync(join(source, name)));
    }
    assert.notEqual(run('--export', plugin).status, 0);
    assert.notEqual(run('--only', 'core').status, 0);
    assert.deepEqual(readdirSync(home), ['plugin']);
});

test('a missing Codex client cannot report a cloud install', t => {
    const { run } = sandbox(t);
    const result = run();
    assert.equal(result.status, 1);
    assert.match(result.stderr, /codex/i);
    assert.doesNotMatch(result.stdout, /verified/i);
});

test('private setup verifies a second session, retries safely and rejects incomplete catalogs', t => {
    const { home, run, env } = sandbox(t);
    const client = join(home, 'client.mjs');
    writeFileSync(client, `
        import { appendFileSync, existsSync, readFileSync, writeFileSync } from 'node:fs';
        import { createInterface } from 'node:readline';
        import { join } from 'node:path';
        import assert from 'node:assert/strict';
        const plugin = {
            name: 'claude-dev-env', id: 'claude-dev-env@workspace-shared-with-me',
            remotePluginId: 'plugins_123', shareContext: { discoverability: 'PRIVATE' },
            installed: existsSync('installed'), enabled: true,
        };
        const skills = ${JSON.stringify(names)}.map(name => ({ name, enabled: name !== process.env.DISABLED }));
        for await (const line of createInterface({ input: process.stdin })) {
            const { id, method, params } = JSON.parse(line);
            appendFileSync('events', method + '\\n');
            if (method === 'initialized') continue;
            let result = {};
            if (method === 'plugin/share/list') result.data = existsSync('saved') ? [{ plugin }] : [];
            if (method === 'plugin/share/save') {
                assert.equal(params.discoverability, 'PRIVATE');
                assert.equal(params.shareTargets, undefined);
                assert.ok(existsSync(join(params.pluginPath, 'skills', 'cleanup', 'SKILL.md')));
                writeFileSync('saved', '');
                result.remotePluginId = plugin.remotePluginId;
            }
            if (method === 'plugin/install') {
                assert.equal(params.pluginName, plugin.remotePluginId);
                writeFileSync('installed', '');
            }
            if (method === 'plugin/read') result.plugin = { summary: plugin, skills };
            if (method === 'plugin/skill/read') {
                const file = join(${JSON.stringify(source)}, params.skillName, 'SKILL.md');
                result.contents = process.env.STALE || readFileSync(file, 'utf8');
            }
            console.log(JSON.stringify({ id, result }));
        }
    `);
    if (process.platform === 'win32') {
        writeFileSync(join(home, 'codex.cmd'), `@"${process.execPath}" "${client}"\r\n`);
    } else {
        writeFileSync(join(home, 'codex'), `#!/bin/sh\nexec "${process.execPath}" "${client}"\n`, { mode: 0o755 });
    }
    for (let attempt = 0; attempt < 2; attempt++) {
        const result = run();
        assert.equal(result.status, 0, result.stderr);
        assert.match(result.stdout, new RegExp('Verified ' + names.length));
    }
    const events = readFileSync(join(home, 'events'), 'utf8').trim().split('\n');
    assert.equal(events.filter(method => method === 'plugin/share/save').length, 1);
    assert.equal(events.filter(method => method === 'plugin/install').length, 1);
    assert.equal(events.filter(method => method === 'initialize').length, 4);
    env.DISABLED = 'target-sweep';
    const disabled = run();
    assert.equal(disabled.status, 1);
    assert.match(disabled.stderr, /target-sweep/);
    delete env.DISABLED;
    env.STALE = 'old release';
    const stale = run();
    assert.equal(stale.status, 1);
    assert.match(stale.stderr, /differs/);
});
