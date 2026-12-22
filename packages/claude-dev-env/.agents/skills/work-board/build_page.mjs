#!/usr/bin/env node
import { createHash } from 'node:crypto';
import { fileURLToPath } from 'node:url';

import { buildBoard, runWhenMain } from '../_shared/board/build_page.mjs';
import { BOARD_CORE_PATH } from './board_core.mjs';

export const PAGE_SCRIPT_PATH = fileURLToPath(new URL('./board_page.js', import.meta.url));

const PAGE_METAS = {
    'claude:search': 'A live board of every chat channel and the agent threads working in it. It lists what needs the reader first, then each channel with its threads, where each stands and when it last did anything, and it says so when the board or a thread stops updating. Every channel and item opens with one tap, and a thread or a whole channel can be closed from its row. Like a mission control wall or an operations status board.',
    'work-board:schema': 'work-board/1',
};

export function buildPage({ title = 'Every channel', state = null } = {}) {
    const page_html = buildBoard({ title, state, corePaths: [BOARD_CORE_PATH], pagePath: PAGE_SCRIPT_PATH, metas: { ...PAGE_METAS, 'work-board:build': 'pending' } });
    const fixed_html = page_html.replace(/<title>[\s\S]*?<\/title>/, '').replace(/(id="board-state">)[\s\S]*?(<\/script>)/, '$1$2');
    return page_html.replace('content="pending"', `content="${createHash('sha256').update(fixed_html).digest('hex')}"`);
}

runWhenMain(import.meta.url, buildPage, 'build_page.mjs --out page.html [--title "Page title"] [--state board.json]');
