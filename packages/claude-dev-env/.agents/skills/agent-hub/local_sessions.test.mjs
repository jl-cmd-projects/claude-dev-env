import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import fc from 'fast-check';

const local = new Function(`${readFileSync(new URL('./local_sessions.js', import.meta.url), 'utf8')}\nreturn AgentHubLocalSessions;`)();
const hub = new Function(`${readFileSync(new URL('./hub_core.js', import.meta.url), 'utf8')}\nreturn AgentHubCore;`)();
const NOW = Date.parse('2026-12-19T22:00:00Z');
const runs = { numRuns: 400 };
const ASK_TOOLS = ['AskUserQuestion', 'ExitPlanMode'];
const base = { sessionId: 'abc', isSidechain: false, cwd: '/w' };
const user = content => ({ ...base, type: 'user', message: { role: 'user', content } });
const assistant = all_blocks => ({ ...base, type: 'assistant', message: { role: 'assistant', content: all_blocks } });
const text = words => ({ type: 'text', text: words });
const toolUse = (id, name = 'Bash', input = {}) => ({ type: 'tool_use', id, name, input });
const toolResult = id => ({ type: 'tool_result', tool_use_id: id, content: 'ok' });
const bucketOf = (records, silent_seconds = 5) => hub.sessionBucket(local.fromTranscript(records, NOW - silent_seconds * 1000, NOW));

const record_arbitrary = fc.oneof(
  fc.constantFrom('hi', 'fix it').map(user),
  fc.constantFrom('t1', 't2').map(id => user([toolResult(id)])),
  fc.constantFrom('done', 'Working on it').map(words => assistant([text(words)])),
  fc.tuple(fc.constantFrom('t1', 't2'), fc.constantFrom('Bash', ...ASK_TOOLS)).map(([id, name]) => assistant([toolUse(id, name, { questions: [{ question: 'Go?' }] })])),
  fc.record({ type: fc.constantFrom('custom-title', 'summary', 'last-prompt', 'attachment'), sessionId: fc.constant('abc'), customTitle: fc.string(), summary: fc.string(), lastPrompt: fc.string() }),
  fc.anything(),
);
const transcript_arbitrary = fc.array(record_arbitrary, { maxLength: 30 });

test('should turn any transcript into one session in a known bucket or nothing, without throwing', () => {
  fc.assert(fc.property(transcript_arbitrary, fc.integer({ min: 0, max: 200000 }), (records, silent) => {
    const session = local.fromTranscript(records, NOW - silent * 1000, NOW);
    if (session === null) return;
    assert.equal(session.id, 'abc');
    assert.ok(hub.ALL_BUCKETS.includes(hub.sessionBucket(session)));
    assert.ok(session.title.length > 0 && session.title.length <= 160);
  }), runs);
});

test('should never call a session working once its transcript has been silent past the limit', () => {
  fc.assert(fc.property(transcript_arbitrary, fc.integer({ min: local.SILENT_SECONDS, max: 200000 }), (records, silent) => {
    const session = local.fromTranscript(records, NOW - silent * 1000, NOW);
    if (session) assert.notEqual(hub.sessionBucket(session), 'working');
  }), runs);
});

test('should say the session needs you exactly when its last turn asks and nothing answered', () => {
  const isTurn = each => each !== null && typeof each === 'object' && (each.type === 'user' || each.type === 'assistant') && each.message !== null && typeof each.message === 'object' && !Array.isArray(each.message) && each.isSidechain !== true;
  const blocks = each => (Array.isArray(each.message.content) ? each.message.content : []);
  fc.assert(fc.property(transcript_arbitrary, records => {
    const session = local.fromTranscript(records, NOW - 5000, NOW);
    if (!session) return;
    const all_turns = records.filter(isTurn);
    const last = all_turns[all_turns.length - 1];
    const answered = new Set(all_turns.flatMap(each => blocks(each).filter(block => block?.type === 'tool_result').map(block => block.tool_use_id)));
    const asks = last.type === 'assistant' && blocks(last).some(block => block?.type === 'tool_use' && ASK_TOOLS.includes(block.name) && !answered.has(block.id));
    assert.equal(hub.sessionBucket(session) === 'needs_you', asks);
  }), runs);
});

test('should read the states a person sees from short transcripts', () => {
  assert.equal(bucketOf([user('fix it'), assistant([toolUse('t1')])]), 'working');
  assert.equal(bucketOf([user('fix it'), assistant([toolUse('t1')]), user([toolResult('t1')])]), 'working');
  assert.equal(bucketOf([user('fix it'), assistant([text('Done, PR open.')])]), 'idle');
  assert.equal(bucketOf([user('fix it'), assistant([toolUse('t1')]), user([toolResult('t1')]), user([text('[Request interrupted by user for tool use]')])]), 'idle');
  assert.equal(bucketOf([user('fix it'), assistant([text('Done.')]), user('<command-name>/model</command-name>'), user('<local-command-stdout>Set model</local-command-stdout>')]), 'idle');
  assert.equal(bucketOf([user('fix it'), assistant([toolUse('q', 'AskUserQuestion', { questions: [{ question: 'Merge?' }] })])]), 'needs_you');
  assert.equal(bucketOf([user('fix it'), assistant([text('Done.')])], 50000), 'done');
  const titled = local.fromTranscript([{ type: 'custom-title', sessionId: 'abc', customTitle: 'Export fix' }, user('fix it'), assistant([text('ok')])], NOW, NOW);
  assert.equal(titled.title, 'Export fix');
  assert.equal(local.parseLines('{"a":1}\nnot json\n\n{"b":2}').length, 2);
});

test('should show a permission prompt as needing you only while the turn waits and nothing was written after it', () => {
  fc.assert(fc.property(transcript_arbitrary, fc.integer({ min: -600, max: 600 }), (records, offset_seconds) => {
    const modified_ms = NOW - 5000;
    const waiting = { message: 'Claude needs your permission', at_ms: modified_ms + offset_seconds * 1000 };
    const plain = local.fromTranscript(records, modified_ms, NOW);
    const marked = local.fromTranscript(records, modified_ms, NOW, '', waiting);
    if (!plain) return;
    const is_mid_turn = hub.sessionBucket(plain) === 'working';
    if (offset_seconds < 0 || !is_mid_turn) assert.equal(hub.sessionBucket(marked), hub.sessionBucket(plain));
    else assert.equal(hub.sessionBucket(marked), 'needs_you');
  }), runs);
});
