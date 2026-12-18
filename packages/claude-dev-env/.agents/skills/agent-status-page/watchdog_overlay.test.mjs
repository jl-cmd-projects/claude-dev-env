import assert from 'node:assert/strict';
import test from 'node:test';

import fc from 'fast-check';

import { loadStatusCore } from './status_core.mjs';
import { loadWatchdogOverlay } from './watchdog_overlay.mjs';

const core = loadStatusCore();
const watchdog = loadWatchdogOverlay();
const base_ms = Date.parse('2026-12-18T12:00:00.000Z');
const iso = ms => new Date(ms).toISOString();
const runs = { numRuns: 400 };

const stateArbitrary = fc.record({
    all_states: fc.array(fc.constantFrom('todo', 'active', 'done', 'blocked', 'skipped'), { minLength: 1, maxLength: 6 }),
    heartbeat: fc.integer({ min: 30, max: 3600 }),
}).map(({ all_states, heartbeat }) => ({
    schema: 'agent-status/1', title: 'Run', goal: 'Goal', activity: 'Busy', updater: 'tester', updated_at: iso(base_ms), heartbeat_seconds: heartbeat,
    tasks: all_states.map((state, index) => {
        const task = { id: `t${index}`, title: `Task ${index + 1}`, state };
        if (state === 'active') task.started_at = iso(base_ms - 60_000);
        if (state === 'done') { task.started_at = iso(base_ms - 120_000); task.finished_at = iso(base_ms - 60_000); }
        return task;
    }),
}));

const reportArbitrary = fc.record({
    is_same_update: fc.boolean(),
    nudges: fc.integer({ min: 0, max: 5 }),
    alerts: fc.integer({ min: 0, max: 3 }),
    checked_ago: fc.integer({ min: 0, max: 900 }),
    nudge_ago: fc.integer({ min: 0, max: 900 }),
    alert_ago: fc.integer({ min: 0, max: 900 }),
});

const viewAt = (state, offset) => core.view(state, base_ms + offset * 1000);

function reportFor(state, fields, now_ms) {
    return {
        schema: 'agent-status-watchdog/1', watcher: 'watchdog', level: 'fresh', last_action: 'none',
        checked_at: iso(now_ms - fields.checked_ago * 1000),
        watched_updated_at: fields.is_same_update ? state.updated_at : iso(base_ms - 600_000),
        nudges: fields.nudges, last_nudge_at: fields.nudges ? iso(now_ms - fields.nudge_ago * 1000) : null,
        alerts: fields.alerts, last_alert_at: fields.alerts ? iso(now_ms - fields.alert_ago * 1000) : null,
    };
}

const offsetArbitrary = fc.integer({ min: 0, max: 7200 });

test('the report never changes what the core decided, and never edits the status or the report', () => {
    fc.assert(fc.property(stateArbitrary, reportArbitrary, offsetArbitrary, (state, fields, offset) => {
        const now_ms = base_ms + offset * 1000;
        const report = reportFor(state, fields, now_ms);
        const status_view = viewAt(state, offset);
        const all_before = structuredClone([status_view, state, report]);
        const result = watchdog.overlay(status_view, state, report, now_ms);
        assert.deepEqual([status_view, state, report], all_before);
        assert.deepEqual(Object.keys(result).sort(), ['flagged_at_ms', 'is_watchdog_quiet', 'nudged_at_ms']);
        assert.deepEqual(core.view(state, now_ms), status_view);
    }), runs);
});

test('amber shows exactly when the run is open, the report is about the update on screen, and a nudge was sent', () => {
    fc.assert(fc.property(stateArbitrary, reportArbitrary, offsetArbitrary, (state, fields, offset) => {
        const now_ms = base_ms + offset * 1000;
        const status_view = viewAt(state, offset);
        const result = watchdog.overlay(status_view, state, reportFor(state, fields, now_ms), now_ms);
        const is_expected = ['working', 'idle', 'blocked'].includes(status_view.status) && fields.is_same_update && fields.nudges > 0;
        assert.equal(result.nudged_at_ms !== null, is_expected);
        if (is_expected) assert.equal(result.nudged_at_ms, now_ms - fields.nudge_ago * 1000);
    }), runs);
});

test('the flagged line shows only on a stale run, for the update on screen, after an alert', () => {
    fc.assert(fc.property(stateArbitrary, reportArbitrary, offsetArbitrary, (state, fields, offset) => {
        const now_ms = base_ms + offset * 1000;
        const status_view = viewAt(state, offset);
        const result = watchdog.overlay(status_view, state, reportFor(state, fields, now_ms), now_ms);
        assert.equal(result.flagged_at_ms !== null, status_view.status === 'stale' && fields.is_same_update && fields.alerts > 0);
    }), runs);
});

test('the report can only add a warning: amber never shows on a red, finished, invalid or empty page', () => {
    fc.assert(fc.property(stateArbitrary, reportArbitrary, offsetArbitrary, (state, fields, offset) => {
        const now_ms = base_ms + offset * 1000;
        const status_view = viewAt(state, offset);
        const result = watchdog.overlay(status_view, state, reportFor(state, fields, now_ms), now_ms);
        if (!['working', 'idle', 'blocked'].includes(status_view.status)) assert.equal(result.nudged_at_ms, null);
        if (['finished', 'invalid', 'empty'].includes(status_view.status)) assert.deepEqual(result, { nudged_at_ms: null, flagged_at_ms: null, is_watchdog_quiet: false });
    }), runs);
});

test('the quiet note shows exactly when an unfinished run has a report older than six minutes, one missed check past the five-minute write', () => {
    fc.assert(fc.property(stateArbitrary, reportArbitrary, offsetArbitrary, (state, fields, offset) => {
        const now_ms = base_ms + offset * 1000;
        const status_view = viewAt(state, offset);
        const result = watchdog.overlay(status_view, state, reportFor(state, fields, now_ms), now_ms);
        const is_unfinished = ['working', 'idle', 'blocked', 'stale'].includes(status_view.status);
        assert.equal(result.is_watchdog_quiet, is_unfinished && fields.checked_ago > 360);
    }), runs);
});

test('any value as the report, or no report, adds nothing and never throws', () => {
    fc.assert(fc.property(stateArbitrary, fc.oneof(fc.jsonValue(), fc.constant(undefined)), offsetArbitrary, (state, report, offset) => {
        const now_ms = base_ms + offset * 1000;
        assert.deepEqual(watchdog.overlay(viewAt(state, offset), state, report, now_ms), { nudged_at_ms: null, flagged_at_ms: null, is_watchdog_quiet: false });
    }), runs);
});

test('a report with a nudge count but no nudge time is ignored', () => {
    const state = { schema: 'agent-status/1', title: 'Run', goal: 'Goal', activity: 'Busy', updater: 'tester', updated_at: iso(base_ms), heartbeat_seconds: 300, tasks: [{ id: 'a', title: 'A', state: 'active', started_at: iso(base_ms) }] };
    const report = { schema: 'agent-status-watchdog/1', checked_at: iso(base_ms), watched_updated_at: state.updated_at, nudges: 1, last_nudge_at: null, alerts: 0, last_alert_at: null };
    assert.equal(watchdog.overlay(core.view(state, base_ms), state, report, base_ms).nudged_at_ms, null);
});
