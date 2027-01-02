import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { chmodSync, copyFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { join } from 'node:path';
import { renameSyncRetryingWhileBusy } from './git_hooks_installer.mjs';
import { MANAGED_NATIVE_HOOK_SHELL_LAUNCHER } from './install-constants.mjs';

const NATIVE_HOOK_POLICIES = new Map([
    ['PreToolUse:python3 ${CLAUDE_PLUGIN_ROOT}/hooks/blocking/image_read_size_gate.py', 'read-image'],
    ['UserPromptSubmit:python3 ${CLAUDE_PLUGIN_ROOT}/hooks/session/closing_question_gate_bypass.py', 'closing-cards'],
]);
const INLINE_LAUNCHER_ARGUMENT = 'cde-managed-launcher';

export function nativeHookBinaryPath(hooksDirectory) {
    return join(hooksDirectory, process.platform === 'win32' ? 'cde-hooks.exe' : 'cde-hooks');
}

export function installNativeHookBinary(packageRoot, hooksDirectory) {
    const extension = process.platform === 'win32' ? '.exe' : '';
    const binaryName = `cde-hooks${extension}`;
    const source = join(packageRoot, 'bin', 'native', `cde-hooks-${process.platform}-${process.arch}${extension}`);
    if (!existsSync(source)) return null;
    let stagingDirectory = null;
    try {
        mkdirSync(hooksDirectory, { recursive: true });
        stagingDirectory = mkdtempSync(join(hooksDirectory, '.cde-hooks-'));
        const stagedBinary = join(stagingDirectory, binaryName);
        copyFileSync(source, stagedBinary);
        if (process.platform !== 'win32') chmodSync(stagedBinary, 0o755);
        const probe = spawnSync(stagedBinary, ['check-install'], { stdio: 'ignore', timeout: 15_000 });
        if (probe.status !== 0) return null;
        const digest = createHash('sha256').update(readFileSync(stagedBinary)).digest('hex');
        const launcher = process.platform === 'win32'
            ? null
            : readFileSync(join(packageRoot, 'hooks', MANAGED_NATIVE_HOOK_SHELL_LAUNCHER), 'utf8');
        const path = nativeHookBinaryPath(hooksDirectory);
        renameSyncRetryingWhileBusy(stagedBinary, path);
        return { path, digest, launcher, nodeExecutable: process.execPath };
    } catch (error) {
        console.warn(`  Native hook executable unavailable (${error.message}). Installing Python hook commands.`);
        return null;
    } finally {
        if (stagingDirectory) rmSync(stagingDirectory, { recursive: true, force: true, maxRetries: 3 });
    }
}

export function handOverToNativeHookBinary(binaryPath) {
    const retirement = spawnSync(binaryPath, ['retire'], { encoding: 'utf8', timeout: 15_000 });
    if (retirement.status !== 0) {
        console.warn(`  The running hook program stays in use until it is idle (${retirement.stderr || retirement.error}).`);
    }
}

function inlineBinaryArgument(binaryPath, quotePath) {
    return ` ${INLINE_LAUNCHER_ARGUMENT} ${quotePath(binaryPath)} `;
}

export function withNativeHookFallback(binary, policy, pythonCommand, quotePath) {
    if (!binary?.launcher || process.platform === 'win32') return pythonCommand;
    const bootstrap = `/bin/sh -c '${binary.launcher.replaceAll("'", "'\\''")}'`;
    const launchArguments = [binary.digest, 'managed-hook', policy, pythonCommand].join(' ');
    return `${bootstrap}${inlineBinaryArgument(binary.path, quotePath)}${launchArguments}`;
}

export function managedHookCommand({ binary, eventType, sourceCommand, pythonCommand, quotePath }) {
    const policy = NATIVE_HOOK_POLICIES.get(`${eventType}:${sourceCommand}`);
    if (!policy) return pythonCommand;
    return withNativeHookFallback(binary, policy, pythonCommand, quotePath);
}

const QUOTED_TOKEN = String.raw`(?:"[^"]*"(?:\^%"[^"]*")*|'[^']*'(?:\\''[^']*')*|[^\s;&|"'$` + '`<>]+)';

function makeDaemonCommandPattern(runtimes) {
    const rtGroup = runtimes.map(name => name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|');
    return new RegExp(
        String.raw`(?:^|[\\/])cde-hooks(?:\.exe)?["']?\s+(?:call\s+)?(?:${rtGroup})\s+[A-Za-z]+(?:\s+--(?:config-dir|hooks-dir|state-dir|scope|timeout)\s+${QUOTED_TOKEN})*\s*$`,
    );
}

export function isDaemonHookCommand(command, runtimes = ['claude', 'codex']) {
    if (typeof command !== 'string' || runtimes.length === 0) return false;
    return makeDaemonCommandPattern(runtimes).test(command.trim());
}

export function daemonCallCommand({ binary, runtime, event, configDir, hooksDir, scope, timeout, formatPath }) {
    const quote = formatPath ?? (value => value);
    const parts = [quote(binary.path), 'call', runtime, event];
    if (scope) parts.push('--scope', scope);
    if (configDir) parts.push('--config-dir', quote(configDir));
    if (hooksDir) parts.push('--hooks-dir', quote(hooksDir));
    if (timeout) parts.push('--timeout', String(timeout));
    return parts.join(' ');
}

export function wireDaemonHooks(configuration, {
    binary,
    runtime,
    configDir,
    hooksDir,
    isOwnedCommand,
    formatPath,
    timeoutsByEvent = {},
}) {
    if (!binary?.path) return false;
    const hooks = configuration?.hooks;
    if (!hooks || typeof hooks !== 'object') return false;
    let didChange = false;
    for (const [event, groups] of Object.entries(hooks)) {
        if (!Array.isArray(groups)) continue;
        const keptGroups = [];
        let didSeeOwned = false;
        for (const group of groups) {
            if (!Array.isArray(group?.hooks)) {
                keptGroups.push(group);
                continue;
            }
            const keptHooks = group.hooks.filter(hook => {
                const cmd = typeof hook?.command === 'string' ? hook.command : '';
                const owned = isDaemonHookCommand(cmd, [runtime]) || Boolean(cmd && isOwnedCommand(cmd));
                if (owned) didSeeOwned = true;
                return !owned;
            });
            if (keptHooks.length > 0) keptGroups.push({ ...group, hooks: keptHooks });
        }
        if (!didSeeOwned) continue;
        const timeout = timeoutsByEvent[event] ?? 60;
        const command = daemonCallCommand({ binary, runtime, event, configDir, hooksDir, timeout, formatPath });
        const entry = { hooks: [{ type: 'command', command, timeout }] };
        if (event === 'PreToolUse' || event === 'PostToolUse' || event === 'PermissionDenied') {
            entry.matcher = '*';
        }
        hooks[event] = [...keptGroups, entry];
        didChange = true;
    }
    return didChange;
}

export function cursorDaemonHooks({ binary, configDir, hooksDir, formatPath }) {
    if (!binary?.path) return {};
    const timeouts = {
        sessionStart: 60,
        beforeSubmitPrompt: 30,
        beforeShellExecution: 30,
        preToolUse: 30,
        postToolUse: 30,
        stop: 300,
    };
    const entries = {};
    for (const [event, timeout] of Object.entries(timeouts)) {
        entries[event] = [{
            command: `${daemonCallCommand({ binary, runtime: 'cursor', event, configDir, hooksDir, formatPath })} --timeout ${timeout}`,
            timeout,
        }];
    }
    return entries;
}

export function restorePythonHookCommands(settings, binaryPath, quotePath) {
    if (process.platform === 'win32') return false;
    const prefix = inlineBinaryArgument(binaryPath, quotePath);
    let didChange = false;
    for (const groups of Object.values(settings.hooks)) {
        if (!Array.isArray(groups)) continue;
        for (const group of groups) {
            if (!Array.isArray(group?.hooks)) continue;
            for (const hook of group.hooks) {
                if (typeof hook?.command !== 'string') continue;
                const prefixStart = hook.command.indexOf(prefix);
                if (prefixStart < 0) continue;
                const bootstrap = hook.command.slice(0, prefixStart);
                const isManagedBootstrap = bootstrap.startsWith("/bin/sh -c '") && bootstrap.endsWith("'");
                if (!isManagedBootstrap) continue;
                const wrappedCommand = /^[a-f0-9]{64} managed-hook \S+ (.+)$/s.exec(hook.command.slice(prefixStart + prefix.length));
                if (!wrappedCommand) continue;
                hook.command = wrappedCommand[1];
                didChange = true;
            }
        }
    }
    return didChange;
}
