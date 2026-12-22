import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import fc from 'fast-check';
import { loadStatusCore } from '../agent-status-page/status_core.mjs';

const hub = new Function(`${readFileSync(new URL('./hub_core.js', import.meta.url), 'utf8')}\nreturn AgentHubCore;`)();
const status_core = loadStatusCore();
const NOW = Date.parse('2026-12-19T22:00:00Z');
const iso = seconds => new Date(NOW + seconds * 1000).toISOString();
const runs = { numRuns: 300 };
const rank = bucket => hub.ALL_BUCKETS.indexOf(bucket);

const ALL_SESSION_STATUSES = ['SESSION_STATUS_RUNNING', 'SESSION_STATUS_IDLE', 'SESSION_STATUS_ARCHIVED'];
const ALL_PLATFORM_BUCKETS = ['SESSION_STATUS_BUCKET_WORKING', 'SESSION_STATUS_BUCKET_BLOCKED', 'SESSION_STATUS_BUCKET_REVIEW_READY', 'SESSION_STATUS_BUCKET_COMPLETED', 'SESSION_STATUS_BUCKET_FAILED', 'SOMETHING_NEW'];
const id_arbitrary = fc.stringMatching(/^session_[A-Za-z0-9]{8,12}$/);
const session_arbitrary = id => fc.record({
  id: fc.constant(id), title: fc.string({ minLength: 1, maxLength: 20 }),
  session_status: fc.constantFrom(...ALL_SESSION_STATUSES), status_bucket: fc.constantFrom(...ALL_PLATFORM_BUCKETS),
  updated_at: fc.integer({ min: -86400, max: 0 }).map(iso),
  post_turn_summary: fc.option(fc.record({ needs_action: fc.string({ minLength: 1, maxLength: 30 }) }), { nil: undefined }),
}, { requiredKeys: ['id', 'title', 'session_status', 'status_bucket', 'updated_at'] });
const task_arbitrary = index => fc.oneof(
  fc.record({ id: fc.constant(`t${index}`), title: fc.constant('T'), state: fc.constant('todo'), estimate_seconds: fc.integer({ min: 1, max: 7200 }) }),
  fc.integer({ min: 1, max: 7200 }).map(age => ({ id: `t${index}`, title: 'T', state: 'active', started_at: iso(-age), checked_at: iso(-Math.min(age, 60)), estimate_seconds: 3600 })),
  fc.integer({ min: 61, max: 7200 }).map(age => ({ id: `t${index}`, title: 'T', state: 'done', started_at: iso(-age), finished_at: iso(-60) })),
  fc.constant({ id: `t${index}`, title: 'T', state: 'blocked', note: 'waits' }));
const status_arbitrary = fc.oneof(
  fc.tuple(fc.integer({ min: 1, max: 5 }), fc.integer({ min: -3600, max: 0 })).chain(([size, updated]) => fc.tuple(...Array.from({ length: size }, (_unused, index) => task_arbitrary(index))).map(all_tasks => ({
    schema: 'agent-status/1', title: 'Run', goal: 'Goal', activity: 'Doing', updater: 'agent', updated_at: iso(updated), heartbeat_seconds: 300, tasks: all_tasks }))),
  fc.anything());
const board_arbitrary = fc.uniqueArray(id_arbitrary, { maxLength: 12 }).chain(all_ids => fc.tuple(
  fc.tuple(...all_ids.map(id => fc.option(session_arbitrary(id), { nil: null }))),
  fc.tuple(...all_ids.map(() => fc.option(status_arbitrary, { nil: undefined }))),
).map(([all_sessions, all_statuses]) => ({
  sessions: all_sessions.filter(Boolean),
  statuses: Object.fromEntries(all_ids.map((id, index) => [id, all_statuses[index]]).filter(([, state]) => state !== undefined)),
})));
const rowsOf = board => hub.rows(board.sessions, board.statuses, NOW, status_core);

test('should give every agent exactly one row in a known bucket, whatever the input', () => {
  fc.assert(fc.property(board_arbitrary, board => {
    const all_rows = rowsOf(board);
    const all_ids = new Set([...board.sessions.map(each => each.id), ...Object.keys(board.statuses)]);
    assert.equal(all_rows.length, all_ids.size);
    for (const item of all_rows) assert.ok(hub.ALL_BUCKETS.includes(item.bucket), item.bucket);
  }), runs);
});

test('should never say a running session waits on the person on the session list alone', () => {
  fc.assert(fc.property(board_arbitrary, board => {
    for (const item of rowsOf(board)) {
      const session = board.sessions.find(each => each.id === item.id);
      const is_session_only = session && board.statuses[item.id] === undefined;
      if (is_session_only && session.session_status === 'SESSION_STATUS_RUNNING' && session.status_bucket !== 'SESSION_STATUS_BUCKET_BLOCKED') assert.notEqual(item.bucket, 'needs_you');
    }
  }), runs);
});

test('should show a status record that fails its checks as failed, never as healthy', () => {
  fc.assert(fc.property(id_arbitrary, fc.anything(), (id, junk) => {
    fc.pre(status_core.view(junk, NOW).status === 'invalid');
    const [item] = hub.rows([], { [id]: junk }, NOW, status_core);
    assert.equal(item.bucket, 'failed');
    assert.equal(item.eta_seconds, null);
    assert.equal(item.progress_percent, null);
  }), runs);
});

test('should give a percent only as a whole number from 0 to 100, and refuse a record that brings its own', () => {
  fc.assert(fc.property(board_arbitrary, board => {
    for (const { progress_percent } of rowsOf(board)) assert.ok(progress_percent === null || (Number.isInteger(progress_percent) && progress_percent >= 0 && progress_percent <= 100), String(progress_percent));
  }), runs);
  const text_percent = '50%;background:url(//example.com)';
  const counted = { ...running(3600), items: { done: 1, total: 2 } };
  const all_records = { sound: status([counted]), own_percent: { ...status([counted]), progress_percent: text_percent }, text_count: status([{ ...counted, items: { done: text_percent, total: 2 } }]) };
  const row_by_id = Object.fromEntries(hub.rows([], all_records, NOW, status_core).map(row => [row.id, row]));
  assert.equal(row_by_id.sound.progress_percent, 50);
  for (const id of ['own_percent', 'text_count']) assert.deepEqual([row_by_id[id].bucket, row_by_id[id].progress_percent], ['failed', null], id);
});

test('should only link a session id to claude.ai and only pass through https links', () => {
  fc.assert(fc.property(board_arbitrary, fc.string(), (board, stray_id) => {
    const all_rows = hub.rows(board.sessions, { ...board.statuses, [`x${stray_id.replace(/[^A-Za-z0-9]/g, '')}`]: null }, NOW, status_core);
    for (const item of all_rows) {
      if (item.url !== null) assert.equal(item.url, `https://claude.ai/code/${item.id}`);
      if (item.url !== null) assert.match(item.id, hub.SESSION_ID_PATTERN);
      for (const each of item.links) assert.match(each.url, /^https:\/\/[^\s"'<>]+$/);
    }
  }), runs);
});

test('should keep every arrangement a filtered permutation in the order its sort promises', () => {
  const options_arbitrary = fc.record({
    sort: fc.constantFrom(...hub.ALL_SORTS), show_archived: fc.boolean(), query: fc.constantFrom('', 'a', 'session', 'zz'),
    buckets: fc.option(fc.subarray(hub.ALL_BUCKETS, { minLength: 1 }), { nil: null }),
  });
  fc.assert(fc.property(board_arbitrary, options_arbitrary, (board, options) => {
    const all_rows = rowsOf(board);
    const arranged = hub.arrange(all_rows, options);
    assert.ok(arranged.every(item => all_rows.includes(item)));
    assert.equal(new Set(arranged).size, arranged.length);
    assert.ok(arranged.every(item => options.show_archived || !item.is_archived));
    assert.ok(arranged.every(item => !options.buckets || options.buckets.includes(item.bucket)));
    for (let index = 1; index < arranged.length; index += 1) {
      const [before, after] = [arranged[index - 1], arranged[index]];
      if (options.sort === 'attention') assert.ok(rank(before.bucket) <= rank(after.bucket));
      if (options.sort === 'time_left') assert.ok((before.eta_seconds ?? Infinity) <= (after.eta_seconds ?? Infinity));
      if (options.sort === 'recent') assert.ok((before.updated_ms ?? 0) >= (after.updated_ms ?? 0));
    }
  }), runs);
});

test('should count each shown row in exactly one bucket', () => {
  fc.assert(fc.property(board_arbitrary, fc.boolean(), (board, show_archived) => {
    const all_rows = rowsOf(board);
    const tally = hub.tally(all_rows, { show_archived });
    const total = Object.values(tally).reduce((sum, number) => sum + number, 0);
    assert.equal(total, all_rows.filter(item => show_archived || !item.is_archived).length);
  }), runs);
});

const session = (id, extra = {}) => ({ id, title: id, session_status: 'SESSION_STATUS_RUNNING', status_bucket: 'SESSION_STATUS_BUCKET_WORKING', updated_at: iso(-60), ...extra });
const status = (tasks, updated_seconds = -30) => ({ schema: 'agent-status/1', title: 'Run', goal: 'Goal', activity: 'Doing', updater: 'me', updated_at: iso(updated_seconds), heartbeat_seconds: 300, tasks });
const running = estimate => ({ id: 'a', title: 'A', state: 'active', started_at: iso(-60), checked_at: iso(-30), estimate_seconds: estimate });

test('should put a stopped session that asks a question first and drop a stale one from a running session', () => {
  const all_rows = hub.rows([
    session('session_quiet0001'),
    session('session_asks00001', { session_status: 'SESSION_STATUS_IDLE', post_turn_summary: { needs_action: 'Merge now?' } }),
    session('session_resumed01', { post_turn_summary: { needs_action: 'Resume the fix now?' } }),
  ], {}, NOW, status_core);
  const arranged = hub.arrange(all_rows);
  assert.equal(arranged[0].id, 'session_asks00001');
  assert.equal(all_rows.find(item => item.id === 'session_resumed01').bucket, 'working');
});

test('should trust a working status page over a session the platform marks ready for review', () => {
  const [item] = hub.rows([session('session_busy00001', { session_status: 'SESSION_STATUS_IDLE', status_bucket: 'SESSION_STATUS_BUCKET_REVIEW_READY' })], { session_busy00001: status([running(3600)]) }, NOW, status_core);
  assert.equal(item.bucket, 'working');
  assert.equal(item.eta_seconds, 3540);
});

test('should keep a blocked status visible after its quiet session is archived', () => {
  const blocked = { id: 'a', title: 'A', state: 'blocked', note: 'Approve the deploy' };
  const [item] = hub.rows([session('session_quiet0002', { session_status: 'SESSION_STATUS_ARCHIVED', status_bucket: 'SESSION_STATUS_BUCKET_REVIEW_READY' })], { session_quiet0002: status([blocked]) }, NOW, status_core);
  assert.equal(item.bucket, 'needs_you');
  assert.equal(item.is_archived, false);
});

test('should file a status page that went silent as stale and archive a finished one after a day', () => {
  const finished = { id: 'a', title: 'A', state: 'done', started_at: iso(-90000), finished_at: iso(-88000) };
  const all_rows = hub.rows([], { stalled: status([running(3600)], -900), old: status([finished], -88000) }, NOW, status_core);
  assert.equal(all_rows.find(item => item.id === 'stalled').bucket, 'stale');
  assert.equal(all_rows.find(item => item.id === 'old').is_archived, true);
});
