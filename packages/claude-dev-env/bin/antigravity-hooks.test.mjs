import assert from 'node:assert/strict';
import { execFileSync, execSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

import {
    buildAntigravityHookEntry,
    installAntigravitySessionStripPlugin,
    removeAntigravityHooks,
    removeAntigravitySessionStripPlugin,
    writeAntigravityHooks,
} from './antigravity-hooks.mjs';

test('buildAntigravityHookEntry uses the managed launcher for PreToolUse', () => {
    const entry = buildAntigravityHookEntry({
        scriptsDirectory: '/managed/scripts',
        claudeHomeDirectory: '/managed',
        pythonCommand: 'python3',
        nativeHookBinary: {
            path: '/managed/hooks/cde-hooks', digest: 'a'.repeat(64), launcher: 'exit 1', nodeExecutable: process.execPath,
        },
    });
    assert.equal(entry.PreToolUse[0].hooks[0].command.includes('managed-hook antigravity-bridge python3 '), process.platform !== 'win32');
    assert.match(entry.PostToolUse[0].hooks[0].command, /^python3 .* --event PostToolUse /);
});

test('buildAntigravityHookEntry emits daemon call commands when useDaemon is enabled', () => {
    const entry = buildAntigravityHookEntry({
        scriptsDirectory: '/managed/scripts',
        claudeHomeDirectory: '/managed',
        pythonCommand: 'python3',
        useDaemon: true,
        nativeHookBinary: { path: '/managed/hooks/cde-hooks' },
    });
    assert.equal(entry.SessionStart[0].command, "'/managed/hooks/cde-hooks' call antigravity SessionStart --scope global --config-dir '/managed'");
    assert.equal(entry.PreInvocation[0].command, "'/managed/hooks/cde-hooks' call antigravity PreInvocation --scope global --config-dir '/managed'");
    assert.equal(entry.PreToolUse[0].hooks[0].command, "'/managed/hooks/cde-hooks' call antigravity PreToolUse --scope all --config-dir '/managed'");
    assert.equal(entry.PostToolUse[0].hooks[0].command, "'/managed/hooks/cde-hooks' call antigravity PostToolUse --scope global --config-dir '/managed'");
    assert.equal(entry.Stop[0].command, "'/managed/hooks/cde-hooks' call antigravity Stop --scope global --config-dir '/managed'");

    const fallback = buildAntigravityHookEntry({
        scriptsDirectory: '/managed/scripts',
        claudeHomeDirectory: '/managed',
        pythonCommand: 'python3',
        useDaemon: true,
        nativeHookBinary: null,
    });
    assert.match(fallback.PreToolUse[0].hooks[0].command, /^python3 .*antigravity_hook_bridge\.py/);
});

test('writeAntigravityHooks writes managed entry, preserves user entries, and removes cleanly', () => {
    const root = mkdtempSync(join(tmpdir(), 'antigravity-hooks-test-'));
    try {
        const configDir = join(root, '.gemini', 'config');
        const scriptsDir = join(root, '.claude', 'scripts');
        const claudeHome = join(root, '.claude');

        const firstPath = writeAntigravityHooks({
            antigravityConfigDirectory: configDir,
            scriptsDirectory: scriptsDir,
            claudeHomeDirectory: claudeHome,
            pythonCommand: 'python3',
        });
        assert.equal(firstPath, join(configDir, 'hooks.json'));

        const parsed = JSON.parse(readFileSync(firstPath, 'utf8'));
        assert.ok(parsed['claude-dev-env']);
        assert.equal(parsed['claude-dev-env'].SessionStart.length, 1);
        assert.equal(parsed['claude-dev-env'].PreInvocation.length, 1);
        assert.equal(parsed['claude-dev-env'].PreToolUse[0].matcher, '*');
        assert.equal(parsed['claude-dev-env'].PostToolUse[0].matcher, '*');
        assert.equal(parsed['claude-dev-env'].Stop.length, 1);
        assert.match(
            parsed['claude-dev-env'].PreToolUse[0].hooks[0].command,
            /antigravity_hook_bridge\.py['"]? --event PreToolUse --scope all/,
        );

        const secondPath = writeAntigravityHooks({
            antigravityConfigDirectory: configDir,
            scriptsDirectory: scriptsDir,
            claudeHomeDirectory: claudeHome,
            pythonCommand: 'python3',
        });
        assert.equal(secondPath, null);

        parsed['custom-user-hook'] = { Stop: [{ type: 'command', command: 'echo ok' }] };
        writeFileSync(firstPath, `${JSON.stringify(parsed, null, 2)}\n`);

        writeAntigravityHooks({
            antigravityConfigDirectory: configDir,
            scriptsDirectory: scriptsDir,
            claudeHomeDirectory: claudeHome,
            pythonCommand: 'python3',
        });
        const afterRewrite = JSON.parse(readFileSync(firstPath, 'utf8'));
        assert.deepEqual(afterRewrite['custom-user-hook'], parsed['custom-user-hook']);

        const removedPath = removeAntigravityHooks(configDir);
        assert.equal(removedPath, firstPath);
        const afterRemove = JSON.parse(readFileSync(firstPath, 'utf8'));
        assert.equal('claude-dev-env' in afterRemove, false);
        assert.deepEqual(afterRemove['custom-user-hook'], parsed['custom-user-hook']);
    } finally {
        rmSync(root, { recursive: true, force: true });
    }
});

test('registered Windows hook enforces native decisions with no Bash on PATH', {
    skip: process.platform !== 'win32',
}, () => {
    const root = mkdtempSync(join(tmpdir(), 'native hook '));
    try {
        const python = execFileSync('python', ['-c', 'import sys; print(sys.executable)'], {
            encoding: 'utf8',
        }).trim();
        const quote = value => `"${value}"`;
        const registration = writeAntigravityHooks({
            antigravityConfigDirectory: join(root, 'config'),
            scriptsDirectory: fileURLToPath(new URL('../scripts/', import.meta.url)),
            claudeHomeDirectory: root,
            pythonCommand: quote(python),
            formatPathArgument: quote,
        });
        const entries = JSON.parse(readFileSync(registration, 'utf8'));
        const { command } = entries['claude-dev-env'].PreToolUse[0].hooks[0];
        const gate = join(root, 'native gate.py');
        writeFileSync(gate, [
            'import json, sys',
            'from pathlib import Path',
            'request = json.load(sys.stdin)',
            'action = request["tool_input"]["command"]',
            'with Path("calls.txt").open("a") as log: print(action, file=log)',
            'if action == "blocked":',
            '    print("denied by native gate", file=sys.stderr)',
            '    sys.exit(2)',
        ].join('\n'));
        const hook = { type: 'command', command: `${quote(python)} ${quote(gate)}` };
        writeFileSync(join(root, 'settings.json'), JSON.stringify({
            hooks: { PreToolUse: [{ matcher: 'Bash', hooks: [hook] }] },
        }));
        const invoke = action => JSON.parse(execSync(command, {
            cwd: root,
            env: { ...process.env, PATH: root },
            encoding: 'utf8',
            timeout: 15000,
            input: JSON.stringify({
                workspacePaths: [root],
                toolCall: { name: 'run_command', args: { CommandLine: action } },
            }),
        }));
        assert.deepEqual(invoke('blocked'), { decision: 'deny', reason: 'denied by native gate' });
        assert.deepEqual(invoke('permitted'), { decision: 'allow' });
        assert.deepEqual(readFileSync(join(root, 'calls.txt'), 'utf8').trim().split(/\r?\n/),
            ['blocked', 'permitted']);
    } finally {
        rmSync(root, { recursive: true, force: true });
    }
});

test('installAntigravitySessionStripPlugin installs and cleanly removes without touching sibling plugins', () => {
    const root = mkdtempSync(join(tmpdir(), 'cde-ag-strip-'));
    try {
        const antigravityConfigDirectory = join(root, '.gemini', 'config');
        const siblingDirectory = join(antigravityConfigDirectory, 'plugins', 'mod-deck');
        mkdirSync(siblingDirectory, { recursive: true });
        writeFileSync(join(siblingDirectory, 'plugin.json'), '{"name":"mod-deck"}\n');
        const packageRoot = resolve(fileURLToPath(new URL('..', import.meta.url)));

        const outcome = installAntigravitySessionStripPlugin({
            antigravityConfigDirectory,
            claudeHomeDirectory: join(root, '.claude'),
            packageRoot,
        });
        assert.equal(outcome.installed, true);
        assert.equal(existsSync(join(outcome.targetDirectory, 'plugin.json')), true);
        assert.equal(existsSync(join(outcome.targetDirectory, 'hooks.json')), true);
        assert.equal(existsSync(join(outcome.targetDirectory, 'strip.html')), true);
        assert.equal(existsSync(join(outcome.targetDirectory, 'core', 'strip.mjs')), true);
        const mcpConfig = JSON.parse(readFileSync(join(outcome.targetDirectory, 'mcp_config.json'), 'utf8'));
        assert.equal(
            mcpConfig.mcpServers.strip.args.some(eachArg => eachArg.startsWith('--repo-root=')),
            true,
        );

        const removedPath = removeAntigravitySessionStripPlugin(antigravityConfigDirectory);
        assert.equal(removedPath, outcome.targetDirectory);
        assert.equal(existsSync(outcome.targetDirectory), false);
        assert.equal(existsSync(join(siblingDirectory, 'plugin.json')), true);
    } finally {
        rmSync(root, { recursive: true, force: true });
    }
});
