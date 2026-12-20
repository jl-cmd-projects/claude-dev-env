import { test } from 'node:test';
import assert from 'node:assert/strict';
import fc from 'fast-check';
import { parsePeers, peerSessions } from './peer_relay.mjs';

const KINDS = ['interactive', 'background', 'cloud', 'Remote Control'];
const STATES = ['idle', 'busy', 'offline'];
const peerArbitrary = fc.record({
  title: fc.stringMatching(/^[A-Za-z0-9][A-Za-z0-9 ._:-]{0,38}[A-Za-z0-9]$/),
  short_id: fc.stringMatching(/^[0-9a-f]{6}$/),
  kind: fc.constantFrom(...KINDS),
  state: fc.constantFrom(...STATES),
});
const rowFor = peer => `  ${peer.title} [${peer.short_id}]  ·  ${peer.kind}  ·  ${peer.state}`;

test('should read back every row that ListAgents prints, whatever noise surrounds it', () => {
  fc.assert(fc.property(fc.array(peerArbitrary, { maxLength: 12 }), fc.string(), (all_peers, noise) => {
    const text = ['This session is hub-relay [aaaaaa] - the name other sessions use.', noise.replace(/\n/g, ' '), 'Peer sessions (n):', ...all_peers.map(rowFor)].join('\n');
    assert.deepEqual(parsePeers(text), all_peers.map(each => ({ ...each })));
  }));
});

test('should keep only cloud and Remote Control rows, with the hub status each state maps to', () => {
  const all_peers = [
    { title: 'Local chat', short_id: '111111', kind: 'interactive', state: 'busy' },
    { title: 'Cloud busy', short_id: '222222', kind: 'cloud', state: 'busy' },
    { title: 'Cloud idle', short_id: '333333', kind: 'cloud', state: 'idle' },
    { title: 'Editor', short_id: '444444', kind: 'Remote Control', state: 'offline' },
  ];
  const found = peerSessions(all_peers, '2026-12-20T10:00:00.000Z');
  assert.deepEqual(found.map(each => [each.id, each.environment_kind, each.status_bucket]), [
    ['peer-222222', 'anthropic_cloud', 'SESSION_STATUS_BUCKET_WORKING'],
    ['peer-333333', 'anthropic_cloud', 'SESSION_STATUS_BUCKET_REVIEW_READY'],
    ['peer-444444', 'remote_control', 'SESSION_STATUS_BUCKET_REVIEW_READY'],
  ]);
});
