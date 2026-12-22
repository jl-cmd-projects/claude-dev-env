import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import { chromium } from 'playwright';

const page_html = readFileSync(new URL('../../docs/templates/artifact-page/diagram.html', import.meta.url), 'utf8');
const DATA_BLOCK = /(id="diagram-data">)[\s\S]*?(<\/script>)/;
const link = (from, to, label, more = {}) => ({ from, to, label, ...more });
const all_pictures = {
  flow: {
    headline: 'A held flow',
    nodes: { ask: { label: 'Ask', kind: 'end', state: 'done' }, good: { label: 'Good?', kind: 'check', state: 'moving' }, send: { label: 'Send', state: 'idle' }, fix: { label: 'Fix <b>it</b>', state: 'stuck' } },
    links: [link('ask', 'good', 'first look'), link('good', 'send', 'all clear'), link('good', 'fix', 'not yet'), link('fix', 'good', 'look again', { back: true })],
  },
  held: {
    headline: 'A held check',
    nodes: { draft: { label: 'Draft', state: 'done' }, check: { label: 'Checked?', kind: 'check', state: 'stuck' }, ship: { label: 'Ship' }, gap: { label: 'Missing file', state: 'done' } },
    links: [link('draft', 'check', 'ready'), link('check', 'ship', 'yes'), link('check', 'gap', 'no'), link('gap', 'draft', '', { back: true })],
    also: ['Back to Draft', 'Done', 'No: Missing file'],
    within: '.stop.held .more',
  },
  map: {
    headline: 'A ring map',
    nodes: { a: { label: 'Store' }, b: { label: 'Reader' }, c: { label: 'Writer' } },
    links: [link('a', 'b', 'reads'), link('b', 'c', 'tells'), link('c', 'a', 'saves')],
    also: [],
    within: '.users',
  },
  apart: {
    headline: '',
    stamp: 'Updated today',
    nodes: { a: { label: 'Store' }, b: { label: 'Reader' }, c: { label: 'Writer' }, d: { label: 'Archive' } },
    links: [link('a', 'b', 'reads'), link('b', 'c', 'tells'), link('c', 'a', 'saves')],
    also: ['Updated today'],
    within: '#masthead',
    map: true,
  },
  bare: {
    headline: 'No states',
    nodes: { a: { label: 'Draft' }, b: { label: 'Ship' } },
    links: [link('a', 'b', 'then')],
    also: ['Not started'],
    within: '.line',
  },
  branch: {
    headline: 'A blocked branch',
    nodes: { a: { label: 'Build', kind: 'step' }, b: { label: 'Ship', state: 'done' }, c: { label: 'Docs', state: 'stuck' } },
    links: [link('a', 'b', 'then'), link('a', 'c', 'also')],
    also: ['Done'],
    within: '.stop >> nth=0 >> .name',
  },
  users: {
    headline: 'A map with states',
    nodes: { u: { label: 'Uploader', state: 'stuck' }, v: { label: 'Viewer', state: 'you' }, s: { label: 'Store', state: 'done' }, w: { label: 'Archive', state: 'done', detail: 'Nothing reads it.' } },
    links: [link('u', 's', 'saves'), link('v', 's', 'reads')],
    also: ['Stuck', 'Needs you'],
    within: '.users',
  },
};

test('should show every step and link label with no sideways scroll on a phone and a desktop', async context => {
  const browser = await chromium.launch({ channel: process.env.AGENT_STATUS_BROWSER_CHANNEL ?? 'chrome' }).catch(error => {
    if (process.env.CI) throw error;
    return null;
  });
  if (!browser) return context.skip('no Chrome on this machine; CI runs this test with Chrome');
  context.after(() => browser.close());
  for (const [name, picture] of Object.entries(all_pictures)) {
    for (const width of [390, 1000]) {
      const page = await browser.newPage({ viewport: { width, height: 800 } });
      await page.route(/fonts\.(googleapis|gstatic)\.com/, route => route.abort());
      const data = JSON.stringify(picture).replace(/</g, '\\u003c');
      await page.setContent(page_html.replace(DATA_BLOCK, (_, open, close) => open + data + close));
      const shown = (await page.innerText('body')).toLowerCase();
      for (const { label } of [...Object.values(picture.nodes), ...picture.links]) {
        assert.ok(shown.includes(label.toLowerCase()), `${name} at ${width} shows ${label}`);
      }
      for (const { detail } of Object.values(picture.nodes)) assert.ok(!detail || shown.includes(detail.toLowerCase()), `${name} at ${width} shows ${detail}`);
      if (picture.map) assert.ok(await page.locator('.users').count(), `${name} at ${width} draws a map`);
      const part_text = picture.also ? await page.innerText(picture.within) : '';
      for (const words of picture.also ?? []) assert.ok(part_text.includes(words), `${name} at ${width} shows ${words}`);
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), `${name} at ${width}`);
      await page.close();
    }
  }
});
