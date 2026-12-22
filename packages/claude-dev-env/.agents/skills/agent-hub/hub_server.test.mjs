import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawn, spawnSync } from 'node:child_process';
import { request } from 'node:http';
import { mkdtempSync, rmSync, readdirSync, readFileSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import fc from 'fast-check';
import { runCli } from '../agent-status-page/status_update.mjs';

const SERVER_PATH = fileURLToPath(new URL('./hub_server.mjs', import.meta.url));
const UPDATE_PATH = fileURLToPath(new URL('../agent-status-page/status_update.mjs', import.meta.url));

async function startHub(all_args, makeEnvironment = null) {
  const dir = mkdtempSync(join(tmpdir(), 'agent-hub-'));
  mkdirSync(join(dir, 'claude', 'projects', 'demo'), { recursive: true });
  const source_args = makeEnvironment ? [] : ['--claude-dir', join(dir, 'claude')];
  const child = spawn(process.execPath, [SERVER_PATH, '--dir', dir, ...source_args, '--port', '0', ...all_args], { env: { ...process.env, ...makeEnvironment?.(dir) } });
  const address = await new Promise((resolve, reject) => {
    let text = '';
    child.stdout.on('data', chunk => { text += chunk; const match = text.match(/http:\/\/127\.0\.0\.1:(\d+)\/(\?token=([0-9a-f]+))?/); if (match) resolve({ base: `http://127.0.0.1:${match[1]}`, token: match[3] ?? null }); });
    child.on('exit', code => reject(new Error(`hub exited ${code}`)));
  });
  return { ...address, dir, stop: () => { child.kill(); rmSync(dir, { recursive: true, force: true }); } };
}

const post = (url, body, headers = {}) => fetch(url, { method: 'POST', headers: { 'content-type': 'application/json', ...headers }, body: typeof body === 'string' ? body : JSON.stringify(body) });

test('should carry each status_update write to the hub and stream it to open pages', async () => {
  const hub = await startHub(['--host', '127.0.0.1']);
  try {
    const events = await fetch(`${hub.base}/api/events`);
    const reader = events.body.getReader();
    await reader.read();
    const state_dir = mkdtempSync(join(tmpdir(), 'agent-state-'));
    const run = all_args => spawnSync(process.execPath, [UPDATE_PATH, '--state', join(state_dir, 'run.json'), '--hub', hub.base, '--hub-id', 'session_abcdefgh1', ...all_args], { encoding: 'utf8' });
    assert.equal(run(['--title', 'Build', '--goal', 'Ship it', '--updater', 'test', 'init', 'a|Plan|600']).status, 0);
    assert.equal(run(['start', 'a']).status, 0);
    const board = await (await fetch(`${hub.base}/api/board`)).json();
    assert.equal(board.statuses.session_abcdefgh1.tasks[0].state, 'active');
    const decoder = new TextDecoder();
    let streamed = '';
    for (let chunk = 0; chunk < 20 && !streamed.includes('"active"'); chunk += 1) {
      const { value, done } = await reader.read();
      if (done) break;
      streamed += decoder.decode(value);
    }
    assert.match(streamed, /session_abcdefgh1/);
    await reader.cancel();
    rmSync(state_dir, { recursive: true, force: true });
  } finally { hub.stop(); }
});

test('should exit 3 from status_update when the hub refuses the write, after saving it locally', async () => {
  const hub = await startHub(['--token', 'right-token', '--host', '127.0.0.1']);
  try {
    const state_dir = mkdtempSync(join(tmpdir(), 'agent-state-'));
    const result = spawnSync(process.execPath, [UPDATE_PATH, '--state', join(state_dir, 'run.json'), '--hub', hub.base, '--hub-id', 'run1', '--title', 'B', '--goal', 'G', '--updater', 'u', 'init', 'a|A|60'], { encoding: 'utf8', env: { ...process.env, AGENT_HUB_TOKEN: 'wrong-token' } });
    assert.equal(result.status, 3);
    assert.match(result.stderr, /refused the status \(401\)/);
    assert.deepEqual(readdirSync(state_dir), ['run.json']);
    rmSync(state_dir, { recursive: true, force: true });
  } finally { hub.stop(); }
});

test('should make up a token when it listens beyond this machine and refuse every request without it', async () => {
  const hub = await startHub(['--host', '0.0.0.0']);
  try {
    assert.match(hub.token, /^[0-9a-f]{24}$/);
    for (const path of ['/', '/api/board', '/api/events']) assert.equal((await fetch(hub.base + path)).status, 401);
    const cookie_response = await fetch(`${hub.base}/?token=${hub.token}`, { redirect: 'manual' });
    assert.equal(cookie_response.status, 303);
    const cookie = cookie_response.headers.get('set-cookie').split(';')[0];
    assert.equal((await fetch(`${hub.base}/api/board`, { headers: { cookie } })).status, 200);
    assert.equal((await post(`${hub.base}/api/status/x`, {}, { authorization: `Bearer ${hub.token}`, origin: 'http://evil.example' })).status, 403);
  } finally { hub.stop(); }
});

test('should refuse any status id that could leave the status folder and any body that fails its checks', async () => {
  const hub = await startHub(['--host', '127.0.0.1']);
  try {
    await fc.assert(fc.asyncProperty(fc.string({ minLength: 1, maxLength: 40 }), async raw_id => {
      const response = await post(`${hub.base}/api/status/${encodeURIComponent(raw_id)}`, { schema: 'agent-status/1' });
      assert.ok([400, 404, 422].includes(response.status), `${raw_id} -> ${response.status}`);
      assert.deepEqual(readdirSync(join(hub.dir, 'status')), []);
    }), { numRuns: 60 });
    assert.equal((await post(`${hub.base}/api/status/ok`, '{', {})).status, 400);
    const rebound_status = await new Promise((resolve, reject) => request(`${hub.base}/api/board`, { headers: { host: 'evil.example' } }, response => { response.resume(); resolve(response.statusCode); }).on('error', reject).end());
    assert.equal(rebound_status, 401);
  } finally { hub.stop(); }
});

test('should list a desktop session from its transcript and show a waiting question within one scan', async () => {
  const hub = await startHub(['--host', '127.0.0.1']);
  try {
    const transcript = join(hub.dir, 'claude', 'projects', 'demo', 'local-1.jsonl');
    const base = { sessionId: 'local-1', cwd: '/work/app', isSidechain: false };
    const lines = [
      { ...base, type: 'user', message: { role: 'user', content: 'Ship the export fix' } },
      { ...base, type: 'assistant', message: { role: 'assistant', content: [{ type: 'tool_use', id: 'ask1', name: 'AskUserQuestion', input: { questions: [{ question: 'Merge the fix now?' }] } }] } },
    ];
    writeFileSync(transcript, lines.map(each => JSON.stringify(each)).join('\n'));
    let session = null;
    for (let attempt = 0; attempt < 30 && !session; attempt += 1) {
      await new Promise(resolve => setTimeout(resolve, 250));
      session = (await (await fetch(`${hub.base}/api/board`)).json()).sessions.find(each => each.id === 'local-1');
    }
    assert.equal(session.title, 'Ship the export fix');
    assert.equal(session.status_bucket, 'SESSION_STATUS_BUCKET_BLOCKED');
    assert.equal(session.post_turn_summary.needs_action, 'Merge the fix now?');
  } finally { hub.stop(); }
});

test('should show the estimate of an agent that keeps a status run, from the open run record', async () => {
  const home = mkdtempSync(join(tmpdir(), 'agent-hub-home-'));
  const runs_directory = join(home, '.claude', 'state', 'agent-status-runs');
  const session_id = 'estimate-session';
  runCli(['--state', join(home, 'run.json'), '--updater', 'test', '--title', 'Build', '--goal', 'Ship it', 'init', 'a|Plan|600'], Date.now(), session_id, runs_directory);
  const dir = mkdtempSync(join(tmpdir(), 'agent-hub-'));
  const child = spawn(process.execPath, [SERVER_PATH, '--dir', dir, '--claude-dir', join(dir, 'claude'), '--port', '0', '--host', '127.0.0.1'], { env: { ...process.env, HOME: home, USERPROFILE: home, CLAUDE_CONFIG_DIR: '' } });
  try {
    const base = await new Promise((resolve, reject) => {
      let text = '';
      child.stdout.on('data', chunk => { text += chunk; const match = text.match(/http:\/\/127\.0\.0\.1:(\d+)/); if (match) resolve(`http://127.0.0.1:${match[1]}`); });
      child.on('exit', code => reject(new Error(`hub exited ${code}`)));
    });
    const board = await (await fetch(`${base}/api/board`)).json();
    assert.equal(board.statuses[session_id].tasks[0].estimate_seconds, 600);
  } finally { child.kill(); rmSync(dir, { recursive: true, force: true }); rmSync(home, { recursive: true, force: true }); }
});

test('should list sessions from every account profile, one added while the hub runs included', async () => {
  const addSession = (dir, home_name, id) => {
    const project = join(dir, 'home', home_name, 'projects', 'demo');
    mkdirSync(project, { recursive: true });
    writeFileSync(join(project, `${id}.jsonl`), JSON.stringify({ sessionId: id, type: 'user', message: { role: 'user', content: `Work on ${id}` } }));
  };
  const hub = await startHub(['--host', '127.0.0.1'], dir => {
    addSession(dir, '.claude', 'main-1');
    addSession(dir, '.claude-profiles/first', 'first-1');
    return { HOME: join(dir, 'home'), USERPROFILE: join(dir, 'home'), CLAUDE_CONFIG_DIR: '', LLM_SETTINGS_PROFILES_ROOT: '' };
  });
  try {
    const sessionIds = async () => (await (await fetch(`${hub.base}/api/board`)).json()).sessions.map(each => each.id).sort();
    assert.deepEqual(await sessionIds(), ['first-1', 'main-1']);
    addSession(hub.dir, '.claude-profiles/second', 'second-1');
    let all_ids = [];
    for (let attempt = 0; attempt < 30 && all_ids.length < 3; attempt += 1) {
      await new Promise(resolve => setTimeout(resolve, 250));
      all_ids = await sessionIds();
    }
    assert.deepEqual(all_ids, ['first-1', 'main-1', 'second-1']);
  } finally { hub.stop(); }
});

test('should list cloud and Remote Control sessions that the official relay session reports', async () => {
  const listing = ['This session is hub-relay [aaaaaa] - the name other sessions use.', '', 'Peer sessions (3):', '  Local chat [111111]  ·  interactive  ·  idle  ·  Claude Desktop session', '  Fix the build [222222]  ·  cloud  ·  idle', '  Jon-PC editor [333333]  ·  Remote Control  ·  offline'].join('\n');
  const hub = await startHub(['--host', '127.0.0.1'], dir => {
    const project = join(dir, 'home', '.claude', 'projects', 'demo');
    mkdirSync(project, { recursive: true });
    writeFileSync(join(project, 'relay-session.jsonl'), JSON.stringify({ sessionId: 'relay-session', type: 'assistant', message: { content: [{ type: 'text', text: listing }] } }));
    const fake_path = join(dir, 'fake_claude.mjs');
    writeFileSync(fake_path, [
      "import { appendFileSync } from 'node:fs';",
      "const [first] = process.argv.slice(2);",
      "appendFileSync(process.env.AGENT_HUB_FAKE_LOG, JSON.stringify(process.argv.slice(2)) + '\\n');",
      "if (first === '--bg') console.log('backgrounded · fake01 · hub-relay');",
      "else if (first === 'agents') console.error('A new Claude Code version is available.');",
      "if (first === 'rm') console.log('removed fake01');",
      "if (first === 'agents') console.log(JSON.stringify([{ id: 'fake01', sessionId: 'relay-session', state: 'done' }]));",
    ].join('\n'));
    return { HOME: join(dir, 'home'), USERPROFILE: join(dir, 'home'), CLAUDE_CONFIG_DIR: '', LLM_SETTINGS_PROFILES_ROOT: '', AGENT_HUB_CLAUDE: JSON.stringify([process.execPath, fake_path]), AGENT_HUB_FAKE_LOG: join(dir, 'argv.log') };
  });
  try {
    const reply = await post(`${hub.base}/api/peers/refresh`, {});
    assert.equal(reply.status, 200);
    assert.deepEqual(await reply.json(), { saved: 2 });
    const board = await (await fetch(`${hub.base}/api/board`)).json();
    const cloud = board.sessions.filter(each => each.id.startsWith('peer-')).map(each => [each.id, each.title, each.environment_kind]).sort();
    assert.deepEqual(cloud, [['peer-222222', 'Fix the build', 'anthropic_cloud'], ['peer-333333', 'Jon-PC editor', 'remote_control']]);
    const all_calls = readFileSync(join(hub.dir, 'argv.log'), 'utf8').trim().split('\n').map(line => JSON.parse(line));
    assert.ok(all_calls[0].includes('--remote-control') && all_calls[0].includes('ListAgents'));
    assert.deepEqual(all_calls.slice(-2).map(call => call[0]), ['stop', 'rm']);
    writeFileSync(join(hub.dir, 'home', '.claude', 'projects', 'demo', 'relay-session.jsonl'), JSON.stringify({ sessionId: 'relay-session', type: 'assistant', message: { content: [{ type: 'text', text: 'No rows today.' }] } }));
    const failed = await post(`${hub.base}/api/peers/refresh`, {});
    assert.equal(failed.status, 502);
    const kept = (await (await fetch(`${hub.base}/api/board`)).json()).sessions.filter(each => each.id.startsWith('peer-'));
    assert.equal(kept.length, 2);
  } finally { hub.stop(); }
});

test('should send a message through the relay and show the agent reply from its own transcript', async () => {
  const lineOf = record => JSON.stringify({ sessionId: 'target-1', ...record });
  const hub = await startHub(['--host', '127.0.0.1'], dir => {
    const project = join(dir, 'home', '.claude', 'projects', 'demo');
    mkdirSync(project, { recursive: true });
    writeFileSync(join(project, 'target-1.jsonl'), [
      lineOf({ type: 'custom-title', customTitle: 'Target agent' }),
      lineOf({ type: 'user', timestamp: '2026-12-20T10:00:00.000Z', message: { role: 'user', content: 'Work on the build' } }),
      lineOf({ type: 'user', timestamp: '2026-12-20T10:01:00.000Z', message: { content: 'Another Claude session sent a message' }, origin: { kind: 'peer', name: 'hub-relay', body: 'Please report progress\n\n(Sent from the agent hub. Answer in your own session and do not send a message back.)' } }),
      lineOf({ type: 'assistant', timestamp: '2026-12-20T10:01:30.000Z', message: { content: [{ type: 'text', text: 'Progress: tests pass.' }] } }),
    ].join('\n'));
    const relay_path = join(project, 'relay-session.jsonl');
    writeFileSync(relay_path, JSON.stringify({ sessionId: 'relay-session', type: 'assistant', message: { content: [{ type: 'text', text: 'Sent: Delivered to the session.' }] } }));
    const fake_path = join(dir, 'fake_claude.mjs');
    writeFileSync(fake_path, [
      "import { appendFileSync } from 'node:fs';",
      "const [first] = process.argv.slice(2);",
      "appendFileSync(process.env.AGENT_HUB_FAKE_LOG, JSON.stringify(process.argv.slice(2)) + '\\n');",
      "if (first === '--bg') console.log('backgrounded · fake01 · hub-relay');",
      "if (first === 'rm') console.log('removed fake01');",
      "if (first === 'agents') console.log(JSON.stringify([{ id: 'fake01', sessionId: 'relay-session', state: 'done' }]));",
    ].join('\n'));
    writeFileSync(join(dir, 'peers.json'), JSON.stringify({ sessions: [{ id: 'peer-222222', title: 'Cloud job', environment_kind: 'anthropic_cloud', session_status: 'SESSION_STATUS_IDLE', status_bucket: 'SESSION_STATUS_BUCKET_REVIEW_READY', updated_at: '2026-12-20T10:00:00.000Z' }] }));
    return { HOME: join(dir, 'home'), USERPROFILE: join(dir, 'home'), CLAUDE_CONFIG_DIR: '', LLM_SETTINGS_PROFILES_ROOT: '', AGENT_HUB_CLAUDE: JSON.stringify([process.execPath, fake_path]), AGENT_HUB_FAKE_LOG: join(dir, 'argv.log') };
  });
  const relayPath = join(hub.dir, 'home', '.claude', 'projects', 'demo', 'relay-session.jsonl');
  const calledWith = () => readFileSync(join(hub.dir, 'argv.log'), 'utf8').trim().split('\n').map(line => JSON.parse(line)).filter(call => call[0] === '--bg');
  try {
    const sent = await post(`${hub.base}/api/message`, { id: 'target-1', text: 'Please report progress' });
    assert.equal(sent.status, 200);
    assert.deepEqual(await sent.json(), { delivered: true, result: 'Sent: Delivered to the session.' });
    const [first_call] = calledWith();
    assert.ok(first_call.includes('ListAgents,SendMessage'));
    assert.match(first_call.at(-1), /titled "Target agent"[\s\S]*<message>\nPlease report progress\n\n\(Sent from the agent hub\. Answer in your own session and do not send a message back\.\)\n<\/message>/);

    const talk = await (await fetch(`${hub.base}/api/agent/target-1/messages`)).json();
    assert.deepEqual(talk.messages.map(each => [each.role, each.text]), [['user', 'Work on the build'], ['you', 'Please report progress'], ['assistant', 'Progress: tests pass.']]);

    await post(`${hub.base}/api/message`, { id: 'peer-222222', text: 'Hello cloud' });
    assert.match(calledWith().at(-1).at(-1), /listed as \[222222\]/);
    const cloud = await (await fetch(`${hub.base}/api/agent/peer-222222/messages`)).json();
    assert.deepEqual(cloud, { environment_kind: 'anthropic_cloud', messages: [] });

    writeFileSync(relayPath, JSON.stringify({ sessionId: 'relay-session', type: 'assistant', message: { content: [{ type: 'text', text: 'Not sent: that session refuses messages.' }] } }));
    const refused = await (await post(`${hub.base}/api/message`, { id: 'target-1', text: 'Again' })).json();
    assert.equal(refused.delivered, false);
    writeFileSync(relayPath, JSON.stringify({ sessionId: 'relay-session', type: 'assistant', message: { content: [{ type: 'text', text: 'Error: the session refuses messages.' }] } }));
    assert.equal((await (await post(`${hub.base}/api/message`, { id: 'target-1', text: 'Once more' })).json()).delivered, false);

    writeFileSync(relayPath, JSON.stringify({ sessionId: 'relay-session', type: 'assistant', message: { content: [{ type: 'text', text: 'Sent: Delivered.' }] } }));
    const nudged = await (await post(`${hub.base}/api/nudge`, { id: 'target-1' })).json();
    assert.equal(nudged.delivered, true);
    assert.match(calledWith().at(-1).at(-1), /Nudge from the agent hub: your status on the agent hub is out of date/);
    assert.equal((await post(`${hub.base}/api/nudge`, { id: 'no-such-agent' })).status, 404);
    assert.equal((await post(`${hub.base}/api/nudge`, {})).status, 400);
    assert.match(await (await fetch(`${hub.base}/`)).text(), /key: "nudge"/);

    assert.equal((await post(`${hub.base}/api/message`, { id: 'target-1', text: '  ' })).status, 400);
    assert.equal((await post(`${hub.base}/api/message`, { id: 'no-such-agent', text: 'Hi' })).status, 404);
    assert.equal((await post(`${hub.base}/api/message`, { id: 'target-1', text: 'Hi' }, { origin: 'http://evil.example' })).status, 403);
    const page = await (await fetch(`${hub.base}/agent/target-1`)).text();
    assert.match(page, /id="talk"/);
    assert.match(page, /new EventSource\('\/api\/events'\)/);
  } finally { hub.stop(); }
});

test('should serve a detail page for one agent from its status and refuse an unknown id', async () => {
  const hub = await startHub(['--host', '127.0.0.1']);
  try {
    const state_dir = mkdtempSync(join(tmpdir(), 'agent-state-'));
    const state_path = join(state_dir, 'run.json');
    runCli(['--state', state_path, '--updater', 'test', '--title', 'Build the hub', '--goal', 'Ship it', 'init', 'a|Plan|600'], Date.now(), 'detail-session', join(state_dir, 'runs'));
    const reply = await post(`${hub.base}/api/status/detail-session`, JSON.parse(readFileSync(state_path, 'utf8')));
    assert.equal(reply.status, 200);
    const detail = await fetch(`${hub.base}/agent/detail-session`);
    const detail_text = await detail.text();
    assert.equal(detail.status, 200);
    assert.match(detail_text, /<title>Build the hub<\/title>/);
    assert.match(detail_text, /"estimate_seconds": 600/);
    assert.doesNotMatch(detail_text, /id="talk"/);
    assert.match(detail_text, /new EventSource\('\/api\/events'\)/);
    assert.equal((await fetch(`${hub.base}/agent/not-an-agent`)).status, 404);
    assert.equal((await fetch(`${hub.base}/agent/${encodeURIComponent('../x')}`)).status, 404);
  } finally { hub.stop(); }
});

test('should accept ?token= directly on /agent/<id> and redirect to the clean detail URL', async () => {
  const hub = await startHub(['--host', '0.0.0.0']);
  const state_dir = mkdtempSync(join(tmpdir(), 'agent-state-token-'));
  try {
    const state_path = join(state_dir, 'run.json');
    runCli(['--state', state_path, '--updater', 'test', '--title', 'Deep link', '--goal', 'Work first shot', 'init', 'a|Run|600'], Date.now(), 'pre-enqueue-speedup', join(state_dir, 'runs'));
    assert.equal((await post(`${hub.base}/api/status/pre-enqueue-speedup`, JSON.parse(readFileSync(state_path, 'utf8')), { authorization: `Bearer ${hub.token}` })).status, 200);
    assert.equal((await fetch(`${hub.base}/agent/pre-enqueue-speedup`)).status, 401);
    for (const bad_path of ['/api/board', '/agent/', '/agent/foo/bar', '/agent/foo%2Fbar', '/agent/..%2fx', `/agent/${'a'.repeat(129)}`]) {
      assert.equal((await fetch(`${hub.base}${bad_path}?token=${hub.token}`, { redirect: 'manual' })).status, 401, bad_path);
    }
    assert.equal((await fetch(`${hub.base}/agent/pre-enqueue-speedup?token=wrong-token`, { redirect: 'manual' })).status, 401);
    const redirect = await fetch(`${hub.base}/agent/pre-enqueue-speedup?token=${hub.token}`, { redirect: 'manual' });
    assert.equal(redirect.status, 303);
    assert.equal(redirect.headers.get('location'), '/agent/pre-enqueue-speedup');
    const set_cookie = redirect.headers.get('set-cookie') ?? '';
    assert.match(set_cookie, /^agent_hub_token=/);
    assert.match(set_cookie, /;\s*HttpOnly\b/i);
    assert.match(set_cookie, /;\s*SameSite=Strict\b/i);
    assert.match(set_cookie, /;\s*Path=\/(?:;|$)/i);
    const cookie = set_cookie.split(';')[0];
    const detail = await fetch(`${hub.base}/agent/pre-enqueue-speedup`, { headers: { cookie } });
    assert.equal(detail.status, 200);
    assert.match(await detail.text(), /<title>Deep link<\/title>/);
  } finally {
    hub.stop();
    rmSync(state_dir, { recursive: true, force: true });
  }
});
