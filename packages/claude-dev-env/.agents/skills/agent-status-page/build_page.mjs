#!/usr/bin/env node
import { readFileSync, realpathSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

import { STATUS_CORE_PATH, STATUS_SCHEMA_PATH } from './status_core.mjs';
import { WATCHDOG_OVERLAY_PATH } from './watchdog_overlay.mjs';

export const PAGE_SOURCE_PATH = fileURLToPath(new URL('./page.html', import.meta.url));
const CORE_SLOT = '<script id="agent-status-core"></script>';
const OVERLAY_SLOT = '<script id="agent-status-watchdog-overlay"></script>';
const SCHEMA_SLOT = '<script type="application/json" id="agent-status-schema"></script>';
const STATE_SLOT = /<script type="application\/json" id="agent-status-state">[\s\S]*?<\/script>/;
const TITLE_SLOT = /<title>[\s\S]*?<\/title>/;

const escapeHtml = text => text.replace(/[&<>"']/g, character => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[character]);
const scriptSafeJson = state => JSON.stringify(state, null, 2).replace(/</g, '\\u003c');

export function buildPage({ title = 'Agent status', state = null } = {}) {
    const page_source = readFileSync(PAGE_SOURCE_PATH, 'utf8');
    const core_source = readFileSync(STATUS_CORE_PATH, 'utf8').trimEnd();
    const overlay_source = readFileSync(WATCHDOG_OVERLAY_PATH, 'utf8').trimEnd();
    if (/<\/script/i.test(core_source)) throw new Error('status_core.js must not contain a closing script tag');
    if (/<\/script/i.test(overlay_source)) throw new Error('watchdog_overlay.js must not contain a closing script tag');
    for (const slot of [CORE_SLOT, OVERLAY_SLOT, SCHEMA_SLOT]) {
        if (page_source.split(slot).length !== 2) throw new Error(`page.html must hold exactly one ${slot}`);
    }
    const schema_text = JSON.stringify(JSON.parse(readFileSync(STATUS_SCHEMA_PATH, 'utf8')), null, 2);
    return page_source
        .replace(TITLE_SLOT, () => `<title>${escapeHtml(title)}</title>`)
        .replace(CORE_SLOT, () => `<script id="agent-status-core">\n${core_source}\n</script>`)
        .replace(OVERLAY_SLOT, () => `<script id="agent-status-watchdog-overlay">\n${overlay_source}\n</script>`)
        .replace(SCHEMA_SLOT, () => `<script type="application/json" id="agent-status-schema">\n${schema_text}\n</script>`)
        .replace(STATE_SLOT, () => `<script type="application/json" id="agent-status-state">\n${scriptSafeJson(state)}\n</script>`);
}

function optionsFrom(all_raw) {
    const options = {};
    for (let index = 0; index < all_raw.length; index += 2) {
        if (!all_raw[index].startsWith('--') || all_raw[index + 1] === undefined) throw new Error(`expected --name value, got "${all_raw[index]}"`);
        options[all_raw[index].slice(2)] = all_raw[index + 1];
    }
    return options;
}

export function runCli(all_raw) {
    const options = optionsFrom(all_raw);
    if (!options.out) throw new Error('usage: build_page.mjs --out page.html [--title "Run name"] [--state state.json]');
    const state = options.state ? JSON.parse(readFileSync(options.state, 'utf8')) : null;
    writeFileSync(options.out, buildPage({ title: options.title, state }));
    return options.out;
}

if (process.argv[1] && realpathSync(process.argv[1]) === realpathSync(fileURLToPath(import.meta.url))) {
    try {
        process.stdout.write(`${runCli(process.argv.slice(2))}\n`);
    } catch (error) {
        process.stderr.write(`${error.message}\n`);
        process.exitCode = 1;
    }
}
