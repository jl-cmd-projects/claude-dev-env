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
    const page = await (await browser.newContext({ permissions: ['clipboard-read', 'clipboard-write'] })).newPage();
    await page.addInitScript(earlier => {
      window.all_writes = [];
      window.all_comments = [];
      const answers = {
        get: async () => { await window.slow_read; if (earlier === 'unreadable') throw new Error('offline'); window.read_count = (window.read_count ?? 0) + 1; const record = window.latest ?? earlier; return { exists: Boolean(record?.answers), data: () => record }; },
        set: async record => { window.all_writes.push(record); await window.slow_save; },
      };
      const comments = { canSendToClaude: async () => 'available', anchorFor: async () => ({}), sendToClaude: async comment => { window.all_comments.push(comment); return { threadId: 'thread' }; } };
      const connected = earlier?.is_late ? new Promise(resolve => { window.connect = resolve; }) : Promise.resolve();
      window.claude = { use: async name => {
        await connected;
        if (name !== 'db') return comments;
        if (earlier === 'refused') throw new Error('no database');
        return { doc: () => answers };
      } };
    }, saved);
    await page.route(/fonts\.(googleapis|gstatic)\.com/, route => route.abort());
    await page.route('https://page.test/', route => route.fulfill({ contentType: 'text/html', body: page_html }));
    await page.goto('https://page.test/');
    return page;
  };

  const returning_storage = async () => {
    const sender = await openPage(null);
    await sender.locator('.option[data-id="date"]').first().click();
    await sender.click('#send:text("Send answers")');
    await sender.waitForFunction(() => window.all_comments.length);
    await sender.locator('#send[disabled]').waitFor();
    return sender.evaluate(() => ({ ...localStorage }));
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

  for (const fault of ['unreadable', 'refused']) {
    const unread = await openPage(fault);
    await unread.locator('.option[data-id="date"]').first().click();
    await unread.click('#send:text("Send answers")');
    await unread.waitForSelector('#receipt:not([hidden])');
    assert.match(await unread.innerText('#receipt'), /were not saved/, fault);
    assert.deepEqual(await unread.evaluate(() => [window.all_writes, window.all_comments]), [[], []], fault);
  }

  const late = await openPage({ is_late: true });
  await late.locator('.option[data-id="date"]').first().click();
  await late.click('#send:text("Copy answers")');
  await late.getByText('Copied. Paste it into the chat.').waitFor();
  await late.evaluate(() => window.connect());
  await late.locator('#send:text("Send answers")').waitFor();
  assert.equal(await late.isDisabled('#send'), false);

  const email_choice = await page.locator('.option[data-id="email"]').first().getAttribute('data-choice');
  const early = await openPage({ is_late: true, answers: { email: { choice: email_choice, note: 'Saved before' } } });
  await early.locator('[data-note="date"]').fill('Typed before the saved answers came');
  await early.reload();
  await early.evaluate(() => window.connect());
  await early.click('#send:text("Send answers")');
  await early.waitForFunction(() => window.all_writes.length);
  assert.deepEqual(await early.evaluate(() => [window.all_writes[0].answers.date.note, window.all_writes[0].answers.email]), ['Typed before the saved answers came', { choice: email_choice, note: 'Saved before' }]);

  const newer = { answers: { ...saved.answers, date: { choice: '', note: 'Changed in another browser' } } };
  const older = await openPage(newer);
  await older.evaluate(values => { for (const [key, value] of Object.entries(values)) localStorage.setItem(key, value); }, await returning_storage());
  await older.reload();
  await older.waitForFunction(() => document.querySelector('[data-note="date"]').value === 'Changed in another browser');
  assert.equal(await older.locator('[aria-pressed="true"]').count(), 0);

  const hasty = await openPage(null);
  await hasty.addInitScript(() => { window.slow_read = new Promise(resolve => { window.finish_read = resolve; }); });
  await hasty.reload();
  await hasty.locator('[data-note="date"]').fill('As sent');
  await hasty.click('#send:text("Send answers")');
  await hasty.locator('[data-note="date"]').fill('Typed later');
  await hasty.evaluate(() => window.finish_read());
  await hasty.waitForFunction(() => window.all_comments.length);
  assert.equal(await hasty.evaluate(() => window.all_writes[0].answers.date.note), 'As sent');
  assert.equal(await hasty.inputValue('[data-note="date"]'), 'Typed later');
  await hasty.waitForSelector('#send:not([disabled])');

  const second_tab = await openPage(null);
  await second_tab.waitForFunction(() => window.read_count === 1);
  await second_tab.evaluate(record => { window.latest = record; }, saved);
  await second_tab.click('#tab-email');
  await second_tab.locator('.option[data-id="email"]').first().click();
  await second_tab.click('#send:text("Send answers")');
  await second_tab.waitForFunction(() => window.all_comments.length);
  assert.deepEqual(await second_tab.evaluate(() => [window.all_writes[0].answers.date, window.all_writes[0].answers.email.choice]), [saved.answers.date, email_choice]);
  assert.equal(await second_tab.inputValue('[data-note="date"]'), saved.answers.date.note);
  await second_tab.locator('#send[disabled]').waitFor();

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
