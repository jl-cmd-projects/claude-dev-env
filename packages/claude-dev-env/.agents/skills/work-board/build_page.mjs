#!/usr/bin/env node
import { fileURLToPath } from 'node:url';

import { buildBoard, runWhenMain } from '../_shared/board/build_page.mjs';
import { BOARD_CORE_PATH } from './board_core.mjs';

export const PAGE_SCRIPT_PATH = fileURLToPath(new URL('./board_page.js', import.meta.url));

export function buildPage({ title = 'Every channel', state = null } = {}) {
    return buildBoard({ title, state, corePaths: [BOARD_CORE_PATH], pagePath: PAGE_SCRIPT_PATH });
}

runWhenMain(import.meta.url, buildPage, 'build_page.mjs --out page.html [--title "Page title"] [--state board.json]');
