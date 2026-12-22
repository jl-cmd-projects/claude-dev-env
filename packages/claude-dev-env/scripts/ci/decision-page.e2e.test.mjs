import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import { chromium } from 'playwright';

const page_html = readFileSync(new URL('../../docs/templates/artifact-page/decision.html', import.meta.url), 'utf8');

test('should save the picked answers for the owner and restore only choices the page still offers', async context => {
  const browser = await chromium.launch({ channel: process.env.AGENT_STATUS_BROWSER_CHANNEL ?? 'chrome' }).catch(error => {
    if (process.env.CI) throw error;
    return null;
  });
  if (!browser) return context.skip('no Chrome on this machine; CI runs this test with Chrome');
  context.after(() => browser.close());

  const openPage = async saved => {
    const page = await (await browser.newContext()).newPage();
    await page.addInitScript(earlier => {
      window.all_writes = [];
      window.all_comments = [];
      const answers = {
        get: async () => { if (earlier === 'unreadable') throw new Error('offline'); return { exists: Boolean(earlier), data: () => earlier }; },
        set: async record => { window.all_writes.push(record); await window.slow_save; },
      };
      const comments = { canSendToClaude: async () => 'available', anchorFor: async () => ({}), sendToClaude: async comment => { window.all_comments.push(comment); return { threadId: 'thread' }; } };
      window.claude = { use: async name => (name === 'db' ? { doc: () => answers } : comments) };
    }, saved);
    await page.route(/fonts\.(googleapis|gstatic)\.com/, route => route.abort());
    await page.route('https://page.test/', route => route.fulfill({ contentType: 'text/html', body: page_html }));
    await page.goto('https://page.test/');
    return page;
  };

  const page = await openPage(null);
  const picked = page.locator('.option[data-id="date"]').first();
  await picked.click();
  await page.locator('[data-note="date"]').fill('Check with support first');
  await page.click('#send');
  await page.waitForFunction(() => window.all_writes.length);
  const [saved] = await page.evaluate(() => window.all_writes);
  assert.equal(saved.answers.date.choice, await picked.getAttribute('data-choice'));
  assert.equal(saved.answers.date.note, 'Check with support first');

  const restored = await openPage({ answers: { ...saved.answers, email: { choice: '<img src=x onerror=alert(1)>', note: '' } } });
  await restored.waitForSelector('.option[data-id="date"][aria-pressed="true"]', { state: 'attached' });
  assert.equal(await restored.locator('[aria-pressed="true"]').count(), 1);
  assert.equal(await restored.locator('img').count(), 0);

  for (const reader of [page, restored]) {
    const already_saved = await reader.evaluate(() => window.all_writes.length);
    await reader.click('#clear');
    await reader.click('#send');
    await reader.waitForFunction(count => window.all_writes.length > count, already_saved);
    assert.deepEqual(await reader.evaluate(() => window.all_writes.at(-1).answers), {});
    assert.equal(await reader.isDisabled('#send'), true);
  }

  const unread = await openPage('unreadable');
  await unread.locator('.option[data-id="date"]').first().click();
  await unread.click('#send');
  await unread.waitForSelector('#receipt:not([hidden])');
  assert.match(await unread.innerText('#receipt'), /were not saved/);
  assert.deepEqual(await unread.evaluate(() => [window.all_writes, window.all_comments]), [[], []]);

  const busy = await openPage(null);
  await busy.evaluate(() => { window.slow_save = new Promise(resolve => { window.finish_save = resolve; }); });
  await busy.locator('.option[data-id="date"]').first().click();
  await busy.click('#send');
  await busy.locator('[data-note="date"]').fill('One more thought');
  assert.equal(await busy.isDisabled('#send'), true);
  await busy.evaluate(() => window.finish_save());
  await busy.waitForSelector('#send:not([disabled])');
  assert.deepEqual(await busy.evaluate(() => [window.all_writes.length, window.all_comments.length]), [1, 1]);
});
