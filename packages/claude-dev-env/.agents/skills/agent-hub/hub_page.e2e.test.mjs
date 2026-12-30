import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

import { chromium } from 'playwright';

const session = (id, title, bucket, more = {}) => ({ id, title, session_status: 'SESSION_STATUS_IDLE', status_bucket: `SESSION_STATUS_BUCKET_${bucket}`, updated_at: new Date().toISOString(), environment_kind: 'anthropic_cloud', tags: [], ...more });

const ago = seconds => new Date(Date.now() - seconds * 1000).toISOString();
const CLOCK_PATTERN = '(?:[A-Za-z]+, [A-Za-z]+ \\d{1,2},? (?:at )?)?\\d{1,2}:\\d{2}(?:\\s?[AP]M)?';
const timedStatus = title => ({ schema: 'agent-status/1', title, goal: 'Goal', activity: 'Doing', updater: 'agent', updated_at: ago(30), heartbeat_seconds: 300, tasks: [{ id: 'a', title: 'A', state: 'active', started_at: ago(60), checked_at: ago(30), estimate_seconds: 1200 }] });

async function openHub(context, { sessions = [], statuses = {}, more_environment = {} } = {}) {
  const browser = await chromium.launch({ channel: process.env.AGENT_STATUS_BROWSER_CHANNEL ?? 'chrome' }).catch(error => {
    if (process.env.CI) throw error;
    return null;
  });
  if (!browser) return context.skip('no Chrome on this machine; CI runs this test with Chrome');
  context.after(() => browser.close());
  const directory = mkdtempSync(join(tmpdir(), 'agent-hub-page-'));
  for (const folder of ['status', 'claude/projects']) mkdirSync(join(directory, folder), { recursive: true });
  for (const [id, status] of Object.entries(statuses)) writeFileSync(join(directory, 'status', `${id}.json`), JSON.stringify(status));
  const environment = { ...process.env, HOME: directory, USERPROFILE: directory, AGENT_HUB_TOKEN: undefined, CLAUDE_CONFIG_DIR: undefined, LLM_SETTINGS_PROFILES_ROOT: undefined, ...more_environment };
  const server = spawn(process.execPath, [fileURLToPath(new URL('./hub_server.mjs', import.meta.url)), '--dir', directory, '--claude-dir', join(directory, 'claude'), '--port', '0', '--host', '127.0.0.1'], { env: environment });
  context.after(() => { server.kill(); rmSync(directory, { recursive: true, force: true }); });
  const address = await new Promise((resolve, reject) => {
    server.stdout.on('data', chunk => { const found = String(chunk).match(/http:\/\/127\.0\.0\.1:\d+/); if (found) resolve(found[0]); });
    server.on('exit', code => reject(new Error(`the hub stopped with ${code}`)));
  });
  await post(`${address}/api/sessions`, { sessions });
  const page = await browser.newPage({ locale: 'en-US' });
  await page.route(/fonts\.(googleapis|gstatic)\.com/, route => route.abort());
  await page.goto(address);
  return page;
}

async function post(address, body) {
  const answer = await fetch(address, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
  assert.equal(answer.ok, true, await answer.clone().text());
}

test('should say what a waiting agent needs and what is wrong with a bad status in every sort', async context => {
  const page = await openHub(context, {
    sessions: [session('session_waiting', 'Launch checklist', 'BLOCKED', { task_summary: 'Drafting the launch list', post_turn_summary: { needs_action: 'Pick the launch week.' } }), session('session_broken', 'Nightly build', 'WORKING'), session('session_paused', 'Price check', 'BLOCKED'), session('session_done', 'Label cleanup', 'COMPLETED', { task_summary: 'Renamed every label', environment_kind: 'bridge' })],
    statuses: { session_waiting: { schema: 'agent-status/1', title: 'Launch checklist' }, session_broken: { schema: 'agent-status/1', title: 'Nightly build' }, session_paused: timedStatus('Price check') },
  });
  if (!page) return;
  await page.waitForSelector('main h3');
  assert.match(await page.innerText('#figures'), /^3\s+open agents$/);
  for (const sort of await page.$$eval('#sorts option', all_options => all_options.map(option => option.value))) {
    await page.selectOption('#sorts', sort);
    const list_text = await page.textContent('main');
    assert.match(list_text, /Pick the launch week\./, sort);
    assert.match(await page.textContent('[data-item="session_waiting"]'), /Pick the launch week\..*Its status failed the checks: \S/, sort);
    assert.match(list_text, /Drafting the launch list/, sort);
    assert.match(list_text, /Renamed every label/, sort);
    assert.match(list_text, /Its status failed the checks: \S/, sort);
    assert.equal(await page.locator('.meter').count(), 1, sort);
    for (const label of ['Needs you', 'Stuck', 'Done']) assert.ok(list_text.includes(label), `${label} in ${sort}`);
  }
});

test('should tell an agent how to post its status', async context => {
  const page = await openHub(context);
  if (!page) return;
  await page.click('#guide summary');
  const steps_text = await page.innerText('#guide ol');
  for (const wanted of ['POST /api/status/<your session id>', 'Authorization: Bearer <token>', '--hub-id', 'Either way, set AGENT_HUB_TOKEN']) assert.ok(steps_text.includes(wanted), wanted);
});

test('should show the time left, the last update and the last finish in every sort', async context => {
  const page = await openHub(context, { sessions: [session('session_timed', 'Faster search', 'WORKING')], statuses: { session_timed: timedStatus('Faster search') } });
  if (!page) return;
  await page.waitForSelector('main h3');
  for (const sort of await page.$$eval('#sorts option', all_options => all_options.map(option => option.value))) {
    await page.selectOption('#sorts', sort);
    assert.match(await page.textContent('main'), /left\. Updated \S/, sort);
  }
  assert.match(await page.textContent('#lines'), new RegExp(`All agents with an estimate finish around ${CLOCK_PATTERN}`));

  await post(new URL('/api/status/session_linked', page.url()), { ...timedStatus('Many links'), links: Array.from({ length: 6 }, (_, index) => ({ label: `The long and careful write-up of design number ${index}`, url: `https://example.com/${index}` })) });
  await page.locator('main').getByText('Many links').waitFor();
  const [about, row] = await page.locator('li[data-item]', { hasText: 'Many links' }).evaluate(agent => [agent.querySelector('h3').parentElement, agent].map(node => node.getBoundingClientRect().width));
  assert.ok(about > row * 0.4, `${about} of ${row}`);
  assert.match(await page.innerText('#figures'), /^2\s+open agents$/);

  const late = timedStatus('Slower search');
  await post(new URL('/api/status/session_late', page.url()), { ...late, tasks: [{ ...late.tasks[0], started_at: ago(3600) }] });
  await page.locator('main').getByText('Past its estimate.').waitFor();
  assert.match(await page.textContent('#lines'), new RegExp(`1 agent is past its estimate\\. Earliest full estimate: Faster search.*The others finish around ${CLOCK_PATTERN}`));
});

test('should keep the keyboard on the same agent when two agents share a link and trade places', async context => {
  const links = [{ label: 'Plan', url: 'https://example.com/plan' }];
  const page = await openHub(context, { statuses: { session_alpha: { ...timedStatus('Alpha'), links }, session_beta: { ...timedStatus('Beta'), links } } });
  if (!page) return;
  await page.selectOption('#sorts', 'title');
  const link = page.locator('li[data-item]', { hasText: 'Beta' }).getByText('Plan');
  await link.focus();
  await post(new URL('/api/status/session_alpha', page.url()), { ...timedStatus('Zeta'), links });
  await page.locator('main').getByText('Zeta').waitFor();
  assert.equal(await link.evaluate(node => node === document.activeElement), true);
});

test('should keep the keyboard on the second of two links with one label', async context => {
  const links = ['one', 'two'].map(page_name => ({ label: 'Plan', url: `https://example.com/${page_name}` }));
  const page = await openHub(context, { statuses: { session_alpha: { ...timedStatus('Alpha'), links } } });
  if (!page) return;
  await page.locator('a[href="https://example.com/two"]').focus();
  await post(new URL('/api/status/session_alpha', page.url()), { ...timedStatus('Alpha'), links, activity: 'Next step' });
  await page.locator('main').getByText('Next step').waitFor();
  assert.equal(await page.evaluate(() => document.activeElement.href), 'https://example.com/two');
});

test('should keep the keyboard on the second of two identical links', async context => {
  const links = Array.from({ length: 2 }, () => ({ label: 'Plan', url: 'https://example.com/plan' }));
  const page = await openHub(context, { statuses: { session_alpha: { ...timedStatus('Alpha'), links } } });
  if (!page) return;
  await page.locator('a[href="https://example.com/plan"]').nth(1).focus();
  await post(new URL('/api/status/session_alpha', page.url()), { ...timedStatus('Alpha'), links, activity: 'Next step' });
  await page.locator('main').getByText('Next step').waitFor();
  assert.ok(await page.evaluate(() => document.querySelectorAll('a[href="https://example.com/plan"]')[1] === document.activeElement));
});

test('should put a waiting agent in its place by name, and first in the attention sort', async context => {
  const page = await openHub(context, { sessions: [session('session_zebra', 'Zebra', 'BLOCKED'), session('session_alpha', 'Alpha', 'WORKING')] });
  if (!page) return;
  await page.waitForSelector('main h3');
  assert.deepEqual(await page.locator('main h3').allInnerTexts(), ['Zebra', 'Alpha']);
  await page.selectOption('#sorts', 'title');
  assert.deepEqual(await page.locator('main h3').allInnerTexts(), ['Alpha', 'Zebra']);
});

test('should keep the keyboard on an agent that starts to need the person', async context => {
  const working = timedStatus('Alpha');
  const page = await openHub(context, { statuses: { session_alpha: working } });
  if (!page) return;
  await page.locator('#rest h3 a').focus();
  await post(new URL('/api/status/session_alpha', page.url()), { ...working, tasks: [{ ...working.tasks[0], state: 'blocked', note: 'Pick a week' }] });
  await page.locator('#urgent h3 a').waitFor();
  assert.equal(await page.evaluate(() => document.activeElement.textContent), 'Alpha');
});

test('should show a status posted to the running hub without a reload', async context => {
  const page = await openHub(context);
  if (!page) return;
  await page.waitForSelector('main .empty');
  await page.evaluate(() => { window.all_news = []; new MutationObserver(() => window.all_news.push(document.querySelector('[role="alert"]').textContent)).observe(document.querySelector('[role="alert"]') ?? document.createElement('p'), { childList: true, characterData: true, subtree: true }); });
  await post(new URL('/api/status/session_served1', page.url()), { ...timedStatus('Faster search'), activity: 'Timing each query' });
  await page.waitForSelector('main h3');
  assert.match(await page.innerText('main'), /Faster search[\s\S]*Timing each query/);

  const waiting = timedStatus('Launch checklist');
  for (const activity of ['Waiting', 'Still waiting']) {
    await post(new URL('/api/status/session_waiting', page.url()), { ...waiting, activity, tasks: [{ ...waiting.tasks[0], state: 'blocked', note: 'Pick a week' }] });
    await page.getByText(activity, { exact: true }).waitFor();
  }
  assert.deepEqual(await page.evaluate(() => window.all_news), ['Launch checklist needs you.']);
  await post(new URL('/api/status/session_namesake', page.url()), { ...waiting, activity: 'Same title', tasks: [{ ...waiting.tasks[0], state: 'blocked', note: 'Pick a day' }] });
  await page.getByText('Same title', { exact: true }).waitFor();
  assert.deepEqual(await page.evaluate(() => window.all_news), ['Launch checklist needs you.', 'Launch checklist needs you.']);
});

test('should keep a waiting agent in view and the keyboard in place while a filter is on', async context => {
  const page = await openHub(context, { sessions: [session('session_timed', 'Faster search', 'WORKING')], statuses: { session_timed: timedStatus('Faster search') } });
  if (!page) return;
  await page.click('[data-filter="working"]');
  const agent = page.locator('#rest h3 a');
  await agent.focus();
  const waiting = timedStatus('Launch checklist');
  await post(new URL('/api/status/session_waiting', page.url()), { ...waiting, tasks: [{ ...waiting.tasks[0], state: 'blocked', note: 'Pick a week' }] });
  await page.locator('#alert').getByText('Launch checklist').waitFor();
  const alert_link = page.locator('#alert a');
  await alert_link.focus();
  await post(new URL('/api/status/session_waiting', page.url()), { ...waiting, tasks: [{ ...waiting.tasks[0], state: 'blocked', note: 'Pick a day' }] });
  await page.locator('#alert').getByText('Pick a day').waitFor();
  assert.equal(await alert_link.evaluate(link => link === document.activeElement), true);
  await agent.focus();
  assert.equal(await page.locator('main h3 a').count(), 1);
  const working = timedStatus('Faster search');
  await post(new URL('/api/status/session_timed', page.url()), { ...working, activity: 'Timing again', tasks: [...working.tasks, { id: 'b', title: 'B', state: 'todo' }] });
  await page.locator('main').getByText('Timing again').waitFor();
  assert.equal(await agent.evaluate(link => link === document.activeElement), true);
  await alert_link.focus();
  await post(new URL('/api/status/session_waiting', page.url()), { ...timedStatus('Launch checklist'), activity: 'Writing the list' });
  await page.locator('#lines').getByText('The others finish around').waitFor();
  assert.equal(await page.evaluate(() => document.activeElement.textContent), 'Launch checklist');
  await post(new URL('/api/status/session_waiting', page.url()), { ...waiting, tasks: [{ ...waiting.tasks[0], state: 'blocked', note: 'Pick an hour' }] });
  await page.locator('#alert').getByText('Pick an hour').waitFor();
  assert.equal(await alert_link.evaluate(link => link === document.activeElement), true);
  await post(new URL('/api/status/session_waiting', page.url()), { ...timedStatus('Launch checklist'), activity: 'Writing the list' });
  await page.locator('#rest').getByText('Launch checklist').waitFor();
  assert.match(await page.textContent('#lines'), new RegExp(`^Earliest full estimate: Launch checklist, about .*1 agent has a partial estimate and finishes no earlier than ${CLOCK_PATTERN}\\. The others finish around ${CLOCK_PATTERN}`));
  await page.click('[data-filter="working"]');
  assert.equal(await page.isVisible('#alert'), false);
  assert.equal(await page.innerText('#headline'), 'All moving');
  await post(new URL('/api/sessions', page.url()), { sessions: [session('session_timed', 'Faster search', 'WORKING'), session('session_rest', 'Old draft', 'REVIEW_READY')] });
  await page.locator('main').getByText('Old draft').waitFor();
  assert.equal(await page.innerText('#headline'), '2 of 3 agents moving');
});

test('should show finished agents at once when a filter or a search asks for them', async context => {
  const page = await openHub(context, { sessions: [session('session_done', 'Label cleanup', 'COMPLETED'), session('session_rest', 'Old draft', 'REVIEW_READY')] });
  if (!page) return;
  const finished = page.getByRole('link', { name: 'Label cleanup' });
  await page.locator('#done summary').waitFor();
  assert.equal(await finished.isVisible(), false);
  await page.click('[data-filter="done"]');
  assert.equal(await finished.isVisible(), true);
  await page.click('[data-filter="done"]');
  assert.equal(await finished.isVisible(), false);
  await page.fill('#search', 'label');
  assert.equal(await finished.isVisible(), true);
});

test('should move the keyboard to the Done line when the focused agent finishes', async context => {
  const page = await openHub(context, {
    sessions: [session('session_timed', 'Faster search', 'WORKING'), session('session_other', 'Price check', 'WORKING')],
    statuses: { session_timed: timedStatus('Faster search'), session_other: timedStatus('Price check') },
  });
  if (!page) return;
  await page.locator('[data-item="session_timed"] h3 a').focus();
  for (const id of ['session_timed', 'session_other']) {
    const status = timedStatus(id === 'session_timed' ? 'Faster search' : 'Price check');
    await post(new URL(`/api/status/${id}`, page.url()), { ...status, tasks: [{ ...status.tasks[0], state: 'done', finished_at: ago(5) }] });
    await page.locator('#done summary').getByText(id === 'session_timed' ? 'Done, 1' : 'Done, 2').waitFor();
    assert.equal(await page.evaluate(() => document.activeElement.matches('#done summary')), true, id);
  }
});

test('should open the finished agents again when the search changes', async context => {
  const page = await openHub(context, { sessions: [session('session_one', 'Faster search', 'COMPLETED'), session('session_two', 'Price check', 'COMPLETED')] });
  if (!page) return;
  await page.fill('#search', 'Faster');
  await page.locator('#done').getByText('Faster search').waitFor();
  await page.click('#done summary');
  await post(new URL('/api/sessions', page.url()), { sessions: [session('session_one', 'Faster search again', 'COMPLETED'), session('session_two', 'Price check', 'COMPLETED')] });
  await page.waitForFunction(() => document.querySelector('#done').textContent.includes('Faster search again'));
  assert.equal(await page.locator('#done details').evaluate(node => node.open), false);
  await page.fill('#search', 'Price');
  await page.locator('#done').getByText('Price check').waitFor();
  await page.click('#done summary');
  await page.getByRole('button', { name: /^Done/ }).click();
  await page.locator('#done').getByText('Price check').waitFor();
  await page.click('#done summary');
  await page.fill('#search', '');
  await page.locator('#done').getByText('Price check').waitFor();
});

test('should bring a focused agent into view when it moves down the page', async context => {
  const waiting = timedStatus('Launch checklist');
  const page = await openHub(context, {
    sessions: Array.from({ length: 12 }, (_, index) => session(`session_rest${index}`, `Agent ${index}`, 'WORKING')),
    statuses: { session_waiting: { ...waiting, tasks: [{ ...waiting.tasks[0], state: 'blocked', note: 'Pick a week' }] } },
  });
  if (!page) return;
  await page.setViewportSize({ width: 390, height: 500 });
  await page.locator('#urgent h3 a').focus();
  await post(new URL('/api/status/session_waiting', page.url()), { ...waiting, tasks: [{ ...waiting.tasks[0], state: 'done', finished_at: ago(5) }] });
  await page.locator('#urgent h3 a').waitFor({ state: 'detached' });
  const place = await page.evaluate(() => { const { top, bottom } = document.activeElement.getBoundingClientRect(); return { tag: document.activeElement.tagName, top, bottom }; });
  assert.notEqual(place.tag, 'BODY');
  assert.ok(place.top >= 0 && place.bottom <= 500, JSON.stringify(place));
});

test('should send a nudge for the agent whose button is pressed', async context => {
  const directory = mkdtempSync(join(tmpdir(), 'agent-hub-relay-'));
  context.after(() => rmSync(directory, { recursive: true, force: true }));
  const [log_path, relay_path] = [join(directory, 'argv.log'), join(directory, 'relay.mjs')];
  writeFileSync(relay_path, [
    "import { appendFileSync, mkdirSync, writeFileSync } from 'node:fs';",
    "import { join } from 'node:path';",
    "const all_args = process.argv.slice(2);",
    `appendFileSync(${JSON.stringify(log_path)}, JSON.stringify(all_args) + '\\n');`,
    "const folder = join(process.cwd(), '..', 'claude', 'projects', 'demo');",
    "mkdirSync(folder, { recursive: true });",
    "writeFileSync(join(folder, 'relay-session.jsonl'), JSON.stringify({ sessionId: 'relay-session', type: 'assistant', message: { content: [{ type: 'text', text: 'Sent: Delivered.' }] } }));",
    "if (all_args[0] === '--bg') console.log('backgrounded · fake01 · hub-relay');",
    "if (all_args[0] === 'agents') console.log(JSON.stringify([{ id: 'fake01', sessionId: 'relay-session', state: 'done' }]));",
  ].join('\n'));
  const page = await openHub(context, {
    sessions: [session('session_one', 'Faster search', 'WORKING'), session('session_two', 'Price check', 'WORKING')],
    more_environment: { AGENT_HUB_CLAUDE: JSON.stringify([process.execPath, relay_path]) },
  });
  if (!page) return;
  await page.locator('[data-item="session_two"]').getByRole('button', { name: 'Nudge' }).click();
  await page.locator('[data-item="session_two"]').getByRole('button', { name: 'Nudged' }).waitFor();
  const all_sent = readFileSync(log_path, 'utf8').trim().split('\n').map(line => JSON.parse(line)).filter(call => call[0] === '--bg');
  assert.equal(all_sent.length, 1);
  assert.match(all_sent[0].at(-1), /titled "Price check"[\s\S]*Nudge from the agent hub/);
});
