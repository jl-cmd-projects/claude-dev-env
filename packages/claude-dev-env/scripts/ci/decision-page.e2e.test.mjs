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
      window.records = { ...earlier?.answers };
      const recordAt = path => {
        if (window.is_broken) throw new Error('broken');
        const [, id, field] = path.match(/^answers\/(.+)-(choice|note)$/);
        return {
          get: async () => { await window.slow_read; if (earlier === 'unreadable' || window.is_offline || window.is_unreadable) throw new Error('offline'); const saved = window.records[id]; return { exists: saved?.[field] !== undefined, data: () => saved }; },
          set: async record => { await window.slow_save; if (path === window.refused_path || window.is_offline) throw new Error('refused'); window.records[id] = { ...window.records[id], [field]: record[field] }; window.all_writes.push(path); },
        };
      };
      const comments = { canSendToClaude: async () => 'available', anchorFor: async () => ({}), sendToClaude: async comment => { if (window.is_muted) throw new Error('muted'); window.all_comments.push(comment); return { threadId: 'thread' }; } };
      const connected = earlier?.is_late ? new Promise(resolve => { window.connect = resolve; }) : Promise.resolve();
      window.claude = { use: async name => {
        await connected;
        if (name !== 'db') return comments;
        if (earlier === 'refused') throw new Error('no database');
        return { doc: recordAt };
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
  await page.getByText("Sent. Claude replies in this page's comments.").waitFor();
  assert.equal(await page.getAttribute('#receipt-text', 'role'), 'status');
  await page.waitForFunction(() => document.activeElement.id === 'receipt-text');
  const saved = await page.evaluate(() => window.records);
  assert.equal(saved.date.choice, await picked.getAttribute('data-choice'));
  assert.equal(saved.date.note, 'Check with support first');

  const restored = await openPage({ answers: { ...saved, email: { choice: '<img src=x onerror=alert(1)>', note: '' } } });
  await restored.waitForSelector('.option[data-id="date"][aria-pressed="true"]', { state: 'attached' });
  assert.equal(await restored.locator('[aria-pressed="true"]').count(), 1);
  assert.equal(await restored.locator('img').count(), 0);
  assert.equal(await restored.locator('#tab-email .answer').textContent(), '');
  assert.match(await restored.innerText('#status'), /^1 of 4 answered/);
  assert.equal(await restored.locator('#tab-email.done').count(), 0);

  for (const reader of [page, restored]) {
    await reader.click('#clear');
    await reader.click('#send');
    await reader.waitForFunction(() => !window.records.date.choice && !window.records.date.note);
    assert.equal(await reader.isDisabled('#send'), true);
  }

  for (const fault of ['unreadable', 'refused']) {
    const unread = await openPage(fault);
    await unread.locator('.option[data-id="date"]').first().click();
    await unread.click('#send:text("Copy answers")');
    await unread.getByText('Copied. Paste it into the chat.').waitFor();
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
  assert.deepEqual(await early.evaluate(() => [window.records.date.note, window.records.email]), ['Typed before the saved answers came', { choice: email_choice, note: 'Saved before' }]);

  const unseen = { answers: { date: saved.date, email: { choice: email_choice, note: 'Saved before' } } };
  for (const undo of ['#clear', '.option[data-id="date"][aria-pressed="true"]']) {
    const unloaded = await openPage({ ...unseen, is_late: true });
    await unloaded.locator('.option[data-id="date"]').last().click();
    await unloaded.click(undo);
    await unloaded.evaluate(() => window.connect());
    await unloaded.click('#send:text("Send answers")');
    await unloaded.waitForFunction(() => window.all_comments.length);
    assert.deepEqual(await unloaded.evaluate(() => window.records), unseen.answers, undo);
  }

  const muted = await openPage(null);
  await muted.locator('#send:text("Send answers")').waitFor();
  await muted.evaluate(() => { window.is_muted = true; });
  await muted.locator('.option[data-id="date"]').first().click();
  await muted.click('#send');
  await muted.getByText('Saved, but Claude was not told.').waitFor();
  await muted.click('#clear');
  await muted.click('#send');
  await muted.waitForFunction(() => window.records.date.choice === '');
  await muted.getByText('Saved, but Claude was not told.').waitFor();
  await muted.evaluate(() => { window.is_muted = false; });
  await muted.click('#send');
  await muted.waitForFunction(() => window.all_comments.length);

  const paused = await openPage({ ...unseen, is_late: true });
  await paused.evaluate(() => window.connect());
  await paused.waitForSelector('.option[data-id="date"][aria-pressed="true"]', { state: 'attached' });
  await paused.click('#clear');
  await paused.reload();
  await paused.click('#tab-email');
  await paused.locator('[data-note="email"]').fill('Typed after the reload');
  await paused.evaluate(() => window.connect());
  await paused.click('#send:text("Send answers")');
  await paused.waitForFunction(() => window.all_comments.length);
  assert.deepEqual(await paused.evaluate(() => window.records), { date: { choice: '', note: '' }, email: { choice: '', note: 'Typed after the reload' } });

  const newer = { answers: { ...saved, date: { choice: '', note: 'Changed in another browser' } } };
  const older = await openPage(newer);
  await older.evaluate(values => { for (const [key, value] of Object.entries(values)) localStorage.setItem(key, value); }, await returning_storage());
  await older.reload();
  await older.waitForFunction(() => document.querySelector('[data-note="date"]').value === 'Changed in another browser');
  assert.equal(await older.locator('[aria-pressed="true"]').count(), 0);

  await older.click('#tab-date');
  await older.locator('.option[data-id="date"]').first().click();
  await older.locator('[data-note="date"]').fill('');
  assert.equal(await older.isDisabled('#send'), false);

  const partial = await openPage(null);
  await partial.locator('#send:text("Send answers")').waitFor();
  await partial.evaluate(() => { window.is_offline = true; });
  await partial.locator('.option[data-id="date"]').first().click();
  await partial.locator('[data-note="date"]').fill('Check with support first');
  await partial.click('#send');
  await partial.getByText('Your answers were not saved.').waitFor();
  await partial.evaluate(() => { window.is_offline = false; window.refused_path = 'answers/date-note'; });
  await partial.click('#send');
  await partial.getByText(/^Not saved: .*note.*The rest is saved\. Press Send to try again\.$/).waitFor();
  assert.deepEqual(await partial.evaluate(() => [window.all_writes, window.all_comments]), [['answers/date-choice'], []]);
  await partial.evaluate(() => { window.refused_path = null; });
  await partial.click('#send');
  await partial.waitForFunction(() => window.all_comments.length);
  assert.deepEqual(await partial.evaluate(() => window.all_writes), ['answers/date-choice', 'answers/date-note']);

  await partial.locator('#send[disabled]').waitFor();
  await partial.evaluate(() => { window.refused_path = 'answers/date-choice'; });
  await partial.click('#clear');
  await partial.click('#send');
  await partial.getByText(/^Not saved: .*choice/).waitFor();
  await partial.evaluate(() => { window.refused_path = null; });
  await partial.click('#send');
  await partial.waitForFunction(() => window.all_comments.length === 2);
  assert.deepEqual(await partial.evaluate(() => window.records.date), { choice: '', note: '' });

  const hasty = await openPage(null);
  await hasty.locator('#send:text("Send answers")').waitFor();
  await hasty.evaluate(() => { window.slow_read = new Promise(resolve => { window.finish_read = resolve; }); });
  await hasty.locator('[data-note="date"]').fill('As sent');
  await hasty.click('#send:text("Send answers")');
  await hasty.locator('[data-note="date"]').fill('Typed later');
  await hasty.evaluate(() => window.finish_read());
  await hasty.waitForFunction(() => window.all_comments.length);
  assert.equal(await hasty.evaluate(() => window.records.date.note), 'As sent');
  assert.equal(await hasty.inputValue('[data-note="date"]'), 'Typed later');
  await hasty.waitForSelector('#send:not([disabled])');

  const second_tab = await openPage(null);
  await second_tab.locator('#send:text("Send answers")').waitFor();
  await second_tab.evaluate(record => { window.records.date = record; window.slow_save = new Promise(resolve => { window.finish_save = resolve; }); }, saved.date);
  await second_tab.click('#tab-email');
  await second_tab.locator('.option[data-id="email"]').first().click();
  await second_tab.click('#send');
  await second_tab.evaluate(record => { Object.assign(window.records, { date: record, email: { note: 'From the other tab' } }); }, newer.answers.date);
  await second_tab.evaluate(() => window.finish_save());
  await second_tab.waitForFunction(() => window.all_comments.length);
  assert.deepEqual(await second_tab.evaluate(() => [window.records.date, window.records.email]), [newer.answers.date, { note: 'From the other tab', choice: email_choice }]);
  assert.equal(await second_tab.inputValue('[data-note="date"]'), 'Changed in another browser');
  assert.match(await second_tab.evaluate(() => window.all_comments[0].text), /Changed in another browser/);
  await second_tab.locator('#send[disabled]').waitFor();

  await second_tab.evaluate(() => { window.slow_save = new Promise(resolve => { window.finish_save = resolve; }); });
  await second_tab.locator('[data-note="email"]').fill('Mine');
  await second_tab.click('#send');
  await second_tab.evaluate(() => { window.slow_read = new Promise(resolve => { window.finish_read = resolve; }); window.finish_save(); });
  await second_tab.waitForFunction(() => window.records.email.note === 'Mine');
  await second_tab.evaluate(() => { window.records.email.note = 'Theirs, a moment later'; window.finish_read(); });
  await second_tab.waitForFunction(() => window.all_comments.length === 2);
  assert.equal(await second_tab.inputValue('[data-note="email"]'), 'Theirs, a moment later');
  await second_tab.locator('#send[disabled]').waitFor();

  await second_tab.evaluate(() => { window.is_unreadable = true; window.slow_read = null; window.slow_save = null; });
  await second_tab.locator('[data-note="email"]').fill('Third');
  await second_tab.click('#send');
  await second_tab.getByText('Saved, but not read back.').waitFor();
  assert.deepEqual(await second_tab.evaluate(() => [window.records.email.note, window.all_comments.length]), ['Third', 2]);
  await second_tab.evaluate(record => { window.records.date = record; window.is_unreadable = false; }, { choice: '', note: 'Newest elsewhere' });
  await second_tab.click('#send');
  await second_tab.waitForFunction(() => window.all_comments.length === 3);
  assert.match(await second_tab.evaluate(() => window.all_comments[2].text), /Newest elsewhere/);
  const undone = await openPage(null);
  await undone.locator('#send:text("Send answers")').waitFor();
  await undone.locator('[data-note="date"]').fill('Draft');
  await undone.locator('[data-note="date"]').fill('');
  await undone.evaluate(() => { window.records.date = { choice: '', note: 'From the other tab' }; });
  await undone.click('#tab-email');
  await undone.locator('[data-note="email"]').fill('Mine');
  await undone.click('#send');
  await undone.waitForFunction(() => window.all_comments.length);
  assert.equal(await undone.evaluate(() => window.records.date.note), 'From the other tab');
  const offline = await openPage('refused');
  await offline.locator('.option[data-id="date"]').first().click();
  await offline.locator('#send:text("Copy answers")').click();
  await offline.waitForFunction(() => document.querySelector('#receipt-text').textContent);
  await offline.waitForFunction(() => document.activeElement !== document.body);

  const broken = await openPage(null);
  await broken.locator('.option[data-id="date"]').first().click();
  await broken.evaluate(() => { window.is_broken = true; });
  await broken.click('#send');
  await broken.getByText('Your answers were not saved.').waitFor();
  assert.match(await broken.inputValue('#out'), /\S/);

  const single = await openPage(null);
  const one_question = page_html.replace(/(<script type="application\/json" id="decision-data">)([\s\S]*?)(<\/script>)/, (_, open, json, close) => {
    const data = JSON.parse(json);
    return open + JSON.stringify({ ...data, items: data.items.filter(item => item.id === 'date'), steps: [] }) + close;
  });
  await single.route('https://page.test/', route => route.fulfill({ contentType: 'text/html', body: one_question }));
  await single.goto('https://page.test/');
  await single.locator('.option[data-id="date"]').first().click();
  await single.click('#clear');
  assert.equal(await single.evaluate(() => document.activeElement.className), 'option');

  const busy = await openPage(null);
  await busy.evaluate(() => { window.slow_save = new Promise(resolve => { window.finish_save = resolve; }); });
  await busy.locator('.option[data-id="date"]').first().click();
  await busy.click('#send');
  assert.equal(await busy.evaluate(() => document.activeElement.id), 'receipt-text');
  await busy.locator('[data-note="date"]').fill('One more thought');
  assert.equal(await busy.textContent('#receipt-text'), 'Sending your answers.');
  assert.equal(await busy.isDisabled('#send'), true);
  await busy.evaluate(() => window.finish_save());
  await busy.setViewportSize({ width: 390, height: 844 });
  assert.deepEqual(await busy.evaluate(() => [...document.querySelectorAll('.tab .words')].map(words => words.checkVisibility())), Array(await busy.locator('.tab').count()).fill(true), 'question names on a narrow screen');
  assert.ok(await busy.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth), 'no sideways scroll on a narrow screen');
  await busy.waitForSelector('#send:not([disabled])');
  assert.deepEqual(await busy.evaluate(() => [window.all_writes.length, window.all_comments.length]), [1, 1]);
});
