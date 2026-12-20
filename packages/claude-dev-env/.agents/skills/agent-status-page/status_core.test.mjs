import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import fc from 'fast-check';

import { loadStatusCore, STATUS_SCHEMA_PATH } from './status_core.mjs';

const core = loadStatusCore();
const base_ms = Date.parse('2026-12-18T12:00:00.000Z');
const iso = ms => new Date(ms).toISOString();
const runs = { numRuns: 400 };

const taskArbitrary = index => fc.record({
    state: fc.constantFrom('todo', 'active', 'done', 'blocked', 'skipped'),
    estimate: fc.option(fc.integer({ min: 1, max: 86_400 }), { nil: undefined }),
    started_ago: fc.integer({ min: 0, max: 50_000 }),
    length: fc.integer({ min: 0, max: 20_000 }),
    has_start: fc.boolean(),
    checked_ago: fc.option(fc.integer({ min: 0, max: 20_000 }), { nil: undefined }),
}).map(({ state, estimate, started_ago, length, has_start, checked_ago }) => {
    const task = { id: `t${index}`, title: `Task ${index}`, state };
    if (estimate !== undefined) task.estimate_seconds = estimate;
    if (checked_ago !== undefined) task.checked_at = iso(base_ms - checked_ago * 1000);
    if (state === 'active' || ((state === 'blocked' || state === 'done') && has_start)) task.started_at = iso(base_ms - started_ago * 1000);
    if (state === 'done' || (state === 'skipped' && has_start)) task.finished_at = iso(base_ms - Math.max(0, started_ago - length) * 1000);
    return task;
});

const stateArbitrary = fc.integer({ min: 1, max: 12 }).chain(count =>
    fc.tuple(fc.tuple(...Array.from({ length: count }, (_, index) => taskArbitrary(index))), fc.integer({ min: 30, max: 7200 }))
).map(([all_tasks, heartbeat]) => ({
    schema: 'agent-status/1', title: 'Run', goal: 'Finish the run', activity: 'Working', updater: 'tester',
    updated_at: iso(base_ms), heartbeat_seconds: heartbeat, tasks: all_tasks,
}));

const ADVANCES = { todo: ['active', 'done', 'skipped'], active: ['done', 'skipped'], blocked: ['active', 'done'] };

function advance(state, task_index, pick, now_ms) {
    const next = structuredClone(state);
    const task = next.tasks[task_index];
    const all_targets = ADVANCES[task.state];
    if (!all_targets) return next;
    const target = all_targets[pick % all_targets.length];
    if (target === 'active') { task.started_at ??= iso(now_ms); delete task.finished_at; }
    if (target === 'done' || target === 'skipped') task.finished_at = iso(now_ms);
    if (target === 'done') task.started_at ??= iso(now_ms);
    task.state = target;
    next.updated_at = iso(now_ms);
    return next;
}

const isFinished = state => state.tasks.every(task => task.state === 'done' || task.state === 'skipped');

test('generated states pass validation, so the properties below test valid data', () => {
    fc.assert(fc.property(stateArbitrary, state => assert.deepEqual(core.validate(state, base_ms), [])), runs);
});

test('progress stays within 0 to 100 and reads 100 only when every task is finished', () => {
    fc.assert(fc.property(stateArbitrary, fc.integer({ min: 0, max: 7200 }), (state, offset) => {
        const status_view = core.view(state, base_ms + offset * 1000);
        assert.ok(status_view.progress_fraction >= 0 && status_view.progress_fraction <= 1);
        assert.ok(Number.isInteger(status_view.progress_percent) && status_view.progress_percent >= 0 && status_view.progress_percent <= 100);
        assert.equal(status_view.progress_percent === 100, isFinished(state));
    }), runs);
});

test('progress never decreases as tasks advance toward done and time passes, for a fixed task set', () => {
    const stepArbitrary = fc.record({ task: fc.nat(), pick: fc.nat(), wait: fc.integer({ min: 0, max: 900 }) });
    fc.assert(fc.property(stateArbitrary, fc.array(stepArbitrary, { maxLength: 30 }), (state, all_steps) => {
        let now_ms = base_ms;
        let previous = core.view(state, now_ms);
        let current_state = state;
        for (const step of all_steps) {
            now_ms += step.wait * 1000;
            current_state = advance(current_state, step.task % current_state.tasks.length, step.pick, now_ms);
            const next = core.view(current_state, now_ms);
            assert.notEqual(next.status, 'invalid', next.problems.map(problem => problem.detail).join('; '));
            assert.ok(next.progress_fraction >= previous.progress_fraction - 1e-12, `${previous.progress_fraction} -> ${next.progress_fraction}`);
            assert.ok(next.progress_percent >= previous.progress_percent);
            previous = next;
        }
    }), runs);
});

test('time left is never negative and equals the sum of each open task\'s time left', () => {
    fc.assert(fc.property(stateArbitrary, fc.integer({ min: 0, max: 7200 }), (state, offset) => {
        const status_view = core.view(state, base_ms + offset * 1000);
        for (const task of status_view.tasks) {
            if (task.remaining_seconds !== null) assert.ok(task.remaining_seconds >= 0 && Number.isFinite(task.remaining_seconds));
            assert.ok(task.overrun_seconds >= 0);
        }
        const eta = status_view.eta;
        if (status_view.status === 'finished') return assert.equal(eta.seconds, 0);
        if (status_view.status === 'stale') return assert.equal(eta.seconds, null);
        const all_open = status_view.tasks.filter(task => task.state !== 'done' && task.state !== 'skipped');
        const all_known = all_open.filter(task => task.remaining_seconds !== null);
        if (!all_known.length) return assert.equal(eta.seconds, null);
        assert.ok(eta.seconds >= 0);
        assert.ok(Math.abs(eta.seconds - all_known.reduce((sum, task) => sum + task.remaining_seconds, 0)) < 1e-6);
        const is_running = status_view.tasks.some(task => task.state === 'active');
        assert.equal(eta.is_lower_bound, all_known.length < all_open.length || all_open.some(task => task.overrun_seconds > 0) || !is_running);
    }), runs);
});

test('the finish time only moves later when the page says the time left is a lower bound', () => {
    fc.assert(fc.property(stateArbitrary, fc.integer({ min: 0, max: 3600 }), fc.integer({ min: 1, max: 3600 }), (state, first, gap) => {
        const relaxed = { ...state, heartbeat_seconds: 86_400 };
        const earlier = core.view(relaxed, base_ms + first * 1000);
        const later = core.view(relaxed, base_ms + (first + gap) * 1000);
        if (earlier.eta.finish_ms === null || later.eta.finish_ms === null) return;
        if (later.eta.finish_ms > earlier.eta.finish_ms + 1) assert.ok(later.eta.is_lower_bound);
    }), runs);
});

test('the stale state appears exactly when the heartbeat lapses on an unfinished run, and it stops motion and time left', () => {
    fc.assert(fc.property(stateArbitrary, fc.integer({ min: -300, max: 15_000 }), (state, offset) => {
        const status_view = core.view(state, base_ms + offset * 1000);
        const is_lapsed = offset > state.heartbeat_seconds;
        assert.equal(status_view.status === 'stale', is_lapsed && !isFinished(state));
        assert.equal(status_view.animate, status_view.status === 'working');
        if (status_view.status === 'stale') {
            assert.equal(status_view.animate, false);
            assert.equal(status_view.eta.seconds, null);
            for (const task of status_view.tasks.filter(each => each.state !== 'done' && each.state !== 'skipped')) assert.equal(task.remaining_seconds, null);
        }
    }), runs);
});

test('progress never decreases as time passes, and holds still once the heartbeat lapses', () => {
    fc.assert(fc.property(stateArbitrary, fc.integer({ min: 0, max: 15_000 }), fc.integer({ min: 0, max: 15_000 }), (state, first, gap) => {
        const earlier = core.view(state, base_ms + first * 1000);
        const later = core.view(state, base_ms + (first + gap) * 1000);
        assert.ok(later.progress_fraction >= earlier.progress_fraction);
        if (earlier.status === 'stale') {
            assert.equal(later.progress_fraction, earlier.progress_fraction);
            assert.deepEqual(later.tasks, earlier.tasks);
        }
    }), runs);
});

test('the boundary is exact: fresh at the heartbeat, stale one millisecond after', () => {
    const state = { schema: 'agent-status/1', title: 'Run', goal: 'Goal', activity: 'Busy', updater: 'tester', updated_at: iso(base_ms), heartbeat_seconds: 600, tasks: [{ id: 'a', title: 'A', state: 'active', started_at: iso(base_ms) }] };
    state.tasks[0].checked_at = iso(base_ms);
    assert.equal(core.view(state, base_ms + 600_000).status, 'working');
    assert.equal(core.view(state, base_ms + 600_001).status, 'stale');
});

const CORRUPTIONS = [
    state => ({ ...state, schema: 'agent-status/2' }),
    state => { const copy = { ...state }; delete copy.updated_at; return copy; },
    state => ({ ...state, updated_at: iso(base_ms + 301_000) }),
    state => ({ ...state, updated_at: '2026-12-18 12:00' }),
    state => ({ ...state, heartbeat_seconds: 29 }),
    state => ({ ...state, heartbeat_seconds: 90.5 }),
    state => ({ ...state, title: '' }),
    state => ({ ...state, tasks: [] }),
    state => ({ ...state, tasks: [...state.tasks, { ...state.tasks[0] }] }),
    state => ({ ...state, tasks: state.tasks.map((task, index) => (index ? task : { ...task, state: 'finished' })) }),
    state => ({ ...state, tasks: state.tasks.map((task, index) => (index ? task : { ...task, estimate_seconds: 0 })) }),
    state => ({ ...state, tasks: state.tasks.map((task, index) => (index ? task : { id: task.id, title: task.title, state: 'done' })) }),
    state => ({ ...state, tasks: state.tasks.map((task, index) => (index ? task : { id: task.id, title: task.title, state: 'active' })) }),
    state => ({ ...state, tasks: state.tasks.map((task, index) => (index ? task : { ...task, state: 'done', started_at: iso(base_ms), finished_at: iso(base_ms - 1000) })) }),
    state => ({ ...state, current_task_id: 'missing' }),
    state => ({ ...state, links: [{ label: 'x', url: 'javascript:alert(1)' }] }),
    state => ({ ...state, extra_field: 1 }),
    state => ({ ...state, activity: '   ' }),
    state => ({ ...state, tasks: state.tasks.map((task, index) => (index ? task : { ...task, estimate: 600 })) }),
    state => ({ ...state, updated_at: '2026-12-18T12:00Z' }),
    state => ({ ...state, updated_at: '2026-02-30T12:00:00Z' }),
    state => ({ ...state, tasks: state.tasks.map((task, index) => (index ? task : { ...task, checked_at: 'yesterday' })) }),
    state => ({ ...state, tasks: state.tasks.map((task, index) => (index ? task : { ...task, checked_at: iso(base_ms + 301_000) })) }),
    () => 'not an object',
    () => [],
];

test('invalid data is rejected and never shown as healthy', () => {
    fc.assert(fc.property(stateArbitrary, fc.integer({ min: 0, max: CORRUPTIONS.length - 1 }), (state, which) => {
        const status_view = core.view(CORRUPTIONS[which](state), base_ms);
        assert.equal(status_view.status, 'invalid');
        assert.ok(status_view.problems.length > 0);
        assert.equal(status_view.animate, false);
        assert.equal(status_view.progress_percent, null);
        assert.equal(status_view.eta.seconds, null);
        assert.deepEqual(status_view.tasks, []);
    }), runs);
});

const PATH_OR_CODE = /[[\]{}_"`]|\b[a-z]+\.[a-z]+\b|\d{5,}/;

test('every problem reads as a plain sentence, and keeps the field path apart for agents', () => {
    fc.assert(fc.property(stateArbitrary, fc.integer({ min: 0, max: CORRUPTIONS.length - 1 }), (state, which) => {
        for (const problem of core.view(CORRUPTIONS[which](state), base_ms).problems) {
            assert.match(problem.text, /^[A-Z]/, problem.text);
            assert.doesNotMatch(problem.text, PATH_OR_CODE, problem.text);
            assert.ok(problem.text.split(/\s+/).length <= 25, problem.text);
            assert.ok(problem.detail.length > 0);
        }
    }), runs);
});

test('text limits count characters, so a title of emoji at the limit is accepted', () => {
    const state = { schema: 'agent-status/1', title: '\u{1F680}'.repeat(120), goal: 'Goal', activity: 'Busy', updater: 'tester', updated_at: iso(base_ms), heartbeat_seconds: 600, tasks: [{ id: 'a', title: 'A', state: 'todo' }] };
    assert.deepEqual(core.validate(state, base_ms), []);
    assert.notDeepEqual(core.validate({ ...state, title: '\u{1F680}'.repeat(121) }, base_ms), []);
});

test('a problem with one task names it by its place in the list, counting from one', () => {
    const state = { schema: 'agent-status/1', title: 'Run', goal: 'Goal', activity: 'Busy', updater: 'tester', updated_at: iso(base_ms), heartbeat_seconds: 600,
        tasks: [{ id: 'a', title: 'A', state: 'todo' }, { id: 'b', title: 'B', state: 'todo' }, { id: 'c', title: 'C', state: 'todo' }, { id: 'd', title: 'D', state: 'todo', estimate_seconds: 0 }] };
    assert.deepEqual(core.validate(state, base_ms), [{ text: 'Task 4 has an estimate of zero or less', detail: 'tasks[3].estimate_seconds must be a number from 1 to 2592000' }]);
});

test('any JSON value is either shown as empty or invalid, and never throws', () => {
    fc.assert(fc.property(fc.jsonValue(), candidate => {
        const status_view = core.view(candidate, base_ms);
        assert.ok(['empty', 'invalid'].includes(status_view.status));
        assert.equal(status_view.animate, false);
    }), runs);
});

test('tasks keep the order the agent planned them in', () => {
    fc.assert(fc.property(stateArbitrary, state => {
        assert.deepEqual(core.view(state, base_ms).tasks.map(task => task.id), state.tasks.map(task => task.id));
    }), runs);
});

test('the published schema matches the rules the core enforces', () => {
    const schema = JSON.parse(readFileSync(STATUS_SCHEMA_PATH, 'utf8'));
    assert.equal(schema.properties.schema.const, core.SCHEMA);
    assert.deepEqual(schema.properties.tasks.items.properties.state.enum, core.ALL_STATES);
    assert.equal(schema.properties.heartbeat_seconds.minimum, core.MIN_HEARTBEAT_SECONDS);
    assert.equal(schema.properties.heartbeat_seconds.maximum, core.MAX_HEARTBEAT_SECONDS);
    assert.deepEqual(Object.keys(schema.properties).sort(), [...core.STATE_KEYS].sort());
    assert.deepEqual(Object.keys(schema.properties.tasks.items.properties).sort(), [...core.TASK_KEYS].sort());
    assert.deepEqual(Object.keys(schema.properties.links.items.properties).sort(), [...core.LINK_KEYS].sort());
    assert.equal(schema.properties.links.items.properties.url.pattern, core.LINK_URL_PATTERN.source.replaceAll('\\/', '/'));
    const minimal = { schema: core.SCHEMA, tasks: [{ id: 'a', title: 'A', state: 'todo' }], updated_at: iso(base_ms), heartbeat_seconds: 60, title: 'T', goal: 'G', activity: 'A', updater: 'U' };
    assert.deepEqual(core.validate(minimal, base_ms), []);
    for (const field of schema.required) {
        const missing = { ...minimal };
        delete missing[field];
        assert.notDeepEqual(core.validate(missing, base_ms), [], `${field} is required by the schema but not by the core`);
    }
});

test('a run with an active task shows its time left, the measured median for unestimated tasks, and an exact finish time', () => {
    const state = {
        schema: 'agent-status/1', title: 'Run', goal: 'Goal', activity: 'Timing parts', updater: 'helper', updated_at: iso(base_ms), heartbeat_seconds: 3600,
        tasks: [
            { id: 'a', title: 'A', state: 'done', started_at: iso(base_ms - 3_600_000), finished_at: iso(base_ms - 3_000_000) },
            { id: 'b', title: 'B', state: 'active', started_at: iso(base_ms - 600_000), estimate_seconds: 1800, checked_at: iso(base_ms) },
            { id: 'c', title: 'C', state: 'todo' },
        ],
    };
    const status_view = core.view(state, base_ms);
    assert.equal(status_view.status, 'working');
    assert.equal(status_view.current.id, 'b');
    assert.deepEqual(status_view.tasks.map(task => task.remaining_seconds), [0, 1200, 600]);
    assert.equal(status_view.tasks[2].eta_basis, 'measured');
    assert.deepEqual(status_view.eta, {
        seconds: 1800, low_seconds: 1800, high_seconds: 1800,
        is_lower_bound: false, finish_ms: base_ms + 1_800_000,
        finish_low_ms: base_ms + 1_800_000, finish_high_ms: base_ms + 1_800_000,
        measured_count: 1, method: 'sequential', critical_path: ['b', 'c'],
        unknown_count: 0, overrun_count: 0,
    });
    const overdue = core.view(state, base_ms + 1_500_000);
    assert.equal(overdue.tasks[1].overrun_seconds, 300);
    assert.equal(overdue.tasks[1].is_overrun, true);
    assert.equal(overdue.eta.overrun_count, 1);
    assert.equal(overdue.eta.is_lower_bound, true);
});

test('items with item_seconds and concurrency compute a range and respect single-item latency floor', () => {
    const state = {
        schema: 'agent-status/1', title: 'Queue', goal: 'Drain queue', activity: 'Merging PRs', updater: 'helper',
        updated_at: iso(base_ms), heartbeat_seconds: 900,
        tasks: [
            {
                id: 'batch', title: 'Merge batch', state: 'active', started_at: iso(base_ms - 600_000), checked_at: iso(base_ms),
                items: { done: 11, total: 34 }, item_seconds: { low: 180, mid: 300, high: 540 }, concurrency: 2,
            },
            {
                id: 'last', title: 'Final PR', state: 'todo',
                items: { done: 0, total: 1 }, item_seconds: { low: 120, mid: 240, high: 480 }, concurrency: 4,
            },
        ],
    };
    const status_view = core.view(state, base_ms);
    const batch = status_view.tasks[0];
    const last = status_view.tasks[1];
    const eff_waves = 23 / 2;
    const expected_mid = eff_waves * 300;
    const spread = Math.sqrt(eff_waves);
    assert.equal(batch.eta_basis, 'item_estimate');
    assert.ok(Math.abs(batch.low_seconds - (expected_mid - spread * (300 - 180))) < 1e-6);
    assert.ok(Math.abs(batch.remaining_seconds - expected_mid) < 1e-6);
    assert.ok(Math.abs(batch.high_seconds - (expected_mid + spread * (540 - 300))) < 1e-6);
    assert.equal(batch.rate_seconds_per_item, 150);
    assert.deepEqual(batch.items, { done: 11, total: 34, remaining: 23 });
    assert.equal(last.low_seconds, 120);
    assert.equal(last.remaining_seconds, 240);
    assert.equal(last.high_seconds, 480);
    assert.ok(Math.abs(status_view.eta.low_seconds - (batch.low_seconds + 120)) < 1e-6);
    assert.ok(Math.abs(status_view.eta.seconds - (batch.remaining_seconds + 240)) < 1e-6);
    assert.ok(Math.abs(status_view.eta.high_seconds - (batch.high_seconds + 480)) < 1e-6);
    assert.ok(batch.high_seconds - batch.low_seconds < eff_waves * (540 - 180) * 0.5);
    assert.equal(status_view.eta.is_lower_bound, false);
    const low_floor = core.view({
        schema: 'agent-status/1', title: 'Floor', goal: 'Check floor', activity: 'Working', updater: 'helper',
        updated_at: iso(base_ms), heartbeat_seconds: 900,
        tasks: [{ id: 'single', title: 'Single item', state: 'active', started_at: iso(base_ms), checked_at: iso(base_ms), items: { done: 0, total: 1 }, item_seconds: { low: 100, mid: 200, high: 350 }, concurrency: 4 }],
    }, base_ms).tasks[0];
    assert.equal(low_floor.low_seconds, 100);
    assert.equal(low_floor.remaining_seconds, 200);
    assert.equal(low_floor.high_seconds, 350);
    assert.equal(low_floor.rate_seconds_per_item, 200);
});

test('items without item_seconds use observed pace and narrow the spread as items finish', () => {
    const makeState = done => ({
        schema: 'agent-status/1', title: 'Batch', goal: 'Run batch', activity: 'Running', updater: 'helper',
        updated_at: iso(base_ms), heartbeat_seconds: 900,
        tasks: [{ id: 'a', title: 'A', state: 'active', started_at: iso(base_ms - done * 100_000), checked_at: iso(base_ms), items: { done, total: done + 10 } }],
    });
    const early_view = core.view(makeState(1), base_ms);
    const early = early_view.tasks[0];
    const later = core.view(makeState(16), base_ms).tasks[0];
    assert.equal(early.eta_basis, 'rate');
    assert.equal(early_view.eta.is_lower_bound, true);
    assert.equal(early.rate_seconds_per_item, 100);
    assert.equal(early.remaining_seconds, 1000);
    assert.equal(early.low_seconds, 500);
    assert.equal(early.high_seconds, 2000);
    assert.equal(later.remaining_seconds, 1000);
    assert.ok(later.high_seconds - later.low_seconds < early.high_seconds - early.low_seconds);
});

test('estimate_range_seconds tracks remaining range and flags overrun only past the high bound', () => {
    const makeState = now_ms => ({
        schema: 'agent-status/1', title: 'Run', goal: 'Goal', activity: 'Working', updater: 'helper',
        updated_at: iso(now_ms), heartbeat_seconds: 3600,
        tasks: [
            { id: 'a', title: 'A', state: 'active', started_at: iso(base_ms), checked_at: iso(now_ms), estimate_range_seconds: { low: 600, high: 1800 } },
            { id: 'b', title: 'B', state: 'todo', estimate_range_seconds: { low: 300, high: 900 } },
        ],
    });
    const within = core.view(makeState(base_ms + 1_500_000), base_ms + 1_500_000);
    assert.equal(within.tasks[0].eta_basis, 'range');
    assert.equal(within.tasks[0].remaining_seconds, 0);
    assert.equal(within.tasks[0].low_seconds, 0);
    assert.equal(within.tasks[0].high_seconds, 300);
    assert.equal(within.tasks[0].is_overrun, false);
    assert.equal(within.eta.low_seconds, 300);
    assert.equal(within.eta.high_seconds, 1200);
    const past = core.view(makeState(base_ms + 2_000_000), base_ms + 2_000_000);
    assert.equal(past.tasks[0].overrun_seconds, 200);
    assert.equal(past.tasks[0].is_overrun, true);
    assert.equal(past.eta.overrun_count, 1);
    assert.equal(past.eta.is_lower_bound, true);
});

test('depends_on computes critical path across parallel tasks instead of summing them', () => {
    const state = {
        schema: 'agent-status/1', title: 'Parallel', goal: 'Ship', activity: 'Running', updater: 'helper',
        updated_at: iso(base_ms), heartbeat_seconds: 900,
        tasks: [
            { id: 'prep', title: 'Prep', state: 'done', started_at: iso(base_ms - 600_000), finished_at: iso(base_ms - 300_000) },
            { id: 'batch1', title: 'Batch 1', state: 'active', started_at: iso(base_ms), checked_at: iso(base_ms), estimate_seconds: 1800, depends_on: ['prep'] },
            { id: 'batch2', title: 'Batch 2', state: 'active', started_at: iso(base_ms), checked_at: iso(base_ms), estimate_seconds: 600, depends_on: ['prep'] },
            { id: 'children', title: 'Children', state: 'todo', estimate_seconds: 900, depends_on: ['batch1'] },
        ],
    };
    const status_view = core.view(state, base_ms);
    assert.equal(status_view.eta.method, 'critical_path');
    assert.equal(status_view.eta.seconds, 2700);
    assert.deepEqual(status_view.eta.critical_path, ['batch1', 'children']);
    assert.equal(status_view.tasks.find(task => task.id === 'batch1').on_critical_path, true);
    assert.equal(status_view.tasks.find(task => task.id === 'children').on_critical_path, true);
    assert.equal(status_view.tasks.find(task => task.id === 'batch2').on_critical_path, false);
});

test('counted items drive active progress without relying on elapsed time', () => {
    const makeState = (done, elapsed_ms) => ({
        schema: 'agent-status/1', title: 'Run', goal: 'Goal', activity: 'Working', updater: 'helper',
        updated_at: iso(base_ms + elapsed_ms), heartbeat_seconds: 86_400,
        tasks: [{ id: 'a', title: 'A', state: 'active', started_at: iso(base_ms), checked_at: iso(base_ms + elapsed_ms), items: { done, total: 10 }, item_seconds: { low: 60, mid: 120, high: 180 } }],
    });
    const early = core.view(makeState(2, 10_000), base_ms + 10_000);
    const stalled = core.view(makeState(2, 7_200_000), base_ms + 7_200_000);
    const nearly = core.view(makeState(10, 7_200_000), base_ms + 7_200_000);
    assert.equal(early.progress_percent, 20);
    assert.equal(stalled.progress_percent, 20);
    assert.equal(nearly.progress_percent, 95);
});

test('new ETA fields reject invalid shapes, missing dependencies, self-dependencies, and cycles with plain messages', () => {
    const base = {
        schema: 'agent-status/1', title: 'Run', goal: 'Goal', activity: 'Working', updater: 'helper',
        updated_at: iso(base_ms), heartbeat_seconds: 900,
    };
    const bad_cases = [
        [{ id: 'a', title: 'A', state: 'todo', items: { done: 5, total: 4 } }],
        [{ id: 'a', title: 'A', state: 'todo', item_seconds: { low: 200, mid: 100, high: 300 } }],
        [{ id: 'a', title: 'A', state: 'todo', estimate_seconds: 50, estimate_range_seconds: { low: 100, high: 200 } }],
        [{ id: 'a', title: 'A', state: 'todo', concurrency: 0 }],
        [{ id: 'a', title: 'A', state: 'todo', depends_on: ['missing'] }],
        [{ id: 'a', title: 'A', state: 'todo', depends_on: ['a'] }],
        [{ id: 'a', title: 'A', state: 'todo', depends_on: ['b'] }, { id: 'b', title: 'B', state: 'todo', depends_on: ['a'] }],
    ];
    for (const tasks of bad_cases) {
        const all_problems = core.validate({ ...base, tasks }, base_ms);
        assert.ok(all_problems.length > 0, JSON.stringify(tasks));
        for (const problem of all_problems) {
            assert.match(problem.text, /^[A-Z]/, problem.text);
            assert.doesNotMatch(problem.text, PATH_OR_CODE, problem.text);
            assert.ok(problem.text.split(/\s+/).length <= 25, problem.text);
        }
    }
});

const isUncheckedAt = (task, now_ms, heartbeat) => task.state === 'active' && (task.checked_at === undefined || now_ms - Date.parse(task.checked_at) > heartbeat * 1000);

test('a fresh status with an active task the coordinator has not checked is never plain healthy', () => {
    fc.assert(fc.property(stateArbitrary, fc.integer({ min: 0, max: 100 }), (state, percent) => {
        const now_ms = base_ms + Math.floor(percent * state.heartbeat_seconds / 100) * 1000;
        const status_view = core.view(state, now_ms);
        const all_unchecked = state.tasks.filter(task => isUncheckedAt(task, now_ms, state.heartbeat_seconds));
        assert.equal(status_view.counts.unchecked, all_unchecked.length);
        assert.deepEqual(status_view.tasks.filter(task => task.is_unchecked).map(task => task.id), all_unchecked.map(task => task.id));
        if (isFinished(state)) return assert.equal(status_view.status, 'finished');
        if (all_unchecked.length) {
            assert.equal(status_view.status, 'unchecked');
            assert.equal(status_view.animate, false);
        } else assert.notEqual(status_view.status, 'unchecked');
    }), runs);
});

test('checking every active task clears the unchecked state', () => {
    fc.assert(fc.property(stateArbitrary, fc.integer({ min: 0, max: 7200 }), (state, offset) => {
        const now_ms = base_ms + offset * 1000;
        const checked = { ...state, updated_at: iso(now_ms), tasks: state.tasks.map(task => (task.state === 'active' ? { ...task, checked_at: iso(now_ms) } : task)) };
        const status_view = core.view(checked, now_ms);
        assert.equal(status_view.counts.unchecked, 0);
        assert.ok(status_view.tasks.every(task => !task.is_unchecked));
        assert.equal(status_view.status, isFinished(checked) ? 'finished' : checked.tasks.some(task => task.state === 'active') ? 'working' : status_view.status);
        assert.equal(status_view.animate, status_view.status === 'working');
    }), runs);
});

test('the check stamp never changes progress, time left or the task times', () => {
    fc.assert(fc.property(stateArbitrary, fc.integer({ min: 0, max: 7200 }), (state, offset) => {
        const now_ms = base_ms + offset * 1000;
        const stripped = { ...state, tasks: state.tasks.map(({ checked_at, ...task }) => task) };
        const stamped = { ...state, tasks: state.tasks.map(task => ({ ...task, checked_at: iso(now_ms) })) };
        const dropCheck = ({ checked_ms, check_age_seconds, is_unchecked, ...rest }) => rest;
        const strip = status_view => ({ ...status_view, status: null, animate: null, counts: null, current: status_view.current && dropCheck(status_view.current), tasks: status_view.tasks.map(dropCheck) });
        assert.deepEqual(strip(core.view(stripped, now_ms)), strip(core.view(stamped, now_ms)));
    }), runs);
});

test('the check boundary is exact: checked at the heartbeat age, unchecked one millisecond older', () => {
    const state = { schema: 'agent-status/1', title: 'Run', goal: 'Goal', activity: 'Busy', updater: 'tester', updated_at: iso(base_ms), heartbeat_seconds: 600,
        tasks: [{ id: 'a', title: 'A', state: 'active', started_at: iso(base_ms - 1_000_000), checked_at: iso(base_ms - 600_000) }] };
    assert.equal(core.view(state, base_ms).status, 'working');
    state.tasks[0].checked_at = iso(base_ms - 600_001);
    const status_view = core.view(state, base_ms);
    assert.equal(status_view.status, 'unchecked');
    assert.ok(status_view.tasks[0].is_unchecked);
});

test('a stale run reports stale before unchecked', () => {
    const state = { schema: 'agent-status/1', title: 'Run', goal: 'Goal', activity: 'Busy', updater: 'tester', updated_at: iso(base_ms), heartbeat_seconds: 600,
        tasks: [{ id: 'a', title: 'A', state: 'active', started_at: iso(base_ms - 1000) }] };
    assert.equal(core.view(state, base_ms + 600_001).status, 'stale');
});

test('property: multi-item ranges keep ordered bounds, clamp rate divisor, and narrow spread below linear scaling', () => {
    const itemTaskArb = fc.record({
        total: fc.integer({ min: 2, max: 60 }),
        done_ratio: fc.integer({ min: 0, max: 95 }),
        low: fc.integer({ min: 10, max: 600 }),
        mid_delta: fc.integer({ min: 0, max: 600 }),
        high_delta: fc.integer({ min: 0, max: 1200 }),
        slots: fc.integer({ min: 1, max: 12 }),
    });
    fc.assert(fc.property(itemTaskArb, ({ total, done_ratio, low, mid_delta, high_delta, slots }) => {
        const done = Math.min(total - 1, Math.floor((total * done_ratio) / 100));
        const remaining = total - done;
        const mid = low + mid_delta;
        const high = mid + high_delta;
        const state = {
            schema: 'agent-status/1', title: 'Items', goal: 'Ship items', activity: 'Working', updater: 'tester',
            updated_at: iso(base_ms), heartbeat_seconds: 900,
            tasks: [{ id: 'a', title: 'A', state: 'active', started_at: iso(base_ms - 60_000), checked_at: iso(base_ms), items: { done, total }, item_seconds: { low, mid, high }, concurrency: slots }],
        };
        const task_view = core.view(state, base_ms).tasks[0];
        assert.ok(task_view.low_seconds <= task_view.remaining_seconds);
        assert.ok(task_view.remaining_seconds <= task_view.high_seconds);
        assert.equal(task_view.rate_seconds_per_item, mid / Math.min(slots, remaining));
        const eff_waves = Math.max(1, remaining / slots);
        if (eff_waves > 1.01 && high > low) {
            assert.ok(task_view.high_seconds - task_view.low_seconds < eff_waves * (high - low));
        }
    }), runs);
});

test('property: observed item pace always reports is_lower_bound and never shrinks finish_ms when no item finishes', () => {
    const rateArb = fc.record({
        done: fc.integer({ min: 1, max: 30 }),
        rem: fc.integer({ min: 1, max: 30 }),
        elapsed_s: fc.integer({ min: 60, max: 20_000 }),
        wait_s: fc.integer({ min: 1, max: 3600 }),
    });
    fc.assert(fc.property(rateArb, ({ done, rem, elapsed_s, wait_s }) => {
        const state = {
            schema: 'agent-status/1', title: 'Rate', goal: 'Finish', activity: 'Working', updater: 'tester',
            updated_at: iso(base_ms), heartbeat_seconds: 86_400,
            tasks: [{ id: 'a', title: 'A', state: 'active', started_at: iso(base_ms - elapsed_s * 1000), checked_at: iso(base_ms), items: { done, total: done + rem } }],
        };
        const earlier = core.view(state, base_ms);
        const later = core.view(state, base_ms + wait_s * 1000);
        assert.equal(earlier.eta.is_lower_bound, true);
        assert.equal(later.eta.is_lower_bound, true);
        assert.ok(later.eta.finish_ms >= earlier.eta.finish_ms);
    }), runs);
});

test('property: acyclic dependency graphs always yield ordered critical-path bounds covering every open task', () => {
    const dagArb = fc.integer({ min: 2, max: 8 }).chain(count =>
        fc.array(fc.record({
            state: fc.constantFrom('todo', 'active', 'done'),
            estimate: fc.integer({ min: 60, max: 3600 }),
            dep_mask: fc.integer({ min: 0, max: 15 }),
        }), { minLength: count, maxLength: count }),
    );
    fc.assert(fc.property(dagArb, specs => {
        const tasks = specs.map((spec, idx) => {
            const deps = [];
            for (let prior = 0; prior < idx; prior += 1) {
                if ((spec.dep_mask >> (prior % 4)) & 1) deps.push(`t${prior}`);
            }
            const task = { id: `t${idx}`, title: `T${idx}`, state: spec.state, estimate_seconds: spec.estimate };
            if (deps.length) task.depends_on = deps;
            if (spec.state === 'active') { task.started_at = iso(base_ms - 30_000); task.checked_at = iso(base_ms); }
            if (spec.state === 'done') { task.started_at = iso(base_ms - 600_000); task.finished_at = iso(base_ms - 300_000); }
            return task;
        });
        const state = { schema: 'agent-status/1', title: 'DAG', goal: 'Run', activity: 'Busy', updater: 'tester', updated_at: iso(base_ms), heartbeat_seconds: 900, tasks };
        assert.deepEqual(core.validate(state, base_ms), []);
        const status_view = core.view(state, base_ms);
        const open = status_view.tasks.filter(t => t.state !== 'done' && t.state !== 'skipped');
        if (!open.length) return assert.equal(status_view.eta.seconds, 0);
        assert.ok(status_view.eta.low_seconds <= status_view.eta.seconds);
        assert.ok(status_view.eta.seconds <= status_view.eta.high_seconds);
        assert.ok(status_view.eta.critical_path.length >= 1);
        const max_single = Math.max(...open.map(t => t.remaining_seconds ?? 0));
        assert.ok(status_view.eta.seconds >= max_single - 1e-6);
    }), runs);
});
