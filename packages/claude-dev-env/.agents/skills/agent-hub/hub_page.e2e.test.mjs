import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdirSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

import { chromium } from 'playwright';

const readSkillFile = path => readFileSync(new URL(path, import.meta.url), 'utf8');
const session = (id, title, bucket, more = {}) => ({ id, title, session_status: 'SESSION_STATUS_IDLE', status_bucket: `SESSION_STATUS_BUCKET_${bucket}`, updated_at: new Date().toISOString(), environment_kind: 'anthropic_cloud', tags: [], ...more });

async function openPage(context) {
  const browser = await chromium.launch({ channel: process.env.AGENT_STATUS_BROWSER_CHANNEL ?? 'chrome' }).catch(error => {
    if (process.env.CI) throw error;
    return null;
  });
  if (!browser) return context.skip('no Chrome on this machine; CI runs this test with Chrome');
  context.after(() => browser.close());
  return browser.newPage();
}

async function openHub(context, board) {
  const page = await openPage(context);
  if (!page) return page;
  await page.addInitScript(snapshot => {
    window.EventSource = class { constructor() { setTimeout(() => this.onmessage({ data: JSON.stringify(snapshot) }), 0); } };
  }, board);
  const hub_html = readSkillFile('./hub.html')
    .replace('<script id="agent-status-core"></script>', () => `<script>${readSkillFile('../agent-status-page/status_core.js')}</script>`)
    .replace('<script id="agent-hub-core"></script>', () => `<script>${readSkillFile('./hub_core.js')}</script>`);
  await page.route(/fonts\.(googleapis|gstatic)\.com/, route => route.abort());
  await page.route('https://hub.test/', route => route.fulfill({ contentType: 'text/html', body: hub_html }));
  await page.goto('https://hub.test/');
  return page;
}

test('should say what a waiting agent needs and what is wrong with a bad status in every sort', async context => {
  const page = await openHub(context, {
    sessions: [session('session_waiting', 'Launch checklist', 'BLOCKED', { task_summary: 'Drafting the launch list', post_turn_summary: { needs_action: 'Pick the launch week.' } }), session('session_broken', 'Nightly build', 'WORKING'), session('session_done', 'Label cleanup', 'COMPLETED', { task_summary: 'Renamed every label', environment_kind: 'bridge' })],
    statuses: { session_broken: { schema: 'agent-status/1', title: 'Nightly build' } },
    sessions_fetched_at: new Date().toISOString(),
  });
  if (!page) return;
  await page.waitForSelector('#list h3');
  assert.equal(await page.innerText('#scope'), '2 open agents on 1 machine');
  for (const sort of await page.$$eval('#sorts option', all_options => all_options.map(option => option.value))) {
    await page.selectOption('#sorts', sort);
    const list_text = await page.textContent('#list');
    assert.match(list_text, /Pick the launch week\./, sort);
    assert.match(list_text, /Drafting the launch list/, sort);
    assert.match(list_text, /Renamed every label/, sort);
    assert.match(list_text, /Its status failed the checks: \S/, sort);
    for (const label of ['Needs you', 'Stuck', 'Done']) assert.ok(list_text.includes(label), `${label} in ${sort}`);
  }
});

test('should tell an agent how to post its status', async context => {
  const page = await openHub(context, { sessions: [], statuses: {}, sessions_fetched_at: null });
  if (!page) return;
  await page.click('#agent-hub-instructions summary');
  const steps_text = await page.innerText('#agent-hub-instructions ol');
  for (const wanted of ['POST /api/status/<your session id>', 'Authorization: Bearer <token>', '--hub-id']) assert.ok(steps_text.includes(wanted), wanted);
});

test('should show the time left, the last update and the last finish in every sort', async context => {
  const ago = seconds => new Date(Date.now() - seconds * 1000).toISOString();
  const page = await openHub(context, {
    sessions: [session('session_timed', 'Faster search', 'WORKING')],
    statuses: { session_timed: { schema: 'agent-status/1', title: 'Faster search', goal: 'Goal', activity: 'Doing', updater: 'agent', updated_at: ago(30), heartbeat_seconds: 300, tasks: [{ id: 'a', title: 'A', state: 'active', started_at: ago(60), checked_at: ago(30), estimate_seconds: 1200 }] } },
    sessions_fetched_at: new Date().toISOString(),
  });
  if (!page) return;
  await page.waitForSelector('#list h3');
  for (const sort of await page.$$eval('#sorts option', all_options => all_options.map(option => option.value))) {
    await page.selectOption('#sorts', sort);
    assert.match(await page.textContent('#list'), /left\. Updated \S/, sort);
  }
  assert.match(await page.textContent('#next'), /All agents with an estimate finish around \d/);
});

test('should show a status posted to the running hub without a reload', async context => {
  const page = await openPage(context);
  if (!page) return;
  const directory = mkdtempSync(join(tmpdir(), 'agent-hub-page-'));
  mkdirSync(join(directory, 'claude', 'projects'), { recursive: true });
  const server = spawn(process.execPath, [fileURLToPath(new URL('./hub_server.mjs', import.meta.url)), '--dir', directory, '--claude-dir', join(directory, 'claude'), '--port', '0', '--host', '127.0.0.1'], { env: { ...process.env, HOME: directory, USERPROFILE: directory, AGENT_HUB_TOKEN: undefined, CLAUDE_CONFIG_DIR: undefined, LLM_SETTINGS_PROFILES_ROOT: undefined } });
  context.after(() => { server.kill(); rmSync(directory, { recursive: true, force: true }); });
  const address = await new Promise((resolve, reject) => {
    server.stdout.on('data', chunk => { const found = String(chunk).match(/http:\/\/127\.0\.0\.1:\d+/); if (found) resolve(found[0]); });
    server.on('exit', code => reject(new Error(`the hub stopped with ${code}`)));
  });
  await page.route(/fonts\.(googleapis|gstatic)\.com/, route => route.abort());
  await page.goto(address);
  await page.waitForSelector('#list .empty');
  const now = new Date().toISOString();
  const status = { schema: 'agent-status/1', title: 'Faster search', goal: 'Goal', activity: 'Timing each query', updater: 'agent', updated_at: now, heartbeat_seconds: 300, tasks: [{ id: 'a', title: 'A', state: 'active', started_at: now, checked_at: now, estimate_seconds: 1200 }] };
  const answer = await fetch(`${address}/api/status/session_served1`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(status) });
  assert.equal(answer.ok, true, await answer.text());
  await page.waitForSelector('#list h3');
  assert.match(await page.innerText('#list'), /Faster search[\s\S]*Timing each query/);
});
