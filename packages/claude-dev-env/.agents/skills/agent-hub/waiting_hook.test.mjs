import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync, readdirSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import fc from 'fast-check';
import { waitingRecord } from './waiting_hook.mjs';

const HOOK_PATH = fileURLToPath(new URL('./waiting_hook.mjs', import.meta.url));
const runHook = (input, hub_dir) => spawnSync(process.execPath, [HOOK_PATH], { input, env: { ...process.env, AGENT_HUB_DIR: hub_dir }, encoding: 'utf8' });

test('should write one waiting record for a permission prompt and exit 0', () => {
  const hub_dir = mkdtempSync(join(tmpdir(), 'agent-hub-hook-'));
  try {
    const result = runHook(JSON.stringify({ hook_event_name: 'Notification', session_id: 'abc-123', notification_type: 'permission_prompt', message: 'Claude needs your permission to use Bash' }), hub_dir);
    assert.equal(result.status, 0);
    const record = JSON.parse(readFileSync(join(hub_dir, 'waiting', 'abc-123.json'), 'utf8'));
    assert.equal(record.message, 'Claude needs your permission to use Bash');
    assert.ok(Number.isFinite(record.at_ms));
  } finally { rmSync(hub_dir, { recursive: true, force: true }); }
});

test('should never fail the session and never write outside the waiting folder, whatever arrives', () => {
  const hub_dir = mkdtempSync(join(tmpdir(), 'agent-hub-hook-'));
  try {
    fc.assert(fc.property(fc.oneof(fc.string(), fc.jsonValue().map(each => JSON.stringify(each)), fc.oneof(fc.string(), fc.constantFrom('../escape', '..', 'a/../../b', '')).map(id => JSON.stringify({ hook_event_name: 'Notification', notification_type: 'permission_prompt', session_id: id }))), input => {
      assert.equal(runHook(input, hub_dir).status, 0);
      assert.ok(readdirSync(hub_dir).every(name => name === 'waiting'));
    }), { numRuns: 40 });
  } finally { rmSync(hub_dir, { recursive: true, force: true }); }
});

test('should ignore notifications that are not permission prompts', () => {
  assert.equal(waitingRecord({ hook_event_name: 'Notification', session_id: 'a', notification_type: 'idle_prompt', message: 'Claude is waiting for your input' }, 1), null);
  assert.equal(waitingRecord({ hook_event_name: 'Stop', session_id: 'a', message: 'permission' }, 1), null);
  assert.deepEqual(waitingRecord({ hook_event_name: 'Notification', session_id: 'a', message: 'Claude needs your permission' }, 7), { id: 'a', record: { message: 'Claude needs your permission', at_ms: 7 } });
});
