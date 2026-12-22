import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import { chromium } from 'playwright';

const KIT_NAME_BY_PLAN_NAME = { paper: 'paper', card: 'surface', sunk: 'sunk', ink: 'ink', line: 'line', band: 'band', accent: 'accent', 'accent-soft': 'accent-wash', amber: 'you', red: 'stuck', green: 'done', purple: 'idle' };
const ALL_VIEWPORTS = [{ width: 1280, height: 720 }, { width: 390, height: 844 }];
const template = name => readFileSync(new URL(`../../docs/templates/${name}`, import.meta.url), 'utf8');

const PLAN_DARK_TOKENS = '--paper:#262624;--card:#30302e;--sunk:#1f1e1d;--ink:#faf9f5;--ink-2:#c2c0b6;--ink-3:#9c9a92;--line:rgba(222,220,209,.15);--line-2:rgba(222,220,209,.08);--accent:#d97757;--accent-soft:#46302a;--green:#6fb37a;--green-soft:#26372a;--amber:#d9a441;--amber-soft:#3d331f;--red:#e5776e;--red-soft:#432725;--blue:#7aa7e0;--blue-soft:#25313f;--purple:#a990e0;--purple-soft:#322a45';
const PLAN_STYLE = `
:root{--paper:#faf9f5;--card:#fff;--sunk:#f0eee6;--ink:#141413;--ink-2:#3d3d3a;--ink-3:#73726c;--line:rgba(31,30,29,.15);--line-2:rgba(31,30,29,.08);--accent:#c6613f;--accent-soft:#f6e7df;--green:#2c7a39;--green-soft:#e2efdf;--amber:#946410;--amber-soft:#f4ead2;--red:#b3261e;--red-soft:#f7dfdc;--blue:#2a69b8;--blue-soft:#dde8f5;--purple:#6f4bb8;--purple-soft:#e8e1f5;--mono:ui-monospace,monospace;--sans:system-ui,sans-serif;color-scheme:light dark}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){${PLAN_DARK_TOKENS}}}
:root[data-theme="dark"]{${PLAN_DARK_TOKENS}}
body{margin:0;background:var(--paper);color:var(--ink)}
.mk-frame{background:#fff;color:#111}
.mk-frame.browser .mk-bar{background:#ebe8e2}
.mk-frame.browser .mk-bar .url{background:#fff;font:12px/18px var(--mono);color:#777}
.mk-frame.desktop .mk-bar{background:#e4e0d8;font:12px var(--sans);color:#555}
.mk-frame.terminal{background:#17161a;color:#e6e3dc}
.mk-frame.terminal .mk-bar{background:#232128;font:12px var(--mono);color:#8a8790}
.mc-say{background:var(--ink);color:var(--paper);font:14px/1.45 var(--sans)}
.mc-say .now{font:600 12px/1 var(--sans);color:var(--accent)}
.mc-kind{font-size:12px;background:var(--green);color:#fff}
.cl-tg,.tr-guide{color:var(--line)}
.cl-loc{color:var(--ink-3);font-size:12px;opacity:.85}
.nw-bar .nw-respond{font:550 14px/1 var(--sans);background:var(--ink);color:var(--paper)}
.nw-bar .nw-respond .n,.nw-bar .nw-next{font:550 12px var(--sans);background:var(--accent);color:#fff}
.nw-bar .nw-respond .n.ok{background:var(--green)}
.nw-pin-dot{background:var(--accent);color:#fff;font-family:var(--mono)}
.nw-pin-dot.nw-cmark{background:var(--ink)}
.nw-pin-dot.lost{background:var(--ink-3)}
.mc-ev[disabled]{color:var(--ink-3);opacity:.6}
.c-body{font:12px/1.6 var(--mono)}
.c-body td.ln{color:var(--ink-3);background:var(--card)}
.c-body tr.rem td{background:var(--red-soft)}
.c-body tr.rem td.ln{color:var(--red);opacity:.7}
.card{background:var(--card)}
.card.drop{opacity:.6}
.sc-ent{background:var(--card)}
.sc-ent.gone{opacity:.75}
.sc-ent h5{font:600 13px/1.3 var(--sans);background:var(--ink);color:var(--paper)}
.sc-ent.gone h5{background:var(--red)}
.sc-ent h5 small{color:inherit;opacity:.7;font:12px var(--mono)}
svg.flow{max-width:100%}
svg.flow rect{fill:var(--card)}
svg.flow text{fill:var(--ink);font:12px var(--sans)}`;
const PLAN_BODY = `
<h1>Scheduled send</h1>
<doc-claim data-l="1"><div class="pl-row"><p class="pl-claim">A message waits for its time</p></div></doc-claim>
<div class="mk-frame browser"><div class="mk-bar"><span class="url">plan.test</span></div></div>
<div class="mk-frame desktop"><div class="mk-bar"><span>Scheduled</span></div></div>
<div class="mk-frame terminal"><div class="mk-bar"><span>zsh</span></div></div>
<div class="mc-say"><span class="now">now</span>The job is saved</div>
<span class="mc-kind">state machine</span> <span class="cl-tg">├─</span> <span class="tr-guide">└─</span> <span class="cl-loc">send.py</span>
<div class="nw-bar"><button class="nw-respond">Respond <span class="n">2</span> <span class="n ok">0</span></button><button class="nw-next">Next</button></div>
<button class="nw-pin-dot">1</button><button class="nw-pin-dot nw-cmark">2</button><button class="nw-pin-dot lost">3</button>
<button class="mc-ev" disabled>due</button>
<div class="c-body"><table><tbody><tr class="rem"><td class="ln">12</td><td class="src">gone</td></tr></tbody></table></div>
<div class="sc-ent gone"><h5>Old entity<small>removed</small></h5></div>
<div class="card drop">Dropped card</div>
<svg class="nw flow" width="300" height="60" viewBox="0 0 300 60"><rect x="4" y="4" width="200" height="50"></rect><text x="20" y="34">saved to sent</text></svg>`;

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
  const opacityOf = node => (node ? Number(getComputedStyle(node).opacity) * opacityOf(node.parentElement) : 1);
  const all_problems = new Set();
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
    if (size < 15.95 || contrast < 7) all_problems.add(`${host.tagName} "${walker.currentNode.data.trim()}": ${size.toFixed(1)}px, ${contrast.toFixed(1)}:1`);
  }
  return [...all_problems];
};

test('should give a plan page the kit colors and readable text in every theme', async context => {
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
  await page.route('**/*', route => route.abort());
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

    await page.setContent(`<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><style>${PLAN_STYLE}</style><style>${template('html-plan/house.css')}</style><body>${PLAN_BODY}</body>`);
    await setTheme();
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth), `${name}: no horizontal scroll`);
    assert.deepEqual(await page.evaluate(readColors, Object.keys(KIT_NAME_BY_PLAN_NAME)), kit_colors, name);
    assert.deepEqual(await page.evaluate(findHardToRead), [], name);
    assert.deepEqual(all_errors, [], name);
    all_paints.add(kit_colors.join());
  }
  assert.equal(all_paints.size, 2);
});
