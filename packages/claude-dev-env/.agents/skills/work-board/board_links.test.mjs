import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import { BOARD_CORE_PATH, loadBoardCore } from './board_core.mjs';

const core = loadBoardCore();
const base_ms = Date.parse('2026-12-18T22:00:00.000Z');
const iso = ms => new Date(ms).toISOString();
const MAIN_ID = 'chan_01V6oqFJ8541oBXdLwthW1Mf';
const QUEUE_ID = 'chan_01T5gm8ZwzdZ717uGcm1qKGL';
const CI_ID = 'chan_01A4VGLqaxRuT6YsPU8TZ4hk';

const threadOf = (title, state = 'working') => ({ kind: 'thread', title, state, last_activity_at: iso(base_ms - 60_000), ...(state === 'working' || state === 'done' ? {} : { needs: 'Your answer.' }) });
const taskOf = (title, state = 'waiting') => ({ kind: 'task', title, state, needs: 'Your answer.' });

const boardOfChannels = () => ({
    schema: 'work-board/1', title: 'Every channel', updater: 'Board collector', updated_at: iso(base_ms), heartbeat_seconds: 300, quiet_seconds: 300,
    channels: {
        [MAIN_ID]: { position: 0, name: 'Main channel', main: true, items: {
            cmsg_01V6oqFJ8541oBXdLwthW1MfA1: threadOf('Status board', 'review'),
            u0a1b2c3d4e5f60718293a4b5c6d7e8f9: taskOf('Pick a board layout'),
        } },
        [QUEUE_ID]: { position: 1, name: 'Correction queue', items: {
            cmsg_01T5gm8ZwzdZ717uGcm1qKGL3AgkkgGzE6AC7wN1aTShwJ: threadOf('Board buttons'),
            cmsg_01T5gm8ZwzdZ717uGcm1qKGL79Y4Sk9vE6pxTCAiL5L74E: threadOf('Board buttons, second try', 'done'),
            u40156e4e901a1c6b195061afc6e501c2: taskOf('Make every board button open its own item', 'failed'),
        } },
        [CI_ID]: { position: 2, name: 'Build speed', items: {
            cmsg_01A4VGLqaxRuT6YsPU8TZ4hkQ9: threadOf('Timing run', 'waiting'),
        } },
    },
});

function linkProblems(board, board_view) {
    const all_problems = [];
    const all_links = new Set();
    for (const channel_view of board_view.channels) {
        const channel = board.channels[channel_view.id];
        const channel_link = channel.main === true ? 'https://claude.ai/messages' : `https://claude.ai/messages/${channel_view.id}`;
        if (channel_view.url !== channel_link) all_problems.push(`channel ${channel_view.id} opens ${channel_view.url}`);
        for (const item_view of channel_view.items) {
            const parsed = new URL(item_view.url);
            const opens_own_item = item_view.kind === 'thread'
                ? parsed.protocol === 'https:' && parsed.host === 'claude.ai' && parsed.pathname === `/code/project/${channel_view.id}` && parsed.searchParams.get('thread') === item_view.id
                : parsed.protocol === 'aibo:' && item_view.url === `aibo://task/${item_view.id}`;
            if (!opens_own_item) all_problems.push(`${item_view.kind} ${item_view.id} opens ${item_view.url}`);
            if (all_links.has(item_view.url)) all_problems.push(`${item_view.url} opens more than one item`);
            all_links.add(item_view.url);
        }
    }
    return all_problems;
}

test('every channel, thread and task on the board opens its own address, and no two items share one', () => {
    const board = boardOfChannels();
    const board_view = core.view(board, base_ms);
    assert.equal(board_view.problems.length, 0, JSON.stringify(board_view.problems));
    assert.deepEqual(linkProblems(board, board_view), []);
    assert.equal(board_view.channels.flatMap(channel => channel.items).length, 6);
    for (const item of board_view.needs_you) assert.ok(item.url.includes(item.id), item.url);
});

test('a core that sends items to their channel page fails the own address check', () => {
    const core_source = readFileSync(BOARD_CORE_PATH, 'utf8');
    const planted_source = core_source.replace(
        'board_item.kind === "thread" ? `https://claude.ai/code/project/${channel_id}?thread=${item_id}` : `aibo://task/${item_id}`',
        '`https://claude.ai/messages/${channel_id}`',
    );
    assert.notEqual(planted_source, core_source, 'the planted fault did not change the core');
    const board = boardOfChannels();
    const planted_problems = linkProblems(board, loadBoardCore(planted_source).view(board, base_ms));
    assert.equal(planted_problems.filter(problem => problem.includes(' opens https://claude.ai/messages/')).length, 6);
});

test('the Dec 18 record, where every item carried its channel page as its link, is refused', () => {
    const board = boardOfChannels();
    for (const [channel_id, channel] of Object.entries(board.channels)) {
        channel.url = channel.main === true ? 'https://claude.ai/messages' : `https://claude.ai/messages/${channel_id}`;
        for (const item of Object.values(channel.items)) item.url = channel.url;
    }
    const all_problems = core.validate(board, base_ms);
    const all_link_fields = all_problems.filter(problem => problem.where.endsWith('.url')).map(problem => problem.where);
    assert.equal(all_link_fields.length, 3 + 6);
    assert.ok(all_problems.every(problem => problem.message.includes('builds every link from ids')));
    assert.equal(core.view(board, base_ms).status, 'invalid');
});

test('an item or channel whose id cannot open it is refused, so a channel id never stands in for a thread', () => {
    const cases = [
        [board => { board.channels[QUEUE_ID].items[QUEUE_ID] = threadOf('Channel passed off as a thread'); }, `channels.${QUEUE_ID}.items.${QUEUE_ID}`],
        [board => { board.channels[QUEUE_ID].items.cmsg_01T5gm8ZwzdZ717uGcm1qKGLZZ = taskOf('Thread passed off as a task'); }, `channels.${QUEUE_ID}.items.cmsg_01T5gm8ZwzdZ717uGcm1qKGLZZ`],
        [board => { board.channels[QUEUE_ID].items.u40156e4e901a1c6b195061afc6e501c3 = threadOf('Task passed off as a thread'); }, `channels.${QUEUE_ID}.items.u40156e4e901a1c6b195061afc6e501c3`],
        [board => { board.channels.queue = { position: 3, name: 'Nameless', items: {} }; }, 'channels.queue'],
        [board => { board.channels[CI_ID].main = true; }, 'channels'],
        [board => { board.channels[CI_ID].main = false; }, `channels.${CI_ID}.main`],
    ];
    for (const [breaker, where] of cases) {
        const board = boardOfChannels();
        breaker(board);
        const all_problems = core.validate(board, base_ms);
        assert.ok(all_problems.some(problem => problem.where === where), `${where}: ${JSON.stringify(all_problems)}`);
    }
});
