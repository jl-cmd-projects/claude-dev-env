import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import fc from 'fast-check';

import { BOARD_SCHEMA_PATH, loadBoardCore } from './board_core.mjs';

const core = loadBoardCore();
const base_ms = Date.parse('2026-12-18T22:00:00.000Z');
const iso = ms => new Date(ms).toISOString();
const runs = { numRuns: 400 };
const NEEDS_YOU = new Set(['failed', 'waiting', 'review']);

const itemArbitrary = index => fc.record({
    kind: fc.constantFrom('thread', 'task'),
    state: fc.constantFrom('working', 'waiting', 'review', 'failed', 'done'),
    quiet_for: fc.integer({ min: 0, max: 20_000 }),
    has_activity: fc.boolean(),
    has_stands: fc.boolean(),
}).map(({ kind, state, quiet_for, has_activity, has_stands }) => {
    const item = { kind, title: `Item ${index}`, state };
    if (kind === 'thread' || has_activity) item.last_activity_at = iso(base_ms - quiet_for * 1000);
    if (has_stands) item.stands = 'Halfway through the checks.';
    if (NEEDS_YOU.has(state)) { item.needs = 'Your answer on the plan.'; item.url = `https://claude.ai/messages/c${index}`; }
    return [`i${index}`, item];
});

const channelArbitrary = index => fc.integer({ min: 0, max: 8 })
    .chain(count => fc.tuple(...Array.from({ length: count }, (_, item_index) => itemArbitrary(item_index))))
    .chain(all_items => fc.integer({ min: 0, max: 1000 }).map(position => [`chan_${index}`, { position, name: `Channel ${index}`, url: `https://claude.ai/messages/chan_${index}`, items: Object.fromEntries(all_items) }]));

const boardArbitrary = fc.integer({ min: 0, max: 6 }).chain(count =>
    fc.tuple(
        fc.tuple(...Array.from({ length: count }, (_, index) => channelArbitrary(index))),
        fc.integer({ min: 60, max: 3600 }),
        fc.integer({ min: 60, max: 86_400 }),
    )
).map(([all_channels, heartbeat, quiet]) => ({
    schema: 'work-board/1', title: 'Every channel', updater: 'tester', updated_at: iso(base_ms),
    heartbeat_seconds: heartbeat, quiet_seconds: quiet, channels: Object.fromEntries(all_channels),
}));

const allItems = board => Object.entries(board.channels).flatMap(([channel_id, channel]) => Object.entries(channel.items).map(([id, item]) => ({ channel_id, channel, id, item })));
const orderOf = board => Object.entries(board.channels).sort(([left_id, left], [right_id, right]) => left.position - right.position || (left_id < right_id ? -1 : 1)).map(([id]) => id);
const isSilent = (board, item) => item.kind === 'thread' && item.state === 'working' && (base_ms - Date.parse(item.last_activity_at)) / 1000 > board.quiet_seconds;

test('generated boards pass validation, so the properties below test valid data', () => {
    fc.assert(fc.property(boardArbitrary, board => assert.deepEqual(core.validate(board, base_ms), [])), runs);
});

test('the board never looks current once a snapshot is older than its update interval', () => {
    fc.assert(fc.property(boardArbitrary, fc.integer({ min: 0, max: 20_000 }), (board, offset) => {
        const board_view = core.view(board, base_ms + offset * 1000);
        const is_overdue = offset > board.heartbeat_seconds;
        assert.equal(board_view.status === 'stale', is_overdue);
        if (is_overdue) assert.equal(board_view.animate, false);
    }), runs);
});

test('staleness only moves one way as the clock runs on with no new snapshot', () => {
    fc.assert(fc.property(boardArbitrary, fc.array(fc.integer({ min: 0, max: 900 }), { minLength: 1, maxLength: 20 }), (board, all_waits) => {
        let now_ms = base_ms;
        let was_stale = false;
        for (const wait of all_waits) {
            now_ms += wait * 1000;
            const is_stale = core.view(board, now_ms).status === 'stale';
            assert.ok(!was_stale || is_stale);
            was_stale = is_stale;
        }
    }), runs);
});

test('every item that needs the person is in the needs-you list with its link, and nothing else is', () => {
    fc.assert(fc.property(boardArbitrary, board => {
        const board_view = core.view(board, base_ms);
        const expected = allItems(board).filter(({ item }) => NEEDS_YOU.has(item.state)).map(({ channel_id, id }) => `${channel_id}/${id}`).sort();
        const shown = board_view.needs_you.map(item => `${item.channel_id}/${item.id}`).sort();
        assert.deepEqual(shown, expected);
        for (const item of board_view.needs_you) assert.match(item.url, /^https:\/\//);
        assert.equal(board_view.counts.needs_you, expected.length);
    }), runs);
});

test('a working thread with no activity past the quiet limit is flagged silent, and only those are', () => {
    fc.assert(fc.property(boardArbitrary, board => {
        const board_view = core.view(board, base_ms);
        for (const channel_view of board_view.channels) {
            const source = board.channels[channel_view.id];
            for (const item_view of channel_view.items) {
                const item = source.items[item_view.id];
                assert.equal(item_view.flag === 'silent', isSilent(board, item), `${item.kind} ${item.state}`);
            }
        }
    }), runs);
});

test('flags depend only on the snapshot, never on how long ago it was opened', () => {
    fc.assert(fc.property(boardArbitrary, fc.integer({ min: 0, max: 50_000 }), (board, offset) => {
        const flagsAt = now_ms => core.view(board, now_ms).channels.map(channel => channel.items.map(item => `${item.id}:${item.flag}`).join(','));
        assert.deepEqual(flagsAt(base_ms + offset * 1000), flagsAt(base_ms));
    }), runs);
});

test('counts add up, every item is shown once, and needs-you items come first in each channel', () => {
    fc.assert(fc.property(boardArbitrary, board => {
        const board_view = core.view(board, base_ms);
        const counts = board_view.counts;
        assert.equal(counts.needs_you + counts.silent + counts.working + counts.done, counts.items);
        assert.equal(counts.items, allItems(board).length);
        assert.deepEqual(board_view.channels.map(channel => channel.id), orderOf(board));
        for (const channel_view of board_view.channels) {
            const all_ids = channel_view.items.map(item => item.id);
            assert.equal(new Set(all_ids).size, all_ids.length);
            const first_calm = channel_view.items.findIndex(item => !item.needs_you);
            if (first_calm >= 0) assert.ok(channel_view.items.slice(first_calm).every(item => !item.needs_you));
        }
    }), runs);
});

test('the overall status puts staleness first, then anything that needs the person or went silent', () => {
    fc.assert(fc.property(boardArbitrary, board => {
        const board_view = core.view(board, base_ms);
        const has_attention = allItems(board).some(({ item }) => NEEDS_YOU.has(item.state) || isSilent(board, item));
        const has_working = allItems(board).some(({ item }) => item.state === 'working');
        assert.equal(board_view.status, has_attention ? 'attention' : has_working ? 'working' : 'quiet');
    }), runs);
});

test('broken data is never shown: an invalid board has no rows, counts or needs-you list', () => {
    const breakers = [
        board => { board.updated_at = iso(base_ms + 3_600_000); },
        board => { board.heartbeat_seconds = 5; },
        board => { board.schema = 'agent-status/1'; },
        board => { board.channels.x = { position: 1, name: 'Extra', url: 'http://plain.example', items: {} }; },
        board => { board.channels.y = { position: 1, name: 'Extra', url: 'https://a.example', items: { a: { kind: 'task', title: 'Answer', state: 'waiting', needs: 'An answer.' } } }; },
        board => { board.channels.z = { position: 1, name: 'Extra', url: 'https://a.example', items: { a: { kind: 'thread', title: 'Run', state: 'working' } } }; },
        board => { board.channels.w = { position: 1, name: 'Extra', url: 'https://a.example', items: { a: { kind: 'thread', title: 'Run', state: 'working', last_activity_at: iso(base_ms + 3_600_000) } } }; },
        board => { board.channels.v = { position: 1, name: 'Extra', url: 'https://a.example', items: { 'bad id!': { kind: 'task', title: 'Run', state: 'done' } } }; },
        board => { board.channels.u = { position: 1, name: 'Extra', url: 'https://a.example', items: {}, colour: 'red' }; },
        board => { board.channels.t = { position: 1, name: 'Extra', url: 'https://a.example', items: { a: { kind: 'task', title: 'Run', state: 'done', colour: 'red' } } }; },
    ];
    fc.assert(fc.property(boardArbitrary, fc.constantFrom(...breakers.keys()), (board, breaker_index) => {
        const broken = structuredClone(board);
        breakers[breaker_index](broken);
        const board_view = core.view(broken, base_ms);
        assert.equal(board_view.status, 'invalid');
        assert.ok(board_view.problems.length > 0);
        assert.deepEqual(board_view.channels, []);
        assert.deepEqual(board_view.needs_you, []);
        assert.equal(board_view.counts, null);
        assert.equal(board_view.animate, false);
    }), runs);
});

test('problem messages are plain sentences, and the field path stays in a separate place for agents', () => {
    const junk = fc.oneof(fc.constant(null), fc.integer(), fc.string(), fc.array(fc.anything(), { maxLength: 3 }), fc.dictionary(fc.string(), fc.anything()));
    fc.assert(fc.property(junk, boardArbitrary, fc.nat(), (value, board, pick) => {
        const broken = structuredClone(board);
        const all_keys = ['schema', 'title', 'updater', 'updated_at', 'heartbeat_seconds', 'quiet_seconds', 'channels'];
        broken[all_keys[pick % all_keys.length]] = value;
        for (const problem of core.validate(broken, base_ms)) {
            assert.match(problem.message, /^[A-Z][A-Za-z0-9 ,'-]*(work-board\/1)?[A-Za-z0-9 ,'-]*\.$/, problem.message);
            assert.ok(!/[_[\]]/.test(problem.message), problem.message);
            assert.equal(typeof problem.where, 'string');
        }
    }), runs);
});

test('problem messages stay plain when any field of any item or channel is broken or missing', () => {
    const all_junk = [undefined, null, 7, '', 'x'.repeat(300), '2099-01-01T00:00:00Z', 'http://plain.example', ['list'], { nested: true }];
    const all_item_keys = ['kind', 'title', 'state', 'last_activity_at', 'stands', 'needs', 'url', 'extra_field'];
    const all_channel_keys = ['position', 'name', 'url', 'focus', 'items', 'extra_field'];
    const checkPlain = broken => {
        for (const problem of core.validate(broken, base_ms)) {
            assert.ok(!/[_[\]]/.test(problem.message), problem.message);
            assert.match(problem.message, /^[A-Z].*\.$/, problem.message);
            assert.match(problem.where, /^channels\./);
        }
    };
    fc.assert(fc.property(boardArbitrary, board => {
        for (const [channel_id, channel] of Object.entries(board.channels)) {
            for (const key of all_channel_keys) for (const value of all_junk) {
                const broken = structuredClone(board);
                if (value === undefined) delete broken.channels[channel_id][key]; else broken.channels[channel_id][key] = value;
                checkPlain(broken);
            }
            for (const item_id of Object.keys(channel.items)) for (const key of all_item_keys) for (const value of all_junk) {
                const broken = structuredClone(board);
                if (value === undefined) delete broken.channels[channel_id].items[item_id][key]; else broken.channels[channel_id].items[item_id][key] = value;
                checkPlain(broken);
            }
        }
    }), { numRuns: 60 });
});

test('a board of working threads alone asks for attention exactly when one has gone silent', () => {
    const threadArbitrary = index => fc.integer({ min: 0, max: 2000 }).map(quiet_for => [`t${index}`, {
        kind: 'thread', title: `Thread ${index}`, state: 'working', last_activity_at: iso(base_ms - quiet_for * 1000),
    }]);
    const onlyWorking = fc.integer({ min: 1, max: 6 }).chain(count => fc.tuple(fc.tuple(...Array.from({ length: count }, (_, index) => threadArbitrary(index))), fc.integer({ min: 60, max: 1800 })))
        .map(([all_items, quiet]) => ({
            schema: 'work-board/1', title: 'Every channel', updater: 'tester', updated_at: iso(base_ms), heartbeat_seconds: 300, quiet_seconds: quiet,
            channels: { chan_a: { position: 0, name: 'A', url: 'https://claude.ai/messages/chan_a', items: Object.fromEntries(all_items) } },
        }));
    fc.assert(fc.property(onlyWorking, board => {
        const all_items = Object.values(board.channels.chan_a.items);
        const has_silent = all_items.some(item => isSilent(board, item));
        const board_view = core.view(board, base_ms);
        assert.equal(board_view.status, has_silent ? 'attention' : 'working');
        assert.equal(board_view.counts.silent, all_items.filter(item => isSilent(board, item)).length);
    }), runs);
});

test('a round can merge only what changed: a merged record reads the same as the whole record written fresh', () => {
    const deepMerge = (target, patch) => {
        const merged = structuredClone(target);
        for (const [key, value] of Object.entries(patch)) {
            if (value && typeof value === 'object' && value.__delete__ === true) delete merged[key];
            else if (value && typeof value === 'object' && !Array.isArray(value) && merged[key] && typeof merged[key] === 'object') merged[key] = deepMerge(merged[key], value);
            else merged[key] = value;
        }
        return merged;
    };
    fc.assert(fc.property(boardArbitrary, boardArbitrary, fc.integer({ min: 0, max: 200 }), (before, after, later) => {
        const after_board = { ...after, updated_at: iso(base_ms + later * 1000) };
        const patch = { updated_at: after_board.updated_at, heartbeat_seconds: after.heartbeat_seconds, quiet_seconds: after.quiet_seconds, channels: {} };
        for (const channel_id of new Set([...Object.keys(before.channels), ...Object.keys(after.channels)])) {
            if (!(channel_id in after.channels)) { patch.channels[channel_id] = { __delete__: true }; continue; }
            const { items, ...rest } = after.channels[channel_id];
            const old_items = before.channels[channel_id]?.items ?? {};
            const item_patch = Object.fromEntries([...Object.keys(old_items)].filter(id => !(id in items)).map(id => [id, { __delete__: true }]));
            for (const [id, item] of Object.entries(items)) {
                const old = old_items[id] ?? {};
                const fields = Object.fromEntries(Object.keys({ ...old, ...item }).map(key => [key, key in item ? item[key] : { __delete__: true }]));
                item_patch[id] = fields;
            }
            patch.channels[channel_id] = { ...rest, ...(before.channels[channel_id]?.focus !== undefined && rest.focus === undefined ? { focus: { __delete__: true } } : {}), items: item_patch };
        }
        const merged = deepMerge(before, patch);
        const now_ms = base_ms + later * 1000;
        assert.deepEqual(core.view(merged, now_ms), core.view(after_board, now_ms));
    }), runs);
});

test('the same board and clock always give the same view', () => {
    fc.assert(fc.property(boardArbitrary, fc.integer({ min: 0, max: 7200 }), (board, offset) => {
        assert.deepEqual(core.view(structuredClone(board), base_ms + offset * 1000), core.view(board, base_ms + offset * 1000));
    }), runs);
});

test('an empty record shows the waiting state', () => {
    assert.equal(core.view(null, base_ms).status, 'empty');
    assert.equal(core.view(undefined, base_ms).status, 'empty');
});

test('a worked example: one channel with a thread waiting, one gone silent, one working and one done', () => {
    const board = {
        schema: 'work-board/1', title: 'Every channel', updater: 'Board collector', updated_at: iso(base_ms),
        heartbeat_seconds: 300, quiet_seconds: 300,
        channels: {
            chan_ci: { position: 0, name: 'Build speed', url: 'https://claude.ai/messages/chan_ci', items: {
                done: { kind: 'thread', title: 'Old fix', state: 'done', last_activity_at: iso(base_ms - 86_400_000) },
                run: { kind: 'thread', title: 'Timing run', state: 'working', last_activity_at: iso(base_ms - 60_000) },
                hush: { kind: 'thread', title: 'Watchdog', state: 'working', last_activity_at: iso(base_ms - 420_000) },
                ask: { kind: 'thread', title: 'Plan', state: 'waiting', last_activity_at: iso(base_ms - 30_000), needs: 'Pick a plan.', url: 'https://claude.ai/messages/chan_ci' },
            } },
        },
    };
    const board_view = core.view(board, base_ms + 120_000);
    assert.equal(board_view.status, 'attention');
    assert.deepEqual(board_view.channels[0].items.map(item => `${item.id}:${item.flag}`), ['ask:waiting', 'hush:silent', 'run:working', 'done:done']);
    assert.equal(board_view.channels[0].items[1].silent_seconds, 420);
    assert.deepEqual(board_view.counts, { channels: 1, items: 4, needs_you: 1, silent: 1, working: 1, done: 1 });
    assert.equal(core.view(board, base_ms + 301_000).status, 'stale');
});

test('the schema file names the same version and states as the core', () => {
    const schema = JSON.parse(readFileSync(BOARD_SCHEMA_PATH, 'utf8'));
    assert.equal(schema.properties.schema.const, core.SCHEMA);
    assert.deepEqual(schema.properties.channels.additionalProperties.properties.items.additionalProperties.properties.state.enum, core.ALL_STATES);
    assert.equal(schema.properties.heartbeat_seconds.minimum, core.MIN_HEARTBEAT_SECONDS);
    assert.equal(schema.properties.heartbeat_seconds.maximum, core.MAX_HEARTBEAT_SECONDS);
});
