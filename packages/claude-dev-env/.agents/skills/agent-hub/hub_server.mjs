#!/usr/bin/env node
import { createServer } from 'node:http';
import { readFileSync, writeFileSync, readdirSync, mkdirSync, watch, existsSync, renameSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { homedir, networkInterfaces } from 'node:os';
import { fileURLToPath } from 'node:url';
import { timingSafeEqual, randomBytes } from 'node:crypto';
import { loadStatusCore, STATUS_CORE_PATH } from '../agent-status-page/status_core.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const HUB_CORE_PATH = join(HERE, 'hub_core.js');
const PAGE_PATH = join(HERE, 'hub.html');
const STATUS_PAGE_PATH = join(HERE, '..', 'agent-status-page', 'page.html');
const LOOPBACK_HOSTS = ['127.0.0.1', 'localhost', '::1'];
const TOKEN_COOKIE = 'agent_hub_token';
const MAX_BODY_BYTES = 2_000_000;
const STATUS_ID_PATTERN = /^[A-Za-z0-9_.-]{1,128}$/;

function parseArgs(all_args) {
  const options = { port: 7878, host: '0.0.0.0', dir: join(homedir(), '.agent-hub'), token: process.env.AGENT_HUB_TOKEN ?? null };
  for (let index = 0; index < all_args.length; index += 2) {
    const [flag, value] = [all_args[index], all_args[index + 1]];
    if (flag === '--port') options.port = Number(value);
    else if (flag === '--host') options.host = value;
    else if (flag === '--dir') options.dir = value;
    else if (flag === '--token') {
      if (!value) throw new Error('--token needs a value that is not empty.');
      options.token = value;
    }
    else throw new Error(`Unknown option ${flag}. Options: --port, --host, --dir, --token.`);
  }
  return options;
}

const options = parseArgs(process.argv.slice(2));
if (options.token === '') throw new Error('AGENT_HUB_TOKEN is set but empty.');
if (!options.token && !LOOPBACK_HOSTS.includes(options.host)) options.token = randomBytes(12).toString('hex');
const status_dir = join(options.dir, 'status');
const sessions_path = join(options.dir, 'sessions.json');
mkdirSync(status_dir, { recursive: true });
const status_core = loadStatusCore();

const readJson = path => { try { return JSON.parse(readFileSync(path, 'utf8')); } catch { return null; } };
const writeAtomic = (path, value) => { writeFileSync(`${path}.tmp`, JSON.stringify(value, null, 2)); renameSync(`${path}.tmp`, path); };

function snapshot() {
  const sessions_record = readJson(sessions_path);
  const all_sessions = Array.isArray(sessions_record?.sessions) ? sessions_record.sessions : [];
  const statuses = {};
  for (const name of readdirSync(status_dir)) {
    if (!name.endsWith('.json')) continue;
    const state = readJson(join(status_dir, name));
    statuses[name.slice(0, -5)] = state ?? 'unreadable';
  }
  return { sessions: all_sessions, sessions_fetched_at: sessions_record?.fetched_at ?? null, statuses, server_now: new Date().toISOString() };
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
    const message = `data: ${JSON.stringify(snapshot())}\n\n`;
    for (const response of all_listeners) response.write(message);
  }, 150);
}
try {
  watch(options.dir, { recursive: true }, broadcast);
} catch {
  setInterval(broadcast, 2000);
}

const send = (response, code, body, type = 'application/json') => {
  response.writeHead(code, { 'content-type': type, 'cache-control': 'no-store' });
  response.end(typeof body === 'string' ? body : JSON.stringify(body));
};

const server = createServer(async (request, response) => {
  const url = new URL(request.url, 'http://hub');
  if (options.token && request.method === 'GET' && url.pathname === '/' && url.searchParams.has('token')) {
    if (!matchesToken(url.searchParams.get('token'))) return send(response, 401, { error: 'That token is wrong.' });
    response.writeHead(303, { location: '/', 'set-cookie': `${TOKEN_COOKIE}=${options.token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=31536000` });
    return response.end();
  }
  if (!isAllowed(request)) return send(response, 401, { error: 'Open the address with ?token= once, or send an Authorization: Bearer header.' });
  if (request.method === 'POST' && (!isSameOrigin(request) || !(request.headers['content-type'] ?? '').startsWith('application/json'))) {
    return send(response, 403, { error: 'Posts need Content-Type: application/json and no Origin from another site.' });
  }
  try {
    if (request.method === 'GET' && url.pathname === '/') return send(response, 200, page(), 'text/html; charset=utf-8');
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
  console.log(existsSync(sessions_path) ? "Session list loaded." : "No session list: rows come from the status records agents push.");
});
