/**
 * The unattended adapter ships with every install and stays off until a local opt-in file turns it on.
 */

import { test } from 'node:test';
import { strict as assert } from 'node:assert';
import { spawnSync } from 'node:child_process';
import { existsSync, lstatSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { delimiter, dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const PACKAGE_ROOT = dirname(dirname(fileURLToPath(import.meta.url)));
const OPT_IN_FILE_NAME = 'unattended-adapter.json';
const BATCHING_PARAGRAPH = JSON.parse(
    readFileSync(join(PACKAGE_ROOT, '_shared', 'unattended-adapter', 'unattended.json'), 'utf8'),
).batching_paragraph;

function runInstaller(context, installArguments) {
    const sandbox = mkdtempSync(join(tmpdir(), 'cde-unattended-'));
    context.after(() => rmSync(sandbox, { recursive: true, force: true }));
    const homeDirectory = join(sandbox, 'home');
    const installRun = spawnSync(process.execPath, [join(PACKAGE_ROOT, 'bin', 'install.mjs'), ...installArguments(sandbox)], {
        cwd: PACKAGE_ROOT,
        encoding: 'utf8',
        env: {
            ...process.env,
            CLAUDE_CONFIG_DIR: undefined,
            LLM_SETTINGS_PROFILES_ROOT: undefined,
            CLAUDE_DEV_ENV_INSTALL_FAULT: undefined,
            CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE: undefined,
            CDE_INSTALL_PSTACK: '0',
            CDE_INSTALL_DEEPSTACK: '0',
            CDE_INSTALL_PELE: '0',
            CDE_INSTALL_USAGE_WRAPUP: '0',
            CDE_INSTALL_SUBAGENT_MODELS: '0',
            CDE_INSTALL_SECURITY_GUIDANCE: '0',
            CDE_INSTALL_IBELICK_SKILLS: '0',
            CDE_INSTALL_SESSION_STRIP: '0',
            CDE_INSTALL_STANDING_RULES: '0',
            HOME: homeDirectory,
            USERPROFILE: homeDirectory,
            APPDATA: join(homeDirectory, 'AppData', 'Roaming'),
            CODEX_HOME: join(homeDirectory, '.codex'),
            GIT_CONFIG_GLOBAL: join(homeDirectory, '.gitconfig'),
            TEMP: homeDirectory,
            TMP: homeDirectory,
            npm_config_prefix: undefined,
            npm_config_global_prefix: join(homeDirectory, 'no-global-prefix'),
        },
    });
    assert.equal(installRun.status, 0, installRun.stderr);
    return { sandbox, homeDirectory };
}

function installIntoTarget(context) {
    const targetArguments = sandbox => ['--target', join(sandbox, 'test-home')];
    const { sandbox, homeDirectory } = runInstaller(context, targetArguments);
    const targetDirectory = join(sandbox, 'test-home');
    return { sandbox, homeDirectory, targetDirectory, configDirectory: targetDirectory };
}

function installIntoFreshHome(context) {
    const { sandbox, homeDirectory } = runInstaller(context, () => []);
    return { sandbox, homeDirectory, targetDirectory: join(homeDirectory, '.claude'), configDirectory: undefined };
}

function pythonCommand() {
    for (const eachCommand of ['python3', 'python']) {
        const probe = spawnSync(eachCommand, ['-c', 'import sys; print(sys.executable)'], { encoding: 'utf8' });
        if (probe.status === 0 && probe.stdout.trim()) {
            return probe.stdout.trim();
        }
    }
    throw new Error('no python on PATH');
}

function pathWithoutClaude() {
    const allClaudeNames = ['claude', 'claude.exe', 'claude.cmd'];
    return (process.env.PATH ?? '')
        .split(delimiter)
        .filter(eachDirectory => !allClaudeNames.some(eachName => existsSync(join(eachDirectory, eachName))))
        .join(delimiter);
}

function runInstalledHook(install, relativeHookPath, stdinText, extraEnvironment) {
    return spawnSync(pythonCommand(), [join(install.targetDirectory, 'hooks', ...relativeHookPath.split('/'))], {
        input: stdinText,
        encoding: 'utf8',
        env: {
            ...process.env,
            HOME: install.homeDirectory,
            USERPROFILE: install.homeDirectory,
            CLAUDE_CONFIG_DIR: install.configDirectory,
            CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE: undefined,
            CLAUDE_PID: undefined,
            CLAUDE_TURN_REVIEW_CHILD: undefined,
            CLAUDE_CODE_TASK_LIST_ID: undefined,
            PATH: pathWithoutClaude(),
            ...extraEnvironment,
        },
    });
}

function sessionStartContext(install, extraEnvironment) {
    const hookRun = runInstalledHook(
        install,
        'session/working_style_prompt.py',
        JSON.stringify({ hook_event_name: 'SessionStart', source: 'startup' }),
        extraEnvironment,
    );
    assert.equal(hookRun.status, 0, hookRun.stderr);
    return hookRun.stdout.trim() ? JSON.parse(hookRun.stdout).hookSpecificOutput.additionalContext : null;
}

function stopGateSavedNote(install, extraEnvironment) {
    const notesDirectory = mkdtempSync(join(install.sandbox, 'notes-'));
    const transcriptPath = join(install.sandbox, 'transcript.jsonl');
    writeFileSync(transcriptPath, [
        JSON.stringify({ type: 'user', message: { role: 'user', content: 'Export the APKs and submit them' } }),
        JSON.stringify({ type: 'assistant', message: { role: 'assistant', content: [{ type: 'tool_use', id: 'id-Bash', name: 'Bash', input: {} }] } }),
    ].join('\n'));
    const payload = { hook_event_name: 'Stop', session_id: 's-unattended', turn_id: 'turn-unattended', transcript_path: transcriptPath, stop_hook_active: false };
    const hookRun = runInstalledHook(install, 'blocking/open_tasks_stop_gate.py', JSON.stringify(payload), {
        TMPDIR: notesDirectory,
        TEMP: notesDirectory,
        TMP: notesDirectory,
        ...extraEnvironment,
    });
    assert.equal(hookRun.status, 0, hookRun.stderr);
    assert.equal(hookRun.stdout, '');
    return existsSync(join(notesDirectory, 'claude-reply-findings-s-unattended.jsonl'));
}

function filesNamed(rootDirectory, fileName) {
    if (!existsSync(rootDirectory)) {
        return [];
    }
    return readdirSync(rootDirectory, { recursive: true }).filter(eachPath => eachPath.split(/[\\/]/).at(-1) === fileName);
}

test('install into a target folder ships the adapter and its instruction source and writes no opt-in', (context) => {
    const install = installIntoTarget(context);
    const adapterDirectory = join(install.targetDirectory, '_shared', 'unattended-adapter');

    assert.ok(existsSync(join(adapterDirectory, 'unattended.json')));
    assert.ok(existsSync(join(adapterDirectory, 'scripts', 'unattended_adapter.py')));
    assert.deepEqual(filesNamed(install.targetDirectory, OPT_IN_FILE_NAME), []);
    assert.deepEqual(filesNamed(`${install.targetDirectory}.agents`, OPT_IN_FILE_NAME), []);
    assert.deepEqual(filesNamed(install.homeDirectory, OPT_IN_FILE_NAME), []);
});

test('a fresh install leaves the SessionStart notes and the Stop gate unchanged in an unattended run', (context) => {
    const install = installIntoTarget(context);
    const unattended = { CLAUDE_CODE_SESSION_ATTENDED: '0' };
    const attended = { CLAUDE_CODE_SESSION_ATTENDED: '1' };

    assert.equal(sessionStartContext(install, unattended), sessionStartContext(install, attended));
    assert.notEqual(sessionStartContext(install, unattended), BATCHING_PARAGRAPH);
    assert.equal(stopGateSavedNote(install, unattended), true);
});

test('a run under the target folder loads the adapter once the opt-in file is there', (context) => {
    const install = installIntoTarget(context);
    const optInPath = join(install.targetDirectory, OPT_IN_FILE_NAME);
    const unattended = { CLAUDE_CODE_SESSION_ATTENDED: '0' };
    const attended = { CLAUDE_CODE_SESSION_ATTENDED: '1' };
    const attendedNotes = sessionStartContext(install, attended);

    writeFileSync(optInPath, JSON.stringify({ enabled: true }));
    assert.equal(sessionStartContext(install, unattended), null);
    assert.equal(stopGateSavedNote(install, unattended), false);
    assert.equal(sessionStartContext(install, attended), attendedNotes);
    assert.equal(stopGateSavedNote(install, attended), true);

    writeFileSync(optInPath, JSON.stringify({ enabled: true, send_batching_paragraph: true }));
    assert.equal(sessionStartContext(install, unattended), BATCHING_PARAGRAPH);
    assert.equal(sessionStartContext(install, attended), attendedNotes);
});

test('a fresh install with no CLAUDE_CONFIG_DIR loads the adapter through the linked hooks folder', (context) => {
    const install = installIntoFreshHome(context);
    const unattended = { CLAUDE_CODE_SESSION_ATTENDED: '0' };
    const attended = { CLAUDE_CODE_SESSION_ATTENDED: '1' };
    const attendedNotes = sessionStartContext(install, attended);

    assert.ok(lstatSync(join(install.targetDirectory, 'hooks')).isSymbolicLink());
    assert.equal(stopGateSavedNote(install, unattended), true);

    writeFileSync(join(install.targetDirectory, OPT_IN_FILE_NAME), JSON.stringify({ enabled: true }));
    assert.equal(sessionStartContext(install, unattended), null);
    assert.equal(stopGateSavedNote(install, unattended), false);
    assert.equal(sessionStartContext(install, attended), attendedNotes);
    assert.equal(stopGateSavedNote(install, attended), true);
});

function assertAccountRunWithBrokerOptInLoadsTheAdapter(install, accountHome) {
    const optInPath = join(install.targetDirectory, OPT_IN_FILE_NAME);
    const account = { ...install, configDirectory: accountHome };
    const attended = { CLAUDE_CODE_SESSION_ATTENDED: '1', CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE: optInPath };
    const unattended = { CLAUDE_CODE_SESSION_ATTENDED: '0', CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE: optInPath };
    const attendedNotes = sessionStartContext(account, attended);

    assert.notEqual(attendedNotes, null);
    writeFileSync(optInPath, JSON.stringify({ enabled: true }));
    assert.equal(sessionStartContext(account, unattended), null);
    assert.equal(stopGateSavedNote(account, unattended), false);
    assert.equal(sessionStartContext(account, attended), attendedNotes);
    assert.equal(stopGateSavedNote(account, attended), true);
}

test('a run on an account home with no _shared, given the opt-in path the broker hands its child, loads the adapter through the linked hooks folder', (context) => {
    const install = installIntoFreshHome(context);
    const accountHome = join(install.homeDirectory, '.claude-profiles', 'second');
    mkdirSync(accountHome, { recursive: true });

    assert.ok(!existsSync(join(accountHome, '_shared')));
    assertAccountRunWithBrokerOptInLoadsTheAdapter(install, accountHome);
});

test('a run on an account home the profile script linked, given the opt-in path the broker hands its child, keeps loading the adapter', (context) => {
    const install = installIntoFreshHome(context);
    const accountHome = join(install.homeDirectory, '.claude-profiles', 'linked');
    const profileRun = spawnSync(pythonCommand(), [
        join(install.targetDirectory, 'scripts', 'claude_account_profile.py'),
        '--main-home', install.targetDirectory,
        '--profile-home', accountHome,
        '--launcher-directory', join(install.sandbox, 'launchers'),
    ], { encoding: 'utf8', env: { ...process.env, HOME: install.homeDirectory, USERPROFILE: install.homeDirectory } });

    assert.equal(profileRun.status, 0, profileRun.stderr);
    assert.ok(existsSync(join(accountHome, '_shared', 'unattended-adapter', 'scripts', 'unattended_adapter.py')));
    assertAccountRunWithBrokerOptInLoadsTheAdapter(install, accountHome);
});

function hookOutcomes(install, extraEnvironment) {
    const sessionStartPayload = JSON.stringify({ hook_event_name: 'SessionStart', source: 'startup' });
    const allSessionStartOutcomes = ['session/working_style_prompt.py', 'session/task_tool_prompt.py'].map((eachHook) => {
        const hookRun = runInstalledHook(install, eachHook, sessionStartPayload, extraEnvironment);
        return { hook: eachHook, status: hookRun.status, stdout: hookRun.stdout, stderr: hookRun.stderr };
    });
    return [...allSessionStartOutcomes, { hook: 'blocking/open_tasks_stop_gate.py', savedNote: stopGateSavedNote(install, extraEnvironment) }];
}

const ALL_ADAPTER_BREAKS = [
    ['raises RuntimeError on import', () => "raise RuntimeError('adapter broke at import')\n"],
    ['has no is_adapter_active', (adapterText) => adapterText.replace('def is_adapter_active(', 'def renamed_is_adapter_active(')],
];

for (const [eachBreakName, eachBreak] of ALL_ADAPTER_BREAKS) {
    test(`an installed adapter that ${eachBreakName} leaves every hook as it is with no adapter on`, (context) => {
        const install = installIntoFreshHome(context);
        const adapterPath = join(install.targetDirectory, '_shared', 'unattended-adapter', 'scripts', 'unattended_adapter.py');
        const optInPath = join(install.targetDirectory, OPT_IN_FILE_NAME);
        const attended = { CLAUDE_CODE_SESSION_ATTENDED: '1' };
        const unattended = { CLAUDE_CODE_SESSION_ATTENDED: '0' };
        const intactAttendedOutcomes = hookOutcomes(install, attended);
        writeFileSync(optInPath, JSON.stringify({ enabled: true, send_batching_paragraph: true }));
        const intactUnattendedOutcomes = hookOutcomes(install, unattended);
        rmSync(optInPath);

        assert.deepEqual(intactAttendedOutcomes.map(eachOutcome => eachOutcome.status ?? eachOutcome.savedNote), [0, 0, true]);
        assert.deepEqual(intactUnattendedOutcomes.map(eachOutcome => eachOutcome.status ?? eachOutcome.savedNote), [0, 0, false]);
        assert.notDeepEqual(intactUnattendedOutcomes, intactAttendedOutcomes);
        writeFileSync(adapterPath, eachBreak(readFileSync(adapterPath, 'utf8')));
        assert.deepEqual(hookOutcomes(install, attended), intactAttendedOutcomes);
        assert.deepEqual(hookOutcomes(install, unattended), intactAttendedOutcomes);

        writeFileSync(optInPath, JSON.stringify({ enabled: true, send_batching_paragraph: true }));
        assert.deepEqual(hookOutcomes(install, attended), intactAttendedOutcomes);
        assert.deepEqual(hookOutcomes(install, unattended), intactAttendedOutcomes);
    });
}
