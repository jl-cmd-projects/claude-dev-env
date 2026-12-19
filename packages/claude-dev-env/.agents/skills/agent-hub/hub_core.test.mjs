import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { loadStatusCore } from '../agent-status-page/status_core.mjs';

const hub = new Function(`${readFileSync(new URL('./hub_core.js', import.meta.url), 'utf8')}\nreturn AgentHubCore;`)();
const status_core = loadStatusCore();
const NOW = Date.parse('2026-12-19T22:00:00Z');
const iso = seconds => new Date(NOW + seconds * 1000).toISOString();
const session = (id, extra = {}) => ({ id, title: id, session_status: 'SESSION_STATUS_RUNNING', status_bucket: 'SESSION_STATUS_BUCKET_WORKING', updated_at: iso(-60), ...extra });
const status = (tasks, updated_seconds = -30) => ({ schema: 'agent-status/1', title: 'Run', goal: 'Goal', activity: 'Doing', updater: 'me', updated_at: iso(updated_seconds), heartbeat_seconds: 300, tasks });
const running = estimate => ({ id: 'a', title: 'A', state: 'active', started_at: iso(-60), checked_at: iso(-30), estimate_seconds: estimate });

test('should put a session that asks a question at the top of the attention sort', () => {
  const all_rows = hub.rows([session('quiet'), session('asks', { session_status: 'SESSION_STATUS_IDLE', post_turn_summary: { needs_action: 'Merge now?' } })], {}, NOW, status_core);
  const arranged = hub.arrange(all_rows);
  assert.equal(arranged[0].id, 'asks');
  assert.equal(arranged[0].needs_action, 'Merge now?');
});

test('should join a status to its session and sort by time left', () => {
  const all_rows = hub.rows([session('long'), session('short'), session('none')], { long: status([running(3600)]), short: status([running(300)]) }, NOW, status_core);
  assert.deepEqual(hub.arrange(all_rows, { sort: 'time_left' }).map(item => item.id), ['short', 'long', 'none']);
  assert.equal(all_rows.find(item => item.id === 'short').eta_seconds, 240);
});

test('should flag a working session whose status went silent as stale', () => {
  const [item] = hub.rows([session('s')], { s: status([running(3600)], -900) }, NOW, status_core);
  assert.equal(item.bucket, 'stale');
  assert.equal(item.eta_seconds, null);
});

test('should show a status that fails its checks as failed with its problems', () => {
  const [item] = hub.rows([], { broken: { schema: 'nope' } }, NOW, status_core);
  assert.equal(item.bucket, 'failed');
  assert.ok(item.problems.length > 0);
});

test('should hide archived sessions unless asked and count buckets', () => {
  const all_rows = hub.rows([session('live'), session('old', { session_status: 'SESSION_STATUS_ARCHIVED' })], {}, NOW, status_core);
  assert.deepEqual(hub.arrange(all_rows).map(item => item.id), ['live']);
  assert.equal(hub.arrange(all_rows, { show_archived: true }).length, 2);
  assert.equal(hub.tally(all_rows).working, 1);
});

test('should treat a question left from an earlier turn as stale once the session runs again', () => {
  const [item] = hub.rows([session('resumed', { post_turn_summary: { needs_action: 'Resume the fix now?' } })], {}, NOW, status_core);
  assert.equal(item.bucket, 'working');
  assert.equal(item.needs_action, '');
});

test('should list a session as done once its status page finishes every task', () => {
  const finished = { id: 'a', title: 'A', state: 'done', started_at: iso(-120), finished_at: iso(-60) };
  const [item] = hub.rows([session('wrapping')], { wrapping: status([finished]) }, NOW, status_core);
  assert.equal(item.bucket, 'done');
  assert.equal(item.eta_seconds, null);
});

test('should trust a working status page over a session marked ready for review', () => {
  const [item] = hub.rows([session('busy', { session_status: 'SESSION_STATUS_IDLE', status_bucket: 'SESSION_STATUS_BUCKET_REVIEW_READY' })], { busy: status([running(3600)]) }, NOW, status_core);
  assert.equal(item.bucket, 'working');
  assert.ok(item.eta_seconds > 0);
});
