import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { appendFileSync, cpSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

import { readSource, SHELL_PATH, VIEW_PATH, WORDS_PATH } from '../_shared/board/build_page.mjs';
import { buildPage, PAGE_SCRIPT_PATH } from './build_page.mjs';
import { BOARD_CORE_PATH, loadBoardCore } from './board_core.mjs';

const script_path = fileURLToPath(new URL('./build_page.mjs', import.meta.url));
const slot = (page_html, id) => new RegExp(`<script[^>]*id="${id}">\\n?([\\s\\S]*?)\\n?</script>`).exec(page_html)[1];
const start_ms = Date.parse('2026-12-18T22:00:00.000Z');
const sample_board = {
    schema: 'work-board/1', title: 'Every channel </script><b>', updater: 'collector', updated_at: new Date(start_ms).toISOString(),
    heartbeat_seconds: 300, quiet_seconds: 300,
    channels: { chan_c: { position: 0, name: 'Build speed', items: { cmsg_t: { kind: 'thread', title: 'Run', state: 'working', last_activity_at: new Date(start_ms).toISOString() } } } },
};

test('the built page carries the board core byte for byte, so the tested rules are the rules it runs', () => {
    const page_html = buildPage();
    assert.equal(slot(page_html, 'board-core'), readFileSync(BOARD_CORE_PATH, 'utf8').trimEnd());
    assert.equal(loadBoardCore(slot(page_html, 'board-core')).view(sample_board, start_ms).status, 'working');
});

test('a built page with no record shows the empty state, never invented work', () => {
    const page_html = buildPage();
    const board = JSON.parse(slot(page_html, 'board-state'));
    assert.equal(board, null);
    assert.equal(loadBoardCore().view(board, start_ms).status, 'empty');
});

test('the record and title go in as text, so a record cannot break out of its script tag', () => {
    const page_html = buildPage({ title: 'Board <one>', state: sample_board });
    assert.ok(!page_html.includes('Every channel </script><b>'));
    assert.deepEqual(JSON.parse(slot(page_html, 'board-state')), sample_board);
    assert.match(page_html, /<title>Board &lt;one&gt;<\/title>/);
});

test('the command line writes a page with the given title and record, and refuses a bad call', () => {
    const folder = mkdtempSync(join(tmpdir(), 'work-board-build-'));
    try {
        const state_path = join(folder, 'board.json');
        const out_path = join(folder, 'page.html');
        writeFileSync(state_path, JSON.stringify(sample_board));
        const built = spawnSync(process.execPath, [script_path, '--out', out_path, '--title', 'Every channel', '--state', state_path], { encoding: 'utf8' });
        assert.equal(built.status, 0, built.stderr);
        const page_html = readFileSync(out_path, 'utf8');
        assert.match(page_html, /<title>Every channel<\/title>/);
        assert.deepEqual(Object.keys(JSON.parse(slot(page_html, 'board-state')).channels), ['chan_c']);
        const refused = spawnSync(process.execPath, [script_path, '--title'], { encoding: 'utf8' });
        assert.equal(refused.status, 1);
        assert.match(refused.stderr, /expected --name value/);
    } finally {
        rmSync(folder, { recursive: true, force: true });
    }
});

test('the page has no short time units or abbreviations in the words it shows', () => {
    const shown_words = [PAGE_SCRIPT_PATH, SHELL_PATH, VIEW_PATH, WORDS_PATH].map(readSource).join('\n');
    for (const pattern of [/\d+\s?[hms]\b/, /\$\{[^}]+\}[hms]\b/, /~/, /\bETA\b/, /\bPRs?\b/, /\bCI\b/, /(?<!\.)\bmin\b/]) {
        assert.ok(!pattern.test(shown_words), `page text matches ${pattern}`);
    }
});

function renderPage(board, page_window = {}, title = 'Every channel') {
    const page_html = buildPage({ title, state: board });
    const all_scripts = [...page_html.matchAll(/<script(?: id="board-(?:words|view|core|page)")?>([\s\S]*?)<\/script>/g)].map(match => match[1]);
    const all_nodes = {};
    const nodeFor = id => (all_nodes[id] ??= { textContent: '', innerHTML: '', hidden: false, style: {}, dataset: {} });
    nodeFor('board-state').textContent = JSON.stringify(board);
    const page_document = { title, getElementById: nodeFor, body: { dataset: {} }, addEventListener: (_, on_click) => { all_nodes.click = on_click; } };
    all_nodes.document = page_document;
    const page_scope = { document: page_document, addEventListener() {}, setInterval() {}, window: page_window };
    new Function(...Object.keys(page_scope), all_scripts.join('\n'))(...Object.values(page_scope));
    return all_nodes;
}

test('the page links every channel name and item title, and shows record text as text', () => {
    const board = structuredClone(sample_board);
    board.channels.chan_c.name = 'Build <b>speed</b>';
    board.channels.chan_c.items.u0000000a = { kind: 'task', title: 'Pick \u0000 a <i>plan</i>', state: 'waiting', needs: 'Your "pick".' };
    board.channels.chan_d = { position: 1, name: 'Docs', items: { u0000000b: { kind: 'task', title: 'Old', state: 'done' } } };
    const all_nodes = renderPage(board);
    const shown_html = all_nodes.urgent.innerHTML + all_nodes.rest.innerHTML;
    const all_links = [...shown_html.matchAll(/<a [^>]*href="([^"]+)"[^>]*>([^<]*)<\/a>/g)].map(([, href, text]) => `${text} ${href}`);
    for (const expected of ['Build &lt;b&gt;speed&lt;/b&gt; https://claude.ai/messages/chan_c', 'Run https://claude.ai/code/project/chan_c?thread=cmsg_t', 'Pick \u0000 a &lt;i&gt;plan&lt;/i&gt; aibo://task/u0000000a', 'Docs https://claude.ai/messages/chan_d', 'Old aibo://task/u0000000b']) {
        assert.ok(all_links.includes(expected), expected);
    }
    assert.ok(!/<b>|<i>/.test(shown_html));
    assert.match(all_nodes.rest.innerHTML, /Docs/);
});

test('the open page follows each live write, and falls back to its own snapshot when the live record is deleted', async () => {
    const all_listeners = {};
    const database = { doc: path => ({ onSnapshot: on_change => { all_listeners[path] = on_change; } }) };
    const all_nodes = renderPage(sample_board, { claude: { use: async () => database } });
    await new Promise(resolve => setImmediate(resolve));
    const live_board = structuredClone(sample_board);
    live_board.channels.chan_c.items.cmsg_t.title = 'Live run';
    live_board.title = 'Ops';
    all_listeners['board/current']({ exists: true, data: () => live_board, metadata: { fromCache: false } });
    assert.match(all_nodes.rest.innerHTML, /Live run/);
    assert.match(all_nodes.source.textContent, /^Live from this page/);
    assert.equal(all_nodes.document.title, 'Ops');
    all_listeners['board/current']({ exists: false, metadata: { fromCache: false } });
    assert.doesNotMatch(all_nodes.rest.innerHTML, /Live run/);
    assert.equal(all_nodes.source.textContent, 'Snapshot inside this file');
    assert.equal(all_nodes.document.title, sample_board.title);
});

test('a page built with its own title keeps that title until a record names another', () => {
    const all_nodes = renderPage(null, {}, 'Ops board');
    assert.equal(all_nodes.document.title, 'Ops board');
    assert.equal(all_nodes['stamp-text'].textContent, 'Ops board');
});

function closeBoard() {
    const board = structuredClone(sample_board);
    board.channels.chan_c.items.u0000000b = { kind: 'task', title: 'Pick', state: 'waiting', needs: 'Your pick.' };
    return board;
}

test('the owner can ask Claude to close a thread or a whole channel, by id and link, in one comment thread', async () => {
    const all_sent = [];
    const comments = {
        canSendToClaude: async () => 'available',
        anchorFor: async () => ({ path: 'channels', x: 0, y: 0 }),
        sendToClaude: async target => { all_sent.push(target); return { threadId: 'thread_one', commentId: `c${all_sent.length}` }; },
    };
    const all_nodes = renderPage(closeBoard(), { claude: { use: async name => (name === 'comments' ? comments : null) } });
    await new Promise(resolve => setImmediate(resolve));
    assert.match(all_nodes.rest.innerHTML, /data-row="chan_c\/cmsg_t"[^>]*>Close</);
    assert.doesNotMatch(all_nodes.urgent.innerHTML, /<button/);
    const press = dataset => all_nodes.click({ target: { closest: () => ({ dataset }) } });
    press({ action: 'close', row: 'chan_c/cmsg_t' });
    await new Promise(resolve => setImmediate(resolve));
    press({ action: 'close', row: 'chan_c' });
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(all_sent.length, 2);
    assert.ok(all_sent[0].anchor && all_sent[0].text.includes('Thread id cmsg_t, channel id chan_c'));
    assert.ok(all_sent[0].text.includes('https://claude.ai/code/project/chan_c?thread=cmsg_t'));
    assert.equal(all_sent[1].threadId, 'thread_one');
    assert.match(all_sent[1].text, /every open thread in Build speed/);
    assert.match(all_nodes.note.textContent, /^Sent\./);
});

test('viewers who cannot send to Claude see no close buttons', async () => {
    const comments = { canSendToClaude: async () => 'writers_only' };
    const all_nodes = renderPage(closeBoard(), { claude: { use: async name => (name === 'comments' ? comments : null) } });
    await new Promise(resolve => setImmediate(resolve));
    assert.doesNotMatch(all_nodes.rest.innerHTML, /<button/);
});

test('closing a thread that two channels list asks for the one in the row pressed', async () => {
    const all_sent = [];
    const comments = { canSendToClaude: async () => 'available', anchorFor: async () => ({}), sendToClaude: async target => { all_sent.push(target.text); return { threadId: 'thread_one' }; } };
    const board = closeBoard();
    board.channels.chan_d = { position: 1, name: 'Docs', items: { cmsg_t: board.channels.chan_c.items.cmsg_t } };
    const all_nodes = renderPage(board, { claude: { use: async name => (name === 'comments' ? comments : null) } });
    await new Promise(resolve => setImmediate(resolve));
    const all_row_keys = [...all_nodes.rest.innerHTML.matchAll(/<li [^>]*data-item="([^"]+)"/g)].map(match => match[1]);
    assert.deepEqual(all_row_keys, ['chan_c/cmsg_t', 'chan_d/cmsg_t']);
    all_nodes.click({ target: { closest: () => ({ dataset: { action: 'close', row: 'chan_d/cmsg_t' } }) } });
    await new Promise(resolve => setImmediate(resolve));
    assert.match(all_sent[0], /Thread id cmsg_t, channel id chan_d/);
});

test('the built page keeps the description search reads and names its record schema', () => {
    const page_html = buildPage();
    assert.match(page_html, /<meta name="claude:search" content="A live board of every chat channel/);
    assert.match(page_html, /<meta name="work-board:schema" content="work-board\/1">/);
});

test('the build value changes with the markup, styles and scripts, and never with the title or record', () => {
    const buildOf = page_html => /<meta name="work-board:build" content="([0-9a-f]{64})">/.exec(page_html)[1];
    assert.equal(buildOf(buildPage({ title: 'Another title', state: sample_board })), buildOf(buildPage()));
    const folder = mkdtempSync(join(tmpdir(), 'work-board-value-'));
    try {
        for (const each_folder of ['work-board', '_shared/board']) cpSync(fileURLToPath(new URL(`../${each_folder}`, import.meta.url)), join(folder, each_folder), { recursive: true });
        const out_path = join(folder, 'page.html');
        const all_builds = [buildOf(buildPage())];
        for (const [each_file, extra] of [['_shared/board/board.html', '<!-- -->'], ['_shared/board/kit.css', '/**/'], ['_shared/board/board_view.css', '/**/'], ['work-board/board_page.js', '/**/']]) {
            appendFileSync(join(folder, each_file), extra);
            const built = spawnSync(process.execPath, [join(folder, 'work-board/build_page.mjs'), '--out', out_path], { encoding: 'utf8' });
            assert.equal(built.status, 0, built.stderr);
            all_builds.push(buildOf(readFileSync(out_path, 'utf8')));
        }
        assert.equal(new Set(all_builds).size, 5);
    } finally {
        rmSync(folder, { recursive: true, force: true });
    }
});
