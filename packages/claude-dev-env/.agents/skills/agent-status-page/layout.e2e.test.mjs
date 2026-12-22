import assert from 'node:assert/strict';
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';

import { chromium } from 'playwright';

import { buildPage } from './build_page.mjs';

const now_ms = Date.parse('2026-12-18T21:50:00.000Z');
const minutes_ago = count => new Date(now_ms - count * 60_000).toISOString();
const screens_directory = process.env.AGENT_STATUS_SCREENS_DIR;
const all_viewports = [
    { name: 'desktop', width: 1280, height: 800, is_phone: false },
    { name: 'phone-390', width: 390, height: 844, is_phone: true },
    { name: 'phone-360', width: 360, height: 740, is_phone: true },
];

const sample_run = {
    schema: 'agent-status/1', title: 'Nightly build speed-up', goal: 'Cut the nightly build from forty minutes to under ten, with the same test results and artifacts.',
    activity: 'Timing every test shard once (72 of 100 done) to get per-lane totals', updater: 'Build helper', updated_at: minutes_ago(1), heartbeat_seconds: 300,
    links: [{ label: 'Plan', url: 'https://example.com/plan' }, { label: 'Results', url: 'https://example.com/results' }],
    tasks: [
        { id: 'measure', title: 'Measure every suite and find the slow lanes', state: 'done', started_at: minutes_ago(180), finished_at: minutes_ago(150) },
        { id: 'timings', title: 'Rebalance the biggest suite with fresh timings for its slowest files', state: 'done', started_at: minutes_ago(150), finished_at: minutes_ago(110), note: 'Slowest part went from 492s to 279s' },
        { id: 'split', title: 'Split an oversized test file across parts', state: 'done', started_at: minutes_ago(110), finished_at: minutes_ago(70) },
        { id: 'shards', title: 'Time every test shard once, then the eight new parts', state: 'active', started_at: minutes_ago(40), checked_at: minutes_ago(1), estimate_seconds: 3600, note: 'About an hour by the helper\'s own estimate' },
        { id: 'decide', title: 'Decide the next change from the lane totals and open it', state: 'todo' },
        { id: 'watch', title: 'Watch the open changes\' checks and reviews', state: 'todo', estimate_seconds: 1800 },
        { id: 'cache', title: 'Cache proof', state: 'skipped', note: 'No change adds a cache' },
        { id: 'report', title: 'Evidence report and final report', state: 'todo' },
    ],
};
const longest_run = {
    ...sample_run, heartbeat_seconds: 86_399, updated_at: minutes_ago(1),
    tasks: [
        { id: 'long-done', title: 'A finished task that took most of a day', state: 'done', started_at: minutes_ago(2 * 1440), finished_at: minutes_ago(1441) },
        { id: 'long-active', title: 'A running task well past its estimate', state: 'active', checked_at: minutes_ago(1), started_at: new Date(now_ms - 86_399_000 + 60_000).toISOString(), estimate_seconds: 37_799 },
        { id: 'long-todo', title: 'A task with a long estimate', state: 'todo', estimate_seconds: 86_399 },
        { id: 'long-open', title: 'A task with no estimate', state: 'todo' },
    ],
};
const withTasks = (run, all_changes) => ({ ...run, tasks: run.tasks.map(task => (all_changes[task.id] ? { ...task, ...all_changes[task.id] } : task)) });
const long_titles = {
    decide: { state: 'active', started_at: minutes_ago(5), checked_at: undefined, title: 'Selection rule: stop picking the slow tests for any shared change and keep the home-match scores the same' },
    shards: { checked_at: undefined, title: 'Time every test shard once, then the eight new parts, then compare the lane totals with the last run' },
};
const range_and_items_run = {
    ...sample_run, title: 'PR queue drain', goal: 'Land every open PR in the queue using measured merge pace.',
    activity: 'Shepherding 23 open PRs with 2 slots in the merge queue', updated_at: minutes_ago(1), heartbeat_seconds: 900,
    tasks: [
        { id: 'batch1', title: 'Merge Batch 1A and 1B PRs', state: 'active', started_at: minutes_ago(110), checked_at: minutes_ago(1), items: { done: 11, total: 27 }, item_seconds: { low: 240, mid: 420, high: 720 }, concurrency: 2, note: '2 entries in the merge queue' },
        { id: 'side', title: 'Check unrelated PRs', state: 'active', started_at: minutes_ago(30), checked_at: minutes_ago(1), estimate_range_seconds: { low: 900, high: 1800 } },
        { id: 'children', title: 'Land dependent child PRs', state: 'todo', items: { done: 0, total: 3 }, item_seconds: { low: 300, mid: 540, high: 900 }, concurrency: 1, depends_on: ['batch1'] },
    ],
};
const all_cases = [
    ['items-and-range', range_and_items_run, 'working'],
    ['unchecked-one', withTasks(sample_run, { shards: { checked_at: undefined } }), 'unchecked'],
    ['unchecked-old', withTasks(sample_run, { shards: { checked_at: minutes_ago(9) } }), 'unchecked'],
    ['unchecked-two-long', withTasks(sample_run, long_titles), 'unchecked'],
    ['unchecked-many', withTasks(sample_run, { decide: { state: 'active', started_at: minutes_ago(5) }, watch: { state: 'active', started_at: minutes_ago(3) }, report: { state: 'active', started_at: minutes_ago(3) }, shards: { checked_at: undefined } }), 'unchecked'],
    ['checked-two', withTasks(sample_run, { decide: { state: 'active', started_at: minutes_ago(5), checked_at: minutes_ago(2) } }), 'working'],
    ['working', sample_run, 'working'],
    ['stale', { ...sample_run, updated_at: minutes_ago(12) }, 'stale'],
    ['invalid', { ...sample_run, updated_at: '2026-12-19T09:00:00Z' }, 'invalid'],
    ['invalid-many', { ...sample_run, extra_field: 1, title: ' ', tasks: sample_run.tasks.map(task => ({ ...task, estimate_seconds: 0, mood: 'x' })) }, 'invalid'],
    ['finished', { ...sample_run, tasks: sample_run.tasks.map(task => (task.state === 'done' || task.state === 'skipped' ? task : { ...task, state: 'done', started_at: task.started_at ?? minutes_ago(30), finished_at: minutes_ago(2) })) }, 'finished'],
    ['longest-working', longest_run, 'working'],
    ['longest-stale', { ...longest_run, heartbeat_seconds: 86_340, updated_at: new Date(now_ms - 86_399_000).toISOString() }, 'stale'],
    ['empty', null, 'empty'],
];

async function launchBrowser() {
    try {
        return await chromium.launch({ channel: process.env.AGENT_STATUS_BROWSER_CHANNEL ?? 'chrome' });
    } catch (error) {
        if (process.env.CI) throw error;
        return null;
    }
}

function measureLayout() {
    const viewport_width = document.documentElement.clientWidth;
    const all_offenders = [...document.querySelectorAll('main *')].filter(element => {
        const box = element.getBoundingClientRect();
        if (!box.width || !box.height || element.closest('details:not([open])') && element.tagName !== 'SUMMARY') return false;
        const is_clipped = getComputedStyle(element).display !== 'inline' && element.scrollWidth > Math.ceil(box.width) + 1 && getComputedStyle(element).overflowX === 'visible';
        return box.left < -0.5 || box.right > viewport_width + 0.5 || is_clipped;
    }).map(element => `${element.tagName.toLowerCase()}#${element.id || ''}.${element.className || ''}`);
    const bottomOf = id => { const node = document.getElementById(id); return node && !node.hidden ? node.getBoundingClientRect().bottom : null; };
    const all_small_targets = [...document.querySelectorAll('main a, main summary, main button')].filter(element => {
        const box = element.getBoundingClientRect();
        return box.width && (box.height < 44 || box.width < 44);
    }).map(element => element.textContent.trim());
    return {
        status: document.body.dataset.status, scroll_width: document.documentElement.scrollWidth, viewport_width, viewport_height: innerHeight,
        all_offenders, all_small_targets, percent_bottom: bottomOf('pct'), bar_bottom: bottomOf('bar'), now_bottom: bottomOf('nowtitle'),
        alert_bottom: bottomOf('alert'), lamp_text: document.getElementById('lampword').textContent,
    };
}

const openStatusPage = async (browser, options) => {
    const page = await browser.newPage(options);
    await page.route(/fonts\.(googleapis|gstatic)\.com/, route => route.abort());
    return page;
};

test('the page lays out cleanly at desktop and phone sizes in every state', async context => {
    const browser = await launchBrowser();
    if (!browser) return context.skip('no Chrome on this machine; CI runs this test with Chrome');
    if (screens_directory) mkdirSync(screens_directory, { recursive: true });
    try {
        for (const viewport of all_viewports) {
            for (const [case_name, state, expected_status] of all_cases) {
                const page = await openStatusPage(browser, { viewport: { width: viewport.width, height: viewport.height }, hasTouch: viewport.is_phone, isMobile: viewport.is_phone, reducedMotion: 'reduce' });
                const all_page_errors = [];
                page.on('pageerror', error => all_page_errors.push(error.message));
                await page.clock.setFixedTime(new Date(now_ms));
                await page.setContent(buildPage({ title: 'Nightly build speed-up', state }), { waitUntil: 'load' });
                await page.evaluate(() => document.fonts.ready);
                const layout = await page.evaluate(measureLayout);
                const where = `${viewport.name} ${case_name}`;
                assert.deepEqual(all_page_errors, [], `${where}: the page threw`);
                assert.equal(layout.status, expected_status, where);
                assert.ok(layout.scroll_width <= layout.viewport_width, `${where}: page scrolls sideways (${layout.scroll_width} > ${layout.viewport_width})`);
                assert.deepEqual(layout.all_offenders, [], `${where}: text overflows or leaves the screen`);
                if (expected_status === 'working' || expected_status === 'unchecked') {
                    const top_finished = await page.locator('#list > li.done:not(:only-child), #list > li.skipped').count();
                    assert.equal(top_finished, 0, `${where}: finished or skipped tasks leaked into the top active list`);
                    if (viewport.is_phone && await page.locator('#done-tasks-fold:not([hidden])').count()) {
                        await page.locator('#done-tasks-fold summary').click();
                        const cols = await page.locator('#done-list > li').first().evaluate(el => getComputedStyle(el).gridTemplateColumns.trim().split(/\s+/).length);
                        assert.equal(cols, 2, `${where}: opened done-fold rows must collapse to 2 columns on phone`);
                        await page.locator('#done-tasks-fold summary').click();
                    }
                    for (const key of ['percent_bottom', 'bar_bottom', 'now_bottom']) assert.ok(layout[key] <= layout.viewport_height, `${where}: ${key} is below the fold`);
                }
                if (expected_status === 'stale' || expected_status === 'invalid' || expected_status === 'unchecked') assert.ok(layout.alert_bottom !== null && layout.alert_bottom <= layout.viewport_height, `${where}: the alert is not on the first screen`);
                if (viewport.is_phone) assert.deepEqual(layout.all_small_targets, [], `${where}: tap targets under 44px`);
                if (screens_directory) {
                    await page.screenshot({ path: join(screens_directory, `${viewport.name}-${case_name}.png`) });
                    if (case_name === 'working') await page.screenshot({ path: join(screens_directory, `${viewport.name}-${case_name}-full.png`), fullPage: true });
                }
                await page.close();
            }
        }
    } finally {
        await browser.close();
    }
});

test('multi-clause activity renders as fact pills and long task notes fold cleanly', async context => {
    const browser = await launchBrowser();
    if (!browser) return context.skip('no Chrome on this machine; CI runs this test with Chrome');
    const dense_run = {
        ...sample_run,
        activity: 'Batch 1 merged. Batch 2 merged. Batch 3 merged. Batch 4 merged. Batch 5 merged. Batch 6 merged. Batch 7 blocked.',
        tasks: [
            {
                id: 'dense',
                title: 'Secondary checks re-running',
                state: 'active',
                started_at: minutes_ago(10),
                checked_at: new Date(now_ms - 59_000).toISOString(),
                items: { done: 0, total: 3 },
                item_seconds: { low: 180, mid: 300, high: 480 },
                note: 'Synced three branches onto the latest commit; lint is green and checks are waiting on Windows and cloud review runs right now.',
            },
            {
                id: 'waiting',
                title: 'Follow-up batch',
                state: 'todo',
                items: { done: 2, total: 5 },
            },
        ],
    };
    const abbr_run = {
        ...sample_run,
        activity: 'Waiting on e.g. Windows and PR 12 vs. PR 13 checks',
    };
    try {
        const page = await openStatusPage(browser, { viewport: { width: 1280, height: 800 }, reducedMotion: 'reduce' });
        await page.clock.install({ time: new Date(now_ms) });
        await page.setContent(buildPage({ title: 'Dense run', state: dense_run }), { waitUntil: 'load' });
        assert.equal(await page.locator('#activity').isVisible(), false);
        assert.equal(await page.locator('#activity-pills .fact-pill').count(), 7, 'every clause must render without silent drop');
        assert.match(await page.locator('#list > li').nth(1).textContent(), /2 of 5 done/);
        const note_summary = page.locator('details.note-more summary');
        assert.equal(await page.locator('details.note-more').evaluate(el => el.open), false);
        await note_summary.focus();
        await note_summary.click();
        assert.equal(await page.locator('details.note-more').evaluate(el => el.open), true);
        await page.clock.fastForward(2000);
        assert.match(await page.locator('#list > li').first().textContent(), /Checked 1 minute ago/);
        assert.equal(await page.locator('details.note-more').evaluate(el => el.open), true, 'Full note must stay open across live ticks');
        assert.equal(await page.evaluate(() => document.activeElement?.tagName === 'SUMMARY'), true, 'summary focus must persist across live ticks');
        await page.close();

        const abbr_page = await openStatusPage(browser, { viewport: { width: 1280, height: 800 }, reducedMotion: 'reduce' });
        await abbr_page.clock.setFixedTime(new Date(now_ms));
        await abbr_page.setContent(buildPage({ title: 'Abbr run', state: abbr_run }), { waitUntil: 'load' });
        assert.equal(await abbr_page.locator('#activity').isVisible(), true);
        assert.equal(await abbr_page.locator('#activity-pills').isVisible(), false);
        await abbr_page.close();
    } finally {
        await browser.close();
    }
});

test('should say how long each running task has run, when the page last updated and when the next update is due', async context => {
    const browser = await launchBrowser();
    if (!browser) return context.skip('no Chrome on this machine; CI runs this test with Chrome');
    context.after(() => browser.close());
    const page = await openStatusPage(browser, { timezoneId: 'UTC', locale: 'en-US' });
    await page.clock.setFixedTime(new Date(now_ms));
    const readPage = async state => {
        await page.setContent(buildPage({ title: 'Times', state }), { waitUntil: 'load' });
        return (await page.innerText('body')).replace(/\s+/g, ' ');
    };
    const running_text = await readPage(range_and_items_run);
    assert.match(running_text, /Running for 1 hour 50 minutes\. Checked 1 minute ago/);
    assert.match(running_text, /Running for 30 minutes\. Checked 1 minute ago/);
    assert.match(running_text, /Updated at 9:49 PM, 1 minute ago, by Build helper\. Next update due by 10:04 PM\./);
    const withRunning = all_tasks => ({ ...sample_run, tasks: all_tasks.map(task => ({ state: 'active', started_at: minutes_ago(60), checked_at: minutes_ago(1), ...task })) });
    assert.match(await readPage(withRunning([{ id: 'rate', title: 'Land the queue', items: { done: 2, total: 10 } }])), /, at the measured pace\./);
    assert.match(await readPage(withRunning([{ id: 'late', title: 'Time the shards', estimate_seconds: 600 }, { id: 'open', title: 'Write the report' }, { id: 'more', title: 'Watch the checks', state: 'todo' }, { id: 'last', title: 'Close out', state: 'todo', estimate_seconds: 600 }])), /2 tasks untimed, 1 past estimate/);
    const withFinished = (...all_states) => ({ ...sample_run, tasks: all_states.map((state, index) => ({ id: `end-${index}`, title: `Task ${index}`, state, started_at: minutes_ago(60), finished_at: minutes_ago(30) })) });
    assert.match(await readPage(withFinished('done', 'done')), /Every task is done\./);
    assert.match(await readPage(withFinished('skipped', 'skipped')), /Every task was skipped\./);
    assert.match(await readPage(withFinished('done', 'skipped')), /Every task is done or skipped\./);
    const readStale = checked_minutes_ago => readPage({ ...withTasks(sample_run, { shards: { checked_at: minutes_ago(checked_minutes_ago) } }), updated_at: minutes_ago(12) });
    const stale_text = await readStale(13);
    assert.match(stale_text, /\d+ of \d+ tasks, \d+ running, (\d+ blocked, )?\d+ to do/);
    assert.match(stale_text, /Last checked at 9:37 PM/);
    assert.match(await readStale(5), /Last checked at 9:45 PM/);
    assert.match(stale_text, /last report, from 9:38 PM\. The next one was due by 9:43 PM, so it is overdue by 7 minutes\./);
});

test('should show the saved status while the web font request is still open', async context => {
    const browser = await launchBrowser();
    if (!browser) return context.skip('no Chrome on this machine; CI runs this test with Chrome');
    context.after(() => browser.close());
    const page = await browser.newPage();
    await page.route(/fonts\.(googleapis|gstatic)\.com/, () => {});
    await page.clock.setFixedTime(new Date(now_ms));
    const [, state, expected_status] = all_cases[0];
    page.setContent(buildPage({ title: 'Held fonts', state }), { waitUntil: 'commit' }).catch(() => {});
    await page.waitForFunction(status => document.body?.dataset.status === status, expected_status, { timeout: 15000 });
});

test('should announce a stale run once while its durations keep counting', async context => {
    const browser = await launchBrowser();
    if (!browser) return context.skip('no Chrome on this machine; CI runs this test with Chrome');
    context.after(() => browser.close());
    const page = await openStatusPage(browser);
    await page.clock.setFixedTime(new Date(now_ms));
    await page.setContent(buildPage({ title: 'Stale', state: { ...sample_run, updated_at: minutes_ago(120) } }), { waitUntil: 'load' });
    const announced = page.locator('[role=alert]');
    assert.equal(await announced.textContent(), 'Not updating');
    await page.evaluate(() => {
        window.announcement_count = 0;
        new MutationObserver(() => { window.announcement_count += 1; }).observe(document.querySelector('[role=alert]'), { childList: true, characterData: true, subtree: true });
    });
    const title_before = await page.innerText('#alerttitle');
    await page.clock.setFixedTime(new Date(now_ms + 5 * 60_000));
    await page.waitForFunction(before => document.getElementById('alerttitle').textContent !== before, title_before);
    assert.equal(await announced.textContent(), 'Not updating');
    assert.equal(await page.evaluate(() => window.announcement_count), 0);
});
