#!/usr/bin/env node
import { spawnSync } from 'node:child_process';
import { accessSync, constants, realpathSync } from 'node:fs';
import { delimiter, join } from 'node:path';
import { fileURLToPath } from 'node:url';

export const ALL_HOSTS = ['claude-code-cloud', 'claude-code-local', 'codex', 'antigravity', 'duet', 'shell'];
export const ALL_PRODUCTS = ['claude', 'codex'];
export const HELIUM_IN_APP = 'Helium is a Gemini model that is picked in the Antigravity desktop app, so no command starts it here.';
export const ANTIGRAVITY_NOTE = 'Antigravity desktop picks its model in the app window. Pick Helium at low effort there, or let the Antigravity agent pick it.';
export const DUET_NOTE = 'Claude Duet runs a routine on its default model, so the watchdog uses that model and no ladder step applies.';
const ALL_HOST_MODEL_NOTES = { duet: DUET_NOTE, antigravity: ANTIGRAVITY_NOTE };

export const LADDER = Object.freeze([
    Object.freeze({ id: 'haiku-medium', label: 'Haiku at medium effort', product: 'claude', model: 'haiku', effort: 'medium', unknown: null }),
    Object.freeze({ id: 'luna-high', label: 'Luna at high effort', product: 'codex', model: 'gpt-6-luna', effort: 'high', unknown: null }),
    Object.freeze({ id: 'helium-low', label: 'Helium at low effort', product: null, model: null, effort: 'low', unknown: HELIUM_IN_APP }),
]);

const DEFAULT_PYTHON_COMMAND = 'python3';
const ALL_PYTHON_COMMANDS = ['python3', 'python'];
const WINDOWS_PATH_EXTENSIONS = '.COM;.EXE;.BAT;.CMD';

export function detectHost(environment) {
    if (ALL_HOSTS.includes(environment.WATCHDOG_HOST)) return environment.WATCHDOG_HOST;
    if (environment.CLAUDECODE === '1') return environment.CLAUDE_CODE_REMOTE === 'true' ? 'claude-code-cloud' : 'claude-code-local';
    if (environment.CODEX_SANDBOX !== undefined || environment.CODEX_THREAD_ID !== undefined) return 'codex';
    return 'shell';
}

export function directArguments(step) {
    if (step.product === 'claude') return ['claude', '-p', '--model', step.model, '--effort', step.effort];
    return ['codex', 'exec', '--skip-git-repo-check', '-m', step.model, '-c', `model_reasoning_effort="${step.effort}"`, '-'];
}

function skipReason(step, facts) {
    if (step.unknown) return step.unknown;
    if (!facts.commands[step.product]) return `The ${step.product} command is not installed here.`;
    return null;
}

export function planAttempts(facts) {
    if (!ALL_HOSTS.includes(facts.host)) throw new TypeError(`host must be one of ${ALL_HOSTS.join(', ')}`);
    const host_model_note = ALL_HOST_MODEL_NOTES[facts.host];
    if (host_model_note) {
        return { host: facts.host, uses_host_model: true, attempts: [], skipped: LADDER.map(step => ({ step_id: step.id, reason: host_model_note })), notes: [host_model_note] };
    }
    const all_attempts = [];
    const all_skipped = [];
    for (const step of LADDER) {
        const reason = skipReason(step, facts);
        if (reason) {
            all_skipped.push({ step_id: step.id, reason });
            continue;
        }
        const direct = directArguments(step);
        const account_count = facts.accounts?.[step.product] ?? 0;
        const is_brokered = Boolean(facts.broker_path) && Boolean(facts.commands.python) && account_count > 1;
        const argv = is_brokered
            ? [facts.python_command ?? DEFAULT_PYTHON_COMMAND, facts.broker_path, 'run', '--product', step.product, '--report', join(facts.report_directory, `${step.id}.json`), ...direct]
            : direct;
        all_attempts.push({ step_id: step.id, label: step.label, product: step.product, is_brokered, argv });
    }
    return { host: facts.host, uses_host_model: false, attempts: all_attempts, skipped: all_skipped, notes: [] };
}

export function nextAttempt(plan, all_results) {
    if (all_results.some(result => result.outcome === 'ok')) return null;
    const all_tried = new Set(all_results.map(result => result.step_id));
    return plan.attempts.find(attempt => !all_tried.has(attempt.step_id)) ?? null;
}

export function findOnPath(all_names, environment, platform = process.platform) {
    const is_windows = platform === 'win32';
    const path_text = environment.PATH ?? environment.Path ?? '';
    const all_extensions = (environment.PATHEXT ?? WINDOWS_PATH_EXTENSIONS).split(';').filter(Boolean);
    const all_suffixes = is_windows ? ['', ...all_extensions, ...all_extensions.map(extension => extension.toLowerCase())] : [''];
    const separator = is_windows ? ';' : delimiter;
    for (const directory of path_text.split(separator)) {
        if (!directory) continue;
        for (const name of all_names) {
            for (const suffix of all_suffixes) {
                try {
                    accessSync(join(directory, `${name}${suffix}`), is_windows ? constants.F_OK : constants.X_OK);
                    return name;
                } catch {
                    continue;
                }
            }
        }
    }
    return null;
}

export function isOnPath(command, environment, platform = process.platform) {
    return findOnPath([command], environment, platform) !== null;
}

function countAccounts(python_command, broker_path, product) {
    const completed = spawnSync(python_command, [broker_path, 'accounts', '--product', product], { encoding: 'utf8', timeout: 30_000 });
    if (completed.status !== 0) return 0;
    try {
        const parsed = JSON.parse(completed.stdout);
        return Array.isArray(parsed.accounts) ? parsed.accounts.length : 0;
    } catch {
        return 0;
    }
}

export function gatherFacts(environment, broker_path, report_directory, platform = process.platform) {
    const python_command = findOnPath(ALL_PYTHON_COMMANDS, environment, platform);
    const commands = { claude: isOnPath('claude', environment, platform), codex: isOnPath('codex', environment, platform), python: python_command !== null };
    const has_broker = Boolean(broker_path) && commands.python;
    const accounts = Object.fromEntries(ALL_PRODUCTS.map(product => [product, has_broker && commands[product] ? countAccounts(python_command, broker_path, product) : 0]));
    return { host: detectHost(environment), commands, python_command, accounts, broker_path: has_broker ? broker_path : null, report_directory };
}

function readOption(all_arguments, name) {
    const index = all_arguments.indexOf(`--${name}`);
    return index === -1 ? undefined : all_arguments[index + 1];
}

if (process.argv[1] && realpathSync(process.argv[1]) === realpathSync(fileURLToPath(import.meta.url))) {
    const all_arguments = process.argv.slice(2);
    const facts = gatherFacts(process.env, readOption(all_arguments, 'broker'), readOption(all_arguments, 'report-directory') ?? '.');
    process.stdout.write(`${JSON.stringify(planAttempts(facts), null, 2)}\n`);
}
