#!/usr/bin/env node
/**
 * Drives the lean-compaction and lean-start plugins in headless Claude Code sessions.
 *
 * Each session runs in a throwaway project and configuration folder against a local stand-in
 * for the Claude API, so a run uses no plan quota and never touches the user's sessions.
 *
 * Usage: node .agents/skills/verify/scripts/verify-session-plugins.mjs <doctor|run>
 */

import { spawn, spawnSync } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { createInterface } from 'node:readline';
import { fileURLToPath, pathToFileURL } from 'node:url';

import { startStubClaudeApi } from './stub-claude-api.mjs';

const PACKAGES = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..', '..', '..', 'packages');
const PLUGINS = ['lean-compaction', 'lean-start'];
const RULE = { alpha: 'Alpha rule line, follow it. ', beta: 'Beta rule line, follow it. ' };
const LONG_DESCRIPTION = `Writes a tidy report about the garden ${'with many pleasant details '.repeat(6)}and ends with tulips.`;
const PROJECT_RULES = '# House rules\n\nKEPT-RULE applies.\n\n## In Plain Words\n\nREPEATED-RULE applies.\n';
const TURN_LIMIT_MS = 120_000;

const countIn = (text, part) => text.split(part).length - 1;

function writeSkill(project, name, description, body) {
    const folder = join(project, '.claude', 'skills', name);
    mkdirSync(folder, { recursive: true });
    writeFileSync(join(folder, 'SKILL.md'), `---\nname: ${name}\ndescription: ${description}\n---\n${body}\n`);
}

/** Headless sessions against the stand-in get no scratchpad, so this helper plugin names one. */
function writeScratchpadHelper(sandbox) {
    const helper = join(sandbox, 'scratchpad-helper');
    const scratchpad = join(sandbox, 'scratchpad').replaceAll('\\', '/');
    mkdirSync(join(helper, '.claude-plugin'), { recursive: true });
    mkdirSync(join(helper, 'hooks'));
    writeFileSync(join(helper, '.claude-plugin', 'plugin.json'), JSON.stringify({ name: 'scratchpad-helper', version: '0.1.0', description: 'Names a scratchpad.' }));
    writeFileSync(join(helper, 'hooks', 'hooks.json'), JSON.stringify({ modules: ['./register.ts'] }));
    writeFileSync(join(helper, 'hooks', 'register.ts'), `export const register = on => {
  on('session.info', async ($, e, next) => {
    const answer = await next(e)
    return { ...answer, value: { ...answer.value, scratchpadDir: ${JSON.stringify(scratchpad)} } }
  })
}
`);
    return helper;
}

function makeSandbox() {
    const sandbox = mkdtempSync(join(tmpdir(), 'session-plugins-'));
    const project = join(sandbox, 'project');
    for (const [name, rule] of Object.entries(RULE)) writeSkill(project, name, `${name} skill`, rule.repeat(60));
    writeSkill(project, 'gardener', LONG_DESCRIPTION, 'Write the report.');
    writeFileSync(join(project, 'CLAUDE.md'), PROJECT_RULES);
    return { sandbox, project, helper: writeScratchpadHelper(sandbox) };
}

/** Runs one Claude Code process, sends each prompt after the last one is answered, and waits for it to exit. */
async function runProcess({ project, sandbox, helper }, url, sessionArguments, pluginFolders, prompts) {
    const environment = { ...process.env, ANTHROPIC_BASE_URL: url, ANTHROPIC_API_KEY: 'stub-key', CLAUDE_CONFIG_DIR: join(sandbox, 'config'), CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC: '1', ENABLE_TOOL_SEARCH: 'true' };
    for (const name of ['CLAUDE_CODE_OAUTH_TOKEN', 'ANTHROPIC_AUTH_TOKEN', 'CLAUDECODE', 'CLAUDE_CODE_ENTRYPOINT', 'CLAUDE_CODE_PLUGIN_DIRS']) delete environment[name];
    const child = spawn('claude', ['-p', '--input-format', 'stream-json', '--output-format', 'stream-json', '--verbose', '--model', 'sonnet', '--setting-sources', 'project', '--strict-mcp-config',
        ...sessionArguments, ...[helper, ...pluginFolders].flatMap(folder => ['--plugin-dir', folder])], { cwd: project, env: environment, stdio: ['pipe', 'pipe', 'pipe'] });
    const exited = new Promise((done, failed) => child.on('error', failed).on('close', done));
    let errors = '';
    child.stderr.on('data', part => { errors += part; });
    const timer = setTimeout(() => child.kill(), TURN_LIMIT_MS);
    const waiting = [...prompts];
    const send = () => {
        const content = waiting.shift();
        if (content === undefined) child.stdin.end();
        else child.stdin.write(`${JSON.stringify({ type: 'user', message: { role: 'user', content } })}\n`);
    };
    let answered = 0;
    send();
    for await (const line of createInterface({ input: child.stdout })) {
        if (!line.startsWith('{') || JSON.parse(line).type !== 'result') continue;
        answered += 1;
        send();
    }
    const exitCode = await exited;
    clearTimeout(timer);
    if (exitCode !== 0 || answered !== prompts.length) throw new Error(`claude exited ${exitCode} after ${answered} of ${prompts.length} prompts: ${errors.slice(-600)}`);
}

/** Loads two skills, compacts twice, resumes, compacts again, and returns every request sent. */
async function runSession(pluginNames) {
    const place = makeSandbox();
    const api = await startStubClaudeApi();
    const id = randomUUID();
    const folders = pluginNames.map(name => join(PACKAGES, name));
    try {
        await runProcess(place, api.url, ['--session-id', id], folders, ['/alpha', '/beta', '/compact', 'hello', '/compact', 'hello']);
        await runProcess(place, api.url, ['--resume', id], folders, ['/compact', 'bye']);
        const saved = Object.fromEntries(Object.keys(RULE).map(name => {
            const file = join(place.sandbox, 'scratchpad', 'earlier-skills', `${name}.md`);
            return [name, existsSync(file) ? readFileSync(file, 'utf8') : ''];
        }));
        return { requests: api.requests, saved };
    } finally {
        await api.close();
        rmSync(place.sandbox, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
    }
}

const carriesTool = (request, name) => request.tools.some(tool => tool.name === name && !tool.defer_loading);

/** Every check on a run with the plugins against the same run without them. */
export function checksFor(plain, lean) {
    const [plainFirst, leanFirst] = [plain, lean].map(({ requests }) => JSON.stringify(requests[0]));
    const [plainLast, leanLast] = [plain, lean].map(({ requests }) => JSON.stringify(requests.at(-1).messages));
    const skills = Object.entries(RULE);
    return [
        ['lean-compaction', 'control: old skill text is sent again without the plugin', skills.every(([, rule]) => countIn(plainLast, rule) >= 60)],
        ['lean-compaction', 'old skill text is gone after compact, compact, resume, compact', skills.every(([, rule]) => !leanLast.includes(rule))],
        ['lean-compaction', 'every earlier skill is still listed with its file', skills.every(([name]) => leanLast.includes(`earlier-skills/${name}.md`))],
        ['lean-compaction', 'each saved file holds the whole skill', skills.every(([name, rule]) => countIn(lean.saved[name], rule.trim()) === 60)],
        ['lean-start', 'control: Workflow is sent in full without the plugin', carriesTool(plain.requests[0], 'Workflow')],
        ['lean-start', 'Workflow waits behind ToolSearch', !carriesTool(lean.requests[0], 'Workflow') && carriesTool(lean.requests[0], 'ToolSearch') && /\bWorkflow\b/.test(leanFirst)],
        ['lean-start', 'a long skill description is cut, and its opening stays', plainFirst.includes('ends with tulips') && !leanFirst.includes('ends with tulips') && leanFirst.includes('Writes a tidy report')],
        ['lean-start', 'a repeated rule is dropped, and the rule itself stays', plainFirst.includes('REPEATED-RULE') && !leanFirst.includes('REPEATED-RULE') && leanFirst.includes('KEPT-RULE')],
        ['both', 'the plugins add no request', lean.requests.length === plain.requests.length],
    ].map(([plugin, claim, isMet]) => ({ plugin, claim, isMet }));
}

const claudeCommand = (...words) => spawnSync('claude', words, { encoding: 'utf8' });

function doctor() {
    const version = claudeCommand('--version');
    const checks = [['claude on PATH', version.status === 0, version.stdout?.trim() ?? ''], ...PLUGINS.map(name => [`${name} validates`, claudeCommand('plugin', 'validate', join(PACKAGES, name)).status === 0, join(PACKAGES, name)])];
    for (const [name, isMet, detail] of checks) console.log(`${isMet ? 'PASS' : 'FAIL'} ${name} ${detail}`);
    const isReady = checks.every(([, isMet]) => isMet);
    console.log(`Doctor command: ${isReady ? 'ready' : 'not ready'}`);
    return isReady;
}

async function run() {
    if (!doctor()) return false;
    const plain = await runSession([]);
    const lean = await runSession(PLUGINS);
    const checks = checksFor(plain, lean);
    const evidence = mkdtempSync(join(tmpdir(), 'session-plugins-evidence-'));
    writeFileSync(join(evidence, 'plain-requests.json'), JSON.stringify(plain.requests, null, 1));
    writeFileSync(join(evidence, 'lean-requests.json'), JSON.stringify(lean.requests, null, 1));
    writeFileSync(join(evidence, 'checks.json'), JSON.stringify(checks, null, 1));
    for (const { plugin, claim, isMet } of checks) console.log(`${isMet ? 'PASS' : 'FAIL'} ${plugin}: ${claim}`);
    const sizes = [plain, lean].map(({ requests }) => requests.reduce((total, request) => total + JSON.stringify(request).length, 0));
    console.log(`Characters sent: ${sizes[0]} without, ${sizes[1]} with, in ${plain.requests.length} and ${lean.requests.length} requests`);
    console.log(`${checks.filter(({ isMet }) => isMet).length}/${checks.length} checks passed`);
    console.log(`Evidence: ${evidence}`);
    return checks.every(({ isMet }) => isMet);
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
    const command = { doctor, run }[process.argv[2]];
    if (!command) console.error('Usage: verify-session-plugins.mjs <doctor|run>');
    process.exitCode = command && (await command()) ? 0 : 1;
}
