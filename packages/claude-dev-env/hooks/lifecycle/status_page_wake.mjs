#!/usr/bin/env node
/**
 * Wakes the agent before its open status run goes stale.
 *
 * Claude Code runs this on Stop with asyncRewake. The turn ends at once and this
 * hook sleeps in the background until the page's next write is due::
 *
 *     status written 21:52, heartbeat 1200 s  ->  sleep until 22:01 (cap 540 s)
 *     no newer write by then                  ->  exit 2 wakes the agent to write
 *     newer write, finished run, or no run    ->  exit 0, no wake
 *     a later stop armed its own sleeper      ->  exit 0, no wake
 *
 * status_update.mjs records each session's run under OPEN_RUNS_DIRECTORY.
 */
import { randomUUID } from 'node:crypto';
import { existsSync, readFileSync, realpathSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const STATUS_SKILL_DIRECTORIES = ['../../.agents/skills/agent-status-page/', '../../skills/agent-status-page/'].map(each => new URL(each, import.meta.url));
const STATUS_SKILL_DIRECTORY = STATUS_SKILL_DIRECTORIES.find(each => existsSync(new URL('status_core.mjs', each))) ?? STATUS_SKILL_DIRECTORIES[0];
const { loadStatusCore } = await import(new URL('status_core.mjs', STATUS_SKILL_DIRECTORY));
const { OPEN_RUNS_DIRECTORY, readEmbeddedState } = await import(new URL('status_update.mjs', STATUS_SKILL_DIRECTORY));

export const WAKE_SHARE_OF_HEARTBEAT = 0.75;
export const LONGEST_SLEEP_SECONDS = 540;
const QUIET_STATUSES = new Set(['finished', 'invalid']);

function readRunState(run) {
    const run_text = readFileSync(run.path, 'utf8');
    return run.kind === 'html' ? readEmbeddedState(run_text) : JSON.parse(run_text);
}

export function readOpenRun(session_id, runs_directory = OPEN_RUNS_DIRECTORY) {
    if (!session_id || !/^[\w-]+$/.test(session_id)) return null;
    try {
        const run = JSON.parse(readFileSync(join(runs_directory, `${session_id}.json`), 'utf8'));
        const state = readRunState(run);
        return QUIET_STATUSES.has(loadStatusCore().view(state, Date.now()).status) ? null : { run, state };
    } catch {
        return null;
    }
}

export function sleepMilliseconds(state, now_ms, longest_sleep_seconds = LONGEST_SLEEP_SECONDS) {
    const due_ms = Date.parse(state.updated_at) + state.heartbeat_seconds * 1000 * WAKE_SHARE_OF_HEARTBEAT;
    return Math.min(Math.max(due_ms - now_ms, 0), longest_sleep_seconds * 1000);
}

export function wakeMessage(open_run, now_ms) {
    let state;
    try {
        state = readRunState(open_run.run);
    } catch {
        return null;
    }
    if (state.updated_at !== open_run.state.updated_at) return null;
    if (QUIET_STATUSES.has(loadStatusCore().view(state, now_ms).status)) return null;
    const lapse_at = new Date(Date.parse(state.updated_at) + state.heartbeat_seconds * 1000).toISOString();
    return `The status page "${state.title}" was last written at ${state.updated_at} and goes stale at ${lapse_at}. `
        + `Read the evidence of the running work now and write the status with status_update.mjs (${open_run.run.path}). `
        + 'Ending your turn arms the next wake.';
}

export async function runHook(input_text, longest_sleep_seconds = LONGEST_SLEEP_SECONDS, runs_directory = OPEN_RUNS_DIRECTORY) {
    let session_id;
    try {
        session_id = JSON.parse(input_text).session_id;
    } catch {
        return null;
    }
    const open_run = readOpenRun(session_id, runs_directory);
    if (!open_run) return null;
    const armed_path = join(runs_directory, `${session_id}.armed`);
    const armed_token = randomUUID();
    writeFileSync(armed_path, armed_token);
    await new Promise(resolve => setTimeout(resolve, sleepMilliseconds(open_run.state, Date.now(), longest_sleep_seconds)));
    try {
        if (readFileSync(armed_path, 'utf8') !== armed_token) return null;
        rmSync(armed_path, { force: true });
    } catch {
        return null;
    }
    return wakeMessage(open_run, Date.now());
}

if (process.argv[1] && realpathSync(process.argv[1]) === realpathSync(fileURLToPath(import.meta.url))) {
    const message = await runHook(readFileSync(0, 'utf8'));
    if (message) {
        process.stderr.write(`${message}\n`);
        process.exitCode = 2;
    }
}
