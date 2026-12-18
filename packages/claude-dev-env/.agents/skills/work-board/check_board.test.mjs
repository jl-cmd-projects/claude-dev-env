import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const script_path = fileURLToPath(new URL('./check_board.mjs', import.meta.url));
const now_iso = new Date().toISOString();
const good_board = {
    schema: 'work-board/1', title: 'Every channel', updater: 'collector', updated_at: now_iso, heartbeat_seconds: 300, quiet_seconds: 300,
    channels: { c: { position: 0, name: 'Build speed', url: 'https://claude.ai/messages/c', items: { t: { kind: 'thread', title: 'Run', state: 'working', last_activity_at: now_iso } } } },
};

function runCheck(board) {
    const folder = mkdtempSync(join(tmpdir(), 'work-board-check-'));
    try {
        const board_path = join(folder, 'board.json');
        writeFileSync(board_path, JSON.stringify(board));
        return spawnSync(process.execPath, [script_path, board_path], { encoding: 'utf8' });
    } finally {
        rmSync(folder, { recursive: true, force: true });
    }
}

test('the check passes a good record and prints what the page will show', () => {
    const result = runCheck(good_board);
    assert.equal(result.status, 0, result.stderr);
    assert.match(result.stdout, /^working: 0 need you, 0 gone quiet, 1 working, 1 channels/);
});

test('the check refuses a record the page would refuse, and names each problem', () => {
    const bad_board = structuredClone(good_board);
    bad_board.channels.c.items.t.state = 'waiting';
    const result = runCheck(bad_board);
    assert.equal(result.status, 1);
    assert.match(result.stderr, /needs you but has no link to open it\. \(channels\.c\.items\.t\.url\)/);
    assert.match(result.stderr, /needs you but does not say what it needs/);
});
