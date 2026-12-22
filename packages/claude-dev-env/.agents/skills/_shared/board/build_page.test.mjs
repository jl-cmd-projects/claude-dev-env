import assert from 'node:assert/strict';
import test from 'node:test';

import { escapeHtml, fillPage, readSource, WORDS_PATH } from './build_page.mjs';

const words = new Function(`${readSource(WORDS_PATH)}\nreturn BoardWords;`)();
const page = '<title>Old</title><style id="page-kit"></style><script id="board-words"></script><script id="core"></script>';

test('should fill each slot once and write the title as text', () => {
    const page_html = fillPage(page, { title: 'A <b> board', slots: { core: 'const core = "$&";' } });
    assert.match(page_html, /<title>A &lt;b&gt; board<\/title>/);
    assert.ok(page_html.includes('<script id="core">\nconst core = "$&";\n</script>'));
    assert.match(page_html, /<style id="page-kit">\n:root \{/);
});

test('should refuse a missing slot and text that would close its own tag', () => {
    assert.throws(() => fillPage(page, { slots: { absent: '1' } }), /exactly one slot with the id absent/);
    assert.throws(() => fillPage(page, { slots: { core: '</script>' } }), /must not contain a closing tag/);
});

test('should write counts and lengths of time in whole words', () => {
    assert.deepEqual([1, 2].map(number => words.count(number, 'task')), ['1 task', '2 tasks']);
    assert.deepEqual([0, 30, 3720, 90000].map(seconds => words.duration(seconds)), ['0 seconds', 'under 1 minute', '1 hour 2 minutes', '1 day 1 hour']);
    assert.equal(words.duration(65, true), '1 minute 5 seconds');
    assert.deepEqual([87000, 89400].map(seconds => words.duration(seconds)), ['1 day 10 minutes', '1 day 50 minutes']);
    assert.deepEqual([59, 120].map(words.ago), ['just now', '2 minutes ago']);
    assert.equal(escapeHtml(`<a href="x">'&`), '&lt;a href=&quot;x&quot;&gt;&#39;&amp;');
});
