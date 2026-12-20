import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

import { loadStatusCore } from './status_core.mjs';
import { DEFAULT_HEARTBEAT_SECONDS, readEmbeddedState, runCli, runDue, writeEmbeddedState } from './status_update.mjs';

process.env.CLAUDE_CODE_SESSION_ID = '';
const script_path = join(dirname(fileURLToPath(import.meta.url)), 'status_update.mjs');
const start_ms = Date.parse('2026-12-18T12:00:00.000Z');
const minute = 60_000;
const page_fixture = '<!DOCTYPE html><title>Run</title><script type="application/json" id="agent-status-state">null</script>';

function withFolder(body) {
    const folder = mkdtempSync(join(tmpdir(), 'agent-status-'));
    try { return body(folder); } finally { rmSync(folder, { recursive: true, force: true }); }
}

test('a run started, worked and finished through the updater stays valid and reads as finished', () => withFolder(folder => {
    const state_path = join(folder, 'state.json');
    runCli(['--state', state_path, '--updater', 'helper', '--title', 'Run', '--goal', 'Ship it', '--heartbeat', '600', 'init', 'plan|Plan|300', 'build|Build'], start_ms);
    runCli(['--state', state_path, 'start', 'plan', '--activity', 'Planning'], start_ms + minute);
    const midway = runCli(['--state', state_path, 'finish', 'plan', '--note', 'Plan agreed'], start_ms + 5 * minute);
    assert.equal(midway.tasks[0].note, 'Plan agreed');
    assert.equal(midway.current_task_id, undefined);
    runCli(['--state', state_path, 'start', 'build'], start_ms + 6 * minute);
    const finished = runCli(['--state', state_path, 'finish', 'build'], start_ms + 20 * minute);
    const status_view = loadStatusCore().view(JSON.parse(readFileSync(state_path, 'utf8')), start_ms + 20 * minute);
    assert.equal(status_view.status, 'finished');
    assert.equal(status_view.progress_percent, 100);
    assert.equal(finished.updated_at, new Date(start_ms + 20 * minute).toISOString());
    assert.equal(finished.updater, 'helper');
}));

test('a step that would leave the state invalid is refused and the file is left as it was', () => withFolder(folder => {
    const state_path = join(folder, 'state.json');
    const created = runCli(['--state', state_path, '--updater', 'helper', '--title', 'Run', '--goal', 'Ship it', 'init', 'only|Only task'], start_ms);
    assert.equal(created.heartbeat_seconds, 900);
    const before = readFileSync(state_path, 'utf8');
    assert.throws(() => runCli(['--state', state_path, 'finish', 'missing'], start_ms + minute), /no task with id "missing"/);
    assert.throws(() => runCli(['--state', state_path, 'estimate', 'only', '0'], start_ms + minute), /fails its checks:\n- Task 1 has an estimate of zero or less \(tasks\[0\]\.estimate_seconds must be a number from 1 to 2592000\)/);
    assert.equal(readFileSync(state_path, 'utf8'), before);
}));

test('the updater rewrites the state embedded in an exported page and the page reads it back', () => withFolder(folder => {
    const page_path = join(folder, 'page.html');
    writeFileSync(page_path, writeEmbeddedState(page_fixture, {
        schema: 'agent-status/1', title: 'Run </script> test', goal: 'Goal', activity: 'Idle', updater: 'helper',
        updated_at: new Date(start_ms).toISOString(), heartbeat_seconds: 600, tasks: [{ id: 'a', title: 'A', state: 'todo' }],
    }));
    runCli(['--html', page_path, 'start', 'a', '--activity', 'Doing A'], start_ms + minute);
    const page_html = readFileSync(page_path, 'utf8');
    assert.ok(!page_html.includes('Run </script> test'));
    const state = readEmbeddedState(page_html);
    assert.equal(state.title, 'Run </script> test');
    assert.equal(loadStatusCore().view(state, start_ms + minute).status, 'working');
}));

test('the command line prints the new state and exits 1 with the problems on a bad step', () => withFolder(folder => {
    const state_path = join(folder, 'state.json');
    const created = spawnSync(process.execPath, [script_path, '--state', state_path, '--updater', 'helper', '--title', 'Run', '--goal', 'Goal', 'init', 'a|A|60'], { encoding: 'utf8' });
    assert.equal(created.status, 0, created.stderr);
    assert.equal(JSON.parse(created.stdout).tasks[0].estimate_seconds, 60);
    const refused = spawnSync(process.execPath, [script_path, '--state', state_path, 'launch', 'a'], { encoding: 'utf8' });
    assert.equal(refused.status, 1);
    assert.match(refused.stderr, /unknown command "launch"/);
}));

test('the command line also runs when started through a linked folder', () => withFolder(folder => {
    const linked = join(folder, 'linked');
    symlinkSync(dirname(script_path), linked, process.platform === 'win32' ? 'junction' : 'dir');
    const state_path = join(folder, 'state.json');
    const created = spawnSync(process.execPath, [join(linked, 'status_update.mjs'), '--state', state_path, '--updater', 'helper', '--title', 'Run', '--goal', 'Goal', 'init', 'a|A'], { encoding: 'utf8' });
    assert.equal(created.status, 0, created.stderr);
    assert.equal(JSON.parse(created.stdout).tasks[0].id, 'a');
}));

test('the updater reopens, places and notes tasks as each command says, and names a missing status file', () => withFolder(folder => {
    const state_path = join(folder, 'state.json');
    runCli(['--state', state_path, '--updater', 'helper', '--title', 'Run', '--goal', 'Ship it', 'init', 'a|A', 'b|B'], start_ms);
    runCli(['--state', state_path, 'start', 'a'], start_ms + minute);
    runCli(['--state', state_path, 'finish', 'a'], start_ms + 2 * minute);
    const blocked = runCli(['--state', state_path, 'block', 'a', '--note', 'Broke again'], start_ms + 3 * minute);
    assert.deepEqual([blocked.tasks[0].state, blocked.tasks[0].finished_at, blocked.tasks[0].note], ['blocked', undefined, 'Broke again']);
    const added = runCli(['--state', state_path, 'add', 'c|C', '--after', 'a', '--note', 'Found late'], start_ms + 4 * minute);
    assert.deepEqual(added.tasks.map(task => task.id), ['a', 'c', 'b']);
    assert.equal(added.tasks[1].note, 'Found late');
    assert.throws(() => runCli(['--state', state_path, 'add', 'd|D', '--after', 'zzz'], start_ms + 5 * minute), /no task with id "zzz"/);
    const busy = runCli(['--state', state_path, 'activity', 'Reading', 'logs', '--note', 'ignored'], start_ms + 6 * minute);
    assert.equal(busy.activity, 'Reading logs');
    assert.throws(() => runCli(['add', 'x|X'], start_ms), /no status to update/);
}));

test('starting a new run inside a page keeps only the updater from the old run', () => withFolder(folder => {
    const page_path = join(folder, 'page.html');
    writeFileSync(page_path, page_fixture);
    runCli(['--html', page_path, '--updater', 'helper', '--title', 'Run', '--goal', 'Ship it', 'init', 'a|A'], start_ms);
    runCli(['--html', page_path, 'start', 'a'], start_ms + minute);
    const restarted = runCli(['--html', page_path, '--title', 'Run two', '--goal', 'Ship again', 'init', 'x|X'], start_ms + 2 * minute);
    assert.equal(restarted.current_task_id, undefined);
    assert.equal(restarted.updater, 'helper');
    assert.deepEqual(readEmbeddedState(readFileSync(page_path, 'utf8')).tasks.map(task => task.id), ['x']);
}));

test('a task started again after it finished counts its time from the new start', () => withFolder(folder => {
    const state_path = join(folder, 'state.json');
    runCli(['--state', state_path, '--updater', 'helper', '--title', 'Run', '--goal', 'Ship it', 'init', 'plan|Plan|300'], start_ms);
    runCli(['--state', state_path, 'start', 'plan'], start_ms + minute);
    runCli(['--state', state_path, 'finish', 'plan'], start_ms + 5 * minute);
    const reopened = runCli(['--state', state_path, 'start', 'plan'], start_ms + 120 * minute);
    assert.equal(reopened.tasks[0].started_at, new Date(start_ms + 120 * minute).toISOString());
}));

test('a blocked task started again keeps the work it did before the block', () => withFolder(folder => {
    const state_path = join(folder, 'state.json');
    runCli(['--state', state_path, '--updater', 'helper', '--title', 'Run', '--goal', 'Ship it', 'init', 'a|A|3600'], start_ms);
    runCli(['--state', state_path, 'start', 'a'], start_ms);
    runCli(['--state', state_path, 'block', 'a'], start_ms + 50 * minute);
    const resumed = runCli(['--state', state_path, 'start', 'a'], start_ms + 51 * minute);
    assert.equal(resumed.tasks[0].started_at, new Date(start_ms).toISOString());
}));

test('starting a task stamps its check, and once it lapses a write that skips the check is refused until a check step renews it', () => withFolder(folder => {
    const state_path = join(folder, 'state.json');
    const core = loadStatusCore();
    const statusAt = ms => core.view(JSON.parse(readFileSync(state_path, 'utf8')), ms).status;
    runCli(['--state', state_path, '--updater', 'helper', '--title', 'Run', '--goal', 'Ship it', '--heartbeat', '600', 'init', 'a|A'], start_ms);
    const started = runCli(['--state', state_path, 'start', 'a'], start_ms + minute);
    assert.equal(started.tasks[0].checked_at, new Date(start_ms + minute).toISOString());
    assert.equal(statusAt(start_ms + minute), 'working');
    runCli(['--state', state_path, 'heartbeat'], start_ms + 10 * minute);
    assert.equal(statusAt(start_ms + 10 * minute), 'working');
    const before_refusal = readFileSync(state_path, 'utf8');
    assert.throws(() => runCli(['--state', state_path, 'heartbeat'], start_ms + 12 * minute), /leaves a running task unchecked[\s\S]*check a --note/);
    assert.equal(readFileSync(state_path, 'utf8'), before_refusal);
    assert.equal(statusAt(start_ms + 12 * minute), 'unchecked');
    const checked = runCli(['--state', state_path, 'check', 'a', '--note', 'Two commits, tests green'], start_ms + 13 * minute);
    assert.equal(checked.tasks[0].checked_at, new Date(start_ms + 13 * minute).toISOString());
    assert.equal(checked.tasks[0].note, 'Two commits, tests green');
    assert.equal(statusAt(start_ms + 13 * minute), 'working');
}));

test('the check step refuses a task that is not in the list and leaves the file as it was', () => withFolder(folder => {
    const state_path = join(folder, 'state.json');
    runCli(['--state', state_path, '--updater', 'helper', '--title', 'Run', '--goal', 'Ship it', 'init', 'a|A'], start_ms);
    const before = readFileSync(state_path, 'utf8');
    assert.throws(() => runCli(['--state', state_path, 'check', 'missing'], start_ms + minute), /no task with id "missing"/);
    assert.equal(readFileSync(state_path, 'utf8'), before);
}));

test('the check step stamps only the task it names', () => withFolder(folder => {
    const state_path = join(folder, 'state.json');
    runCli(['--state', state_path, '--updater', 'helper', '--title', 'Run', '--goal', 'Ship it', 'init', 'a|A', 'b|B'], start_ms);
    runCli(['--state', state_path, 'start', 'a'], start_ms + minute);
    runCli(['--state', state_path, 'start', 'b'], start_ms + minute);
    const checked = runCli(['--state', state_path, 'check', 'b'], start_ms + 5 * minute);
    assert.deepEqual(checked.tasks.map(task => task.checked_at), [new Date(start_ms + minute).toISOString(), new Date(start_ms + 5 * minute).toISOString()]);
}));

test('with two lapsed running tasks, each check step goes through, and a write that clears neither is refused', () => withFolder(folder => {
    const state_path = join(folder, 'state.json');
    runCli(['--state', state_path, '--updater', 'helper', '--title', 'Run', '--goal', 'Ship it', '--heartbeat', '600', 'init', 'a|A', 'b|B'], start_ms);
    runCli(['--state', state_path, 'start', 'a'], start_ms + minute);
    runCli(['--state', state_path, 'start', 'b'], start_ms + minute);
    runCli(['--state', state_path, 'check', 'a', '--note', 'One commit'], start_ms + 20 * minute);
    assert.throws(() => runCli(['--state', state_path, 'heartbeat'], start_ms + 21 * minute), /leaves a running task unchecked[\s\S]*check b --note/);
    const checked = runCli(['--state', state_path, 'check', 'b', '--note', 'Tests green'], start_ms + 22 * minute);
    assert.equal(loadStatusCore().view(checked, start_ms + 22 * minute).status, 'working');
}));

test('a check step that repairs a saved status failing its checks goes through while another running task has lapsed', () => withFolder(folder => {
    const state_path = join(folder, 'state.json');
    runCli(['--state', state_path, '--updater', 'helper', '--title', 'Run', '--goal', 'Ship it', '--heartbeat', '600', 'init', 'a|A', 'b|B'], start_ms);
    runCli(['--state', state_path, 'start', 'a'], start_ms + minute);
    runCli(['--state', state_path, 'start', 'b'], start_ms + minute);
    const { updater, ...hand_written } = JSON.parse(readFileSync(state_path, 'utf8'));
    writeFileSync(state_path, `${JSON.stringify(hand_written)}\n`);
    assert.throws(() => runCli(['--state', state_path, '--updater', updater, 'heartbeat'], start_ms + 12 * minute), /leaves a running task unchecked/);
    const repaired = runCli(['--state', state_path, '--updater', updater, 'check', 'a', '--note', 'One commit'], start_ms + 12 * minute);
    assert.equal(repaired.updater, 'helper');
    assert.equal(repaired.tasks[0].checked_at, new Date(start_ms + 12 * minute).toISOString());
}));

test('a finish step that repairs a saved status failing its checks goes through like it would on a valid status', () => withFolder(folder => {
    const state_path = join(folder, 'state.json');
    runCli(['--state', state_path, '--updater', 'helper', '--title', 'Run', '--goal', 'Ship it', '--heartbeat', '600', 'init', 'a|A', 'b|B'], start_ms);
    runCli(['--state', state_path, 'start', 'a'], start_ms + minute);
    runCli(['--state', state_path, 'start', 'b'], start_ms + minute);
    const { updater, ...hand_written } = JSON.parse(readFileSync(state_path, 'utf8'));
    writeFileSync(state_path, `${JSON.stringify(hand_written)}\n`);
    const finished = runCli(['--state', state_path, '--updater', updater, 'finish', 'a', '--note', 'Merged'], start_ms + 12 * minute);
    assert.equal(finished.tasks[0].state, 'done');
}));

test('each check step goes through on a saved status with no updated_at while two running tasks have lapsed', () => withFolder(folder => {
    const state_path = join(folder, 'state.json');
    runCli(['--state', state_path, '--updater', 'helper', '--title', 'Run', '--goal', 'Ship it', '--heartbeat', '600', 'init', 'a|A', 'b|B'], start_ms);
    runCli(['--state', state_path, 'start', 'a'], start_ms + minute);
    runCli(['--state', state_path, 'start', 'b'], start_ms + minute);
    const { updated_at, ...hand_written } = JSON.parse(readFileSync(state_path, 'utf8'));
    assert.ok(updated_at);
    writeFileSync(state_path, `${JSON.stringify(hand_written)}\n`);
    runCli(['--state', state_path, 'check', 'a', '--note', 'One commit'], start_ms + 12 * minute);
    const checked = runCli(['--state', state_path, 'check', 'b', '--note', 'Tests green'], start_ms + 13 * minute);
    assert.equal(loadStatusCore().view(checked, start_ms + 13 * minute).status, 'working');
}));

test('a check on a task close to lapsing goes through while another task has lapsed, in the order due lists them', () => withFolder(folder => {
    const state_path = join(folder, 'state.json');
    runCli(['--state', state_path, '--updater', 'helper', '--title', 'Run', '--goal', 'Ship it', '--heartbeat', '600', 'init', 'a|A', 'b|B'], start_ms);
    runCli(['--state', state_path, 'start', 'a'], start_ms);
    runCli(['--state', state_path, 'start', 'b'], start_ms);
    runCli(['--state', state_path, 'check', 'a', '--note', 'One commit'], start_ms + 5 * minute);
    runCli(['--state', state_path, 'check', 'a', '--note', 'Two commits'], start_ms + 11 * minute);
    const checked = runCli(['--state', state_path, 'check', 'b', '--note', 'Tests green'], start_ms + 11 * minute);
    assert.equal(loadStatusCore().view(checked, start_ms + 11 * minute).status, 'working');
}));

function startRun(folder, all_specs, all_starts) {
    const state_path = join(folder, 'state.json');
    runCli(['--state', state_path, '--updater', 'helper', '--title', 'Run', '--goal', 'Ship it', '--heartbeat', '600', 'init', ...all_specs], start_ms);
    for (const each_id of all_starts) runCli(['--state', state_path, 'start', each_id], start_ms + minute);
    return state_path;
}

test('due lists nothing while every running task and the status stay fresh past the default margin', () => withFolder(folder => {
    const state_path = startRun(folder, ['a|A'], ['a']);
    const before = readFileSync(state_path, 'utf8');
    assert.deepEqual(runDue(['--state', state_path, 'due'], start_ms + 2 * minute), []);
    assert.equal(readFileSync(state_path, 'utf8'), before);
}));

test('due names a running task whose check will lapse inside the default margin of half a heartbeat, and no other', () => withFolder(folder => {
    const state_path = startRun(folder, ['a|Alpha', 'b|Beta'], ['a', 'b']);
    runCli(['--state', state_path, 'check', 'b'], start_ms + 8 * minute);
    assert.deepEqual(runDue(['--state', state_path, 'due'], start_ms + 9 * minute), ['a: Alpha, last checked 8 min ago']);
}));

test('due says the status is due for a write when the write will pass its heartbeat inside the margin', () => withFolder(folder => {
    const state_path = startRun(folder, ['a|A'], []);
    assert.deepEqual(runDue(['--state', state_path, 'due'], start_ms + 4 * minute), []);
    assert.deepEqual(runDue(['--state', state_path, 'due'], start_ms + 8 * minute), ['status: last written 8 min ago, due for a write']);
}));

test('due reads its margin from --within and treats a finished run as never due', () => withFolder(folder => {
    const state_path = startRun(folder, ['a|A'], ['a']);
    assert.deepEqual(runDue(['--state', state_path, 'due', '--within', '0'], start_ms + 2 * minute), []);
    assert.equal(runDue(['--state', state_path, 'due', '--within', '1200'], start_ms + 2 * minute).length, 2);
    assert.throws(() => runDue(['--state', state_path, 'due', '--within', '-5'], start_ms), /--within must be/);
    runCli(['--state', state_path, 'finish', 'a'], start_ms + 3 * minute);
    assert.deepEqual(runDue(['--state', state_path, 'due', '--within', '99999'], start_ms + 4 * minute), []);
}));

test('due pins its default margin at half a heartbeat: a task just under half is not listed and one just over is', () => withFolder(folder => {
    const state_path = startRun(folder, ['a|A'], ['a']);
    const checked_ms = start_ms + minute;
    assert.deepEqual(runDue(['--state', state_path, 'due'], checked_ms + 299_000), []);
    assert.ok(runDue(['--state', state_path, 'due'], checked_ms + 301_000).some(each_line => each_line.startsWith('a: ')));
}));

test('the due command exits 0 when nothing is due, 1 when a task is due and 2 on any error', () => withFolder(folder => {
    const state_path = join(folder, 'state.json');
    const now_ms = Date.now();
    runCli(['--state', state_path, '--updater', 'helper', '--title', 'Run', '--goal', 'Ship it', '--heartbeat', '600', 'init', 'a|A'], now_ms);
    runCli(['--state', state_path, 'start', 'a'], now_ms);
    const bad_path = join(folder, 'bad.json');
    writeFileSync(bad_path, '{"schema":"agent-status/1"}');
    const exitCodeOf = all_arguments => spawnSync(process.execPath, [script_path, ...all_arguments], { encoding: 'utf8' }).status;
    assert.equal(exitCodeOf(['--state', state_path, 'due']), 0);
    assert.equal(exitCodeOf(['--state', state_path, 'due', '--within', '1200']), 1);
    assert.equal(exitCodeOf(['--state', join(folder, 'missing.json'), 'due']), 2);
    assert.equal(exitCodeOf(['--state', bad_path, 'due']), 2);
    assert.equal(exitCodeOf(['--state', state_path, 'due', '--within', '-5']), 2);
    assert.equal(exitCodeOf(['--state', state_path, 'due', '--within', '']), 2);
    assert.equal(exitCodeOf(['--state', state_path, 'due', '--within']), 2);
    assert.equal(exitCodeOf(['--state', state_path, 'launch', 'a']), 1);
}));

test('a tick every third of the heartbeat keeps the page working one second before each write, even with two slow ticks', () => withFolder(folder => {
    const state_path = join(folder, 'state.json');
    const core = loadStatusCore();
    const statusAt = ms => core.view(JSON.parse(readFileSync(state_path, 'utf8')), ms).status;
    const tick_ms = 200_000;
    const all_slow_ticks = [4, 8];
    runCli(['--state', state_path, '--updater', 'helper', '--title', 'Run', '--goal', 'Ship it', '--heartbeat', '600', 'init', 'a|A|99999'], start_ms);
    runCli(['--state', state_path, 'start', 'a'], start_ms);
    let write_count = 0;
    for (let tick = 1; tick <= 12; tick += 1) {
        const tick_at = start_ms + tick * tick_ms;
        assert.equal(statusAt(tick_at - 1000), 'working');
        if (!runDue(['--state', state_path, 'due'], tick_at).length) continue;
        const write_at = tick_at + (all_slow_ticks.includes(tick) ? 45_000 : 20_000);
        assert.equal(statusAt(write_at - 1000), 'working');
        runCli(['--state', state_path, 'check', 'a'], write_at);
        write_count += 1;
    }
    assert.ok(write_count >= 3);
}));

test('init with no task list starts the standard phases, push and pre-PR passes included, and flags a 15-minute silence as stale', () => withFolder(folder => {
    const state_path = join(folder, 'state.json');
    const created = runCli(['--state', state_path, '--updater', 'helper', '--title', 'Run', '--goal', 'Ship it', 'init'], start_ms);
    assert.equal(created.heartbeat_seconds, DEFAULT_HEARTBEAT_SECONDS);
    assert.equal(DEFAULT_HEARTBEAT_SECONDS, 900);
    assert.deepEqual(created.tasks.map(task => task.id), ['plan', 'build', 'verify', 'push', 'passes', 'pr']);
    assert.equal(created.tasks.find(task => task.id === 'passes').title, 'Pre-PR passes');
    const core = loadStatusCore();
    assert.notEqual(core.view(created, start_ms + 15 * minute).status, 'stale');
    assert.equal(core.view(created, start_ms + 15 * minute + 1000).status, 'stale');
}));

test('a status with no heartbeat_seconds fails its checks', () => {
    const state = {
        schema: 'agent-status/1', title: 'Run', goal: 'Goal', activity: 'Idle', updater: 'helper',
        updated_at: new Date(start_ms).toISOString(), tasks: [{ id: 'push', title: 'Push the branch', state: 'todo' }],
    };
    const all_problems = loadStatusCore().validate(state, start_ms);
    assert.ok(all_problems.some(problem => problem.detail.includes('heartbeat_seconds')), JSON.stringify(all_problems));
});

test('a check on a finished task is refused while a running task has lapsed', () => withFolder(folder => {
    const state_path = join(folder, 'state.json');
    runCli(['--state', state_path, '--updater', 'helper', '--title', 'Run', '--goal', 'Ship it', '--heartbeat', '600', 'init', 'plan|Plan', 'build|Build'], start_ms);
    runCli(['--state', state_path, 'finish', 'plan'], start_ms);
    runCli(['--state', state_path, 'start', 'build'], start_ms);
    const before = readFileSync(state_path, 'utf8');
    assert.throws(() => runCli(['--state', state_path, 'check', 'plan', '--note', 'Plan agreed'], start_ms + 12 * minute), /leaves a running task unchecked[\s\S]*check build --note/);
    assert.equal(readFileSync(state_path, 'utf8'), before);
}));

test('a repeated check on a fresh task is refused while another running task has lapsed', () => withFolder(folder => {
    const state_path = join(folder, 'state.json');
    runCli(['--state', state_path, '--updater', 'helper', '--title', 'Run', '--goal', 'Ship it', '--heartbeat', '600', 'init', 'a|A', 'b|B'], start_ms);
    runCli(['--state', state_path, 'start', 'a'], start_ms);
    runCli(['--state', state_path, 'start', 'b'], start_ms);
    runCli(['--state', state_path, 'check', 'b', '--note', 'One commit'], start_ms + 12 * minute);
    const before = readFileSync(state_path, 'utf8');
    assert.throws(() => runCli(['--state', state_path, 'check', 'b', '--note', 'Two commits'], start_ms + 13 * minute), /leaves a running task unchecked[\s\S]*check a --note/);
    assert.equal(readFileSync(state_path, 'utf8'), before);
}));

test('a new run starts inside a page whose saved status has no heartbeat', () => withFolder(folder => {
    const page_path = join(folder, 'page.html');
    writeFileSync(page_path, page_fixture);
    runCli(['--html', page_path, '--updater', 'helper', '--title', 'Run', '--goal', 'Ship it', 'init', 'a|A'], start_ms);
    const saved_without_heartbeat = readEmbeddedState(readFileSync(page_path, 'utf8'));
    delete saved_without_heartbeat.heartbeat_seconds;
    writeFileSync(page_path, writeEmbeddedState(readFileSync(page_path, 'utf8'), saved_without_heartbeat));
    const restarted = runCli(['--html', page_path, '--title', 'Run two', '--goal', 'Ship again', 'init', 'x|X'], start_ms + minute);
    assert.deepEqual(restarted.tasks.map(task => task.id), ['x']);
}));

test('eta updates items, item timing, concurrency, range, and dependencies, and refuses bad specs', () => withFolder(folder => {
    const state_path = join(folder, 'state.json');
    runCli(['--state', state_path, '--updater', 'helper', '--title', 'Run', '--goal', 'Ship it', 'init', 'a|A', 'b|B'], start_ms);
    const updated = runCli([
        '--state', state_path, 'eta', 'a',
        '--items', '4/10', '--item-seconds', '120,240,420', '--concurrency', '2',
        '--note', 'Four merged',
    ], start_ms + minute);
    assert.deepEqual(updated.tasks[0].items, { done: 4, total: 10 });
    assert.deepEqual(updated.tasks[0].item_seconds, { low: 120, mid: 240, high: 420 });
    assert.equal(updated.tasks[0].concurrency, 2);
    assert.equal(updated.tasks[0].note, 'Four merged');
    const ranged = runCli(['--state', state_path, 'eta', 'b', '--range', '300,900', '--depends-on', 'a'], start_ms + 2 * minute);
    assert.deepEqual(ranged.tasks[1].estimate_range_seconds, { low: 300, high: 900 });
    assert.deepEqual(ranged.tasks[1].depends_on, ['a']);
    const before_refusal = readFileSync(state_path, 'utf8');
    assert.throws(() => runCli(['--state', state_path, 'eta', 'a', '--items', '12/10'], start_ms + 3 * minute), /invalid item counts/);
    assert.throws(() => runCli(['--state', state_path, 'eta', 'a', '--items', '/10'], start_ms + 3 * minute), /done\/total whole numbers/);
    assert.throws(() => runCli(['--state', state_path, 'eta', 'a', '--item-seconds', '10,,30'], start_ms + 3 * minute), /3 comma-separated numbers/);
    assert.throws(() => runCli(['--state', state_path, 'eta', 'a', '--item-seconds', '10,20'], start_ms + 3 * minute), /3 comma-separated numbers/);
    assert.throws(() => runCli(['--state', state_path, 'eta', 'a', '--depends-on', 'b'], start_ms + 3 * minute), /waiting loop/);
    assert.equal(readFileSync(state_path, 'utf8'), before_refusal);
    const cleared = runCli(['--state', state_path, 'eta', 'b', '--depends-on', 'none'], start_ms + 3 * minute);
    assert.equal(cleared.tasks[1].depends_on, undefined);
}));
