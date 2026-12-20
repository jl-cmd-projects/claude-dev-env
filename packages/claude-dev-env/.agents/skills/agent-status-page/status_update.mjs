#!/usr/bin/env node
import { mkdirSync, readFileSync, realpathSync, writeFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { loadStatusCore } from './status_core.mjs';

export const OPEN_RUNS_DIRECTORY = join(homedir(), '.claude', 'state', 'agent-status-runs');
export const DEFAULT_HEARTBEAT_SECONDS = 900;

export const STANDARD_PHASE_TASKS = [
    'plan|Plan the change',
    'build|Build the change',
    'verify|Prove it end to end',
    'push|Push the branch',
    'passes|Pre-PR passes',
    'pr|Open the PR and clear its gate',
];

const STATE_PATTERN = /(<script type="application\/json" id="agent-status-state">)([\s\S]*?)(<\/script>)/;

export function readEmbeddedState(page_html) {
    const match = STATE_PATTERN.exec(page_html);
    if (!match) throw new Error('the page has no agent-status-state script');
    return JSON.parse(match[2]);
}

export function writeEmbeddedState(page_html, state) {
    if (!STATE_PATTERN.test(page_html)) throw new Error('the page has no agent-status-state script');
    const encoded = JSON.stringify(state, null, 2).replace(/</g, '\\u003c');
    return page_html.replace(STATE_PATTERN, (_whole, opening, _old, closing) => `${opening}\n${encoded}\n${closing}`);
}

function findTask(state, task_id) {
    const task = state.tasks.find(each_task => each_task.id === task_id);
    if (!task) throw new Error(`no task with id "${task_id}"`);
    return task;
}

function parseTaskSpec(spec) {
    const [id, title, estimate] = spec.split('|');
    const task = { id, title, state: 'todo' };
    if (estimate) task.estimate_seconds = Number(estimate);
    return task;
}

function parseNumberTuple(raw, expected_count, flag_name) {
    const raw_parts = String(raw).split(',').map(part => part.trim());
    if (raw_parts.length !== expected_count || raw_parts.some(part => !part.length)) {
        throw new Error(`${flag_name} must be ${expected_count} comma-separated numbers`);
    }
    const all_parts = raw_parts.map(Number);
    if (all_parts.some(value => !Number.isFinite(value))) {
        throw new Error(`${flag_name} must be ${expected_count} comma-separated numbers`);
    }
    return all_parts;
}

function parseItems(raw) {
    const raw_parts = String(raw).split('/').map(part => part.trim());
    if (raw_parts.length !== 2 || raw_parts.some(part => !part.length)) {
        throw new Error('--items must be done/total whole numbers');
    }
    const all_parts = raw_parts.map(Number);
    if (all_parts.some(value => !Number.isInteger(value))) {
        throw new Error('--items must be done/total whole numbers');
    }
    return { done: all_parts[0], total: all_parts[1] };
}

function applyEtaOptions(task, options) {
    if (options.items !== undefined) task.items = parseItems(options.items);
    if (options['item-seconds'] !== undefined) {
        const [low, mid, high] = parseNumberTuple(options['item-seconds'], 3, '--item-seconds');
        task.item_seconds = { low, mid, high };
    }
    if (options.concurrency !== undefined) {
        const slots = Number(options.concurrency);
        if (!Number.isInteger(slots)) throw new Error('--concurrency must be a whole number');
        task.concurrency = slots;
    }
    if (options.range !== undefined) {
        const [low, high] = parseNumberTuple(options.range, 2, '--range');
        task.estimate_range_seconds = { low, high };
    }
    if (options['depends-on'] !== undefined) {
        const raw = String(options['depends-on']).trim();
        if (!raw || raw === 'none') delete task.depends_on;
        else task.depends_on = raw.split(',').map(id => id.trim()).filter(Boolean);
    }
}

export function applyStep(previous_state, step, now_iso) {
    const { command, all_arguments, options } = step;
    if (command !== 'init' && !Array.isArray(previous_state?.tasks)) throw new Error('no status to update: pass --state with a status file or --html with a page');
    const state = command === 'init' ? (previous_state?.updater ? { updater: previous_state.updater } : {}) : structuredClone(previous_state);
    if (command === 'init') {
        Object.assign(state, {
            schema: 'agent-status/1', title: options.title, goal: options.goal,
            activity: options.activity ?? 'Starting', heartbeat_seconds: Number(options.heartbeat ?? DEFAULT_HEARTBEAT_SECONDS),
            tasks: (all_arguments.length ? all_arguments : STANDARD_PHASE_TASKS).map(parseTaskSpec),
        });
    } else if (command === 'start') {
        const task = findTask(state, all_arguments[0]);
        const is_reopened = ['done', 'skipped'].includes(task.state);
        Object.assign(task, { state: 'active', started_at: is_reopened ? now_iso : task.started_at ?? now_iso });
        delete task.finished_at;
        task.checked_at = now_iso;
        state.current_task_id = task.id;
    } else if (command === 'check') {
        findTask(state, all_arguments[0]).checked_at = now_iso;
    } else if (command === 'finish' || command === 'skip') {
        const task = findTask(state, all_arguments[0]);
        Object.assign(task, { state: command === 'finish' ? 'done' : 'skipped', finished_at: now_iso });
        if (command === 'finish' && !task.started_at) task.started_at = now_iso;
        if (state.current_task_id === task.id) delete state.current_task_id;
    } else if (command === 'block') {
        const task = findTask(state, all_arguments[0]);
        task.state = 'blocked';
        delete task.finished_at;
        if (state.current_task_id === task.id) delete state.current_task_id;
    } else if (command === 'add') {
        const task = parseTaskSpec(all_arguments[0]);
        if (options.note !== undefined) task.note = options.note;
        const after_index = options.after ? state.tasks.indexOf(findTask(state, options.after)) : state.tasks.length - 1;
        state.tasks.splice(after_index + 1, 0, task);
    } else if (command === 'estimate') {
        findTask(state, all_arguments[0]).estimate_seconds = Number(all_arguments[1]);
    } else if (command === 'eta') {
        applyEtaOptions(findTask(state, all_arguments[0]), options);
    } else if (command !== 'activity' && command !== 'heartbeat') {
        throw new Error(`unknown command "${command}"`);
    }
    if (options.note !== undefined && all_arguments[0] && !['init', 'add', 'activity', 'heartbeat'].includes(command)) findTask(state, all_arguments[0]).note = options.note;
    if (command === 'activity') state.activity = all_arguments.join(' ');
    if (options.activity !== undefined && command !== 'init') state.activity = options.activity;
    if (options.updater !== undefined) state.updater = options.updater;
    state.updated_at = now_iso;
    return state;
}

export function parseArguments(all_raw) {
    const options = {};
    const all_positional = [];
    for (let index = 0; index < all_raw.length; index += 1) {
        const each_raw = all_raw[index];
        if (each_raw.startsWith('--')) {
            options[each_raw.slice(2)] = all_raw[index + 1];
            index += 1;
        } else all_positional.push(each_raw);
    }
    const [command, ...all_arguments] = all_positional;
    return { command, all_arguments, options };
}

export function recordOpenRun(session_id, run_path, run_kind, runs_directory = OPEN_RUNS_DIRECTORY) {
    if (!session_id || !run_path || !/^[\w-]+$/.test(session_id)) return null;
    mkdirSync(runs_directory, { recursive: true });
    const record_path = join(runs_directory, `${session_id}.json`);
    writeFileSync(record_path, `${JSON.stringify({ path: resolve(run_path), kind: run_kind })}\n`);
    return record_path;
}

export function runCli(all_raw, now_ms = Date.now(), session_id = process.env.CLAUDE_CODE_SESSION_ID, runs_directory = OPEN_RUNS_DIRECTORY) {
    const step = parseArguments(all_raw);
    if (!step.command) throw new Error('usage: status_update.mjs [--state file.json | --html page.html] [--updater name] <command> [arguments]');
    const page_path = step.options.html;
    const page_html = page_path ? readFileSync(page_path, 'utf8') : null;
    const state_path = step.options.state;
    const previous_state = page_html !== null ? readEmbeddedState(page_html)
        : state_path && step.command !== 'init' ? JSON.parse(readFileSync(state_path, 'utf8')) : null;
    const next_state = applyStep(previous_state, step, new Date(now_ms).toISOString());
    const core = loadStatusCore();
    const all_problems = core.validate(next_state, now_ms);
    if (all_problems.length) throw new Error(`the new state fails its checks:\n${all_problems.map(problem => `- ${problem.text} (${problem.detail})`).join('\n')}`);
    const all_unchecked_ids = notCheckedTaskIdsAt(core, next_state, now_ms);
    const { current_task_id: _next_current_task_id, ...next_run_fields } = next_state;
    const all_saved_tasks = Array.isArray(previous_state?.tasks) ? previous_state.tasks : [];
    const valid_previous_state = previous_state && [previous_state, { ...next_run_fields, tasks: all_saved_tasks }]
        .find(each_candidate => !core.validate(each_candidate, now_ms).length) || null;
    const all_previously_unchecked_ids = valid_previous_state ? notCheckedTaskIdsAt(core, valid_previous_state, now_ms) : [];
    const previous_checked_at_by_id = new Map(all_saved_tasks.map(each_task => [each_task?.id, each_task?.checked_at]));
    const all_previously_due_ids = valid_previous_state ? notCheckedTaskIdsAt(core, valid_previous_state, now_ms + valid_previous_state.heartbeat_seconds / 2 * 1000)
        : all_saved_tasks.filter(each_task => each_task?.state === 'active').map(each_task => each_task.id);
    const is_renewing_a_check = next_state.tasks.some(each_task => each_task.state === 'active' && all_previously_due_ids.includes(each_task.id) && each_task.checked_at && each_task.checked_at !== previous_checked_at_by_id.get(each_task.id))
        || all_previously_unchecked_ids.some(each_id => !all_unchecked_ids.includes(each_id));
    if (all_unchecked_ids.length && !is_renewing_a_check) throw new Error(`the new state leaves a running task unchecked, so the page would read as not checked. Read the evidence, then run: ${all_unchecked_ids.map(each_id => `check ${each_id} --note "<what the evidence shows>"`).join('; ')}`);
    if (page_html !== null) writeFileSync(page_path, writeEmbeddedState(page_html, next_state));
    else if (state_path) writeFileSync(state_path, `${JSON.stringify(next_state, null, 2)}\n`);
    try {
        recordOpenRun(session_id, page_path ?? state_path, page_path ? 'html' : 'state', runs_directory);
    } catch (error) {
        process.stderr.write(`the status was written, but the run record for the wake hook was not: ${error.message}\n`);
    }
    return next_state;
}

export function hubTarget(options, environment) {
    const url = options.hub ?? environment.AGENT_HUB_URL;
    if (!url) return null;
    const id = options['hub-id'] ?? environment.AGENT_HUB_ID;
    if (!/^[A-Za-z0-9_.-]{1,128}$/.test(id ?? '') || /^\.+$/.test(id)) throw new Error('--hub needs --hub-id (or AGENT_HUB_ID): 1 to 128 letters, digits, dots, dashes or underscores, such as the session id');
    const endpoint = new URL(url);
    endpoint.pathname = `${endpoint.pathname.replace(/\/+$/, '')}/api/status/${id}`;
    return { endpoint: endpoint.href, token: environment.AGENT_HUB_TOKEN ?? null };
}

export async function pushToHub(state, target, fetcher = fetch) {
    const headers = { 'content-type': 'application/json' };
    if (target.token) headers.authorization = `Bearer ${target.token}`;
    const hub_reply = await fetcher(target.endpoint, { method: 'POST', headers, body: JSON.stringify(state), signal: AbortSignal.timeout(10_000) });
    if (!hub_reply.ok) throw new Error(`the hub refused the status (${hub_reply.status}): ${await hub_reply.text()}`);
}

function notCheckedTaskIdsAt(core, state, probe_ms) {
    return core.view({ ...state, updated_at: new Date(probe_ms).toISOString() }, probe_ms).tasks.filter(task_view => task_view.is_unchecked).map(task_view => task_view.id);
}

function dueLines(state, now_ms, within_seconds) {
    const core = loadStatusCore();
    const all_problems = core.validate(state, now_ms);
    if (all_problems.length) throw new Error(`the status fails its checks:\n${all_problems.map(problem => `- ${problem.text} (${problem.detail})`).join('\n')}`);
    const probe_ms = now_ms + (within_seconds ?? state.heartbeat_seconds / 2) * 1000;
    const ageMinutes = since => Math.floor(Math.max(0, now_ms - core.parseTime(since)) / 60_000);
    const all_lines = [];
    if (core.view(state, probe_ms).status === 'stale') all_lines.push(`status: last written ${ageMinutes(state.updated_at)} min ago, due for a write`);
    for (const each_id of notCheckedTaskIdsAt(core, state, probe_ms)) {
        const task = state.tasks.find(each_task => each_task.id === each_id);
        all_lines.push(`${task.id}: ${task.title}, last checked ${ageMinutes(task.checked_at ?? task.started_at)} min ago`);
    }
    return all_lines;
}

export function runDue(all_raw, now_ms = Date.now()) {
    const { options } = parseArguments(all_raw);
    if (!options.html && !options.state) throw new Error('usage: status_update.mjs [--state file.json | --html page.html] due [--within seconds]');
    const state = options.html ? readEmbeddedState(readFileSync(options.html, 'utf8')) : JSON.parse(readFileSync(options.state, 'utf8'));
    const has_within = 'within' in options;
    const within_seconds = has_within ? Number(options.within) : undefined;
    if (has_within && !(options.within?.trim() && Number.isFinite(within_seconds) && within_seconds >= 0)) throw new Error('--within must be a number of seconds, 0 or more');
    return dueLines(state, now_ms, within_seconds);
}

if (process.argv[1] && realpathSync(process.argv[1]) === realpathSync(fileURLToPath(import.meta.url))) {
    const all_raw = process.argv.slice(2);
    const is_due = parseArguments(all_raw).command === 'due';
    let state = null;
    try {
        if (is_due) {
            const all_lines = runDue(all_raw);
            process.stdout.write(all_lines.map(each_line => `${each_line}\n`).join(''));
            process.exitCode = all_lines.length ? 1 : 0;
        } else {
            const target = hubTarget(parseArguments(all_raw).options, process.env);
            state = runCli(all_raw);
            process.stdout.write(`${JSON.stringify(state, null, 2)}\n`);
            if (target) await pushToHub(state, target);
        }
    } catch (error) {
        process.stderr.write(`${error.message}\n`);
        process.exitCode = is_due ? 2 : state ? 3 : 1;
    }
}
