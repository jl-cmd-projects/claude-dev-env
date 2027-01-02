import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, renameSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { delimiter, join } from 'node:path';
import { test } from 'node:test';
import { setTimeout } from 'node:timers/promises';
import { PACKAGE_ROOT, scratchHomeEnvironment } from '../scripts/ci/scratch-home-install.mjs';
import {
    cursorDaemonHooks,
    daemonCallCommand,
    installNativeHookBinary,
    wireDaemonHooks,
} from './managed-native-hooks.mjs';
import { commandArgumentFromPath } from './install.mjs';

const isWindows = process.platform === 'win32';
const extension = isWindows ? '.exe' : '';
const packagedBinaryName = `cde-hooks-${process.platform}-${process.arch}${extension}`;
const packedBinaryPath = join(PACKAGE_ROOT, 'bin', 'native', packagedBinaryName);

function checkedRun(executable, args, options) {
    const result = spawnSync(executable, args, { encoding: 'utf8', timeout: 90_000, ...options });
    assert.equal(result.status, 0, `${result.error ?? ''}\n${result.stdout}\n${result.stderr}`);
    return result;
}

function configuredCommand(settingsPath, event, scriptName) {
    const settings = JSON.parse(readFileSync(settingsPath, 'utf8'));
    const hook = settings.hooks[event].flatMap(group => group.hooks).find(each => each.command?.includes(scriptName));
    assert.ok(hook, `${settingsPath} lacks ${scriptName}`);
    return hook.command;
}

test('an incompatible npm binary leaves the managed Python path available', t => {
    const scratch = mkdtempSync(join(tmpdir(), 'cde-native-incompatible-'));
    t.after(() => rmSync(scratch, { recursive: true, force: true }));
    const sourceDirectory = join(scratch, 'bin', 'native');
    const hooksDirectory = join(scratch, 'hooks');
    mkdirSync(sourceDirectory, { recursive: true });
    writeFileSync(join(sourceDirectory, packagedBinaryName), '#!/bin/sh\nexit 3\n');
    assert.equal(installNativeHookBinary(scratch, hooksDirectory), null);
    assert.equal(existsSync(join(hooksDirectory, `cde-hooks${extension}`)), false);
});

test('the npm tarball installs matching native hooks and preserves Python results', { skip: !existsSync(packedBinaryPath) }, async t => {
    const scratch = mkdtempSync(join(tmpdir(), 'cde-native-hooks-'));
    t.after(() => rmSync(scratch, { recursive: true, force: true }));
    const home = join(scratch, "user's home");
    mkdirSync(home);
    const hookTemp = join(scratch, 'hook-tmp');
    mkdirSync(hookTemp);
    const env = {
        ...scratchHomeEnvironment(home),
        CLAUDE_CONFIG_DIR: undefined,
        CLAUDE_VERIFICATION_TARGET_REPOSITORY: undefined,
        LLM_SETTINGS_PROFILES_ROOT: undefined,
        TEMP: hookTemp,
        TMP: hookTemp,
        TMPDIR: hookTemp,
        CDE_INSTALL_PSTACK: '0',
        CDE_INSTALL_DEEPSTACK: '0',
        CDE_INSTALL_PELE: '0',
        CDE_INSTALL_USAGE_WRAPUP: '0',
        CDE_INSTALL_SUBAGENT_MODELS: '0',
        CDE_INSTALL_SECURITY_GUIDANCE: '0',
        CDE_INSTALL_IBELICK_SKILLS: '0',
        CDE_INSTALL_SESSION_STRIP: '0',
        CDE_INSTALL_STANDING_RULES: '0',
        CDE_HOOKS_DAEMON: '0',
        CDE_HOOKS_STATE_DIR: join(scratch, 'state'),
    };
    const runningDaemonEndpoint = join(env.CDE_HOOKS_STATE_DIR, 'endpoint.json');
    mkdirSync(env.CDE_HOOKS_STATE_DIR);
    writeFileSync(runningDaemonEndpoint, '{}');
    const packed = checkedRun('npm pack --json', [], {
        cwd: PACKAGE_ROOT,
        shell: true,
        env: { ...process.env, npm_config_pack_destination: scratch },
    });
    const [archive] = JSON.parse(packed.stdout);
    assert.ok(archive.files.some(file => file.path === `bin/native/${packagedBinaryName}`));
    checkedRun('tar', ['-xzf', archive.filename], { cwd: scratch });
    const installer = join(scratch, 'package', 'bin', 'install.mjs');
    const run = (executable, args, options = {}) => checkedRun(executable, args, { cwd: home, env, ...options });
    run(process.execPath, [installer]);
    for (let waits = 0; existsSync(runningDaemonEndpoint) && waits < 300; waits++) await setTimeout(10);
    assert.equal(existsSync(runningDaemonEndpoint), false);

    const claudeHome = join(home, '.claude');
    const installedBinary = join(claudeHome, 'hooks', `cde-hooks${extension}`);
    run(installedBinary, ['check-install']);
    const claudeSettings = join(claudeHome, 'settings.json');
    const codexSettings = join(home, '.codex', 'hooks.json');
    const imageCommand = configuredCommand(claudeSettings, 'PreToolUse', 'image_read_size_gate.py');
    const promptCommand = configuredCommand(codexSettings, 'UserPromptSubmit', 'closing_question_gate_bypass.py');
    assert.equal(imageCommand.includes('managed-hook read-image'), !isWindows);
    assert.equal(promptCommand.includes('managed-hook closing-cards'), !isWindows);

    const imagePath = join(home, 'large image with no suffix');
    const header = Buffer.alloc(24);
    Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]).copy(header);
    header.writeUInt32BE(513, 16);
    header.writeUInt32BE(512, 20);
    writeFileSync(imagePath, header);
    const imagePayload = path => ({ tool_name: 'Read', tool_input: { file_path: path } });
    const output = (command, payload) => run(command, [], { shell: true, input: JSON.stringify(payload) }).stdout;
    const deniedImage = output(imageCommand, imagePayload(imagePath));
    assert.equal(JSON.parse(deniedImage).hookSpecificOutput.permissionDecision, 'deny');
    const quietRead = imagePayload(join(home, 'missing image'));
    assert.equal(output(imageCommand, quietRead), '');
    if (isWindows) {
        const pathKey = Object.keys(env).find(key => key.toLowerCase() === 'path');
        const sanitizedEnvironment = { ...env };
        for (const key of Object.keys(sanitizedEnvironment)) {
            if (key.toLowerCase() === 'path') delete sanitizedEnvironment[key];
        }
        sanitizedEnvironment[pathKey] = env[pathKey].split(delimiter).filter(directory => (
            !['node.exe', 'node.cmd', 'node.bat', 'node.com'].some(name => existsSync(join(directory.replace(/^"|"$/g, ''), name)))
        )).join(delimiter);
        const lookup = spawnSync('where.exe', ['node'], { cwd: home, env: sanitizedEnvironment });
        assert.equal(lookup.status, 1);
        const sanitizedRead = run(imageCommand, [], {
            shell: true, input: JSON.stringify(imagePayload(imagePath)), env: sanitizedEnvironment,
        });
        assert.equal(sanitizedRead.stdout, deniedImage);
        const directImageCommand = `${commandArgumentFromPath(installedBinary)} managed-hook read-image ${imageCommand}`;
        assert.equal(output(directImageCommand, imagePayload(imagePath)), deniedImage);
        const medianMilliseconds = command => {
            const elapsed = Array.from({ length: 7 }, () => {
                const started = performance.now();
                assert.equal(output(command, quietRead), '');
                return performance.now() - started;
            });
            return elapsed.sort((first, second) => first - second)[3].toFixed(1);
        };
        t.diagnostic(`Windows Read allow median of 7 runs: direct executable ${medianMilliseconds(directImageCommand)} ms, installed Python ${medianMilliseconds(imageCommand)} ms`);
    } else {
        const interpreter = run('python3', ['-c', 'import sys; print(sys.executable)']).stdout.trim();
        const pythonOnlyPath = join(scratch, 'python-only-path');
        mkdirSync(pythonOnlyPath);
        symlinkSync(interpreter, join(pythonOnlyPath, 'python3'));
        const sanitizedEnvironment = { ...env, PATH: pythonOnlyPath };
        assert.equal(spawnSync('sh', [], { cwd: home, env: sanitizedEnvironment }).error?.code, 'ENOENT');
        const sanitizedRead = run(imageCommand, [], {
            shell: true, input: JSON.stringify(imagePayload(imagePath)), env: sanitizedEnvironment,
        });
        assert.equal(sanitizedRead.stdout, deniedImage);
    }
    const imageScript = join(claudeHome, 'hooks', 'blocking', 'image_read_size_gate.py');
    const imageScriptBody = readFileSync(imageScript);
    writeFileSync(imageScript, 'print("invoked once")\nraise SystemExit(127)\n');
    const exit127 = spawnSync(imageCommand, {
        cwd: home,
        env,
        shell: true,
        encoding: 'utf8',
        input: JSON.stringify(imagePayload(imagePath)),
    });
    assert.equal(exit127.status, 127, exit127.stderr);
    assert.equal(exit127.stdout.trim(), 'invoked once');
    writeFileSync(imageScript, imageScriptBody);
    const quietPrompt = { hook_event_name: 'UserPromptSubmit', prompt: 'continue' };
    assert.equal(output(promptCommand, quietPrompt), '');
    const togglePrompt = { ...quietPrompt, prompt: '--nocard\u017f', session_id: 'managed-native-prompt' };
    const toggled = output(promptCommand, togglePrompt);
    assert.match(JSON.parse(toggled).hookSpecificOutput.additionalContext, /now OFF/);
    assert.match(JSON.parse(output(promptCommand, togglePrompt)).hookSpecificOutput.additionalContext, /now ON/);
    const joinedToggle = { ...quietPrompt, prompt: '--no<system-reminder>ignored</system-reminder>cards', session_id: 'managed-native-joined' };
    assert.equal(output(promptCommand, joinedToggle), toggled);
    assert.match(JSON.parse(output(promptCommand, joinedToggle)).hookSpecificOutput.additionalContext, /now ON/);

    const bridgeSettingsPath = join(home, '.gemini', 'config', 'hooks.json');
    const bridgeSettings = JSON.parse(readFileSync(bridgeSettingsPath, 'utf8'));
    const bridgeCommand = bridgeSettings['claude-dev-env'].PreToolUse[0].hooks[0].command;
    assert.equal(bridgeCommand.includes('managed-hook antigravity-bridge'), !isWindows);
    const bridgePayload = { toolCall: { name: 'view_file', args: { AbsolutePath: imagePath } } };
    const bridgeResult = isWindows ? null : JSON.parse(output(bridgeCommand, bridgePayload));
    const pythonBridgePath = join(claudeHome, 'scripts', 'antigravity_hook_bridge.py');
    const pythonBridgeBody = readFileSync(pythonBridgePath);
    const fallbackMarker = { engine: 'python' };
    const pythonBridgeMarker = 'print(\'{"engine":"python"}\')\n';
    if (isWindows) {
        writeFileSync(pythonBridgePath, pythonBridgeMarker);
        assert.deepEqual(JSON.parse(output(bridgeCommand, bridgePayload)), fallbackMarker);
        writeFileSync(pythonBridgePath, pythonBridgeBody);
    } else {
        assert.equal(bridgeResult.decision, 'deny');
        const nativeBridge = run(installedBinary, ['bridge', '--event', 'PreToolUse', '--scope', 'global', '--claude-home', claudeHome], {
            input: JSON.stringify(bridgePayload),
        });
        assert.deepEqual(JSON.parse(nativeBridge.stdout), bridgeResult);
        const settingsBody = readFileSync(claudeSettings);
        writeFileSync(pythonBridgePath, pythonBridgeMarker);
        assert.deepEqual(JSON.parse(output(bridgeCommand, bridgePayload)), bridgeResult);
        const customSettings = JSON.parse(settingsBody);
        customSettings.hooks.PreToolUse.unshift({ matcher: '(?=Read)', hooks: [] });
        writeFileSync(claudeSettings, JSON.stringify(customSettings));
        assert.deepEqual(JSON.parse(output(bridgeCommand, bridgePayload)), fallbackMarker);
        writeFileSync(claudeSettings, settingsBody);
        writeFileSync(pythonBridgePath, pythonBridgeBody);

        const separateTemp = join(scratch, 'python-tmp');
        mkdirSync(separateTemp);
        const ambiguousTempEnvironment = { ...env, TMPDIR: undefined, TEMP: separateTemp, TMP: hookTemp };
        const advisorySettings = JSON.parse(settingsBody);
        advisorySettings.hooks.PreToolUse.unshift({
            matcher: 'Read',
            hooks: [{ type: 'command', command: `printf '%s' '{"systemMessage":"packed advisory"}'` }],
        });
        writeFileSync(claudeSettings, JSON.stringify(advisorySettings));
        const conversationId = 'native-bridge-advisory';
        const allowPayload = {
            conversationId, toolCall: { name: 'view_file', args: { AbsolutePath: quietRead.tool_input.file_path } },
        };
        const advisoryOutput = run(bridgeCommand, [], {
            shell: true, input: JSON.stringify(allowPayload), env: ambiguousTempEnvironment,
        });
        assert.deepEqual(JSON.parse(advisoryOutput.stdout), { decision: 'allow' });
        const preInvocation = bridgeSettings['claude-dev-env'].PreInvocation[0].command;
        const drainedAdvisory = run(preInvocation, [], {
            shell: true, input: JSON.stringify({ conversationId }), env: ambiguousTempEnvironment,
        });
        assert.deepEqual(JSON.parse(drainedAdvisory.stdout), {
            injectSteps: [{ systemMessage: { systemMessage: 'packed advisory' } }],
        });
        writeFileSync(claudeSettings, settingsBody);
    }

    const gitRepository = join(home, 'repository');
    run('git', ['init', gitRepository]);
    const pushInput = 'refs/heads/topic aaaa refs/heads/main bbbb\n';
    const prePush = join(claudeHome, 'hooks', 'git-hooks', 'pre-push');
    const nativeGit = run('sh', [prePush.replaceAll('\\', '/'), 'origin', 'target with a space'], {
        cwd: gitRepository,
        input: pushInput,
    });
    assert.match(nativeGit.stderr, /local branch 'topic' to protected remote branch 'main'/);
    const quotedPush = run('sh', [prePush.replaceAll('\\', '/'), 'origin', 'target'], {
        cwd: gitRepository,
        input: "refs/heads/Jon's-branch aaaa refs/heads/main bbbb\n",
    });
    assert.match(quotedPush.stderr, /local branch "Jon's-branch" to protected remote branch 'main'/);
    run('git', ['-C', gitRepository, 'hook', 'run', 'pre-commit']);

    const externalLauncher = join(claudeHome, 'hooks', `managed_native_hook_launcher.${isWindows ? 'mjs' : 'sh'}`);
    renameSync(externalLauncher, `${externalLauncher}.removed`);
    assert.equal(output(imageCommand, imagePayload(imagePath)), deniedImage);
    if (bridgeResult) assert.deepEqual(JSON.parse(output(bridgeCommand, bridgePayload)), bridgeResult);
    const launcherMissingGit = run('sh', [prePush.replaceAll('\\', '/'), 'origin', 'target'], {
        cwd: gitRepository, input: pushInput,
    });
    assert.equal(launcherMissingGit.stderr, nativeGit.stderr);
    renameSync(`${externalLauncher}.removed`, externalLauncher);

    renameSync(installedBinary, `${installedBinary}.removed`);
    assert.equal(output(imageCommand, imagePayload(imagePath)), deniedImage);
    assert.equal(output(promptCommand, quietPrompt), '');
    assert.equal(output(promptCommand, togglePrompt), toggled);
    assert.equal(output(promptCommand, joinedToggle), toggled);
    if (bridgeResult) assert.deepEqual(JSON.parse(output(bridgeCommand, bridgePayload)), bridgeResult);
    const fallbackGit = run('sh', [prePush.replaceAll('\\', '/'), 'origin', 'target with a space'], {
        cwd: gitRepository,
        input: pushInput,
    });
    assert.equal(fallbackGit.stderr, nativeGit.stderr);
    writeFileSync(installedBinary, 'truncated executable', { mode: 0o755 });
    assert.equal(output(imageCommand, imagePayload(imagePath)), deniedImage);
    if (bridgeResult) assert.deepEqual(JSON.parse(output(bridgeCommand, bridgePayload)), bridgeResult);
    const corruptGit = run('sh', [prePush.replaceAll('\\', '/'), 'origin', 'target'], {
        cwd: gitRepository,
        input: pushInput,
    });
    assert.equal(corruptGit.stderr, nativeGit.stderr);
    run('git', ['-C', gitRepository, 'hook', 'run', 'pre-commit']);
    rmSync(installedBinary);
    renameSync(`${installedBinary}.removed`, installedBinary);

    run(process.execPath, [installer, '--uninstall']);
    assert.equal(existsSync(installedBinary), false);
    assert.doesNotMatch(readFileSync(claudeSettings, 'utf8'), /managed-hook read-image/);
    assert.doesNotMatch(readFileSync(codexSettings, 'utf8'), /managed-hook closing-cards/);
});

test('daemon wiring helpers collapse owned entries and preserve foreign hooks', () => {
    const binary = { path: 'C:/Users/dev/.claude/bin/cde-hooks.exe' };
    const formatPath = value => (value.includes(' ') ? `"${value}"` : value);
    const config = {
        hooks: {
            SessionStart: [
                { matcher: '', hooks: [{ type: 'command', command: 'python3 C:/Users/dev/sync_skills.py' }] },
                { matcher: '', hooks: [{ type: 'command', command: 'python3 C:/Users/dev/.claude/hooks/session/a.py' }] },
            ],
            PreToolUse: [
                { matcher: 'Bash', hooks: [{ type: 'command', command: 'python3 C:/Users/dev/.claude/hooks/blocking/b.py' }] },
                { matcher: 'Read', hooks: [{ type: 'command', command: 'python3 C:/Users/dev/.claude/hooks/blocking/c.py' }] },
            ],
            InstructionsLoaded: [
                { hooks: [{ type: 'command', command: daemonCallCommand({ binary, runtime: 'claude', event: 'InstructionsLoaded', configDir: 'C:/Users/dev/.claude', hooksDir: 'C:/Users/dev/.claude/hooks', timeout: 60, formatPath }) }] },
            ],
            Notification: [
                { matcher: 'permission_prompt', hooks: [{ type: 'command', command: 'node waiting_hook.mjs' }] },
            ],
        },
    };
    const changed = wireDaemonHooks(config, {
        binary,
        runtime: 'claude',
        configDir: 'C:/Users/dev/.claude',
        hooksDir: 'C:/Users/dev/.claude/hooks',
        formatPath,
        timeoutsByEvent: { PreToolUse: 120 },
        isOwnedCommand: command => typeof command === 'string' && command.includes('/.claude/hooks/'),
    });
    assert.equal(changed, true);
    assert.equal(config.hooks.SessionStart.length, 2);
    assert.equal(config.hooks.SessionStart[0].hooks[0].command, 'python3 C:/Users/dev/sync_skills.py');
    assert.equal(config.hooks.PreToolUse.length, 1);
    assert.equal(config.hooks.PreToolUse[0].matcher, '*');
    assert.equal(config.hooks.PreToolUse[0].hooks[0].timeout, 120);
    assert.equal(
        config.hooks.PreToolUse[0].hooks[0].command,
        daemonCallCommand({
            binary,
            runtime: 'claude',
            event: 'PreToolUse',
            configDir: 'C:/Users/dev/.claude',
            hooksDir: 'C:/Users/dev/.claude/hooks',
            timeout: 120,
            formatPath,
        }),
    );
    assert.equal(config.hooks.Notification[0].hooks[0].command, 'node waiting_hook.mjs');
    assert.equal('InstructionsLoaded' in config.hooks, false);

    const cursor = cursorDaemonHooks({
        binary,
        configDir: 'C:/Users/dev/.claude',
        hooksDir: 'C:/Users/dev/.claude/hooks',
        formatPath,
    });
    assert.deepEqual(Object.keys(cursor), ['sessionStart', 'beforeSubmitPrompt', 'beforeShellExecution', 'preToolUse', 'postToolUse', 'stop']);
    assert.match(cursor.beforeShellExecution[0].command, / call cursor beforeShellExecution /);
    assert.match(cursor.preToolUse[0].command, / call cursor preToolUse /);
    assert.match(cursor.stop[0].command, / call cursor stop .* --timeout 300$/);

    const codexConfig = {
        hooks: {
            PreToolUse: [
                { matcher: 'Bash', hooks: [{ type: 'command', command: 'python3 C:/Users/dev/.codex/hooks/blocking/secret_input_gate.py' }] },
                { matcher: 'Bash', hooks: [{ type: 'command', command: 'python3 C:/Users/dev/.codex/hooks/blocking/other_gate.py' }] },
            ],
        },
    };
    const codexOpts = {
        binary,
        runtime: 'codex',
        configDir: 'C:/Users/dev/.codex',
        hooksDir: 'C:/Users/dev/.codex/hooks',
        formatPath: formatPath,
        isOwnedCommand: command => command.includes('/.codex/hooks/') && !command.includes('secret_input_gate.py'),
    };
    assert.equal(wireDaemonHooks(codexConfig, codexOpts), true);
    assert.equal(codexConfig.hooks.PreToolUse.length, 2);
    assert.equal(wireDaemonHooks(codexConfig, codexOpts), true);
    assert.equal(codexConfig.hooks.PreToolUse.length, 2);
    assert.equal(wireDaemonHooks(codexConfig, { ...codexOpts, binary: null }), false);
    assert.equal(wireDaemonHooks({}, codexOpts), false);
});
