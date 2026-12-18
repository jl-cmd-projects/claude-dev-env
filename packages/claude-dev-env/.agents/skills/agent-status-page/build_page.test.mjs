import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

import { buildPage, PAGE_SOURCE_PATH } from './build_page.mjs';
import { loadStatusCore, STATUS_CORE_PATH } from './status_core.mjs';
import { loadWatchdogOverlay, WATCHDOG_OVERLAY_PATH } from './watchdog_overlay.mjs';

const script_path = fileURLToPath(new URL('./build_page.mjs', import.meta.url));
const slot = (page_html, id) => new RegExp(`<script[^>]*id="${id}">\\n?([\\s\\S]*?)\\n?</script>`).exec(page_html)[1];
const start_ms = Date.parse('2026-12-18T12:00:00.000Z');
const sample_state = {
    schema: 'agent-status/1', title: 'Run </script><b>', goal: 'Goal', activity: 'Busy', updater: 'helper',
    updated_at: new Date(start_ms).toISOString(), heartbeat_seconds: 600,
    tasks: [{ id: 'a', title: 'A', state: 'active', started_at: new Date(start_ms).toISOString(), checked_at: new Date(start_ms).toISOString(), estimate_seconds: 600 }],
};

test('the built page carries the status core byte for byte, so the tested rules are the rules it runs', () => {
    const page_html = buildPage();
    assert.equal(slot(page_html, 'agent-status-core'), readFileSync(STATUS_CORE_PATH, 'utf8').trimEnd());
    assert.equal(loadStatusCore(slot(page_html, 'agent-status-core')).view(sample_state, start_ms).status, 'working');
});

test('the built page carries the watchdog overlay byte for byte', () => {
    const page_html = buildPage();
    assert.equal(slot(page_html, 'agent-status-watchdog-overlay'), readFileSync(WATCHDOG_OVERLAY_PATH, 'utf8').trimEnd());
    assert.equal(typeof loadWatchdogOverlay(slot(page_html, 'agent-status-watchdog-overlay')).overlay, 'function');
});

test('a built page with no state shows the empty state, never invented progress', () => {
    const page_html = buildPage();
    const state = JSON.parse(slot(page_html, 'agent-status-state'));
    assert.equal(state, null);
    assert.equal(loadStatusCore().view(state, start_ms).status, 'empty');
});

test('the state and title go in as text, so a status cannot break out of its script tag', () => {
    const page_html = buildPage({ title: 'CI <run>', state: sample_state });
    assert.ok(!page_html.includes('Run </script><b>'));
    assert.deepEqual(JSON.parse(slot(page_html, 'agent-status-state')), sample_state);
    assert.match(page_html, /<title>CI &lt;run&gt;<\/title>/);
    assert.equal(JSON.parse(slot(page_html, 'agent-status-schema')).$id, 'agent-status/1');
});

test('the command line writes a page with the given title and state, and refuses a bad call', () => {
    const folder = mkdtempSync(join(tmpdir(), 'agent-status-build-'));
    try {
        const state_path = join(folder, 'state.json');
        const out_path = join(folder, 'page.html');
        writeFileSync(state_path, JSON.stringify(sample_state));
        const built = spawnSync(process.execPath, [script_path, '--out', out_path, '--title', 'CI run', '--state', state_path], { encoding: 'utf8' });
        assert.equal(built.status, 0, built.stderr);
        const page_html = readFileSync(out_path, 'utf8');
        assert.match(page_html, /<title>CI run<\/title>/);
        assert.equal(JSON.parse(slot(page_html, 'agent-status-state')).tasks[0].id, 'a');
        const refused = spawnSync(process.execPath, [script_path, '--title'], { encoding: 'utf8' });
        assert.equal(refused.status, 1);
        assert.match(refused.stderr, /expected --name value/);
    } finally {
        rmSync(folder, { recursive: true, force: true });
    }
});

test('the page writes every time unit in full and uses no shorthand marks', () => {
    const page_source = readFileSync(PAGE_SOURCE_PATH, 'utf8');
    const script_text = page_source.slice(page_source.lastIndexOf('<script>'));
    const visible_text = page_source.slice(page_source.indexOf('<body'), page_source.indexOf('<details id="agent-status-instructions"'));
    for (const text of [script_text, visible_text]) {
        assert.doesNotMatch(text, /\}[hms]\b|\d[hms]\b|`[hms] /, 'a short time unit such as 5m or 943s');
        assert.doesNotMatch(text, /~|·/, 'a tilde or a middle dot in place of words');
        assert.doesNotMatch(text, /\(median\)|Can't/, 'shorthand or a contraction');
        assert.doesNotMatch(text, /: "(short|narrow)"/, 'a shortened day or month name');
    }
});
