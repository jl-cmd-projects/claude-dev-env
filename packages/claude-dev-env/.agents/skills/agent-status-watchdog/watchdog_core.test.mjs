import assert from 'node:assert/strict';
import test from 'node:test';

import fc from 'fast-check';

import { loadWatchdogCore } from './watchdog_core.mjs';

const core = loadWatchdogCore();
const runs = { numRuns: Number(process.env.WATCHDOG_PROPERTY_RUNS ?? 400) };
const base_ms = Date.parse('2026-12-18T12:00:00.000Z');
const iso = ms => new Date(ms).toISOString();

const configArbitrary = fc.record({
    nudge_ratio: fc.double({ min: 0.1, max: 0.9, noNaN: true }),
    first_nudge_gap_seconds: fc.integer({ min: 5, max: 300 }),
    extra_gap_seconds: fc.integer({ min: 0, max: 1200 }),
    alert_repeat_seconds: fc.integer({ min: 60, max: 7200 }),
    poll_seconds: fc.integer({ min: 5, max: 300 }),
}).map(({ extra_gap_seconds, ...config }) => ({ ...config, max_nudge_gap_seconds: config.first_nudge_gap_seconds + extra_gap_seconds }));

const stateArbitrary = fc.record({
    heartbeat: fc.integer({ min: 30, max: 7200 }),
    all_states: fc.array(fc.constantFrom('todo', 'active', 'done', 'blocked', 'skipped'), { minLength: 1, maxLength: 8 }),
}).map(({ heartbeat, all_states }) => ({
    schema: 'agent-status/1', title: 'Run', goal: 'Finish', activity: 'Working', updater: 'tester',
    updated_at: iso(base_ms), heartbeat_seconds: heartbeat,
    tasks: all_states.map((state, index) => ({ id: `t${index}`, title: `Task ${index}`, state })),
}));

const openStateArbitrary = stateArbitrary.map(state => ({ ...state, tasks: [...state.tasks, { id: 'open', title: 'Open', state: 'active' }] }));
const finishedStateArbitrary = stateArbitrary.map(state => ({ ...state, tasks: state.tasks.map(task => ({ ...task, state: task.state === 'skipped' ? 'skipped' : 'done' })) }));
const isFinished = state => state.tasks.every(task => task.state === 'done' || task.state === 'skipped');

function pollAll(state, config, all_offsets_ms) {
    let memory = core.EMPTY_MEMORY;
    return all_offsets_ms.map(offset_ms => {
        const now_ms = base_ms + offset_ms;
        const decision = core.decide(state, memory, now_ms, config);
        memory = decision.memory;
        return { now_ms, decision };
    });
}

const offsetsArbitrary = fc.array(fc.integer({ min: 0, max: 20_000_000 }), { minLength: 1, maxLength: 60 })
    .map(all_offsets => [...all_offsets].sort((left, right) => left - right));

test('a nudge only ever happens before the heartbeat lapses', () => {
    fc.assert(fc.property(stateArbitrary, configArbitrary, offsetsArbitrary, (state, config, all_offsets) => {
        for (const { now_ms, decision } of pollAll(state, config, all_offsets)) {
            if (decision.action !== 'nudge') continue;
            assert.ok(now_ms - base_ms <= state.heartbeat_seconds * 1000);
            assert.ok(now_ms - base_ms > state.heartbeat_seconds * 1000 * config.nudge_ratio);
        }
    }), runs);
});

test('a finished run is never nudged or flagged, at any time', () => {
    fc.assert(fc.property(finishedStateArbitrary, configArbitrary, offsetsArbitrary, (state, config, all_offsets) => {
        for (const { decision } of pollAll(state, config, all_offsets)) {
            assert.equal(decision.level, 'finished');
            assert.equal(decision.action, 'none');
            assert.equal(decision.next_check_ms, null);
        }
    }), runs);
});

test('red is exactly when the heartbeat lapses on an unfinished run', () => {
    fc.assert(fc.property(stateArbitrary, configArbitrary, fc.integer({ min: 0, max: 20_000_000 }), (state, config, offset_ms) => {
        const decision = core.decide(state, core.EMPTY_MEMORY, base_ms + offset_ms, config);
        const has_lapsed = !isFinished(state) && offset_ms > state.heartbeat_seconds * 1000;
        assert.equal(decision.level === 'red', has_lapsed);
        assert.equal(decision.action === 'alert', has_lapsed);
    }), runs);
});

test('the boundary is exact: not red at the heartbeat, red one millisecond after', () => {
    fc.assert(fc.property(openStateArbitrary, configArbitrary, (state, config) => {
        const heartbeat_ms = state.heartbeat_seconds * 1000;
        assert.notEqual(core.decide(state, core.EMPTY_MEMORY, base_ms + heartbeat_ms, config).level, 'red');
        assert.equal(core.decide(state, core.EMPTY_MEMORY, base_ms + heartbeat_ms + 1, config).level, 'red');
    }), runs);
});

test('nudges back off: each gap is at least the last one and never below the first gap', () => {
    fc.assert(fc.property(openStateArbitrary, configArbitrary, offsetsArbitrary, (state, config, all_offsets) => {
        const all_nudge_times = pollAll(state, config, all_offsets).filter(({ decision }) => decision.action === 'nudge').map(({ now_ms }) => now_ms);
        let previous_gap_ms = config.first_nudge_gap_seconds * 1000;
        for (let index = 1; index < all_nudge_times.length; index += 1) {
            const gap_ms = all_nudge_times[index] - all_nudge_times[index - 1];
            assert.ok(gap_ms >= Math.min(previous_gap_ms, config.max_nudge_gap_seconds * 1000));
            previous_gap_ms = core.nudgeGapMs(index, config);
        }
        const window_ms = state.heartbeat_seconds * 1000 * (1 - config.nudge_ratio) + 1;
        assert.ok(all_nudge_times.length <= 1 + Math.ceil(window_ms / (config.first_nudge_gap_seconds * 1000)));
    }), runs);
});

test('a watchdog that sleeps as told doubles each nudge gap up to the largest gap', () => {
    fc.assert(fc.property(configArbitrary, fc.integer({ min: 3600, max: 86_400 }), (config, heartbeat) => {
        const state = { updated_at: iso(base_ms), heartbeat_seconds: heartbeat, tasks: [{ id: 'a', title: 'A', state: 'active' }] };
        let memory = core.EMPTY_MEMORY;
        let now_ms = base_ms;
        const all_nudge_times = [];
        while (now_ms <= base_ms + heartbeat * 1000) {
            const decision = core.decide(state, memory, now_ms, config);
            if (decision.action === 'nudge') all_nudge_times.push(now_ms);
            memory = decision.memory;
            now_ms += core.sleepSeconds(decision, now_ms, config) * 1000;
        }
        for (let index = 1; index < all_nudge_times.length; index += 1) {
            const expected_gap_ms = Math.min(config.max_nudge_gap_seconds, config.first_nudge_gap_seconds * 2 ** (index - 1)) * 1000;
            const gap_ms = all_nudge_times[index] - all_nudge_times[index - 1];
            assert.ok(gap_ms >= expected_gap_ms && gap_ms < expected_gap_ms + 1000, `gap ${index} was ${gap_ms} milliseconds, expected ${expected_gap_ms}`);
        }
    }), runs);
});

test('alerts repeat no sooner than the alert gap', () => {
    fc.assert(fc.property(openStateArbitrary, configArbitrary, offsetsArbitrary, (state, config, all_offsets) => {
        const all_alert_times = pollAll(state, config, all_offsets).filter(({ decision }) => decision.action === 'alert').map(({ now_ms }) => now_ms);
        for (let index = 1; index < all_alert_times.length; index += 1) {
            assert.ok(all_alert_times[index] - all_alert_times[index - 1] >= config.alert_repeat_seconds * 1000);
        }
    }), runs);
});

test('a watchdog that sleeps as told always nudges before red', () => {
    fc.assert(fc.property(openStateArbitrary, configArbitrary, fc.integer({ min: 0, max: 7_200_000 }), (state, config, start_offset_ms) => {
        const window_ms = state.heartbeat_seconds * 1000 - Math.floor(state.heartbeat_seconds * 1000 * config.nudge_ratio);
        fc.pre(start_offset_ms < state.heartbeat_seconds * 1000 * config.nudge_ratio && window_ms > 1000);
        let memory = core.EMPTY_MEMORY;
        let now_ms = base_ms + start_offset_ms;
        for (let step = 0; step < 10_000; step += 1) {
            const decision = core.decide(state, memory, now_ms, config);
            if (decision.action === 'nudge') return;
            assert.notEqual(decision.level, 'red');
            memory = decision.memory;
            now_ms += core.sleepSeconds(decision, now_ms, config) * 1000;
        }
        assert.fail('the watchdog never nudged');
    }), runs);
});

test('a fresh write clears every nudge and alert', () => {
    fc.assert(fc.property(openStateArbitrary, configArbitrary, offsetsArbitrary, fc.integer({ min: 1, max: 20_000_000 }), (state, config, all_offsets, later_ms) => {
        const all_polls = pollAll(state, config, all_offsets);
        const last_memory = all_polls.at(-1).decision.memory;
        const rewritten = { ...state, updated_at: iso(base_ms + all_offsets.at(-1) + later_ms) };
        const check_ms = base_ms + all_offsets.at(-1) + later_ms;
        assert.deepEqual(core.decide(rewritten, last_memory, check_ms, config), core.decide(rewritten, core.EMPTY_MEMORY, check_ms, config));
    }), runs);
});

test('bad data is nudged to be fixed with backoff, never shown as fresh or flagged red', () => {
    const badArbitrary = fc.oneof(
        fc.constant('not an object'),
        openStateArbitrary.map(state => ({ ...state, updated_at: 'yesterday' })),
        openStateArbitrary.map(state => ({ ...state, heartbeat_seconds: 5 })),
        openStateArbitrary.map(state => ({ ...state, tasks: [] })),
        openStateArbitrary.map(state => ({ ...state, updated_at: iso(base_ms + 30_000_000) })),
    );
    fc.assert(fc.property(badArbitrary, configArbitrary, offsetsArbitrary, (state, config, all_offsets) => {
        const all_polls = pollAll(state, config, all_offsets);
        const all_nudge_times = all_polls.filter(({ decision }) => decision.action === 'nudge').map(({ now_ms }) => now_ms);
        for (const { decision } of all_polls) {
            assert.equal(decision.level, 'invalid');
            assert.ok(decision.problems.length > 0);
            assert.notEqual(decision.action, 'alert');
        }
        for (let index = 1; index < all_nudge_times.length; index += 1) {
            assert.ok(all_nudge_times[index] - all_nudge_times[index - 1] >= config.first_nudge_gap_seconds * 1000);
        }
    }), runs);
});

test('a bad or empty read in the middle of a quiet spell keeps its nudges and alerts', () => {
    const interruptionArbitrary = fc.constantFrom(null, 'not an object', { updated_at: 'yesterday' });
    fc.assert(fc.property(openStateArbitrary, configArbitrary, offsetsArbitrary, interruptionArbitrary, fc.integer({ min: 1, max: 600_000 }), (state, config, all_offsets, interruption, pause_ms) => {
        const last_good_ms = base_ms + all_offsets.at(-1);
        const before = pollAll(state, config, all_offsets).at(-1).decision.memory;
        const interrupted = core.decide(interruption, before, last_good_ms + pause_ms, config).memory;
        for (const field of ['seen_updated_at', 'nudges', 'last_nudge_ms', 'alerts', 'last_alert_ms']) assert.equal(interrupted[field], before[field], field);
        const after = core.decide(state, interrupted, last_good_ms + pause_ms + 1, config);
        if (after.action === 'alert' && before.last_alert_ms !== null) {
            assert.ok(last_good_ms + pause_ms + 1 - before.last_alert_ms >= config.alert_repeat_seconds * 1000);
        }
        assert.ok(after.memory.alerts >= before.alerts);
    }), runs);
});

test('an empty status asks for nothing', () => {
    const decision = core.decide(null, core.EMPTY_MEMORY, base_ms, {});
    assert.equal(decision.level, 'empty');
    assert.equal(decision.action, 'none');
});

test('worked example: a 300 second heartbeat nudges at 181 seconds and 241 seconds and flags at 301 seconds', () => {
    const state = { updated_at: iso(base_ms), heartbeat_seconds: 300, tasks: [{ id: 'a', title: 'A', state: 'active' }] };
    const all_actions = pollAll(state, {}, [0, 60_000, 120_000, 180_000, 181_000, 200_000, 241_000, 300_000, 301_000, 400_000, 2_101_000])
        .map(({ decision }) => `${decision.level}:${decision.action}`);
    assert.deepEqual(all_actions, [
        'fresh:none', 'fresh:none', 'fresh:none', 'fresh:none', 'nudged:nudge', 'nudged:none', 'nudged:nudge',
        'nudged:none', 'red:alert', 'red:none', 'red:alert',
    ]);
});

test('settings refuse values that would break the promises', () => {
    assert.throws(() => core.settings({ nudge_ratio: 1 }));
    assert.throws(() => core.settings({ nudge_ratio: 0 }));
    assert.throws(() => core.settings({ poll_seconds: 0 }));
    assert.throws(() => core.settings({ first_nudge_gap_seconds: 120, max_nudge_gap_seconds: 60 }));
});
