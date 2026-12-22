import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import { chromium } from 'playwright';

const ALL_PLUGIN_FILES = ['examples/scheduled-send.html', 'runtime/htmlplan.css', 'runtime/htmlplan.js'];
const KIT_NAME_BY_PLAN_NAME = { paper: 'paper', card: 'surface', sunk: 'sunk', ink: 'ink', line: 'line', band: 'band', accent: 'accent', 'accent-soft': 'accent-wash', amber: 'you', red: 'stuck', green: 'done', purple: 'idle' };
const template = name => readFileSync(new URL(`../../docs/templates/${name}`, import.meta.url), 'utf8');
const PLUGIN_PIN = /checkout ([0-9a-f]{40})/.exec(template('html-plan/README.md'))[1];
const PLUGIN_ADDRESS = `https://raw.githubusercontent.com/anthropics/claude-plugins-community/${PLUGIN_PIN}/html-plan/skills/html-plan/`;

const fetchPluginFile = async name => {
  const reply = await fetch(PLUGIN_ADDRESS + name, { signal: AbortSignal.timeout(20000) });
  assert.equal(reply.ok, true, `${name}: ${reply.status}`);
  return reply.text();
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
  document.body.insertAdjacentHTML('beforeend', '<div class="mk-frame browser"><div class="mk-bar"><span class="url">plan.test</span></div></div>');
  const channels = color => color.match(/[\d.]+/g).map(Number);
  const luminance = color => channels(color).slice(0, 3).map(part => part / 255).map(part => (part <= 0.04045 ? part / 12.92 : ((part + 0.055) / 1.055) ** 2.4)).reduce((sum, part, index) => sum + part * [0.2126, 0.7152, 0.0722][index], 0);
  const backgroundOf = node => {
    for (let host = node; host; host = host.parentElement) {
      const { backgroundColor } = getComputedStyle(host);
      if ((channels(backgroundColor)[3] ?? 1) === 1) return backgroundColor;
    }
    return 'rgb(255, 255, 255)';
  };
  const all_problems = new Set();
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const host = walker.currentNode.parentElement;
    if (!walker.currentNode.data.trim() || !host.checkVisibility() || host.closest('svg, script, style')) continue;
    const { color, fontSize } = getComputedStyle(host);
    const [light, dark] = [luminance(color), luminance(backgroundOf(host))].sort((a, b) => b - a);
    const contrast = (light + 0.05) / (dark + 0.05);
    if (parseFloat(fontSize) < 16 || contrast < 7) all_problems.add(`${host.tagName} .${host.className}: ${fontSize}, ${contrast.toFixed(1)}:1`);
  }
  return [...all_problems];
};

test('should give the plugin\'s own example plan the kit colors and readable text in every theme', async context => {
  const browser = await chromium.launch({ channel: process.env.AGENT_STATUS_BROWSER_CHANNEL ?? 'chrome' }).catch(error => {
    if (process.env.CI) throw error;
    return null;
  });
  if (!browser) return context.skip('no Chrome on this machine; CI runs this test with Chrome');
  context.after(() => browser.close());
  const all_plugin_texts = await Promise.all(ALL_PLUGIN_FILES.map(fetchPluginFile)).catch(error => {
    if (process.env.CI) throw error;
    return null;
  });
  if (!all_plugin_texts) return context.skip('the pinned plugin cannot be fetched here; CI fetches it');

  const page = await browser.newPage();
  await page.route('**/*', route => {
    const found = ALL_PLUGIN_FILES.findIndex(name => route.request().url().endsWith(name));
    if (found < 0) return route.abort();
    const content_type = ['text/html', 'text/css', 'text/javascript'][found];
    return route.fulfill({ contentType: content_type, body: all_plugin_texts[found] });
  });
  const all_paints = new Set();
  for (const [scheme, theme] of [['light', ''], ['dark', ''], ['light', 'dark'], ['dark', 'light']]) {
    const name = `${scheme} system, ${theme || 'no'} choice`;
    const setTheme = () => page.evaluate(choice => { if (choice) document.documentElement.dataset.theme = choice; }, theme);
    await page.emulateMedia({ colorScheme: scheme });
    await page.setContent(`<!doctype html><style>${template('artifact-page/kit.css')}</style>`);
    await setTheme();
    const kit_colors = await page.evaluate(readColors, Object.values(KIT_NAME_BY_PLAN_NAME));

    await page.goto(`https://plan.test/${ALL_PLUGIN_FILES[0]}`);
    await page.addStyleTag({ content: template('html-plan/house.css') });
    await setTheme();
    await page.locator('.nw-respond').waitFor();
    assert.deepEqual(await page.evaluate(readColors, Object.keys(KIT_NAME_BY_PLAN_NAME)), kit_colors, name);
    assert.deepEqual(await page.evaluate(findHardToRead), [], name);
    all_paints.add(kit_colors.join());
  }
  assert.equal(all_paints.size, 2);
});
