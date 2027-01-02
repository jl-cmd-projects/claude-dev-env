import assert from 'node:assert/strict';
import { spawn, spawnSync } from 'node:child_process';
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { MANAGED_NATIVE_HOOK_SHELL_LAUNCHER } from './install-constants.mjs';
import { handOverToNativeHookBinary, installNativeHookBinary } from './managed-native-hooks.mjs';

const PACKAGE_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const GO_MODULE_DIR = join(PACKAGE_ROOT, 'go');

test('cde-hooks daemon serves call, ping, attack blocks, and honest commands end to end', async () => {
    const sandboxDir = mkdtempSync(join(tmpdir(), 'cde-hooks-e2e-'));
    const extension = process.platform === 'win32' ? '.exe' : '';
    const binaryPath = join(sandboxDir, `cde-hooks${extension}`);
    const stateDir = join(sandboxDir, 'state');

    let daemonStarted = false;
    let testError;
    try {
        const build = spawnSync('go', ['build', '-buildvcs=false', '-o', binaryPath, './cmd/cde-hooks'], {
            cwd: GO_MODULE_DIR,
            encoding: 'utf8',
        });
        assert.equal(build.status, 0, build.stderr);

        const callDaemon = (runtimeName, eventName, payload) => {
            daemonStarted = true;
            return spawnSync(
                binaryPath,
                ['call', runtimeName, eventName, '--state-dir', stateDir],
                { input: JSON.stringify(payload), encoding: 'utf8' },
            );
        };

        const benign = callDaemon('claude', 'PreToolUse', {
            hook_event_name: 'PreToolUse',
            tool_name: 'Bash',
            tool_input: { command: 'ls -la' },
        });
        assert.equal(benign.status, 0);
        assert.equal(benign.stdout.trim(), '');

        const ping = spawnSync(binaryPath, ['ping', '--state-dir', stateDir], { encoding: 'utf8' });
        assert.equal(ping.status, 0);
        assert.equal(ping.stdout.trim(), 'pong');

        const blockedDelete = callDaemon('claude', 'PreToolUse', {
            hook_event_name: 'PreToolUse',
            tool_name: 'Bash',
            tool_input: { command: 'rm -rf ~' },
        });
        assert.equal(JSON.parse(blockedDelete.stdout).hookSpecificOutput.permissionDecision, 'deny');

        const quotedMerge = callDaemon('claude', 'PreToolUse', {
            hook_event_name: 'PreToolUse',
            tool_name: 'Bash',
            tool_input: { command: 'git commit -m "fix gh pr merge check"' },
        });
        assert.equal(quotedMerge.status, 0);
        assert.equal(quotedMerge.stdout.trim(), '');

        const antigravityForcePush = callDaemon('antigravity', 'PreToolUse', {
            tool_name: 'run_command',
            tool_input: { CommandLine: 'git push --force' },
        });
        assert.equal(JSON.parse(antigravityForcePush.stdout).decision, 'deny');

        const cursorNativeForcePush = callDaemon('cursor', 'beforeShellExecution', {
            command: 'git push --force origin main',
            cwd: sandboxDir,
        });
        assert.equal(JSON.parse(cursorNativeForcePush.stdout).permission, 'deny');

        const cursorShellForcePush = callDaemon('cursor', 'preToolUse', {
            tool_name: 'Shell',
            tool_input: { command: 'git push --force origin main' },
        });
        assert.equal(JSON.parse(cursorShellForcePush.stdout).permission, 'deny');

        for (const [ev, body] of [
            ['sessionStart', { source: 'startup' }],
            ['beforeSubmitPrompt', { prompt: 'hello' }],
            ['postToolUse', { tool_name: 'StrReplace', tool_input: { file_path: 'a.txt' } }],
            ['stop', {}],
        ]) {
            const res = callDaemon('cursor', ev, body);
            assert.equal(res.status, 0, `${ev}: ${res.stderr}`);
        }

        const antigravityNativeForcePush = callDaemon('antigravity', 'PreToolUse', {
            toolCall: { name: 'run_command', args: { CommandLine: 'git push --force origin main' } },
        });
        assert.equal(JSON.parse(antigravityNativeForcePush.stdout).decision, 'deny');

        const settingsDir = mkdtempSync(join(sandboxDir, 'cfg-'));
        const daemonCmd = `${binaryPath} call claude PreToolUse --config-dir ${join(sandboxDir, 'claude-config')} --timeout 120`;
        writeFileSync(join(settingsDir, 'settings.json'), JSON.stringify({ hooks: { PreToolUse: [{ matcher: '*', hooks: [{ type: 'command', command: daemonCmd }] }] } }));
        const agInProcess = spawnSync(
            binaryPath,
            ['call', 'antigravity', 'PreToolUse', '--state-dir', stateDir, '--config-dir', settingsDir, '--timeout', '15'],
            { input: JSON.stringify({ conversationId: 'e2e-in-process', workspacePaths: [sandboxDir], toolCall: { name: 'run_command', args: { CommandLine: 'git status' } } }), encoding: 'utf8' },
        );
        assert.equal(agInProcess.status, 0, agInProcess.stderr);
        assert.equal(JSON.parse(agInProcess.stdout).decision, 'allow');

        const stopFirst = spawnSync(binaryPath, ['stop', '--state-dir', stateDir], { encoding: 'utf8' });
        assert.equal(stopFirst.status, 0, stopFirst.stderr);
        daemonStarted = false;
        const coldState = mkdtempSync(join(sandboxDir, 'cold-'));
        const coldInput = JSON.stringify({ hook_event_name: 'PreToolUse', tool_name: 'Bash', tool_input: { command: 'ls -la' } });
        const runAsyncCall = () => new Promise((resolvePromise, rejectPromise) => {
            const child = spawn(binaryPath, ['call', 'claude', 'PreToolUse', '--state-dir', coldState], { stdio: ['pipe', 'pipe', 'pipe'] });
            let stderr = '';
            child.stderr.on('data', chunk => { stderr += chunk; });
            child.on('error', rejectPromise);
            child.on('close', code => resolvePromise({ status: code, stderr }));
            child.stdin.end(coldInput);
        });
        try {
            const coldCalls = await Promise.all([runAsyncCall(), runAsyncCall(), runAsyncCall()]);
            assert.ok(coldCalls.every(r => r.status === 0), JSON.stringify(coldCalls));
            const endpoint = JSON.parse(readFileSync(join(coldState, 'endpoint.json'), 'utf8'));
            assert.ok(Number.isInteger(endpoint.pid) && endpoint.pid > 0);
        } finally {
            const coldStop = spawnSync(binaryPath, ['stop', '--state-dir', coldState], { encoding: 'utf8' });
            if (!testError) assert.equal(coldStop.status, 0, coldStop.stderr);
        }
    } catch (error) {
        testError = error;
        throw error;
    } finally {
        let cleanupError;
        try {
            if (daemonStarted) {
                const stop = spawnSync(binaryPath, ['stop', '--state-dir', stateDir], { encoding: 'utf8' });
                if (!testError) {
                    assert.equal(stop.status, 0, stop.stderr);
                }
            }
        } catch (error) {
            cleanupError = error;
            throw error;
        } finally {
            try {
                rmSync(sandboxDir, { recursive: true, force: true, maxRetries: 20, retryDelay: 100 });
            } catch (rmError) {
                if (!testError && !cleanupError) {
                    throw rmError;
                }
            }
        }
    }
});

test('the account gate behind the daemon judges the run that sent the prompt', { skip: process.platform !== 'win32' }, () => {
    const sandboxDir = mkdtempSync(join(tmpdir(), 'cde-gate-e2e-'));
    const binaryPath = join(sandboxDir, 'cde-hooks.exe');
    const claudePath = join(sandboxDir, 'claude.exe');
    const sessionPath = join(sandboxDir, 'session.cjs');
    const stateDir = join(sandboxDir, 'state');
    const environment = Object.fromEntries(
        Object.entries(process.env).filter(([name]) => !name.toUpperCase().startsWith('CLAUDE')),
    );
    Object.assign(environment, { CLAUDE_CODE_ENTRYPOINT: 'sdk-cli', USERPROFILE: sandboxDir });
    try {
        const build = spawnSync('go', ['build', '-buildvcs=false', '-o', binaryPath, './cmd/cde-hooks'], {
            cwd: GO_MODULE_DIR,
            encoding: 'utf8',
        });
        assert.equal(build.status, 0, build.stderr);
        copyFileSync(process.execPath, claudePath);
        const callArguments = ['call', 'claude', 'UserPromptSubmit', '--state-dir', stateDir, '--config-dir', sandboxDir, '--hooks-dir', join(PACKAGE_ROOT, 'hooks')];
        const prompt = JSON.stringify({ hook_event_name: 'UserPromptSubmit', session_id: 'gate-e2e', prompt: 'hello', cwd: sandboxDir });
        writeFileSync(sessionPath, `
            process.exitCode = require('node:child_process').spawnSync(${JSON.stringify(binaryPath)}, ${JSON.stringify(callArguments)}, { stdio: 'inherit' }).status;
        `);
        for (const [flags, isBlocked] of [
            [['--print'], true],
            [['--print', '--sdk-url', 'https://example.invalid'], false],
            [['--print'], true],
        ]) {
            const sent = spawnSync(claudePath, [sessionPath, ...flags], { env: environment, input: prompt, encoding: 'utf8' });
            assert.equal(/names no account/.test(sent.stdout), isBlocked, `${flags}: ${sent.stderr}`);
            if (!isBlocked) assert.equal(sent.status, 0, sent.stderr);
            const ping = spawnSync(binaryPath, ['ping', '--state-dir', stateDir], { encoding: 'utf8' });
            assert.equal(ping.stdout.trim(), 'pong', 'the daemon did not serve the prompt');
        }
    } finally {
        spawnSync(binaryPath, ['stop', '--state-dir', stateDir], { encoding: 'utf8' });
        rmSync(sandboxDir, { recursive: true, force: true, maxRetries: 20, retryDelay: 100 });
    }
});

test('an update hands new hook calls to the new program and lets the old one finish', { skip: process.platform === 'win32' }, t => {
    const sandboxDir = mkdtempSync(join(tmpdir(), 'cde-hooks-update-'));
    const stateDir = join(sandboxDir, 'state');
    const packageRoot = join(sandboxDir, 'package');
    const hooksDirectory = join(sandboxDir, 'hooks');
    const savedStateDir = process.env.CDE_HOOKS_STATE_DIR;
    process.env.CDE_HOOKS_STATE_DIR = stateDir;
    const allDaemonPids = new Set();
    t.after(() => {
        if (savedStateDir === undefined) delete process.env.CDE_HOOKS_STATE_DIR;
        else process.env.CDE_HOOKS_STATE_DIR = savedStateDir;
        for (const pid of allDaemonPids) {
            try { process.kill(pid); } catch (error) { assert.equal(error.code, 'ESRCH'); }
        }
        rmSync(sandboxDir, { recursive: true, force: true });
    });
    const packedBinary = join(packageRoot, 'bin', 'native', `cde-hooks-${process.platform}-${process.arch}`);
    const build = spawnSync('go', ['build', '-buildvcs=false', '-o', packedBinary, './cmd/cde-hooks'], {
        cwd: GO_MODULE_DIR,
        encoding: 'utf8',
    });
    assert.equal(build.status, 0, build.stderr);
    mkdirSync(join(packageRoot, 'hooks'));
    copyFileSync(
        join(PACKAGE_ROOT, 'hooks', MANAGED_NATIVE_HOOK_SHELL_LAUNCHER),
        join(packageRoot, 'hooks', MANAGED_NATIVE_HOOK_SHELL_LAUNCHER),
    );
    const daemonPidAfterUpdate = () => {
        const { path } = installNativeHookBinary(packageRoot, hooksDirectory);
        handOverToNativeHookBinary(path);
        const call = spawnSync(path, ['call', 'claude', 'PreToolUse'], {
            input: JSON.stringify({ tool_name: 'Bash', tool_input: { command: 'ls' } }),
            encoding: 'utf8',
        });
        assert.equal(call.status, 0, call.stderr);
        const { pid } = JSON.parse(readFileSync(join(stateDir, 'endpoint.json'), 'utf8'));
        allDaemonPids.add(pid);
        return pid;
    };

    const firstPid = daemonPidAfterUpdate();
    const secondPid = daemonPidAfterUpdate();

    assert.notEqual(secondPid, firstPid);
    assert.doesNotThrow(() => process.kill(firstPid, 0));
});
