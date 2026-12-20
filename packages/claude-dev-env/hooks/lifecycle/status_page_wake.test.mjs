import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

import { runCli } from '../../.agents/skills/agent-status-page/status_update.mjs';
import { runHook } from './status_page_wake.mjs';

const hooks_directory = dirname(dirname(fileURLToPath(import.meta.url)));
const hook_path = join(hooks_directory, 'lifecycle', 'status_page_wake.mjs');
const session_id = 'incident-session';
const minute = 60_000;

async function withHome(body) {
    const home = mkdtempSync(join(tmpdir(), 'status-wake-'));
    try { return await body(home, join(home, '.claude', 'state', 'agent-status-runs')); } finally { rmSync(home, { recursive: true, force: true }); }
}

function startIncidentRun(home, runs_directory, written_ms) {
    const state_path = join(home, 'run.json');
    runCli(['--state', state_path, '--updater', 'perf agent', '--title', 'Perf run', '--goal', 'Faster replay', '--heartbeat', '1200', 'init', 'replay|Replay|2400'], written_ms, session_id, runs_directory);
    runCli(['--state', state_path, 'start', 'replay'], written_ms, session_id, runs_directory);
    return state_path;
}

function stopHook(home, stop_session_id = session_id) {
    return spawnSync(process.execPath, [hook_path], { input: JSON.stringify({ session_id: stop_session_id }), env: { ...process.env, HOME: home, USERPROFILE: home }, encoding: 'utf8' });
}

test('should register the wake on Stop with asyncRewake so an ended turn is woken', () => {
    const all_stop_hooks = JSON.parse(readFileSync(join(hooks_directory, 'hooks.json'), 'utf8')).hooks.Stop.flatMap(group => group.hooks);
    const wake = all_stop_hooks.find(hook => hook.command.includes('hooks/lifecycle/status_page_wake.mjs'));
    assert.ok(wake, 'no Stop hook wakes the agent for its status page');
    assert.equal(wake.asyncRewake, true);
    assert.ok(wake.timeout > 540);
});

test('should wake the agent when its page was written 16 minutes ago on a 20 minute heartbeat', () => withHome((home, runs_directory) => {
    startIncidentRun(home, runs_directory, Date.now() - 16 * minute);
    const result = stopHook(home);
    assert.equal(result.status, 2, result.stderr);
    assert.match(result.stderr, /The status page "Perf run" was last written at .* and goes stale at /);
}));

test('should stay quiet when a newer write lands while it sleeps', () => withHome(async (home, runs_directory) => {
    const state_path = startIncidentRun(home, runs_directory, Date.now() - minute);
    const pending_wake = runHook(JSON.stringify({ session_id }), 0.2, runs_directory);
    runCli(['--state', state_path, 'check', 'replay'], Date.now(), session_id, runs_directory);
    assert.equal(await pending_wake, null);
    assert.match(await runHook(JSON.stringify({ session_id }), 0.2, runs_directory), /The status page "Perf run"/);
}));

test('should wake once when two stops sleep on the same run', () => withHome(async (home, runs_directory) => {
    startIncidentRun(home, runs_directory, Date.now() - minute);
    const all_wakes = await Promise.all([0.3, 0.2].map(seconds => runHook(JSON.stringify({ session_id }), seconds, runs_directory)));
    assert.deepEqual(all_wakes.map(wake => wake !== null), [false, true]);
    assert.equal(existsSync(join(runs_directory, `${session_id}.armed`)), false);
}));

test('should stay quiet for a finished run, another session, or with no recorded run', () => withHome((home, runs_directory) => {
    assert.equal(stopHook(home).status, 0);
    const state_path = startIncidentRun(home, runs_directory, Date.now() - 16 * minute);
    assert.equal(stopHook(home, 'other-session').status, 0);
    runCli(['--state', state_path, 'finish', 'replay'], Date.now(), session_id, runs_directory);
    const finished = stopHook(home);
    assert.equal(finished.status, 0);
    assert.equal(finished.stderr, '');
}));

test('should load from the installed layout where the status page skill sits at skills/agent-status-page', () => withHome(home => {
    const installed_hook_directory = join(home, 'hooks', 'lifecycle');
    mkdirSync(installed_hook_directory, { recursive: true });
    cpSync(hook_path, join(installed_hook_directory, 'status_page_wake.mjs'));
    cpSync(join(hooks_directory, '..', '.agents', 'skills', 'agent-status-page'), join(home, 'skills', 'agent-status-page'), { recursive: true });
    const result = spawnSync(process.execPath, [join(installed_hook_directory, 'status_page_wake.mjs')], { input: JSON.stringify({ session_id }), env: { ...process.env, HOME: home, USERPROFILE: home }, encoding: 'utf8' });
    assert.equal(result.status, 0, result.stderr);
    assert.doesNotMatch(result.stderr, /ERR_MODULE_NOT_FOUND/);
}));
