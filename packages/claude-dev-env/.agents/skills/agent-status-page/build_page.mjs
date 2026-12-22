#!/usr/bin/env node
import { fileURLToPath } from 'node:url';

import { fillPage, readSource, runWhenMain, scriptSafeJson } from '../_shared/board/build_page.mjs';
import { STATUS_CORE_PATH, STATUS_SCHEMA_PATH } from './status_core.mjs';
import { WATCHDOG_OVERLAY_PATH } from './watchdog_overlay.mjs';

export const PAGE_SOURCE_PATH = fileURLToPath(new URL('./page.html', import.meta.url));

export function buildPage({ title = 'Agent status', state = null } = {}) {
    return fillPage(readSource(PAGE_SOURCE_PATH) + '\n', {
        title,
        slots: {
            'agent-status-core': readSource(STATUS_CORE_PATH),
            'agent-status-watchdog-overlay': readSource(WATCHDOG_OVERLAY_PATH),
            'agent-status-schema': scriptSafeJson(JSON.parse(readSource(STATUS_SCHEMA_PATH))),
            'agent-status-state': scriptSafeJson(state),
        },
    });
}

runWhenMain(import.meta.url, buildPage, 'build_page.mjs --out page.html [--title "Run name"] [--state state.json]');
