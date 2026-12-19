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
    channels: { chan_c: { position: 0, name: 'Build speed', items: { cmsg_t: { kind: 'thread', title: 'Run', state: 'working', last_activity_at: now_iso } } } },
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
    const check_run = runCheck(good_board);
    assert.equal(check_run.status, 0, check_run.stderr);
    assert.match(check_run.stdout, /^working: 0 need you, 0 gone quiet, 1 working, 1 channels/);
});

test('the check refuses a record the page would refuse, and names each problem', () => {
    const bad_board = structuredClone(good_board);
    bad_board.channels.chan_c.items.cmsg_t.state = 'waiting';
    bad_board.channels.chan_c.items.cmsg_t.url = 'https://claude.ai/messages/chan_c';
    const check_run = runCheck(bad_board);
    assert.equal(check_run.status, 1);
    assert.match(check_run.stderr, /carries a link of its own, but the board builds every link from ids\. \(channels\.chan_c\.items\.cmsg_t\.url\)/);
    assert.match(check_run.stderr, /needs you but does not say what it needs/);
});

test('the check refuses a missing file name and a file that is not JSON, with a reason', () => {
    const no_file = spawnSync(process.execPath, [script_path], { encoding: 'utf8' });
    assert.equal(no_file.status, 1);
    assert.match(no_file.stderr, /usage: check_board\.mjs board\.json/);
    const folder = mkdtempSync(join(tmpdir(), 'work-board-check-'));
    try {
        const board_path = join(folder, 'board.json');
        writeFileSync(board_path, '{ not json');
        const bad_json = spawnSync(process.execPath, [script_path, board_path], { encoding: 'utf8' });
        assert.equal(bad_json.status, 1);
        assert.ok(bad_json.stderr.trim().length > 0);
    } finally {
        rmSync(folder, { recursive: true, force: true });
    }
});
