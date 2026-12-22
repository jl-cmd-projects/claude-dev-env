import assert from 'node:assert/strict';
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';

import { chromium } from 'playwright';

import { buildPage } from './build_page.mjs';

const now_ms = Date.parse('2026-12-18T22:50:00.000Z');
const minutes_ago = count => new Date(now_ms - count * 60_000).toISOString();
const screens_directory = process.env.WORK_BOARD_SCREENS_DIR;
const is_switched_off = (process.env.CI_TESTS_DISABLED ?? '').split(/[\s,]+/).includes('work-board-layout');
const all_viewports = [
    { name: 'desktop', width: 1280, height: 800, is_phone: false },
    { name: 'phone-390', width: 390, height: 844, is_phone: true },
    { name: 'phone-360', width: 360, height: 740, is_phone: true },
];
const longest = 'A thread title that runs to the longest length a collector is likely to write, naming the pull request and what it changes in plain words for the reader';

const thread = (title, state, minutes, extra = {}) => ({ kind: 'thread', title, state, last_activity_at: minutes_ago(minutes), ...extra });
const working_board = {
    schema: 'work-board/1', title: 'Every channel', updater: 'Board collector', updated_at: minutes_ago(1), heartbeat_seconds: 300, quiet_seconds: 300,
    channels: {
        chan_ci: { position: 0, name: 'Build speed', focus: 'Make the nightly build ten times faster.', items: {
            cmsg_run: thread('Timing run for every test shard', 'working', 2, { stands: 'Timed 72 of 100 shards so far.' }),
            cmsg_page: thread('Status page wording', 'working', 1, { stands: 'Rewriting the time units in full words.' }),
            cmsg_old: thread('Labeler split', 'done', 900),
        } },
        chan_mods: { position: 1, name: 'CI', items: { cmsg_theme: thread('Fix', 'working', 3) } },
        chan_empty: { position: 2, name: 'Amazon sync', items: {} },
    },
};
const attention_board = {
    ...working_board,
    channels: {
        ...working_board.channels,
        chan_ask: { position: 3, name: 'Correction queue with a long channel name for wrapping', items: {
            cmsg_waiting: thread(longest, 'waiting', 4, { needs: 'Pick which of the two plans to run first, the smaller one or the one that also renames the suite.' }),
            cmsg_review: thread('Order history tests', 'review', 600, { needs: 'Look over the finished tests.' }),
            cmsg_hush: thread('Watchdog rebuild', 'working', 14),
            u0a1b2c3d: { kind: 'task', title: 'Sum up the export round', state: 'failed', needs: 'It stopped and needs a restart.' },
        } },
    },
};
const all_cases = [
    ['working', working_board],
    ['attention', attention_board],
    ['attention', attention_board, 0, true],
    ['stale', attention_board, 12],
    ['invalid', { ...working_board, updated_at: '2026-12-19T09:00:00Z' }],
    ['quiet', { ...working_board, channels: { chan_ci: { ...working_board.channels.chan_ci, items: { cmsg_old: thread('Labeler split', 'done', 900) } } } }],
    ['empty', null],
];

const LAMP_WORDS = { working: 'All moving', attention: '3 items need you', stale: 'Not updating', invalid: 'Cannot trust this data', quiet: 'Nothing running', empty: 'Waiting for the first update' };

function measureLayout() {
    const viewport_width = document.documentElement.clientWidth;
    const all_offenders = [...document.querySelectorAll('body *')].filter(element => {
        const box = element.getBoundingClientRect();
        if (!box.width || !box.height || element.closest('details:not([open])') && element.tagName !== 'SUMMARY') return false;
        const is_clipped = getComputedStyle(element).display !== 'inline' && element.scrollWidth > Math.ceil(box.width) + 1 && getComputedStyle(element).overflowX === 'visible';
        return box.left < -0.5 || box.right > viewport_width + 0.5 || is_clipped;
    }).map(element => `${element.tagName.toLowerCase()}#${element.id || ''}.${element.className || ''}`);
    const topOf = id => { const node = document.getElementById(id); return node && !node.hidden ? node.getBoundingClientRect().top : null; };
    const all_small_targets = [...document.querySelectorAll('body a, body summary, body button')].filter(element => {
        const box = element.getBoundingClientRect();
        return box.width && (box.height < 44 || box.width < 44);
    }).map(element => element.textContent.trim());
    const all_unlinked_rows = [...document.querySelectorAll('main .rows li')].filter(row => !row.querySelector('a[href]')).map(row => row.textContent.trim());
    return {
        all_unlinked_rows, status: document.body.dataset.status, scroll_width: document.documentElement.scrollWidth, viewport_width, viewport_height: innerHeight,
        all_offenders, all_small_targets, needs_top: topOf('urgent'), alert_top: topOf('alert'), tally_bottom: document.getElementById('figures').getBoundingClientRect().bottom,
        lamp_text: document.getElementById('headline').textContent,
    };
}

test('the board lays out cleanly at desktop and phone sizes in every state', { skip: is_switched_off && 'CI_TESTS_DISABLED lists work-board-layout' }, async () => {
    const browser = await chromium.launch({ channel: process.env.WORK_BOARD_BROWSER_CHANNEL ?? 'chrome' });
    if (screens_directory) mkdirSync(screens_directory, { recursive: true });
    try {
        for (const viewport of all_viewports) {
            for (const [case_name, board, minutes_later = 0, can_close = false] of all_cases) {
                const page = await browser.newPage({ viewport: { width: viewport.width, height: viewport.height }, hasTouch: viewport.is_phone, isMobile: viewport.is_phone, reducedMotion: 'reduce' });
                const all_page_errors = [];
                page.on('pageerror', error => all_page_errors.push(error.message));
                await page.clock.setFixedTime(new Date(now_ms + minutes_later * 60_000));
                if (can_close) await page.addInitScript(() => { window.claude = { use: async name => (name === 'comments' ? { canSendToClaude: async () => 'available' } : null) }; });
                await page.route(/fonts\.(googleapis|gstatic)\.com/, route => route.abort());
                const page_html = buildPage({ title: 'Every channel', state: board });
                await page.route('https://board.test/', route => route.fulfill({ contentType: 'text/html', body: page_html }));
                await page.goto('https://board.test/', { waitUntil: 'load' });
                await page.evaluate(() => document.fonts.ready);
                await page.evaluate(() => document.querySelectorAll('main details').forEach(details => { details.open = true; }));
                if (can_close) await page.waitForSelector('button[data-action="close"]');
                const layout = await page.evaluate(measureLayout);
                const where = `${viewport.name} ${case_name}${can_close ? ' with close buttons' : ''}`;
                assert.deepEqual(all_page_errors, [], `${where}: the page threw while drawing`);
                assert.equal(layout.status, case_name, where);
                assert.equal(layout.lamp_text, LAMP_WORDS[case_name], where);
                assert.ok(layout.scroll_width <= layout.viewport_width, `${where}: page scrolls sideways (${layout.scroll_width} > ${layout.viewport_width})`);
                assert.deepEqual(layout.all_offenders, [], `${where}: text overflows or leaves the screen`);
                assert.deepEqual(layout.all_unlinked_rows, [], `${where}: a row has no link`);
                assert.ok(layout.tally_bottom <= layout.viewport_height, `${where}: the counts are below the first screen`);
                if (case_name === 'attention') assert.ok(layout.needs_top !== null && layout.needs_top < layout.viewport_height - 60, `${where}: the waiting-on-you list does not start on the first screen`);
                if (case_name === 'stale' || case_name === 'invalid') assert.ok(layout.alert_top !== null && layout.alert_top < layout.viewport_height / 2, `${where}: the alert is not near the top`);
                if (case_name === 'quiet') assert.match(await page.innerText('#rest'), /Make the nightly build ten times faster\./, `${where}: a channel with nothing open lost its focus`);
                if (viewport.is_phone) assert.deepEqual(layout.all_small_targets, [], `${where}: tap targets under 44 pixels`);
                if (screens_directory) await page.screenshot({ path: join(screens_directory, `${viewport.name}-${case_name}${can_close ? "-close" : ""}.png`), fullPage: true });
                await page.close();
            }
        }
    } finally {
        await browser.close();
    }
});

const openBoardPage = async (browser, options) => {
    const page = await browser.newPage(options);
    await page.route(/fonts\.(googleapis|gstatic)\.com/, route => route.abort());
    return page;
};

test('should say how long an item has waited and how overdue the board is', { skip: is_switched_off && 'CI_TESTS_DISABLED lists work-board-layout' }, async context => {
    const browser = await chromium.launch({ channel: process.env.WORK_BOARD_BROWSER_CHANNEL ?? 'chrome' });
    context.after(() => browser.close());
    const page = await openBoardPage(browser, { timezoneId: 'UTC', locale: 'en-US' });
    const readBoard = async minutes_later => {
        await page.clock.setFixedTime(new Date(now_ms + minutes_later * 60_000));
        await page.setContent(buildPage({ title: 'Every channel', state: attention_board }), { waitUntil: 'load' });
        return (await page.innerText('main')).replace(/\s+/g, ' ');
    };
    assert.match(await readBoard(0), /Order history tests .*?Needs your review, last activity 10 hours ago/);
    assert.match(await page.innerText('#urgent'), /Needs your answer, last activity/);
    assert.match(await readBoard(12), /The next update was due by \d+:\d\d [AP]M, so it is overdue by 8 minutes\./);
});

test('should keep the focused link and an open list while the last activity times move on', { skip: is_switched_off && 'CI_TESTS_DISABLED lists work-board-layout' }, async context => {
    const browser = await chromium.launch({ channel: process.env.WORK_BOARD_BROWSER_CHANNEL ?? 'chrome' });
    context.after(() => browser.close());
    const page = await openBoardPage(browser);
    await page.clock.install({ time: new Date(now_ms) });
    await page.setContent(buildPage({ title: 'Every channel', state: attention_board }), { waitUntil: 'load' });
    assert.match(await page.innerText('#urgent'), /last activity 10 hours ago/);
    await page.locator('#urgent a').first().focus();
    await page.locator('#rest details summary').first().click();
    await page.locator('#urgent a').first().focus();
    await page.clock.fastForward(3 * 3_600_000);
    assert.match(await page.innerText('#urgent'), /last activity 13 hours ago/);
    assert.equal(await page.evaluate(() => Boolean(document.activeElement.closest('#urgent a'))), true);
    assert.equal(await page.locator('#rest details').first().evaluate(node => node.open), true);
});

test('should draw the board while the web font request is still open', { skip: is_switched_off && 'CI_TESTS_DISABLED lists work-board-layout' }, async context => {
    const browser = await chromium.launch({ channel: process.env.WORK_BOARD_BROWSER_CHANNEL ?? 'chrome' });
    context.after(() => browser.close());
    const page = await browser.newPage();
    await page.route(/fonts\.(googleapis|gstatic)\.com/, () => {});
    page.setContent(buildPage({ title: 'Held fonts', state: working_board }), { waitUntil: 'commit' }).catch(() => {});
    await page.waitForFunction(() => document.body?.dataset.status && document.body.dataset.status !== 'empty', null, { timeout: 15000 });
});

test('should apply the web font stylesheet once it arrives', { skip: is_switched_off && 'CI_TESTS_DISABLED lists work-board-layout' }, async context => {
    const browser = await chromium.launch({ channel: process.env.WORK_BOARD_BROWSER_CHANNEL ?? 'chrome' });
    context.after(() => browser.close());
    const page = await browser.newPage();
    await page.route(/fonts\.(googleapis|gstatic)\.com/, route => route.fulfill({ contentType: 'text/css', body: '' }));
    await page.setContent(buildPage({ title: 'Arrived fonts', state: working_board }));
    await page.waitForFunction(() => document.querySelector('link[rel="stylesheet"]').media === 'all', null, { timeout: 15000 });
});

test('should fill the status region that readers already had before Close was pressed', { skip: is_switched_off && 'CI_TESTS_DISABLED lists work-board-layout' }, async context => {
    const browser = await chromium.launch({ channel: process.env.WORK_BOARD_BROWSER_CHANNEL ?? 'chrome' });
    context.after(() => browser.close());
    const page = await openBoardPage(browser);
    await page.addInitScript(() => { window.claude = { use: async name => (name === 'comments' ? { canSendToClaude: async () => 'available' } : null) }; });
    await page.route('https://board.test/', route => route.fulfill({ contentType: 'text/html', body: buildPage({ title: 'Every channel', state: attention_board }) }));
    await page.goto('https://board.test/');
    await page.waitForSelector('button[data-action="close"]', { state: 'attached' });
    const note = page.getByRole('status').and(page.locator('#note'));
    assert.equal(await note.count(), 1);
    assert.equal(await note.textContent(), '');
    await page.evaluate(() => document.querySelector('button[data-action="close"]').click());
    await page.waitForFunction(() => document.querySelector('#note').textContent);
    assert.equal(await note.count(), 1);
});

test('should keep a card for a channel whose only open work needs the reader', { skip: is_switched_off && 'CI_TESTS_DISABLED lists work-board-layout' }, async context => {
    const browser = await chromium.launch({ channel: process.env.WORK_BOARD_BROWSER_CHANNEL ?? 'chrome' });
    context.after(() => browser.close());
    const page = await openBoardPage(browser);
    const channels = {
        chan_ask: { position: 0, name: 'Order history', items: { cmsg_review: thread('Order history tests', 'review', 600, { needs: 'Look over the finished tests.' }) } },
        chan_empty: { position: 1, name: 'Amazon sync', items: {} },
    };
    await page.setContent(buildPage({ state: { ...working_board, channels } }));
    const cardOf = name => page.locator('#rest .card').filter({ has: page.getByRole('link', { name, exact: true }) });
    assert.match(await cardOf('Order history').innerText(), /Everything open here is in the list above/);
    assert.doesNotMatch(await cardOf('Order history').innerText(), /Nothing else open/);
    assert.match(await cardOf('Amazon sync').innerText(), /Nothing else open/);
    assert.equal(await page.getByText('Order history tests', { exact: true }).count(), 1);
});
