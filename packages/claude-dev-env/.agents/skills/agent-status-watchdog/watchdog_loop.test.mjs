import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';

import fc from 'fast-check';

import { loadWatchdogCore } from './watchdog_core.mjs';
import { runLoop } from './watchdog_loop.mjs';
import { buildMessages, leaseVerdict, parseOptions, spellDuration, tick } from './watchdog_tick.mjs';

const core = loadWatchdogCore();
const runs = { numRuns: Number(process.env.WATCHDOG_PROPERTY_RUNS ?? 200) };
const base_ms = Date.parse('2026-12-18T12:00:00.000Z');
const iso = time_ms => new Date(time_ms).toISOString();
const SHORT_FORM_PATTERN = /\b\d+(\.\d+)?\s?(s|m|h|ms|min|mins|sec|secs|hr|hrs)\b|\b(PR|CI|ETA)\b/;
const BANNED_WORD_PATTERN = /\b(real|really|real-world|actual|actually|genuine|genuinely|truly)\b/i;

const openState = heartbeat_seconds => ({
    schema: 'agent-status/1', title: 'Speed-up run', goal: 'Finish', activity: 'Timing the biggest suite', updater: 'helper',
    updated_at: iso(base_ms), heartbeat_seconds, tasks: [{ id: 'a', title: 'Time the suite', state: 'active' }],
});

function scratchFolder() {
    return mkdtempSync(join(tmpdir(), 'watchdog-loop-'));
}

function fakeWorld(start_ms) {
    let now_ms = start_ms;
    const all_sent = [];
    return {
        all_sent,
        clock: () => now_ms,
        sleep: async milliseconds => { now_ms += milliseconds; },
        run_command: (command, input_text) => {
            all_sent.push({ command, text: input_text.trim(), at_seconds: (now_ms - base_ms) / 1000 });
            return { status: 0, stdout: '', stderr: '' };
        },
    };
}

test('every message spells out its units and avoids short forms and banned words', () => {
    fc.assert(fc.property(fc.integer({ min: 30, max: 86_400 }), fc.array(fc.integer({ min: 0, max: 200_000_000 }), { minLength: 1, maxLength: 30 }), (heartbeat, all_offsets) => {
        const state = openState(heartbeat);
        let memory = core.EMPTY_MEMORY;
        for (const offset_ms of [...all_offsets].sort((left, right) => left - right)) {
            const decision = core.decide(state, memory, base_ms + offset_ms, {});
            memory = decision.memory;
            for (const text of Object.values(buildMessages(state, decision, {}))) {
                assert.doesNotMatch(text, SHORT_FORM_PATTERN);
                assert.doesNotMatch(text, BANNED_WORD_PATTERN);
            }
        }
    }), runs);
});

test('spelled durations name each unit in full', () => {
    assert.equal(spellDuration(181), '3 minutes 1 second');
    assert.equal(spellDuration(300), '5 minutes');
    assert.equal(spellDuration(3720), '1 hour 2 minutes');
    assert.equal(spellDuration(0), '0 seconds');
});

test('the loop nudges at 181 and 241 seconds and flags the owner once at 301 seconds', async () => {
    const folder = scratchFolder();
    writeFileSync(join(folder, 'status.json'), JSON.stringify(openState(300)));
    const world = fakeWorld(base_ms);
    const options = {
        status: join(folder, 'status.json'), memory: join(folder, 'memory.json'), nudge_command: 'nudge', flag_command: 'flag', max_checks: '40',
    };
    await runLoop(options, world);
    const all_nudges = world.all_sent.filter(sent => sent.command === 'nudge').map(sent => sent.at_seconds);
    const all_flags = world.all_sent.filter(sent => sent.command === 'flag').map(sent => sent.at_seconds);
    assert.deepEqual(all_nudges.slice(0, 3), [180.001, 240.001, 300.001].map(Math.ceil));
    assert.deepEqual(all_flags, [301]);
});

test('the owner is flagged at most once in one quiet spell, however long it lasts', async () => {
    await fc.assert(fc.asyncProperty(fc.integer({ min: 30, max: 3600 }), fc.integer({ min: 5, max: 80 }), async (heartbeat, checks) => {
        const folder = scratchFolder();
        writeFileSync(join(folder, 'status.json'), JSON.stringify(openState(heartbeat)));
        const world = fakeWorld(base_ms);
        await runLoop({ status: join(folder, 'status.json'), memory: join(folder, 'memory.json'), nudge_command: 'nudge', flag_command: 'flag', max_checks: String(checks) }, world);
        assert.ok(world.all_sent.filter(sent => sent.command === 'flag').length <= 1);
        const first_flag = world.all_sent.find(sent => sent.command === 'flag');
        const first_nudge = world.all_sent.find(sent => sent.command === 'nudge');
        if (first_flag) assert.ok(first_nudge && first_nudge.at_seconds < first_flag.at_seconds);
    }), { numRuns: 60 });
});

test('the loop does not sleep after its last check', async () => {
    const world = fakeWorld(base_ms);
    let sleeps = 0;
    const outcome = await runLoop({ status: '/nonexistent/status.json', max_checks: '2' }, { ...world, sleep: async () => { sleeps += 1; } });
    assert.deepEqual(outcome, { ended_by: 'max_checks', checks: 2 });
    assert.equal(sleeps, 1);
});

test('the loop stops at once while the stop file exists', async () => {
    const folder = scratchFolder();
    writeFileSync(join(folder, 'STOP'), '');
    const world = fakeWorld(base_ms);
    const outcome = await runLoop({ status: join(folder, 'missing.json'), stop_file: join(folder, 'STOP'), nudge_command: 'nudge', max_checks: '3' }, world);
    assert.deepEqual(outcome, { ended_by: 'stop_file', checks: 0 });
    assert.deepEqual(world.all_sent, []);
});

test('the loop ends when the run is finished and sends nothing', async () => {
    const folder = scratchFolder();
    const state = { ...openState(300), tasks: [{ id: 'a', title: 'Time the suite', state: 'done', finished_at: iso(base_ms) }] };
    writeFileSync(join(folder, 'status.json'), JSON.stringify(state));
    const world = fakeWorld(base_ms + 10_000_000);
    const outcome = await runLoop({ status: join(folder, 'status.json'), nudge_command: 'nudge', flag_command: 'flag', max_checks: '5' }, world);
    assert.equal(outcome.ended_by, 'finished');
    assert.deepEqual(world.all_sent, []);
});

test('a failing status command sends nothing and keeps the alerts of the quiet spell', async () => {
    const folder = scratchFolder();
    const status_text = JSON.stringify(openState(300));
    const world = fakeWorld(base_ms + 400_000);
    let reads = 0;
    const run_command = (command, input_text) => {
        if (command !== 'read-status') return world.run_command(command, input_text);
        reads += 1;
        return reads % 2 === 0 ? { status: 2, stdout: '', stderr: 'no access' } : { status: 0, stdout: status_text, stderr: '' };
    };
    await runLoop({ status_command: 'read-status', memory: join(folder, 'memory.json'), nudge_command: 'nudge', flag_command: 'flag', max_checks: '12' }, { ...world, run_command });
    assert.equal(world.all_sent.filter(sent => sent.command === 'flag').length, 1);
    assert.equal(world.all_sent.filter(sent => sent.command === 'nudge').length, 1);
    assert.ok(!world.all_sent.some(sent => sent.text.includes('cannot read')));
});

test('a failed owner flag is sent again at the next check of the same quiet spell', async () => {
    const folder = scratchFolder();
    writeFileSync(join(folder, 'status.json'), JSON.stringify(openState(300)));
    const world = fakeWorld(base_ms + 400_000);
    let flag_attempts = 0;
    const run_command = (command, input_text) => {
        if (command !== 'flag') return world.run_command(command, input_text);
        flag_attempts += 1;
        world.all_sent.push({ command, text: input_text.trim() });
        return { status: flag_attempts === 1 ? 1 : 0, stdout: '', stderr: '' };
    };
    await runLoop({ status: join(folder, 'status.json'), memory: join(folder, 'memory.json'), nudge_command: 'nudge', flag_command: 'flag', max_checks: '20' }, { ...world, run_command });
    assert.equal(flag_attempts, 2);
    assert.equal(world.all_sent.filter(sent => sent.command === 'nudge').length, 1);
});

test('a status file that cannot be read skips the check and the loop keeps watching', async () => {
    const folder = scratchFolder();
    const world = fakeWorld(base_ms);
    const outcome = await runLoop({ status: folder, memory: join(folder, 'memory.json'), nudge_command: 'nudge', max_checks: '3' }, world);
    assert.deepEqual(outcome, { ended_by: 'max_checks', checks: 3 });
    assert.deepEqual(world.all_sent, []);
});

test('a status written over several lines reads the same as one line', () => {
    const folder = scratchFolder();
    writeFileSync(join(folder, 'one.json'), JSON.stringify(openState(300)));
    writeFileSync(join(folder, 'many.json'), JSON.stringify(openState(300), null, 2));
    const one = tick({ status: join(folder, 'one.json') }, base_ms + 400_000);
    const many = tick({ status: join(folder, 'many.json') }, base_ms + 400_000);
    assert.equal(many.level, 'red');
    assert.deepEqual(many.messages, one.messages);
});

test('a second watchdog yields while the first holds the lease, and the holder hands over at its end time', () => {
    const folder = scratchFolder();
    writeFileSync(join(folder, 'status.json'), JSON.stringify(openState(300)));
    const shared = { status: join(folder, 'status.json'), lease: join(folder, 'lease.json') };
    const first = tick({ ...shared, memory: join(folder, 'first.json'), holder: 'first', until: iso(base_ms + 3_600_000) }, base_ms);
    assert.equal(first.action, 'none');
    const second = tick({ ...shared, memory: join(folder, 'second.json'), holder: 'second' }, base_ms + 1000);
    assert.equal(second.action, 'yield');
    assert.ok(second.wait_seconds > 0);
    const handover = tick({ ...shared, memory: join(folder, 'first.json'), holder: 'first', until: iso(base_ms + 3_600_000) }, base_ms + 3_600_000);
    assert.equal(handover.action, 'handoff');
    assert.equal(tick({ ...shared, memory: join(folder, 'second.json'), holder: 'second' }, base_ms + 3_600_001).action === 'yield', false);
});

test('a lease is mine unless another holder has one that has not expired', () => {
    fc.assert(fc.property(fc.constantFrom('first', 'second'), fc.integer({ min: -100_000, max: 100_000 }), (holder, expires_offset_ms) => {
        const verdict = leaseVerdict({ holder: 'first', expires_at: iso(base_ms + expires_offset_ms) }, holder, base_ms);
        assert.equal(verdict.is_mine, holder === 'first' || expires_offset_ms <= 0);
    }), runs);
});

test('options come in name and value pairs', () => {
    assert.deepEqual(parseOptions(['--status-command', 'cat status.json', '--max-checks', '3']), { status_command: 'cat status.json', max_checks: '3' });
    assert.throws(() => parseOptions(['--status']));
    assert.throws(() => parseOptions(['--lease', 'lease.json']));
});
