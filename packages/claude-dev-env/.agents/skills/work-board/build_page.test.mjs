import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

import { buildPage } from './build_page.mjs';
import { BOARD_CORE_PATH, loadBoardCore } from './board_core.mjs';

const script_path = fileURLToPath(new URL('./build_page.mjs', import.meta.url));
const slot = (page_html, id) => new RegExp(`<script[^>]*id="${id}">\\n?([\\s\\S]*?)\\n?</script>`).exec(page_html)[1];
const start_ms = Date.parse('2026-12-18T22:00:00.000Z');
const sample_board = {
    schema: 'work-board/1', title: 'Every channel </script><b>', updater: 'collector', updated_at: new Date(start_ms).toISOString(),
    heartbeat_seconds: 300, quiet_seconds: 300,
    channels: { c: { position: 0, name: 'Build speed', url: 'https://claude.ai/messages/c', items: { t: { kind: 'thread', title: 'Run', state: 'working', last_activity_at: new Date(start_ms).toISOString() } } } },
};

test('the built page carries the board core byte for byte, so the tested rules are the rules it runs', () => {
    const page_html = buildPage();
    assert.equal(slot(page_html, 'work-board-core'), readFileSync(BOARD_CORE_PATH, 'utf8').trimEnd());
    assert.equal(loadBoardCore(slot(page_html, 'work-board-core')).view(sample_board, start_ms).status, 'working');
});

test('a built page with no record shows the empty state, never invented work', () => {
    const page_html = buildPage();
    const board = JSON.parse(slot(page_html, 'work-board-state'));
    assert.equal(board, null);
    assert.equal(loadBoardCore().view(board, start_ms).status, 'empty');
});

test('the record and title go in as text, so a record cannot break out of its script tag', () => {
    const page_html = buildPage({ title: 'Board <one>', state: sample_board });
    assert.ok(!page_html.includes('Every channel </script><b>'));
    assert.deepEqual(JSON.parse(slot(page_html, 'work-board-state')), sample_board);
    assert.match(page_html, /<title>Board &lt;one&gt;<\/title>/);
    assert.equal(JSON.parse(slot(page_html, 'work-board-schema')).$id, 'work-board/1');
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
        assert.deepEqual(Object.keys(JSON.parse(slot(page_html, 'work-board-state')).channels), ['c']);
        const refused = spawnSync(process.execPath, [script_path, '--title'], { encoding: 'utf8' });
        assert.equal(refused.status, 1);
        assert.match(refused.stderr, /expected --name value/);
    } finally {
        rmSync(folder, { recursive: true, force: true });
    }
});

test('the page has no short time units or abbreviations in the words it shows', () => {
    const page_html = readFileSync(fileURLToPath(new URL('./page.html', import.meta.url)), 'utf8');
    const shown_words = page_html.replace(/<style>[\s\S]*?<\/style>/, '').replace(/<pre[\s\S]*?<\/pre>/g, '');
    for (const pattern of [/\d+\s?[hms]\b/, /\$\{[^}]+\}[hms]\b/, /~/, /\bETA\b/, /\bPRs?\b/, /\bCI\b/, /(?<!\.)\bmin\b/]) {
        assert.ok(!pattern.test(shown_words), `page text matches ${pattern}`);
    }
});
