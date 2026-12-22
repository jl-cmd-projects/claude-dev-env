import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import { chromium } from 'playwright';

const template = name => readFileSync(new URL(`../../docs/templates/${name}`, import.meta.url), 'utf8');
const KIT_NAME_BY_PLAN_NAME = { paper: 'paper', card: 'surface', sunk: 'sunk', ink: 'ink', line: 'line', band: 'band', accent: 'accent', 'accent-soft': 'accent-wash', amber: 'you', red: 'stuck', green: 'done', purple: 'idle' };
const plugin_colors = Object.keys(KIT_NAME_BY_PLAN_NAME).map(name => `--${name}: magenta;`).join(' ');
const plugin_css = process.env.HTML_PLAN_STYLESHEET ? readFileSync(process.env.HTML_PLAN_STYLESHEET, 'utf8') : `:root { ${plugin_colors} } @media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) { ${plugin_colors} } } :root[data-theme="dark"] { ${plugin_colors} } body { background: var(--paper); color: var(--ink); }`;

test('should paint a plan page in the kit colors in every theme', async context => {
  const browser = await chromium.launch({ channel: process.env.AGENT_STATUS_BROWSER_CHANNEL ?? 'chrome' }).catch(error => {
    if (process.env.CI) throw error;
    return null;
  });
  if (!browser) return context.skip('no Chrome on this machine; CI runs this test with Chrome');
  context.after(() => browser.close());

  const page = await browser.newPage();
  const colorsOf = async (all_sheets, all_names, scheme, theme) => {
    await page.emulateMedia({ colorScheme: scheme });
    await page.setContent(`<!doctype html><html${theme ? ` data-theme="${theme}"` : ''}><head>${all_sheets.map(css => `<style>${css}</style>`).join('')}</head><body><h1>Plan</h1></body></html>`);
    return page.evaluate(names => {
      const body = getComputedStyle(document.body);
      const painted = [document.documentElement, document.body].map(node => getComputedStyle(node).backgroundColor).find(color => color !== 'rgba(0, 0, 0, 0)');
      return [painted, body.color, ...names.map(name => {
        const swatch = document.body.appendChild(document.createElement('i'));
        swatch.style.color = `var(--${name})`;
        return getComputedStyle(swatch).color;
      })];
    }, all_names);
  };

  const all_paints = new Set();
  for (const [scheme, theme] of [['light', ''], ['dark', ''], ['light', 'dark'], ['dark', 'light']]) {
    const plan_colors = await colorsOf([plugin_css, template('html-plan/house.css')], Object.keys(KIT_NAME_BY_PLAN_NAME), scheme, theme);
    const kit_colors = await colorsOf([template('artifact-page/kit.css')], Object.values(KIT_NAME_BY_PLAN_NAME), scheme, theme);
    assert.deepEqual(plan_colors, kit_colors, `${scheme} system, ${theme || 'no'} choice`);
    all_paints.add(plan_colors.join());
  }
  assert.equal(all_paints.size, 2);
});
