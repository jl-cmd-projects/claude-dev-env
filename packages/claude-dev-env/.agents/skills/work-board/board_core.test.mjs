import assert from 'node:assert/strict';
import test from 'node:test';

import fc from 'fast-check';

import { loadBoardCore } from './board_core.mjs';

const core = loadBoardCore();
const base_ms = Date.parse('2026-12-18T22:00:00.000Z');
const iso = ms => new Date(ms).toISOString();
const runs = { numRuns: 400 };
const NEEDS_YOU = new Set(['failed', 'waiting', 'review']);
const LINK = /^(https|aibo):\/\/\S+$/;

const itemArbitrary = index => fc.record({
    kind: fc.constantFrom('thread', 'task'),
    state: fc.constantFrom('working', 'waiting', 'review', 'failed', 'done'),
    quiet_for: fc.integer({ min: 0, max: 20_000 }),
    has_activity: fc.boolean(),
    has_stands: fc.boolean(),
    url: fc.constantFrom(`https://claude.ai/messages/chan_x?thread=cmsg_${index}`, `aibo://task/u${index}`),
}).map(({ kind, state, quiet_for, has_activity, has_stands, url }) => {
    const item = { kind, title: `Item ${index}`, state, url };
    if (kind === 'thread' || has_activity) item.last_activity_at = iso(base_ms - quiet_for * 1000);
    if (has_stands) item.stands = 'Halfway through the checks.';
    if (NEEDS_YOU.has(state)) item.needs = 'Your answer on the plan.';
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

const boardOf = state => ({
    schema: 'work-board/1', title: 'Every channel', updater: 'tester', updated_at: iso(base_ms), heartbeat_seconds: 300, quiet_seconds: 300,
    channels: { c: { position: 0, name: 'C', url: 'https://claude.ai/messages/c', items: { t: { kind: 'task', title: 'T', state, url: 'aibo://task/t', needs: 'An answer.' } } } },
});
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

test('every item that needs the person is in the needs-you list with its link, and nothing else is', () => {
    fc.assert(fc.property(boardArbitrary, board => {
        const board_view = core.view(board, base_ms);
        const expected = allItems(board).filter(({ item }) => NEEDS_YOU.has(item.state)).map(({ channel_id, id }) => `${channel_id}/${id}`).sort();
        const shown = board_view.needs_you.map(item => `${item.channel_id}/${item.id}`).sort();
        assert.deepEqual(shown, expected);
        for (const item of board_view.needs_you) assert.match(item.url, LINK);
        assert.equal(board_view.counts.needs_you, expected.length);
    }), runs);
});

test('every channel and every item on the board carries its own link, and a record missing one is refused', () => {
    fc.assert(fc.property(boardArbitrary, board => {
        const board_view = core.view(board, base_ms);
        for (const channel_view of board_view.channels) {
            assert.match(channel_view.url, LINK);
            for (const item_view of channel_view.items) assert.equal(item_view.url, board.channels[channel_view.id].items[item_view.id].url);
        }
        for (const { channel_id, id } of allItems(board)) {
            const broken = structuredClone(board);
            delete broken.channels[channel_id].items[id].url;
            assert.ok(core.validate(broken, base_ms).some(problem => problem.where === `channels.${channel_id}.items.${id}.url`));
        }
        for (const channel_id of Object.keys(board.channels)) {
            const broken = structuredClone(board);
            delete broken.channels[channel_id].url;
            assert.ok(core.validate(broken, base_ms).some(problem => problem.where === `channels.${channel_id}.url`));
        }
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
        assert.equal(core.view(board, base_ms + (board.heartbeat_seconds + 1) * 1000).status, 'stale');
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
        board => { board.channels.y = { position: 1, name: 'Extra', url: 'https://a.example', items: { a: { kind: 'task', title: 'Answer', state: 'done' } } }; },
        board => { board.channels.s = { position: 1, name: 'Extra', url: 'https://a.example', items: { a: { kind: 'task', title: 'Answer', state: 'done', url: 'javascript://x' } } }; },
        board => { board.channels.r = { position: 1, name: 'Extra', url: 'https://a.example', items: { a: { kind: 'task', title: 'Answer', state: 'waiting', url: 'aibo://task/a' } } }; },
        board => { board.channels.q = { position: 1, name: 'Extra', url: 'https://a.example', items: { a: { kind: 'task', title: 'Answer', state: 'review', url: 'aibo://task/a', needs: '   ' } } }; },
        board => { board.channels.z = { position: 1, name: 'Extra', url: 'https://a.example', items: { a: { kind: 'thread', title: 'Run', url: 'aibo://task/a', state: 'working' } } }; },
        board => { board.channels.w = { position: 1, name: 'Extra', url: 'https://a.example', items: { a: { kind: 'thread', title: 'Run', url: 'aibo://task/a', state: 'working', last_activity_at: iso(base_ms + 3_600_000) } } }; },
        board => { board.channels.v = { position: 1, name: 'Extra', url: 'https://a.example', items: { 'bad id!': { kind: 'task', title: 'Run', url: 'aibo://task/a', state: 'done' } } }; },
        board => { board.channels.u = { position: 1, name: 'Extra', url: 'https://a.example', items: {}, colour: 'red' }; },
        board => { board.channels.t = { position: 1, name: 'Extra', url: 'https://a.example', items: { a: { kind: 'task', title: 'Run', url: 'aibo://task/a', state: 'done', colour: 'red' } } }; },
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

test('a time that names no calendar day or hour is refused, and a missing clock never shows a board as current', () => {
    for (const bad_time of ['2026-02-30T10:00Z', '2026-12-18T24:00Z', '2026-13-01T00:00Z', '2026-12-18T10:60Z', '2026-12-18T10:00:60Z', '2026-12-18T10:00:00.123456Z', '0099-01-01T00:00Z']) {
        assert.ok(core.validate({ ...boardOf('done'), updated_at: bad_time }, base_ms).some(problem => problem.where === 'updated_at'), bad_time);
    }
    for (const no_clock of [undefined, NaN, Infinity]) {
        assert.equal(core.view(boardOf('working'), no_clock).status, 'invalid');
        assert.equal(core.validate(boardOf('working'), no_clock).length, 1);
    }
    assert.deepEqual(core.validate({ ...boardOf('done'), title: '\u{1F525}'.repeat(80) }, base_ms), []);
});

test('the needs-you list puts stopped work first, then questions, then reviews, across channels', () => {
    const board = boardOf('review');
    board.channels.d = { position: 1, name: 'D', url: 'https://claude.ai/messages/d', items: {
        w: { kind: 'task', title: 'W', state: 'waiting', url: 'aibo://task/w', needs: 'An answer.' },
        f: { kind: 'task', title: 'F', state: 'failed', url: 'aibo://task/f', needs: 'A restart.' },
    } };
    assert.deepEqual(core.view(board, base_ms).needs_you.map(entry => entry.flag), ['failed', 'waiting', 'review']);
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
                done: { kind: 'thread', title: 'Old fix', state: 'done', url: 'https://claude.ai/messages/chan_ci?thread=x', last_activity_at: iso(base_ms - 86_400_000) },
                run: { kind: 'thread', title: 'Timing run', state: 'working', url: 'https://claude.ai/messages/chan_ci?thread=x', last_activity_at: iso(base_ms - 60_000) },
                hush: { kind: 'thread', title: 'Watchdog', state: 'working', url: 'https://claude.ai/messages/chan_ci?thread=x', last_activity_at: iso(base_ms - 420_000) },
                edge: { kind: 'thread', title: 'Edge', state: 'working', url: 'https://claude.ai/messages/chan_ci?thread=e', last_activity_at: iso(base_ms - 301_000) },
                ask: { kind: 'thread', title: 'Plan', state: 'waiting', last_activity_at: iso(base_ms - 30_000), needs: 'Pick a plan.', url: 'https://claude.ai/messages/chan_ci?thread=ask' },
            } },
        },
    };
    const board_view = core.view(board, base_ms + 120_000);
    assert.equal(board_view.status, 'attention');
    assert.deepEqual(board_view.channels[0].items.map(item => `${item.id}:${item.flag}`), ['ask:waiting', 'hush:silent', 'edge:silent', 'run:working', 'done:done']);
    assert.equal(board_view.channels[0].items[1].silent_seconds, 420);
    assert.deepEqual(board_view.counts, { channels: 1, items: 5, needs_you: 1, silent: 2, working: 1, done: 1 });
    assert.equal(core.view(board, base_ms + 301_000).status, 'stale');
});
