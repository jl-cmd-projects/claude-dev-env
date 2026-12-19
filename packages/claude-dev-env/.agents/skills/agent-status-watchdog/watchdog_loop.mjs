#!/usr/bin/env node
import { spawnSync } from 'node:child_process';
import { existsSync, realpathSync } from 'node:fs';
import { setTimeout as sleepFor } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';

import { READ_FAILED, markFlagRetry, parseOptions, parseStatusText, readStatusFile, tick } from './watchdog_tick.mjs';

const COMMAND_TIMEOUT_MS = 60_000;
const ALL_ENDING_ACTIONS = ['finished', 'handoff'];

export function runShell(command, input_text) {
    const completed = spawnSync(command, { shell: true, input: input_text, encoding: 'utf8', timeout: COMMAND_TIMEOUT_MS });
    return { status: completed.status ?? 1, stdout: completed.stdout ?? '', stderr: completed.stderr ?? '' };
}

export function statusReader(options, run_command) {
    if (options.status_command) return () => {
        const completed = run_command(options.status_command, '');
        return completed.status === 0 ? parseStatusText(completed.stdout) : { [READ_FAILED]: `status command exited with ${completed.status}` };
    };
    return () => readStatusFile(options.status);
}

export function deliver(check_outcome, options, run_command) {
    const all_failures = [];
    const all_routes = [['agent', options.nudge_command], ['person', options.flag_command]];
    for (const [recipient, command] of all_routes) {
        const text = check_outcome.messages?.[recipient];
        if (!text || !command) continue;
        const completed = run_command(command, `${text}\n`);
        if (completed.status === 0) continue;
        all_failures.push(`${recipient} message command exited with ${completed.status}`);
        if (recipient === 'person') markFlagRetry(options.memory, check_outcome.watched_updated_at);
    }
    if (check_outcome.report && options.report_command) {
        const completed = run_command(options.report_command, `${JSON.stringify(check_outcome.report)}\n`);
        if (completed.status !== 0) all_failures.push(`report command exited with ${completed.status}`);
    }
    return all_failures;
}

export async function runLoop(options, { clock = () => Date.now(), sleep = sleepFor, run_command = runShell, log = () => {} } = {}) {
    const readState = statusReader(options, run_command);
    const max_checks = options.max_checks === undefined ? Infinity : Number(options.max_checks);
    for (let check = 0; check < max_checks; check += 1) {
        if (options.stop_file && existsSync(options.stop_file)) return { ended_by: 'stop_file', checks: check };
        const check_outcome = tick(options, clock(), readState);
        const all_failures = deliver(check_outcome, options, run_command);
        log({ action: check_outcome.action, level: check_outcome.level, sleep_seconds: check_outcome.sleep_seconds, failures: all_failures });
        if (ALL_ENDING_ACTIONS.includes(check_outcome.action)) return { ended_by: check_outcome.action, checks: check + 1 };
        if (check + 1 >= max_checks) break;
        await sleep(Math.max(1, check_outcome.sleep_seconds) * 1000);
    }
    return { ended_by: 'max_checks', checks: max_checks };
}

if (process.argv[1] && realpathSync(process.argv[1]) === realpathSync(fileURLToPath(import.meta.url))) {
    try {
        const outcome = await runLoop(parseOptions(process.argv.slice(2)), { log: line => process.stdout.write(`${JSON.stringify(line)}\n`) });
        process.stdout.write(`${JSON.stringify(outcome)}\n`);
    } catch (error) {
        process.stderr.write(`${error.message}\n`);
        process.exitCode = 1;
    }
}
