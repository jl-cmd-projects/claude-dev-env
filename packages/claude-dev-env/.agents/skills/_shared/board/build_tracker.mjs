#!/usr/bin/env node
import { fileURLToPath } from 'node:url';

import { buildBoard, runWhenMain } from './build_page.mjs';

const sharedPath = name => fileURLToPath(new URL(name, import.meta.url));

export function buildPage({ title, state = null } = {}) {
    return buildBoard({ title: title ?? state?.title ?? 'Work tracker', state, corePaths: [], pagePath: sharedPath('./tracker_page.js'), stylePaths: [sharedPath('./tracker_page.css')] });
}

runWhenMain(import.meta.url, buildPage, 'build_tracker.mjs --out page.html --state tracker.json [--title "Page title"]');
