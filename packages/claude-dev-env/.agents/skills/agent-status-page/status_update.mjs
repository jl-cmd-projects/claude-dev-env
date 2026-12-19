#!/usr/bin/env node
import { readFileSync, realpathSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

import { loadStatusCore } from './status_core.mjs';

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

export function applyStep(previous_state, step, now_iso) {
    const { command, all_arguments, options } = step;
    if (command !== 'init' && !Array.isArray(previous_state?.tasks)) throw new Error('no status to update: pass --state with a status file or --html with a page');
    const state = command === 'init' ? (previous_state?.updater ? { updater: previous_state.updater } : {}) : structuredClone(previous_state);
    if (command === 'init') {
        Object.assign(state, {
            schema: 'agent-status/1', title: options.title, goal: options.goal,
            activity: options.activity ?? 'Starting', heartbeat_seconds: Number(options.heartbeat ?? 300),
            tasks: all_arguments.map(parseTaskSpec),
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

export function runCli(all_raw, now_ms = Date.now()) {
    const step = parseArguments(all_raw);
    if (!step.command) throw new Error('usage: status_update.mjs [--state file.json | --html page.html] [--updater name] <command> [arguments]');
    const page_path = step.options.html;
    const page_html = page_path ? readFileSync(page_path, 'utf8') : null;
    const state_path = step.options.state;
    const previous_state = page_html !== null ? readEmbeddedState(page_html)
        : state_path && step.command !== 'init' ? JSON.parse(readFileSync(state_path, 'utf8')) : null;
    const next_state = applyStep(previous_state, step, new Date(now_ms).toISOString());
    const all_problems = loadStatusCore().validate(next_state, now_ms);
    if (all_problems.length) throw new Error(`the new state fails its checks:\n${all_problems.map(problem => `- ${problem.text} (${problem.detail})`).join('\n')}`);
    if (page_html !== null) writeFileSync(page_path, writeEmbeddedState(page_html, next_state));
    else if (state_path) writeFileSync(state_path, `${JSON.stringify(next_state, null, 2)}\n`);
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
    const response = await fetcher(target.endpoint, { method: 'POST', headers, body: JSON.stringify(state), signal: AbortSignal.timeout(10_000) });
    if (!response.ok) throw new Error(`the hub refused the status (${response.status}): ${await response.text()}`);
}

if (process.argv[1] && realpathSync(process.argv[1]) === realpathSync(fileURLToPath(import.meta.url))) {
    let state = null;
    try {
        const all_raw = process.argv.slice(2);
        const target = hubTarget(parseArguments(all_raw).options, process.env);
        state = runCli(all_raw);
        process.stdout.write(`${JSON.stringify(state, null, 2)}\n`);
        if (target) await pushToHub(state, target);
    } catch (error) {
        process.stderr.write(`${error.message}\n`);
        process.exitCode = state ? 3 : 1;
    }
}
