#!/usr/bin/env node
import { createServer } from 'node:http';
import { readFileSync, writeFileSync, readdirSync, mkdirSync, watch, existsSync, renameSync, realpathSync, statSync, openSync, readSync, closeSync } from 'node:fs';
import { join, dirname, sep } from 'node:path';
import { homedir, networkInterfaces, hostname } from 'node:os';
import { fileURLToPath } from 'node:url';
import { timingSafeEqual, randomBytes } from 'node:crypto';
import { loadStatusCore, STATUS_CORE_PATH } from '../agent-status-page/status_core.mjs';
import { OPEN_RUNS_DIRECTORY, readEmbeddedState } from '../agent-status-page/status_update.mjs';
import { buildPage } from '../agent-status-page/build_page.mjs';
import { NUDGE_TEXT, RELAY_NAME, listPeers, peerSessions, sendMessage } from './peer_relay.mjs';
import { conversation } from './session_messages.mjs';
import { messagePanel } from './detail_messages.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const HUB_CORE_PATH = join(HERE, 'hub_core.js');
const LOCAL_SESSIONS_PATH = join(HERE, 'local_sessions.js');
const TRANSCRIPT_TAIL_BYTES = 262_144;
const TRANSCRIPT_MAX_AGE_MS = 3 * 86_400_000;
const TRANSCRIPT_SCAN_MS = 3000;
const PAGE_PATH = join(HERE, 'hub.html');
const STATUS_PAGE_PATH = join(HERE, '..', 'agent-status-page', 'page.html');
const LOOPBACK_HOSTS = ['127.0.0.1', 'localhost', '::1'];
const TOKEN_COOKIE = 'agent_hub_token';
const MAX_BODY_BYTES = 2_000_000;
const MAX_MESSAGE_CHARS = 4000;
const AGENT_ID_PATTERN = /^[A-Za-z0-9_.-]{1,128}$/;
const scriptSafe = value => JSON.stringify(value).replace(/</g, '\\u003c');
const DETAIL_LIVE_SCRIPT = (id, board) => `<script>(() => { const id = ${scriptSafe(id)}; const signature = each => JSON.stringify([each.statuses?.[id] ?? null, each.sessions?.find(session => session.id === id) ?? null]); let last = signature(${scriptSafe({ statuses: { [id]: board.statuses[id] ?? null }, sessions: board.sessions.filter(session => session.id === id) })}); const source = new EventSource('/api/events'); source.onmessage = event => { if (!window.agentHubSending && signature(JSON.parse(event.data)) !== last) location.reload(); }; })();</script>`;
const OPEN_RUNS_DIRECTORIES = [...new Set([OPEN_RUNS_DIRECTORY, process.env.CLAUDE_CONFIG_DIR && join(process.env.CLAUDE_CONFIG_DIR, 'state', 'agent-status-runs')].filter(Boolean))];
const STATUS_ID_PATTERN = /^[A-Za-z0-9_.-]{1,128}$/;

function parseArgs(all_args) {
  const options = { port: 7878, host: '0.0.0.0', dir: join(homedir(), '.agent-hub'), token: process.env.AGENT_HUB_TOKEN ?? null, claude_dirs: [], relay_dir: null };
  for (let index = 0; index < all_args.length; index += 2) {
    const [flag, value] = [all_args[index], all_args[index + 1]];
    if (value === undefined || value.startsWith('--')) throw new Error(`${flag} needs a value.`);
    if (flag === '--port') {
      options.port = Number(value);
      if (!Number.isInteger(options.port) || options.port < 0 || options.port > 65535) throw new Error('--port needs a whole number from 0 to 65535.');
    }
    else if (flag === '--host') options.host = value;
    else if (flag === '--dir') options.dir = value;
    else if (flag === '--claude-dir') options.claude_dirs.push(value);
    else if (flag === '--relay-dir') options.relay_dir = value;
    else if (flag === '--token') {
      if (!/^[A-Za-z0-9._~-]+$/.test(value)) throw new Error('--token needs letters, digits, dots, dashes, underscores or tildes.');
      options.token = value;
    }
    else throw new Error(`Unknown option ${flag}. Options: --port, --host, --dir, --token, --claude-dir, --relay-dir.`);
  }
  return options;
}

const options = parseArgs(process.argv.slice(2));
const profiles_root = process.env.LLM_SETTINGS_PROFILES_ROOT || join(homedir(), '.claude-profiles');

function claudeDirs() {
  if (options.claude_dirs.length) return options.claude_dirs;
  let all_profiles = [];
  try { all_profiles = readdirSync(profiles_root).map(each => join(profiles_root, each)); } catch {}
  const all_dirs = [join(homedir(), '.claude'), process.env.CLAUDE_CONFIG_DIR, ...all_profiles].filter(Boolean);
  const all_targets = new Map();
  for (const each of all_dirs) {
    if (!existsSync(join(each, 'projects'))) continue;
    let target = each;
    try { target = realpathSync(each); } catch {}
    if (process.platform === 'win32') target = target.toLowerCase();
    if (!all_targets.has(target)) all_targets.set(target, each);
  }
  return [...all_targets.values()];
}

if (options.token !== null && !/^[A-Za-z0-9._~-]+$/.test(options.token)) throw new Error('The hub token needs letters, digits, dots, dashes, underscores or tildes.');
const status_dir = join(options.dir, 'status');
const sessions_path = join(options.dir, 'sessions.json');
const peers_path = join(options.dir, 'peers.json');
const relay_dir = options.relay_dir ?? join(options.dir, 'relay');
mkdirSync(status_dir, { recursive: true });
mkdirSync(relay_dir, { recursive: true });
if (!options.token && !LOOPBACK_HOSTS.includes(options.host)) {
  const token_path = join(options.dir, 'token');
  const saved_token = existsSync(token_path) ? readFileSync(token_path, 'utf8').trim() : '';
  options.token = /^[0-9a-f]{24}$/.test(saved_token) ? saved_token : randomBytes(12).toString('hex');
  writeFileSync(token_path, options.token, { mode: 0o600 });
}
const status_core = loadStatusCore();

const readJson = path => { try { return JSON.parse(readFileSync(path, 'utf8')); } catch { return null; } };
const writeAtomic = (path, value) => { writeFileSync(`${path}.tmp`, JSON.stringify(value, null, 2)); renameSync(`${path}.tmp`, path); };

const local_sessions = new Function(`${readFileSync(LOCAL_SESSIONS_PATH, 'utf8')}\nreturn AgentHubLocalSessions;`)();
const transcript_cache = new Map();
let last_scan_iso = null;

function readEnds(path, size) {
  const handle = openSync(path, 'r');
  const readAt = (position, length) => { const buffer = Buffer.alloc(length); readSync(handle, buffer, 0, length, position); return buffer.toString('utf8'); };
  try {
    if (size <= TRANSCRIPT_TAIL_BYTES * 2) return readAt(0, size);
    const head = readAt(0, TRANSCRIPT_TAIL_BYTES);
    const tail = readAt(size - TRANSCRIPT_TAIL_BYTES, TRANSCRIPT_TAIL_BYTES);
    return `${head.slice(0, head.lastIndexOf('\n'))}\n${tail.slice(tail.indexOf('\n') + 1)}`;
  } finally { closeSync(handle); }
}

function transcriptFiles() {
  const all_files = [];
  for (const claude_dir of claudeDirs()) {
    const projects_dir = join(claude_dir, 'projects');
    let all_projects = [];
    try { all_projects = readdirSync(projects_dir, { withFileTypes: true }).filter(each => each.isDirectory()); } catch { continue; }
    for (const project of all_projects) {
      let all_names = [];
      try { all_names = readdirSync(join(projects_dir, project.name)); } catch { continue; }
      for (const name of all_names) if (name.endsWith('.jsonl')) all_files.push(join(projects_dir, project.name, name));
    }
  }
  return all_files;
}

function scanTranscripts() {
  const now_ms = Date.now();
  const all_seen = new Set();
  let is_changed = false;
  for (const path of transcriptFiles()) {
    let info;
    try { info = statSync(path); } catch { continue; }
    if (now_ms - info.mtimeMs > TRANSCRIPT_MAX_AGE_MS) continue;
    all_seen.add(path);
    const cached = transcript_cache.get(path);
    if (cached && cached.mtime_ms === info.mtimeMs && cached.size === info.size) continue;
    let records = [];
    try { records = local_sessions.parseLines(readEnds(path, info.size)); } catch { continue; }
    transcript_cache.set(path, { mtime_ms: info.mtimeMs, size: info.size, records });
    is_changed = true;
  }
  for (const path of transcript_cache.keys()) if (!all_seen.has(path)) { transcript_cache.delete(path); is_changed = true; }
  last_scan_iso = new Date(now_ms).toISOString();
  return is_changed;
}

function waitingPrompts() {
  const waiting_dir = join(options.dir, 'waiting');
  const by_id = new Map();
  let all_names = [];
  try { all_names = readdirSync(waiting_dir); } catch { return by_id; }
  for (const name of all_names) if (name.endsWith('.json')) by_id.set(name.slice(0, -5), readJson(join(waiting_dir, name)));
  return by_id;
}

function localSessions() {
  const now_ms = Date.now();
  const by_id = new Map();
  const waiting = waitingPrompts();
  for (const { mtime_ms, records } of transcript_cache.values()) {
    const id = [...records].reverse().find(record => typeof record?.sessionId === 'string')?.sessionId;
    const session = local_sessions.fromTranscript(records, mtime_ms, now_ms, hostname(), waiting.get(id) ?? null);
    if (session && session.title !== RELAY_NAME && (!by_id.has(session.id) || by_id.get(session.id).updated_at < session.updated_at)) by_id.set(session.id, session);
  }
  return [...by_id.values()];
}

function openRunStatuses() {
  const by_id = {};
  for (const directory of OPEN_RUNS_DIRECTORIES) {
    let all_names = [];
    try { all_names = readdirSync(directory); } catch { continue; }
    for (const name of all_names) {
      const run = name.endsWith('.json') ? readJson(join(directory, name)) : null;
      if (typeof run?.path !== 'string') continue;
      try {
        const text = readFileSync(run.path, 'utf8');
        const state = run.kind === 'html' ? readEmbeddedState(text) : JSON.parse(text);
        if (state?.schema === 'agent-status/1') by_id[name.slice(0, -5)] = state;
      } catch {}
    }
  }
  return by_id;
}

function snapshot() {
  const sessions_record = readJson(sessions_path);
  const all_posted = Array.isArray(sessions_record?.sessions) ? sessions_record.sessions : [];
  const all_local = localSessions();
  const local_ids = new Set(all_local.map(each => each.id));
  const all_peers = readJson(peers_path)?.sessions ?? [];
  const all_sessions = [...all_local, ...[...all_posted, ...all_peers].filter(each => !local_ids.has(each?.id))];
  const statuses = openRunStatuses();
  for (const name of readdirSync(status_dir)) {
    if (!name.endsWith('.json')) continue;
    const state = readJson(join(status_dir, name));
    statuses[name.slice(0, -5)] = state ?? 'unreadable';
  }
  return { sessions: all_sessions, sessions_fetched_at: last_scan_iso ?? sessions_record?.fetched_at ?? null, statuses, server_now: new Date().toISOString() };
}

function page() {
  const status_style = readFileSync(STATUS_PAGE_PATH, 'utf8').match(/<style>([\s\S]*?)<\/style>/)[1];
  return readFileSync(PAGE_PATH, 'utf8')
    .replace('<style id="agent-status-style"></style>', () => `<style id="agent-status-style">${status_style}</style>`)
    .replace('<script id="agent-status-core"></script>', () => `<script id="agent-status-core">${readFileSync(STATUS_CORE_PATH, 'utf8')}</script>`)
    .replace('<script id="agent-hub-core"></script>', () => `<script id="agent-hub-core">${readFileSync(HUB_CORE_PATH, 'utf8')}</script>`);
}

const matchesToken = text => {
  const offered = Buffer.from(text ?? '');
  const expected = Buffer.from(options.token);
  return offered.length === expected.length && timingSafeEqual(offered, expected);
};
const cookieToken = request => (request.headers.cookie ?? '').split(/;\s*/).find(each => each.startsWith(`${TOKEN_COOKIE}=`))?.slice(TOKEN_COOKIE.length + 1);

const hostName = request => (request.headers.host ?? '').replace(/:\d+$/, '').replace(/^\[|\]$/g, '');

function isAllowed(request) {
  if (!options.token) return LOOPBACK_HOSTS.includes(hostName(request));
  return matchesToken(cookieToken(request)) || matchesToken((request.headers.authorization ?? '').replace(/^Bearer /, ''));
}

function isSameOrigin(request) {
  const origin = request.headers.origin;
  return !origin || origin === `http://${request.headers.host}`;
}

function readBody(request) {
  return new Promise((resolve, reject) => {
    const all_chunks = [];
    let size = 0;
    request.on('data', chunk => {
      size += chunk.length;
      if (size > MAX_BODY_BYTES) { reject(new Error('Body is over 2 MB.')); request.destroy(); return; }
      all_chunks.push(chunk);
    });
    request.on('end', () => { try { resolve(JSON.parse(Buffer.concat(all_chunks).toString('utf8'))); } catch { reject(new Error('Body is not JSON.')); } });
  });
}

const all_listeners = new Set();
let pending_broadcast = null;
function broadcast() {
  clearTimeout(pending_broadcast);
  pending_broadcast = setTimeout(() => {
    try {
      const message = `data: ${JSON.stringify(snapshot())}\n\n`;
      for (const response of all_listeners) response.write(message);
    } catch (error) {
      console.error(`Agent hub could not send an update: ${error.message}`);
    }
  }, 150);
}
try {
  watch(options.dir, { recursive: true }, broadcast);
} catch {
  setInterval(broadcast, 2000);
}
scanTranscripts();
let scans_since_broadcast = 0;
setInterval(() => {
  scans_since_broadcast += 1;
  if (scanTranscripts() || scans_since_broadcast >= 20) { scans_since_broadcast = 0; broadcast(); }
}, TRANSCRIPT_SCAN_MS).unref();

const send = (response, code, body, type = 'application/json') => {
  response.writeHead(code, { 'content-type': type, 'cache-control': 'no-store' });
  response.end(typeof body === 'string' ? body : JSON.stringify(body));
};

const SESSION_TASK_STATES = { SESSION_STATUS_BUCKET_BLOCKED: 'blocked', SESSION_STATUS_BUCKET_FAILED: 'blocked', SESSION_STATUS_BUCKET_WORKING: 'active', SESSION_STATUS_BUCKET_COMPLETED: 'done' };

function detailState(id, board) {
  if (board.statuses[id] && typeof board.statuses[id] === 'object') return board.statuses[id];
  const session = board.sessions.find(each => each.id === id);
  if (!session) return null;
  const is_waiting = session.session_status !== 'SESSION_STATUS_RUNNING' && Boolean(session.post_turn_summary?.needs_action);
  const task_state = session.session_status === 'SESSION_STATUS_ARCHIVED' ? 'done' : is_waiting ? 'blocked' : SESSION_TASK_STATES[session.status_bucket] ?? 'pending';
  const activity = session.post_turn_summary?.needs_action || session.task_summary || session.post_turn_summary?.recent_action || 'No status page from this agent yet.';
  return {
    schema: 'agent-status/1', title: session.title || id, goal: session.title || id, activity: activity.slice(0, 300),
    updated_at: session.updated_at ?? new Date().toISOString(), updater: 'agent hub, from the transcript', heartbeat_seconds: 900,
    tasks: [{ id: 'session', title: session.title || id, state: task_state, ...(task_state === 'blocked' ? { note: activity.slice(0, 300) } : {}) }],
  };
}

let is_relay_running = false;
const findTranscript = sessionId => transcriptFiles().find(path => path.endsWith(`${sep}${sessionId}.jsonl`));
const relayOptions = () => ({ cwd: relay_dir, findTranscript });

async function guardedRelay(response, task) {
  if (is_relay_running) return send(response, 409, { error: 'The relay is busy with another request. Try again in a minute.' });
  is_relay_running = true;
  try {
    return send(response, 200, await task());
  } catch (error) {
    return send(response, 502, { error: error.message });
  } finally {
    is_relay_running = false;
  }
}

function sendToAgent(response, id, text) {
  const session = snapshot().sessions.find(each => each.id === id);
  if (!session) return send(response, 404, { error: 'No agent has that id.' });
  return guardedRelay(response, () => sendMessage(session, text, relayOptions()));
}

const isTokenPagePath = pathname => pathname === '/' || (pathname.startsWith('/agent/') && AGENT_ID_PATTERN.test(pathname.slice('/agent/'.length)));

const server = createServer(async (request, response) => {
  const url = new URL(request.url, 'http://hub');
  if (options.token && request.method === 'GET' && isTokenPagePath(url.pathname) && url.searchParams.has('token')) {
    if (!matchesToken(url.searchParams.get('token'))) return send(response, 401, { error: 'That token is wrong.' });
    response.writeHead(303, { location: url.pathname, 'set-cookie': `${TOKEN_COOKIE}=${options.token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=31536000` });
    return response.end();
  }
  if (!isAllowed(request)) return send(response, 401, { error: 'Open the address with ?token= once, or send an Authorization: Bearer header.' });
  if (request.method === 'POST' && (!isSameOrigin(request) || !(request.headers['content-type'] ?? '').startsWith('application/json'))) {
    return send(response, 403, { error: 'Posts need Content-Type: application/json and no Origin from another site.' });
  }
  try {
    if (request.method === 'GET' && url.pathname === '/') return send(response, 200, page(), 'text/html; charset=utf-8');
    if (request.method === 'GET' && url.pathname.startsWith('/agent/')) {
      const id = decodeURIComponent(url.pathname.slice('/agent/'.length));
      const board = snapshot();
      const state = AGENT_ID_PATTERN.test(id) ? detailState(id, board) : null;
      if (!state) return send(response, 404, { error: 'No agent has that id.' });
      const detail = buildPage({ title: state.title, state }).replace('</body>', () => `${board.sessions.some(each => each.id === id) ? messagePanel(id) : ''}${DETAIL_LIVE_SCRIPT(id, board)}</body>`);
      return send(response, 200, detail, 'text/html; charset=utf-8');
    }
    if (request.method === 'GET' && url.pathname === '/api/board') return send(response, 200, snapshot());
    if (request.method === 'GET' && url.pathname === '/api/events') {
      response.writeHead(200, { 'content-type': 'text/event-stream', 'cache-control': 'no-store', connection: 'keep-alive' });
      response.write(`data: ${JSON.stringify(snapshot())}\n\n`);
      all_listeners.add(response);
      const keep_alive = setInterval(() => response.write(': ping\n\n'), 25_000);
      request.on('close', () => { clearInterval(keep_alive); all_listeners.delete(response); });
      return;
    }
    if (request.method === 'POST' && url.pathname === '/api/sessions') {
      const body = await readBody(request);
      const all_sessions = body?.ccr?.data ?? body?.data ?? body?.sessions ?? body;
      if (!Array.isArray(all_sessions)) return send(response, 400, { error: 'Send the list_sessions result, or { "sessions": [...] }.' });
      writeAtomic(sessions_path, { fetched_at: new Date().toISOString(), sessions: all_sessions });
      return send(response, 200, { saved: all_sessions.length });
    }
    if (request.method === 'POST' && url.pathname === '/api/peers/refresh') {
      return guardedRelay(response, async () => {
        const all_found = peerSessions(await listPeers(relayOptions()), new Date().toISOString());
        writeAtomic(peers_path, { fetched_at: new Date().toISOString(), sessions: all_found });
        return { saved: all_found.length };
      });
    }
    if (request.method === 'POST' && url.pathname === '/api/message') {
      const body = await readBody(request);
      const text = typeof body?.text === 'string' ? body.text.trim() : '';
      if (!AGENT_ID_PATTERN.test(body?.id ?? '') || !text || text.length > MAX_MESSAGE_CHARS) return send(response, 400, { error: `Send { "id": an agent id, "text": 1 to ${MAX_MESSAGE_CHARS} characters }.` });
      return sendToAgent(response, body.id, text);
    }
    if (request.method === 'POST' && url.pathname === '/api/nudge') {
      const body = await readBody(request);
      if (!AGENT_ID_PATTERN.test(body?.id ?? '')) return send(response, 400, { error: 'Send { "id": an agent id }.' });
      return sendToAgent(response, body.id, NUDGE_TEXT);
    }
    const messages_match = url.pathname.match(/^\/api\/agent\/([^/]+)\/messages$/);
    if (messages_match && request.method === 'GET') {
      const id = decodeURIComponent(messages_match[1]);
      const session = AGENT_ID_PATTERN.test(id) ? snapshot().sessions.find(each => each.id === id) : null;
      if (!session) return send(response, 404, { error: 'No agent has that id.' });
      const transcript_path = id.startsWith('peer-') ? null : findTranscript(id);
      return send(response, 200, { environment_kind: session.environment_kind ?? null, messages: transcript_path ? conversation(transcript_path, RELAY_NAME) : [] });
    }
    const status_match = url.pathname.match(/^\/api\/status\/([^/]+)$/);
    if (status_match && request.method === 'POST') {
      const id = decodeURIComponent(status_match[1]);
      if (!STATUS_ID_PATTERN.test(id)) return send(response, 400, { error: 'The id must be 1 to 128 letters, digits, dots, dashes or underscores.' });
      const state = await readBody(request);
      const all_problems = status_core.validate(state, Date.now());
      if (all_problems.length) return send(response, 422, { error: 'The status failed its checks.', problems: all_problems });
      writeAtomic(join(status_dir, `${id}.json`), state);
      return send(response, 200, { saved: id });
    }
    return send(response, 404, { error: 'Not found.' });
  } catch (error) {
    return send(response, 400, { error: error.message });
  }
});

server.listen(options.port, options.host, () => {
  const all_addresses = LOOPBACK_HOSTS.includes(options.host) ? [options.host] : Object.values(networkInterfaces()).flat().filter(each => each && each.family === 'IPv4').map(each => each.address);
  const suffix = options.token ? `/?token=${options.token}` : '/';
  console.log(`Agent hub reads ${options.dir}`);
  for (const address of all_addresses) console.log(`  http://${address}:${server.address().port}${suffix}`);
  console.log(`Reading Claude sessions from ${claudeDirs().map(each => join(each, 'projects')).join(', ') || 'no folder yet'}`);
});
