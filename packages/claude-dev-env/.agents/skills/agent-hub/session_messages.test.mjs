import { test } from 'node:test';
import assert from 'node:assert/strict';
import fc from 'fast-check';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { conversation, HUB_NOTICE } from './session_messages.mjs';

const textArbitrary = fc.stringMatching(/^[A-Za-z0-9][A-Za-z0-9 .,!?-]{0,60}[A-Za-z0-9]$/);
const turnArbitrary = fc.record({ role: fc.constantFrom('assistant', 'user', 'peer', 'hub'), text: textArbitrary });

const recordFor = turn => {
  if (turn.role === 'assistant') return { type: 'assistant', message: { content: [{ type: 'text', text: turn.text }] } };
  if (turn.role === 'user') return { type: 'user', message: { role: 'user', content: turn.text } };
  return { type: 'user', message: { content: 'Another Claude session sent a message' }, origin: { kind: 'peer', name: turn.role === 'hub' ? 'hub-relay' : 'other-session', body: turn.role === 'hub' ? `${turn.text}\n\n${HUB_NOTICE}` : turn.text } };
};
const roleFor = role => role === 'hub' ? 'you' : role;

test('should return the last twenty turns in order, naming who spoke, whatever the transcript holds', () => {
  fc.assert(fc.property(fc.array(turnArbitrary, { minLength: 15, maxLength: 40 }), fc.array(fc.constantFrom('tool', 'meta', 'broken'), { maxLength: 6 }), (all_turns, all_noise) => {
    const dir = mkdtempSync(join(tmpdir(), 'session-messages-'));
    try {
      const noise_lines = all_noise.map(kind => kind === 'broken' ? '{not json' : JSON.stringify(kind === 'tool' ? { type: 'user', message: { content: [{ type: 'tool_result', content: 'x' }] } } : { type: 'attachment' }));
      const path = join(dir, 'session.jsonl');
      writeFileSync(path, [...noise_lines, ...all_turns.map(turn => JSON.stringify(recordFor(turn)))].join('\n'));
      const found = conversation(path, 'hub-relay').map(each => ({ role: each.role, text: each.text }));
      assert.deepEqual(found, all_turns.slice(-20).map(turn => ({ role: roleFor(turn.role), text: turn.text })));
    } finally { rmSync(dir, { recursive: true, force: true }); }
  }));
});
