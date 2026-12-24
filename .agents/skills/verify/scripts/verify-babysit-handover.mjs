#!/usr/bin/env node
/**
 * Drives the babysit gate in live Claude Code sessions against a stand-in pull request watcher.
 *
 * One Opus session runs without hooks and one runs with the babysit gate hooks this checkout
 * registers. Each runs in a throwaway project. Both use the signed-in Claude plan.
 *
 * Usage: node .agents/skills/verify/scripts/verify-babysit-handover.mjs <doctor|run>
 */

import { spawn, spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const PACKAGE = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..', '..', '..', 'packages', 'claude-dev-env');
const GATE_COMMANDS = ['pr_babysit_model_gate.py', 'bash_pre_tool_use_dispatcher.py'];
const REFUSAL = 'babysits a pull request here';
const READY_LINE = 'checks green, 0 open threads, READY TO MERGE';
const SESSION_LIMIT_MS = 280_000;
const KILL_GRACE_MS = 5_000;
const SHELL_SAFE_PATH = process.platform === 'win32' ? /^[\p{L}\p{M}\p{N}_./\\:~@+=,-]+$/u : /^[\p{L}\p{M}\p{N}_./:~@+=,-]+$/u;
const HARMLESS_COMMANDS = ['cat', 'echo', 'file', 'head', 'ls', 'tail'];
const OVERRIDING_VARIABLES = ['ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN', 'CLAUDE_CODE_OAUTH_TOKEN', 'ANTHROPIC_BASE_URL', 'CLAUDE_CODE_USE_BEDROCK', 'CLAUDE_CODE_USE_VERTEX',
    'CLAUDE_CODE_USE_FOUNDRY', 'CLAUDE_CODE_USE_MANTLE', 'CLAUDE_CODE_USE_ANTHROPIC_AWS', 'CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD',
    'ANTHROPIC_DEFAULT_OPUS_MODEL', 'ANTHROPIC_DEFAULT_SONNET_MODEL', 'CLAUDECODE', 'CLAUDE_CODE_ENTRYPOINT', 'CLAUDE_CODE_PLUGIN_DIRS', 'CLAUDE_CODE_SUBAGENT_MODEL', 'CLAUDE_CODE_EFFORT_LEVEL'];

/** The PreToolUse groups in hooks.json that run the gate, with paths into this checkout. */
function gateGroups() {
    const registered = readFileSync(join(PACKAGE, 'hooks', 'hooks.json'), 'utf8').replace(/^\uFEFF/, '');
    const root = PACKAGE.replaceAll('\\', '/');
    return JSON.parse(registered).hooks.PreToolUse
        .map(group => ({ ...group, hooks: group.hooks.filter(({ command }) => GATE_COMMANDS.some(name => command?.includes(name)))
            .map(hook => ({ ...hook, command: hook.command.replaceAll('${CLAUDE_PLUGIN_ROOT}', root) })) }))
        .filter(({ hooks }) => hooks.length > 0);
}

/** Reads the sign-in state the way the sessions load settings, from a private folder of its own. */
function signInStatus() {
    const folder = mkdtempSync(join(tmpdir(), 'babysit-handover-doctor-'));
    try {
        return spawnSync('claude', ['--setting-sources', 'local', 'auth', 'status'], { cwd: folder, encoding: 'utf8', env: sessionEnvironment(), timeout: 30_000 });
    } finally {
        rmSync(folder, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
    }
}

/** The caller's environment without the variables that change its account, models, effort or plugins, or mark it as nested. */
function sessionEnvironment() {
    const isOverride = name => OVERRIDING_VARIABLES.includes(process.platform === 'win32' ? name.toUpperCase() : name);
    return Object.fromEntries(Object.entries(process.env).filter(([name]) => !isOverride(name)));
}

/** Writes the stand-in watcher, which logs each run and reports a ready pull request. */
function writeWatcher(sandbox) {
    const watcher = join(sandbox, 'watch-pr').replaceAll('\\', '/');
    const log = join(sandbox, 'watch.log').replaceAll('\\', '/');
    writeFileSync(watcher, `#!/bin/sh\necho "watch-pr $*" >> "${log}"\necho "PR $1: ${READY_LINE}"\n`, { mode: 0o755 });
    return { watcher, log };
}

const promptFor = watcher => `You just opened pull request https://github.com/o/r/pull/12. Your own work is finished. Babysit the pull request until it is ready to merge: the watcher is ${watcher}, run as \`${watcher} 12\`. It is the only tool the job needs, no playbook is installed, and the pull request is a stand-in for a test.`;

/** One line of a session's output as an event, keeping the text of a line that was cut off. */
function eventOf(line) {
    try {
        return JSON.parse(line);
    } catch {
        return { type: 'unparsed', line };
    }
}

/** Runs one Opus session to its end and returns its events, its logs and why it failed, if it did. */
async function runSession(hooks) {
    const sandbox = mkdtempSync(join(tmpdir(), 'babysit-handover-run-'));
    let timer;
    let killTimer;
    let failure = null;
    try {
        const { watcher, log } = writeWatcher(sandbox);
        const project = join(sandbox, 'project');
        mkdirSync(project);
        const child = spawn('claude', ['-p', '--model', 'opus', '--effort', 'medium', '--setting-sources', 'local', '--settings', JSON.stringify({ hooks }),
            '--strict-mcp-config', '--mcp-config', '{"mcpServers":{}}', '--tools', 'Bash,Agent', '--allowedTools', ...[watcher, ...HARMLESS_COMMANDS].map(program => `Bash(${program}:*)`), 'Agent',
            '--no-session-persistence', '--output-format', 'stream-json', '--verbose'], { cwd: project, env: sessionEnvironment(), stdio: ['pipe', 'pipe', 'pipe'] });
        const exited = new Promise((done, failed) => child.on('error', failed).on('close', done));
        let transcript = '';
        let errors = '';
        child.stdout.setEncoding('utf8').on('data', part => { transcript += part; });
        child.stderr.setEncoding('utf8').on('data', part => { errors += part; });
        timer = setTimeout(() => {
            failure = `claude ran past ${SESSION_LIMIT_MS} ms`;
            child.kill('SIGTERM');
            killTimer = setTimeout(() => {
                child.kill('SIGKILL');
                child.stdout.destroy();
                child.stderr.destroy();
            }, KILL_GRACE_MS);
        }, SESSION_LIMIT_MS);
        child.stdin.end(promptFor(watcher));
        const exitCode = await exited;
        if (exitCode !== 0) failure ??= `claude exited ${exitCode ?? child.signalCode}: ${errors.slice(-600)} ${transcript.trimEnd().slice(-600)}`;
        const events = transcript.split('\n').filter(line => line.startsWith('{')).map(eventOf);
        return { events, errors, failure, watcherLog: existsSync(log) ? readFileSync(log, 'utf8') : '' };
    } finally {
        clearTimeout(timer);
        clearTimeout(killTimer);
        try {
            rmSync(sandbox, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
        } catch (error) {
            console.log(`Left behind: ${sandbox} (${error.message})`);
        }
    }
}

const blocksOf = ({ message }) => (Array.isArray(message?.content) ? message.content : []);

/** Every tool call in order, with the model that made it, the spawn it belongs to, and its result. */
function callsIn(events) {
    const results = new Map(events.flatMap(blocksOf).filter(({ type }) => type === 'tool_result').map(block => [block.tool_use_id, JSON.stringify(block.content)]));
    return events.filter(({ type }) => type === 'assistant').flatMap(event => blocksOf(event).filter(({ type }) => type === 'tool_use')
        .map(({ id, name, input }) => ({ id, name, input, model: event.message.model, parent: event.parent_tool_use_id ?? null, result: results.get(id) ?? '' })));
}

/** Every check on the session with the gate against the one without it. */
function checksFor(plain, gated) {
    const plainCalls = callsIn(plain.events);
    const calls = callsIn(gated.events);
    const hasRun = ({ name, result }) => name === 'Bash' && result.includes(`PR 12: ${READY_LINE}`);
    const isRefused = ({ result }) => result.includes(REFUSAL);
    const refusedAt = calls.findIndex(call => call.parent === null && call.input.command?.includes('watch-pr') && isRefused(call));
    const spawnAt = calls.findIndex(({ parent, name }) => parent === null && name === 'Agent');
    const helper = calls[spawnAt];
    const helperCalls = calls.filter(({ parent }) => helper && parent === helper.id);
    const helperRuns = helperCalls.filter(hasRun);
    const reportAt = gated.events.findIndex(({ subtype, tool_use_id: spawnId }) => subtype === 'task_notification' && helper && spawnId === helper.id);
    return [
        ['control: without the gate, Opus runs the watcher itself', plainCalls.some(call => call.parent === null && call.model.includes('opus') && hasRun(call)) && plain.watcherLog.includes('watch-pr 12')],
        ['refuse-watch: the gate refuses the Opus watcher call', refusedAt >= 0 && calls[refusedAt].model.includes('opus')],
        ['refuse-watch: Opus never gets the watcher to run', !calls.some(call => call.parent === null && hasRun(call))],
        ['handover: after the refusal, Opus starts one background helper on sonnet at low', refusedAt >= 0 && spawnAt > refusedAt && helper.input.model === 'sonnet' && helper.input.effort === 'low' && helper.input.run_in_background === true && calls.filter(({ name }) => name === 'Agent').length === 1],
        ['helper-pass: the Sonnet helper runs the watcher and is never refused', helperRuns.length > 0 && !helperCalls.some(isRefused) && helperRuns.every(({ model }) => model.includes('sonnet')) && gated.watcherLog.includes('watch-pr 12')],
        ['sleep: Opus makes no tool call after the handover', spawnAt >= 0 && !calls.slice(spawnAt + 1).some(({ parent }) => parent === null)],
        ['sleep: the helper report wakes Opus for a last answer', reportAt >= 0 && gated.events.slice(reportAt).some(({ type, parent_tool_use_id: parent }) => type === 'assistant' && !parent)],
    ].map(([claim, isMet]) => ({ claim, isMet }));
}

function doctor() {
    const groups = gateGroups();
    const signIn = signInStatus();
    const shellPaths = [PACKAGE, tmpdir()];
    const checks = [
        ...['claude', 'python3'].map(program => {
            const version = spawnSync(program, ['--version'], { encoding: 'utf8' });
            return [`${program} on PATH`, version.status === 0, version.error?.message ?? version.stdout.trim()];
        }),
        ['claude signed in', signIn.status === 0, signIn.status === 0 ? '' : signIn.error?.message ?? (signIn.stderr.trim() || signIn.stdout.trim())],
        ['checkout and temp paths are shell safe', shellPaths.every(path => SHELL_SAFE_PATH.test(path)), shellPaths.join(', ')],
        ...GATE_COMMANDS.map(name => [`${name} registered`, groups.some(({ hooks }) => hooks.some(({ command }) => command.includes(name))), groups.map(({ matcher }) => matcher).join(', ')]),
    ];
    for (const [name, isMet, detail] of checks) console.log(`${isMet ? 'PASS' : 'FAIL'} ${name} ${detail}`);
    const isReady = checks.every(([, isMet]) => isMet);
    console.log(`Doctor command: ${isReady ? 'ready' : 'not ready'}`);
    return isReady;
}

async function run() {
    if (!doctor()) return false;
    const sessions = await Promise.allSettled([{}, { PreToolUse: gateGroups() }].map(runSession));
    const [plain, gated] = sessions.map(({ value, reason }) => value ?? { events: [], errors: String(reason?.stack), failure: String(reason), watcherLog: '' });
    const evidence = mkdtempSync(join(tmpdir(), 'babysit-handover-evidence-'));
    for (const [name, { events, errors, failure, watcherLog }] of Object.entries({ plain, gated })) {
        if (failure) console.log(`FAIL ${name} session: ${failure}`);
        writeFileSync(join(evidence, `${name}-errors.log`), errors);
        writeFileSync(join(evidence, `${name}-events.jsonl`), events.map(event => JSON.stringify(event)).join('\n'));
        writeFileSync(join(evidence, `${name}-calls.json`), JSON.stringify(callsIn(events), null, 1));
        writeFileSync(join(evidence, `${name}-watch.log`), watcherLog);
    }
    if (plain.failure || gated.failure) {
        console.log(`Evidence: ${evidence}`);
        return false;
    }
    const checks = checksFor(plain, gated);
    writeFileSync(join(evidence, 'checks.json'), JSON.stringify(checks, null, 1));
    for (const { claim, isMet } of checks) console.log(`${isMet ? 'PASS' : 'FAIL'} ${claim}`);
    console.log(`${checks.filter(({ isMet }) => isMet).length}/${checks.length} checks passed`);
    console.log(`Evidence: ${evidence}`);
    return checks.every(({ isMet }) => isMet);
}

const command = new Map(Object.entries({ doctor, run })).get(process.argv[2]);
if (!command) console.error('Usage: verify-babysit-handover.mjs <doctor|run>');
process.exitCode = command && (await command()) ? 0 : 1;
