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

function dueLines(state, now_ms, within_seconds) {
    const core = loadStatusCore();
    const all_problems = core.validate(state, now_ms);
    if (all_problems.length) throw new Error(`the status fails its checks:\n${all_problems.map(problem => `- ${problem.text} (${problem.detail})`).join('\n')}`);
    const probe_ms = now_ms + (within_seconds ?? state.heartbeat_seconds / 2) * 1000;
    const ageMinutes = since => Math.floor(Math.max(0, now_ms - core.parseTime(since)) / 60_000);
    const all_lines = [];
    if (core.view(state, probe_ms).status === 'stale') all_lines.push(`status: last written ${ageMinutes(state.updated_at)} min ago, due for a write`);
    const written_at_probe = { ...state, updated_at: new Date(probe_ms).toISOString() };
    for (const each_view of core.view(written_at_probe, probe_ms).tasks.filter(task_view => task_view.is_unchecked)) {
        const task = state.tasks.find(each_task => each_task.id === each_view.id);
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
    try {
        if (is_due) {
            const all_lines = runDue(all_raw);
            process.stdout.write(all_lines.map(each_line => `${each_line}\n`).join(''));
            process.exitCode = all_lines.length ? 1 : 0;
        } else process.stdout.write(`${JSON.stringify(runCli(all_raw), null, 2)}\n`);
    } catch (error) {
        process.stderr.write(`${error.message}\n`);
        process.exitCode = is_due ? 2 : 1;
    }
}
