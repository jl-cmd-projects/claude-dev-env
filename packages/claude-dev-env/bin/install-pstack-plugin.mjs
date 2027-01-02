import { spawnSync } from 'node:child_process';
import { existsSync, readFileSync, readdirSync, realpathSync, rmSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { findFolderLockers, lockedFolderAdvice, namesALockedFolder } from './folder-lockers.mjs';
import { SETTINGS_FILE_NAME } from './install-constants.mjs';
import { hostConfigurationIndent } from './merge_profile_settings.mjs';
import { isPlainObject, loadClaudeSettingsObject, readClaudeSettingsText } from './merge_settings_defaults.mjs';
import { writeFileAtomically } from './write-file-atomically.mjs';

export const PSTACK_MARKETPLACE_REPOSITORY = 'jl-cmd-projects/pstack-claude';
export const PSTACK_MARKETPLACE_NAME = 'pstack-claude';
export const PSTACK_PLUGIN_IDENTIFIER = `pstack@${PSTACK_MARKETPLACE_NAME}`;
export const PSTACK_PLUGIN_HOSTS = Object.freeze(['claude', 'codex']);

export const CLOUD_SESSION_VARIABLE = 'CLAUDE_CODE_REMOTE';

export const PSTACK_PLUGIN_OPT_OUT_FLAG = '--no-pstack';
export const PSTACK_PLUGIN_OPT_OUT_VARIABLE = 'CDE_INSTALL_PSTACK';

export const PSTACK_PLUGIN_SPEC = Object.freeze({
    name: 'pstack',
    label: 'Pstack',
    marketplaceRepository: PSTACK_MARKETPLACE_REPOSITORY,
    marketplaceName: PSTACK_MARKETPLACE_NAME,
    sparsePaths: Object.freeze([]),
    pluginIdentifier: PSTACK_PLUGIN_IDENTIFIER,
    hosts: PSTACK_PLUGIN_HOSTS,
    optOutFlag: PSTACK_PLUGIN_OPT_OUT_FLAG,
    optOutVariable: PSTACK_PLUGIN_OPT_OUT_VARIABLE,
});

export const MODS_FRAMEWORK_MARKETPLACE_REPOSITORY = 'jl-cmd-projects/mod-deck';
export const MODS_FRAMEWORK_MARKETPLACE_NAME = 'mod-deck';
const RENAMED_MODS_FRAMEWORK_MARKETPLACE_NAME = 'claude-mods-framework';

export const USAGE_WRAPUP_PLUGIN_SPEC = Object.freeze({
    name: 'usage-wrapup',
    label: 'Usage-wrapup',
    marketplaceRepository: MODS_FRAMEWORK_MARKETPLACE_REPOSITORY,
    marketplaceName: MODS_FRAMEWORK_MARKETPLACE_NAME,
    sparsePaths: Object.freeze([]),
    pluginIdentifier: `usage-wrapup@${MODS_FRAMEWORK_MARKETPLACE_NAME}`,
    hosts: Object.freeze(['claude']),
    optOutFlag: '--no-usage-wrapup',
    optOutVariable: 'CDE_INSTALL_USAGE_WRAPUP',
});

export const SESSION_STRIP_PLUGIN_SPEC = Object.freeze({
    name: 'session-strip',
    label: 'Session-strip',
    marketplaceRepository: 'jl-cmd-projects/claude-dev-env',
    marketplaceName: 'claude-dev-env',
    sparsePaths: Object.freeze([]),
    pluginIdentifier: 'session-strip@claude-dev-env',
    hosts: Object.freeze(['claude']),
    optOutFlag: '--no-session-strip',
    optOutVariable: 'CDE_INSTALL_SESSION_STRIP',
});

/**
 * Plugins this installer, or the cloud setup beside it, used to install. An
 * update removes each one from a Claude home that still holds it.
 */
export const ALL_RETIRED_PLUGIN_SPECS = Object.freeze([
    Object.freeze({
        name: 'html-plan',
        marketplaceName: 'claude-community',
        pluginIdentifier: 'html-plan@claude-community',
    }),
    Object.freeze({
        name: 'deepen-first-prompt',
        marketplaceName: 'claude-dev-env',
        pluginIdentifier: 'deepen-first-prompt@claude-dev-env',
    }),
]);

/**
 * The usage-wrapup and subagent-models copies this repository once shipped,
 * and the copies installed under the mods framework marketplace's former name.
 * The mods framework marketplace now supplies each one, and an install
 * removes an old copy only after its replacement installs, so a home that
 * cannot reach that marketplace keeps the copy it has.
 */
export const ALL_REPLACED_PLUGIN_SPECS = Object.freeze([
    Object.freeze({
        name: 'usage-wrapup',
        marketplaceName: 'claude-dev-env',
        pluginIdentifier: 'usage-wrapup@claude-dev-env',
    }),
    Object.freeze({
        name: 'subagent-models',
        marketplaceName: 'claude-dev-env',
        pluginIdentifier: 'subagent-models@claude-dev-env',
    }),
    ...['drawer-core', 'usage-wrapup', 'subagent-models'].map(eachName => Object.freeze({
        name: eachName,
        marketplaceName: RENAMED_MODS_FRAMEWORK_MARKETPLACE_NAME,
        pluginIdentifier: `${eachName}@${RENAMED_MODS_FRAMEWORK_MARKETPLACE_NAME}`,
    })),
]);

/**
 * Pick the old copies an install may remove now that its replacements are in.
 *
 * @param {ReadonlyArray<{name: string}>} allReplacedSpecs The old copies.
 * @param {ReadonlyArray<{name: string}>} allInstalledSpecs The plugins the install wrote.
 * @param {{status: string}} installOutcome The outcome of that install.
 * @returns {Array<{name: string}>} Each old copy whose same-named replacement installed.
 */
export function replacedSpecsToRemove(allReplacedSpecs, allInstalledSpecs, installOutcome) {
    if (installOutcome.status !== 'installed') return [];
    const allInstalledNames = new Set(allInstalledSpecs.map(eachSpec => eachSpec.name));
    return allReplacedSpecs.filter(eachSpec => allInstalledNames.has(eachSpec.name));
}

/**
 * The shared drawer the usage-wrapup and subagent-models panes register
 * through. It has no opt-out of its own, and it installs whenever a plugin
 * that depends on it installs.
 */
export const DRAWER_CORE_PLUGIN_SPEC = Object.freeze({
    name: 'drawer-core',
    label: 'Drawer-core',
    marketplaceRepository: MODS_FRAMEWORK_MARKETPLACE_REPOSITORY,
    marketplaceName: MODS_FRAMEWORK_MARKETPLACE_NAME,
    sparsePaths: Object.freeze([]),
    pluginIdentifier: `drawer-core@${MODS_FRAMEWORK_MARKETPLACE_NAME}`,
    hosts: Object.freeze(['claude']),
});

export const SUBAGENT_MODELS_PLUGIN_SPEC = Object.freeze({
    name: 'subagent-models',
    label: 'Subagent-models',
    marketplaceRepository: MODS_FRAMEWORK_MARKETPLACE_REPOSITORY,
    marketplaceName: MODS_FRAMEWORK_MARKETPLACE_NAME,
    sparsePaths: Object.freeze([]),
    pluginIdentifier: `subagent-models@${MODS_FRAMEWORK_MARKETPLACE_NAME}`,
    hosts: Object.freeze(['claude']),
    optOutFlag: '--no-subagent-models',
    optOutVariable: 'CDE_INSTALL_SUBAGENT_MODELS',
});

/**
 * Pick the mods framework plugins one install writes.
 *
 * @param {string[]} [argumentList] The installer's command-line arguments.
 * @param {Record<string, string|undefined>} [environment] The process environment.
 * @returns {Array<typeof DRAWER_CORE_PLUGIN_SPEC>} drawer-core first, then each plugin not opted out, or none when every plugin is opted out.
 */
export function modsFrameworkPluginSpecs(argumentList = process.argv.slice(2), environment = process.env) {
    const allChosenSpecs = [USAGE_WRAPUP_PLUGIN_SPEC, SUBAGENT_MODELS_PLUGIN_SPEC]
        .filter(eachSpec => shouldInstallMarketplacePlugin(eachSpec, argumentList, environment));
    return allChosenSpecs.length === 0 ? [] : [DRAWER_CORE_PLUGIN_SPEC, ...allChosenSpecs];
}

/**
 * Anthropic's security-guidance plugin, which reviews each edit, turn, and
 * commit an agent makes for security problems.
 *
 * Its marketplace holds every official Anthropic plugin and may supply other
 * plugins the user installed, so the install never removes that marketplace
 * to rebuild it.
 */
export const SECURITY_GUIDANCE_PLUGIN_SPEC = Object.freeze({
    name: 'security-guidance',
    label: 'Security-guidance',
    marketplaceRepository: 'anthropics/claude-plugins-official',
    marketplaceName: 'claude-plugins-official',
    sparsePaths: Object.freeze([]),
    pluginIdentifier: 'security-guidance@claude-plugins-official',
    hosts: Object.freeze(['claude']),
    optOutFlag: '--no-security-guidance',
    optOutVariable: 'CDE_INSTALL_SECURITY_GUIDANCE',
    sharesMarketplace: true,
});

export const IBELICK_SKILLS_MARKETPLACE_REPOSITORY = 'jl-cmd-projects/ibelick-skills';
export const IBELICK_SKILLS_MARKETPLACE_NAME = 'ibelick-skills';
export const IBELICK_SKILLS_PLUGIN_IDENTIFIER = `ibelick-skills@${IBELICK_SKILLS_MARKETPLACE_NAME}`;
export const IBELICK_SKILLS_PLUGIN_HOSTS = Object.freeze(['claude', 'codex']);
export const IBELICK_SKILLS_PLUGIN_OPT_OUT_FLAG = '--no-ibelick-skills';
export const IBELICK_SKILLS_PLUGIN_OPT_OUT_VARIABLE = 'CDE_INSTALL_IBELICK_SKILLS';

/**
 * Curated subset of Julien Thibeaut's UI skills, auto-synced nightly into
 * `jl-cmd-projects/ibelick-skills` for Claude Code and Codex.
 */
export const IBELICK_SKILLS_PLUGIN_SPEC = Object.freeze({
    name: 'ibelick-skills',
    label: 'Ibelick-skills',
    marketplaceRepository: IBELICK_SKILLS_MARKETPLACE_REPOSITORY,
    marketplaceName: IBELICK_SKILLS_MARKETPLACE_NAME,
    sparsePaths: Object.freeze([]),
    pluginIdentifier: IBELICK_SKILLS_PLUGIN_IDENTIFIER,
    hosts: IBELICK_SKILLS_PLUGIN_HOSTS,
    optOutFlag: IBELICK_SKILLS_PLUGIN_OPT_OUT_FLAG,
    optOutVariable: IBELICK_SKILLS_PLUGIN_OPT_OUT_VARIABLE,
});

const HOST_DEFINITIONS = Object.freeze({
    claude: Object.freeze({
        executable: 'claude',
        executableVariable: 'CDE_CLAUDE_EXECUTABLE',
        homeVariable: 'CLAUDE_CONFIG_DIR',
        orphanedVersionsDirectory: (homeDirectory, spec) => join(
            homeDirectory, 'plugins', 'cache', spec.marketplaceName, spec.name,
        ),
        staleCloneDirectory: (homeDirectory, spec) => join(
            homeDirectory, 'plugins', 'marketplaces', `${spec.marketplaceRepository.replaceAll('/', '-')}..clone`,
        ),
        installVerb: 'install',
        installScopeArguments: Object.freeze(['--scope', 'user']),
        uninstallVerb: 'uninstall',
        updateVerb: 'update',
        accountSyncedPluginIdentifiers,
    }),
    codex: Object.freeze({
        executable: 'codex',
        executableVariable: 'CDE_CODEX_EXECUTABLE',
        homeVariable: 'CODEX_HOME',
        installVerb: 'add',
        installScopeArguments: Object.freeze([]),
        uninstallVerb: 'remove',
        updateVerb: null,
    }),
});

/**
 * Read the marketplace and plugin commands one host installs a set of plugins with.
 *
 * Every plugin in the set comes from one marketplace. A host with an update
 * verb gets refresh commands: the marketplace add and plugin install leave an
 * existing entry in place, and the update commands then pull the newest
 * published version over it, so an installed plugin stays installed through
 * the whole run. When a refresh command fails for a reason only a rebuild
 * fixes, or the host has no update verb, the removal commands run and take
 * out each installed plugin, its cached versions, and the marketplace clone,
 * and the install commands that follow fetch the newest published version
 * into an empty slot. Removing a marketplace uninstalls each plugin it
 * supplied, so the plan removes and adds that marketplace once for the whole
 * set.
 *
 * Claude Code and Codex publish a marketplace under different plugin verbs, so
 * the install verb belongs to the host and the marketplace and identifier
 * belong to the plugin spec. A spec whose marketplace is a large repository
 * names its sparse paths, and the one marketplace add checks out every path
 * the set names, so the clone holds only the catalog and those plugin folders
 * and stays clear of Windows path-length limits.
 *
 * @param {ReadonlyArray<typeof PSTACK_PLUGIN_SPEC>} allSpecs The plugins to install, from one marketplace.
 * @param {string} host A host every spec names, `claude` or `codex`.
 * @returns {{executable: string, executableVariable: string, homeVariable: string,
 *   refreshCommands: ReadonlyArray<ReadonlyArray<string>>,
 *   removalCommands: ReadonlyArray<ReadonlyArray<string>>,
 *   commands: ReadonlyArray<ReadonlyArray<string>>}} The host's install plan.
 */
export function marketplacePluginsPlan(allSpecs, host) {
    const hostDefinition = HOST_DEFINITIONS[host];
    for (const eachSpec of allSpecs) {
        if (!hostDefinition || !eachSpec.hosts.includes(host)) {
            throw new Error(
                `Unsupported ${eachSpec.name} plugin host ${host}: this installer knows ${eachSpec.hosts.join(', ')}.`,
            );
        }
    }
    const [firstSpec] = allSpecs;
    const otherMarketplaceSpec = allSpecs.find(
        eachSpec => eachSpec.marketplaceRepository !== firstSpec.marketplaceRepository,
    );
    if (otherMarketplaceSpec) {
        throw new Error(
            `${otherMarketplaceSpec.name} comes from ${otherMarketplaceSpec.marketplaceRepository}, `
            + `and one plan installs from ${firstSpec.marketplaceRepository} only.`,
        );
    }
    const allSparsePaths = [...new Set(allSpecs.flatMap(eachSpec => eachSpec.sparsePaths))];
    const sparseArguments = allSparsePaths.length > 0 ? ['--sparse', ...allSparsePaths] : [];
    const marketplaceAddCommand = ['plugin', 'marketplace', 'add', firstSpec.marketplaceRepository, ...sparseArguments];
    const allPluginInstallCommands = allSpecs.map(
        eachSpec => [
            'plugin',
            hostDefinition.installVerb,
            eachSpec.pluginIdentifier,
            ...hostDefinition.installScopeArguments,
        ],
    );
    const refreshCommands = hostDefinition.updateVerb
        ? [
            marketplaceAddCommand,
            ['plugin', 'marketplace', hostDefinition.updateVerb, firstSpec.marketplaceName],
            ...allPluginInstallCommands,
            ...allSpecs.map(eachSpec => ['plugin', hostDefinition.updateVerb, eachSpec.pluginIdentifier, '--scope', 'user']),
        ]
        : [];
    return {
        executable: hostDefinition.executable,
        executableVariable: hostDefinition.executableVariable,
        homeVariable: hostDefinition.homeVariable,
        refreshCommands,
        removalCommands: [
            ...allSpecs.map(eachSpec => ['plugin', hostDefinition.uninstallVerb, eachSpec.pluginIdentifier]),
            ['plugin', 'marketplace', 'remove', firstSpec.marketplaceName],
        ],
        commands: [marketplaceAddCommand, ...allPluginInstallCommands],
    };
}

/**
 * Decide whether a full install also installs one marketplace plugin.
 *
 * The step reaches the network for the marketplace repository. The spec's
 * opt-out flag on the command line, or its opt-out variable set to `0` in the
 * environment, turns it off for an air-gapped or offline run.
 *
 * @param {typeof PSTACK_PLUGIN_SPEC} spec The plugin to install.
 * @param {string[]} [argumentList] The command-line arguments after the script.
 * @param {Record<string, string|undefined>} [environment] The process environment.
 * @returns {boolean} True when this run installs the plugin.
 */
export function shouldInstallMarketplacePlugin(
    spec,
    argumentList = process.argv.slice(2),
    environment = process.env,
) {
    if (argumentList.includes(spec.optOutFlag)) return false;
    return environment[spec.optOutVariable] !== '0';
}

function pluginMenuAutoUpdate(settingsPath, marketplaceName) {
    const knownMarketplacesPath = join(dirname(settingsPath), 'plugins', 'known_marketplaces.json');
    try {
        return JSON.parse(readFileSync(knownMarketplacesPath, 'utf8'))?.[marketplaceName]?.autoUpdate;
    } catch {
        return undefined;
    }
}

/**
 * Tell whether the user switched auto-update off for one plugin's marketplace.
 *
 * The settings entry decides when it holds a value, as it does in Claude Code.
 * Otherwise the `/plugin` menu's record in `known_marketplaces.json` decides.
 * Read this before the plugin install, which can drop and re-add the
 * marketplace and lose both records.
 *
 * @param {typeof SESSION_STRIP_PLUGIN_SPEC} spec The plugin whose marketplace is read.
 * @param {string} settingsPath The absolute user settings.json path.
 * @returns {boolean} True when auto-update is switched off.
 */
export function isMarketplaceAutoUpdateOff(spec, settingsPath) {
    const { extraKnownMarketplaces } = loadClaudeSettingsObject(settingsPath);
    const settingsValue = extraKnownMarketplaces?.[spec.marketplaceName]?.autoUpdate;
    return (settingsValue ?? pluginMenuAutoUpdate(settingsPath, spec.marketplaceName)) === false;
}

/**
 * Write the auto-update choice for one plugin's marketplace to a user settings file.
 *
 * Claude Code leaves auto-update off for a third-party marketplace, so the step
 * writes `autoUpdate` on the marketplace entry, which covers every plugin of
 * that marketplace. A value already present stays. The spec's opt-out skips the
 * step.
 *
 * @param {typeof SESSION_STRIP_PLUGIN_SPEC} spec The plugin whose marketplace updates itself.
 * @param {string} settingsPath The absolute user settings.json path.
 * @param {boolean} shouldAutoUpdate The value to write when the entry holds none.
 * @param {string[]} [argumentList] The installer's command-line arguments.
 * @param {Record<string, string|undefined>} [environment] The process environment.
 * @returns {{addedKeys: string[]}} Each setting this run wrote.
 */
export function writeMarketplaceAutoUpdate(
    spec,
    settingsPath,
    shouldAutoUpdate,
    argumentList = process.argv.slice(2),
    environment = process.env,
) {
    if (!shouldInstallMarketplacePlugin(spec, argumentList, environment)) return { addedKeys: [] };
    const settingsText = readClaudeSettingsText(settingsPath);
    const settings = loadClaudeSettingsObject(settingsPath, settingsText);
    settings.extraKnownMarketplaces ??= {};
    if (!isPlainObject(settings.extraKnownMarketplaces)) return { addedKeys: [] };
    const marketplaceEntry = settings.extraKnownMarketplaces[spec.marketplaceName] ??= {
        source: { source: 'github', repo: spec.marketplaceRepository },
    };
    if (!isPlainObject(marketplaceEntry) || marketplaceEntry.autoUpdate !== undefined) return { addedKeys: [] };
    marketplaceEntry.autoUpdate = shouldAutoUpdate;
    const indentation = hostConfigurationIndent(settingsText, '    ');
    writeFileAtomically(settingsPath, JSON.stringify(settings, null, indentation) + '\n');
    return { addedKeys: [`extraKnownMarketplaces.${spec.marketplaceName}.autoUpdate`] };
}

const ACCOUNT_SYNCED_PLUGINS_RELATIVE_PATH = join('plugins', 'synced');
const ACCOUNT_SYNC_MANIFEST_FILENAME = 'manifest.json';

/**
 * Read the plugins a Claude home already gets from its claude.ai account.
 *
 * Claude Code downloads each plugin the account enables into
 * `plugins/synced/<organization>_<account>/<plugin>` before a session starts
 * and lists it in that folder's `manifest.json`. A marketplace install of the
 * same `<plugin>@<marketplace>` identifier takes that identifier over from the
 * synced copy, so a session that listed the synced copy's skills at start can
 * no longer render them. Only plugins whose folder is on disk count.
 *
 * One home can serve several accounts, such as a desktop app session and a
 * terminal login, and a session loads only its own account's folder. A
 * plugin counts only when every account folder with a readable manifest
 * supplies it, so an account that does not sync it keeps the marketplace copy.
 * A session that starts after that install loads the plugin under every
 * account, and a session already open under a syncing account needs the
 * restart the install's notice asks for.
 *
 * @param {string|undefined} claudeRoot The Claude home.
 * @returns {Set<string>} Each plugin every synced account supplies, as `<plugin>@<marketplace>`.
 */
export function accountSyncedPluginIdentifiers(claudeRoot) {
    if (!claudeRoot) return new Set();
    const syncedDirectory = join(claudeRoot, ACCOUNT_SYNCED_PLUGINS_RELATIVE_PATH);
    if (!existsSync(syncedDirectory)) return new Set();
    const allIdentifierSetsPerAccount = [];
    for (const eachEntry of readdirSync(syncedDirectory, { withFileTypes: true })) {
        if (!eachEntry.isDirectory()) continue;
        const accountDirectory = join(syncedDirectory, eachEntry.name);
        let manifest;
        try {
            manifest = JSON.parse(readFileSync(join(accountDirectory, ACCOUNT_SYNC_MANIFEST_FILENAME), 'utf8'));
        } catch {
            continue;
        }
        const accountIdentifiers = new Set();
        const allPlugins = Array.isArray(manifest?.plugins) ? manifest.plugins : [];
        for (const eachPlugin of allPlugins) {
            const { name, marketplaceName, generation } = eachPlugin ?? {};
            if (typeof name !== 'string' || typeof marketplaceName !== 'string') continue;
            const pluginFolderName = Number.isInteger(generation) ? `${name}~g${generation}` : name;
            if (!existsSync(join(accountDirectory, pluginFolderName))) continue;
            accountIdentifiers.add(`${name}@${marketplaceName}`);
        }
        allIdentifierSetsPerAccount.push(accountIdentifiers);
    }
    if (allIdentifierSetsPerAccount.length === 0) return new Set();
    const [firstAccountIdentifiers, ...allOtherAccountIdentifiers] = allIdentifierSetsPerAccount;
    return new Set([...firstAccountIdentifiers].filter(
        eachIdentifier => allOtherAccountIdentifiers.every(eachAccount => eachAccount.has(eachIdentifier)),
    ));
}

const BARE_COMMAND_NAME_PATTERN = /^[A-Za-z0-9_][\w.-]*$/;

/**
 * Build the process launch one platform needs to run a host command.
 *
 * The hosts, `claude`, `codex` and the `npm` that installs Pele, ship on
 * Windows as a `.cmd` shim. Node's synchronous spawn rejects a batch file with
 * `EINVAL` unless a shell runs it, so Windows goes through `cmd.exe /d /s /c`
 * with the whole command line as one verbatim argument. A path carries its own
 * quotes inside that line, which is why the line is passed verbatim rather than
 * quoted again by Node. A bare name stays unquoted because `cmd.exe` hands a
 * quoted bare name to a shim as `%0`, and the shim then resolves `%~dp0`
 * against the working directory instead of its own folder. Every other
 * platform launches the executable directly.
 *
 * @param {string} executable The host command, a bare name or a path.
 * @param {string[]} commandArguments The arguments after the executable.
 * @param {string} [platform] The platform to build for.
 * @param {Record<string, string|undefined>} [environment] Supplies `ComSpec`.
 * @returns {{file: string, args: string[], windowsVerbatimArguments: boolean}} The launch.
 */
export function hostCommandInvocation(
    executable,
    commandArguments,
    platform = process.platform,
    environment = process.env,
) {
    if (platform !== 'win32') {
        return { file: executable, args: [...commandArguments], windowsVerbatimArguments: false };
    }
    const launchedExecutable = BARE_COMMAND_NAME_PATTERN.test(executable) ? executable : `"${executable}"`;
    const commandLine = [launchedExecutable, ...commandArguments].join(' ');
    return {
        file: environment.ComSpec || 'cmd.exe',
        args: ['/d', '/s', '/c', `"${commandLine}"`],
        windowsVerbatimArguments: true,
    };
}

export function runHostCommand(executable, commandArguments, options = {}) {
    const invocation = hostCommandInvocation(executable, commandArguments);
    const spawned = spawnSync(invocation.file, invocation.args, {
        encoding: 'utf8',
        env: { ...process.env, ...options.environment },
        cwd: options.cwd,
        timeout: options.timeoutMilliseconds,
        windowsVerbatimArguments: invocation.windowsVerbatimArguments,
    });
    return {
        status: spawned.status,
        stdout: spawned.stdout ?? '',
        stderr: spawned.stderr ?? '',
        error: spawned.error,
    };
}

const COMMAND_NOT_FOUND_EXIT_CODE = 9009;
const COMMAND_NOT_FOUND_PATTERN = /is not recognized as an internal or external command/;

export function namesAnAbsentCommand(outcome) {
    if (outcome.error?.code === 'ENOENT') return true;
    return outcome.status === COMMAND_NOT_FOUND_EXIT_CODE
        && COMMAND_NOT_FOUND_PATTERN.test(outcome.stderr ?? '');
}

export function singleLineDetail(text) {
    return (text ?? '').split(/\r?\n/).map(eachLine => eachLine.trim()).filter(Boolean).join(' ');
}

/**
 * Delete the clone folder an interrupted marketplace add left behind.
 *
 * Claude Code clones a marketplace into `<owner>-<repository>..clone` and
 * renames it when the clone finishes. A clone that stops partway leaves that
 * folder with its `.git/shallow.lock`, and `marketplace remove` does not
 * delete it, so every later add fails on the lock. Removing the folder
 * before the add lets the add start from an empty slot.
 *
 * @param {string|undefined} cloneDirectory The leftover clone folder.
 * @returns {boolean} True when a folder was removed.
 */
export function removeStaleMarketplaceClone(cloneDirectory) {
    if (!cloneDirectory || !existsSync(cloneDirectory)) return false;
    rmSync(cloneDirectory, { recursive: true, force: true, maxRetries: 3 });
    return true;
}

const ORPHANED_VERSION_MARKER = '.orphaned_at';

/**
 * Delete each cached plugin version the host marked as orphaned.
 *
 * Claude Code keeps an uninstalled version in its plugin cache with an
 * `.orphaned_at` marker, so the clean install deletes those versions and
 * leaves the version it just installed.
 *
 * @param {string|undefined} versionsDirectory The plugin's cache directory.
 * @returns {string[]} The version directories removed.
 */
export function removeOrphanedPluginVersions(versionsDirectory, onlyOrphaned = true) {
    if (!versionsDirectory || !existsSync(versionsDirectory)) return [];
    const removedPaths = [];
    for (const versionName of readdirSync(versionsDirectory)) {
        const versionPath = join(versionsDirectory, versionName);
        if (onlyOrphaned && !existsSync(join(versionPath, ORPHANED_VERSION_MARKER))) continue;
        rmSync(versionPath, { recursive: true, force: true, maxRetries: 3 });
        removedPaths.push(versionPath);
    }
    return removedPaths;
}

function absentHostOutcome(allSpecs, host, executable) {
    const pluginNames = allSpecs.map(eachSpec => eachSpec.name).join(', ');
    return {
        host,
        executable,
        status: 'skipped',
        warning: `${executable} is not on PATH, so ${pluginNames} was not installed for ${host}.`,
    };
}

function lockedFolderDetail(allSpecs, host, homeDirectory, errorText, findLockers) {
    const hostDefinition = HOST_DEFINITIONS[host];
    if (!namesALockedFolder(errorText) || !hostDefinition.orphanedVersionsDirectory || !homeDirectory) return '';
    return allSpecs.map(eachSpec => {
        const pluginCacheDirectory = hostDefinition.orphanedVersionsDirectory(homeDirectory, eachSpec);
        const allLockers = findLockers(pluginCacheDirectory);
        return allLockers === null ? '' : ` ${lockedFolderAdvice(pluginCacheDirectory, allLockers)}`;
    }).join('');
}

const MARKETPLACE_SOURCE_MISMATCH_PATTERN = /doesn't match its extraKnownMarketplaces entry/;
const REBUILD_REQUIRED_PATTERN = new RegExp(`${MARKETPLACE_SOURCE_MISMATCH_PATTERN.source}|Source path does not exist`);

function commandFailureDetail(outcome) {
    return singleLineDetail(outcome.stderr) || singleLineDetail(outcome.stdout)
        || outcome.error?.message || `exit ${outcome.status}`;
}

function failedCommandOutcome(allSpecs, host, homeDirectory, executable, commandArguments, outcome, findLockers) {
    const detail = commandFailureDetail(outcome);
    const lockAdvice = lockedFolderDetail(allSpecs, host, homeDirectory, detail, findLockers);
    return {
        host,
        executable,
        status: 'failed',
        warning: `${executable} ${commandArguments.join(' ')} failed: ${detail}${lockAdvice}`,
    };
}

function isMarketplaceRecorded(claudeRoot, spec, settings) {
    let allKnownMarketplaces;
    try {
        allKnownMarketplaces = JSON.parse(readFileSync(join(claudeRoot, 'plugins', 'known_marketplaces.json'), 'utf8'));
    } catch {
        return false;
    }
    const knownEntry = allKnownMarketplaces?.[spec.marketplaceName];
    return knownEntry?.source?.repo === spec.marketplaceRepository
        && settings.extraKnownMarketplaces?.[spec.marketplaceName]?.source?.repo === spec.marketplaceRepository
        && typeof knownEntry.installLocation === 'string'
        && existsSync(knownEntry.installLocation);
}

/**
 * Pick the refresh commands that change something in this Claude home.
 *
 * A marketplace clone or plugin copy the run has just fetched is already the
 * newest, and one already recorded gains nothing from an add::
 *
 *     marketplace recorded -> update    marketplace missing -> add
 *     plugin enabled -> update    plugin disabled -> install, update    plugin missing -> install
 *
 * @param {ReadonlyArray<typeof PSTACK_PLUGIN_SPEC>} allSpecs The plugins to refresh, from one marketplace.
 * @param {ReadonlyArray<ReadonlyArray<string>>} allRefreshCommands The plan's refresh commands.
 * @param {string|undefined} claudeRoot The Claude home.
 * @returns {ReadonlyArray<ReadonlyArray<string>>} The commands to run, in plan order.
 */
function neededRefreshCommands(allSpecs, allRefreshCommands, claudeRoot) {
    if (!claudeRoot) return allRefreshCommands;
    const settings = loadClaudeSettingsObject(join(claudeRoot, SETTINGS_FILE_NAME));
    const unneededMarketplaceVerb = isMarketplaceRecorded(claudeRoot, allSpecs[0], settings) ? 'add' : 'update';
    const isInstalled = identifier => holdsInstalledCopy(claudeRoot, identifier);
    return allRefreshCommands.filter(([, verb, target]) => {
        if (verb === 'marketplace') return target !== unneededMarketplaceVerb;
        if (verb === 'install') return !isInstalled(target) || settings.enabledPlugins?.[target] !== true;
        return isInstalled(target);
    });
}

function refreshInPlace(allRefreshCommands, executable, commandEnvironment, runCommand) {
    for (const commandArguments of allRefreshCommands) {
        const outcome = runCommand(executable, [...commandArguments], {
            environment: commandEnvironment,
        });
        if (namesAnAbsentCommand(outcome)) return { state: 'absent' };
        if (outcome.status !== 0 || outcome.error) return { state: 'failed', commandArguments, outcome };
    }
    return { state: 'refreshed' };
}

function removeOrphanedVersionsForHost(allSpecs, host, homeDirectory) {
    const hostDefinition = HOST_DEFINITIONS[host];
    if (!hostDefinition.orphanedVersionsDirectory || !homeDirectory) return;
    for (const eachSpec of allSpecs) {
        removeOrphanedPluginVersions(hostDefinition.orphanedVersionsDirectory(homeDirectory, eachSpec));
    }
}

const INSTALLED_PLUGINS_RELATIVE_PATH = join('plugins', 'installed_plugins.json');

function readInstalledPluginsRegistry(claudeRoot) {
    const registryPath = join(claudeRoot, INSTALLED_PLUGINS_RELATIVE_PATH);
    if (!existsSync(registryPath)) return null;
    try {
        const parsedText = readFileSync(registryPath, 'utf8');
        const parsed = JSON.parse(parsedText);
        return isPlainObject(parsed) && isPlainObject(parsed.plugins) ? { registryPath, parsedText, parsed } : null;
    } catch {
        return null;
    }
}

function installedPluginEntries(claudeRoot, pluginIdentifier) {
    const allEntries = readInstalledPluginsRegistry(claudeRoot)?.parsed.plugins[pluginIdentifier];
    return Array.isArray(allEntries) ? allEntries : [];
}

/**
 * Read whether the home folder's project install of one plugin pins an older version than the user install.
 *
 * A session started in a folder whose `.claude/settings.json` enables a
 * plugin records a project-scope install for that folder at the version
 * then cached. For the folder that holds the Claude home, that settings file
 * is the user settings file, so a session started there gives every enabled
 * plugin such an entry. `plugin update --scope user` leaves the entry alone,
 * and a session under that folder keeps loading the pinned version. Other
 * folders enable a plugin in their own settings, so their entries stay theirs.
 *
 * @param {string|undefined} claudeRoot The Claude home.
 * @param {string} pluginIdentifier The plugin as `<plugin>@<marketplace>`.
 * @returns {string|null} The home folder when its entry differs from the user version, else null.
 */
export function staleHomeFolderInstall(claudeRoot, pluginIdentifier) {
    if (!claudeRoot) return null;
    const allEntries = installedPluginEntries(claudeRoot, pluginIdentifier);
    const userVersion = allEntries.find(eachEntry => eachEntry?.scope === 'user')?.version;
    if (!userVersion) return null;
    const homeFolder = dirname(resolve(claudeRoot));
    const isStaleHomeEntry = eachEntry => eachEntry?.scope === 'project'
        && typeof eachEntry.projectPath === 'string'
        && resolve(eachEntry.projectPath).toLowerCase() === homeFolder.toLowerCase()
        && eachEntry.version !== userVersion;
    return allEntries.some(isStaleHomeEntry) ? homeFolder : null;
}

function updateStaleHomeFolderInstalls(allSpecs, executable, commandEnvironment, homeDirectory, runCommand) {
    const allFailures = [];
    for (const eachSpec of allSpecs) {
        const homeFolder = staleHomeFolderInstall(homeDirectory, eachSpec.pluginIdentifier);
        if (!homeFolder) continue;
        const outcome = runCommand(
            executable,
            ['plugin', 'update', eachSpec.pluginIdentifier, '--scope', 'project'],
            { environment: commandEnvironment, cwd: homeFolder },
        );
        if (outcome.status !== 0 || outcome.error) {
            allFailures.push(`${eachSpec.pluginIdentifier} in ${homeFolder}: ${commandFailureDetail(outcome)}`);
        }
    }
    return allFailures;
}

function installedHostOutcome(allSpecs, host, homeDirectory, executable, commandEnvironment, runCommand) {
    const allFailures = HOST_DEFINITIONS[host].updateVerb
        ? updateStaleHomeFolderInstalls(allSpecs, executable, commandEnvironment, homeDirectory, runCommand)
        : [];
    removeOrphanedVersionsForHost(allSpecs, host, homeDirectory);
    const warning = allFailures.length > 0
        ? `The home folder's project install still pins an older version: ${allFailures.join('; ')}`
        : null;
    return { host, executable, status: 'installed', warning };
}

function accountSyncedHostOutcome(allSyncedSpecs, host, executable) {
    const pluginNames = allSyncedSpecs.map(eachSpec => eachSpec.name).join(', ');
    return {
        host,
        executable,
        status: 'skipped',
        warning: `${pluginNames} comes from this ${host} home's account plugin sync, so the marketplace install was skipped.`,
    };
}

/**
 * Run a plugin removal and put back each saved plugin option it dropped.
 *
 * `claude plugin uninstall` and `claude plugin marketplace remove` both delete
 * the `pluginConfigs` entry of every plugin they take out. Every dropped entry
 * comes back, including one for a plugin this run does not install again. When
 * the entries cannot be put back, a warning names the settings file and the
 * caller goes on, so the plugin is still installed again.
 *
 * @template Outcome
 * @param {string|undefined} homeDirectory The Claude home, which holds the settings file. Without one, only the removal runs.
 * @param {() => Outcome} runRemoval The step that runs the removal commands.
 * @returns {Outcome} What the removal step returned.
 */
function keepPluginOptions(homeDirectory, runRemoval) {
    if (!homeDirectory) return runRemoval();
    const settingsPath = join(homeDirectory, SETTINGS_FILE_NAME);
    const { pluginConfigs: savedConfigs } = loadClaudeSettingsObject(settingsPath);
    try {
        return runRemoval();
    } finally {
        if (isPlainObject(savedConfigs)) {
            try {
                restorePluginConfigs(settingsPath, savedConfigs);
            } catch (error) {
                console.warn(`Could not put saved plugin options back in ${settingsPath}: ${error.message}`);
            }
        }
    }
}

function restorePluginConfigs(settingsPath, savedConfigs) {
    const settingsText = readClaudeSettingsText(settingsPath);
    const settings = loadClaudeSettingsObject(settingsPath, settingsText);
    const remainingConfigs = settings.pluginConfigs ?? {};
    if (Object.keys(savedConfigs).every(eachIdentifier => Object.hasOwn(remainingConfigs, eachIdentifier))) return;
    settings.pluginConfigs = { ...savedConfigs, ...remainingConfigs };
    const indentation = hostConfigurationIndent(settingsText, '    ');
    writeFileAtomically(settingsPath, JSON.stringify(settings, null, indentation) + '\n');
}

/**
 * Give each replacement the saved options of the old copy it replaces, before the removal drops them.
 *
 * The newest old copy wins, and a replacement that has options keeps its own.
 *
 * @param {string} claudeRoot The Claude home, which holds the settings file.
 * @param {ReadonlyArray<{name: string, pluginIdentifier: string}>} allReplacedSpecs The old copies, oldest first.
 * @returns {void}
 */
export function carryReplacedPluginOptions(claudeRoot, allReplacedSpecs) {
    const settingsPath = join(claudeRoot, SETTINGS_FILE_NAME);
    const savedConfigs = loadClaudeSettingsObject(settingsPath).pluginConfigs ?? {};
    restorePluginConfigs(settingsPath, Object.fromEntries(
        allReplacedSpecs
            .filter(eachSpec => Object.hasOwn(savedConfigs, eachSpec.pluginIdentifier))
            .map(eachSpec => [`${eachSpec.name}@${MODS_FRAMEWORK_MARKETPLACE_NAME}`, savedConfigs[eachSpec.pluginIdentifier]]),
    ));
}

function removeMarketplaceCopiesOfSyncedPlugins(allSyncedSpecs, homeDirectory, environment, runCommand) {
    if (allSyncedSpecs.length === 0) return;
    keepPluginOptions(homeDirectory, () => removeRetiredMarketplacePlugins(
        allSyncedSpecs, { claudeRoot: homeDirectory, environment }, { runCommand },
    ));
}

function identifiersLeftToAccountSync(allRequestedSpecs, host, homeDirectory, environment) {
    const definition = HOST_DEFINITIONS[host];
    const allSyncedIdentifiers = definition.accountSyncedPluginIdentifiers?.(homeDirectory) ?? new Set();
    const isCloudSession = environment[CLOUD_SESSION_VARIABLE]?.trim().toLowerCase() === 'true';
    if (!isCloudSession) return allSyncedIdentifiers;
    for (const eachSpec of allRequestedSpecs) {
        if (!allSyncedIdentifiers.has(eachSpec.pluginIdentifier)) continue;
        if (holdsInstalledCopy(homeDirectory, eachSpec.pluginIdentifier)) {
            allSyncedIdentifiers.delete(eachSpec.pluginIdentifier);
        }
    }
    return allSyncedIdentifiers;
}

function holdsInstalledCopy(claudeRoot, pluginIdentifier) {
    return installedPluginEntries(claudeRoot, pluginIdentifier).some(
        eachEntry => eachEntry?.scope === 'user'
            && typeof eachEntry.installPath === 'string'
            && existsSync(eachEntry.installPath)
            && !existsSync(join(eachEntry.installPath, ORPHANED_VERSION_MARKER)),
    );
}

function installForHost(allRequestedSpecs, host, homeDirectory, environment, runCommand, findLockers) {
    const requestedPlan = marketplacePluginsPlan(allRequestedSpecs, host);
    const executable = environment[requestedPlan.executableVariable] || requestedPlan.executable;
    const allSyncedIdentifiers = identifiersLeftToAccountSync(allRequestedSpecs, host, homeDirectory, environment);
    const allSpecs = allRequestedSpecs.filter(eachSpec => !allSyncedIdentifiers.has(eachSpec.pluginIdentifier));
    removeMarketplaceCopiesOfSyncedPlugins(
        allRequestedSpecs.filter(eachSpec => allSyncedIdentifiers.has(eachSpec.pluginIdentifier)),
        homeDirectory,
        environment,
        runCommand,
    );
    if (allSpecs.length === 0) return accountSyncedHostOutcome(allRequestedSpecs, host, executable);
    const plan = allSpecs.length === allRequestedSpecs.length ? requestedPlan : marketplacePluginsPlan(allSpecs, host);
    const commandEnvironment = { [plan.homeVariable]: homeDirectory };
    const staleCloneDirectory = HOST_DEFINITIONS[host].staleCloneDirectory;
    if (staleCloneDirectory && homeDirectory) {
        removeStaleMarketplaceClone(staleCloneDirectory(homeDirectory, allSpecs[0]));
    }
    if (plan.refreshCommands.length > 0) {
        const allRefreshCommands = neededRefreshCommands(allSpecs, plan.refreshCommands, homeDirectory);
        const refreshOutcome = refreshInPlace(allRefreshCommands, executable, commandEnvironment, runCommand);
        if (refreshOutcome.state === 'absent') return absentHostOutcome(allSpecs, host, executable);
        if (refreshOutcome.state === 'refreshed') {
            return installedHostOutcome(allSpecs, host, homeDirectory, executable, commandEnvironment, runCommand);
        }
        const refreshOutput = `${refreshOutcome.outcome.stderr ?? ''}\n${refreshOutcome.outcome.stdout ?? ''}`;
        const marketplaceIsShared = allSpecs.some(eachSpec => eachSpec.sharesMarketplace);
        const sourceMismatchOnAdd = refreshOutcome.commandArguments === plan.refreshCommands[0]
            && MARKETPLACE_SOURCE_MISMATCH_PATTERN.test(refreshOutput);
        if (marketplaceIsShared && sourceMismatchOnAdd) {
            const knownMarketplaceOutcome = refreshInPlace(
                plan.refreshCommands.slice(1), executable, commandEnvironment, runCommand,
            );
            if (knownMarketplaceOutcome.state === 'refreshed') {
                return installedHostOutcome(allSpecs, host, homeDirectory, executable, commandEnvironment, runCommand);
            }
            if (knownMarketplaceOutcome.state === 'absent') return absentHostOutcome(allSpecs, host, executable);
            return failedCommandOutcome(
                allSpecs, host, homeDirectory, executable,
                knownMarketplaceOutcome.commandArguments, knownMarketplaceOutcome.outcome, findLockers,
            );
        }
        if (marketplaceIsShared || !REBUILD_REQUIRED_PATTERN.test(refreshOutput)) {
            return failedCommandOutcome(
                allSpecs, host, homeDirectory, executable,
                refreshOutcome.commandArguments, refreshOutcome.outcome, findLockers,
            );
        }
    }
    const claudeHomeDirectory = host === 'claude' ? homeDirectory : undefined;
    const isHostAbsent = keepPluginOptions(claudeHomeDirectory, () => plan.removalCommands.some(
        eachCommand => namesAnAbsentCommand(runCommand(executable, [...eachCommand], {
            environment: commandEnvironment,
        })),
    ));
    if (isHostAbsent) return absentHostOutcome(allSpecs, host, executable);
    if (staleCloneDirectory && homeDirectory) {
        removeStaleMarketplaceClone(staleCloneDirectory(homeDirectory, allSpecs[0]));
    }
    for (const commandArguments of plan.commands) {
        const outcome = runCommand(executable, [...commandArguments], {
            environment: commandEnvironment,
        });
        if (namesAnAbsentCommand(outcome)) return absentHostOutcome(allSpecs, host, executable);
        if (outcome.status !== 0 || outcome.error) {
            return failedCommandOutcome(
                allSpecs, host, homeDirectory, executable, commandArguments, outcome, findLockers,
            );
        }
    }
    return installedHostOutcome(allSpecs, host, homeDirectory, executable, commandEnvironment, runCommand);
}

/**
 * Build the notice that tells the user to restart each session the install reached.
 *
 * A running Claude Code or Codex session keeps the plugin files it loaded at
 * start, so a plugin installed or updated under it stays unavailable there
 * until the session restarts.
 *
 * @param {ReadonlyArray<typeof PSTACK_PLUGIN_SPEC>} allSpecs The plugins the install wrote.
 * @param {ReadonlyArray<string>} allInstalledHosts The hosts the install reached.
 * @returns {string} The restart notice.
 */
export function restartNotice(allSpecs, allInstalledHosts) {
    const pluginLabels = allSpecs.map(eachSpec => eachSpec.label).join(', ');
    return `Restart each open ${allInstalledHosts.join(' and ')} session to load ${pluginLabels}. `
        + 'A running session keeps the plugin version it loaded at start.';
}

/**
 * Install a set of plugins from one marketplace into each host's own home.
 *
 * Claude Code refreshes in place: it updates a marketplace and plugin the home
 * already holds, and adds or installs one it lacks. An installed plugin stays installed and enabled
 * through the run, so a session that starts mid-run still loads it, and a
 * failed refresh command reports the host failed and leaves the prior version
 * in place. Two refresh errors need a rebuild: a source that no longer
 * matches the settings entry, and a source path the sparse clone lacks. The
 * host reads either from the failing refresh command's output, then falls
 * back to the clean install Codex always runs: it removes every plugin in the
 * set and then the marketplace, so an older version never survives beside the
 * new one, and adds them again. Plugin options saved in the Claude settings
 * file are put back after the removal. A removal that finds nothing to remove exits
 * non-zero on a fresh home, and the install goes on. A spec that marks its
 * marketplace as shared skips the rebuild, because removing that marketplace
 * would uninstall plugins this run does not own. When the shared marketplace
 * is already known under another source, the add fails on the mismatch and
 * the host runs the rest of the refresh against the known entry; any other
 * refresh failure reports the host failed.
 * Before each Claude marketplace add, the install deletes the half-made clone
 * folder an interrupted earlier add left, so the add starts in an empty slot.
 * A Claude home where every synced account already supplies a plugin keeps
 * that synced copy: the install uninstalls a marketplace copy an earlier run
 * left under the same identifier, installs nothing for it, and the host
 * reports skipped when the sync supplies every plugin in the set.
 * A cloud session is the exception for a plugin whose marketplace copy the
 * home already holds: the session loaded that copy, so a later run keeps it
 * and updates it from the marketplace.
 * After a Claude install, the home folder's project-scope install of a
 * plugin, when it pins an older version than the user install, is updated
 * from inside that folder, and a failed update is reported in the warning.
 *
 * Each host is one member of the batch. A host without its command-line tool
 * is skipped and a host whose command fails is reported, so the rules, hooks,
 * and skills this run already wrote still reach their durable places. An
 * absent tool arrives as a spawn `ENOENT` on other platforms and as
 * `cmd.exe`'s command-not-found exit code on Windows, and both read as
 * skipped. When a host cannot replace a plugin folder because something holds
 * it, the warning names each process that holds it, so the user knows what to
 * close before running the install again. When any host installs, the step
 * prints one restart notice, because an open session keeps the plugin
 * version it loaded at start.
 *
 * @param {ReadonlyArray<typeof PSTACK_PLUGIN_SPEC>} allSpecs The plugins to install, from one marketplace.
 * @param {object} [options] Install targets.
 * @param {string} [options.claudeRoot] The managed Claude root to install into.
 * @param {string} [options.codexHome] The Codex home to install into.
 * @param {string[]} [options.hosts] The hosts to install. Defaults to the hosts every spec names.
 * @param {Record<string, string|undefined>} [options.environment] The process environment.
 * @param {object} [dependencies] Seams for the command runner, the folder locker search, and the line writer.
 * @returns {{status: string, hosts: object[], warning: string|null, restartNotice: string|null}} The outcome per host.
 */
export function installMarketplacePlugins(allSpecs, options = {}, dependencies = {}) {
    const environment = options.environment ?? process.env;
    const runCommand = dependencies.runCommand ?? runHostCommand;
    const findLockers = dependencies.findLockers ?? findFolderLockers;
    const homeDirectories = { claude: options.claudeRoot, codex: options.codexHome };
    const hosts = options.hosts ?? allSpecs[0].hosts.filter(
        eachHost => allSpecs.every(eachSpec => eachSpec.hosts.includes(eachHost)),
    );
    const hostOutcomes = hosts.map(host => installForHost(
        allSpecs,
        host,
        homeDirectories[host],
        environment,
        runCommand,
        findLockers,
    ));
    const failedCount = hostOutcomes.filter(outcome => outcome.status === 'failed').length;
    const installedCount = hostOutcomes.filter(outcome => outcome.status === 'installed').length;
    const status = failedCount > 0 ? 'failed' : (installedCount > 0 ? 'installed' : 'skipped');
    const warnings = hostOutcomes.map(outcome => outcome.warning).filter(Boolean);
    const allInstalledHosts = hostOutcomes
        .filter(outcome => outcome.status === 'installed')
        .map(outcome => outcome.host);
    const notice = allInstalledHosts.length > 0 ? restartNotice(allSpecs, allInstalledHosts) : null;
    if (notice) {
        const writeLine = dependencies.writeLine ?? (line => console.log(line));
        writeLine(notice);
    }
    return { status, hosts: hostOutcomes, warning: warnings.join(' ') || null, restartNotice: notice };
}

function deduplicatedRegistryEntries(rawEntries) {
    if (!Array.isArray(rawEntries)) return [];
    const seenKeys = new Set();
    const entries = [];
    for (const eachEntry of rawEntries) {
        if (!isPlainObject(eachEntry)) continue;
        const scope = typeof eachEntry.scope === 'string' && eachEntry.scope ? eachEntry.scope : 'user';
        const projectPath = typeof eachEntry.projectPath === 'string' ? eachEntry.projectPath : '';
        const dedupKey = `${scope}\0${projectPath}`;
        if (seenKeys.has(dedupKey)) continue;
        seenKeys.add(dedupKey);
        entries.push({ scope, projectPath });
    }
    return entries;
}

function pruneDeadRegistryEntries(claudeRoot, pluginIdentifier, deadEntries) {
    const registry = readInstalledPluginsRegistry(claudeRoot);
    if (!registry) return;
    const currentEntries = registry.parsed.plugins[pluginIdentifier];
    if (!Array.isArray(currentEntries)) return;
    const remainingEntries = currentEntries.filter(
        eachEntry => !deadEntries.some(
            dead => dead.scope === (typeof eachEntry?.scope === 'string' && eachEntry.scope ? eachEntry.scope : 'user')
                && dead.projectPath === (typeof eachEntry?.projectPath === 'string' ? eachEntry.projectPath : ''),
        ),
    );
    if (remainingEntries.length === currentEntries.length) return;
    if (remainingEntries.length === 0) {
        delete registry.parsed.plugins[pluginIdentifier];
    } else {
        registry.parsed.plugins[pluginIdentifier] = remainingEntries;
    }
    const indentation = hostConfigurationIndent(registry.parsedText, '  ');
    writeFileAtomically(registry.registryPath, JSON.stringify(registry.parsed, null, indentation) + '\n');
}

function pruneRetiredEnabledPlugin(claudeRoot, pluginIdentifier) {
    const settingsPath = join(claudeRoot, SETTINGS_FILE_NAME);
    if (!existsSync(settingsPath)) return false;
    try {
        const settingsText = readClaudeSettingsText(settingsPath);
        const settings = loadClaudeSettingsObject(settingsPath, settingsText);
        if (!isPlainObject(settings.enabledPlugins) || !Object.hasOwn(settings.enabledPlugins, pluginIdentifier)) {
            return false;
        }
        delete settings.enabledPlugins[pluginIdentifier];
        writeFileAtomically(settingsPath, JSON.stringify(settings, null, hostConfigurationIndent(settingsText, '    ')) + '\n');
        return true;
    } catch {
        return false;
    }
}

function clearVersionsDirectory(versionsDirectory, onlyOrphaned) {
    const removedPaths = removeOrphanedPluginVersions(versionsDirectory, onlyOrphaned);
    if ((removedPaths.length > 0 || !onlyOrphaned) && existsSync(versionsDirectory) && readdirSync(versionsDirectory).length === 0) {
        rmSync(versionsDirectory, { recursive: true, force: true, maxRetries: 3 });
    }
    return removedPaths;
}

function runProjectScopedUninstall(executable, commandArguments, commandEnvironment, projectPath, runCommand) {
    const outcome = runCommand(executable, commandArguments, { environment: commandEnvironment, cwd: projectPath });
    if (outcome.status === 0 && !outcome.error) return outcome;
    let canonicalPath = projectPath;
    try {
        canonicalPath = (realpathSync.native || realpathSync)(projectPath);
    } catch {}
    if (canonicalPath === projectPath || !/not installed in (?:project|local) scope/i.test(commandFailureDetail(outcome))) {
        return outcome;
    }
    return runCommand(executable, commandArguments, { environment: commandEnvironment, cwd: canonicalPath });
}

function uninstallRecordedEntries(entries, pluginIdentifier, executable, uninstallVerb, claudeRoot, runCommand) {
    const commandEnvironment = { [HOST_DEFINITIONS.claude.homeVariable]: claudeRoot };
    const deadEntries = [];
    const failedDetails = [];
    let isHostAbsent = false;
    for (const eachEntry of entries) {
        const isScopedProject = eachEntry.scope === 'project' || eachEntry.scope === 'local';
        if (isScopedProject && (!eachEntry.projectPath || !existsSync(eachEntry.projectPath))) {
            deadEntries.push(eachEntry);
            continue;
        }
        const commandArguments = eachEntry.scope === 'user'
            ? ['plugin', uninstallVerb, pluginIdentifier]
            : ['plugin', uninstallVerb, pluginIdentifier, '--scope', eachEntry.scope];
        const outcome = isScopedProject
            ? runProjectScopedUninstall(executable, commandArguments, commandEnvironment, eachEntry.projectPath, runCommand)
            : runCommand(executable, commandArguments, { environment: commandEnvironment });
        if (namesAnAbsentCommand(outcome)) {
            isHostAbsent = true;
            break;
        }
        if (outcome.status !== 0 || outcome.error) {
            failedDetails.push(commandFailureDetail(outcome));
        }
    }
    if (!isHostAbsent && deadEntries.length > 0) {
        pruneDeadRegistryEntries(claudeRoot, pluginIdentifier, deadEntries);
    }
    return { isHostAbsent, failedDetails };
}

/**
 * Uninstall each retired plugin a Claude home still holds.
 *
 * When `installed_plugins.json` is readable, each recorded scope entry is
 * uninstalled in its own scope and project folder, dead project-folder records
 * are pruned from the registry, and leftover cache folders with no remaining
 * registry entry are deleted without calling the CLI. When `installed_plugins.json`
 * is absent or unreadable, a home with non-orphaned cached versions falls back
 * to `claude plugin uninstall` and deletes orphaned versions afterward. When
 * `options.pruneEnabledPlugins` is true and no registry entry remains, the
 * retired plugin key is also removed from `settings.json` `enabledPlugins`.
 *
 * @param {ReadonlyArray<{name: string, marketplaceName: string, pluginIdentifier: string}>} allRetiredSpecs The retired plugins.
 * @param {object} options Removal targets.
 * @param {string|undefined} options.claudeRoot The managed Claude root.
 * @param {boolean} [options.pruneEnabledPlugins] Remove retired `enabledPlugins` keys from user `settings.json` when no install remains.
 * @param {Record<string, string|undefined>} [options.environment] The process environment.
 * @param {object} [dependencies] Seams for the command runner.
 * @returns {{removedIdentifiers: string[], removedVersionPaths: string[], failedRemovals: Array<{pluginIdentifier: string, detail: string}>}} What the step removed and what it could not.
 */
export function removeRetiredMarketplacePlugins(allRetiredSpecs, options, dependencies = {}) {
    const environment = options.environment ?? process.env;
    const runCommand = dependencies.runCommand ?? runHostCommand;
    const hostDefinition = HOST_DEFINITIONS.claude;
    const executable = environment[hostDefinition.executableVariable] || hostDefinition.executable;
    const removedIdentifiers = [];
    const removedVersionPaths = [];
    const failedRemovals = [];
    if (!options.claudeRoot) return { removedIdentifiers, removedVersionPaths, failedRemovals };
    const registry = readInstalledPluginsRegistry(options.claudeRoot);
    for (const eachSpec of allRetiredSpecs) {
        const versionsDirectory = hostDefinition.orphanedVersionsDirectory(options.claudeRoot, eachSpec);
        if (registry) {
            const entries = deduplicatedRegistryEntries(registry.parsed.plugins[eachSpec.pluginIdentifier]);
            if (entries.length === 0) {
                const removedCache = clearVersionsDirectory(versionsDirectory, false);
                removedVersionPaths.push(...removedCache);
                const removedSetting = options.pruneEnabledPlugins
                    ? pruneRetiredEnabledPlugin(options.claudeRoot, eachSpec.pluginIdentifier)
                    : false;
                if (removedCache.length > 0 || removedSetting) removedIdentifiers.push(eachSpec.pluginIdentifier);
                continue;
            }
            const { isHostAbsent, failedDetails } = uninstallRecordedEntries(
                entries, eachSpec.pluginIdentifier, executable, hostDefinition.uninstallVerb, options.claudeRoot, runCommand,
            );
            if (isHostAbsent) break;
            removedVersionPaths.push(...clearVersionsDirectory(versionsDirectory, true));
            if (failedDetails.length > 0) {
                failedRemovals.push({ pluginIdentifier: eachSpec.pluginIdentifier, detail: failedDetails.join('; ') });
                continue;
            }
            removedIdentifiers.push(eachSpec.pluginIdentifier);
            if (installedPluginEntries(options.claudeRoot, eachSpec.pluginIdentifier).length === 0) {
                removedVersionPaths.push(...clearVersionsDirectory(versionsDirectory, false));
                if (options.pruneEnabledPlugins) pruneRetiredEnabledPlugin(options.claudeRoot, eachSpec.pluginIdentifier);
            }
            continue;
        }
        removedVersionPaths.push(...clearVersionsDirectory(versionsDirectory, true));
        if (!existsSync(versionsDirectory) || readdirSync(versionsDirectory).length === 0) continue;
        const outcome = runCommand(
            executable,
            ['plugin', hostDefinition.uninstallVerb, eachSpec.pluginIdentifier],
            { environment: { [hostDefinition.homeVariable]: options.claudeRoot } },
        );
        if (namesAnAbsentCommand(outcome)) break;
        if (outcome.status !== 0 || outcome.error) {
            failedRemovals.push({ pluginIdentifier: eachSpec.pluginIdentifier, detail: commandFailureDetail(outcome) });
            continue;
        }
        removedIdentifiers.push(eachSpec.pluginIdentifier);
        removedVersionPaths.push(...clearVersionsDirectory(versionsDirectory, true));
    }
    return { removedIdentifiers, removedVersionPaths, failedRemovals };
}
