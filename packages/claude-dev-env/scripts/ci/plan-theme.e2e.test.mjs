import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import { chromium } from 'playwright';

const ALL_PLUGIN_FILES = ['examples/scheduled-send.html', 'runtime/htmlplan.css', 'runtime/htmlplan.js'];
const KIT_NAME_BY_PLAN_NAME = { paper: 'paper', card: 'surface', sunk: 'sunk', ink: 'ink', line: 'line', band: 'band', accent: 'accent', 'accent-soft': 'accent-wash', amber: 'you', red: 'stuck', green: 'done', purple: 'idle' };
const ALL_VIEWPORTS = [{ width: 1280, height: 720 }, { width: 390, height: 844 }];
const FLOW_DIAGRAM = '<doc-flow><script type="text/plain">\nsaved -> sent : at the set time\nsent -> kept\n</script></doc-flow><doc-machine graph name="job"><script type="text/plain">\nmachine job initial saved\nstate saved\nstate sent final\nsaved -due-> sent\n</script></doc-machine>';
const template = name => readFileSync(new URL(`../../docs/templates/${name}`, import.meta.url), 'utf8');
const FONT_SHEET = /href="(https:\/\/fonts\.googleapis\.com\/[^"]+)"/.exec(template('html-plan/README.md'))[1];
const FONT_HOST = /^https:\/\/fonts\.(googleapis|gstatic)\.com\//;
const ALL_DOCUMENTED_FONTS = ['IBM Plex Mono', 'IBM Plex Sans', 'Newsreader'];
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
  document.body.insertAdjacentHTML('beforeend', '<div class="mk-frame browser"><div class="mk-bar"><span class="url">plan.test</span></div></div><div class="mk-frame desktop"><div class="mk-bar"><span>Scheduled</span></div></div>');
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
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const host = walker.currentNode.parentElement;
    if (!walker.currentNode.data.trim() || !host.checkVisibility() || host.closest('script, style')) continue;
    const drawing = host.closest('svg');
    const { color, fill, fontSize } = getComputedStyle(host);
    const size = parseFloat(fontSize) * (drawing ? host.closest('text').getScreenCTM().a : 1);
    const [light, dark] = [luminance(drawing ? fill : color), luminance(drawing ? paintUnder(host) : backgroundOf(host))].sort((a, b) => b - a);
    const contrast = (light + 0.05) / (dark + 0.05);
    const is_too_small = size < 15.95 && !host.closest('doc-machine');
    if (is_too_small || contrast < 7) all_problems.add(`${host.tagName} "${walker.currentNode.data.trim()}": ${size.toFixed(1)}px, ${contrast.toFixed(1)}:1`);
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
  const fetchFont = async (address, agent) => {
    const reply = await fetch(address, { headers: { 'user-agent': agent }, signal: AbortSignal.timeout(20000) });
    assert.equal(reply.ok, true, `${address}: ${reply.status}`);
    return { contentType: reply.headers.get('content-type'), headers: { 'access-control-allow-origin': '*' }, body: Buffer.from(await reply.arrayBuffer()) };
  };
  const all_fonts_by_address = new Map();
  const all_errors = [];
  page.on('console', message => message.type() === 'error' && all_errors.push(message.text()));
  page.on('pageerror', error => all_errors.push(error.message));
  const [example_page, ...all_runtime_texts] = all_plugin_texts;
  const all_served_texts = [example_page.replace('</doc-plan>', `${FLOW_DIAGRAM}</doc-plan>`), ...all_runtime_texts];
  await page.route('**/*', async route => {
    const address = route.request().url();
    if (FONT_HOST.test(address)) {
      if (!all_fonts_by_address.has(address)) all_fonts_by_address.set(address, fetchFont(address, route.request().headers()['user-agent']));
      return route.fulfill(await all_fonts_by_address.get(address));
    }
    const found = ALL_PLUGIN_FILES.findIndex(name => route.request().url().endsWith(name));
    if (found < 0) return route.fulfill({ body: '' });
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
    await page.setContent(`<!doctype html><style>${template('artifact-page/kit.css')}</style>`);
    await setTheme();
    const kit_colors = await page.evaluate(readColors, Object.values(KIT_NAME_BY_PLAN_NAME));

    await page.goto(`https://plan.test/${ALL_PLUGIN_FILES[0]}`);
    await page.addStyleTag({ url: FONT_SHEET });
    await page.addStyleTag({ content: template('html-plan/house.css') });
    await setTheme();
    await page.locator('.nw-respond').waitFor();
    await page.locator('svg.flow text').first().waitFor();
    await page.evaluate(() => { for (let row; (row = document.querySelector('doc-claim:not(.open) > .pl-row'));) row.click(); });
    await page.locator('.mc-kind').waitFor();
    const all_loaded_fonts = await page.evaluate(async () => { await document.fonts.ready; return [...document.fonts].filter(font => font.status === 'loaded').map(font => font.family.replaceAll('"', '')); });
    assert.deepEqual(ALL_DOCUMENTED_FONTS.filter(family => !all_loaded_fonts.includes(family)), [], `${name}: documented fonts not loaded`);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth), `${name}: no horizontal scroll`);
    assert.deepEqual(await page.evaluate(readColors, Object.keys(KIT_NAME_BY_PLAN_NAME)), kit_colors, name);
    assert.deepEqual(await page.evaluate(findHardToRead), [], name);
    assert.deepEqual(all_errors, [], name);
    all_paints.add(kit_colors.join());
  }
  assert.equal(all_paints.size, 2);
});
