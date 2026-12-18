#!/usr/bin/env node
import { existsSync, readFileSync, realpathSync, renameSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

import { loadWatchdogCore } from './watchdog_core.mjs';

const REPORT_EVERY_MS = 300_000;
const READ_RETRY_SECONDS = 60;
export const READ_FAILED = 'watchdog_read_failed';
const ACTIVITY_QUOTE_LIMIT = 160;
const ALL_DURATION_UNITS = [['hour', 3600], ['minute', 60], ['second', 1]];

export function parseStatusText(text) {
    const trimmed = (text ?? '').trim();
    if (!trimmed) return null;
    for (const candidate of [trimmed, trimmed.split('\n')[0]]) {
        try {
            const parsed = JSON.parse(candidate);
            const is_record = parsed && typeof parsed === 'object' && 'data' in parsed && 'version' in parsed;
            return is_record ? parsed.data : parsed;
        } catch {
            continue;
        }
    }
    return { unreadable: trimmed.slice(0, 80) };
}

export function readStatusFile(status_path) {
    if (!status_path || !existsSync(status_path)) return null;
    try {
        return parseStatusText(readFileSync(status_path, 'utf8'));
    } catch (error) {
        return { [READ_FAILED]: `status file could not be read (${error.code ?? error.message})` };
    }
}

function readJson(path, fallback) {
    if (!path || !existsSync(path)) return fallback;
    try {
        return JSON.parse(readFileSync(path, 'utf8'));
    } catch {
        return fallback;
    }
}

function writeJson(path, value) {
    const temporary_path = `${path}.${process.pid}.tmp`;
    writeFileSync(temporary_path, `${JSON.stringify(value, null, 2)}\n`);
    renameSync(temporary_path, path);
}

export function spellDuration(total_seconds) {
    let left_seconds = Math.max(0, Math.round(total_seconds));
    const all_parts = [];
    for (const [unit, unit_seconds] of ALL_DURATION_UNITS) {
        const count = Math.floor(left_seconds / unit_seconds);
        left_seconds -= count * unit_seconds;
        if (count > 0) all_parts.push(`${count} ${unit}${count === 1 ? '' : 's'}`);
    }
    return all_parts.length ? all_parts.slice(0, 2).join(' ') : '0 seconds';
}

export function buildMessages(state, decision, options, should_retry_flag = false) {
    const name = typeof state?.title === 'string' ? state.title : 'the run';
    const how = options.instructions ? ` ${options.instructions}` : '';
    const age = decision.age_seconds === null ? '' : spellDuration(decision.age_seconds);
    if (decision.level === 'invalid' && decision.action === 'nudge') {
        return { agent: `Status page check for ${name}. The page cannot read your last status, so please write a corrected status now.${how}` };
    }
    if (decision.action === 'nudge') {
        return {
            agent: `Status page check for ${name}. Your last status update was ${age} ago, and the page turns red after ${spellDuration(state.heartbeat_seconds)}. `
                + `Please write your current status now. If nothing changed, say what you are waiting on.${how}`,
        };
    }
    const activity = typeof state?.activity === 'string' ? state.activity.slice(0, ACTIVITY_QUOTE_LIMIT) : '';
    const nudge_count = decision.memory.nudges;
    const person = `${name} went quiet. Its status page had no update for ${age}, and the limit is ${spellDuration(state?.heartbeat_seconds ?? 0)}. `
        + `It got ${nudge_count} nudge${nudge_count === 1 ? '' : 's'} first. Its last activity was "${activity}". I asked it again, and it may need you.`;
    if (decision.action !== 'alert') return should_retry_flag && decision.level === 'red' ? { person } : {};
    const agent = `The status page for ${name} is red, because it had no update for ${age}. The owner knows. `
        + `Please write your current status now, or say that you are stuck and why.${how}`;
    return decision.memory.alerts > 1 && !should_retry_flag ? { agent } : { agent, person };
}

export function markFlagRetry(memory_path, watched_updated_at) {
    if (!memory_path) return;
    const memory_record = readJson(memory_path, {});
    writeJson(memory_path, { ...memory_record, flag_retry_for: watched_updated_at });
}

export function buildReport(decision, now_ms, watcher) {
    const at = time_ms => (time_ms === null ? null : new Date(time_ms).toISOString());
    return {
        schema: 'agent-status-watchdog/1', watcher, checked_at: at(now_ms), level: decision.level, last_action: decision.action,
        watched_updated_at: decision.memory.seen_updated_at,
        nudges: decision.level === 'invalid' ? decision.memory.invalid_nudges : decision.memory.nudges,
        last_nudge_at: at(decision.level === 'invalid' ? decision.memory.invalid_last_nudge_ms : decision.memory.last_nudge_ms),
        alerts: decision.memory.alerts, last_alert_at: at(decision.memory.last_alert_ms), next_check_at: at(decision.next_check_ms),
    };
}

export function leaseVerdict(lease, holder, now_ms) {
    const expires_ms = lease ? Date.parse(lease.expires_at) : NaN;
    const is_held_by_other = Boolean(lease) && lease.holder !== holder && expires_ms > now_ms;
    if (!is_held_by_other) return { is_mine: true, wait_seconds: 0 };
    return { is_mine: false, wait_seconds: Math.ceil((expires_ms - now_ms) / 1000) };
}

export function tick(options, now_ms = Date.now(), readState = () => readStatusFile(options.status)) {
    const core = loadWatchdogCore();
    const config = options.config ? JSON.parse(options.config) : {};
    const memory_record = readJson(options.memory, {});
    if (options.lease) {
        const verdict = leaseVerdict(readJson(options.lease, null), options.holder, now_ms);
        if (!verdict.is_mine) return { action: 'yield', sleep_seconds: Math.min(60, verdict.wait_seconds), wait_seconds: verdict.wait_seconds, messages: {} };
        if (options.until && now_ms >= Date.parse(options.until)) {
            writeJson(options.lease, { holder: options.holder, expires_at: new Date(now_ms).toISOString() });
            return { action: 'handoff', sleep_seconds: 0, messages: {} };
        }
    }
    const state = readState();
    if (state && typeof state === 'object' && READ_FAILED in state) {
        return { action: 'none', level: 'unchecked', sleep_seconds: READ_RETRY_SECONDS, read_problem: state[READ_FAILED], messages: {} };
    }
    const decision = core.decide(state, memory_record.watch ?? core.EMPTY_MEMORY, now_ms, config);
    const report = buildReport(decision, now_ms, options.watcher ?? 'watchdog');
    const last_report = memory_record.last_report ?? null;
    const should_report = decision.action !== 'none' || !last_report || last_report.level !== report.level
        || now_ms - Date.parse(last_report.checked_at) >= REPORT_EVERY_MS;
    const is_finished = decision.level === 'finished';
    const sleep_seconds = is_finished ? 0 : core.sleepSeconds(decision, now_ms, config);
    const should_retry_flag = Boolean(memory_record.flag_retry_for) && memory_record.flag_retry_for === decision.memory.seen_updated_at;
    const messages = buildMessages(state, decision, options, should_retry_flag);
    const flag_retry_for = messages.person ? null : (memory_record.flag_retry_for ?? null);
    if (options.memory) writeJson(options.memory, { watch: decision.memory, last_report: should_report ? report : last_report, flag_retry_for });
    if (options.lease) {
        const lease_seconds = Math.max(120, sleep_seconds * 2 + 60);
        writeJson(options.lease, { holder: options.holder, expires_at: new Date(now_ms + lease_seconds * 1000).toISOString() });
    }
    return {
        action: is_finished ? 'finished' : decision.action, level: decision.level, age_seconds: decision.age_seconds,
        sleep_seconds, should_report, report: should_report ? report : undefined, watched_updated_at: decision.memory.seen_updated_at, messages,
    };
}

export function parseOptions(all_raw) {
    const options = {};
    for (let index = 0; index < all_raw.length; index += 2) {
        if (!all_raw[index].startsWith('--') || all_raw[index + 1] === undefined) throw new Error(`expected --name value pairs, got "${all_raw[index]}"`);
        options[all_raw[index].slice(2).replace(/-/g, '_')] = all_raw[index + 1];
    }
    if (options.lease && !options.holder) throw new Error('--lease needs --holder');
    return options;
}

if (process.argv[1] && realpathSync(process.argv[1]) === realpathSync(fileURLToPath(import.meta.url))) {
    try {
        process.stdout.write(`${JSON.stringify(tick(parseOptions(process.argv.slice(2))))}\n`);
    } catch (error) {
        process.stderr.write(`${error.message}\n`);
        process.exitCode = 1;
    }
}
