import {
    copyFileSync,
    existsSync,
    lstatSync,
    mkdirSync,
    readFileSync,
    rmSync,
    rmdirSync,
    unlinkSync,
    writeFileSync,
} from 'node:fs';
import { join, resolve } from 'node:path';
import { daemonCallCommand, withNativeHookFallback } from './managed-native-hooks.mjs';

import {
    ANTIGRAVITY_HOOKS_ENTRY_NAME,
    ANTIGRAVITY_HOOKS_FILE_NAME,
    ANTIGRAVITY_HOOK_BRIDGE_SCRIPT_NAME,
    ANTIGRAVITY_HOOK_TIMEOUT_SECONDS,
} from './install-constants.mjs';

const DEFAULT_PYTHON_COMMAND = 'python3';

function defaultQuotedPath(pathValue) {
    return `'${pathValue.replaceAll("'", "'\\''")}'`;
}

/**
 * Build the Antigravity hooks.json entry that delegates lifecycle events to
 * the installed Claude/Codex hook bridge script.
 *
 * @param {{scriptsDirectory: string, claudeHomeDirectory: string, pythonCommand?: string, formatPathArgument?: (pathValue: string) => string, nativeHookBinary?: object|null, useDaemon?: boolean}} options Install paths, detected Python interpreter, platform path quoting, and optional daemon mode.
 * @returns {object} One named Antigravity hook entry covering all bridged events.
 */
export function buildAntigravityHookEntry(options) {
    const pythonCommand = options.pythonCommand || DEFAULT_PYTHON_COMMAND;
    const formatPath = options.formatPathArgument ?? defaultQuotedPath;
    const bridgeScript = formatPath(join(options.scriptsDirectory, ANTIGRAVITY_HOOK_BRIDGE_SCRIPT_NAME));
    const claudeHomeArgument = formatPath(options.claudeHomeDirectory);
    const commandFor = eventName => {
        const scope = eventName === 'PreToolUse' ? 'all' : 'global';
        if (options.useDaemon && options.nativeHookBinary?.path) {
            return daemonCallCommand({
                binary: options.nativeHookBinary,
                runtime: 'antigravity',
                event: eventName,
                scope,
                configDir: options.claudeHomeDirectory,
                formatPath,
            });
        }
        const pythonBridge = `${pythonCommand} ${bridgeScript} --event ${eventName} --scope ${scope} --claude-home ${claudeHomeArgument}`;
        return eventName === 'PreToolUse'
            ? withNativeHookFallback(options.nativeHookBinary, 'antigravity-bridge', pythonBridge, formatPath)
            : pythonBridge;
    };

    return {
        SessionStart: [
            {
                type: 'command',
                command: commandFor('SessionStart'),
                timeout: ANTIGRAVITY_HOOK_TIMEOUT_SECONDS,
            },
        ],
        PreInvocation: [
            {
                type: 'command',
                command: commandFor('PreInvocation'),
                timeout: ANTIGRAVITY_HOOK_TIMEOUT_SECONDS,
            },
        ],
        PreToolUse: [
            {
                matcher: '*',
                hooks: [
                    {
                        type: 'command',
                        command: commandFor('PreToolUse'),
                        timeout: ANTIGRAVITY_HOOK_TIMEOUT_SECONDS,
                    },
                ],
            },
        ],
        PostToolUse: [
            {
                matcher: '*',
                hooks: [
                    {
                        type: 'command',
                        command: commandFor('PostToolUse'),
                        timeout: ANTIGRAVITY_HOOK_TIMEOUT_SECONDS,
                    },
                ],
            },
        ],
        Stop: [
            {
                type: 'command',
                command: commandFor('Stop'),
                timeout: ANTIGRAVITY_HOOK_TIMEOUT_SECONDS,
            },
        ],
    };
}

/**
 * Return the Antigravity hooks configuration with the claude-dev-env entry
 * updated while leaving every other named hook entry untouched.
 *
 * @param {object} configuration Parsed ~/.gemini/config/hooks.json object.
 * @param {object} entry The claude-dev-env hook entry to store.
 * @returns {object} Updated configuration object.
 */
export function mergeAntigravityHooks(configuration, entry) {
    const base = configuration && typeof configuration === 'object' && !Array.isArray(configuration)
        ? { ...configuration }
        : {};
    base[ANTIGRAVITY_HOOKS_ENTRY_NAME] = entry;
    return base;
}

/**
 * Return the Antigravity hooks configuration without the claude-dev-env entry.
 *
 * @param {object} configuration Parsed ~/.gemini/config/hooks.json object.
 * @returns {object} Updated configuration object.
 */
export function withoutAntigravityHooks(configuration) {
    if (!configuration || typeof configuration !== 'object' || Array.isArray(configuration)) {
        return {};
    }
    const { [ANTIGRAVITY_HOOKS_ENTRY_NAME]: _removed, ...rest } = configuration;
    return rest;
}

/**
 * Register the claude-dev-env lifecycle hook bridge in ~/.gemini/config/hooks.json.
 *
 * @param {{antigravityConfigDirectory: string, scriptsDirectory: string, claudeHomeDirectory: string, pythonCommand?: string, formatPathArgument?: (pathValue: string) => string}} options Install paths and interpreter.
 * @returns {string|null} The hooks.json path when this run changed it.
 */
export function writeAntigravityHooks(options) {
    const hooksPath = join(options.antigravityConfigDirectory, ANTIGRAVITY_HOOKS_FILE_NAME);
    const currentText = existsSync(hooksPath) ? readFileSync(hooksPath, 'utf8') : null;
    const current = currentText === null ? {} : JSON.parse(currentText.replace(/^\uFEFF/, ''));
    const entry = buildAntigravityHookEntry(options);
    const updatedText = `${JSON.stringify(mergeAntigravityHooks(current, entry), null, 2)}\n`;
    if (updatedText === currentText) return null;
    mkdirSync(options.antigravityConfigDirectory, { recursive: true });
    writeFileSync(hooksPath, updatedText);
    return hooksPath;
}

/**
 * Remove the claude-dev-env hook entry from ~/.gemini/config/hooks.json when present.
 *
 * @param {string} antigravityConfigDirectory The ~/.gemini/config directory.
 * @returns {string|null} The hooks.json path when this run changed it.
 */
export function removeAntigravityHooks(antigravityConfigDirectory) {
    const hooksPath = join(antigravityConfigDirectory, ANTIGRAVITY_HOOKS_FILE_NAME);
    if (!existsSync(hooksPath)) return null;
    const currentText = readFileSync(hooksPath, 'utf8');
    const current = JSON.parse(currentText.replace(/^\uFEFF/, ''));
    if (!(ANTIGRAVITY_HOOKS_ENTRY_NAME in current)) return null;
    const updatedText = `${JSON.stringify(withoutAntigravityHooks(current), null, 2)}\n`;
    if (updatedText === currentText) return null;
    writeFileSync(hooksPath, updatedText);
    return hooksPath;
}

const ANTIGRAVITY_SESSION_STRIP_FILES = Object.freeze([
    'plugin.json',
    'hooks.json',
    'strip.html',
    'bin/core-loader.mjs',
    'bin/store.mjs',
    'bin/lifecycle-hook.mjs',
    'bin/project.mjs',
    'bin/server.mjs',
]);

function isSessionStripRepositoryRoot(candidateDirectory) {
    if (!candidateDirectory) return false;
    return existsSync(join(candidateDirectory, 'antigravity', 'session-strip', 'plugin.json'))
        && existsSync(join(candidateDirectory, 'packages', 'session-strip', 'hooks', 'strip.ts'));
}

function resolveSessionStripRepositoryRoot(options) {
    const allCandidates = [
        options.explicitRepositoryRoot,
        process.env.CDE_SESSION_STRIP_REPO_ROOT,
        options.packageRoot ? resolve(options.packageRoot, '..', '..') : '',
        options.claudeHomeDirectory
            ? join(options.claudeHomeDirectory, 'plugins', 'marketplaces', 'claude-dev-env')
            : '',
    ].filter(Boolean);
    for (const eachCandidate of allCandidates) {
        const resolvedCandidate = resolve(eachCandidate);
        if (isSessionStripRepositoryRoot(resolvedCandidate)) return resolvedCandidate;
    }
    return '';
}

function removeDirectoryOrSymlink(targetDirectory) {
    const stat = lstatSync(targetDirectory, { throwIfNoEntry: false });
    if (!stat) return false;
    if (stat.isSymbolicLink()) {
        if (process.platform === 'win32') {
            try { rmdirSync(targetDirectory); } catch { unlinkSync(targetDirectory); }
        } else {
            unlinkSync(targetDirectory);
        }
        return true;
    }
    rmSync(targetDirectory, { recursive: true, force: true });
    return true;
}

/**
 * Install the Antigravity session-strip plugin directory into ~/.gemini/config/plugins/session-strip
 * wired to the shared packages/session-strip core.
 *
 * @param {{antigravityConfigDirectory: string, claudeHomeDirectory?: string, packageRoot?: string, explicitRepositoryRoot?: string}} options Install locations.
 * @returns {{installed: boolean, targetDirectory: string, repositoryRoot: string}} Outcome metadata.
 */
export function installAntigravitySessionStripPlugin(options) {
    const targetDirectory = join(options.antigravityConfigDirectory, 'plugins', 'session-strip');
    const repositoryRoot = resolveSessionStripRepositoryRoot(options);
    if (!repositoryRoot) {
        return { installed: false, targetDirectory, repositoryRoot: '' };
    }
    const sourceDirectory = join(repositoryRoot, 'antigravity', 'session-strip');
    if (lstatSync(targetDirectory, { throwIfNoEntry: false })?.isSymbolicLink()) {
        removeDirectoryOrSymlink(targetDirectory);
    }
    mkdirSync(join(targetDirectory, 'bin'), { recursive: true });
    for (const eachRelativePath of ANTIGRAVITY_SESSION_STRIP_FILES) {
        copyFileSync(join(sourceDirectory, eachRelativePath), join(targetDirectory, eachRelativePath));
    }
    const mcpConfig = JSON.parse(readFileSync(join(sourceDirectory, 'mcp_config.json'), 'utf8'));
    mcpConfig.mcpServers.strip.args = [
        ...mcpConfig.mcpServers.strip.args.filter(eachArg => !eachArg.startsWith('--repo-root=')),
        `--repo-root=${repositoryRoot.replaceAll('\\', '/')}`,
    ];
    writeFileSync(join(targetDirectory, 'mcp_config.json'), `${JSON.stringify(mcpConfig, null, 2)}\n`, 'utf8');
    return { installed: true, targetDirectory, repositoryRoot };
}

/**
 * Remove the Antigravity session-strip plugin directory when present.
 *
 * @param {string} antigravityConfigDirectory The ~/.gemini/config directory.
 * @returns {string|null} The removed plugin directory path or null if absent.
 */
export function removeAntigravitySessionStripPlugin(antigravityConfigDirectory) {
    const targetDirectory = join(antigravityConfigDirectory, 'plugins', 'session-strip');
    return removeDirectoryOrSymlink(targetDirectory) ? targetDirectory : null;
}
