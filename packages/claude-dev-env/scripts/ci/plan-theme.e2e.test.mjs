import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { setTimeout as sleep } from 'node:timers/promises';

import { chromium } from 'playwright';

const ALL_PLUGIN_FILES = ['examples/scheduled-send.html', 'runtime/htmlplan.css', 'runtime/htmlplan.js'];
const KIT_NAME_BY_PLAN_NAME = { paper: 'paper', card: 'surface', sunk: 'sunk', ink: 'ink', line: 'line', band: 'band', accent: 'accent', 'accent-soft': 'accent-wash', amber: 'you', red: 'stuck', green: 'done', purple: 'idle' };
const ALL_VIEWPORTS = [{ width: 1280, height: 720 }, { width: 390, height: 844 }];
const FLOW_DIAGRAM = '<doc-flow><script type="text/plain">\nsaved -> sent : at the set time\nsent -> kept\n</script></doc-flow><doc-machine graph name="job"><script type="text/plain">\nmachine job initial saved\nstate saved\nstate sent final\nsaved -due-> sent\n</script></doc-machine>';
const template = name => readFileSync(new URL(`../../docs/templates/${name}`, import.meta.url), 'utf8');
const PINNED_COMMIT = /checkout ([0-9a-f]{40})/.exec(template('html-plan/README.md'))[1];
const PLUGIN_SOURCE = `https://raw.githubusercontent.com/anthropics/claude-plugins-community/${PINNED_COMMIT}/html-plan/skills/html-plan/`;
const ALL_RETRY_WAITS_MS = [2000, 8000, 20000, 30000];
const download = async (name, retry = 0) => {
  const reply = await fetch(PLUGIN_SOURCE + name, { signal: AbortSignal.timeout(30000) });
  if (reply.ok) return reply.text();
  const is_temporary = reply.status === 429 || reply.status >= 500;
  if (!is_temporary || retry === ALL_RETRY_WAITS_MS.length) throw new Error(`${name}: HTTP ${reply.status}`);
  await sleep(ALL_RETRY_WAITS_MS[retry]);
  return download(name, retry + 1);
};

const readColors = names => {
  const page_color = [document.documentElement, document.body].map(node => getComputedStyle(node).backgroundColor).find(color => color !== 'rgba(0, 0, 0, 0)');
  return [page_color, getComputedStyle(document.body).color, ...names.map(name => {
    const swatch = document.body.appendChild(document.createElement('i'));
    swatch.style.color = `var(--${name})`;
    const { color } = getComputedStyle(swatch);
    swatch.remove();
    return color;
  })];
};

const findHardToRead = () => {
  for (const kind of ['', 'nw-cmark', 'lost']) document.body.insertAdjacentHTML('beforeend', `<button class="nw-pin-dot ${kind}">1</button>`);
  document.body.insertAdjacentHTML('beforeend', '<div class="mk-frame browser"><div class="mk-bar"><span class="url">plan.test</span></div></div><div class="mk-frame desktop"><div class="mk-bar"><span>Scheduled</span></div></div>');
  document.body.insertAdjacentHTML('beforeend', '<div class="c-body"><table><tbody><tr class="rem"><td class="ln">12</td><td class="src">gone</td></tr></tbody></table></div><div class="sc-ent gone"><h5>Old entity<small>removed</small></h5></div><div class="card drop">Dropped card</div>');
  const channels = color => color.match(/[\d.]+/g).map(Number);
  const luminance = color => channels(color).slice(0, 3).map(part => part / 255).map(part => (part <= 0.04045 ? part / 12.92 : ((part + 0.055) / 1.055) ** 2.4)).reduce((sum, part, index) => sum + part * [0.2126, 0.7152, 0.0722][index], 0);
  const backgroundOf = node => {
    for (let host = node; host; host = host.parentElement) {
      const { backgroundColor } = getComputedStyle(host);
      if ((channels(backgroundColor)[3] ?? 1) === 1) return backgroundColor;
    }
    return 'rgb(255, 255, 255)';
  };
  const paintUnder = node => {
    node.scrollIntoView({ block: 'center', inline: 'center' });
    const box = node.getBoundingClientRect();
    const under = document.elementsFromPoint(box.x + 2, box.y + box.height / 2).find(shape => shape.matches('rect, circle, ellipse, polygon, path') && getComputedStyle(shape).fill.startsWith('rgb(') && Number(getComputedStyle(shape).fillOpacity) === 1);
    return under ? getComputedStyle(under).fill : backgroundOf(node.closest('svg').parentElement);
  };
  const all_problems = new Set();
  const opacityOf = node => (node ? Number(getComputedStyle(node).opacity) * opacityOf(node.parentElement) : 1);
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const host = walker.currentNode.parentElement;
    if (!walker.currentNode.data.trim() || !host.checkVisibility() || host.closest('script, style')) continue;
    const drawing = host.closest('svg');
    const { color, fill, fontSize } = getComputedStyle(host);
    const size = parseFloat(fontSize) * (drawing ? host.closest('text').getScreenCTM().a : 1);
    const behind = drawing ? paintUnder(host) : backgroundOf(host);
    const alpha = opacityOf(host);
    const seen = channels(drawing ? fill : color).slice(0, 3).map((part, index) => part * alpha + channels(behind)[index] * (1 - alpha));
    const [light, dark] = [luminance(`rgb(${seen.join()})`), luminance(behind)].sort((a, b) => b - a);
    const contrast = (light + 0.05) / (dark + 0.05);
    const is_too_small = size < 15.95 && !host.closest('svg.machine');
    if (is_too_small || contrast < 7) all_problems.add(`${host.tagName} "${walker.currentNode.data.trim()}": ${size.toFixed(1)}px, ${contrast.toFixed(1)}:1`);
  }
  return [...all_problems];
};

test('should keep the plugin\'s example plan readable in the kit\'s fallback fonts, with font requests blocked on purpose', async context => {
  const browser = await chromium.launch({ channel: process.env.AGENT_STATUS_BROWSER_CHANNEL ?? 'chrome' }).catch(error => {
    if (process.env.CI) throw error;
    return null;
  });
  if (!browser) return context.skip('no Chrome on this machine; CI runs this test with Chrome');
  context.after(() => browser.close());
  const page = await browser.newPage();
  const all_errors = [];
  page.on('console', message => message.type() === 'error' && all_errors.push(message.text()));
  page.on('pageerror', error => all_errors.push(error.message));
  const all_plugin_texts = await Promise.all(ALL_PLUGIN_FILES.map(name => download(name))).catch(error => {
    if (process.env.CI) throw error;
    return null;
  });
  if (!all_plugin_texts) return context.skip('the pinned plugin files did not download; CI requires them');
  const [example_page, ...all_runtime_texts] = all_plugin_texts;
  const all_served_texts = [example_page.replace('</doc-plan>', `${FLOW_DIAGRAM}</doc-plan>`), ...all_runtime_texts];
  const all_served_addresses = ALL_PLUGIN_FILES.map(name => `https://plan.test/${name}`);
  await page.route('**/*', route => {
    const found = all_served_addresses.indexOf(route.request().url());
    if (found < 0) return route.abort();
    const content_type = ['text/html', 'text/css', 'text/javascript'][found];
    return route.fulfill({ contentType: content_type, body: all_served_texts[found] });
  });
  const all_paints = new Set();
  const all_choices = [['light', ''], ['dark', ''], ['light', 'dark'], ['dark', 'light']];
  for (const [viewport, [scheme, theme]] of ALL_VIEWPORTS.flatMap(viewport => all_choices.map(choice => [viewport, choice]))) {
    const name = `${viewport.width}px, ${scheme} system, ${theme || 'no'} choice`;
    await page.setViewportSize(viewport);
    const setTheme = () => page.evaluate(choice => { if (choice) document.documentElement.dataset.theme = choice; }, theme);
    await page.emulateMedia({ colorScheme: scheme });
    await page.setContent(`<!doctype html><style>${readFileSync(new URL('../../.agents/skills/_shared/board/kit.css', import.meta.url), 'utf8')}</style>`);
    await setTheme();
    const kit_colors = await page.evaluate(readColors, Object.values(KIT_NAME_BY_PLAN_NAME));

    await page.goto(all_served_addresses[0]);
    await page.addStyleTag({ content: template('html-plan/house.css') });
    await setTheme();
    await page.locator('.nw-respond').waitFor();
    await page.locator('svg.flow text').first().waitFor();
    await page.evaluate(() => { for (let row; (row = document.querySelector('doc-claim:not(.open) > .pl-row'));) row.click(); });
    await page.locator('.mc-kind').waitFor();
    await page.evaluate(() => Promise.all(document.getAnimations().filter(motion => motion.effect.getTiming().iterations !== Infinity).map(motion => motion.finished)));
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth), `${name}: no horizontal scroll`);
    assert.deepEqual(await page.evaluate(readColors, Object.keys(KIT_NAME_BY_PLAN_NAME)), kit_colors, name);
    assert.deepEqual(await page.evaluate(findHardToRead), [], name);
    assert.deepEqual(all_errors, [], name);
    all_paints.add(kit_colors.join());
  }
  assert.equal(all_paints.size, 2);
});
