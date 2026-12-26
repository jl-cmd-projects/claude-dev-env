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
