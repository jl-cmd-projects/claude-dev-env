import { test } from 'node:test';
import { strict as assert } from 'node:assert';
import {
    isNativeDispatchHookCommand,
    removeNativeDispatchHooks,
} from './prune-native-dispatch-hooks.mjs';

const DISPATCH_COMMAND = 'C:/Users/a/.claude/bin/cde-hooks.exe claude Stop';
const GATE_COMMAND = 'python3 C:/Users/a/.claude/hooks/blocking/final_reply_gate.py';
const WRAPPED_COMMAND =
    "/bin/sh -c 'launcher' cde-managed-launcher /home/a/.claude/hooks/cde-hooks 0abc managed-hook read-image python3 /home/a/.claude/hooks/blocking/image_read_size_gate.py";

test('a whole-event dispatcher command is recognized and a single hook command is not', () => {
    assert.equal(isNativeDispatchHookCommand(DISPATCH_COMMAND), true);
    assert.equal(isNativeDispatchHookCommand('"/home/a/.claude/hooks/cde-hooks" claude PreToolUse'), true);
    assert.equal(isNativeDispatchHookCommand('C:/Users/a/.claude/bin/cde-hooks.exe call claude PreToolUse --config-dir C:/Users/a/.claude --hooks-dir C:/Users/a/.claude/hooks'), true);
    assert.equal(isNativeDispatchHookCommand('"/home/a/.claude/hooks/cde-hooks" call codex Stop'), true);
    assert.equal(isNativeDispatchHookCommand('"C:/Users/100"^%"dev/.claude/hooks/cde-hooks.exe" call claude PreToolUse --config-dir "C:/Users/100"^%"dev/.claude"'), true);
    assert.equal(isNativeDispatchHookCommand('"C:/a/cde-hooks.exe" call claude Stop --config-dir "C:/a b"^%"c d"^%"e f"'), true);
    assert.equal(isNativeDispatchHookCommand("'/home/o'\\''brien/.claude/hooks/cde-hooks' call codex Stop --config-dir '/home/o'\\''brien/.codex'"), true);
    assert.equal(isNativeDispatchHookCommand("'/a/cde-hooks' call claude Stop --config-dir '/a b'\\''c d'\\''e f'"), true);
    assert.equal(isNativeDispatchHookCommand('"/x/cde-hooks" call claude Stop --config-dir /a;echo'), false);
    assert.equal(isNativeDispatchHookCommand('"/x/cde-hooks" call claude Stop --config-dir /a$(id)'), false);
    const repeatedFlags = `"/x/cde-hooks" call claude Stop ${'--config-dir "a" '.repeat(30)};`;
    const t0 = performance.now();
    assert.equal(isNativeDispatchHookCommand(repeatedFlags), false);
    assert.equal(performance.now() - t0 < 50, true);
    assert.equal(isNativeDispatchHookCommand('C:/Users/a/.claude/bin/cde-hooks.exe call antigravity PreToolUse --scope global'), false);
    assert.equal(isNativeDispatchHookCommand(GATE_COMMAND), false);
    assert.equal(isNativeDispatchHookCommand(WRAPPED_COMMAND), false);
    assert.equal(isNativeDispatchHookCommand(undefined), false);
});

test('a Codex dispatcher command and a flat entry are recognized and a bridge command is not', () => {
    assert.equal(isNativeDispatchHookCommand('C:/x/cde-hooks.exe codex SubagentStop'), true);
    assert.equal(isNativeDispatchHookCommand('/x/cde-hooks bridge antigravity PreToolUse'), false);
    const configuration = {
        hooks: {
            Stop: [
                { command: 'C:/x/cde-hooks.exe codex Stop', timeout: 120 },
                { command: GATE_COMMAND, timeout: 45 },
            ],
        },
    };
    assert.equal(removeNativeDispatchHooks(configuration, { onlyBesideOtherCommands: true }), 1);
    assert.deepEqual(configuration.hooks.Stop, [{ command: GATE_COMMAND, timeout: 45 }]);
});

test('an event that holds only the dispatcher keeps it when the caller asks for duplicates alone', () => {
    const configuration = {
        hooks: {
            Stop: [{ hooks: [{ type: 'command', command: 'C:/x/cde-hooks.exe codex Stop' }] }],
        },
    };
    assert.equal(removeNativeDispatchHooks(configuration, { onlyBesideOtherCommands: true }), 0);
    assert.equal(configuration.hooks.Stop.length, 1);
});

test('a dispatcher group beside the single hook commands is removed and each gate stays once', () => {
    const configuration = {
        hooks: {
            Stop: [
                { matcher: '*', hooks: [{ type: 'command', command: DISPATCH_COMMAND, timeout: 120 }] },
                { hooks: [{ type: 'command', command: GATE_COMMAND, timeout: 10 }] },
            ],
        },
    };
    assert.equal(removeNativeDispatchHooks(configuration), 1);
    assert.deepEqual(configuration.hooks.Stop, [
        { hooks: [{ type: 'command', command: GATE_COMMAND, timeout: 10 }] },
    ]);
});

test('a dispatcher command inside a shared group is removed and its sibling stays', () => {
    const configuration = {
        hooks: {
            SubagentStart: [{
                matcher: 'workflow-subagent',
                hooks: [
                    { type: 'command', command: 'C:/Users/a/.claude/bin/cde-hooks.exe claude SubagentStart' },
                    { type: 'command', command: GATE_COMMAND },
                ],
            }],
        },
    };
    assert.equal(removeNativeDispatchHooks(configuration), 1);
    assert.deepEqual(configuration.hooks.SubagentStart, [
        { matcher: 'workflow-subagent', hooks: [{ type: 'command', command: GATE_COMMAND }] },
    ]);
});

test('an event that held only the dispatcher is dropped and a clean configuration is left alone', () => {
    const configuration = {
        hooks: {
            SessionEnd: [{ hooks: [{ type: 'command', command: 'C:/x/cde-hooks.exe claude SessionEnd' }] }],
            Stop: [{ hooks: [{ type: 'command', command: GATE_COMMAND }] }],
        },
    };
    assert.equal(removeNativeDispatchHooks(configuration), 1);
    assert.deepEqual(Object.keys(configuration.hooks), ['Stop']);
    assert.equal(removeNativeDispatchHooks(configuration), 0);
    assert.equal(removeNativeDispatchHooks({}), 0);
});
