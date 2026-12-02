import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { chmodSync, copyFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { join } from 'node:path';
import { renameSyncRetryingWhileBusy } from './git_hooks_installer.mjs';
import { MANAGED_NATIVE_HOOK_NODE_LAUNCHER, MANAGED_NATIVE_HOOK_SHELL_LAUNCHER } from './install-constants.mjs';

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
        const probe = spawnSync(stagedBinary, ['check-install'], { stdio: 'ignore', timeout: 5_000 });
        if (probe.status !== 0) return null;
        const digest = createHash('sha256').update(readFileSync(stagedBinary)).digest('hex');
        const launcherName = process.platform === 'win32' ? MANAGED_NATIVE_HOOK_NODE_LAUNCHER : MANAGED_NATIVE_HOOK_SHELL_LAUNCHER;
        const launcher = readFileSync(join(packageRoot, 'hooks', launcherName), 'utf8');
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

function inlineBinaryArgument(binaryPath, quotePath) {
    return ` ${INLINE_LAUNCHER_ARGUMENT} ${quotePath(binaryPath)} `;
}

export function withNativeHookFallback(binary, policy, pythonCommand, quotePath) {
    if (!binary) return pythonCommand;
    const bootstrap = process.platform === 'win32'
        ? `${quotePath(binary.nodeExecutable)} -e "import('data:text/javascript;base64,${Buffer.from(binary.launcher).toString('base64')}')"`
        : `/bin/sh -c '${binary.launcher.replaceAll("'", "'\\''")}'`;
    const launchArguments = [binary.digest, 'managed-hook', policy, pythonCommand].join(' ');
    return `${bootstrap}${inlineBinaryArgument(binary.path, quotePath)}${launchArguments}`;
}

export function managedHookCommand({ binary, eventType, sourceCommand, pythonCommand, quotePath }) {
    const policy = NATIVE_HOOK_POLICIES.get(`${eventType}:${sourceCommand}`);
    if (!policy) return pythonCommand;
    return withNativeHookFallback(binary, policy, pythonCommand, quotePath);
}

export function restorePythonHookCommands(settings, binaryPath, quotePath) {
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
                const isManagedBootstrap = process.platform === 'win32'
                    ? / -e "import\('data:text\/javascript;base64,[A-Za-z0-9+/=]+'\)"$/.test(bootstrap)
                    : bootstrap.startsWith("/bin/sh -c '") && bootstrap.endsWith("'");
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
