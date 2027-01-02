#!/usr/bin/env node

import { readFileSync, writeFileSync, mkdirSync, existsSync, readdirSync, copyFileSync, unlinkSync, rmSync, rmdirSync, renameSync, realpathSync, lstatSync, statSync, constants as filesystemConstants } from 'node:fs';
import { join, dirname, resolve, relative, basename, isAbsolute, extname, sep } from 'node:path';
import { homedir } from 'node:os';
import { execSync, execFileSync, spawn, spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';
import {
    GIT_HOOKS_OPT_OUT_FLAG,
    GIT_METADATA_TIMEOUT_SECONDS,
    installAllGitHooks,
    KNOWN_GIT_HOOK_NAMES,
    shouldInstallGitHooks,
} from './git_hooks_installer.mjs';
import { installMypyIniForClaudeHooks } from './install_mypy_ini.mjs';
import {
    expandHomeDirectoryTokens,
    expandHomeDirectoryTokensInSettings,
} from './expand_home_directory_tokens.mjs';
import { EVER_REGISTERED_HOOK_RELATIVE_PATHS } from './ever-registered-hooks.mjs';
import { EVER_SHIPPED_SKILL_NAMES } from './ever-shipped-skills.mjs';
import {
    activeHarnessNamedSkillDirectories,
    ensureHarnessNamedSkillLink,
    hasValidAntigravitySkillsManifest,
    removeAntigravitySkillsManifestEntry,
    removeOwnedHarnessSkillLink,
    resolveSkillMirrorTargets,
    writeAntigravitySkillsManifest,
} from './skill-invocation-policy.mjs';
import {
    cursorDaemonHooks, installNativeHookBinary, isDaemonHookCommand, managedHookCommand, nativeHookBinaryPath, restorePythonHookCommands,
    wireDaemonHooks,
} from './managed-native-hooks.mjs';
import {
    MANAGED_PERMISSION_LIST_NAMES,
    countManagedPermissions,
    emptyManagedPermissions,
    managedPermissionsFromPackageSettings,
    mergeManagedPermissionsIntoSettings,
    pruneManagedPermissionsFromSettings,
    retiredManagedPermissions,
} from './merge_managed_permissions.mjs';
import {
    loadClaudeSettingsObject,
    mergeMissingSettingsDefaults,
    settingsDefaultsFromPackageSettings,
} from './merge_settings_defaults.mjs';
import {
    describeProfileSettingsOutcome,
    hostConfigurationIndent,
    mergeProfileSettings,
} from './merge_profile_settings.mjs';
import {
    SKIPPED_SOURCE_ENTRY_NAMES,
    SKIPPED_SOURCE_FILE_EXTENSIONS,
    RUN_BACKUP_DIRECTORY_NAME_PATTERN,
    MANAGED_SKILLS_DIRECTORY_NAME,
    MANAGED_AGENTS_DIRECTORY_NAME,
    MANAGED_HOOKS_DIRECTORY_NAME,
    MANAGED_SCRIPTS_DIRECTORY_NAME,
    SETTINGS_FILE_NAME,
    CLOSING_QUESTION_ROUND_HOOK_RELATIVE_PATH,
    CODEX_HOME_ENVIRONMENT_VARIABLE,
    DEFAULT_CODEX_DIRECTORY_NAME,
    CODEX_RULES_PACKAGE_DIRECTORY_NAME,
    CURSOR_RULES_DIRECTORY_NAME,
    SUBAGENT_MODEL_POLICY_FILE_NAME,
    WINDOWS_PYTHON_LAUNCHER_COMMAND,
    PYTHON_PROBE_TIMEOUT_MILLISECONDS,
    CODEX_NATIVE_ROUTING_MATCHER,
    ALL_CODEX_EXCLUDED_USER_PROMPT_SUBMIT_HOOK_SCRIPT_NAMES,
    ALL_CODEX_NATIVE_SESSION_START_HOOK_SCRIPT_NAMES,
    CODEX_RECALL_SCRIPT,
    ALL_CODEX_NATIVE_STOP_HOOK_SCRIPT_NAMES,
    CODEX_TASK_STOP_SCRIPT,
    ALL_CODEX_NATIVE_POST_TOOL_USE_HOOK_SCRIPT_NAMES,
    CODEX_SHELL_TOOL_MATCHER,
    ANTIGRAVITY_HOOKS_FILE_NAME,
} from './install-constants.mjs';
import {
    ALL_REPLACED_PLUGIN_SPECS,
    ALL_RETIRED_PLUGIN_SPECS,
    IBELICK_SKILLS_PLUGIN_SPEC,
    PSTACK_PLUGIN_SPEC,
    SECURITY_GUIDANCE_PLUGIN_SPEC,
    SESSION_STRIP_PLUGIN_SPEC,
    isMarketplaceAutoUpdateOff,
    writeMarketplaceAutoUpdate,
    installMarketplacePlugins,
    carryReplacedPluginOptions,
    modsFrameworkPluginSpecs,
    removeRetiredMarketplacePlugins,
    replacedSpecsToRemove,
    shouldInstallMarketplacePlugin,
} from './install-pstack-plugin.mjs';
import {
    DEEPSTACK_PLUGIN_SPEC,
    installDeepStackForHosts,
    removeDeepStackCursorHooks,
    removeRetiredCursorFirstTaskHook,
} from './install-deepstack-plugin.mjs';
import {
    PELE_PACKAGE_SPEC,
    installPelePackage,
    peleInstallDirectory,
    removePelePackage,
} from './install-pele-package.mjs';
import { seedCodexPstackModels } from './seed-codex-pstack-models.mjs';
import { CLAUDE_PSTACK_SHEET_NAME, seedClaudePstackModels } from './seed-claude-pstack-models.mjs';
import {
    removeCursorAgentsGuidanceHooks,
    writeCursorAgentsGuidanceHooks,
} from './cursor-agents-guidance.mjs';
import { updateCursorHooksFile, withOwnedCursorHooks, withoutOwnedCursorHooks } from './cursor-native-hooks.mjs';
import {
    installAntigravitySessionStripPlugin,
    removeAntigravityHooks,
    removeAntigravitySessionStripPlugin,
    writeAntigravityHooks,
} from './antigravity-hooks.mjs';
import {
    removeCodexSkillDedup,
    writeCodexSkillDedup,
} from './codex-dedup-skills.mjs';
import {
    codexSolPromptPath,
    codexSolSettingSnapshotPaths,
    installCodexSolPrompt,
    removeCodexSolSetting,
    SOL_PROMPT_DIRECTORY_NAME,
    SOL_PROMPT_FILE_NAME,
    writeCodexSolSetting,
} from './codex-trimmed-sol.mjs';
import {
    removeCodexDeepenGuidance,
    removeCodexPackageGuidance,
    removeCodexQuestionGuidance,
    removeGeminiContextFileName,
    renderCodexRuleGuidance,
    writeCodexAgentsGuidance,
    writeCodexPackageGuidance,
    writeCodexQuestionGuidance,
    writeGeminiContextFileName,
} from './codex-skill-load-block.mjs';
import {
    continuityHostConfigurationPaths,
    removeContinuityHooks,
} from './prune-session-continuity.mjs';
import { removeNativeDispatchHooks } from './prune-native-dispatch-hooks.mjs';
import { removeRetiredPstackInstallation } from './prune-retired-pstack-store.mjs';
import {
    resolveInstallRoot,
    parseExplicitTargetFromArgv,
    isAllowedInstallDestination,
} from './resolve-install-root.mjs';
import {
    resolvePackageManagedDirectory,
} from './resolve-package-managed-directory.mjs';
import {
    ensureDirectoryPointer,
    ensureLinkedSkillFolder,
    isLinkToOtherDirectory,
    POINTER_ACTION_CREATED,
    readPathKind,
} from './publish-directory-pointer.mjs';
import {
    parseInstallTargetSelectionFromArgv,
    resolveInstallTargets,
    buildTargetManifestRecord,
    stripTargetSelectionFlagsFromArgv,
    resolveProfilesRootDirectory,
    MAIN_DEFAULT_TARGET_IDENTITY,
    TARGET_IDENTITY_FLAG,
} from './select-install-targets.mjs';
import {
    buildInstallPlan,
    buildUninstallPlan,
    InstallPlanPreflightError,
} from './install-plan.mjs';
import {
    FAULT_PHASES,
    InstallTransactionFaultError,
    TRANSACTION_JOURNAL_DIRECTORY_NAME,
    capturePriorInstallSnapshot,
    resolveFaultPhaseFromEnvironment,
    runWithInstallTransaction,
} from './install-transaction.mjs';
import { findShadowingGlobalInstall, shadowingGlobalAdvice } from './global-install-shadow.mjs';
import { holdInstallLock } from './install-lock.mjs';
import { ALLOW_DOWNGRADE_FLAG, olderPackageRefusal } from './older-package-refusal.mjs';
import {
    addReviewRecorderToProfiles,
    addStopGatesToProfiles,
    otherProfileSettingsPaths,
    removeStopGatesFromProfiles,
    splitUnreadableProfileSettings,
    unparsedSettingsMayHoldGate,
} from './profile-stop-gate.mjs';
import { pythonExecutableProbeCommand, pythonVersionMeetsFloor } from './python-probe.mjs';
import { writeFileAtomically } from './write-file-atomically.mjs';

const PACKAGE_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const INSTALL_ROOT_RESOLUTION = resolveInstallRoot({
    environment: process.env,
    homeDirectory: homedir(),
    explicitTarget: (() => {
        try {
            return parseExplicitTargetFromArgv(process.argv.slice(2));
        } catch {
            return null;
        }
    })(),
});
const CLAUDE_HOME = INSTALL_ROOT_RESOLUTION.managedRoot;
const AGENTS_HOME = INSTALL_ROOT_RESOLUTION.agentsHome;
const MANIFEST_FILE = INSTALL_ROOT_RESOLUTION.manifestFilePath;
const MYPY_INI_INSTALL_PATH = INSTALL_ROOT_RESOLUTION.mypyIniInstallPath;
const PACKAGE_NAME = 'claude-dev-env';
const MANAGED_PROMPT_HOOK_STATUS_PREFIX = `${PACKAGE_NAME}: `;
const PACKAGE_VERSION = JSON.parse(readFileSync(join(PACKAGE_ROOT, 'package.json'), 'utf8')).version;
const packageRequire = createRequire(import.meta.url);

/**
 * Target identity for the current process hop. Multi-profile parent hops re-exec
 * each child with --target-identity; a bare main install stays "main".
 */
const INSTALL_TARGET_IDENTITY = (() => {
    try {
        const selection = parseInstallTargetSelectionFromArgv(process.argv.slice(2));
        if (selection.targetIdentity) {
            return selection.targetIdentity;
        }
        if (selection.mode === 'profiles' && selection.allProfileIds.length === 1) {
            return selection.allProfileIds[0];
        }
        return MAIN_DEFAULT_TARGET_IDENTITY;
    } catch {
        return MAIN_DEFAULT_TARGET_IDENTITY;
    }
})();

export const CONTENT_DIRECTORIES = ['rules', 'docs', 'commands', 'system-prompts', '_shared', 'audit-rubrics'];

/**
 * Every top-level lookup directory the installer writes into under ~/.claude:
 * the content directories plus skills, agents, and hooks. Skills and agents
 * live under the agents home. `~/.claude/skills` is a folder of links into
 * it, and `~/.claude/agents` is a directory pointer to that home. The uninstall
 * purge walks this list to find the root a recorded file belongs to and to drop
 * a managed directory the purge empties, and the full-install stale-file prune
 * walks it to give each root its own diff.
 */
export const MANAGED_TOP_LEVEL_DIRECTORY_NAMES = [
    ...CONTENT_DIRECTORIES,
    MANAGED_SKILLS_DIRECTORY_NAME,
    MANAGED_AGENTS_DIRECTORY_NAME,
    MANAGED_SCRIPTS_DIRECTORY_NAME,
    MANAGED_HOOKS_DIRECTORY_NAME,
];

const SKILL_MANIFEST_FILENAME = 'SKILL.md';
const SHARED_SKILL_DIRECTORIES = new Set(['_shared']);
const PRUNED_SKILLS_BACKUP_DIRECTORY_NAME = '.claude-dev-env-pruned';
const RETIRED_SKILL_REASON_LABEL = 'retired';
const CLAUDE_ONLY_SKILL_REASON_LABEL = 'model invocation off';
const STALE_FILE_REASON_LABEL = 'stale';
const MANIFEST_MANAGED_PERMISSIONS_KEY = 'managedPermissions';

/**
 * Managed-home-relative directories this package leaves to whoever deployed
 * them: it writes nothing inside them and prunes nothing out of them.
 *
 * `scripts/profile-isolation-launchers` is the live CLI profile launcher. Its
 * executable modules are deployed from a separate source, so a payload covering
 * only part of that tree left config and code out of step. This package stopped
 * shipping its part, and the stale-file prune reads a path the package no longer
 * writes as stale, which would move the live files aside on the next install.
 * Naming the directory here keeps both halves of the tree with their owner.
 */
const RETAINED_UNMANAGED_RELATIVE_PATHS = [
    'scripts/profile-isolation-launchers',
];

/**
 * Report whether a path a prior manifest recorded sits inside a directory this
 * package leaves to another owner.
 *
 * @param {string} candidatePath The absolute path the prior manifest recorded.
 * @param {string} managedHomeDirectory The managed home the relative names resolve against.
 * @returns {boolean} True when the path sits inside a retained unmanaged directory.
 */
function isRetainedUnmanagedPath(candidatePath, managedHomeDirectory) {
    return RETAINED_UNMANAGED_RELATIVE_PATHS.some(
        relativePath => isInsideDirectory(candidatePath, join(managedHomeDirectory, relativePath)),
    );
}

export const CORE_INCLUDE_DIRECTORIES = [
    'rules', 'docs', 'commands', 'agents', 'audit-rubrics', '_shared', 'scripts',
];

export const CORE_SKILLS = [
    'orchestrator', 'team-advisor',
    'grok-spawn',
    'codex-cleanse',
    'everything-search',
    'test-runner',
    'privacy-hygiene',
    'issue-tracker',
    'task-build',
    'eli5',
    'efficient-review',
    'pr-visual',
    'webgl-presents',
];

const GIT_COMMAND_TIMEOUT_MS = GIT_METADATA_TIMEOUT_SECONDS * 1000;

function safeDirectoryGitArguments(packageDirectory) {
    const roots = new Set();
    const seeds = [resolve(packageDirectory)];
    try {
        seeds.push((realpathSync.native || realpathSync)(packageDirectory));
    } catch {}
    for (const seed of seeds) {
        for (let dir = seed; dir; dir = dirname(dir) === dir ? null : dirname(dir)) {
            if (existsSync(join(dir, '.git'))) {
                roots.add(dir.replaceAll('\\', '/'));
                break;
            }
        }
    }
    return [...roots].flatMap(root => ['-c', `safe.directory=${root}`]);
}

export function collectPackageSourceConflicts(packageDirectory) {
    const gitConflictStatusCodes = new Set(['DD', 'AU', 'UD', 'UA', 'DU', 'AA', 'UU']);
    const porcelainStatusLineMinLength = 4;
    const porcelainStatusCodeLength = 2;
    const porcelainPathOffset = 3;
    const gitNotARepoExitStatus = 128;
    const gitNotARepoStderrMarker = 'not a git repository';
    const gitBinaryMissingErrorCode = 'ENOENT';
    let porcelainOutput;
    try {
        porcelainOutput = execFileSync(
            'git',
            [...safeDirectoryGitArguments(packageDirectory), 'status', '--porcelain', '-z', '--', '.'],
            {
                cwd: packageDirectory,
                encoding: 'utf8',
                stdio: ['ignore', 'pipe', 'pipe'],
                timeout: GIT_COMMAND_TIMEOUT_MS,
            },
        );
    } catch (gitInvocationError) {
        const isGitBinaryMissing = gitInvocationError.code === gitBinaryMissingErrorCode;
        if (isGitBinaryMissing) {
            console.error(
                '  Note: source-state guard skipped — git binary not available on PATH.',
            );
            return [];
        }
        const stderrText = gitInvocationError.stderr ? gitInvocationError.stderr.toString() : '';
        const isNotARepoFailure = gitInvocationError.status === gitNotARepoExitStatus
            && stderrText.includes(gitNotARepoStderrMarker);
        if (isNotARepoFailure) {
            return [];
        }
        throw gitInvocationError;
    }
    const allConflicts = [];
    for (const rawRecord of porcelainOutput.split('\0')) {
        if (rawRecord.length < porcelainStatusLineMinLength) continue;
        const statusCode = rawRecord.slice(0, porcelainStatusCodeLength);
        if (!gitConflictStatusCodes.has(statusCode)) continue;
        const conflictPath = rawRecord.slice(porcelainPathOffset);
        allConflicts.push({ statusCode, path: conflictPath });
    }
    return allConflicts;
}

function resolveDependencyPackageRoot(dependencyPackageName) {
    const dependencyPackageJsonPath = packageRequire.resolve(
        `${dependencyPackageName}/package.json`
    );
    return dirname(dependencyPackageJsonPath);
}

/**
 * Discovers the install groups contributed by resolvable dependency packages and
 * the names of the declared dependencies that failed to resolve.
 *
 * A dependency that cannot be resolved contributes no group, so its skills never
 * enter the installed set. The retired-skill prune subtracts the installed set
 * from the ever-shipped set, so an unresolved dependency whose skills migrated
 * out of the main package would leave those live skills looking retired. The
 * returned unresolved-name list lets the caller skip the prune in that degraded
 * mode rather than delete a live skill.
 *
 * @returns {{groups: object, unresolvedDependencyNames: string[]}} The resolvable
 *   dependency groups keyed by group name, and the names that failed to resolve.
 */
function discoverDependencyGroups() {
    const ownPackageJsonPath = join(PACKAGE_ROOT, 'package.json');
    const ownPackageJson = JSON.parse(readFileSync(ownPackageJsonPath, 'utf8'));
    const dependencies = ownPackageJson.dependencies || {};
    const discoveredGroups = {};
    const unresolvedDependencyNames = [];
    for (const dependencyName of Object.keys(dependencies)) {
        let dependencyRoot;
        try {
            dependencyRoot = resolveDependencyPackageRoot(dependencyName);
        } catch {
            console.error(`  WARNING: Could not resolve dependency ${dependencyName}, skipping`);
            unresolvedDependencyNames.push(dependencyName);
            continue;
        }
        const dependencyPackageJson = JSON.parse(
            readFileSync(join(dependencyRoot, 'package.json'), 'utf8')
        );
        const groupName = dependencyPackageJson.claudeDevEnv?.groupName
            || dependencyName.replace(new RegExp('^@[^/]+/'), '');
        const group = {
            description: dependencyPackageJson.description || dependencyName,
            packageRoot: dependencyRoot,
        };
        const skillsDirectory = resolvePackageManagedDirectory(
            dependencyRoot,
            MANAGED_SKILLS_DIRECTORY_NAME,
        );
        if (existsSync(skillsDirectory)) {
            group.skills = readdirSync(skillsDirectory, { withFileTypes: true })
                .filter(entry => entry.isDirectory())
                .map(entry => entry.name);
        }
        const hooksDirectory = join(dependencyRoot, MANAGED_HOOKS_DIRECTORY_NAME);
        if (existsSync(hooksDirectory)) {
            const hookFiles = collectFiles(hooksDirectory)
                .filter(file => !file.endsWith('hooks.json'))
                .filter(file => {
                    const baseName = file.replace(/\\/g, '/').split('/').pop();
                    return !baseName.startsWith('test_');
                })
                .map(file => relative(hooksDirectory, file).replace(/\\/g, '/'));
            if (hookFiles.length > 0) {
                group.includeHookFiles = hookFiles;
            }
        }
        const rulesDirectory = join(dependencyRoot, 'rules');
        if (existsSync(rulesDirectory)) {
            const ruleFiles = readdirSync(rulesDirectory)
                .filter(file => file.endsWith('.md'));
            if (ruleFiles.length > 0) {
                group.includeRules = ruleFiles;
            }
        }
        discoveredGroups[groupName] = group;
    }
    return { groups: discoveredGroups, unresolvedDependencyNames };
}

const dependencyDiscovery = discoverDependencyGroups();
const UNRESOLVED_DEPENDENCY_NAMES = dependencyDiscovery.unresolvedDependencyNames;

export const INSTALL_GROUPS = {
    core: {
        description: 'Development standards, hooks, agents, commands',
        skills: CORE_SKILLS,
        includeDirectories: CORE_INCLUDE_DIRECTORIES,
        includeAllHooks: true,
        includeCodexRules: true,
    },
    ...dependencyDiscovery.groups,
};

export function pythonCandidatesForPlatform(platform) {
    const windowsOrder = [
        { command: 'py -3', versionFlag: '--version' },
        { command: 'python', versionFlag: '--version' },
    ];
    const defaultOrder = [
        { command: 'python3', versionFlag: '--version' },
        { command: 'python', versionFlag: '--version' },
        { command: 'py -3', versionFlag: '--version' },
    ];
    return platform === 'win32' ? windowsOrder : defaultOrder;
}

/**
 * Reports whether a resolved interpreter path belongs to the Microsoft Store
 * Python, whose `python.exe` App Execution Alias reparse stub cannot be spawned
 * as a hook subprocess. Both the alias under `Microsoft\WindowsApps` and the
 * package executable under `Program Files\WindowsApps` sit beneath a
 * `WindowsApps` directory, so the installer skips any candidate resolving there.
 *
 * @param {string} executablePath Absolute interpreter path from sys.executable.
 * @returns {boolean} True when the path lives under a WindowsApps directory.
 */
export function isWindowsStorePythonStub(executablePath) {
    return /[\\/]windowsapps[\\/]/i.test(executablePath);
}

/**
 * Split a stored Python command into an executable and prefix arguments.
 *
 * Args:
 *   pythonCommand: The command the installer detected (`py -3`, `python3`, or a path).
 *
 * Returns:
 *   `{ file, prefixArguments }` for `execFileSync`.
 */
export function pythonFileAndPrefixArguments(pythonCommand) {
    if (pythonCommand === WINDOWS_PYTHON_LAUNCHER_COMMAND) {
        return { file: 'py', prefixArguments: ['-3'] };
    }
    const unquoted = pythonCommand.replace(/^"(.*)"$/, '$1');
    return { file: unquoted, prefixArguments: [] };
}

/**
 * Install the pstack plugin from its marketplace into the hosts this run serves.
 *
 * The plugin carries its own skills, agents, and SessionStart hook, so the step
 * reports its outcome rather than adding paths to the install manifest. A host
 * without its command-line tool is skipped and a failing command is reported,
 * so the rules, hooks, and skills this run already wrote still reach their
 * durable places.
 *
 * @returns {{status: string, hosts: object[], warning: string|null}} The outcome.
 */
export function installPstackPluginForHosts() {
    return installMarketplacePlugins([PSTACK_PLUGIN_SPEC], {
        claudeRoot: CLAUDE_HOME,
        codexHome: INSTALL_ROOT_RESOLUTION.codexHomeDirectory,
    });
}

/**
 * Link enabled Claude plugin skills into the agents skills folder so Codex and
 * Antigravity load them without adding duplicates to the Claude skills folder.
 *
 * @param {object} options Target directories and Python command.
 * @param {string} options.pythonCommand The detected Python interpreter command.
 * @param {string} options.claudeHome The managed Claude root.
 * @param {string} options.agentsHome The paired agents home.
 * @param {string} options.skillsLookupDirectory The Claude skills lookup folder, which holds sync-dev-env as a link into the agents home or, while its SKILL.md turns model invocation off, as a copy of its own.
 * @returns {{status: string, summaryLine: string|null, skippedLines: string[], warning: string|null}} The link outcome.
 */
export function linkEnabledPluginSkills({
    pythonCommand,
    claudeHome,
    agentsHome,
    skillsLookupDirectory,
    codexHome = null,
}) {
    const linkerScriptPath = join(
        skillsLookupDirectory,
        'sync-dev-env',
        'scripts',
        'link_plugin_skills.py',
    );
    if (!existsSync(linkerScriptPath)) {
        return { status: 'skipped', summaryLine: null, skippedLines: [], warning: null };
    }
    const { file, prefixArguments } = pythonFileAndPrefixArguments(pythonCommand);
    const commandArguments = [
        ...prefixArguments,
        linkerScriptPath,
        '--claude-home',
        claudeHome,
        '--agents-home',
        agentsHome,
    ];
    if (codexHome) {
        commandArguments.push('--codex-home', codexHome);
    } else {
        commandArguments.push('--no-codex-home');
    }
    const outcome = spawnSync(
        file,
        commandArguments,
        { encoding: 'utf8' },
    );
    if (outcome.error || outcome.status !== 0) {
        const detail = (outcome.stderr || outcome.stdout || outcome.error?.message || `exit ${outcome.status}`)
            .trim()
            .split(/\r?\n/)
            .map(eachLine => eachLine.trim())
            .filter(Boolean)
            .join(' ');
        return {
            status: 'failed',
            summaryLine: null,
            skippedLines: [],
            warning: `Plugin skill link sync failed: ${detail}`,
        };
    }
    const outputLines = (outcome.stdout || '')
        .split(/\r?\n/)
        .map(eachLine => eachLine.trim())
        .filter(Boolean);
    const summaryLine = outputLines.at(-1) ?? null;
    const skippedLines = outputLines.filter(eachLine => eachLine.startsWith('skipped '));
    return { status: 'linked', summaryLine, skippedLines, warning: null };
}

/** Side steps that need the user, repeated at the end of the run so none scrolls past unseen. */
const allActionNeededLines = [];

function printPluginHostOutcomes(allSpecs, pluginOutcome) {
    for (const eachSpec of allSpecs) {
        for (const eachHost of pluginOutcome.hosts) {
            const outcomeLine = eachHost.warning
                ? `${eachSpec.label} (${eachHost.host}): ${eachHost.status} — ${eachHost.warning}`
                : `${eachSpec.label} (${eachHost.host}): ${eachHost.status}`;
            console.log(`  ${outcomeLine}`);
            if (eachHost.status === 'failed') allActionNeededLines.push(outcomeLine);
        }
    }
}

function removeAndReportRetiredPlugins(allRetiredSpecs) {
    const retiredPlugins = removeRetiredMarketplacePlugins(allRetiredSpecs, {
        claudeRoot: CLAUDE_HOME,
        pruneEnabledPlugins: true,
    });
    for (const eachIdentifier of retiredPlugins.removedIdentifiers) {
        console.log(`  Retired plugin uninstalled: ${eachIdentifier}`);
    }
    for (const eachFailure of retiredPlugins.failedRemovals) {
        console.warn(`  Warning: retired plugin ${eachFailure.pluginIdentifier} was not uninstalled: ${eachFailure.detail}`);
    }
    return retiredPlugins;
}

function printActionNeeded() {
    if (allActionNeededLines.length === 0) return;
    console.warn(`Action needed (${allActionNeededLines.length}):`);
    for (const eachLine of allActionNeededLines) console.warn(`  - ${eachLine}`);
    console.warn('');
}

function seedSubagentModelPolicy() {
    const policyDirectory = join(AGENTS_HOME, CURSOR_RULES_DIRECTORY_NAME);
    const policyPath = join(policyDirectory, SUBAGENT_MODEL_POLICY_FILE_NAME);
    const policySource = join(PACKAGE_ROOT, 'rules', SUBAGENT_MODEL_POLICY_FILE_NAME);
    mkdirSync(policyDirectory, { recursive: true });
    try {
        copyFileSync(policySource, policyPath, filesystemConstants.COPYFILE_EXCL);
        return policyPath;
    } catch (copyError) {
        if (copyError.code === 'EEXIST') return null;
        throw copyError;
    }
}

/**
 * Removes the retired session-continuity registrations from the named hosts.
 *
 * An earlier claude-dev-env registered the companion in Claude, Codex, and
 * Cursor. The pstack plugin now carries the SessionStart context the companion
 * supplied, so a registration left behind points every session at a deleted
 * script. Every install clears all three hosts; an uninstall passes the two the
 * settings block does not already own. An empty or blank configuration file
 * holds no registration, so it is left as it is, the way the settings loader
 * reads an empty settings.json as an empty object.
 *
 * @param {string[]} [hosts] The hosts to clear. Defaults to all three.
 * @returns {string[]} The host configuration paths this run changed.
 */
function removeRetiredSessionContinuityHooks(hosts = ['claude', 'codex', 'cursor']) {
    const configurationPaths = continuityHostConfigurationPaths(INSTALL_ROOT_RESOLUTION);
    const changedPaths = [];
    for (const host of hosts) {
        const configurationPath = configurationPaths[host];
        if (!existsSync(configurationPath)) continue;
        const configurationText = readFileSync(configurationPath, 'utf8');
        if (!configurationText.trim()) continue;
        const configuration = JSON.parse(configurationText);
        if (removeContinuityHooks(configuration) === 0) continue;
        const indent = hostConfigurationIndent(configurationText);
        writeFileAtomically(configurationPath, JSON.stringify(configuration, null, indent) + '\n');
        changedPaths.push(configurationPath);
        console.log(`  Session continuity: retired hook registrations removed from ${configurationPath}`);
    }
    return changedPaths;
}

/**
 * Strip whole-event native dispatcher registrations from the Claude settings
 * and the Codex hooks file.
 *
 * The install registers each hook as its own command, so a dispatcher entry
 * beside them runs every hook of that event twice. A missing or empty file
 * holds no registration and is left as it is. In the Codex hooks file, an
 * event that holds only the dispatcher keeps it, because an install can leave
 * Codex without single hook commands.
 *
 * @returns {number} How many registrations this run removed.
 */
function removeNativeDispatchHookRegistrations() {
    const configurationPaths = continuityHostConfigurationPaths(INSTALL_ROOT_RESOLUTION);
    let totalRemovedCount = 0;
    for (const host of ['claude', 'codex']) {
        const configurationPath = configurationPaths[host];
        if (!existsSync(configurationPath)) continue;
        const configurationText = readFileSync(configurationPath, 'utf8');
        if (!configurationText.trim()) continue;
        const configuration = JSON.parse(configurationText);
        const removedCount = removeNativeDispatchHooks(configuration, { onlyBesideOtherCommands: host === 'codex' });
        if (removedCount === 0) continue;
        writeFileAtomically(
            configurationPath,
            JSON.stringify(configuration, null, hostConfigurationIndent(configurationText)) + '\n',
        );
        console.log(`  Native dispatcher: ${removedCount} duplicate hook registration(s) removed from ${configurationPath}`);
        totalRemovedCount += removedCount;
    }
    removeCursorDaemonHookRegistrations(INSTALL_ROOT_RESOLUTION.cursorInstallDirectory);
    return totalRemovedCount;
}

function removeCursorDaemonHookRegistrations(cursorDirectory) {
    if (!cursorDirectory) return null;
    return updateCursorHooksFile(
        cursorDirectory,
        configuration => withoutOwnedCursorHooks(configuration, command => isDaemonHookCommand(command, ['cursor'])),
    );
}

function wireDaemonHookRegistrations(nativeHookBinary) {
    const configurationPaths = continuityHostConfigurationPaths(INSTALL_ROOT_RESOLUTION);
    const timeoutsByEvent = {
        SessionStart: 1800,
        UserPromptSubmit: 60,
        PreToolUse: 120,
        PostToolUse: 60,
        Stop: 300,
    };
    const normalizePath = value => {
        const forward = value.replace(/\\/g, '/');
        return process.platform === 'win32' ? forward.toLowerCase() : forward;
    };
    for (const host of ['claude', 'codex']) {
        const configurationPath = configurationPaths[host];
        if (!existsSync(configurationPath)) continue;
        const configurationText = readFileSync(configurationPath, 'utf8');
        if (!configurationText.trim()) continue;
        const configuration = JSON.parse(configurationText);
        const configDir = host === 'claude' ? CLAUDE_HOME : dirname(configurationPath);
        const hooksDir = join(configDir, MANAGED_HOOKS_DIRECTORY_NAME);
        const normalizedPrefix = `${normalizePath(hooksDir)}/`;
        const changed = wireDaemonHooks(configuration, {
            binary: nativeHookBinary,
            runtime: host,
            configDir,
            hooksDir,
            formatPath: commandArgumentFromPath,
            timeoutsByEvent,
            isOwnedCommand: command => normalizePath(command.replaceAll("'\\''", "'")).includes(normalizedPrefix)
                && (host !== 'codex' || (!command.includes('secret_input_gate.py') && !command.includes('pr_babysit_model_gate.py'))),
        });
        if (!changed) continue;
        writeFileAtomically(
            configurationPath,
            JSON.stringify(configuration, null, hostConfigurationIndent(configurationText)) + '\n',
        );
        console.log(`  Native daemon: wired ${host} hooks in ${configurationPath}`);
    }
    const cursorDirectory = INSTALL_ROOT_RESOLUTION.cursorInstallDirectory;
    if (cursorDirectory && existsSync(cursorDirectory)) {
        const claudeHooksDirectory = join(CLAUDE_HOME, MANAGED_HOOKS_DIRECTORY_NAME);
        const cursorEntries = cursorDaemonHooks({
            binary: nativeHookBinary,
            configDir: CLAUDE_HOME,
            hooksDir: claudeHooksDirectory,
            formatPath: commandArgumentFromPath,
        });
        const cursorHooksPath = updateCursorHooksFile(
            cursorDirectory,
            configuration => withOwnedCursorHooks(
                configuration,
                command => isDaemonHookCommand(command, ['cursor']),
                cursorEntries,
            ),
            { createWhenMissing: true },
        );
        if (cursorHooksPath) console.log(`  Native daemon: wired cursor hooks in ${cursorHooksPath}`);
    }
}

/**
 * Formats an absolute interpreter path as a settings.json hook command prefix:
 * forward-slash separators, double-quoted when the path contains a space so the
 * harness parses the interpreter as a single argument.
 *
 * @param {string} executablePath Absolute interpreter path from sys.executable.
 * @returns {string} The command-prefix form of the interpreter path.
 */
export function interpreterCommandFromPath(executablePath) {
    const forwardSlashedPath = executablePath.replace(/\\/g, '/');
    return forwardSlashedPath.includes(' ') ? `"${forwardSlashedPath}"` : forwardSlashedPath;
}

/**
 * Formats a path as one shell argument for the selected platform.
 *
 * @param {string} path Path to format.
 * @param {string} platform Platform whose shell will parse the argument.
 * @returns {string} A quoted shell argument.
 */
export function commandArgumentFromPath(path, platform = process.platform) {
    const forwardSlashedPath = path.replace(/\\/g, '/');
    if (platform === 'win32') {
        if (/^[A-Za-z0-9_./:@+=,-]+$/.test(forwardSlashedPath)) return forwardSlashedPath;
        return forwardSlashedPath.split('%').map(segment => `"${segment}"`).join('^%');
    }
    if (/^[A-Za-z0-9_./:@%+=,-]+$/.test(forwardSlashedPath)) return forwardSlashedPath;
    return `'${forwardSlashedPath.replace(/'/g, "'\\''")}'`;
}

/**
 * Quotes standalone plugin-root hook paths while preserving inline commands.
 *
 * @param {string} commandString Source hook command.
 * @param {string} pluginRootForward Forward-slash plugin root directory.
 * @returns {string} Rewritten hook command.
 */
function quoteStandalonePluginRootHookPath(commandString, pluginRootForward) {
    const standalonePathPattern = /(^|\s)(["']?)\$\{CLAUDE_PLUGIN_ROOT\}(\/hooks\/[^\s"']*?\.py)\2(?=$|[\s;&|])/g;
    return commandString.replace(
        standalonePathPattern,
        (_match, argumentPrefix, _sourceQuote, relativeHookPath) => (
            `${argumentPrefix}${commandArgumentFromPath(
                `${pluginRootForward}${relativeHookPath}`,
            )}`
        ),
    );
}

export { pythonVersionMeetsFloor };

/**
 * Runs one Python probe command and returns its trimmed standard output.
 *
 * @param {string} commandLine The shell command to run.
 * @returns {string} The trimmed output.
 */
function runPythonProbe(commandLine) {
    return execSync(commandLine, { encoding: 'utf8', stdio: ['pipe', 'pipe', 'pipe'], timeout: PYTHON_PROBE_TIMEOUT_MILLISECONDS }).trim();
}

/**
 * Picks the interpreter command baked into every managed hook in settings.json.
 * A candidate below the package Python floor (MINIMUM_PYTHON_VERSION) is
 * skipped, so an install on an older Python stops with the missing-Python
 * message and installs no hooks that cannot start there.
 * On win32 the first working candidate is resolved to its absolute
 * sys.executable and that path is baked in, so a later PATH change or Microsoft
 * Store update that re-points the `py`/`python` launcher cannot silently break
 * the hooks; candidates resolving to the non-spawnable WindowsApps stub are
 * skipped. The path probe runs in isolated mode so the folder the installer
 * runs from cannot slow or change it. Other platforms keep the bare command
 * (e.g. `python3`).
 *
 * @param {(commandLine: string) => string} [runProbe] Runs one probe command and returns its output.
 * @param {string} [platform] The platform whose candidates and path rules apply.
 * @returns {string|null} The interpreter command, or null when none is usable.
 */
export function detectPython(runProbe = runPythonProbe, platform = process.platform) {
    const candidates = pythonCandidatesForPlatform(platform);
    for (const { command, versionFlag } of candidates) {
        try {
            const version = runProbe(`${command} ${versionFlag}`);
            if (!pythonVersionMeetsFloor(version)) continue;
            if (platform !== 'win32') return command;
            const executablePath = runProbe(pythonExecutableProbeCommand(command));
            if (!executablePath || isWindowsStorePythonStub(executablePath)) continue;
            return interpreterCommandFromPath(executablePath);
        } catch { /* try next */ }
    }
    return null;
}

/**
 * Report whether a source entry belongs to a build artifact the installer leaves
 * in the package source.
 *
 * @param {string} entryName One directory entry's name.
 * @returns {boolean} True when the walk skips the entry and everything under it.
 */
function isSkippedSourceEntry(entryName) {
    if (SKIPPED_SOURCE_ENTRY_NAMES.has(entryName)) return true;
    return SKIPPED_SOURCE_FILE_EXTENSIONS.has(extname(entryName).toLowerCase());
}

/**
 * List every file under a source directory, skipping the build artifacts a
 * contributor's local tooling writes beside the source.
 *
 * Running the Python suites fills the package source with `__pycache__` trees and
 * tool caches. The `files` negations in `package.json` keep them out of the
 * published tarball, with `.npmignore` carrying the same patterns for tooling
 * that reads it, so an `npx` install never sees them; a local
 * `node bin/install.mjs` reads the working tree directly, so the walk itself
 * skips them. `SKIPPED_SOURCE_ENTRY_NAMES` and
 * `SKIPPED_SOURCE_FILE_EXTENSIONS` name what drops out.
 *
 * The skip and the cleanup of artifacts an earlier install already copied are one
 * code path. A `.pyc` a prior manifest records under any managed root sits
 * outside the set this walk returns, so the next full install reads it as stale,
 * moves it into that run's backup root, and drops it from the manifest the run
 * writes.
 *
 * @param {string} directory The absolute source directory to walk.
 * @returns {string[]} Absolute paths of the files the installer copies.
 */
export function collectFiles(directory) {
    const collected = [];
    if (!existsSync(directory)) return collected;
    const entries = readdirSync(directory, { withFileTypes: true });
    for (const entry of entries) {
        if (isSkippedSourceEntry(entry.name)) continue;
        const entryPath = join(directory, entry.name);
        if (entry.isDirectory()) {
            collected.push(...collectFiles(entryPath));
        } else {
            collected.push(entryPath);
        }
    }
    return collected;
}

let cachedRunBackupRoot = null;

/**
 * Return the one backup directory this install run moves pruned content into.
 *
 * Retired skill directories and the stale files of every managed root share a
 * single timestamped root, so one run leaves one recovery point rather than
 * several.
 *
 * @returns {string} Absolute path to the run's backup root.
 */
function currentRunBackupRoot() {
    if (cachedRunBackupRoot === null) {
        const runTimestamp = new Date().toISOString().replace(/[:.]/g, '-');
        cachedRunBackupRoot = join(CLAUDE_HOME, PRUNED_SKILLS_BACKUP_DIRECTORY_NAME, runTimestamp);
    }
    return cachedRunBackupRoot;
}

/**
 * Remove every run backup directory sitting beside the one this run wrote, which
 * places the sweep in ~/.claude/.claude-dev-env-pruned.
 *
 * A pruning install leaves one timestamped recovery point, and a recovery point
 * is worth keeping only while it describes content close to what sits on disk.
 * Keeping the newest run holds the recovery the user reaches for and bounds a
 * directory that otherwise grows with every install.
 *
 * Only a direct child whose name carries this installer's timestamp shape is
 * removed, so anything else under the backup directory stays. The pruned-backup
 * directory itself stays too, since it holds the current run. A removal that
 * fails logs a warning and the sweep continues, so retention never ends an
 * install.
 *
 * @param {string} keptRunBackupRoot Absolute path to this run's backup directory.
 * @returns {number} How many superseded run backup directories were removed.
 */
function removeSupersededRunBackups(keptRunBackupRoot) {
    const prunedBackupDirectory = dirname(keptRunBackupRoot);
    const keptComparisonKey = comparisonKeyForPath(keptRunBackupRoot);
    let allEntries;
    try {
        allEntries = readdirSync(prunedBackupDirectory, { withFileTypes: true });
    } catch (readError) {
        console.warn(`  Warning: could not read ${PRUNED_SKILLS_BACKUP_DIRECTORY_NAME} to retire older backups (${readError.message})`);
        return 0;
    }
    let removedCount = 0;
    for (const entry of allEntries) {
        if (!entry.isDirectory()) continue;
        if (!RUN_BACKUP_DIRECTORY_NAME_PATTERN.test(entry.name)) continue;
        const runBackupPath = join(prunedBackupDirectory, entry.name);
        if (comparisonKeyForPath(runBackupPath) === keptComparisonKey) continue;
        try {
            rmSync(runBackupPath, { recursive: true });
            removedCount++;
        } catch (removalError) {
            console.warn(`  Warning: could not remove older prune backup ${relative(CLAUDE_HOME, runBackupPath)} (${removalError.message})`);
        }
    }
    return removedCount;
}

/**
 * Remove a directory tree that holds no file, walking depth first.
 *
 * `rmdirSync` removes only an empty directory, so a directory holding content
 * survives and the walk stops there. `moveIntoRunBackup` creates the directories
 * leading to a backup path before it renames, so a run whose every move failed
 * leaves those directories standing with nothing inside them; clearing the run's
 * backup root this way keeps the pruned-backup directory holding recovery points
 * alone.
 *
 * @param {string} directoryPath The absolute directory to clear.
 * @returns {void}
 */
function removeEmptyDirectoryTree(directoryPath) {
    let childEntries;
    try {
        childEntries = readdirSync(directoryPath, { withFileTypes: true });
    } catch {
        return;
    }
    for (const childEntry of childEntries) {
        if (!childEntry.isDirectory()) continue;
        removeEmptyDirectoryTree(join(directoryPath, childEntry.name));
    }
    try {
        rmdirSync(directoryPath);
    } catch {
        return;
    }
}

/**
 * Retire older run backups once this run has moved content into its own.
 *
 * The sweep answers to what the run moved, so a recovery point is retired only
 * once a newer one holds content. A run that moved nothing leaves every recovery
 * point the user holds where it is, and gives up the empty directories its
 * attempted moves created, so the pruned-backup directory holds recovery points
 * alone.
 *
 * The log line names the run backup and the window it lasts, so a user reading the
 * install output knows where to recover moved content and how long it stays.
 *
 * @param {string} runBackupRoot The run's timestamped backup directory.
 * @param {boolean} didRunMoveContent Whether a move into that directory succeeded.
 * @returns {void}
 */
export function retainNewestRunBackupOnly(runBackupRoot, didRunMoveContent) {
    if (!existsSync(runBackupRoot)) return;
    if (!didRunMoveContent) {
        removeEmptyDirectoryTree(runBackupRoot);
        return;
    }
    const removedCount = removeSupersededRunBackups(runBackupRoot);
    if (removedCount > 0) {
        console.log(`  Prune backups: ${removedCount} older run backup(s) removed — recover moved content from ${PRUNED_SKILLS_BACKUP_DIRECTORY_NAME}/${basename(runBackupRoot)}, which stays until the next pruning install`);
    }
}

/**
 * Move one managed path into the run's backup root, leaving it in place when the
 * move fails.
 *
 * A retired skill directory and a stale file share this mover, so both land under
 * the same timestamped recovery point and both report through the same wording.
 * Content is moved rather than deleted, so a user-authored file that happens to
 * sit inside a managed directory stays recoverable, and a failed move costs at
 * most a cosmetic leftover.
 *
 * A path resolving outside the managed home is left alone with a warning, so a
 * malformed record is caught here rather than inside a rename.
 *
 * @param {string} sourcePath Absolute path under the managed home to move.
 * @param {string} backupRoot The run's timestamped backup directory.
 * @param {string} backupRelativePath Path to mirror the content at inside the backup root.
 * @param {string} reasonLabel Why the path is being moved (`retired` or `stale`).
 * @param {string} managedHomeDirectory The managed home the source must sit under.
 * @returns {boolean} True when the move succeeded.
 */
function moveIntoRunBackup(
    sourcePath, backupRoot, backupRelativePath, reasonLabel, managedHomeDirectory,
) {
    if (!isManagedPath(sourcePath, managedHomeDirectory)) {
        console.warn(`  Warning: leaving ${sourcePath} in place — the ${reasonLabel} path resolves outside ${managedHomeDirectory}`);
        return false;
    }
    const backupPath = join(backupRoot, backupRelativePath);
    const displayPath = relative(managedHomeDirectory, sourcePath);
    const backupDisplayPath = relative(managedHomeDirectory, backupPath);
    try {
        mkdirSync(dirname(backupPath), { recursive: true });
        renameSync(sourcePath, backupPath);
        console.log(`  ✗ ${displayPath} (${reasonLabel} — moved to ${backupDisplayPath})`);
        return true;
    } catch (moveError) {
        console.warn(`  Warning: could not move ${reasonLabel} ${displayPath} to backup, leaving in place (${moveError.message})`);
        return false;
    }
}

/**
 * Report whether a filesystem comparison on this platform ignores letter case.
 *
 * @returns {boolean} True on the platforms whose default filesystem is case-insensitive.
 */
function isCaseInsensitiveFilesystem() {
    return process.platform === 'win32' || process.platform === 'darwin';
}

/**
 * Build the lookup key two absolute paths are compared through: resolved,
 * forward-slashed, and lowercased wherever the filesystem ignores letter case.
 *
 * Case folding is what keeps a case-only rename safe. A skill whose readme ships
 * as `README.md` over an installed `Readme.md` writes its bytes through the
 * existing on-disk name, so a case-sensitive key would read the installed name as
 * a file this run never wrote and move the freshly written content aside.
 *
 * The `isCaseInsensitive` option carries that decision as a value, so a test names
 * the branch it drives and both branches stay covered on a host of either kind.
 *
 * @param {string} filesystemPath A path to build a comparison key for.
 * @param {{isCaseInsensitive?: boolean}} options Whether keys fold letter case; defaults to this host's filesystem.
 * @returns {string} The comparison key.
 */
export function comparisonKeyForPath(filesystemPath, options = {}) {
    const { isCaseInsensitive = isCaseInsensitiveFilesystem() } = options;
    const normalizedPath = normalizePathForComparison(resolve(filesystemPath));
    return isCaseInsensitive ? normalizedPath.toLowerCase() : normalizedPath;
}

/**
 * Report whether a path sits strictly inside a directory.
 *
 * @param {string} candidatePath The absolute path to test.
 * @param {string} directoryPath The absolute directory to test against.
 * @returns {boolean} True when the candidate is a descendant of the directory.
 */
function isInsideDirectory(candidatePath, directoryPath) {
    const relativePath = relative(directoryPath, candidatePath);
    return relativePath !== '' && !relativePath.startsWith('..') && !isAbsolute(relativePath);
}

/**
 * Report whether an absolute path a record names resolves inside ~/.claude.
 *
 * The manifest and the prune both hand raw path strings to code that unlinks or
 * renames them, and a record can arrive malformed — hand-edited, written by an
 * installer running against a different home, or carrying a relative fragment
 * that resolves elsewhere. This guard runs first so a path outside the managed
 * home is skipped with a warning before any root-specific logic sees it. The
 * stale-file prune keeps its own stricter containment test against the
 * destination root it was handed.
 *
 * @param {string} candidatePath The absolute path a record names.
 * @param {string} [managedHomeDirectory] The managed home to test against; defaults to ~/.claude.
 * @returns {boolean} True when the path resolves under the managed home.
 */
function isManagedPath(candidatePath, managedHomeDirectory = CLAUDE_HOME) {
    return isInsideDirectory(resolve(candidatePath), resolve(managedHomeDirectory));
}

/**
 * Report whether a manifest record names a file this installer writes and may
 * therefore remove.
 *
 * Most of what an install writes sits under ~/.claude, and `isManagedPath`
 * answers for all of it. `installMypyIniForClaudeHooks` writes `~/.mypy.ini` in
 * the home directory, because that is where mypy reads its configuration, and the
 * install records the path. Naming that one file keeps the permitted set an
 * enumeration: every other path in the home directory stays outside it, so a
 * record pointing anywhere else is still skipped with a warning.
 *
 * @param {string} candidatePath The absolute path a manifest record names.
 * @returns {boolean} True when the installer itself writes the path.
 */
function isRemovableManifestRecord(candidatePath) {
    return isAllowedInstallDestination(candidatePath, INSTALL_ROOT_RESOLUTION);
}

/**
 * Return the managed top-level directory an installed path sits under.
 *
 * The uninstall walk-up needs a stop root, and ~/.claude is the wrong one: a walk
 * that reaches it would try to remove the user's home configuration directory.
 * Naming the owning managed root keeps the walk inside the tree the installer
 * wrote, and a path under no managed root gets no walk at all.
 *
 * @param {string} installedFilePath The absolute path a manifest record names.
 * @returns {string|null} The absolute managed root, or null when the path sits under none.
 */
function owningManagedRoot(installedFilePath) {
    const resolvedPath = resolve(installedFilePath);
    for (const directoryName of MANAGED_TOP_LEVEL_DIRECTORY_NAMES) {
        const managedRoot = join(CLAUDE_HOME, directoryName);
        if (isInsideDirectory(resolvedPath, managedRoot)) return managedRoot;
    }
    for (const directoryName of [
        MANAGED_SKILLS_DIRECTORY_NAME,
        MANAGED_AGENTS_DIRECTORY_NAME,
        MANAGED_HOOKS_DIRECTORY_NAME,
        MANAGED_SCRIPTS_DIRECTORY_NAME,
    ]) {
        const agentsRoot = join(AGENTS_HOME, directoryName);
        if (isInsideDirectory(resolvedPath, agentsRoot)) return agentsRoot;
    }
    const codexRulesDirectory = INSTALL_ROOT_RESOLUTION.codexRulesInstallDirectory;
    if (isInsideDirectory(resolvedPath, codexRulesDirectory)) return codexRulesDirectory;
    const codexSkillsDirectory = INSTALL_ROOT_RESOLUTION.codexSkillsInstallDirectory;
    if (isInsideDirectory(resolvedPath, codexSkillsDirectory)) return codexSkillsDirectory;
    const antigravitySkillsDirectory = INSTALL_ROOT_RESOLUTION.antigravitySkillsInstallDirectory;
    if (isInsideDirectory(resolvedPath, antigravitySkillsDirectory)) return antigravitySkillsDirectory;
    const codexHooksDirectory = INSTALL_ROOT_RESOLUTION.codexHooksInstallDirectory;
    if (isInsideDirectory(resolvedPath, codexHooksDirectory)) return codexHooksDirectory;
    const cursorInstallDirectory = INSTALL_ROOT_RESOLUTION.cursorInstallDirectory;
    if (isInsideDirectory(resolvedPath, cursorInstallDirectory)) return cursorInstallDirectory;
    return null;
}

/**
 * Publish harness lookup paths as directory pointers to the agents home.
 *
 * Agents, hooks, and scripts live under `~/.agents` (or the per-root agents
 * home). Claude Code discovers them at the lookup paths under the managed Claude
 * root, so those paths are pointers. The skills lookup is a folder of links
 * instead; see ensureLinkedSkillFolder. A directory from an older install at a
 * lookup path is merged into the agents home before the pointer is written.
 *
 * A pointer that already aimed at its target is left out of the result, so a
 * rollback that removes this run's written paths keeps the pointer a prior
 * install published.
 *
 * @returns {string[]} The lookup paths this run created.
 */
function publishManagedLookupPointers() {
    const pointerPairs = [
        [
            INSTALL_ROOT_RESOLUTION.agentsLookupDirectory,
            INSTALL_ROOT_RESOLUTION.agentsInstallDirectory,
        ],
        [
            INSTALL_ROOT_RESOLUTION.hooksLookupDirectory,
            INSTALL_ROOT_RESOLUTION.hooksInstallDirectory,
        ],
        [
            INSTALL_ROOT_RESOLUTION.scriptsLookupDirectory,
            INSTALL_ROOT_RESOLUTION.scriptsInstallDirectory,
        ],
        [
            INSTALL_ROOT_RESOLUTION.codexHooksInstallDirectory,
            INSTALL_ROOT_RESOLUTION.hooksInstallDirectory,
        ],
    ];
    return pointerPairs
        .map(([pointerPath, targetPath]) => ensureDirectoryPointer(pointerPath, targetPath))
        .filter((pointerResult) => pointerResult.action === POINTER_ACTION_CREATED)
        .map((pointerResult) => pointerResult.pointerPath);
}

/**
 * Report whether a path the prior manifest recorded is still a plain file this
 * run may move.
 *
 * A path the user already deleted is skipped in silence. A directory or a symlink
 * standing where a file was recorded is skipped with a warning, so the mover
 * never renames a tree and never follows a link out of ~/.claude.
 *
 * @param {string} candidatePath The absolute path the prior manifest recorded.
 * @returns {boolean} True when the path is a plain file that may be moved.
 */
function isMovableStaleFile(candidatePath) {
    let entryStats;
    try {
        entryStats = lstatSync(candidatePath);
    } catch {
        return false;
    }
    if (entryStats.isFile()) return true;
    console.warn(
        `  Warning: leaving ${relative(CLAUDE_HOME, candidatePath)} in place — a directory or link stands where the prior install recorded a file`,
    );
    return false;
}

/**
 * Remove directories emptied by a move, walking from a directory up toward a
 * destination root and stopping at the first directory that still holds content.
 *
 * `rmdirSync` removes only an empty directory, so a directory holding a user file
 * survives. Stopping at the destination root keeps the managed root itself in
 * place for the next install.
 *
 * @param {string} startDirectory The absolute directory the moved file sat in.
 * @param {string} destinationRoot The absolute managed root to stop below.
 * @returns {void}
 */
function removeEmptiedParentDirectories(startDirectory, destinationRoot) {
    let currentDirectory = startDirectory;
    while (isInsideDirectory(currentDirectory, destinationRoot)) {
        try {
            rmdirSync(currentDirectory);
        } catch {
            return;
        }
        currentDirectory = dirname(currentDirectory);
    }
}

/**
 * Move files a prior install wrote under a managed root that the current install
 * no longer writes into the run's backup root.
 *
 * `copyTree` overwrites and adds but never removes, so a file dropped or renamed
 * between two installs survives inside an otherwise current directory. That
 * leaves a skill whose modules come from one revision and whose companions come
 * from another — for example scripts importing constants a stale constants module
 * never defines, which fails at import with nothing in the directory to explain
 * why. Diffing the prior manifest against the paths this run copied confines the
 * move to content the installer itself wrote, so a runtime artifact such as a
 * `__pycache__` entry, a user symlink, and any user-authored file all stay in
 * place.
 *
 * A run whose prunes read the prior record all the way through replaces the
 * manifest's file list wholesale, so the next diff reads as "the package stopped
 * shipping this". Every other run unions what it wrote onto the prior record,
 * which keeps every entry a later pruning install needs. An entry that leaves the
 * record — a path the run rewrote under a fresh spelling, or a record already lost
 * to an older install — sits outside every later diff, so it stays inside the tree
 * once the package stops shipping it.
 *
 * A move that fails is reported through `failedPaths` so the caller records those
 * paths in the fresh manifest. Keeping a failed path on the record holds it inside
 * the next run's diff, which retries the move once the antivirus scanner or open
 * editor that held the file lets go. Leaving it off the record would place the
 * file outside every later diff and strand it inside a live skill.
 *
 * @param {string[]|null} priorInstalledFiles Files the prior manifest recorded, or null when unknown.
 * @param {string[]} currentInstalledFiles Every file this run copied under the root.
 * @param {string} destinationRoot The managed root the diff is confined to.
 * @param {string} backupRoot The run's timestamped backup directory.
 * @param {{isCaseInsensitive?: boolean, managedHomeDirectory?: string}} options `isCaseInsensitive`
 *   sets whether path keys fold letter case, defaulting to this host's filesystem;
 *   `managedHomeDirectory` sets the home the containment guard tests against,
 *   defaulting to ~/.claude.
 * @returns {{prunedCount: number, failedPaths: string[]}} How many files moved, and the paths whose move failed.
 */
export function pruneStaleInstalledFiles(
    priorInstalledFiles, currentInstalledFiles, destinationRoot, backupRoot, options = {},
) {
    if (priorInstalledFiles === null) return { prunedCount: 0, failedPaths: [] };
    const { managedHomeDirectory = CLAUDE_HOME } = options;
    const currentFileKeys = new Set(
        currentInstalledFiles.map(currentFile => comparisonKeyForPath(currentFile, options)),
    );
    const resolvedRoot = resolve(destinationRoot);
    const resolvedRootTarget = realPathOrNull(resolvedRoot);
    let prunedCount = 0;
    const failedPaths = [];
    for (const priorFile of priorInstalledFiles) {
        const stalePath = resolve(priorFile);
        if (!isInsideDirectory(stalePath, resolvedRoot)) continue;
        if (currentFileKeys.has(comparisonKeyForPath(stalePath, options))) continue;
        if (isRetainedUnmanagedPath(stalePath, managedHomeDirectory)) continue;
        if (!isMovableStaleFile(stalePath)) continue;
        const staleTarget = realPathOrNull(stalePath);
        if (!staleTarget || !resolvedRootTarget) {
            failedPaths.push(stalePath);
            continue;
        }
        if (!isInsideDirectory(staleTarget, resolvedRootTarget)) {
            console.warn(
                `  Warning: leaving ${relative(managedHomeDirectory, stalePath)} in place — a link on its path leads outside ${resolvedRoot}`,
            );
            continue;
        }
        const backupRelativePath = relative(resolvedRoot, stalePath);
        const didMove = moveIntoRunBackup(
            stalePath, backupRoot, backupRelativePath, STALE_FILE_REASON_LABEL, managedHomeDirectory,
        );
        if (!didMove) {
            failedPaths.push(stalePath);
            continue;
        }
        prunedCount++;
        removeEmptiedParentDirectories(dirname(stalePath), resolvedRoot);
    }
    return { prunedCount, failedPaths };
}

/**
 * Return the existing directory entry a shipped file name would overwrite
 * through a spelling that differs only in letter case.
 *
 * `copyFileSync` writes its bytes through whatever entry the filesystem resolves
 * the destination to, so on a case-insensitive volume a package shipping
 * `README.md` over an installed `Readme.md` fills the installed entry and leaves
 * the earlier spelling standing. Naming that entry lets the copy rename it to the
 * shipped spelling first. On a case-sensitive volume the two names are two files,
 * so the answer is always null.
 *
 * The `isCaseInsensitive` option carries the platform decision as a value, so a
 * test names the branch it drives and both branches stay covered on a host of
 * either kind.
 *
 * @param {string} shippedFileName The file name the package ships.
 * @param {string[]} existingEntryNames The names already in the destination directory.
 * @param {{isCaseInsensitive?: boolean}} options Whether name comparison folds letter case; defaults to this host's filesystem.
 * @returns {string|null} The existing entry name to rename, or null when none applies.
 */
export function caseOnlyRenameSourceName(shippedFileName, existingEntryNames, options = {}) {
    const { isCaseInsensitive = isCaseInsensitiveFilesystem() } = options;
    if (!isCaseInsensitive) return null;
    if (existingEntryNames.includes(shippedFileName)) return null;
    const foldedShippedName = shippedFileName.toLowerCase();
    const caseOnlyMatchName = existingEntryNames.find(
        existingName => existingName.toLowerCase() === foldedShippedName,
    );
    return caseOnlyMatchName === undefined ? null : caseOnlyMatchName;
}

/**
 * List a directory's entry names, reading each directory once and serving every
 * later request for it from the cache.
 *
 * A copy run asks about the destination directory of every file it writes, and a
 * directory holds many of them, so one listing per directory keeps the case check
 * off the per-file syscall path.
 *
 * @param {string} directoryPath The absolute directory to list.
 * @param {Map<string, string[]>} entryNamesByDirectory The run's listing cache.
 * @returns {string[]} The directory's entry names, empty when it cannot be read.
 */
function cachedDirectoryEntryNames(directoryPath, entryNamesByDirectory) {
    const cachedEntryNames = entryNamesByDirectory.get(directoryPath);
    if (cachedEntryNames !== undefined) return cachedEntryNames;
    let allEntryNames;
    try {
        allEntryNames = readdirSync(directoryPath);
    } catch {
        allEntryNames = [];
    }
    entryNamesByDirectory.set(directoryPath, allEntryNames);
    return allEntryNames;
}

/**
 * Give the destination entry the shipped file's letter case before the bytes
 * land.
 *
 * `renameSync` inside one directory is atomic, so a run interrupted between the
 * rename and the copy leaves the file present under the shipped name holding the
 * earlier content, which the next install overwrites. A rename that fails logs a
 * warning and the copy carries on, so the content is always current even when the
 * name stays as it was.
 *
 * @param {string} destinationFilePath The absolute path the package ships to.
 * @param {Map<string, string[]>} entryNamesByDirectory The run's listing cache.
 * @param {{isCaseInsensitive?: boolean}} options Whether name comparison folds letter case.
 * @returns {void}
 */
function renameCaseOnlyMatchToShippedName(destinationFilePath, entryNamesByDirectory, options) {
    const destinationDirectory = dirname(destinationFilePath);
    const shippedFileName = basename(destinationFilePath);
    const existingEntryNames = cachedDirectoryEntryNames(destinationDirectory, entryNamesByDirectory);
    const caseOnlyMatchName = caseOnlyRenameSourceName(shippedFileName, existingEntryNames, options);
    if (caseOnlyMatchName === null) return;
    try {
        renameSync(join(destinationDirectory, caseOnlyMatchName), destinationFilePath);
    } catch (renameError) {
        console.warn(`  Warning: leaving ${caseOnlyMatchName} under its installed name — the rename to ${shippedFileName} failed (${renameError.message})`);
        return;
    }
    existingEntryNames[existingEntryNames.indexOf(caseOnlyMatchName)] = shippedFileName;
}

/**
 * Copy a file unless the destination already holds the same bytes and mode.
 *
 * An untouched file keeps its time stamp, so Python keeps the compiled copy
 * of each installed module.
 *
 * @param {string} sourceFile The file to copy.
 * @param {string} destFile Where it goes.
 * @returns {void}
 */
function copyFileWhenDifferent(sourceFile, destFile) {
    const sourceStats = statSync(sourceFile);
    const destStats = statSync(destFile, { throwIfNoEntry: false });
    const isSame = destStats?.size === sourceStats.size
        && destStats.mode === sourceStats.mode
        && readFileSync(sourceFile).equals(readFileSync(destFile));
    if (!isSame) copyFileSync(sourceFile, destFile);
}

export function copyTree(sourceBase, destBase, options = {}) {
    const excludedFileNames = new Set(options.excludeFileNames ?? []);
    const preservedFileNames = new Set(options.preserveExistingFileNames ?? []);
    const files = collectFiles(sourceBase).filter(
        sourceFile => !excludedFileNames.has(basename(sourceFile)),
    );
    const stats = { created: 0, updated: 0, paths: [] };
    const entryNamesByDirectory = new Map();
    for (const sourceFile of files) {
        const relativePath = relative(sourceBase, sourceFile);
        const destFile = join(destBase, relativePath);
        mkdirSync(dirname(destFile), { recursive: true });
        if (preservedFileNames.has(basename(sourceFile)) && existsSync(destFile)) {
            stats.paths.push(destFile);
            continue;
        }
        const existed = existsSync(destFile);
        renameCaseOnlyMatchToShippedName(destFile, entryNamesByDirectory, options);
        copyFileWhenDifferent(sourceFile, destFile);
        stats.paths.push(destFile);
        if (existed) {
            stats.updated++;
            console.log(`  \u21bb ${join(relative(CLAUDE_HOME, destBase), relativePath)} (updated)`);
        } else {
            stats.created++;
            console.log(`  \u2713 ${join(relative(CLAUDE_HOME, destBase), relativePath)} (new)`);
        }
    }
    return stats;
}

/**
 * If destPath exists and differs from incomingPath, copy the existing file to
 * ~/.claude/backups/<backupName>.<timestamp>.bak before the installer overwrites it.
 *
 * @param {string} destPath The managed file the installer writes.
 * @param {string} incomingPath The package file that replaces it.
 * @param {string} backupName The managed file name used in the backup path.
 * @returns {string|null} The backup path when existing content differs.
 */
function backupHubBeforeOverwrite(destPath, incomingText, backupName) {
    if (!existsSync(destPath)) return null;
    if (readFileSync(destPath, 'utf8') === incomingText) return null;
    const backupsDir = join(CLAUDE_HOME, 'backups');
    mkdirSync(backupsDir, { recursive: true });
    const stamp = new Date().toISOString().replace(/[:.]/g, '-');
    const backupPath = join(backupsDir, `${backupName}.${stamp}.bak`);
    copyFileSync(destPath, backupPath);
    return backupPath;
}

export const FOLDED_HOOK_RELATIVE_PATHS = new Set([
    'blocking/write_existing_file_blocker.py',
    'blocking/sensitive_file_protector.py',
    'validation/hook_format_validator.py',
    'blocking/code_rules_enforcer.py',
    'blocking/tdd_enforcer.py',
    'blocking/windows_rmtree_blocker.py',
    'blocking/state_description_blocker.py',
    'blocking/subprocess_budget_completeness.py',
    'blocking/hook_prose_detector_consistency.py',
    'blocking/workflow_substitution_slot_blocker.py',
    'blocking/claude_md_orphan_file_blocker.py',
    'blocking/env_var_table_code_drift_blocker.py',
    'blocking/pytest_testpaths_orphan_blocker.py',
    'blocking/open_questions_in_plans_blocker.py',
    'blocking/md_to_html_blocker.py',
    'blocking/gh_body_arg_blocker.py',
    'blocking/volatile_path_in_post_blocker.py',
    'blocking/conventional_pr_title_gate.py',
    'blocking/gh_pr_author_enforcer.py',
    'blocking/pr_description_writer_gate.py',
    'session/untracked_repo_detector.py',
    'session/npx_pele_guidance.py',
]);

/**
 * After-write hook script paths the installer manages even though hooks.json
 * carries no standalone entry for them. auto_formatter runs hosted inside the
 * PostToolUse dispatcher; mypy_validator, doc_gist_auto_publish and
 * md_to_html_companion are retired hooks with no script on disk. Each path stays
 * in this set so a reinstall from an older settings shape prunes its standalone
 * entry — a hosted hook would otherwise double-run alongside the dispatcher, and
 * a retired hook's entry would point at a missing script.
 */
export const POST_FOLDED_HOOK_RELATIVE_PATHS = new Set([
    'validation/mypy_validator.py',
    'workflow/auto_formatter.py',
    'workflow/doc_gist_auto_publish.py',
    'workflow/md_to_html_companion.py',
    'blocking/gh_pr_author_restore.py',
]);

export const RETIRED_HOOK_REGISTRATION_RELATIVE_PATHS = new Set([
    'observability/test_failure_recorder.py',
    'advisory/msys_path_conversion_advisor.py',
    'session/untracked_repo_detector.py',
    'session/gh_pr_author_session_cleanup.py',
    'session/style_reminder_prompt.py',
    'session/task_tool_prompt.py',
    'observability/pr_description_writer_spawn_tracker.py',
    'blocking/plain_language_blocker.py',
    'lifecycle/config_change_guard.py',
    'blocking/docstring_rule_gate_count_blocker.py',
    'blocking/write_existing_file_blocker.py',
    'blocking/sensitive_file_protector.py',
    'blocking/pii_prevention_blocker.py',
    'blocking/duplicate_rmtree_helper_blocker.py',
    'blocking/claude_md_orphan_file_blocker.py',
    'blocking/package_inventory_stale_blocker.py',
    'blocking/env_var_table_code_drift_blocker.py',
    'blocking/pytest_testpaths_orphan_blocker.py',
    'blocking/destructive_command_blocker.py',
    'blocking/shell_substitution_blocker.py',
    'blocking/piped_pytest_blocker.py',
    'blocking/cursor_cli_python_misfire_blocker.py',
    'blocking/unscoped_search_blocker.py',
    'blocking/nas_ssh_binary_enforcer.py',
    'blocking/block_main_commit.py',
    'blocking/session_edit_stage_gate.py',
    'blocking/stop_dispatcher.py',
    'blocking/bot_mention_comment_blocker.py',
    'blocking/fable_spawn_gate.py',
    'blocking/luna_fast_mode_gate.py',
    'blocking/orchestrator_refresh_reschedule_gate.py',
    'blocking/ask_user_question_shape_blocker.py',
    'blocking/send_user_file_open_locally_blocker.py',
    'blocking/question_to_user_enforcer.py',
    'blocking/session_handoff_blocker.py',
    'blocking/artifact_look_gate.py',
    'blocking/session_title_format_gate.py',
    'blocking/session_title_stop_gate.py',
    'blocking/session_title_turn_gate.py',
    'session/issue_tracker_session_starter.py',
    'session/deepen_first_prompt.py',
    'workflow/investigation_tracker_reset.py',
    'observability/instructions_loaded_logger.py',
    'observability/session_file_edit_tracker.py',
    'session/session_edit_tracker_cleanup.py',
]);

export const MOVED_HOOK_RELATIVE_PATHS = new Set([
    'blocking/subagent_model_routing.mjs',
]);

export function managedHookScriptRelativePaths(hooksConfig) {
    const relativePaths = new Set([
        ...FOLDED_HOOK_RELATIVE_PATHS,
        ...POST_FOLDED_HOOK_RELATIVE_PATHS,
        ...RETIRED_HOOK_REGISTRATION_RELATIVE_PATHS,
        ...MOVED_HOOK_RELATIVE_PATHS,
    ]);
    const scriptReferencePattern = /\$\{CLAUDE_PLUGIN_ROOT\}\/hooks\/(\S+?\.(?:py|mjs))/g;
    for (const matcherGroups of Object.values(hooksConfig.hooks)) {
        for (const sourceGroup of matcherGroups) {
            for (const hook of sourceGroup.hooks) {
                if (typeof hook.command !== 'string') continue;
                for (const scriptMatch of hook.command.matchAll(scriptReferencePattern)) {
                    relativePaths.add(scriptMatch[1]);
                }
            }
        }
    }
    return relativePaths;
}

/**
 * Builds the union of managed hook script paths across the given package source
 * roots by parsing each root's hooks/hooks.json. The installer copies hook
 * scripts into ~/.claude/hooks/ but never copies hooks.json itself, so the
 * uninstall and update-refresh purge must read the managed-hook set from the
 * package source the same way the merge does, never from ~/.claude/hooks/.
 * Roots without a hooks.json contribute nothing.
 *
 * @param {string[]} sourceRoots Package roots that hold a hooks/hooks.json.
 * @returns {Set<string>} Forward-slash relative script paths under hooks/.
 */
export function managedHookScriptRelativePathsFromSourceRoots(sourceRoots) {
    const relativePaths = new Set();
    for (const sourceRoot of sourceRoots) {
        const hooksJsonPath = join(sourceRoot, MANAGED_HOOKS_DIRECTORY_NAME, 'hooks.json');
        if (!existsSync(hooksJsonPath)) continue;
        const hooksConfig = JSON.parse(readFileSync(hooksJsonPath, 'utf8'));
        for (const relativePath of managedHookScriptRelativePaths(hooksConfig)) {
            relativePaths.add(relativePath);
        }
    }
    return relativePaths;
}

/**
 * Resolves every package source root the installer can copy hooks from: this
 * package plus each resolvable dependency package that ships hooks. The purge
 * reads hooks.json from these roots so it prunes managed entries no matter which
 * package contributed them.
 *
 * @returns {string[]} Distinct package roots, this package first.
 */
function managedPackageSourceRoots() {
    const dependencyRoots = Object.values(INSTALL_GROUPS)
        .filter(group => group.packageRoot)
        .map(group => group.packageRoot);
    return [...new Set([PACKAGE_ROOT, ...dependencyRoots])];
}

/**
 * Report whether a hook entry is a model-evaluated hook this installer wrote.
 *
 * A prompt or agent hook names no script, so the installer marks its own with a
 * status message that starts with the managed prefix.
 *
 * @param {unknown} hook One hook entry from settings.json.
 * @returns {boolean} True when the entry carries no command and the managed status prefix.
 */
export function isManagedPromptHook(hook) {
    return typeof hook?.command !== 'string'
        && typeof hook?.statusMessage === 'string'
        && hook.statusMessage.startsWith(MANAGED_PROMPT_HOOK_STATUS_PREFIX);
}

/**
 * Reports whether a settings.json hook command points at one of this installer's
 * managed scripts, no matter how the home directory was written ($HOME, ~,
 * ${HOME}, or an absolute path) or which path separator was used. Matching on
 * the `/.claude/hooks/<relative>` tail lets a reinstall prune stale entries from
 * earlier installs that used a different interpreter prefix, while leaving
 * user-authored hooks outside the managed set untouched.
 *
 * A command that is not a string belongs to an entry this installer never wrote,
 * so it counts as unmanaged and its entry stays.
 *
 * @param {unknown} commandString The hook command from settings.json.
 * @param {Set<string>} managedHookRelativePaths Managed script paths under hooks/.
 * @returns {boolean} True when the command references a managed script.
 */
export function commandReferencesManagedHook(
    commandString, managedHookRelativePaths, sharedSettingsRealPath = null,
) {
    if (typeof commandString !== 'string') return false;
    const normalizedCommand = commandString.replace(/\\/g, '/');
    if (commandIsInlineManagedValidatorRunner(normalizedCommand)) {
        return true;
    }
    for (const relativePath of managedHookRelativePaths) {
        if (commandTailEndsAtManagedHook(normalizedCommand, relativePath)) {
            return true;
        }
        if (
            sharedSettingsRealPath
            && commandRunsHookOfRootSharingSettings(normalizedCommand, relativePath, sharedSettingsRealPath)
        ) {
            return true;
        }
    }
    return false;
}

/**
 * Report whether a command runs `<root>/hooks/<relative>` for a root whose
 * settings.json resolves to the given settings file.
 *
 * Two install roots can share one settings.json through a symlink. Each install
 * writes its own hooks directory into that one file, so the merge treats the
 * hooks of every root that shares the file as managed and keeps one entry per
 * script.
 *
 * @param {string} normalizedCommand Forward-slash-normalized hook command.
 * @param {string} relativePath The managed script path under hooks/.
 * @param {string} sharedSettingsRealPath The resolved path of the settings file being merged.
 * @returns {boolean} True when the command runs that script under a sharing root.
 */
function commandRunsHookOfRootSharingSettings(normalizedCommand, relativePath, sharedSettingsRealPath) {
    const sharedSettingsKey = comparisonKeyForPath(sharedSettingsRealPath);
    const hookPathTail = `/${MANAGED_HOOKS_DIRECTORY_NAME}/${relativePath}`;
    return pathPrefixesBeforeTail(normalizedCommand, hookPathTail).some(rootPath => {
        const rootSettingsRealPath = rootPath
            ? realPathOrNull(join(rootPath, SETTINGS_FILE_NAME))
            : null;
        return Boolean(rootSettingsRealPath)
            && comparisonKeyForPath(rootSettingsRealPath) === sharedSettingsKey;
    });
}

/**
 * List the path text in front of each spot where a command argument ends with
 * the given tail.
 *
 * A tail counts only where it ends at an argument boundary. A quoted argument is
 * decoded through quotedRootPathBeforeTail; an unquoted one runs back to the
 * previous argument boundary.
 *
 * @param {string} normalizedCommand Forward-slash-normalized hook command.
 * @param {string} pathTail The path tail to look for, starting with a slash.
 * @returns {string[]} The prefix in front of each boundary-ended tail.
 */
function pathPrefixesBeforeTail(normalizedCommand, pathTail) {
    const commandArgumentBoundary = /[\s'";]/;
    const allPrefixes = [];
    let tailStart = normalizedCommand.indexOf(pathTail);
    while (tailStart !== -1) {
        const characterAfterPath = normalizedCommand[tailStart + pathTail.length];
        if (characterAfterPath === '"' || characterAfterPath === "'") {
            allPrefixes.push(
                quotedRootPathBeforeTail(normalizedCommand.slice(0, tailStart), characterAfterPath),
            );
        } else if (characterAfterPath === undefined || commandArgumentBoundary.test(characterAfterPath)) {
            let prefixStart = tailStart;
            while (prefixStart > 0 && !commandArgumentBoundary.test(normalizedCommand[prefixStart - 1])) {
                prefixStart--;
            }
            allPrefixes.push(normalizedCommand.slice(prefixStart, tailStart));
        }
        tailStart = normalizedCommand.indexOf(pathTail, tailStart + 1);
    }
    return allPrefixes;
}

/**
 * How each quote style of a hook path argument joins the segments around an
 * escaped character, keyed by the quote, in the forward-slash command form.
 */
const QUOTED_ARGUMENT_ESCAPES = {
    '"': { segmentJoin: '"^%"', joinedCharacter: '%' },
    "'": { segmentJoin: "'/''", joinedCharacter: "'" },
};

/**
 * Decode the root part of a quoted argument that `commandArgumentFromPath`
 * wrote, read from the command text that ends where the hook path tail starts.
 *
 * The win32 form splits a path at each `%` into `"a"^%"b"`. The POSIX form
 * escapes each `'` as `'\''`, which reads `'/''` once backslashes become
 * forward slashes.
 *
 * @param {string} commandBeforeTail Normalized command text up to the hook path tail.
 * @param {string} closingQuote The quote that closes the argument after the tail.
 * @returns {string} The root path with each escaped character restored.
 */
function quotedRootPathBeforeTail(commandBeforeTail, closingQuote) {
    const { segmentJoin, joinedCharacter } = QUOTED_ARGUMENT_ESCAPES[closingQuote];
    const segments = [];
    let segmentEnd = commandBeforeTail.length;
    let openingQuote = commandBeforeTail.lastIndexOf(closingQuote, segmentEnd - 1);
    while (commandBeforeTail.slice(openingQuote - segmentJoin.length + 1, openingQuote + 1) === segmentJoin) {
        segments.unshift(commandBeforeTail.slice(openingQuote + 1, segmentEnd));
        segmentEnd = openingQuote - segmentJoin.length + 1;
        openingQuote = commandBeforeTail.lastIndexOf(closingQuote, segmentEnd - 1);
    }
    segments.unshift(commandBeforeTail.slice(openingQuote + 1, segmentEnd));
    return segments.join(joinedCharacter);
}

function commandTailEndsAtManagedHook(normalizedCommand, relativePath) {
    if (commandHoldsPathAtBoundary(normalizedCommand, `/.claude/hooks/${relativePath}`)) {
        return true;
    }
    const hookPathTail = `/${MANAGED_HOOKS_DIRECTORY_NAME}/${relativePath}`;
    const commandRoots = pathPrefixesBeforeTail(normalizedCommand, hookPathTail);
    return MANAGED_HOOK_ROOT_PATHS.some(eachHooksRoot => (
        commandHoldsPathAtBoundary(
            normalizedCommand,
            `${eachHooksRoot.replace(/\\/g, '/')}/${relativePath}`,
        ) || commandRoots.includes(dirname(eachHooksRoot).replace(/\\/g, '/'))
    ));
}

/**
 * Report whether a command holds one path spelling that ends at a path boundary:
 * end of string, or an argument separator (whitespace, quote, or semicolon).
 *
 * @param {string} normalizedCommand Forward-slash-normalized hook command.
 * @param {string} pathText The path spelling to look for.
 * @returns {boolean} True when the command holds that path at a boundary.
 */
function commandHoldsPathAtBoundary(normalizedCommand, pathText) {
    const commandArgumentBoundary = /[\s'";]/;
    let searchStart = normalizedCommand.indexOf(pathText);
    while (searchStart !== -1) {
        const characterAfterPath = normalizedCommand[searchStart + pathText.length];
        if (characterAfterPath === undefined || commandArgumentBoundary.test(characterAfterPath)) {
            return true;
        }
        searchStart = normalizedCommand.indexOf(pathText, searchStart + 1);
    }
    return false;
}

/**
 * Reports whether a settings.json hook command is the inline validators-runner
 * the installer writes in place of a standalone script. That hook inserts the
 * managed hooks directory onto sys.path and imports run_all_validators, so it
 * carries no `<script>.py` tail for managedHookScriptRelativePaths to record.
 * Matching its shape lets a reinstall prune the prior copy before appending the
 * freshly rewritten one, keeping the merge idempotent.
 *
 * @param {string} normalizedCommand Forward-slash-normalized hook command.
 * @returns {boolean} True when the command is the inline validators runner.
 */
export function commandIsInlineManagedValidatorRunner(normalizedCommand) {
    if (!normalizedCommand.includes('sys.path.insert(')) return false;
    if (!normalizedCommand.includes('from validators.run_all_validators import main')) return false;
    const hasLiteralHooksPath = normalizedCommand.includes('/.claude/hooks');
    const hasShippedBase64Path = normalizedCommand.includes('__claude_dev_env_managed_hooks__');
    if (!hasLiteralHooksPath && !hasShippedBase64Path) return false;
    const inlineValidatorRunnerMarker = /sys\.path\.insert\([\s\S]*from validators\.run_all_validators import main/;
    return inlineValidatorRunnerMarker.test(normalizedCommand);
}

/**
 * Strips every managed hook (standalone script or inline validators runner) from
 * all existing matcher groups of one event in a settings object, dropping any
 * group left empty. Run before the per-group merge so a managed hook that an
 * upgrade moves to a different matcher group is pruned from its old group rather
 * than left to double-run. User-authored hooks outside the managed set stay, and
 * an event whose value is not an array of groups is left as the settings file
 * holds it.
 *
 * @param {object} settings The parsed settings.json object (mutated in place).
 * @param {string} eventType The lifecycle event whose groups are pruned.
 * @param {Set<string>} managedHookRelativePaths Managed script paths under hooks/.
 * @param {string|null} sharedSettingsRealPath Resolved path of the settings file, or null.
 * @returns {void}
 */
function pruneManagedHooksFromEvent(settings, eventType, managedHookRelativePaths, sharedSettingsRealPath) {
    const existingGroups = settings.hooks[eventType];
    if (!Array.isArray(existingGroups)) return;
    settings.hooks[eventType] = retainedMatcherGroups(
        existingGroups,
        hook => isManagedPromptHook(hook) || commandReferencesManagedHook(
            hook?.command, managedHookRelativePaths, sharedSettingsRealPath,
        ),
    ).keptGroups;
}

/**
 * Give one event type a list of hook groups to merge into, warning when a value
 * of another shape leaves settings.json.
 *
 * The settings schema holds a list of matcher groups at each event type, so a
 * value of another shape has no place for the groups the package ships for that
 * event, and the merge writes the list in its place. The warning names the event
 * type so the user can recover the value from their own history.
 *
 * @param {object} settings The parsed settings.json object (mutated in place).
 * @param {string} eventType The lifecycle event the package ships groups for.
 * @returns {void}
 */
function startEventFromHookGroupList(settings, eventType) {
    const existingEventValue = settings.hooks[eventType];
    if (Array.isArray(existingEventValue)) return;
    if (existingEventValue !== undefined) {
        console.warn(
            `  Warning: replacing the ${eventType} value in settings.json — it held a value that`
            + ' was not a list of hook groups. Recover it from your own history.'
        );
    }
    settings.hooks[eventType] = [];
}

/**
 * Merges the installer's managed hook groups into a settings object in memory,
 * pruning every prior managed hook (standalone script or inline validators
 * runner) from each event's existing matcher groups before appending the freshly
 * rewritten copies so repeated merges stay idempotent and a managed hook moved to
 * a new matcher group does not double-run. User-authored hooks are preserved as
 * entries, but residual $HOME / ${HOME} / ~/ tokens in every hook and statusLine
 * command are expanded to absolute home paths so hosts that require referenced
 * env vars at load time (a third-party host on Windows) can execute them.
 *
 * The merge reads a settings file another tool or a person may have written, so
 * it recognizes the shapes it writes and steps around the rest: a `hooks` value
 * that is not an object starts from an empty map, and a group carrying no hooks
 * array contributes no user entries. At an event type the package ships groups
 * for, a value that is not a list of hook groups is replaced by that list, with
 * a warning naming the event type.
 *
 * @param {object} settings The parsed settings.json object (mutated in place).
 * @param {{hooks: object}} hooksConfig Parsed hooks.json.
 * @param {string} pluginRootDir Directory ${CLAUDE_PLUGIN_ROOT} resolves to
 *   (the installer's managed root, `~/.claude` or a profile root).
 * @param {string} pythonCommand Interpreter command that replaces python3.
 * @param {string|null} [sharedSettingsRealPath] Resolved path of the settings
 *   file being merged. Hooks of every root whose settings.json resolves to it
 *   count as managed, so roots sharing one file keep one entry per script.
 * @param {string} [homeDirectory] The home directory `~/`, `$HOME`, and
 *   `${HOME}` expand to. It is the user's home whatever root installs, so a
 *   profile root under `~/.claude-profiles` expands `~/` the same way the
 *   profile settings merge does.
 * @returns {number} Count of matcher groups merged.
 */
export function mergeHooksIntoSettings(
    settings, hooksConfig, pluginRootDir, pythonCommand, sharedSettingsRealPath = null, homeDirectory = homedir(),
    nativeHookBinary = null,
) {
    const managedHookRelativePaths = managedHookScriptRelativePaths(hooksConfig);
    const pluginRootForward = pluginRootDir.replace(/\\/g, '/');
    const encodedPluginHooksPath = Buffer.from(`${pluginRootForward}/hooks`, 'utf8').toString('base64');
    if (!settings.hooks || typeof settings.hooks !== 'object') settings.hooks = {};
    let groupCount = 0;
    for (const [eventType, matcherGroups] of Object.entries(hooksConfig.hooks)) {
        startEventFromHookGroupList(settings, eventType);
        pruneManagedHooksFromEvent(settings, eventType, managedHookRelativePaths, sharedSettingsRealPath);
        for (const sourceGroup of matcherGroups) {
            const rewrittenHooks = sourceGroup.hooks.map(hook => {
                if (typeof hook.command !== 'string') return hook;
                let command = hook.command;
                command = command.replace(
                    /r(['"])\$\{CLAUDE_PLUGIN_ROOT\}\/hooks\1/g,
                    () => (
                        `(__import__('base64').b64decode('${encodedPluginHooksPath}').decode(), `
                        + "'__claude_dev_env_managed_hooks__')[0]"
                    ),
                );
                command = quoteStandalonePluginRootHookPath(command, pluginRootForward);
                command = command.replace(
                    /\$\{CLAUDE_PLUGIN_ROOT\}/g,
                    () => pluginRootForward,
                );
                command = command.replace(/^python3?(?=\s)/, () => pythonCommand);
                command = managedHookCommand({
                    binary: nativeHookBinary,
                    eventType,
                    sourceCommand: hook.command,
                    pythonCommand: command,
                    quotePath: commandArgumentFromPath,
                });
                return { ...hook, command };
            });
            const existingIndex = settings.hooks[eventType].findIndex(
                group => group?.matcher === sourceGroup.matcher
            );
            if (existingIndex >= 0) {
                const existing = settings.hooks[eventType][existingIndex];
                const userHooks = (groupHookEntries(existing) || []).filter(
                    hook => !isManagedPromptHook(hook) && !commandReferencesManagedHook(
                        hook?.command, managedHookRelativePaths, sharedSettingsRealPath,
                    )
                );
                settings.hooks[eventType][existingIndex] = {
                    ...existing,
                    hooks: [...userHooks, ...rewrittenHooks],
                };
            } else {
                settings.hooks[eventType].push({ matcher: sourceGroup.matcher, hooks: rewrittenHooks });
            }
            groupCount++;
        }
    }
    expandHomeDirectoryTokensInSettings(settings, homeDirectory);
    return groupCount;
}

/**
 * Removes every managed hook (standalone script or inline validators runner)
 * from a settings object in memory, matching each command through
 * commandReferencesManagedHook so entries written with any home-path style
 * ($HOME, ~, ${HOME}, or absolute) and any path separator are pruned. Matcher
 * groups left empty are dropped, and an empty hooks map is removed entirely.
 * User-authored hooks outside the managed set are preserved untouched, and an
 * event whose value is not an array of groups is left as the settings file holds
 * it.
 *
 * @param {object} settings The parsed settings.json object (mutated in place).
 * @param {Set<string>} managedHookRelativePaths Managed script paths under hooks/.
 * @returns {void}
 */
export function pruneManagedHooksFromSettings(settings, managedHookRelativePaths) {
    if (!settings.hooks || typeof settings.hooks !== 'object') return;
    for (const [eventType, matcherGroups] of Object.entries(settings.hooks)) {
        if (!Array.isArray(matcherGroups)) continue;
        const { keptGroups } = retainedMatcherGroups(
            matcherGroups,
            hook => isManagedPromptHook(hook)
                || commandReferencesManagedHook(hook?.command, managedHookRelativePaths)
                || isDaemonHookCommand(hook?.command, ['claude', 'codex']),
        );
        settings.hooks[eventType] = keptGroups;
        if (keptGroups.length === 0) delete settings.hooks[eventType];
    }
    if (Object.keys(settings.hooks).length === 0) delete settings.hooks;
}

/**
 * Build the hook script paths a prior install wrote under ~/.claude/hooks that
 * this run leaves unwritten, each relative to that hooks root.
 *
 * The set comes from the manifest diff alone, so it names this installer's own
 * retired scripts and nothing else: a script the run still writes stays out of it,
 * and a path no install of ours ever recorded never enters it. That is what keeps
 * a user-authored hook out of reach of the settings prune.
 *
 * @param {string[]|null} priorInstalledFiles Files the prior manifest recorded, or null when unknown.
 * @param {string[]} currentInstalledFiles Every file this run copied.
 * @param {string} hooksRoot The absolute installed hooks directory.
 * @returns {Set<string>} Forward-slash relative script paths under the hooks root.
 */
export function retiredManagedHookRelativePaths(
    priorInstalledFiles, currentInstalledFiles, hooksRoot,
) {
    const retiredRelativePaths = new Set();
    if (priorInstalledFiles === null) return retiredRelativePaths;
    const currentFileKeys = new Set(
        currentInstalledFiles.map(currentFile => comparisonKeyForPath(currentFile)),
    );
    const resolvedHooksRoot = resolve(hooksRoot);
    for (const priorFile of priorInstalledFiles) {
        const priorPath = resolve(priorFile);
        if (!isInsideDirectory(priorPath, resolvedHooksRoot)) continue;
        if (currentFileKeys.has(comparisonKeyForPath(priorPath))) continue;
        retiredRelativePaths.add(relative(resolvedHooksRoot, priorPath).replace(/\\/g, '/'));
    }
    return retiredRelativePaths;
}

/**
 * Name each hook script some release of the package registered that no package
 * source root ships now, each relative to the hooks root.
 *
 * The manifest diff misses a script a prior install recorded under another
 * managed root, and it forgets the script once a run under the new root writes
 * a fresh manifest. EVER_REGISTERED_HOOK_RELATIVE_PATHS keeps every name the
 * package has registered, so a retired name stays reachable after both. A hook
 * the user wrote is in no release, so its name never enters this set.
 *
 * @param {string[]} allSourceHooksDirectories The hooks directory of each package source root.
 * @returns {Set<string>} Forward-slash relative script paths under the hooks root.
 */
export function unshippedEverRegisteredHookRelativePaths(allSourceHooksDirectories) {
    return new Set([...EVER_REGISTERED_HOOK_RELATIVE_PATHS].filter(
        relativePath => !allSourceHooksDirectories.some(
            sourceHooksDirectory => existsSync(join(sourceHooksDirectory, ...relativePath.split('/'))),
        ),
    ));
}

const MANAGED_HOOK_ROOT_PATHS = [
    join(CLAUDE_HOME, MANAGED_HOOKS_DIRECTORY_NAME),
    join(AGENTS_HOME, MANAGED_HOOKS_DIRECTORY_NAME),
    INSTALL_ROOT_RESOLUTION.codexHooksInstallDirectory,
];

const CODEX_HOOKS_CONFIGURATION_FILE_NAME = 'hooks.json';

const CODEX_HOOKS_CONFIGURATION_PATH = join(
    dirname(INSTALL_ROOT_RESOLUTION.codexHooksInstallDirectory),
    CODEX_HOOKS_CONFIGURATION_FILE_NAME,
);

/**
 * Resolve a path through every link on it, or return null when it is missing.
 *
 * @param {string} filesystemPath The absolute path to resolve.
 * @returns {string|null} The real path, or null when nothing stands there.
 */
function realPathOrNull(filesystemPath) {
    try {
        return realpathSync(filesystemPath);
    } catch {
        return null;
    }
}

/**
 * Return comparison keys for each owned hooks directory, including its real path.
 *
 * ~/.claude/hooks, the agents-home hooks directory, and ~/.codex/hooks can
 * point at one directory. Both the given path and its resolved path are keys.
 *
 * @param {string[]} allHookRootPaths The hooks directories this installer writes.
 * @returns {Set<string>} The comparison key of every owned spelling.
 */
export function ownedHookRootComparisonKeys(allHookRootPaths) {
    const allRootKeys = new Set();
    for (const hookRootPath of allHookRootPaths) {
        if (!hookRootPath) continue;
        allRootKeys.add(comparisonKeyForPath(hookRootPath));
        const realHookRootPath = realPathOrNull(hookRootPath);
        if (realHookRootPath) allRootKeys.add(comparisonKeyForPath(realHookRootPath));
    }
    return allRootKeys;
}

/**
 * Expand `$HOME`, `${HOME}`, `~/`, and `%USERPROFILE%` in a hook command.
 *
 * `$HOME`, `${HOME}`, and `~/` go through expandHomeDirectoryTokens, the helper
 * the settings rewrite already uses, so a tilde is not left in front of home.
 * `%USERPROFILE%` stays here because this comparison only reads a spelling.
 *
 * @param {string} normalizedCommand Forward-slash-normalized hook command.
 * @param {string} homeDirectory The absolute home directory to substitute.
 * @returns {string} The command with each home reference expanded.
 */
function expandHomeReferencesInCommand(normalizedCommand, homeDirectory) {
    const normalizedHome = homeDirectory.replace(/\\/g, '/').replace(/\/+$/, '');
    const userProfileExpanded = normalizedCommand.replace(
        /%USERPROFILE%/gi, () => normalizedHome,
    );
    return expandHomeDirectoryTokens(userProfileExpanded, homeDirectory);
}

/**
 * Build the spelling a hook command is compared through: forward-slashed, home
 * references expanded, and case-folded wherever the filesystem ignores case.
 *
 * @param {string} commandString The hook command from a host configuration file.
 * @param {string} homeDirectory The absolute home directory to substitute.
 * @returns {string} The command spelling the owned-root test reads.
 */
export function hookCommandComparisonSpelling(commandString, homeDirectory) {
    const forwardSlashCommand = commandString.replace(/\\/g, '/');
    const expandedCommand = expandHomeReferencesInCommand(forwardSlashCommand, homeDirectory);
    return isCaseInsensitiveFilesystem() ? expandedCommand.toLowerCase() : expandedCommand;
}

/**
 * Report whether a hook command runs one script under a hooks directory this
 * installer owns.
 *
 * The command may spell the hooks directory through a link, such as a
 * ~/.claude/hooks pointer an install under another root left behind. The
 * directory in front of the script resolves through every link before it is
 * compared, and the script itself need not exist.
 *
 * @param {unknown} commandString The hook command from a host configuration file.
 * @param {string} relativePath The script path under a hooks directory.
 * @param {{allOwnedHookRootKeys: Set<string>, homeDirectory: string}} ownership The owned roots.
 * @returns {boolean} True when the command runs that script under an owned root.
 */
export function commandNamesOwnedHookScript(commandString, relativePath, ownership) {
    if (typeof commandString !== 'string') return false;
    const shouldFoldCase = isCaseInsensitiveFilesystem();
    const comparisonCommand = hookCommandComparisonSpelling(
        commandString, ownership.homeDirectory,
    );
    const comparisonRelativePath = shouldFoldCase ? relativePath.toLowerCase() : relativePath;
    for (const ownedRootKey of ownership.allOwnedHookRootKeys) {
        const ownedScriptPath = `${ownedRootKey}/${comparisonRelativePath}`;
        if (commandHoldsPathAtBoundary(comparisonCommand, ownedScriptPath)) return true;
    }
    return pathPrefixesBeforeTail(comparisonCommand, `/${comparisonRelativePath}`).some(
        hooksDirectory => {
            const realHooksDirectory = hooksDirectory ? realPathOrNull(hooksDirectory) : null;
            return realHooksDirectory !== null
                && ownership.allOwnedHookRootKeys.has(comparisonKeyForPath(realHooksDirectory));
        },
    );
}

/**
 * Build the ownership one retirement walk reads, filling in this run's own roots.
 *
 * @param {{allOwnedHookRootKeys?: Set<string>, homeDirectory?: string}} [options] Test overrides.
 * @returns {{allOwnedHookRootKeys: Set<string>, homeDirectory: string}} The ownership.
 */
function retiredHookOwnership(options = {}) {
    return {
        allOwnedHookRootKeys: options.allOwnedHookRootKeys
            ?? ownedHookRootComparisonKeys(MANAGED_HOOK_ROOT_PATHS),
        homeDirectory: options.homeDirectory ?? homedir(),
    };
}

/**
 * Report whether a host hook command runs a retired managed script under an
 * owned hooks directory.
 *
 * A path-plus-suffix, a command under another tool's tree, a non-string
 * command, and the inline validators-runner shape (no script name) are left
 * in place. The merge rewrites the validators-runner entry on every run.
 *
 * @param {unknown} commandString The hook command from a host configuration file.
 * @param {Set<string>} retiredHookRelativePaths Retired script paths under hooks/.
 * @param {{allOwnedHookRootKeys: Set<string>, homeDirectory: string}} ownership The owned roots.
 * @returns {boolean} True when the command runs a retired managed script.
 */
function commandReferencesRetiredHook(commandString, retiredHookRelativePaths, ownership) {
    for (const relativePath of retiredHookRelativePaths) {
        if (commandNamesOwnedHookScript(commandString, relativePath, ownership)) return true;
    }
    return false;
}

/**
 * Keep the matcher groups of one event, dropping each hook a predicate names and
 * each group the drop leaves empty.
 *
 * Every settings walk shares this pass, so a settings.json a person or another
 * tool wrote meets one set of shape rules. A group carrying no hooks array is
 * handed back untouched, and each entry reaches the predicate as-is, whatever its
 * shape, so a shape this installer does not recognize survives.
 *
 * @param {object[]} matcherGroups The event's matcher groups from settings.json.
 * @param {(hook: unknown) => boolean} shouldRemoveHook Takes one hook entry, a command hook or a prompt hook, and returns true to drop it.
 * @returns {{keptGroups: object[], removedCount: number}} The surviving groups and how many hooks left.
 */
function retainedMatcherGroups(matcherGroups, shouldRemoveHook) {
    const keptGroups = [];
    let removedCount = 0;
    for (const group of matcherGroups) {
        const hookEntries = groupHookEntries(group);
        if (hookEntries === null) {
            keptGroups.push(group);
            continue;
        }
        const keptHooks = hookEntries.filter(hook => !shouldRemoveHook(hook));
        removedCount += hookEntries.length - keptHooks.length;
        if (keptHooks.length > 0) keptGroups.push({ ...group, hooks: keptHooks });
    }
    return { keptGroups, removedCount };
}

/**
 * Return the hook entries one matcher group holds, or null when the group carries
 * no hooks array.
 *
 * The installer writes every group with a `hooks` array, and a settings.json it
 * reads back can hold a group of any shape. Reading the array through one
 * accessor lets each walk recognize the shape it wrote and hand every other shape
 * back untouched.
 *
 * @param {unknown} group One matcher group read from settings.json.
 * @returns {object[]|null} The group's hook entries, or null when it holds none.
 */
function groupHookEntries(group) {
    return Array.isArray(group?.hooks) ? group.hooks : null;
}

/**
 * Strip every retired managed hook from a settings object in memory.
 *
 * The walk covers each event type the settings file holds rather than the ones the
 * current hooks.json names, so an entry under an event type the package stopped
 * shipping is reached too. An event type left with no groups is dropped.
 *
 * @param {object} settings The parsed settings.json object (mutated in place).
 * @param {Set<string>} retiredHookRelativePaths Retired script paths under hooks/.
 * @param {{allOwnedHookRootKeys: Set<string>, homeDirectory: string}} ownership The owned roots.
 * @returns {number} How many hook entries were removed.
 */
function stripRetiredHookEntries(settings, retiredHookRelativePaths, ownership) {
    let removedCount = 0;
    for (const [eventType, matcherGroups] of Object.entries(settings.hooks)) {
        if (!Array.isArray(matcherGroups)) continue;
        const eventOutcome = retainedMatcherGroups(
            matcherGroups,
            hook => commandReferencesRetiredHook(
                hook?.command, retiredHookRelativePaths, ownership,
            ),
        );
        removedCount += eventOutcome.removedCount;
        if (eventOutcome.keptGroups.length === 0) {
            delete settings.hooks[eventType];
            continue;
        }
        settings.hooks[eventType] = eventOutcome.keptGroups;
    }
    return removedCount;
}

/**
 * Remove every entry of one host hook configuration file that runs a retired
 * managed hook script, writing the file only when an entry left it.
 *
 * Claude settings.json and Codex hooks.json share this hook shape. A run that
 * retires no hook leaves the file byte-identical. A file the installer cannot
 * read or cannot parse is left alone with a warning, and the prune continues
 * with the other host configuration file.
 *
 * @param {string} settingsPath The absolute host configuration path.
 * @param {Set<string>} retiredHookRelativePaths Retired script paths under hooks/.
 * @param {{allOwnedHookRootKeys?: Set<string>, homeDirectory?: string}} [options] Test overrides.
 * @returns {number} How many hook entries were removed.
 */
export function pruneRetiredHookEntriesFromSettings(
    settingsPath, retiredHookRelativePaths, options = {},
) {
    if (retiredHookRelativePaths.size === 0) return 0;
    if (!existsSync(settingsPath)) return 0;
    let settingsText;
    let settings;
    try {
        settingsText = readFileSync(settingsPath, 'utf8');
        settings = JSON.parse(settingsText);
    } catch (readError) {
        console.warn(`  Warning: leaving ${basename(settingsPath)} as it stands — the installer cannot read the file as JSON (${readError.message})`);
        return 0;
    }
    if (!settings.hooks || typeof settings.hooks !== 'object') return 0;
    const removedCount = stripRetiredHookEntries(
        settings, retiredHookRelativePaths, retiredHookOwnership(options),
    );
    if (removedCount === 0) return 0;
    const settingsIndent = hostConfigurationIndent(settingsText);
    writeFileAtomically(settingsPath, JSON.stringify(settings, null, settingsIndent) + '\n');
    return removedCount;
}

export const RETIRED_HOOK_STAND_IN_MARKER = 'claude-dev-env retired hook stand-in';

const RETIRED_HOOK_STAND_IN_SOURCE = `"""${RETIRED_HOOK_STAND_IN_MARKER}.

This install retired the hook that stood here and removed its settings.json
registration. A session that started before the install still holds the old
registration and runs this path on every matching tool call, so the path keeps an
inert module: it does nothing and exits 0, which the harness reads as "allow".
Restart the session to pick up the new registration. A later install removes this
file once no registration names it.
"""
`;

const PYTHON_HOOK_SUFFIX = '.py';


/**
 * List every hook command a settings object holds, across every event type.
 *
 * A group with no hooks array contributes nothing. An entry whose command is
 * absent or is not a string still reaches the caller.
 *
 * @param {object} settings The parsed settings.json object.
 * @returns {unknown[]} Every hook entry's command, in the order settings holds them.
 */
function settingsHookCommands(settings) {
    const allCommands = [];
    for (const matcherGroups of Object.values(settings.hooks ?? {})) {
        if (!Array.isArray(matcherGroups)) continue;
        for (const group of matcherGroups) {
            for (const hook of groupHookEntries(group) ?? []) allCommands.push(hook?.command);
        }
    }
    return allCommands;
}


/**
 * Read the hook commands one host configuration file holds, or none when it
 * cannot be read. Claude settings.json and Codex hooks.json share this shape.
 *
 * Call this before the run mutates settings. The hook merge rewrites
 * settings.json early, and by prune time the file no longer names what a
 * session started before this install still invokes.
 *
 * @param {string} settingsPath The absolute host configuration path.
 * @returns {unknown[]} Every hook command the file holds.
 */
export function settingsHookCommandsAtPath(settingsPath) {
    if (!existsSync(settingsPath)) return [];
    let settings;
    try {
        settings = JSON.parse(readFileSync(settingsPath, 'utf8'));
    } catch {
        return [];
    }
    if (!settings?.hooks || typeof settings.hooks !== 'object') return [];
    return settingsHookCommands(settings);
}


/**
 * Name the retired hook scripts a stale registration still runs.
 *
 * The commands come from the reading taken before the run mutated settings.json.
 * Those paths are where a stand-in belongs.
 *
 * @param {unknown[]} allCommands Hook commands read before the run mutated settings.
 * @param {Set<string>} retiredHookRelativePaths Retired script paths under hooks/.
 * @param {{allOwnedHookRootKeys?: Set<string>, homeDirectory?: string}} [options] Test overrides.
 * @returns {Set<string>} The retired paths a command names.
 */
export function retiredHookPathsNamedByCommands(
    allCommands, retiredHookRelativePaths, options = {},
) {
    const ownership = retiredHookOwnership(options);
    const namedPaths = new Set();
    for (const relativePath of retiredHookRelativePaths) {
        const namesThisPath = allCommands.some(
            command => commandNamesOwnedHookScript(command, relativePath, ownership),
        );
        if (namesThisPath) namedPaths.add(relativePath);
    }
    return namedPaths;
}


/**
 * Write an inert Python module at each retired hook path a stale registration
 * still runs.
 *
 * Deleting a registered script makes python3 exit 2. The harness treats a
 * PreToolUse exit 2 as a block, so every matching tool call is denied until
 * the session restarts. An inert module with one docstring exits 0, which the
 * harness treats as allow.
 *
 * An existing file is left in place. Each written path is recorded in the
 * manifest so a later install removes the stand-in once no registration names
 * it.
 *
 * @param {string} hooksRoot The absolute installed hooks directory.
 * @param {Set<string>} registeredRetiredRelativePaths Retired paths a registration names.
 * @returns {string[]} The absolute paths this run wrote a stand-in to.
 */
export function writeRetiredHookStandIns(hooksRoot, registeredRetiredRelativePaths) {
    const writtenPaths = [];
    for (const relativePath of registeredRetiredRelativePaths) {
        if (!relativePath.endsWith(PYTHON_HOOK_SUFFIX)) continue;
        const standInPath = join(hooksRoot, ...relativePath.split('/'));
        if (existsSync(standInPath)) continue;
        mkdirSync(dirname(standInPath), { recursive: true });
        writeFileSync(standInPath, RETIRED_HOOK_STAND_IN_SOURCE);
        writtenPaths.push(standInPath);
    }
    return writtenPaths;
}


/**
 * List owned hooks directories that exist, one path per distinct real directory.
 *
 * On a healthy install the three roots are pointers to one directory. Keying
 * on the real path writes the stand-in once. A missing root is skipped.
 *
 * @param {string[]} allHookRootPaths The hooks directories this installer writes.
 * @returns {string[]} One path per distinct hooks directory that exists.
 */
function distinctExistingHookRoots(allHookRootPaths) {
    const allRootKeys = new Set();
    const allDistinctRoots = [];
    for (const hookRootPath of allHookRootPaths) {
        const realHookRootPath = realPathOrNull(hookRootPath);
        if (!realHookRootPath) continue;
        const rootKey = comparisonKeyForPath(realHookRootPath);
        if (allRootKeys.has(rootKey)) continue;
        allRootKeys.add(rootKey);
        allDistinctRoots.push(hookRootPath);
    }
    return allDistinctRoots;
}

/**
 * Leave an inert stand-in at each retired path under every owned hooks directory.
 *
 * @param {string[]} allHookRootPaths The hooks directories this installer writes.
 * @param {Set<string>} registeredRetiredRelativePaths Retired paths a registration names.
 * @returns {string[]} The absolute paths this run wrote a stand-in to.
 */
function writeRetiredHookStandInsAcrossOwnedRoots(
    allHookRootPaths, registeredRetiredRelativePaths,
) {
    const allWrittenPaths = [];
    for (const hooksRoot of distinctExistingHookRoots(allHookRootPaths)) {
        allWrittenPaths.push(
            ...writeRetiredHookStandIns(hooksRoot, registeredRetiredRelativePaths),
        );
    }
    return allWrittenPaths;
}

/**
 * Name each retired registration a stand-in now fills, by its path under hooks/.
 *
 * @param {string[]} allHookRootPaths The hooks directories this installer writes.
 * @param {string[]} standInPaths The stand-ins this run wrote.
 * @returns {string[]} The sorted relative names, one per registration.
 */
function standInRegistrationNames(allHookRootPaths, standInPaths) {
    const allNames = new Set();
    for (const standInPath of standInPaths) {
        const owningRoot = allHookRootPaths.find(
            hookRootPath => isInsideDirectory(resolve(standInPath), resolve(hookRootPath)),
        );
        if (!owningRoot) continue;
        allNames.add(relative(owningRoot, standInPath).replace(/\\/g, '/'));
    }
    return [...allNames].sort();
}

/**
 * Print the one-line restart notice naming the registrations this run retired.
 *
 * @param {string[]} allHookRootPaths The hooks directories this installer writes.
 * @param {string[]} standInPaths The stand-ins this run wrote.
 * @returns {void}
 */
function reportRetiredHookStandIns(allHookRootPaths, standInPaths) {
    if (standInPaths.length === 0) return;
    const allNames = standInRegistrationNames(allHookRootPaths, standInPaths);
    console.log(
        `  Restart open sessions: this install retired ${allNames.join(', ')} and left an inert stand-in at each path, so a session started before it keeps working until you restart it.`,
    );
}

function mergeHooksAtPath(
    hooksSourceRoot,
    settingsPath,
    indentation,
    pythonCommand,
    selectHooksConfig = hooksConfig => hooksConfig,
    pluginRootDir = CLAUDE_HOME,
    shouldPruneSourceHooks = false,
    nativeHookBinary = null,
) {
    const hooksSource = resolvePackageManagedDirectory(
        hooksSourceRoot,
        MANAGED_HOOKS_DIRECTORY_NAME,
    );
    const hooksJsonPath = join(hooksSource, 'hooks.json');
    if (!existsSync(hooksJsonPath)) return 0;
    const sourceHooksConfig = JSON.parse(readFileSync(hooksJsonPath, 'utf8'));
    const settings = loadClaudeSettingsObject(settingsPath);
    if (shouldPruneSourceHooks && settings.hooks && typeof settings.hooks === 'object') {
        stripRetiredHookEntries(
            settings,
            managedHookScriptRelativePaths(sourceHooksConfig),
            retiredHookOwnership(),
        );
        pruneManagedHooksFromSettings(settings, new Set());
    }
    const hooksConfig = selectHooksConfig(sourceHooksConfig);
    const groupCount = mergeHooksIntoSettings(
        settings, hooksConfig, pluginRootDir, pythonCommand, realPathOrNull(settingsPath), homedir(), nativeHookBinary,
    );
    writeFileAtomically(settingsPath, JSON.stringify(settings, null, indentation) + '\n');
    return groupCount;
}

function hookScriptName(hook) {
    return String(hook?.command ?? '').replace(/\\/g, '/').split('/').pop();
}

function selectCodexNativeGroupsByScriptName(groups, allScriptNames) {
    if (!Array.isArray(groups)) return [];
    return groups
        .map(group => ({
            ...group,
            hooks: (group?.hooks ?? []).filter(hook => allScriptNames.has(hookScriptName(hook))),
        }))
        .filter(group => group.hooks.length > 0);
}

function withoutCodexExcludedPromptHooks(groups) {
    if (!Array.isArray(groups)) return [];
    return groups
        .map(group => ({
            ...group,
            hooks: (group?.hooks ?? []).filter(
                hook => !ALL_CODEX_EXCLUDED_USER_PROMPT_SUBMIT_HOOK_SCRIPT_NAMES.has(hookScriptName(hook)),
            ),
        }))
        .filter(group => group.hooks.length > 0);
}

function selectCodexNativeHooksConfig(hooksConfig) {
    const preToolUseGroups = Array.isArray(hooksConfig.hooks?.PreToolUse) ? hooksConfig.hooks.PreToolUse : [];
    const genericShellMatcher = 'exec_command|shell_command';
    const shellDispatcherScript = 'bash_pre_tool_use_dispatcher.py';
    const secretWriteGroup = preToolUseGroups.find(group => group?.matcher === genericShellMatcher);
    const allSecretWriteGroups = selectCodexNativeGroupsByScriptName(
        secretWriteGroup ? [secretWriteGroup] : [],
        new Set([shellDispatcherScript]),
    ).map(group => ({
        matcher: `${CODEX_SHELL_TOOL_MATCHER}|${group.matcher}`,
        hooks: group.hooks.flatMap(hook => ['secret_input_gate.py', 'pr_babysit_model_gate.py'].map(gateScript => ({
            ...hook,
            command: hook.command.replace(shellDispatcherScript, gateScript),
        }))),
    }));
    const allBabysitToolGroups = selectCodexNativeGroupsByScriptName(
        preToolUseGroups,
        new Set(['pr_babysit_model_gate.py']),
    );
    return {
        ...hooksConfig,
        hooks: {
            PreToolUse: [
                ...preToolUseGroups.filter(group => group?.matcher === CODEX_NATIVE_ROUTING_MATCHER),
                ...allSecretWriteGroups,
                ...allBabysitToolGroups,
            ],
            UserPromptSubmit: withoutCodexExcludedPromptHooks(hooksConfig.hooks?.UserPromptSubmit),
            PostToolUse: selectCodexNativeGroupsByScriptName(
                hooksConfig.hooks?.PostToolUse,
                ALL_CODEX_NATIVE_POST_TOOL_USE_HOOK_SCRIPT_NAMES,
            ).map(group => ({ ...group, matcher: `${CODEX_SHELL_TOOL_MATCHER}|${group.matcher}` })),
            Stop: selectCodexNativeGroupsByScriptName(
                hooksConfig.hooks?.Stop,
                ALL_CODEX_NATIVE_STOP_HOOK_SCRIPT_NAMES,
            ),
            SubagentStop: selectCodexNativeGroupsByScriptName(
                hooksConfig.hooks?.Stop, new Set([CODEX_TASK_STOP_SCRIPT]),
            ).map(group => ({
                ...group,
                hooks: group.hooks.map(hook => ({ ...hook, command: `${hook.command} --codex-child-stop` })),
            })),
            SessionStart: selectCodexNativeGroupsByScriptName(
                hooksConfig.hooks?.SessionStart, ALL_CODEX_NATIVE_SESSION_START_HOOK_SCRIPT_NAMES,
            ).map(group => ({
                ...group,
                hooks: group.hooks.map(hook => hookScriptName(hook) === CODEX_RECALL_SCRIPT
                    ? { ...hook, command: `${hook.command} --codex` }
                    : hook),
            })),
        },
    };
}

function mergeHooks(hooksSourceRoot, pythonCommand, nativeHookBinary) {
    return mergeHooksAtPath(
        hooksSourceRoot,
        join(CLAUDE_HOME, SETTINGS_FILE_NAME),
        4,
        pythonCommand,
        undefined,
        CLAUDE_HOME,
        false,
        nativeHookBinary,
    );
}

function mergeCodexHooks(hooksSourceRoot, pythonCommand, nativeHookBinary) {
    return mergeHooksAtPath(
        hooksSourceRoot,
        CODEX_HOOKS_CONFIGURATION_PATH,
        2,
        pythonCommand,
        selectCodexNativeHooksConfig,
        dirname(CODEX_HOOKS_CONFIGURATION_PATH),
        true,
        nativeHookBinary,
    );
}

function writeManifest(installedFiles, skillNames, managedPermissions = null) {
    const manifest = buildTargetManifestRecord({
        packageName: PACKAGE_NAME,
        packageVersion: PACKAGE_VERSION,
        targetIdentity: INSTALL_TARGET_IDENTITY,
        managedRoot: CLAUDE_HOME,
        files: installedFiles,
        skills: skillNames,
    });
    if (managedPermissions && countManagedPermissions(managedPermissions) > 0) {
        const manifestPermissions = {};
        for (const eachListName of MANAGED_PERMISSION_LIST_NAMES) {
            if (managedPermissions[eachListName].length > 0) {
                manifestPermissions[eachListName] = [...managedPermissions[eachListName]];
            }
        }
        manifest[MANIFEST_MANAGED_PERMISSIONS_KEY] = manifestPermissions;
    }
    writeFileSync(MANIFEST_FILE, JSON.stringify(manifest, null, 2) + '\n');
}

/**
 * Load package-owned allow and deny rules from the package settings.json source.
 *
 * @returns {import('./merge_managed_permissions.mjs').ManagedPermissions}
 */
function loadPackageManagedPermissions() {
    const packageSettingsPath = join(PACKAGE_ROOT, SETTINGS_FILE_NAME);
    if (!existsSync(packageSettingsPath)) {
        return emptyManagedPermissions();
    }
    try {
        const packageSettings = JSON.parse(readFileSync(packageSettingsPath, 'utf8'));
        return managedPermissionsFromPackageSettings(packageSettings);
    } catch (parseError) {
        console.warn(
            `  Warning: could not read package ${SETTINGS_FILE_NAME} for managed permissions (${parseError.message})`,
        );
        return emptyManagedPermissions();
    }
}

/**
 * Load the allow and deny rules an earlier manifest records as package-managed.
 *
 * @returns {import('./merge_managed_permissions.mjs').ManagedPermissions}
 */
function loadPriorManagedPermissions() {
    if (!existsSync(MANIFEST_FILE)) return emptyManagedPermissions();
    try {
        const priorManifest = JSON.parse(readFileSync(MANIFEST_FILE, 'utf8'));
        return managedPermissionsFromPackageSettings({
            permissions: priorManifest?.[MANIFEST_MANAGED_PERMISSIONS_KEY],
        });
    } catch {
        return emptyManagedPermissions();
    }
}

/**
 * Reconcile package-managed permission defaults with ~/.claude/settings.json.
 *
 * @returns {{addedCount: number, alreadyPresentCount: number, removedCount: number, managedPermissions: import('./merge_managed_permissions.mjs').ManagedPermissions}}
 */
function mergeManagedPermissions() {
    const currentManagedPermissions = loadPackageManagedPermissions();
    const retiredPermissions = retiredManagedPermissions(
        loadPriorManagedPermissions(),
        currentManagedPermissions,
    );
    const hasCurrentManagedPermissions = countManagedPermissions(currentManagedPermissions) > 0;
    const hasRetiredManagedPermissions = countManagedPermissions(retiredPermissions) > 0;
    if (!hasCurrentManagedPermissions && !hasRetiredManagedPermissions) {
        return {
            addedCount: 0,
            alreadyPresentCount: 0,
            removedCount: 0,
            managedPermissions: emptyManagedPermissions(),
        };
    }
    const settingsPath = join(CLAUDE_HOME, SETTINGS_FILE_NAME);
    const settingsExisted = existsSync(settingsPath);
    const settings = loadClaudeSettingsObject(settingsPath);
    const pruneOutcome = pruneManagedPermissionsFromSettings(settings, retiredPermissions);
    const mergeOutcome = hasCurrentManagedPermissions
        ? mergeManagedPermissionsIntoSettings(settings, currentManagedPermissions)
        : { addedCount: 0, alreadyPresentCount: 0, managedPermissions: emptyManagedPermissions() };
    const shouldWriteSettings = pruneOutcome.removedCount > 0
        || mergeOutcome.addedCount > 0
        || (!settingsExisted && hasCurrentManagedPermissions);
    if (shouldWriteSettings) {
        writeFileAtomically(settingsPath, JSON.stringify(settings, null, 4) + '\n');
    }
    return { ...mergeOutcome, removedCount: pruneOutcome.removedCount };
}

/**
 * Add each package setting default that ~/.claude/settings.json lacks.
 *
 * @returns {{addedKeys: string[]}}
 */
function mergePackageSettingsDefaults() {
    const packageSettingsPath = join(PACKAGE_ROOT, SETTINGS_FILE_NAME);
    if (!existsSync(packageSettingsPath)) return { addedKeys: [] };
    const settingsDefaults = settingsDefaultsFromPackageSettings(
        JSON.parse(readFileSync(packageSettingsPath, 'utf8')),
    );
    const settingsPath = join(CLAUDE_HOME, SETTINGS_FILE_NAME);
    const settings = loadClaudeSettingsObject(settingsPath);
    const mergeOutcome = mergeMissingSettingsDefaults(settings, settingsDefaults);
    if (mergeOutcome.addedKeys.length > 0) {
        writeFileAtomically(settingsPath, JSON.stringify(settings, null, 4) + '\n');
    }
    return mergeOutcome;
}

/**
 * Merge two path lists into one, keyed on `comparisonKeyForPath`, with the
 * current run's spelling winning a collision.
 *
 * The current run just wrote the file, so its casing is the on-disk truth; a path
 * carried over from an earlier record keeps its position in the list and takes the
 * fresh spelling. One spelling per file keeps the record and the uninstall purge
 * loop the size of the tree they describe.
 *
 * @param {string[]} carriedOverPaths Paths sourced from an earlier record.
 * @param {string[]} currentRunPaths Paths this run wrote, whose spelling wins.
 * @returns {string[]} The merged list, one entry per comparison key.
 */
function unionOnComparisonKey(carriedOverPaths, currentRunPaths) {
    const pathByComparisonKey = new Map();
    for (const mergedPath of [...carriedOverPaths, ...currentRunPaths]) {
        pathByComparisonKey.set(comparisonKeyForPath(mergedPath), mergedPath);
    }
    return [...pathByComparisonKey.values()];
}

/**
 * Merge two skill-name lists into one, deduped by exact name.
 *
 * A skill name is a directory name the package ships, compared exactly the way
 * `pruneRetiredSkills` compares it, so this union stays case-aware and applies
 * none of the path normalization `unionOnComparisonKey` uses.
 *
 * @param {string[]} carriedOverSkillNames Skill names sourced from an earlier record.
 * @param {string[]} currentRunSkillNames Skill names this run installed.
 * @returns {string[]} The merged list, one entry per name.
 */
function unionOfSkillNames(carriedOverSkillNames, currentRunSkillNames) {
    return [...new Set([...carriedOverSkillNames, ...currentRunSkillNames])];
}

/**
 * Build the file list a full install records: everything this run installed plus
 * every stale path whose move failed and that still sits on disk.
 *
 * A failed move keeps the file inside a live skill, so the record carries it into
 * the next run's diff for a retry. A path that vanished between the stat guard
 * and the rename is dropped, which keeps a phantom out of every later manifest.
 *
 * @param {string[]} installedFiles Every file this run wrote.
 * @param {string[]} failedPrunePaths Stale paths whose move into the backup failed.
 * @returns {string[]} The deduped file list to record.
 */
function manifestFilesWithFailedPrunes(installedFiles, failedPrunePaths) {
    const survivingFailedPaths = failedPrunePaths.filter(failedPath => existsSync(failedPath));
    return unionOnComparisonKey(survivingFailedPaths, installedFiles);
}

/**
 * Move retired skill directories a prior install left under ~/.claude/skills into
 * a timestamped backup directory rather than deleting them.
 *
 * A directory is pruned only when the package no longer ships it and either the
 * prior manifest recorded it or the package once shipped it. Subtracting the
 * just-installed set from the ever-shipped set at call time means restoring a
 * skill to the package protects it — it re-enters the installed set and never
 * counts as retired. Matching is by directory name alone, so a personal
 * directory a user authored under a name that collides with a retired skill
 * (for example `code`, `implement`, `refine`, `gotcha`, `caveman`) is treated as
 * that retired skill and moved to backup; only a name in neither set, and
 * ~/.claude/skills/_shared, are left in place.
 *
 * Each pruned directory is renamed to
 * ~/.claude/.claude-dev-env-pruned/<timestamp>/skills/<skill-name>/ — a backup
 * root outside ~/.claude/skills, so a moved directory is never re-discovered as a
 * skill — under one shared timestamp per run. That mirrors the ~/.claude layout
 * the per-root stale-file prune writes, so one recovery point reads as a copy of
 * the tree it came from. The recovery window runs until the next pruning install:
 * `retainNewestRunBackupOnly` keeps that run's backup and retires the rest, so a
 * user recovers a wrongly-matched directory from the newest backup on disk. One
 * directory whose rename fails
 * (for example a read-only file or a cross-device move) is logged and left in
 * place, never deleted, so a prune failure costs at most a cosmetic leftover.
 *
 * @param {Set<string>} installedSkillNames Skill names this install just wrote.
 * @param {string[]|null} priorManifestSkills The prior manifest's skill names, or null.
 * @returns {number} How many retired skill directories reached the backup root.
 */
function pruneRetiredSkills(installedSkillNames, priorManifestSkills) {
    const skillsRoots = [
        { directory: join(AGENTS_HOME, MANAGED_SKILLS_DIRECTORY_NAME), home: AGENTS_HOME },
        { directory: join(CLAUDE_HOME, MANAGED_SKILLS_DIRECTORY_NAME), home: CLAUDE_HOME },
    ];
    const retiredSkillNames = new Set(
        [...EVER_SHIPPED_SKILL_NAMES].filter(skillName => !installedSkillNames.has(skillName))
    );
    const priorSkillNames = new Set(priorManifestSkills || []);
    const backupRoot = currentRunBackupRoot();
    let movedDirectoryCount = 0;
    for (const eachRoot of skillsRoots) {
        if (lstatSync(eachRoot.directory, { throwIfNoEntry: false })?.isDirectory() !== true) continue;
        const existingSkillDirs = readdirSync(eachRoot.directory, { withFileTypes: true })
            .filter(entry => entry.isDirectory());
        for (const skillDir of existingSkillDirs) {
            const skillName = skillDir.name;
            if (SHARED_SKILL_DIRECTORIES.has(skillName)) continue;
            if (installedSkillNames.has(skillName)) continue;
            const isPruneCandidate = priorSkillNames.has(skillName) || retiredSkillNames.has(skillName);
            if (!isPruneCandidate) continue;
            const didMove = moveIntoRunBackup(
                join(eachRoot.directory, skillName),
                backupRoot,
                join(MANAGED_SKILLS_DIRECTORY_NAME, skillName),
                RETIRED_SKILL_REASON_LABEL,
                eachRoot.home,
            );
            if (didMove) movedDirectoryCount++;
        }
    }
    const activeHarnessDirectories = activeHarnessNamedSkillDirectories(INSTALL_ROOT_RESOLUTION);
    for (const eachHarnessSkillsDirectory of [
        activeHarnessDirectories.codexSkillsInstallDirectory,
        activeHarnessDirectories.antigravitySkillsInstallDirectory,
    ]) {
        if (!eachHarnessSkillsDirectory || lstatSync(eachHarnessSkillsDirectory, { throwIfNoEntry: false })?.isDirectory() !== true) {
            continue;
        }
        for (const eachSkillName of [...priorSkillNames, ...retiredSkillNames]) {
            if (typeof eachSkillName !== 'string') continue;
            if (SHARED_SKILL_DIRECTORIES.has(eachSkillName)) continue;
            if (installedSkillNames.has(eachSkillName)) continue;
            if (
                !eachSkillName
                || eachSkillName === '.'
                || eachSkillName === '..'
                || eachSkillName.includes('/')
                || eachSkillName.includes('\\')
                || basename(eachSkillName) !== eachSkillName
            ) {
                continue;
            }
            removeOwnedHarnessSkillLink(
                join(eachHarnessSkillsDirectory, eachSkillName),
                INSTALL_ROOT_RESOLUTION.skillsLookupDirectory,
            );
        }
    }
    return movedDirectoryCount;
}

/**
 * Take a skill whose SKILL.md turns model invocation off out of the agents home,
 * so the copy loop can write it to the Claude skills lookup folder alone.
 *
 * Codex scans the agents skills folder, so named-only skills stay out of that
 * folder while those skills are listed in `~/.gemini/config/skills.json`
 * (Antigravity Desktop `hub-2.42.0` omits skills with
 * `disable-model-invocation: true` from `<skills>`). The lookup entry a prior
 * install published as a link into the agents home is unlinked first, so the
 * copy that follows writes a folder of its own and never writes through the
 * link. The agents-home folder, whether a prior install wrote it or someone put
 * it there, moves into this run's backup rather than being deleted.
 *
 * @param {string} skillLookupPath The skill's path under the Claude skills lookup folder.
 * @param {string} skillAgentsHomePath The skill's path under the agents skills folder.
 * @returns {number} 1 when the agents-home folder reached the run backup, else 0.
 */
function withdrawSkillFromAgentsHome(skillLookupPath, skillAgentsHomePath) {
    if (readPathKind(skillLookupPath) === 'symlink') {
        unlinkSync(skillLookupPath);
    }
    if (readPathKind(skillAgentsHomePath) !== 'directory') return 0;
    const didMove = moveIntoRunBackup(
        skillAgentsHomePath,
        currentRunBackupRoot(),
        join('agents-home', MANAGED_SKILLS_DIRECTORY_NAME, basename(skillAgentsHomePath)),
        CLAUDE_ONLY_SKILL_REASON_LABEL,
        AGENTS_HOME,
    );
    return didMove ? 1 : 0;
}

function isRecordThroughLink(filePath, lookupRoot) {
    const firstSegment = relative(lookupRoot, resolve(filePath)).split(sep)[0];
    if (firstSegment === '' || firstSegment === '..') return false;
    return readPathKind(join(lookupRoot, firstSegment)) === 'symlink';
}

function pruneStaleFilesAcrossManagedRoots(priorInstalledFiles, currentInstalledFiles, backupRoot) {
    let prunedCount = 0;
    let skillsPrunedCount = 0;
    const failedPaths = [];
    const lookupRootNames = MANAGED_TOP_LEVEL_DIRECTORY_NAMES.filter(
        rootName => rootName !== MANAGED_SKILLS_DIRECTORY_NAME,
    );
    for (const rootName of lookupRootNames) {
        const rootOutcome = pruneStaleInstalledFiles(
            priorInstalledFiles,
            currentInstalledFiles,
            join(CLAUDE_HOME, rootName),
            join(backupRoot, rootName),
        );
        prunedCount += rootOutcome.prunedCount;
        failedPaths.push(...rootOutcome.failedPaths);
    }
    const skillsLookupRoot = join(CLAUDE_HOME, MANAGED_SKILLS_DIRECTORY_NAME);
    const skillsCanonicalRoot = join(AGENTS_HOME, MANAGED_SKILLS_DIRECTORY_NAME);
    if (lstatSync(skillsLookupRoot, { throwIfNoEntry: false })?.isDirectory() === true) {
        const skillsLookupOutcome = pruneStaleInstalledFiles(
            priorInstalledFiles?.filter(filePath => !isRecordThroughLink(filePath, skillsLookupRoot)
                && dirname(resolve(filePath)) !== resolve(skillsLookupRoot)) ?? null,
            currentInstalledFiles.map(filePath => isInsideDirectory(filePath, skillsCanonicalRoot)
                ? join(skillsLookupRoot, relative(skillsCanonicalRoot, filePath))
                : filePath),
            skillsLookupRoot,
            join(backupRoot, MANAGED_SKILLS_DIRECTORY_NAME),
        );
        prunedCount += skillsLookupOutcome.prunedCount;
        failedPaths.push(...skillsLookupOutcome.failedPaths);
        skillsPrunedCount = skillsLookupOutcome.prunedCount;
    }
    for (const rootName of [MANAGED_AGENTS_DIRECTORY_NAME, MANAGED_SKILLS_DIRECTORY_NAME]) {
        const lookupRoot = join(CLAUDE_HOME, rootName);
        const canonicalRoot = join(AGENTS_HOME, rootName);
        const toCanonicalPath = filePath => isInsideDirectory(filePath, lookupRoot)
            ? join(canonicalRoot, relative(lookupRoot, filePath))
            : filePath;
        const canonicalCurrentFiles = currentInstalledFiles.map(toCanonicalPath);
        const canonicalPriorFiles = priorInstalledFiles === null
            ? null
            : priorInstalledFiles
                .filter(filePath => !(rootName === MANAGED_SKILLS_DIRECTORY_NAME
                    && dirname(resolve(filePath)) === resolve(lookupRoot)))
                .map(toCanonicalPath);
        const canonicalBackupRoot = rootName === MANAGED_SKILLS_DIRECTORY_NAME
            ? join(backupRoot, rootName)
            : join(backupRoot, 'agents-home', rootName);
        const rootOutcome = pruneStaleInstalledFiles(
            canonicalPriorFiles,
            canonicalCurrentFiles,
            canonicalRoot,
            canonicalBackupRoot,
            { managedHomeDirectory: AGENTS_HOME },
        );
        prunedCount += rootOutcome.prunedCount;
        failedPaths.push(...rootOutcome.failedPaths);
        if (rootName === MANAGED_SKILLS_DIRECTORY_NAME) {
            skillsPrunedCount += rootOutcome.prunedCount;
        }
    }
    const cursorInstallDirectory = INSTALL_ROOT_RESOLUTION.cursorInstallDirectory;
    const retiredCursorSyncManifestPath = join(cursorInstallDirectory, '.sync-manifest.json');
    const retiredCursorSkillsDirectory = join(cursorInstallDirectory, MANAGED_SKILLS_DIRECTORY_NAME);
    const isRetiredCursorFile = priorFile => resolve(priorFile) === retiredCursorSyncManifestPath
        || isInsideDirectory(resolve(priorFile), INSTALL_ROOT_RESOLUTION.cursorRulesInstallDirectory)
        || isInsideDirectory(resolve(priorFile), retiredCursorSkillsDirectory);
    const retiredCursorRulesOutcome = pruneStaleInstalledFiles(
        priorInstalledFiles?.filter(isRetiredCursorFile) ?? null,
        currentInstalledFiles,
        cursorInstallDirectory,
        join(backupRoot, 'cursor'),
        { managedHomeDirectory: cursorInstallDirectory },
    );
    prunedCount += retiredCursorRulesOutcome.prunedCount;
    failedPaths.push(...retiredCursorRulesOutcome.failedPaths);
    const retiredClaudeGuidancePath = join(CLAUDE_HOME, 'AGENTS.md');
    const retiredGuidanceOutcome = pruneStaleInstalledFiles(
        priorInstalledFiles?.filter(priorFile => resolve(priorFile) === retiredClaudeGuidancePath) ?? null,
        currentInstalledFiles,
        CLAUDE_HOME,
        backupRoot,
    );
    prunedCount += retiredGuidanceOutcome.prunedCount;
    failedPaths.push(...retiredGuidanceOutcome.failedPaths);
    return { prunedCount, skillsPrunedCount, failedPaths };
}

/**
 * Remove every retired registration from each host hook configuration file, and
 * report each file that lost one.
 *
 * Claude Code reads ~/.claude/settings.json and Codex reads ~/.codex/hooks.json.
 * A session of either host holds the registrations its own file named at start,
 * so a retirement that reaches only one file leaves the other host's open session
 * running a script this install moved.
 *
 * @param {string} settingsPath The absolute settings.json path.
 * @param {Set<string>} retiredHookPaths Retired script paths under hooks/.
 * @returns {void}
 */
function pruneRetiredHookRegistrations(settingsPath, retiredHookPaths) {
    const allConfigurationPaths = [settingsPath, CODEX_HOOKS_CONFIGURATION_PATH];
    for (const configurationPath of allConfigurationPaths) {
        const removedCount = pruneRetiredHookEntriesFromSettings(
            configurationPath, retiredHookPaths,
        );
        if (removedCount === 0) continue;
        console.log(
            `  Hook entries: ${removedCount} retired entry(s) removed from ${basename(configurationPath)}`,
        );
    }
}

/**
 * Run every prune a full install performs, in the order that keeps ~/.claude
 * consistent at each step.
 *
 * Retired hook entries leave settings before the script is moved, so a live
 * session does not invoke a missing file. Stand-ins are written last, after
 * the move has emptied those paths. Paths come from `priorSettingsHookCommands`,
 * read before the run mutated settings. The caller records each stand-in in
 * the manifest so a later install removes it once no registration names it.
 *
 * @param {Set<string>} copiedSkillNames Skill directory names this run wrote or left in place as a user link.
 * @param {string[]|null} priorManifestSkills The prior manifest's skill names, or null.
 * @param {string[]|null} priorManifestFiles The prior manifest's file list, or null.
 * @param {string[]} installedFiles Every file this run copied.
 * @param {unknown[]} priorSettingsHookCommands Hook commands read before this run mutated settings.
 * @param {number} claudeOnlyWithdrawnCount Agents-home skill folders the copy loop already moved into this run's backup.
 * @returns {{prunedCount: number, skillsPrunedCount: number, failedPaths: string[],
 *   standInPaths: string[]}} The stale files moved across all roots, the skills
 *   root's share, every path whose move failed, and every stand-in written.
 */
function runFullInstallPrunes(
    copiedSkillNames,
    priorManifestSkills,
    priorManifestFiles,
    installedFiles,
    priorSettingsHookCommands,
    claudeOnlyWithdrawnCount,
) {
    const hooksRoot = join(CLAUDE_HOME, MANAGED_HOOKS_DIRECTORY_NAME);
    const settingsPath = join(CLAUDE_HOME, SETTINGS_FILE_NAME);
    const retiredSkillMovedCount = pruneRetiredSkills(copiedSkillNames, priorManifestSkills);
    const retiredHookPaths = new Set([
        ...retiredManagedHookRelativePaths(priorManifestFiles, installedFiles, hooksRoot),
        ...unshippedEverRegisteredHookRelativePaths(
            managedPackageSourceRoots().map(
                sourceRoot => resolvePackageManagedDirectory(sourceRoot, MANAGED_HOOKS_DIRECTORY_NAME),
            ),
        ),
    ]);
    const registeredRetiredPaths = retiredHookPathsNamedByCommands(
        priorSettingsHookCommands, retiredHookPaths,
    );
    pruneRetiredHookRegistrations(settingsPath, retiredHookPaths);
    const staleOutcome = pruneStaleFilesAcrossManagedRoots(
        priorManifestFiles, installedFiles, currentRunBackupRoot(),
    );
    const standInPaths = writeRetiredHookStandInsAcrossOwnedRoots(
        MANAGED_HOOK_ROOT_PATHS, registeredRetiredPaths,
    );
    reportRetiredHookStandIns(MANAGED_HOOK_ROOT_PATHS, standInPaths);
    const didRunMoveContent = retiredSkillMovedCount + staleOutcome.prunedCount + claudeOnlyWithdrawnCount > 0;
    retainNewestRunBackupOnly(currentRunBackupRoot(), didRunMoveContent);
    return { ...staleOutcome, standInPaths };
}

/**
 * Copy the package into ~/.claude, merge hook groups into settings.json, and
 * write the manifest record the uninstall purge and the next run's prune read.
 *
 * Three booleans steer the run and answer different questions. `isFullInstall`
 * answers "should this run do work?" and gates the prunes. `didPruneRun` answers
 * "did the prunes start?" and gates the prune call itself. `didPruneFinish`
 * answers "may this run forget a record?" and gates both manifest keys: only a run
 * whose prunes read the prior record all the way through may replace a key
 * wholesale, because wholesale replacement is what makes the next diff mean "the
 * package stopped shipping this". A scoped install, a full install holding its
 * prunes behind an unresolved dependency group, and a run whose prune step throws
 * each merge their record with the prior one, so every path and skill name stays
 * available to a later prune and to uninstall.
 *
 * @param {string[]|null} selectedGroups The `--only` group names, or null for a full install.
 * @param {{isUpdateRefresh?: boolean, isDowngradeAllowed?: boolean}} [options] Run options; `isUpdateRefresh` labels the run as an update in the log, and `isDowngradeAllowed` lets a lower version replace a newer install.
 * @returns {void}
 */
function install(selectedGroups, options = {}) {
    holdInstallLock(CLAUDE_HOME);
    const refusal = options.isDowngradeAllowed
        ? null
        : olderPackageRefusal({
            packageName: PACKAGE_NAME,
            packageVersion: PACKAGE_VERSION,
            manifestFilePath: MANIFEST_FILE,
        });
    if (refusal) {
        console.error(refusal);
        process.exit(1);
    }
    let plan;
    try {
        plan = buildInstallPlan({
            packageRoot: PACKAGE_ROOT,
            managedRoot: CLAUDE_HOME,
            manifestFilePath: MANIFEST_FILE,
            targetIdentity: INSTALL_TARGET_IDENTITY,
            selectedGroups,
            isUpdateRefresh: Boolean(options.isUpdateRefresh),
            installGroups: INSTALL_GROUPS,
            collectSourceConflicts: collectPackageSourceConflicts,
            detectPythonCommand: detectPython,
            packageName: PACKAGE_NAME,
        });
    } catch (preflightError) {
        if (preflightError instanceof InstallPlanPreflightError) {
            console.error(preflightError.message);
            process.exit(1);
        }
        throw preflightError;
    }
    executeInstallPlan(plan);
}

/**
 * List the profile settings paths that get the open tasks and closing question round Stop gates.
 *
 * Only an install into the main ~/.claude does this, because each gate entry
 * names a hook script in the main home.
 *
 * @param {string} mainSettingsPath
 * @returns {string[]}
 */
function profileSettingsPathsForStopGate(mainSettingsPath) {
    if (!pathsAreEquivalent(CLAUDE_HOME, join(homedir(), '.claude'))) return [];
    return otherProfileSettingsPaths({ homeDirectory: homedir(), environment: process.env, mainSettingsPath });
}

/**
 * Return the profile settings the gate step can parse, and add an Action needed line for each one it cannot.
 *
 * @param {string} mainSettingsPath
 * @returns {string[]}
 */
function readableProfileSettingsPathsForStopGate(mainSettingsPath) {
    const { allReadablePaths, allUnreadable } = splitUnreadableProfileSettings(
        profileSettingsPathsForStopGate(mainSettingsPath),
    );
    for (const { settingsPath, reason } of allUnreadable) {
        const actionLine = `Profile settings: ${settingsPath} was left unchanged because it is not valid JSON (${reason}).`
            + ' Fix the file and run the install again to add the open tasks and closing question round Stop gates there.';
        console.warn(`  ${actionLine}`);
        allActionNeededLines.push(actionLine);
    }
    return allReadablePaths;
}

/**
 * Return the profile settings the uninstall removes the gates from, or the reason it must stop first.
 *
 * A profile file that does not parse and may still hold a gate stops the
 * uninstall before it changes anything. The manifest then stays, so running
 * --uninstall again after fixing the file removes the gates. A file that does
 * not parse and names neither gate has nothing to remove and is left as
 * it is.
 *
 * @param {string} mainSettingsPath
 * @returns {{ allReadablePaths: string[], blockingReason: string|null }}
 */
function profileSettingsPathsForGateRemoval(mainSettingsPath) {
    const { allReadablePaths, allUnreadable } = splitUnreadableProfileSettings(
        profileSettingsPathsForStopGate(mainSettingsPath),
    );
    const allHoldingGate = allUnreadable.filter(
        ({ settingsPath }) => unparsedSettingsMayHoldGate(settingsPath, CLAUDE_HOME),
    );
    if (allHoldingGate.length === 0) return { allReadablePaths, blockingReason: null };
    const fileLines = allHoldingGate.map(({ settingsPath, reason }) => `  ${settingsPath}: not valid JSON (${reason})`);
    const blockingReason = [
        'ERROR: uninstall stopped before changing anything. These profile settings files still name the open tasks or closing question round Stop gate, and they are not valid JSON, so the gates cannot be removed from them:',
        ...fileLines,
        'Fix each file and run --uninstall again.',
    ].join('\n');
    return { allReadablePaths, blockingReason };
}

function executeInstallPlan(plan) {
    const faultPhase = resolveFaultPhaseFromEnvironment(process.env);
    const snapshot = capturePriorInstallSnapshot({
        managedRoot: CLAUDE_HOME,
        manifestFilePath: MANIFEST_FILE,
        settingsPath: plan.settingsPath,
        additionalSettingsPaths: [
            CODEX_HOOKS_CONFIGURATION_PATH,
            join(INSTALL_ROOT_RESOLUTION.antigravityConfigDirectory, ANTIGRAVITY_HOOKS_FILE_NAME),
            ...profileSettingsPathsForStopGate(plan.settingsPath),
        ],
        priorManifestFiles: [
            ...(plan.priorManifest.files || []),
            join(INSTALL_ROOT_RESOLUTION.codexHomeDirectory, 'AGENTS.md'),
            join(dirname(INSTALL_ROOT_RESOLUTION.antigravityConfigDirectory), 'AGENTS.md'),
            join(dirname(INSTALL_ROOT_RESOLUTION.antigravityConfigDirectory), 'settings.json'),
            join(INSTALL_ROOT_RESOLUTION.grokHomeDirectory, 'AGENTS.md'),
            ...codexSolSettingSnapshotPaths(INSTALL_ROOT_RESOLUTION.codexHomeDirectory),
            codexSolPromptPath(INSTALL_ROOT_RESOLUTION.codexHomeDirectory),
            join(INSTALL_ROOT_RESOLUTION.codexHomeDirectory, SOL_PROMPT_FILE_NAME),
            join(CLAUDE_HOME, CLAUDE_PSTACK_SHEET_NAME),
        ],
        journalParentDirectory: join(CLAUDE_HOME, TRANSACTION_JOURNAL_DIRECTORY_NAME),
    });

    try {
        runWithInstallTransaction({
            snapshot,
            faultPhase,
            runMutations: ({ throwIfFault, syncWrittenPaths, releaseGlobalHooksPath }) => {
                executeInstallPlanMutations(plan, { throwIfFault, syncWrittenPaths, releaseGlobalHooksPath });
            },
        });
    } catch (mutationError) {
        if (mutationError instanceof InstallTransactionFaultError) {
            console.error(
                `ERROR: install aborted at ${mutationError.phase}; prior installation restored.`,
            );
            process.exit(1);
        }
        const message = mutationError instanceof Error
            ? mutationError.message
            : String(mutationError);
        console.error(`ERROR: install failed (${message}); prior installation restored.`);
        process.exit(1);
    }
}

function executeInstallPlanMutations(plan, transactionHelpers) {
    const { throwIfFault, syncWrittenPaths, releaseGlobalHooksPath } = transactionHelpers;
    const priorSettingsHookCommands = [
        ...settingsHookCommandsAtPath(join(CLAUDE_HOME, SETTINGS_FILE_NAME)),
        ...settingsHookCommandsAtPath(CODEX_HOOKS_CONFIGURATION_PATH),
    ];
    const selectedGroups = plan.selectedGroups;
    const priorManifestFiles = plan.priorManifest.files;
    const priorManifestSkills = plan.priorManifest.skills;
    const isUpdateRefresh = plan.isUpdateRefresh;
    const pythonCommand = plan.pythonCommand;

    if (isUpdateRefresh) {
        const installScope = selectedGroups ? `groups: ${selectedGroups.join(', ')}` : 'full';
        console.log(`${PACKAGE_NAME}: --update — re-running ${installScope} install into ${CLAUDE_HOME}\n`);
    }
    const groupLabel = selectedGroups ? `groups: ${selectedGroups.join(', ')}` : 'all';
    console.log(`\nInstalling ${PACKAGE_NAME} (${groupLabel})...\n`);
    console.log(`  Python: ${pythonCommand}`);
    const shadowingGlobal = findShadowingGlobalInstall({
        packageName: PACKAGE_NAME,
        packageRoot: PACKAGE_ROOT,
        packageVersion: PACKAGE_VERSION,
    });
    if (shadowingGlobal) {
        const shadowAdvice = shadowingGlobalAdvice(PACKAGE_NAME, shadowingGlobal, PACKAGE_VERSION);
        console.warn(`  Warning: ${shadowAdvice}`);
        allActionNeededLines.push(shadowAdvice);
    }
    mkdirSync(CLAUDE_HOME, { recursive: true });
    const publishedPointerPaths = publishManagedLookupPointers();

    const activeGroups = selectedGroups
        ? selectedGroups.map(groupName => ({ groupName, ...INSTALL_GROUPS[groupName] }))
        : Object.entries(INSTALL_GROUPS).map(([groupName, group]) => ({ groupName, ...group }));

    const allowedSkills = selectedGroups
        ? new Set(activeGroups.flatMap(group => group.skills || []))
        : null;
    const allowedDirectories = selectedGroups
        ? new Set(activeGroups.flatMap(group => group.includeDirectories || []))
        : null;
    const shouldInstallAllHooks = selectedGroups
        ? activeGroups.some(group => group.includeAllHooks)
        : true;
    const allowedHookFiles = selectedGroups
        ? new Set(activeGroups.flatMap(group => group.includeHookFiles || []))
        : null;
    const allowedRules = selectedGroups
        ? new Set(activeGroups.flatMap(group => group.includeRules || []))
        : null;

    const dependencyRoots = [...new Set(
        activeGroups.filter(group => group.packageRoot).map(group => group.packageRoot)
    )];
    const builtinGroupsActive = activeGroups.some(group => !group.packageRoot);
    const allSourceRoots = [
        ...(builtinGroupsActive ? [PACKAGE_ROOT] : []),
        ...dependencyRoots,
    ];

    const allInstalledFiles = [];
    const allCodexGuidancePaths = [];
    const allUserOwnedPreferencePaths = new Set();
    const summary = {};
    for (const directory of CONTENT_DIRECTORIES) {
        const hasFullAccess = !allowedDirectories || allowedDirectories.has(directory);
        const hasPartialRules = directory === 'rules' && allowedRules && allowedRules.size > 0;
        if (!hasFullAccess && !hasPartialRules) continue;
        for (const sourceRoot of allSourceRoots) {
            const sourceDir = join(sourceRoot, directory);
            if (!existsSync(sourceDir)) continue;
            const destDir = join(CLAUDE_HOME, directory);
            if (hasFullAccess) {
                const stats = copyTree(sourceDir, destDir, directory === 'rules'
                    ? { excludeFileNames: [SUBAGENT_MODEL_POLICY_FILE_NAME] }
                    : {});
                if (!summary[directory]) {
                    summary[directory] = stats;
                } else {
                    summary[directory].created += stats.created;
                    summary[directory].updated += stats.updated;
                    summary[directory].paths.push(...stats.paths);
                }
                allInstalledFiles.push(...stats.paths);
            } else if (hasPartialRules) {
                let rulesCreated = 0;
                let rulesUpdated = 0;
                for (const ruleFile of allowedRules) {
                    const sourcePath = join(sourceDir, ruleFile);
                    if (!existsSync(sourcePath) || ruleFile === SUBAGENT_MODEL_POLICY_FILE_NAME) continue;
                    const destPath = join(destDir, ruleFile);
                    mkdirSync(dirname(destPath), { recursive: true });
                    const existed = existsSync(destPath);
                    copyFileWhenDifferent(sourcePath, destPath);
                    allInstalledFiles.push(destPath);
                    if (existed) { rulesUpdated++; } else { rulesCreated++; }
                    console.log(`  ${existed ? '\u21bb' : '\u2713'} ${join(directory, ruleFile)} (${existed ? 'updated' : 'new'})`);
                }
                if (!summary[directory]) {
                    summary[directory] = { created: rulesCreated, updated: rulesUpdated, paths: [] };
                } else {
                    summary[directory].created += rulesCreated;
                    summary[directory].updated += rulesUpdated;
                }
            }
        }
    }
    const shouldCopyAgents = !allowedDirectories
        || allowedDirectories.has(MANAGED_AGENTS_DIRECTORY_NAME);
    if (shouldCopyAgents) {
        for (const sourceRoot of allSourceRoots) {
            const agentsSource = resolvePackageManagedDirectory(
                sourceRoot,
                MANAGED_AGENTS_DIRECTORY_NAME,
            );
            if (!existsSync(agentsSource)) continue;
            const agentsDestination = INSTALL_ROOT_RESOLUTION.agentsLookupDirectory;
            const stats = copyTree(agentsSource, agentsDestination, {
                preserveExistingFileNames: ['poteto-agent.md'],
            });
            if (!summary[MANAGED_AGENTS_DIRECTORY_NAME]) {
                summary[MANAGED_AGENTS_DIRECTORY_NAME] = stats;
            } else {
                summary[MANAGED_AGENTS_DIRECTORY_NAME].created += stats.created;
                summary[MANAGED_AGENTS_DIRECTORY_NAME].updated += stats.updated;
                summary[MANAGED_AGENTS_DIRECTORY_NAME].paths.push(...stats.paths);
            }
            allInstalledFiles.push(...stats.paths);
        }
    }
    const shouldCopyScripts = !allowedDirectories
        || allowedDirectories.has(MANAGED_SCRIPTS_DIRECTORY_NAME);
    if (shouldCopyScripts) {
        for (const sourceRoot of allSourceRoots) {
            const scriptsSource = resolvePackageManagedDirectory(
                sourceRoot,
                MANAGED_SCRIPTS_DIRECTORY_NAME,
            );
            if (!existsSync(scriptsSource)) continue;
            const scriptsDestination = INSTALL_ROOT_RESOLUTION.scriptsLookupDirectory;
            const stats = copyTree(scriptsSource, scriptsDestination);
            if (!summary[MANAGED_SCRIPTS_DIRECTORY_NAME]) {
                summary[MANAGED_SCRIPTS_DIRECTORY_NAME] = stats;
            } else {
                summary[MANAGED_SCRIPTS_DIRECTORY_NAME].created += stats.created;
                summary[MANAGED_SCRIPTS_DIRECTORY_NAME].updated += stats.updated;
                summary[MANAGED_SCRIPTS_DIRECTORY_NAME].paths.push(...stats.paths);
            }
            allInstalledFiles.push(...stats.paths);
        }
    }
    const shouldInstallCodexRules = !selectedGroups
        || activeGroups.some((eachGroup) => eachGroup.includeCodexRules);
    if (shouldInstallCodexRules) {
        const sourceDirectory = join(PACKAGE_ROOT, CODEX_RULES_PACKAGE_DIRECTORY_NAME);
        if (existsSync(sourceDirectory)) {
            const destinationDirectory = INSTALL_ROOT_RESOLUTION.codexRulesInstallDirectory;
            const stats = copyTree(sourceDirectory, destinationDirectory);
            summary.codexRules = stats;
            allInstalledFiles.push(...stats.paths);
        }
    }
    const shouldSeedSubagentModelPolicy = !selectedGroups
        || activeGroups.some((eachGroup) => (eachGroup.includeDirectories || []).includes('rules'));
    if (shouldSeedSubagentModelPolicy) {
        const seededPolicyPath = seedSubagentModelPolicy();
        if (seededPolicyPath) {
            allInstalledFiles.push(seededPolicyPath);
            allUserOwnedPreferencePaths.add(seededPolicyPath);
        }
        syncWrittenPaths(allInstalledFiles);
    }
    let skillsCreated = 0;
    let skillsUpdated = 0;
    const skillPaths = [];
    const installedSkillNames = new Set();
    const copiedSkillNames = new Set();
    const harnessSkillMirrorDecisions = [];
    let claudeOnlyWithdrawnCount = 0;
    for (const sourceRoot of allSourceRoots) {
        const skillsSource = resolvePackageManagedDirectory(
            sourceRoot,
            MANAGED_SKILLS_DIRECTORY_NAME,
        );
        if (!existsSync(skillsSource)) continue;
        const skillDirs = readdirSync(skillsSource, { withFileTypes: true }).filter(entry => entry.isDirectory());
        for (const skillDir of skillDirs) {
            if (allowedSkills && !allowedSkills.has(skillDir.name) && !SHARED_SKILL_DIRECTORIES.has(skillDir.name)) continue;
            const skillSourceDirectory = join(skillsSource, skillDir.name);
            const skillDestinationDirectory = join(INSTALL_ROOT_RESOLUTION.skillsInstallDirectory, skillDir.name);
            const skillLookupPath = join(INSTALL_ROOT_RESOLUTION.skillsLookupDirectory, skillDir.name);
            const destinationIsLink = lstatSync(skillDestinationDirectory, { throwIfNoEntry: false })?.isSymbolicLink();
            if (isLinkToOtherDirectory(skillLookupPath, skillDestinationDirectory) || destinationIsLink) {
                console.log(`  = ${join(MANAGED_SKILLS_DIRECTORY_NAME, skillDir.name)} (linked skill left in place)`);
                copiedSkillNames.add(skillDir.name);
                if (!destinationIsLink) allInstalledFiles.push(...collectFiles(skillDestinationDirectory));
                continue;
            }
            const mirrorTargets = resolveSkillMirrorTargets(
                skillSourceDirectory,
                skillDir.name,
                INSTALL_ROOT_RESOLUTION,
            );
            if (mirrorTargets.withdrawFromAgentsHome) {
                claudeOnlyWithdrawnCount += withdrawSkillFromAgentsHome(skillLookupPath, skillDestinationDirectory);
            }
            const stats = copyTree(skillSourceDirectory, mirrorTargets.copyDestination);
            skillsCreated += stats.created;
            skillsUpdated += stats.updated;
            skillPaths.push(...stats.paths);
            copiedSkillNames.add(skillDir.name);
            harnessSkillMirrorDecisions.push({
                skillName: skillDir.name,
                skillLookupPath,
                codexLinkPath: mirrorTargets.codexLinkPath,
                includeInAntigravityManifest: mirrorTargets.includeInAntigravityManifest,
            });
            if (existsSync(join(skillSourceDirectory, SKILL_MANIFEST_FILENAME))) {
                installedSkillNames.add(skillDir.name);
            }
        }
    }
    summary.skills = { created: skillsCreated, updated: skillsUpdated, pruned: 0, paths: skillPaths };
    allInstalledFiles.push(...skillPaths);
    if (!selectedGroups) {
        summary.retiredSessionContinuity = {
            changedPaths: removeRetiredSessionContinuityHooks(),
        };
        const retiredPstack = removeRetiredPstackInstallation(INSTALL_ROOT_RESOLUTION);
        summary.retiredPstackStore = retiredPstack;
        for (const pointerPath of retiredPstack.removedPointerPaths) {
            console.log(`  Pstack: retired pointer removed from ${pointerPath}`);
        }
        if (retiredPstack.removedStorePath) {
            console.log(`  Pstack: retired release store removed from ${retiredPstack.removedStorePath}`);
        }
    }
    const shouldRefreshCodexGuidance = !selectedGroups
        || (builtinGroupsActive && allowedDirectories?.has('rules'));
    const packageGuidanceText = shouldRefreshCodexGuidance
        ? readFileSync(join(PACKAGE_ROOT, 'AGENTS.md'), 'utf8')
        : '';
    const codexRules = shouldRefreshCodexGuidance
        ? renderCodexRuleGuidance(join(PACKAGE_ROOT, 'rules'), join(CLAUDE_HOME, 'rules'), {
            codexHome: INSTALL_ROOT_RESOLUTION.codexHomeDirectory,
            shouldWriteQuestionBlock: !selectedGroups,
        })
        : '';
    const codexGuidanceText = shouldRefreshCodexGuidance
        ? `${packageGuidanceText.trimEnd()}\n\n${codexRules}\n`
        : '';
    const allPackageGuidancePaths = [join(CLAUDE_HOME, 'AGENTS.md'), join(AGENTS_HOME, 'AGENTS.md')];
    if (!selectedGroups) {
        const cursorGuidanceHooksPath = writeCursorAgentsGuidanceHooks({
            cursorDirectory: INSTALL_ROOT_RESOLUTION.cursorInstallDirectory,
            hooksDirectory: INSTALL_ROOT_RESOLUTION.hooksInstallDirectory,
            guidancePath: join(AGENTS_HOME, 'AGENTS.md'),
            pythonCommand,
            formatPathArgument: commandArgumentFromPath,
        });
        if (cursorGuidanceHooksPath) {
            console.log(`  \u2713 ${cursorGuidanceHooksPath} (Cursor agents guidance and open tasks hooks)`);
        }
    }
    if (!selectedGroups && shouldInstallMarketplacePlugin(PSTACK_PLUGIN_SPEC)) {
        const pstackPlugin = installPstackPluginForHosts();
        summary.pstackPlugin = pstackPlugin;
        summary.claudePstackModels = seedClaudePstackModels(CLAUDE_HOME);
        if (summary.claudePstackModels) {
            allInstalledFiles.push(summary.claudePstackModels);
            allUserOwnedPreferencePaths.add(summary.claudePstackModels);
            console.log(`  \u2713 ${summary.claudePstackModels} (pstack model sheet)`);
        }
        if (pstackPlugin.hosts.some(host => host.host === 'codex' && host.status === 'installed')) {
            summary.codexPstackModels = seedCodexPstackModels(
                INSTALL_ROOT_RESOLUTION.codexHomeDirectory,
            );
            if (summary.codexPstackModels) {
                allInstalledFiles.push(...summary.codexPstackModels);
                for (const eachPath of summary.codexPstackModels) {
                    allUserOwnedPreferencePaths.add(eachPath);
                }
            }
            const codexGuidancePath = writeCodexAgentsGuidance(
                INSTALL_ROOT_RESOLUTION.codexHomeDirectory,
                codexGuidanceText,
                allPackageGuidancePaths,
            );
            if (codexGuidancePath) {
                console.log(`  \u2713 ${codexGuidancePath} (Codex package guidance)`);
            }
        }
        printPluginHostOutcomes([PSTACK_PLUGIN_SPEC], pstackPlugin);
    }
    if (!selectedGroups && shouldInstallMarketplacePlugin(DEEPSTACK_PLUGIN_SPEC)) {
        const deepStackPlugin = installDeepStackForHosts({
            claudeRoot: CLAUDE_HOME,
            codexHome: INSTALL_ROOT_RESOLUTION.codexHomeDirectory,
            cursorDirectory: INSTALL_ROOT_RESOLUTION.cursorInstallDirectory,
            formatPathArgument: commandArgumentFromPath,
        });
        summary.deepStackPlugin = deepStackPlugin;
        printPluginHostOutcomes([DEEPSTACK_PLUGIN_SPEC], deepStackPlugin);
        const cursorOutcome = deepStackPlugin.cursor;
        console.log(cursorOutcome.warning
            ? `  DeepStack (cursor): ${cursorOutcome.status} — ${cursorOutcome.warning}`
            : `  DeepStack (cursor): ${cursorOutcome.status}`);
        if (cursorOutcome.status === 'failed') {
            allActionNeededLines.push(`DeepStack (cursor): failed — ${cursorOutcome.warning}`);
        }
    }
    if (!selectedGroups && shouldInstallMarketplacePlugin(PELE_PACKAGE_SPEC)) {
        const pelePackage = installPelePackage({ installDirectory: peleInstallDirectory(CLAUDE_HOME) });
        summary.pelePackage = pelePackage;
        const peleVersionText = pelePackage.installedVersion ? ` ${pelePackage.installedVersion}` : '';
        const peleLine = pelePackage.warning
            ? `Pele${peleVersionText}: ${pelePackage.status} — ${pelePackage.warning}`
            : `Pele${peleVersionText}: ${pelePackage.status}`;
        console.log(`  ${peleLine}`);
        if (pelePackage.status === 'failed') allActionNeededLines.push(peleLine);
    }
    if (!selectedGroups) {
        const retiredCursorHooksPath = removeRetiredCursorFirstTaskHook(
            INSTALL_ROOT_RESOLUTION.cursorInstallDirectory,
        );
        if (retiredCursorHooksPath) {
            console.log(`  Retired first-task hook removed from ${retiredCursorHooksPath}`);
        }
        summary.retiredPlugins = removeAndReportRetiredPlugins(ALL_RETIRED_PLUGIN_SPECS);
    }
    const allModsFrameworkPluginSpecs = modsFrameworkPluginSpecs();
    if (!selectedGroups && allModsFrameworkPluginSpecs.length > 0) {
        const modsFrameworkPlugins = installMarketplacePlugins(allModsFrameworkPluginSpecs, {
            claudeRoot: CLAUDE_HOME,
        });
        summary.modsFrameworkPlugins = modsFrameworkPlugins;
        printPluginHostOutcomes(allModsFrameworkPluginSpecs, modsFrameworkPlugins);
        const allReplacedSpecs = replacedSpecsToRemove(
            ALL_REPLACED_PLUGIN_SPECS, allModsFrameworkPluginSpecs, modsFrameworkPlugins,
        );
        carryReplacedPluginOptions(CLAUDE_HOME, allReplacedSpecs);
        summary.replacedPlugins = removeAndReportRetiredPlugins(allReplacedSpecs);
    }
    if (!selectedGroups && shouldInstallMarketplacePlugin(SESSION_STRIP_PLUGIN_SPEC)) {
        const settingsPath = join(CLAUDE_HOME, SETTINGS_FILE_NAME);
        const isAutoUpdateOff = isMarketplaceAutoUpdateOff(SESSION_STRIP_PLUGIN_SPEC, settingsPath);
        const sessionStripPlugin = installMarketplacePlugins([SESSION_STRIP_PLUGIN_SPEC], {
            claudeRoot: CLAUDE_HOME,
        });
        summary.sessionStripPlugin = sessionStripPlugin;
        printPluginHostOutcomes([SESSION_STRIP_PLUGIN_SPEC], sessionStripPlugin);
        if (isAutoUpdateOff || sessionStripPlugin.status === 'installed') {
            const { addedKeys } = writeMarketplaceAutoUpdate(
                SESSION_STRIP_PLUGIN_SPEC,
                settingsPath,
                !isAutoUpdateOff,
            );
            if (addedKeys.length > 0) {
                const outcomeLabel = isAutoUpdateOff ? 'plugin auto-update kept off' : 'plugin auto-update';
                console.log(`  \u2713 ${settingsPath} (${outcomeLabel}: ${addedKeys.join(', ')})`);
            }
        }
        const antigravitySessionStrip = installAntigravitySessionStripPlugin({
            antigravityConfigDirectory: INSTALL_ROOT_RESOLUTION.antigravityConfigDirectory,
            claudeHomeDirectory: CLAUDE_HOME,
            packageRoot: PACKAGE_ROOT,
        });
        summary.antigravitySessionStrip = antigravitySessionStrip;
        if (antigravitySessionStrip.installed) {
            console.log(`  \u2713 ${antigravitySessionStrip.targetDirectory} (Antigravity session-strip plugin)`);
        } else if (antigravitySessionStrip.repositoryRoot) {
            console.warn(`  ! Antigravity session-strip plugin installer failed: ${antigravitySessionStrip.failure}`);
        }
    }
    if (!selectedGroups && shouldInstallMarketplacePlugin(SECURITY_GUIDANCE_PLUGIN_SPEC)) {
        const securityGuidancePlugin = installMarketplacePlugins([SECURITY_GUIDANCE_PLUGIN_SPEC], {
            claudeRoot: CLAUDE_HOME,
        });
        summary.securityGuidancePlugin = securityGuidancePlugin;
        printPluginHostOutcomes([SECURITY_GUIDANCE_PLUGIN_SPEC], securityGuidancePlugin);
    }
    if (!selectedGroups && shouldInstallMarketplacePlugin(IBELICK_SKILLS_PLUGIN_SPEC)) {
        const ibelickSkillsPlugin = installMarketplacePlugins([IBELICK_SKILLS_PLUGIN_SPEC], {
            claudeRoot: CLAUDE_HOME,
            codexHome: INSTALL_ROOT_RESOLUTION.codexHomeDirectory,
        });
        summary.ibelickSkillsPlugin = ibelickSkillsPlugin;
        printPluginHostOutcomes([IBELICK_SKILLS_PLUGIN_SPEC], ibelickSkillsPlugin);
    }
    if (shouldRefreshCodexGuidance) {
        const packageGuidancePath = writeCodexPackageGuidance(
            INSTALL_ROOT_RESOLUTION.codexHomeDirectory,
            codexGuidanceText,
            allPackageGuidancePaths,
        );
        if (packageGuidancePath) {
            allCodexGuidancePaths.push(packageGuidancePath);
            console.log(`  \u2713 ${packageGuidancePath} (Codex package guidance)`);
        }
        const antigravityGuidancePath = writeCodexPackageGuidance(
            dirname(INSTALL_ROOT_RESOLUTION.antigravityConfigDirectory),
            `${packageGuidanceText.trimEnd()}\n\n${renderCodexRuleGuidance(join(PACKAGE_ROOT, 'rules'), join(CLAUDE_HOME, 'rules'))}\n`,
            allPackageGuidancePaths,
        );
        if (antigravityGuidancePath) {
            allCodexGuidancePaths.push(antigravityGuidancePath);
            console.log(`  \u2713 ${antigravityGuidancePath} (Antigravity package guidance)`);
        }
        const geminiSettingsPath = writeGeminiContextFileName(
            dirname(INSTALL_ROOT_RESOLUTION.antigravityConfigDirectory),
        );
        if (geminiSettingsPath) {
            allCodexGuidancePaths.push(geminiSettingsPath);
            console.log(`  \u2713 ${geminiSettingsPath} (Gemini CLI AGENTS.md loader)`);
        }
        const grokGuidancePath = writeCodexPackageGuidance(
            INSTALL_ROOT_RESOLUTION.grokHomeDirectory,
            packageGuidanceText,
            allPackageGuidancePaths,
        );
        if (grokGuidancePath) {
            allCodexGuidancePaths.push(grokGuidancePath);
            console.log(`  \u2713 ${grokGuidancePath} (Grok package guidance)`);
        }
    }
    if (!selectedGroups) {
        removeCodexDeepenGuidance(INSTALL_ROOT_RESOLUTION.codexHomeDirectory);
        const questionGuidancePath = writeCodexQuestionGuidance(
            INSTALL_ROOT_RESOLUTION.codexHomeDirectory,
            readFileSync(join(PACKAGE_ROOT, 'rules', 'question-presentation.md'), 'utf8'),
        );
        if (questionGuidancePath) allCodexGuidancePaths.push(questionGuidancePath);
        const solPromptPath = installCodexSolPrompt(
            INSTALL_ROOT_RESOLUTION.codexHomeDirectory,
            join(PACKAGE_ROOT, SOL_PROMPT_DIRECTORY_NAME, SOL_PROMPT_FILE_NAME),
        );
        if (solPromptPath) allCodexGuidancePaths.push(solPromptPath);
        const solSettingPath = writeCodexSolSetting(
            INSTALL_ROOT_RESOLUTION.codexHomeDirectory,
            codexSolPromptPath(INSTALL_ROOT_RESOLUTION.codexHomeDirectory),
        );
        if (solSettingPath) {
            allCodexGuidancePaths.push(solSettingPath);
            console.log(`  \u2713 ${solSettingPath} (Codex trimmed Sol prompt setting)`);
        }
        const dedupedCodexSkills = writeCodexSkillDedup(
            INSTALL_ROOT_RESOLUTION.codexHomeDirectory,
            AGENTS_HOME,
        );
        if (dedupedCodexSkills) {
            allCodexGuidancePaths.push(dedupedCodexSkills.configPath);
            console.log(`  \u2713 ${dedupedCodexSkills.configPath} (Codex duplicate skills disabled: ${dedupedCodexSkills.disabledCount})`);
        }
    }
    syncWrittenPaths([...allInstalledFiles, ...allCodexGuidancePaths, ...publishedPointerPaths]);
    throwIfFault(FAULT_PHASES.AFTER_FILE_STAGING);
    throwIfFault(FAULT_PHASES.BEFORE_DURABLE_PROMOTION);
    const shouldInstallAnyHooks = shouldInstallAllHooks || (allowedHookFiles && allowedHookFiles.size > 0);
    if (shouldInstallAnyHooks) {
        const hooksDestination = join(CLAUDE_HOME, MANAGED_HOOKS_DIRECTORY_NAME);
        const nativeHookBinary = builtinGroupsActive && shouldInstallAllHooks
            ? installNativeHookBinary(PACKAGE_ROOT, hooksDestination)
            : null;
        if (nativeHookBinary) {
            allInstalledFiles.push(nativeHookBinary.path);
            syncWrittenPaths([nativeHookBinary.path]);
        }
        let totalHooksCreated = 0;
        let totalHooksUpdated = 0;
        let totalHookGroups = 0;
        let totalCodexHookGroups = 0;
        for (const sourceRoot of allSourceRoots) {
            const hooksSource = resolvePackageManagedDirectory(
                sourceRoot,
                MANAGED_HOOKS_DIRECTORY_NAME,
            );
            if (!existsSync(hooksSource)) continue;
            const filesToCopy = collectFiles(hooksSource)
                .filter(file => !file.endsWith('hooks.json'))
                .filter(file => {
                    if (shouldInstallAllHooks) return true;
                    const relativePath = relative(hooksSource, file).replace(/\\/g, '/');
                    return allowedHookFiles.has(relativePath);
                });
            for (const sourceFile of filesToCopy) {
                const relativePath = relative(hooksSource, sourceFile);
                const destFile = join(hooksDestination, relativePath);
                mkdirSync(dirname(destFile), { recursive: true });
                const existed = existsSync(destFile);
                copyFileWhenDifferent(sourceFile, destFile);
                allInstalledFiles.push(destFile);
                if (existed) { totalHooksUpdated++; } else { totalHooksCreated++; }
            }
            const sourceNativeHookBinary = sourceRoot === PACKAGE_ROOT ? nativeHookBinary : null;
            const groupCount = mergeHooks(sourceRoot, pythonCommand, sourceNativeHookBinary);
            totalHookGroups += groupCount;
            totalCodexHookGroups += mergeCodexHooks(sourceRoot, pythonCommand, sourceNativeHookBinary);
        }
        if (nativeHookBinary) {
            spawn(nativeHookBinary.path, ['retire'], { detached: true, stdio: 'ignore', windowsHide: true })
                .on('error', error => console.warn(`  The running hook program was not handed over (${error.message}).`))
                .unref();
        }
        const useDaemonHooks = process.env.CDE_HOOKS_DAEMON !== '0' && Boolean(nativeHookBinary?.path);
        const antigravityPythonCommand = process.platform === 'win32'
            ? pythonCommand.replace(/python(\.exe)?("?)$/i, (match, ext = '', quote = '') => {
                const candidate = `${pythonCommand.slice(0, -match.length)}pythonw${ext}${quote}`;
                return existsSync(candidate.replace(/^"(.*)"$/, '$1')) ? `pythonw${ext}${quote}` : match;
            })
            : pythonCommand;
        if (!selectedGroups) {
            const antigravityHooksPath = writeAntigravityHooks({
                antigravityConfigDirectory: INSTALL_ROOT_RESOLUTION.antigravityConfigDirectory,
                scriptsDirectory: INSTALL_ROOT_RESOLUTION.scriptsInstallDirectory,
                claudeHomeDirectory: CLAUDE_HOME,
                pythonCommand: antigravityPythonCommand,
                formatPathArgument: commandArgumentFromPath,
                nativeHookBinary,
                useDaemon: useDaemonHooks,
            });
            if (antigravityHooksPath) {
                console.log(`  \u2713 ${antigravityHooksPath} (Antigravity lifecycle hook bridge)`);
            }
        }
        summary.hookFiles = { created: totalHooksCreated, updated: totalHooksUpdated };
        console.log(`  Hook files: ${totalHooksCreated} new, ${totalHooksUpdated} updated`);
        summary.hookGroups = totalHookGroups;
        summary.codexHookGroups = totalCodexHookGroups;
        if (!selectedGroups) {
            if (useDaemonHooks) {
                wireDaemonHookRegistrations(nativeHookBinary);
                summary.nativeDispatchHooksRemoved = 0;
                console.log('  Hook mode: daemon wired across Claude Code, Codex, Cursor, and Antigravity');
            } else {
                summary.nativeDispatchHooksRemoved = removeNativeDispatchHookRegistrations();
                console.log(`  Hook groups: ${totalHookGroups} merged into settings.json, ${totalCodexHookGroups} merged into hooks.json`);
            }
        } else {
            console.log(`  Hook groups: ${totalHookGroups} merged into settings.json, ${totalCodexHookGroups} merged into hooks.json`);
        }
        syncWrittenPaths([...allInstalledFiles, ...allCodexGuidancePaths, ...publishedPointerPaths]);
        throwIfFault(FAULT_PHASES.AFTER_SETTINGS_WRITE);

        if (shouldInstallGitHooks()) {
            console.warn(
                '  Warning: git hook installation sets core.hooksPath globally — '
                + 'the shim runs in every git repo on this machine and chains <repo>/.githooks/<hook> in a repository that sets cde.chainRepoHooks.',
            );
            const gitHookInstallationResult = installAllGitHooks({
                claudeHomeDirectory: CLAUDE_HOME,
                nativeHookBinary,
                python: pythonFileAndPrefixArguments(pythonCommand),
            });
            summary.gitHooks = {
                shimPaths: gitHookInstallationResult.createdShimPaths,
                hooksPathConfiguration: gitHookInstallationResult.hooksPathConfigurationResult,
            };
            const hooksPathConfigurationAction = gitHookInstallationResult.hooksPathConfigurationResult.action;
            allInstalledFiles.push(...gitHookInstallationResult.createdShimPaths);
            if (hooksPathConfigurationAction === 'set') {
                console.log(`  Git hooks: configured core.hooksPath -> ${gitHookInstallationResult.gitHooksDirectory}`);
            } else if (hooksPathConfigurationAction === 'already-set') {
                console.log('  Git hooks: core.hooksPath already points to claude-dev-env, no change');
            } else {
                console.warn(`  Git hooks: ${gitHookInstallationResult.hooksPathConfigurationResult.reason}`);
            }
            console.log(`  Git hook shims: ${gitHookInstallationResult.createdShimPaths.length} files (${KNOWN_GIT_HOOK_NAMES.join(', ')})`);
        } else {
            const hooksPathOutcome = unsetGlobalGitHooksPathIfOurs();
            if (hooksPathOutcome === 'unset') {
                releaseGlobalHooksPath();
            }
            const hooksPathDescription = GIT_HOOKS_LEFT_OUT_DESCRIPTIONS[hooksPathOutcome];
            summary.gitHooks = { isLeftOut: true, hooksPathOutcome, hooksPathDescription };
            console.log(`  Git hooks: left out (${GIT_HOOKS_OPT_OUT_FLAG}); ${hooksPathDescription}`);
        }
        syncWrittenPaths([...allInstalledFiles, ...allCodexGuidancePaths, ...publishedPointerPaths]);
        throwIfFault(FAULT_PHASES.AFTER_GIT_CONFIG);
        throwIfFault(FAULT_PHASES.AFTER_LINK_PUBLICATION);

        const mypyIniInstallResult = installMypyIniForClaudeHooks({
            homeDirectory: homedir(),
            claudeHooksDirectory: join(CLAUDE_HOME, MANAGED_HOOKS_DIRECTORY_NAME),
        });
        if (mypyIniInstallResult.action === 'created') {
            allInstalledFiles.push(mypyIniInstallResult.path);
            console.log(`  ✓ ${relative(homedir(), mypyIniInstallResult.path)} (new — enables mypy to resolve config.messages imports)`);
        } else if (mypyIniInstallResult.action === 'already-configured') {
            allInstalledFiles.push(mypyIniInstallResult.path);
            console.log(`  .mypy.ini: already configured for Claude hooks`);
        } else {
            console.warn(`  WARNING: .mypy.ini exists at ${mypyIniInstallResult.path} without the expected mypy_path.`);
            console.warn(`    To enable mypy for Claude hooks, add this line under [mypy]:`);
            console.warn(`      ${mypyIniInstallResult.expectedLine}`);
        }
    } else {
        syncWrittenPaths([...allInstalledFiles, ...allCodexGuidancePaths, ...publishedPointerPaths]);
        throwIfFault(FAULT_PHASES.AFTER_SETTINGS_WRITE);
        throwIfFault(FAULT_PHASES.AFTER_GIT_CONFIG);
        throwIfFault(FAULT_PHASES.AFTER_LINK_PUBLICATION);
    }

    const permissionMerge = mergeManagedPermissions();
    summary.managedPermissions = permissionMerge;
    if (permissionMerge.removedCount > 0) {
        console.log(`  Permissions: ${permissionMerge.removedCount} retired managed rule(s) removed`);
    }
    const managedRuleCount = countManagedPermissions(permissionMerge.managedPermissions);
    if (managedRuleCount > 0) {
        console.log(
            `  Permissions: ${permissionMerge.addedCount} managed rule(s) added, `
            + `${permissionMerge.alreadyPresentCount} already present `
            + `(${managedRuleCount} package-owned)`,
        );
    }

    const settingsDefaultsMerge = mergePackageSettingsDefaults();
    if (settingsDefaultsMerge.addedKeys.length > 0) {
        console.log(`  Settings: added ${settingsDefaultsMerge.addedKeys.join(', ')}`);
    }
    const mergeOutcome = mergeProfileSettings(
        [join(CLAUDE_HOME, SETTINGS_FILE_NAME)],
        { dryRun: false, homeDirectory: homedir() },
    );
    for (const eachLine of describeProfileSettingsOutcome(mergeOutcome, false)) {
        console.log(`  Profile settings: ${eachLine}`);
    }
    pruneRetiredHookRegistrations(
        join(CLAUDE_HOME, SETTINGS_FILE_NAME),
        new Set([CLOSING_QUESTION_ROUND_HOOK_RELATIVE_PATH.join('/')]),
    );
    const allGateProfilePaths = readableProfileSettingsPathsForStopGate(join(CLAUDE_HOME, SETTINGS_FILE_NAME));
    for (const eachOutcome of addStopGatesToProfiles({
        mainSettingsPath: join(CLAUDE_HOME, SETTINGS_FILE_NAME),
        claudeHome: CLAUDE_HOME,
        allProfileSettingsPaths: allGateProfilePaths,
        homeDirectory: homedir(),
    })) {
        if (eachOutcome.additions.length > 0) {
            console.log(`  Profile settings: Stop gates added to ${eachOutcome.settingsPath}`);
        }
        if (eachOutcome.hasRetiredRemoval) {
            console.log(`  Profile settings: retired Stop gate entry removed from ${eachOutcome.settingsPath}`);
        }
    }
    for (const eachChangedPath of addReviewRecorderToProfiles({
        mainSettingsPath: join(CLAUDE_HOME, SETTINGS_FILE_NAME),
        claudeHome: CLAUDE_HOME,
        allProfileSettingsPaths: allGateProfilePaths,
        homeDirectory: homedir(),
    })) {
        console.log(`  Profile settings: review recorder added to ${eachChangedPath}`);
    }

    const agentsHubSource = join(PACKAGE_ROOT, 'AGENTS.md');
    if (existsSync(agentsHubSource)) {
        const agentsHubDest = join(AGENTS_HOME, 'AGENTS.md');
        const claudeHubDest = join(CLAUDE_HOME, 'CLAUDE.md');
        const sheetImportLine = existsSync(join(CLAUDE_HOME, CLAUDE_PSTACK_SHEET_NAME))
            ? `\n@${CLAUDE_PSTACK_SHEET_NAME}\n`
            : '';
        const guidanceText = readFileSync(agentsHubSource, 'utf8');
        const claudeHubText = `${guidanceText.trimEnd()}\n${sheetImportLine}`;
        const allHubWrites = [
            { destPath: agentsHubDest, text: guidanceText, label: 'AGENTS.md', role: 'shared guidance' },
            { destPath: claudeHubDest, text: claudeHubText, label: 'CLAUDE.md', role: 'hub' },
        ];
        mkdirSync(AGENTS_HOME, { recursive: true });
        for (const eachHubWrite of allHubWrites) {
            const backupPath = backupHubBeforeOverwrite(eachHubWrite.destPath, eachHubWrite.text, eachHubWrite.label);
            if (backupPath) {
                console.log(
                    `  \u21bb ${relative(CLAUDE_HOME, backupPath)} (previous ${eachHubWrite.label} preserved)`
                );
            }
            writeFileSync(eachHubWrite.destPath, eachHubWrite.text);
            allInstalledFiles.push(eachHubWrite.destPath);
            console.log(`  \u2713 ${eachHubWrite.destPath} (${eachHubWrite.role})`);
        }
    }
    const isFullInstall = !selectedGroups;
    const didPruneRun = isFullInstall && UNRESOLVED_DEPENDENCY_NAMES.length === 0;
    let failedPrunePaths = [];
    let stalePrunedTotal = 0;
    if (isFullInstall && !didPruneRun) {
        console.log(
            `  Skipping retired-skill and stale-file prune — unresolved dependency group(s): ${UNRESOLVED_DEPENDENCY_NAMES.join(', ')}. `
            + 'A skill that migrated to a dependency package would look retired and its files would look stale, so both prunes are held until every dependency resolves.',
        );
    }
    let didPruneFinish = false;
    if (didPruneRun) {
        try {
            const prunes = runFullInstallPrunes(
                copiedSkillNames,
                priorManifestSkills,
                priorManifestFiles,
                allInstalledFiles,
                priorSettingsHookCommands,
                claudeOnlyWithdrawnCount,
            );
            summary.skills.pruned = prunes.skillsPrunedCount;
            stalePrunedTotal = prunes.prunedCount;
            failedPrunePaths = prunes.failedPaths;
            allInstalledFiles.push(...prunes.standInPaths);
            didPruneFinish = true;
        } catch (pruneError) {
            console.warn(
                `  Warning: the prune step ended early (${pruneError.message}) — this run merges its manifest record with the prior one, so a later full install still names every file.`,
            );
        }
    }
    const skillLinks = ensureLinkedSkillFolder(
        INSTALL_ROOT_RESOLUTION.skillsLookupDirectory,
        INSTALL_ROOT_RESOLUTION.skillsInstallDirectory,
        join(currentRunBackupRoot(), MANAGED_SKILLS_DIRECTORY_NAME),
    );
    allInstalledFiles.push(...skillLinks.createdLinkPaths);
    const harnessSkillLinkPaths = [];
    const activeHarnessDirectories = activeHarnessNamedSkillDirectories(INSTALL_ROOT_RESOLUTION);
    const antigravityManifestSkillNames = [];
    for (const eachDecision of harnessSkillMirrorDecisions) {
        if (eachDecision.codexLinkPath) {
            const linkOutcome = ensureHarnessNamedSkillLink(
                eachDecision.skillLookupPath,
                eachDecision.codexLinkPath,
                INSTALL_ROOT_RESOLUTION.skillsLookupDirectory,
            );
            if (linkOutcome.action === 'created' || linkOutcome.action === 'repointed') {
                allInstalledFiles.push(linkOutcome.linkPath);
            }
            if (linkOutcome.action !== 'skipped-user-entry') {
                harnessSkillLinkPaths.push(linkOutcome.linkPath);
            }
        } else if (activeHarnessDirectories.codexSkillsInstallDirectory) {
            removeOwnedHarnessSkillLink(
                join(activeHarnessDirectories.codexSkillsInstallDirectory, eachDecision.skillName),
                INSTALL_ROOT_RESOLUTION.skillsLookupDirectory,
            );
        }
        if (activeHarnessDirectories.antigravitySkillsInstallDirectory) {
            removeOwnedHarnessSkillLink(
                join(activeHarnessDirectories.antigravitySkillsInstallDirectory, eachDecision.skillName),
                INSTALL_ROOT_RESOLUTION.skillsLookupDirectory,
            );
        }
        if (eachDecision.includeInAntigravityManifest) {
            antigravityManifestSkillNames.push(eachDecision.skillName);
        }
    }
    if (!selectedGroups && activeHarnessDirectories.antigravitySkillsInstallDirectory) {
        const antigravityManifestPath = writeAntigravitySkillsManifest({
            antigravityConfigDirectory: INSTALL_ROOT_RESOLUTION.antigravityConfigDirectory,
            skillsLookupDirectory: INSTALL_ROOT_RESOLUTION.skillsLookupDirectory,
            includeOnlySkillNames: antigravityManifestSkillNames,
        });
        const canRemoveStaleLinks = antigravityManifestPath !== null
            || hasValidAntigravitySkillsManifest(INSTALL_ROOT_RESOLUTION.antigravityConfigDirectory);
        if (
            canRemoveStaleLinks
            && lstatSync(activeHarnessDirectories.antigravitySkillsInstallDirectory, { throwIfNoEntry: false })?.isDirectory() === true
        ) {
            for (const eachEntry of readdirSync(activeHarnessDirectories.antigravitySkillsInstallDirectory)) {
                removeOwnedHarnessSkillLink(
                    join(activeHarnessDirectories.antigravitySkillsInstallDirectory, eachEntry),
                    INSTALL_ROOT_RESOLUTION.skillsLookupDirectory,
                );
            }
        }
    }
    if (!selectedGroups) {
        const linkedPluginSkills = linkEnabledPluginSkills({
            pythonCommand,
            claudeHome: CLAUDE_HOME,
            agentsHome: AGENTS_HOME,
            skillsLookupDirectory: INSTALL_ROOT_RESOLUTION.skillsLookupDirectory,
            codexHome: activeHarnessDirectories.codexSkillsInstallDirectory
                ? INSTALL_ROOT_RESOLUTION.codexHomeDirectory
                : null,
        });
        summary.linkedPluginSkills = linkedPluginSkills;
        if (linkedPluginSkills.status === 'failed') {
            console.warn(`  Warning: ${linkedPluginSkills.warning}`);
            allActionNeededLines.push(`Plugin skill links: failed — ${linkedPluginSkills.warning}`);
        } else if (linkedPluginSkills.summaryLine) {
            console.log(`  Plugin skill links: ${linkedPluginSkills.summaryLine}`);
            for (const eachSkippedLine of linkedPluginSkills.skippedLines) {
                console.log(`    ${eachSkippedLine}`);
            }
        }
    }
    const manifestSkillNames = didPruneFinish
        ? [...installedSkillNames].sort()
        : unionOfSkillNames(priorManifestSkills || [], [...installedSkillNames]).sort();
    const allManagedInstalledFiles = [...new Set([
        ...allInstalledFiles,
        ...skillLinks.linkPaths,
        ...harnessSkillLinkPaths,
    ])].filter(
        eachPath => !allUserOwnedPreferencePaths.has(eachPath),
    );
    const manifestFiles = didPruneFinish
        ? manifestFilesWithFailedPrunes(allManagedInstalledFiles, failedPrunePaths)
        : unionOnComparisonKey(priorManifestFiles || [], allManagedInstalledFiles);
    writeManifest(manifestFiles, manifestSkillNames, summary.managedPermissions.managedPermissions);
    syncWrittenPaths([...allInstalledFiles, ...allCodexGuidancePaths, MANIFEST_FILE, plan.settingsPath, ...publishedPointerPaths]);
    throwIfFault(FAULT_PHASES.AFTER_MANIFEST_WRITE);
    console.log(`\nInstalled ${PACKAGE_NAME}:`);
    for (const directory of CONTENT_DIRECTORIES) {
        if (summary[directory]) {
            const { created, updated } = summary[directory];
            console.log(`  ${directory}: ${created + updated} files (${created} new, ${updated} updated)`);
        }
    }
    if (summary.codexRules) {
        const { created, updated } = summary.codexRules;
        console.log(`  ${CODEX_RULES_PACKAGE_DIRECTORY_NAME}: ${created + updated} files (${created} new, ${updated} updated)`);
    }
    if (summary[MANAGED_AGENTS_DIRECTORY_NAME]) {
        const { created, updated } = summary[MANAGED_AGENTS_DIRECTORY_NAME];
        console.log(`  ${MANAGED_AGENTS_DIRECTORY_NAME}: ${created + updated} files (${created} new, ${updated} updated)`);
    }
    if (summary[MANAGED_SCRIPTS_DIRECTORY_NAME]) {
        const { created, updated } = summary[MANAGED_SCRIPTS_DIRECTORY_NAME];
        console.log(`  ${MANAGED_SCRIPTS_DIRECTORY_NAME}: ${created + updated} files (${created} new, ${updated} updated)`);
    }
    if (summary.skills) {
        const { created, updated, pruned } = summary.skills;
        const staleClause = pruned > 0 ? `, ${pruned} stale moved aside` : '';
        console.log(`  skills: ${created + updated} files (${created} new, ${updated} updated${staleClause})`);
        console.log('  ChatGPT personal skill setup: https://github.com/jl-cmd-projects/claude-dev-env#chatgpt-cloud-skills');
    }
    if (stalePrunedTotal > 0) {
        console.log(`  stale files moved aside: ${stalePrunedTotal} across managed roots, kept under ${PRUNED_SKILLS_BACKUP_DIRECTORY_NAME}/${basename(currentRunBackupRoot())}`);
    }
    if (summary.hookFiles) {
        console.log(`  hooks: ${summary.hookFiles.created + summary.hookFiles.updated} files, ${summary.hookGroups} groups in settings.json`);
    }
    if (summary.gitHooks?.isLeftOut) {
        console.log(`  git hooks: left out (${GIT_HOOKS_OPT_OUT_FLAG}), ${summary.gitHooks.hooksPathDescription}`);
    }
    console.log(`  python: ${pythonCommand}\n`);
    printActionNeeded();
}

function normalizePathForComparison(rawPath) {
    return rawPath.trim().replaceAll('\\', '/');
}


function pathsAreEquivalent(storedPath, installedPath) {
    const normalizedStored = normalizePathForComparison(storedPath);
    const normalizedInstalled = normalizePathForComparison(installedPath);
    if (normalizedStored === normalizedInstalled) {
        return true;
    }
    return isCaseInsensitiveFilesystem()
        && normalizedStored.toLowerCase() === normalizedInstalled.toLowerCase();
}


const GIT_HOOKS_LEFT_OUT_DESCRIPTIONS = Object.freeze({
    'unset': 'core.hooksPath unset',
    'not-set': 'core.hooksPath was not set',
    'other-path': 'core.hooksPath points elsewhere and was left unchanged',
    'read-failed': 'core.hooksPath could not be read and was left unchanged',
    'unset-failed': 'core.hooksPath could not be unset',
});


/**
 * Unset the global core.hooksPath when it points at this install's own git-hooks folder.
 *
 * A value that points anywhere else stays untouched.
 *
 * @returns {'unset'|'not-set'|'other-path'|'read-failed'|'unset-failed'} What the call found and did.
 */
function unsetGlobalGitHooksPathIfOurs() {
    const installedGitHooksDirectory = join(CLAUDE_HOME, MANAGED_HOOKS_DIRECTORY_NAME, 'git-hooks');
    let currentHooksPath = '';
    try {
        currentHooksPath = execFileSync('git', ['config', '--global', '--get', 'core.hooksPath'], {
            encoding: 'utf8',
            stdio: ['ignore', 'pipe', 'pipe'],
            timeout: GIT_COMMAND_TIMEOUT_MS,
        }).trim();
    } catch (gitReadError) {
        if (gitReadError.status === 1) {
            return 'not-set';
        }
        const stderrDetail = gitReadError.stderr ? ` stderr: ${gitReadError.stderr.trim()}` : '';
        console.warn(`  Git hooks: could not read core.hooksPath (${gitReadError.message}${stderrDetail}) — hooks path may need manual cleanup`);
        return 'read-failed';
    }
    if (!pathsAreEquivalent(currentHooksPath, installedGitHooksDirectory)) {
        return 'other-path';
    }
    try {
        execFileSync('git', ['config', '--global', '--unset', 'core.hooksPath'], { stdio: 'ignore', timeout: GIT_COMMAND_TIMEOUT_MS });
        console.log('  Git hooks: unset global core.hooksPath');
    } catch (gitUnsetError) {
        console.warn(`  Git hooks: could not unset core.hooksPath (${gitUnsetError.message})`);
        return 'unset-failed';
    }
    return 'unset';
}


/**
 * Remove one file the manifest records, tolerating a path that is already gone.
 *
 * A record can outlive the file it names: the user deleted it by hand, or a
 * scoped install carried the entry forward past the file's own removal. A missing
 * path is skipped in silence so an uninstall runs to the end and clears the
 * manifest, and any other failure is reported and stepped over for the same
 * reason.
 *
 * @param {string} filePath The absolute path the manifest records.
 * @returns {boolean} True when this call removed a file.
 */
function removeRecordedFile(filePath) {
    try {
        unlinkSync(filePath);
    } catch (removalError) {
        if (removalError.code !== 'ENOENT') {
            console.warn(`  Warning: could not remove ${relative(CLAUDE_HOME, filePath)} (${removalError.message})`);
        }
        return false;
    }
    console.log(`  ✗ ${relative(CLAUDE_HOME, filePath)} (removed)`);
    return true;
}

/**
 * Build the uninstall plan for this managed root.
 *
 * @param {boolean} isManifestRequired
 * @returns {ReturnType<typeof buildUninstallPlan>}
 */
function resolveUninstallPlan(isManifestRequired) {
    return buildUninstallPlan({
        managedRoot: CLAUDE_HOME,
        manifestFilePath: MANIFEST_FILE,
        requireManifest: isManifestRequired,
        isRemovableRecord: isRemovableManifestRecord,
    });
}

function pruneManagedHooksFromHostConfiguration(settingsPath, defaultIndentation, removedNativeBinary = null) {
    if (!existsSync(settingsPath)) return false;
    let settingsText;
    let settings;
    try {
        settingsText = readFileSync(settingsPath, 'utf8');
        settings = JSON.parse(settingsText);
    } catch (readError) {
        throw new Error(`host hook configuration is malformed JSON: ${readError.message}`);
    }
    if (!settings || typeof settings !== 'object' || Array.isArray(settings)) {
        throw new Error('host hook configuration must hold a JSON object');
    }
    if (!settings.hooks || typeof settings.hooks !== 'object') return false;
    if (removedNativeBinary) {
        if (!restorePythonHookCommands(settings, removedNativeBinary, commandArgumentFromPath)) return false;
    } else {
        const managedHookRelativePaths = managedHookScriptRelativePathsFromSourceRoots(
            managedPackageSourceRoots(),
        );
        pruneManagedHooksFromSettings(settings, managedHookRelativePaths);
    }
    writeFileAtomically(
        settingsPath,
        JSON.stringify(settings, null, hostConfigurationIndent(settingsText) || defaultIndentation) + '\n',
    );
    const change = removedNativeBinary ? 'Python hook entries restored in' : 'Hook entries removed from';
    console.log(`  ${change} ${basename(settingsPath)}`);
    return true;
}

function codexRoutingHookExists() {
    return existsSync(join(
        INSTALL_ROOT_RESOLUTION.codexHooksInstallDirectory,
        'routing',
        'subagent_model_routing.mjs',
    ));
}

function executeUninstallPlan(plan, helpers = {}) {
    const throwIfFault = helpers.throwIfFault || (() => {});
    let removed = 0;
    const managedRootByEmptiedDirectory = new Map();
    for (const filePath of plan.removableFiles) {
        if (removeRecordedFile(filePath)) {
            removed += 1;
        }
        const managedRoot = owningManagedRoot(filePath);
        if (managedRoot) {
            managedRootByEmptiedDirectory.set(dirname(resolve(filePath)), managedRoot);
        }
    }
    for (const [emptiedDirectory, managedRoot] of managedRootByEmptiedDirectory) {
        removeEmptiedParentDirectories(emptiedDirectory, managedRoot);
    }
    for (const eachSkippedPath of plan.skippedFiles) {
        console.warn(
            `  Warning: skipping ${eachSkippedPath} — the manifest record names no path this installer writes`,
        );
    }
    if (plan.skippedFiles.length > 0) {
        console.warn(
            `  ${plan.skippedFiles.length} manifest record(s) skipped — each names a path outside ${CLAUDE_HOME}, outside ${MYPY_INI_INSTALL_PATH}, outside ${INSTALL_ROOT_RESOLUTION.codexRulesInstallDirectory}, outside ${INSTALL_ROOT_RESOLUTION.cursorInstallDirectory}, and outside ${AGENTS_HOME}`,
        );
    }
    removeCodexPackageGuidance(INSTALL_ROOT_RESOLUTION.codexHomeDirectory);
    removeCodexQuestionGuidance(INSTALL_ROOT_RESOLUTION.codexHomeDirectory);
    removeCodexDeepenGuidance(INSTALL_ROOT_RESOLUTION.codexHomeDirectory);
    removeCodexSolSetting(INSTALL_ROOT_RESOLUTION.codexHomeDirectory);
    removeCodexSkillDedup(INSTALL_ROOT_RESOLUTION.codexHomeDirectory);
    throwIfFault(FAULT_PHASES.AFTER_FILE_STAGING);

    if (existsSync(plan.settingsPath)) {
        const settings = JSON.parse(readFileSync(plan.settingsPath, 'utf8'));
        let didSettingsChange = false;
        if (settings.hooks) {
            const managedHookRelativePaths = managedHookScriptRelativePathsFromSourceRoots(
                managedPackageSourceRoots(),
            );
            pruneManagedHooksFromSettings(settings, managedHookRelativePaths);
            didSettingsChange = true;
            console.log('  Hook entries removed from settings.json');
            const removedContinuityCount = removeContinuityHooks(settings);
            if (removedContinuityCount > 0) {
                console.log(`  Session continuity: ${removedContinuityCount} hook registration(s) removed from settings.json`);
            }
        }
        const managedPermissionsFromPlan = countManagedPermissions(plan.managedPermissions) > 0
            ? plan.managedPermissions
            : loadPackageManagedPermissions();
        if (countManagedPermissions(managedPermissionsFromPlan) > 0) {
            const pruneOutcome = pruneManagedPermissionsFromSettings(settings, managedPermissionsFromPlan);
            if (pruneOutcome.removedCount > 0) {
                didSettingsChange = true;
                console.log(
                    `  Permission entries removed from settings.json: ${pruneOutcome.removedCount} managed rule(s)`,
                );
            }
        }
        if (didSettingsChange) {
            writeFileAtomically(plan.settingsPath, JSON.stringify(settings, null, 4) + '\n');
        }
    }
    for (const eachChangedPath of removeStopGatesFromProfiles({
        claudeHome: CLAUDE_HOME,
        allProfileSettingsPaths: helpers.allProfileSettingsPaths,
    })) {
        console.log(`  Profile settings: Stop gates removed from ${eachChangedPath}`);
    }
    if (!codexRoutingHookExists()) {
        pruneManagedHooksFromHostConfiguration(CODEX_HOOKS_CONFIGURATION_PATH, 2);
    } else if (process.platform !== 'win32') {
        const installedBinary = nativeHookBinaryPath(join(CLAUDE_HOME, MANAGED_HOOKS_DIRECTORY_NAME));
        if (plan.removableFiles.includes(installedBinary)) {
            pruneManagedHooksFromHostConfiguration(CODEX_HOOKS_CONFIGURATION_PATH, 2, installedBinary);
        }
    }
    removeRetiredSessionContinuityHooks(['codex', 'cursor']);
    removeCursorAgentsGuidanceHooks(INSTALL_ROOT_RESOLUTION.cursorInstallDirectory);
    removeDeepStackCursorHooks(INSTALL_ROOT_RESOLUTION.cursorInstallDirectory);
    removeCursorDaemonHookRegistrations(INSTALL_ROOT_RESOLUTION.cursorInstallDirectory);
    removeAntigravityHooks(INSTALL_ROOT_RESOLUTION.antigravityConfigDirectory);
    removeAntigravitySessionStripPlugin(INSTALL_ROOT_RESOLUTION.antigravityConfigDirectory);
    removeCodexPackageGuidance(dirname(INSTALL_ROOT_RESOLUTION.antigravityConfigDirectory));
    removeGeminiContextFileName(dirname(INSTALL_ROOT_RESOLUTION.antigravityConfigDirectory));
    removeCodexPackageGuidance(INSTALL_ROOT_RESOLUTION.grokHomeDirectory);
    if (activeHarnessNamedSkillDirectories(INSTALL_ROOT_RESOLUTION).antigravitySkillsInstallDirectory) {
        removeAntigravitySkillsManifestEntry({
            antigravityConfigDirectory: INSTALL_ROOT_RESOLUTION.antigravityConfigDirectory,
            skillsLookupDirectory: INSTALL_ROOT_RESOLUTION.skillsLookupDirectory,
        });
    }
    throwIfFault(FAULT_PHASES.AFTER_SETTINGS_WRITE);

    unsetGlobalGitHooksPathIfOurs();
    throwIfFault(FAULT_PHASES.AFTER_GIT_CONFIG);

    unlinkSync(plan.manifestFilePath);
    throwIfFault(FAULT_PHASES.AFTER_MANIFEST_WRITE);

    for (const directory of MANAGED_TOP_LEVEL_DIRECTORY_NAMES) {
        const dirPath = join(CLAUDE_HOME, directory);
        try {
            if (existsSync(dirPath) && readdirSync(dirPath).length === 0) {
                rmSync(dirPath, { recursive: true });
            }
        } catch { /* leave non-empty dirs */ }
    }
    const activeHarnessDirectories = activeHarnessNamedSkillDirectories(INSTALL_ROOT_RESOLUTION);
    if (activeHarnessDirectories.codexSkillsInstallDirectory) {
        removeEmptyDirectoryTree(activeHarnessDirectories.codexSkillsInstallDirectory);
    }
    if (activeHarnessDirectories.antigravitySkillsInstallDirectory) {
        removeEmptyDirectoryTree(activeHarnessDirectories.antigravitySkillsInstallDirectory);
    }
    removeEmptyDirectoryTree(INSTALL_ROOT_RESOLUTION.skillsInstallDirectory);
    removeEmptyDirectoryTree(INSTALL_ROOT_RESOLUTION.agentsInstallDirectory);
    removeEmptyDirectoryTree(AGENTS_HOME);
    console.log(`\nRemoved ${removed} files.\n`);
    return removed;
}

/**
 * Uninstall the selected managed root inside a snapshot/restore transaction.
 *
 * Captures files, settings, manifest, and core.hooksPath before removal so any
 * later fault restores a retryable installation from the ownership record.
 *
 * @returns {void}
 */
function uninstall() {
    console.log(`\nUninstalling ${PACKAGE_NAME}...\n`);
    if (existsSync(CLAUDE_HOME)) holdInstallLock(CLAUDE_HOME);
    let plan;
    try {
        plan = resolveUninstallPlan(true);
    } catch (preflightError) {
        if (preflightError instanceof InstallPlanPreflightError) {
            console.error(preflightError.message);
            process.exit(1);
        }
        throw preflightError;
    }
    if (plan.isNoOp) {
        return;
    }
    const gateRemoval = profileSettingsPathsForGateRemoval(plan.settingsPath);
    if (gateRemoval.blockingReason) {
        console.error(gateRemoval.blockingReason);
        process.exit(1);
    }

    const faultPhase = resolveFaultPhaseFromEnvironment(process.env);
    const snapshot = capturePriorInstallSnapshot({
        managedRoot: CLAUDE_HOME,
        manifestFilePath: MANIFEST_FILE,
        settingsPath: plan.settingsPath,
        additionalSettingsPaths: [
            CODEX_HOOKS_CONFIGURATION_PATH,
            join(INSTALL_ROOT_RESOLUTION.antigravityConfigDirectory, ANTIGRAVITY_HOOKS_FILE_NAME),
            ...profileSettingsPathsForStopGate(plan.settingsPath),
        ],
        priorManifestFiles: [
            ...plan.removableFiles,
            join(INSTALL_ROOT_RESOLUTION.codexHomeDirectory, 'AGENTS.md'),
            join(dirname(INSTALL_ROOT_RESOLUTION.antigravityConfigDirectory), 'AGENTS.md'),
            join(dirname(INSTALL_ROOT_RESOLUTION.antigravityConfigDirectory), 'settings.json'),
            join(INSTALL_ROOT_RESOLUTION.grokHomeDirectory, 'AGENTS.md'),
            ...codexSolSettingSnapshotPaths(INSTALL_ROOT_RESOLUTION.codexHomeDirectory),
            codexSolPromptPath(INSTALL_ROOT_RESOLUTION.codexHomeDirectory),
            join(INSTALL_ROOT_RESOLUTION.codexHomeDirectory, SOL_PROMPT_FILE_NAME),
        ],
        journalParentDirectory: join(CLAUDE_HOME, TRANSACTION_JOURNAL_DIRECTORY_NAME),
    });

    try {
        runWithInstallTransaction({
            snapshot,
            faultPhase,
            runMutations: ({ throwIfFault }) => {
                executeUninstallPlan(plan, { throwIfFault, allProfileSettingsPaths: gateRemoval.allReadablePaths });
                if (removePelePackage(peleInstallDirectory(CLAUDE_HOME))) console.log('  Pele: install directory removed');
            },
        });
    } catch (mutationError) {
        if (mutationError instanceof InstallTransactionFaultError) {
            console.error(
                `ERROR: uninstall aborted at ${mutationError.phase}; prior installation restored.`,
            );
            process.exit(1);
        }
        const message = mutationError instanceof Error
            ? mutationError.message
            : String(mutationError);
        console.error(`ERROR: uninstall failed (${message}); prior installation restored.`);
        process.exit(1);
    }
}

/**
 * Print the usage text, listing the install groups this run resolved.
 *
 * The group list is read from `INSTALL_GROUPS`, so it names the built-in groups
 * and every dependency group that resolved on this machine — the same set
 * `--only` accepts.
 *
 * @returns {void}
 */
function printHelp() {
    const groupLines = Object.entries(INSTALL_GROUPS)
        .map(([groupName, group]) => `  ${groupName} — ${group.description}`)
        .join('\n');
    console.log(`
${PACKAGE_NAME} - Claude Code development standards installer

Usage:
  npx ${PACKAGE_NAME}              Install everything into the main default root
  npx ${PACKAGE_NAME} --cloud-plugin --read SKILL  Print the skill directory and instructions without installing
  npx ${PACKAGE_NAME} --cloud-plugin  Install or check a private snapshot on the signed-in Codex account
  npx ${PACKAGE_NAME} --cloud-plugin --export DIR  Write a skills plugin to a new folder without uploading it
  npx ${PACKAGE_NAME} --update     Full install: copy the package over the prior install, then prune files it no longer ships
  npx ${PACKAGE_NAME} --only X     Install specific groups
  npx ${PACKAGE_NAME} --target DIR Install into DIR instead of ~/.claude (overrides CLAUDE_CONFIG_DIR)
  npx ${PACKAGE_NAME} --profile ID Install into one named profile root (under the profiles root)
  npx ${PACKAGE_NAME} --profiles A,B  Install into each selected profile (one ownership manifest per target)
  npx ${PACKAGE_NAME} --no-pstack  Full install without the pstack plugin or its model sheet (also CDE_INSTALL_PSTACK=0)
  npx ${PACKAGE_NAME} --no-deepstack  Full install without the DeepStack plugin (also CDE_INSTALL_DEEPSTACK=0)
  npx ${PACKAGE_NAME} --no-usage-wrapup  Full install without the usage-wrapup plugin (also CDE_INSTALL_USAGE_WRAPUP=0)
  npx ${PACKAGE_NAME} --no-subagent-models  Full install without the subagent-models plugin (also CDE_INSTALL_SUBAGENT_MODELS=0)
  npx ${PACKAGE_NAME} --no-session-strip  Full install without the session-strip plugin (also CDE_INSTALL_SESSION_STRIP=0)
  npx ${PACKAGE_NAME} --no-security-guidance  Full install without Anthropic's security-guidance plugin (also CDE_INSTALL_SECURITY_GUIDANCE=0)
  npx ${PACKAGE_NAME} --no-pele  Full install without the Pele Mermaid renderer npm package (also CDE_INSTALL_PELE=0)
  npx ${PACKAGE_NAME} --no-ibelick-skills  Full install without the curated ibelick-skills plugin (also CDE_INSTALL_IBELICK_SKILLS=0)
  npx ${PACKAGE_NAME} --no-git-hooks  Install without the git hook shims and without setting the global core.hooksPath; unset it when it points at this install's git-hooks folder
  npx ${PACKAGE_NAME}@<version> ${ALLOW_DOWNGRADE_FLAG}  Install a version older than the installed one; without the flag that run stops before it changes anything
  npx ${PACKAGE_NAME} --uninstall  Remove installed files from the selected root
  npx ${PACKAGE_NAME} --help       Show this help

Groups:
${groupLines}

Examples:
  npx ${PACKAGE_NAME} --only core
  npx ${PACKAGE_NAME} --profile editor --only core
  npx ${PACKAGE_NAME} --profiles editor,mel --only core

Install location: ~/.claude/ by default; CLAUDE_CONFIG_DIR or --target selects another managed root.
Skills and agents live under ~/.agents (sibling of ~/.claude). ~/.claude/agents is a directory pointer to that home, and ~/.claude/skills is a folder of links to the skills there, plus its own copy of each skill whose SKILL.md sets disable-model-invocation: true, which stays out of ~/.agents/skills for Codex and other scanners while those skills are listed in ~/.gemini/config/skills.json (Antigravity Desktop hub-2.42.0 omits skills with disable-model-invocation: true from <skills>).
Named profiles resolve under LLM_SETTINGS_PROFILES_ROOT or ~/.claude-profiles/<directoryName>.
Codex exec-policy files copy into ~/.codex/rules, or CODEX_HOME/rules when CODEX_HOME is set.
A reinstall moves the Cursor rule files older installs generated under ~/.cursor/rules into the run backup.

The installer reads only flags. A bare path argument carries no meaning, so
npx ${PACKAGE_NAME} . lands in the same root as a run with no argument.

Root precedence: --target > CLAUDE_CONFIG_DIR > ~/.claude
Profile selection (--profile/--profiles) is mutually exclusive with --target.
Target selection finishes before any mutation. Each target writes its own manifest
with package, version, targetIdentity, managedRoot, files, and skills.

The package guidance lands at ~/.agents/AGENTS.md, and ~/.claude/CLAUDE.md holds
the same text, because Claude cloud threads skip an import that leaves ~/.claude.
A full install also gives a Claude home
with no pstack-models.md the packaged pstack model sheet, and CLAUDE.md imports
that sheet whenever it is there. If either guidance file already exists with other
contents, the installer writes the previous contents to
~/.claude/backups/<name>.<timestamp>.bak first.
`);
}

/**
 * Reports whether this module is the process entry point (run as
 * `node install.mjs`, or through a bin symlink such as the npm-installed
 * `claude-dev-env` launcher) rather than imported by another module such as the
 * test suite. The install/uninstall dispatch runs only when true, so importing
 * the module carries no side effects.
 *
 * Both sides resolve to their real on-disk paths before comparison, so a
 * symlinked launcher whose target is this module still counts as the entry
 * point even though `process.argv[1]` keeps the symlink path while
 * `import.meta.url` reports the resolved target. When either path cannot be
 * resolved on disk (for example a synthetic path in a unit test), the raw
 * paths are compared instead.
 *
 * @param {string} moduleUrl The module's import.meta.url.
 * @param {string|undefined} entryScriptPath The invoked script path (process.argv[1]).
 * @returns {boolean} True when the module is the process entry point.
 */
export function invokedAsEntryPoint(moduleUrl, entryScriptPath) {
    if (!entryScriptPath) return false;
    const modulePath = fileURLToPath(moduleUrl);
    return realPathOrSelf(modulePath) === realPathOrSelf(entryScriptPath);
}

function realPathOrSelf(filesystemPath) {
    try {
        return realpathSync(filesystemPath);
    } catch {
        return filesystemPath;
    }
}

/**
 * Load profile id → directoryName for the install targets this package resolves.
 *
 * Each profile's directory carries the profile's own name, so the map is an
 * identity over the ids a multi-target install accepts.
 *
 * @returns {Record<string, string>}
 */
function loadDirectoryNameByProfileId() {
    return {
        main: 'main',
        editor: 'editor',
        mel: 'mel',
        ev: 'ev',
        master: 'master',
        kimi: 'kimi',
    };
}

/**
 * Run one install hop for a resolved target. Multi-target parents re-exec this
 * module with --target and --target-identity so CLAUDE_HOME is correct at load.
 *
 * Abort-first: the first non-zero child status ends the loop.
 *
 * @param {import('./select-install-targets.mjs').ResolvedInstallTarget[]} allTargets
 * @param {string[]} childArgv
 * @returns {void}
 */
function runInstallForAllTargets(allTargets, childArgv) {
    if (allTargets.length === 1) {
        const onlyTarget = allTargets[0];
        if (onlyTarget.managedRoot !== CLAUDE_HOME
            || onlyTarget.targetIdentity !== INSTALL_TARGET_IDENTITY
            || !isDefaultClaudeTarget(onlyTarget)) {
            const childStatus = spawnInstallChild(onlyTarget, childArgv);
            process.exit(childStatus);
        }
        return;
    }
    for (const eachTarget of allTargets) {
        console.log(
            `\n${PACKAGE_NAME}: target ${eachTarget.targetIdentity} → ${eachTarget.managedRoot}`,
        );
        const childStatus = spawnInstallChild(eachTarget, childArgv);
        if (childStatus !== 0) {
            console.error(
                `ERROR: install failed for target ${eachTarget.targetIdentity} (exit ${childStatus})`,
            );
            process.exit(childStatus === null ? 1 : childStatus);
        }
    }
    process.exit(0);
}

/**
 * @param {import('./select-install-targets.mjs').ResolvedInstallTarget} target
 * @param {string[]} childArgv
 * @returns {number | null}
 */
function spawnInstallChild(target, childArgv) {
    const childEnvironment = { ...process.env };
    if (!isDefaultClaudeTarget(target)) {
        childEnvironment[CODEX_HOME_ENVIRONMENT_VARIABLE] = join(
            target.managedRoot,
            DEFAULT_CODEX_DIRECTORY_NAME,
        );
    }
    const childProcess = spawnSync(
        process.execPath,
        [
            fileURLToPath(import.meta.url),
            '--target',
            target.managedRoot,
            TARGET_IDENTITY_FLAG,
            target.targetIdentity,
            ...childArgv,
        ],
        {
            stdio: 'inherit',
            env: childEnvironment,
        },
    );
    if (childProcess.error) {
        console.error(`ERROR: failed to spawn install child: ${childProcess.error.message}`);
        return 1;
    }
    return childProcess.status === null ? 1 : childProcess.status;
}

function isDefaultClaudeTarget(target) {
    return resolve(target.managedRoot) === resolve(join(homedir(), '.claude'));
}

if (invokedAsEntryPoint(import.meta.url, process.argv[1])) {
    const rawArgs = process.argv.slice(2);
    if (rawArgs.includes('--help') || rawArgs.includes('-h')) {
        printHelp();
    } else if (rawArgs.includes('--cloud-plugin')) {
        try {
            const { setupCloudPlugin } = await import('./cloud-package.mjs');
            await setupCloudPlugin(rawArgs, PACKAGE_ROOT, collectFiles);
        } catch (error) {
            console.error(`Cloud plugin setup failed: ${error.message}`);
            process.exitCode = 1;
        }
    } else {
        let targetSelection;
        try {
            targetSelection = parseInstallTargetSelectionFromArgv(rawArgs);
        } catch (selectionError) {
            const message = selectionError instanceof Error
                ? selectionError.message
                : String(selectionError);
            console.error(`ERROR: ${message}`);
            process.exit(1);
        }

        const homeDirectory = homedir();
        let allTargets;
        try {
            allTargets = resolveInstallTargets(targetSelection, {
                homeDirectory,
                environment: process.env,
                profilesRoot: resolveProfilesRootDirectory({
                    homeDirectory,
                    environment: process.env,
                }),
                directoryNameByProfileId: loadDirectoryNameByProfileId(),
            });
        } catch (resolveError) {
            const message = resolveError instanceof Error
                ? resolveError.message
                : String(resolveError);
            console.error(`ERROR: ${message}`);
            process.exit(1);
        }

        const childArgv = stripTargetSelectionFlagsFromArgv(rawArgs);
        const args = childArgv.filter((flag) => flag !== '--update');
        const isUpdateRefresh = childArgv.includes('--update');

        const needsChildHop = allTargets.length > 1
            || allTargets[0].managedRoot !== CLAUDE_HOME
            || (
                targetSelection.mode === 'profiles'
                && allTargets[0].targetIdentity !== INSTALL_TARGET_IDENTITY
            )
            || (
                targetSelection.mode !== 'child-identity'
                && !isDefaultClaudeTarget(allTargets[0])
            );

        if (needsChildHop && !args.includes('--uninstall')) {
            runInstallForAllTargets(allTargets, childArgv);
        } else if (args.includes('--uninstall')) {
            if (needsChildHop) {
                runInstallForAllTargets(allTargets, childArgv);
            } else {
                uninstall();
            }
        } else {
            const onlyIndex = args.indexOf('--only');
            let selectedGroups = null;
            if (onlyIndex !== -1) {
                const onlyValue = args[onlyIndex + 1];
                if (!onlyValue || onlyValue.startsWith('--')) {
                    console.error(`ERROR: --only requires a comma-separated list of groups.\nAvailable groups: ${Object.keys(INSTALL_GROUPS).join(', ')}`);
                    process.exit(1);
                }
                selectedGroups = onlyValue.split(',').map(name => name.trim());
                const invalidGroups = selectedGroups.filter(name => !INSTALL_GROUPS[name]);
                if (invalidGroups.length > 0) {
                    console.error(`ERROR: Unknown group(s): ${invalidGroups.join(', ')}\nAvailable groups: ${Object.keys(INSTALL_GROUPS).join(', ')}`);
                    process.exit(1);
                }
            }
            install(selectedGroups, { isUpdateRefresh, isDowngradeAllowed: args.includes(ALLOW_DOWNGRADE_FLAG) });
        }
    }
}
