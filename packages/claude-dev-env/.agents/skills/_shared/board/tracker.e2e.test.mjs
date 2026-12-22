import assert from 'node:assert/strict';
import test from 'node:test';

import { chromium } from 'playwright';

import { buildPage } from './build_tracker.mjs';

const tracker = {
  title: 'Launch work',
  updated: '2026-01-15T17:30:00Z',
  owners: [{ key: 'web', name: 'Web app' }, { key: 'docs', name: 'Documentation' }],
  items: {
    date: { title: 'Pick a date', owner: 'web', status: 'open', needs_you: true, card: true, next: 'choose one of two dates.', added: '2026-01-14T15:00:00Z', links: [{ label: 'Plan', url: '/plans/plan.html' }, { label: 'Notes', url: 'https://example.com/notes' }, { label: 'Script', url: 'javascript:alert(1)' }] },
    site: { title: 'Status site', owner: 'web', status: 'open', added: '2026-01-14T15:00:00Z', proposal: { name: 'Status Page' }, owner_steps: ['Create it.', 'Hand it the brief.'] },
    login: { title: 'Login test', owner: 'web', status: 'blocked', needs_you: true, percent: '50%;opacity:0', progress: { percent: '50%;opacity:0' }, added: '2026-01-13T15:00:00Z' },
    guide: { title: 'Setup guide', owner: 'docs', status: 'done', done_at: '2026-01-12T15:00:00Z', added: '2026-01-10T15:00:00Z' },
  },
};

const openBrowser = async context => {
  const browser = await chromium.launch({ channel: process.env.AGENT_STATUS_BROWSER_CHANNEL ?? 'chrome' }).catch(error => {
    if (process.env.CI) throw error;
    return null;
  });
  if (browser) context.after(() => browser.close());
  else context.skip('no Chrome on this machine; CI runs this test with Chrome');
  return browser;
};

const visit = async (visitor, data) => {
  await visitor.route('https://page.test/', route => route.fulfill({ contentType: 'text/html', body: buildPage({ state: data }) }));
  await visitor.goto('https://page.test/');
};

const shownItems = page => page.locator('[data-item]').evaluateAll(all_cards => all_cards.map(card => card.dataset.item));

test('should lead with what needs the reader, show each item once and find a finished one', async context => {
  const browser = await openBrowser(context);
  if (!browser) return;
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  await page.route(/fonts\.(googleapis|gstatic)\.com/, route => route.abort());
  await page.setContent(buildPage({ state: tracker }));

  assert.equal(await page.innerText('h1'), '1 thing needs you');
  assert.deepEqual(await shownItems(page), ['date', 'login', 'site', 'guide']);
  assert.equal(await page.locator('[data-item="guide"]').isVisible(), false);
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));

  assert.deepEqual(await page.locator('[data-item="date"] a').allInnerTexts(), ['Plan', 'Notes']);
  assert.deepEqual(await page.locator('[data-item="date"] a').evaluateAll(all_links => all_links.map(link => link.target)), ['_blank', '_blank']);
  assert.equal(await page.getByText('Script', { exact: true }).count(), 0);
  assert.equal(await page.getByText('Your 2 steps to create Status Page').count(), 1);

  assert.deepEqual(await page.locator('.meter > i').evaluateAll(all_bars => all_bars.map(bar => bar.getAttribute('style'))), ['width:50%', 'width:25%', 'width:25%']);

  await page.fill('#search', 'setup');
  assert.equal(await page.locator('[data-item="guide"]').isVisible(), true);
  assert.equal(await page.locator('[data-item]').count(), 1);
  await page.click('#done summary');
  assert.equal(await page.locator('[data-item="guide"]').isVisible(), false);
  await page.fill('#search', 'setup ');
  assert.equal(await page.locator('[data-item="guide"]').isVisible(), true);

  const { guide, ...others } = tracker.items;
  const one_project = { ...tracker, items: { ...others, date: { ...others.date, owner: 'unlisted' } } };
  const returning = await browser.newPage();
  await returning.addInitScript(() => { localStorage['work-tracker-view'] ??= JSON.stringify({ tab: 'open', owner: 'web' }); });
  await returning.route('**', route => route.abort());
  await visit(returning, one_project);
  assert.equal(await returning.locator('[data-item="date"]').count(), 1);

  const next_round = { ...tracker, round: 2, items: { ...others, guide: { ...guide, changed_round: 2, changed_parts: ['title'] } } };
  await visit(returning, next_round);
  assert.equal(await returning.getByText('Changed', { exact: true }).isVisible(), true);

  const links_gone = { ...next_round, round: 3, items: { ...next_round.items, login: { ...others.login, changed_round: 3, changed_parts: ['links', 'summary'] }, guide: { ...guide, changed_round: 3, changed_parts: ['links'] } } };
  await visit(returning, links_gone);
  for (const key of ['login', 'guide']) {
    assert.equal(await returning.locator(`[data-item="${key}"]`).getByText('Links removed').isVisible(), true, key);
    assert.equal(await returning.locator(`[data-item="${key}"]`).getByText('Changed', { exact: true }).count(), key === 'login' ? 2 : 1, key);
  }
  assert.equal(await returning.getByText('Summary removed').isVisible(), true);

  const finished_proposal = { ...tracker, round: 4, items: { guide: { ...guide, proposal: { name: 'Guide' }, owner_steps: ['Read it.'], changed_round: 4, changed_parts: ['steps'] } } };
  await visit(returning, finished_proposal);
  assert.equal(await returning.getByText('Your 1 steps to create Guide').isVisible(), true);
  assert.equal(await returning.getByText('Steps removed').count(), 0);
  const finished_list = returning.locator('#done > details');
  await finished_list.locator('> summary').click();
  await returning.reload();
  assert.equal(await finished_list.getAttribute('open'), null);
  await returning.fill('#search', 'setup');
  assert.equal(await finished_list.getAttribute('open'), '');
  await finished_list.locator('> summary').click();
  assert.equal(await finished_list.getAttribute('open'), null);
  await returning.fill('#search', 'setup guide');
  assert.equal(await finished_list.getAttribute('open'), '');

  const logo = { title: 'Logo', owner: 'web', status: 'done', added: '2026-01-14T15:00:00Z', done_at: '2026-01-14T16:00:00Z' };
  await visit(returning, { ...tracker, items: { guide, login: others.login, logo } });
  assert.deepEqual(await shownItems(returning), ['login', 'logo', 'guide']);

  await visit(returning, { ...tracker, owners: [{ key: 'web', name: 'Shared name' }, { key: 'docs', name: 'Shared name' }] });
  const project = returning.getByRole('button', { name: 'Shared name' }).nth(1);
  await project.press('Enter');
  assert.equal(await project.evaluate(node => node === document.activeElement), true);
});

test('should mark only new changes, keep the project filter and copy the starter', async context => {
  const browser = await openBrowser(context);
  if (!browser) return;
  const page = await browser.newPage();
  await page.clock.install();
  await page.route('**', route => route.abort());
  await visit(page, { ...tracker, round: 3, items: {
    late: { title: 'Late', owner: 'web', status: 'open', added: '2026-01-15T15:00:00Z', summary: ['Fast search'], changed_round: 3, changed_parts: ['summary'] },
    early: { title: 'Early', owner: 'docs', status: 'open', added: '2026-01-14T15:00:00Z', starter: 'Do the early work.', changed_round: 2, changed_parts: ['title', 'links'] },
  } });
  assert.deepEqual(await shownItems(page), ['early', 'late']);
  assert.equal(await page.getByText('Fast search').isVisible(), true);
  assert.equal(await page.getByText('Links removed').count(), 0);
  const marks = page.getByText('Changed', { exact: true });
  assert.equal(await marks.count(), 1);
  await page.reload();
  assert.equal(await marks.count(), 1);
  await page.evaluate(() => sessionStorage.clear());
  await page.reload();
  assert.equal(await marks.count(), 0);

  await page.fill('#search', 'fast');
  assert.deepEqual(await shownItems(page), ['late']);
  await page.fill('#search', '');
  await page.getByRole('button', { name: 'Documentation' }).click();
  assert.deepEqual(await shownItems(page), ['early']);
  await page.reload();
  assert.deepEqual(await shownItems(page), ['early']);

  const copy = page.getByRole('button', { name: 'Copy the starter for Early' });
  for (const is_blocked of [false, true]) {
    await page.evaluate(is_blocked => {
      window.copied = '';
      navigator.clipboard.writeText = async words => { if (is_blocked) throw new Error('blocked'); window.copied = words; };
      document.addEventListener('copy', () => { window.copied = document.activeElement.value; });
    }, is_blocked);
    await copy.click();
    await copy.getByText('Copied').waitFor();
    assert.equal(await page.evaluate(() => window.copied), 'Do the early work.');
    await page.clock.runFor(1800);
    assert.equal(await copy.innerText(), 'Copy starter');
  }
});
