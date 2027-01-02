import { test } from 'node:test';
import { strict as assert } from 'node:assert';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import {
    MODS_FRAMEWORK_MARKETPLACE_REPOSITORY,
    PSTACK_MARKETPLACE_REPOSITORY,
    PSTACK_PLUGIN_HOSTS,
    PSTACK_PLUGIN_IDENTIFIER,
    ALL_REPLACED_PLUGIN_SPECS,
    ALL_RETIRED_PLUGIN_SPECS,
    DRAWER_CORE_PLUGIN_SPEC,
    IBELICK_SKILLS_MARKETPLACE_REPOSITORY,
    IBELICK_SKILLS_PLUGIN_HOSTS,
    IBELICK_SKILLS_PLUGIN_IDENTIFIER,
    IBELICK_SKILLS_PLUGIN_SPEC,
    PSTACK_PLUGIN_SPEC,
    SESSION_STRIP_PLUGIN_SPEC,
    SECURITY_GUIDANCE_PLUGIN_SPEC,
    SUBAGENT_MODELS_PLUGIN_SPEC,
    USAGE_WRAPUP_PLUGIN_SPEC,
    accountSyncedPluginIdentifiers,
    writeMarketplaceAutoUpdate,
    hostCommandInvocation,
    installMarketplacePlugins,
    marketplacePluginsPlan,
    modsFrameworkPluginSpecs,
    removeOrphanedPluginVersions,
    removeStaleMarketplaceClone,
    removeRetiredMarketplacePlugins,
    replacedSpecsToRemove,
    restartNotice,
    runHostCommand,
    shouldInstallMarketplacePlugin,
} from './install-pstack-plugin.mjs';

function recordingRunner(outcomeForCommand = () => ({ status: 0, stderr: '' })) {
    const calls = [];
    return {
        calls,
        runCommand(executable, commandArguments, options) {
            calls.push({ executable, commandArguments, environment: options.environment, cwd: options.cwd });
            return outcomeForCommand(executable, commandArguments);
        },
    };
}

const ROOTS = Object.freeze({
    claudeRoot: '/managed/.claude',
    codexHome: '/managed/.codex',
    environment: {},
});

const WINDOWS_ENVIRONMENT = Object.freeze({ ComSpec: 'C:\\Windows\\system32\\cmd.exe' });

test('the Claude plan carries the two documented plugin commands', () => {
    const plan = marketplacePluginsPlan([PSTACK_PLUGIN_SPEC], 'claude');
    assert.equal(plan.executable, 'claude');
    assert.deepEqual(plan.commands, [
        ['plugin', 'marketplace', 'add', PSTACK_MARKETPLACE_REPOSITORY],
        ['plugin', 'install', PSTACK_PLUGIN_IDENTIFIER, '--scope', 'user'],
    ]);
});

test('the Codex plan adds the plugin with the Codex verb', () => {
    const plan = marketplacePluginsPlan([PSTACK_PLUGIN_SPEC], 'codex');
    assert.equal(plan.executable, 'codex');
    assert.deepEqual(plan.commands, [
        ['plugin', 'marketplace', 'add', PSTACK_MARKETPLACE_REPOSITORY],
        ['plugin', 'add', PSTACK_PLUGIN_IDENTIFIER],
    ]);
});

test('an unsupported host names the hosts this installer knows', () => {
    assert.throws(() => marketplacePluginsPlan([PSTACK_PLUGIN_SPEC], 'cursor'), /cursor/);
    assert.deepEqual(PSTACK_PLUGIN_HOSTS, ['claude', 'codex']);
});

test('each host installs into the managed root this run wrote', () => {
    const runner = recordingRunner();
    const outcome = installMarketplacePlugins([PSTACK_PLUGIN_SPEC], ROOTS, runner);
    assert.equal(outcome.status, 'installed');
    assert.deepEqual(runner.calls.map(call => [call.executable, ...call.commandArguments]), [
        ['claude', 'plugin', 'marketplace', 'add', PSTACK_MARKETPLACE_REPOSITORY],
        ['claude', 'plugin', 'install', PSTACK_PLUGIN_IDENTIFIER, '--scope', 'user'],
        ['codex', 'plugin', 'remove', PSTACK_PLUGIN_IDENTIFIER],
        ['codex', 'plugin', 'marketplace', 'remove', 'pstack-claude'],
        ['codex', 'plugin', 'marketplace', 'add', PSTACK_MARKETPLACE_REPOSITORY],
        ['codex', 'plugin', 'add', PSTACK_PLUGIN_IDENTIFIER],
    ]);
    assert.equal(runner.calls[0].environment.CLAUDE_CONFIG_DIR, ROOTS.claudeRoot);
    assert.equal(runner.calls[2].environment.CODEX_HOME, ROOTS.codexHome);
});

test('the Claude plan refreshes in place and Codex has no refresh commands', () => {
    assert.deepEqual(marketplacePluginsPlan([PSTACK_PLUGIN_SPEC], 'claude').refreshCommands, [
        ['plugin', 'marketplace', 'add', PSTACK_MARKETPLACE_REPOSITORY],
        ['plugin', 'marketplace', 'update', 'pstack-claude'],
        ['plugin', 'install', PSTACK_PLUGIN_IDENTIFIER, '--scope', 'user'],
        ['plugin', 'update', PSTACK_PLUGIN_IDENTIFIER, '--scope', 'user'],
    ]);
    assert.deepEqual(marketplacePluginsPlan([PSTACK_PLUGIN_SPEC], 'codex').refreshCommands, []);
});

test('a Claude refresh that passes never uninstalls the plugin or removes its marketplace', () => {
    const runner = recordingRunner();
    const outcome = installMarketplacePlugins([PSTACK_PLUGIN_SPEC], { ...ROOTS, hosts: ['claude'] }, runner);
    assert.equal(outcome.status, 'installed');
    const allRemovalCalls = runner.calls.filter(call => (
        call.commandArguments.includes('uninstall') || call.commandArguments.includes('remove')
    ));
    assert.deepEqual(allRemovalCalls, []);
});

test('a failed Claude refresh falls back to removing and adding the marketplace again', () => {
    const runner = recordingRunner((executable, commandArguments) => (
        commandArguments[2] === 'add' && runner.calls.length === 1
            ? { status: 1, stderr: "its source doesn't match its extraKnownMarketplaces entry" }
            : { status: 0, stderr: '' }));
    const outcome = installMarketplacePlugins([USAGE_WRAPUP_PLUGIN_SPEC], { ...ROOTS, hosts: ['claude'] }, runner);
    assert.equal(outcome.status, 'installed');
    assert.deepEqual(runner.calls.map(call => call.commandArguments), [
        ['plugin', 'marketplace', 'add', 'jl-cmd-projects/mod-deck'],
        ['plugin', 'uninstall', 'usage-wrapup@mod-deck'],
        ['plugin', 'marketplace', 'remove', 'mod-deck'],
        ['plugin', 'marketplace', 'add', 'jl-cmd-projects/mod-deck'],
        ['plugin', 'install', 'usage-wrapup@mod-deck', '--scope', 'user'],
    ]);
});

test('a Claude refresh error printed on standard output still triggers the rebuild', () => {
    const runner = recordingRunner((executable, commandArguments) => (
        commandArguments[2] === 'add' && runner.calls.length === 1
            ? { status: 1, stdout: "its source doesn't match its extraKnownMarketplaces entry", stderr: '' }
            : { status: 0, stderr: '' }));
    const outcome = installMarketplacePlugins([USAGE_WRAPUP_PLUGIN_SPEC], { ...ROOTS, hosts: ['claude'] }, runner);
    assert.equal(outcome.status, 'installed');
    assert.ok(runner.calls.some(call => call.commandArguments.includes('uninstall')));
});

function claudeHomeHoldingPstack(context, { isEnabled = true, isInstalled = true } = {}) {
    const claudeRoot = mkdtempSync(join(tmpdir(), 'held-pstack-'));
    context.after(() => rmSync(claudeRoot, { recursive: true, force: true }));
    const cloneDirectory = join(claudeRoot, 'plugins', 'marketplaces', 'pstack-claude');
    const installPath = join(claudeRoot, 'plugins', 'cache', 'pstack-claude', 'pstack', '1.0.0');
    mkdirSync(cloneDirectory, { recursive: true });
    mkdirSync(installPath, { recursive: true });
    const source = { source: 'github', repo: PSTACK_MARKETPLACE_REPOSITORY };
    writeFileSync(join(claudeRoot, 'plugins', 'known_marketplaces.json'), JSON.stringify({
        'pstack-claude': { source, installLocation: cloneDirectory },
    }));
    writeFileSync(join(claudeRoot, 'plugins', 'installed_plugins.json'), JSON.stringify({
        version: 2,
        plugins: isInstalled
            ? { [PSTACK_PLUGIN_IDENTIFIER]: [{ scope: 'user', installPath, version: '1.0.0' }] }
            : {},
    }));
    writeFileSync(join(claudeRoot, 'settings.json'), JSON.stringify({
        extraKnownMarketplaces: { 'pstack-claude': { source } },
        enabledPlugins: isInstalled ? { [PSTACK_PLUGIN_IDENTIFIER]: isEnabled } : {},
    }));
    return claudeRoot;
}

function claudeCommandsFor(claudeRoot) {
    const runner = recordingRunner();
    installMarketplacePlugins([PSTACK_PLUGIN_SPEC], { ...ROOTS, claudeRoot, hosts: ['claude'] }, runner);
    return runner.calls.map(call => call.commandArguments);
}

const MARKETPLACE_UPDATE = ['plugin', 'marketplace', 'update', 'pstack-claude'];
const PLUGIN_INSTALL = ['plugin', 'install', PSTACK_PLUGIN_IDENTIFIER, '--scope', 'user'];
const PLUGIN_UPDATE = ['plugin', 'update', PSTACK_PLUGIN_IDENTIFIER, '--scope', 'user'];

test('a Claude home that already holds the plugin runs only the two updates', (context) => {
    assert.deepEqual(claudeCommandsFor(claudeHomeHoldingPstack(context)), [MARKETPLACE_UPDATE, PLUGIN_UPDATE]);
});

test('a plugin turned off in a Claude home is installed again, which turns it on, and updated', (context) => {
    assert.deepEqual(
        claudeCommandsFor(claudeHomeHoldingPstack(context, { isEnabled: false })),
        [MARKETPLACE_UPDATE, PLUGIN_INSTALL, PLUGIN_UPDATE],
    );
});

test('a plugin missing from a known marketplace is installed from the updated clone', (context) => {
    assert.deepEqual(
        claudeCommandsFor(claudeHomeHoldingPstack(context, { isInstalled: false })),
        [MARKETPLACE_UPDATE, PLUGIN_INSTALL],
    );
});

test('a marketplace whose clone is gone is added again', (context) => {
    const claudeRoot = claudeHomeHoldingPstack(context);
    rmSync(join(claudeRoot, 'plugins', 'marketplaces', 'pstack-claude'), { recursive: true });
    assert.deepEqual(claudeCommandsFor(claudeRoot), [
        ['plugin', 'marketplace', 'add', PSTACK_MARKETPLACE_REPOSITORY], PLUGIN_UPDATE,
    ]);
});

test('a Claude refresh that fails on the network keeps the installed plugin and reports the failure', (context) => {
    const claudeRoot = claudeHomeHoldingPstack(context);
    const runner = recordingRunner((executable, commandArguments) => (
        commandArguments[1] === 'update'
            ? { status: 1, stderr: 'Failed to update plugin: getaddrinfo ENOTFOUND github.com' }
            : { status: 0, stderr: '' }));
    const outcome = installMarketplacePlugins([PSTACK_PLUGIN_SPEC], { ...ROOTS, claudeRoot, hosts: ['claude'] }, runner);
    assert.equal(outcome.status, 'failed');
    assert.match(outcome.hosts[0].warning, /claude plugin update pstack@pstack-claude --scope user failed: .*ENOTFOUND/);
    const allRemovalCalls = runner.calls.filter(call => (
        call.commandArguments.includes('uninstall') || call.commandArguments.includes('remove')
    ));
    assert.deepEqual(allRemovalCalls, []);
});

test('each host removes the installed plugin and marketplace before a clean install', () => {
    assert.deepEqual(marketplacePluginsPlan([PSTACK_PLUGIN_SPEC], 'claude').removalCommands, [
        ['plugin', 'uninstall', PSTACK_PLUGIN_IDENTIFIER],
        ['plugin', 'marketplace', 'remove', 'pstack-claude'],
    ]);
    assert.deepEqual(marketplacePluginsPlan([PSTACK_PLUGIN_SPEC], 'codex').removalCommands, [
        ['plugin', 'remove', PSTACK_PLUGIN_IDENTIFIER],
        ['plugin', 'marketplace', 'remove', 'pstack-claude'],
    ]);
});

test('a removal that finds nothing installed still lets the install run', () => {
    const runner = recordingRunner((executable, commandArguments) => (
        commandArguments.includes('uninstall') || commandArguments.includes('remove')
            ? { status: 1, stderr: 'not installed' }
            : commandArguments.includes('update')
                ? { status: 1, stderr: 'Source path does not exist: plugins/pstack' }
                : { status: 0, stderr: '' }));
    const outcome = installMarketplacePlugins([PSTACK_PLUGIN_SPEC], { ...ROOTS, hosts: ['claude'] }, runner);
    assert.equal(outcome.status, 'installed');
    assert.deepEqual(runner.calls.at(-1).commandArguments, ['plugin', 'install', PSTACK_PLUGIN_IDENTIFIER, '--scope', 'user']);
});

test('an absent host command skips that host and leaves the other installed', () => {
    const runner = recordingRunner((executable) => (executable === 'codex'
        ? { status: null, error: Object.assign(new Error('spawn codex ENOENT'), { code: 'ENOENT' }) }
        : { status: 0, stderr: '' }));
    const outcome = installMarketplacePlugins([PSTACK_PLUGIN_SPEC], ROOTS, runner);
    assert.equal(outcome.hosts.find(host => host.host === 'claude').status, 'installed');
    const codex = outcome.hosts.find(host => host.host === 'codex');
    assert.equal(codex.status, 'skipped');
    assert.match(codex.warning, /codex/);
    assert.equal(runner.calls.filter(call => call.executable === 'codex').length, 1);
});

test('a failing command reports that host and still installs the next one', () => {
    const runner = recordingRunner((executable, commandArguments) => (
        executable === 'claude' && commandArguments[2] === 'add'
            ? { status: 1, stderr: 'marketplace unreachable' }
            : { status: 0, stderr: '' }));
    const outcome = installMarketplacePlugins([PSTACK_PLUGIN_SPEC], ROOTS, runner);
    assert.equal(outcome.status, 'failed');
    const claude = outcome.hosts.find(host => host.host === 'claude');
    assert.equal(claude.status, 'failed');
    assert.match(claude.warning, /marketplace unreachable/);
    assert.equal(outcome.hosts.find(host => host.host === 'codex').status, 'installed');
    assert.deepEqual(runner.calls.filter(call => call.executable === 'claude').at(-1).commandArguments,
        ['plugin', 'marketplace', 'add', PSTACK_MARKETPLACE_REPOSITORY]);
});

test('should report every line of a multi-line marketplace add error', () => {
    const cloneFailure = [
        'Failed to add marketplace: Fetching the marketplace from GitHub failed on both attempts.'
            + ' HTTPS (https://github.com/jl-cmd-projects/pstack-claude.git): HTTPS clone timed out',
        '',
        'SSH (git@github.com:jl-cmd-projects/pstack-claude.git): git@github.com: Permission denied (publickey).',
        'fatal: Could not read from remote repository.',
        '',
        'Please make sure you have the correct access rights',
        'and the repository exists.',
    ].join('\r\n');
    const runner = recordingRunner((executable, commandArguments) => (
        executable === 'claude' && commandArguments[2] === 'add'
            ? { status: 1, stderr: cloneFailure }
            : { status: 0, stderr: '' }));
    const claude = installMarketplacePlugins([PSTACK_PLUGIN_SPEC], ROOTS, runner)
        .hosts.find(host => host.host === 'claude');
    assert.equal(
        claude.warning,
        `claude plugin marketplace add ${PSTACK_MARKETPLACE_REPOSITORY} failed: `
        + 'Failed to add marketplace: Fetching the marketplace from GitHub failed on both attempts.'
        + ' HTTPS (https://github.com/jl-cmd-projects/pstack-claude.git): HTTPS clone timed out'
        + ' SSH (git@github.com:jl-cmd-projects/pstack-claude.git): git@github.com: Permission denied (publickey).'
        + ' fatal: Could not read from remote repository.'
        + ' Please make sure you have the correct access rights and the repository exists.',
    );
});

test('an executable override replaces the host command for that host only', () => {
    const runner = recordingRunner();
    installMarketplacePlugins(
        [PSTACK_PLUGIN_SPEC],
        { ...ROOTS, environment: { CDE_CODEX_EXECUTABLE: '/opt/codex/bin/codex' } },
        runner,
    );
    assert.deepEqual([...new Set(runner.calls.map(call => call.executable))], [
        'claude',
        '/opt/codex/bin/codex',
    ]);
});

test('the opt-out flag and variable both turn the step off', () => {
    assert.equal(shouldInstallMarketplacePlugin(PSTACK_PLUGIN_SPEC, [], {}), true);
    assert.equal(shouldInstallMarketplacePlugin(PSTACK_PLUGIN_SPEC, ['--no-pstack'], {}), false);
    assert.equal(shouldInstallMarketplacePlugin(PSTACK_PLUGIN_SPEC, [], { CDE_INSTALL_PSTACK: '0' }), false);
    assert.equal(shouldInstallMarketplacePlugin(PSTACK_PLUGIN_SPEC, [], { CDE_INSTALL_PSTACK: '1' }), true);
});

test('a selected host list installs only that host', () => {
    const runner = recordingRunner();
    const outcome = installMarketplacePlugins([PSTACK_PLUGIN_SPEC], { ...ROOTS, hosts: ['codex'] }, runner);
    assert.deepEqual(outcome.hosts.map(host => host.host), ['codex']);
    assert.deepEqual([...new Set(runner.calls.map(call => call.executable))], ['codex']);
});

test('a non-Windows platform launches the host command directly', () => {
    const invocation = hostCommandInvocation('claude', ['plugin', 'install', PSTACK_PLUGIN_IDENTIFIER], 'linux');
    assert.deepEqual(invocation, {
        file: 'claude',
        args: ['plugin', 'install', PSTACK_PLUGIN_IDENTIFIER],
        windowsVerbatimArguments: false,
    });
});

test('Windows launches the host command through cmd.exe, which alone can run a .cmd shim', () => {
    const invocation = hostCommandInvocation(
        'claude', ['plugin', 'install', PSTACK_PLUGIN_IDENTIFIER], 'win32', WINDOWS_ENVIRONMENT,
    );
    assert.equal(invocation.file, WINDOWS_ENVIRONMENT.ComSpec);
    assert.deepEqual(invocation.args, [
        '/d',
        '/s',
        '/c',
        `"claude plugin install ${PSTACK_PLUGIN_IDENTIFIER}"`,
    ]);
    assert.equal(invocation.windowsVerbatimArguments, true);
});

test('a bare Windows command name stays unquoted so a .cmd shim finds its own folder through %~dp0', () => {
    const invocation = hostCommandInvocation('npm', ['view', 'pele', 'version'], 'win32', WINDOWS_ENVIRONMENT);
    assert.equal(invocation.args.at(-1), '"npm view pele version"');
});

test('npm runs from a folder away from its own install on Windows', { skip: process.platform !== 'win32' }, () => {
    const workingDirectory = mkdtempSync(join(tmpdir(), 'cde-npm-launch-'));
    try {
        const outcome = runHostCommand('npm', ['--version'], { cwd: workingDirectory });
        assert.equal(outcome.status, 0, outcome.stderr);
        assert.match(outcome.stdout, /^\d+\.\d+\.\d+/);
    } finally {
        rmSync(workingDirectory, { recursive: true, force: true });
    }
});

test('a Windows executable name with a shell metacharacter stays quoted', () => {
    const invocation = hostCommandInvocation('npm&calc', ['view'], 'win32', WINDOWS_ENVIRONMENT);
    assert.equal(invocation.args.at(-1), '""npm&calc" view"');
});

test('a Windows executable name that is a dot path or starts with a dash stays quoted', () => {
    assert.equal(hostCommandInvocation('..', ['view'], 'win32', WINDOWS_ENVIRONMENT).args.at(-1), '"".." view"');
    assert.equal(hostCommandInvocation('-npm', ['view'], 'win32', WINDOWS_ENVIRONMENT).args.at(-1), '""-npm" view"');
});

test('a Windows executable path holding a space stays one quoted token', () => {
    const invocation = hostCommandInvocation(
        'C:\\Program Files\\nodejs\\claude.cmd',
        ['plugin', 'marketplace', 'add', PSTACK_MARKETPLACE_REPOSITORY],
        'win32',
        WINDOWS_ENVIRONMENT,
    );
    assert.equal(
        invocation.args.at(-1),
        `""C:\\Program Files\\nodejs\\claude.cmd" plugin marketplace add ${PSTACK_MARKETPLACE_REPOSITORY}"`,
    );
});

test('a Windows environment without ComSpec falls back to the bare shell name', () => {
    const invocation = hostCommandInvocation('claude', ['plugin'], 'win32', {});
    assert.equal(invocation.file, 'cmd.exe');
});

test("cmd.exe's command-not-found exit code reads as an absent host, not a failure", () => {
    const runner = recordingRunner((executable) => (executable === 'codex'
        ? {
            status: 9009,
            stderr: "'codex' is not recognized as an internal or external command,\noperable program or batch file.",
        }
        : { status: 0, stderr: '' }));
    const outcome = installMarketplacePlugins([PSTACK_PLUGIN_SPEC], ROOTS, runner);
    const codex = outcome.hosts.find(host => host.host === 'codex');
    assert.equal(codex.status, 'skipped');
    assert.equal(outcome.status, 'installed');
    assert.equal(runner.calls.filter(call => call.executable === 'codex').length, 1);
});

test('a non-zero exit that is not command-not-found still reads as a failure', () => {
    const runner = recordingRunner(() => ({ status: 9009, stderr: 'the marketplace rejected the catalog' }));
    const outcome = installMarketplacePlugins([PSTACK_PLUGIN_SPEC], { ...ROOTS, hosts: ['claude'] }, runner);
    assert.equal(outcome.hosts[0].status, 'failed');
    assert.match(outcome.hosts[0].warning, /rejected the catalog/);
});

test('the usage-wrapup plan adds the mods framework marketplace and installs the plugin on Claude', () => {
    const plan = marketplacePluginsPlan([USAGE_WRAPUP_PLUGIN_SPEC], 'claude');
    assert.equal(plan.executable, 'claude');
    assert.equal(plan.homeVariable, 'CLAUDE_CONFIG_DIR');
    assert.deepEqual(plan.commands, [
        ['plugin', 'marketplace', 'add', 'jl-cmd-projects/mod-deck'],
        ['plugin', 'install', 'usage-wrapup@mod-deck', '--scope', 'user'],
    ]);
});

test('usage-wrapup is a Claude-only plugin and refuses a Codex plan', () => {
    assert.deepEqual(USAGE_WRAPUP_PLUGIN_SPEC.hosts, ['claude']);
    assert.throws(() => marketplacePluginsPlan([USAGE_WRAPUP_PLUGIN_SPEC], 'codex'), /usage-wrapup plugin host codex/);
});

test('installing usage-wrapup runs only the Claude commands, inside the managed Claude root', () => {
    const runner = recordingRunner();
    const outcome = installMarketplacePlugins([USAGE_WRAPUP_PLUGIN_SPEC], ROOTS, runner);
    assert.equal(outcome.status, 'installed');
    assert.deepEqual(outcome.hosts.map(host => host.host), ['claude']);
    assert.deepEqual(runner.calls.map(call => [call.executable, ...call.commandArguments]), [
        ['claude', 'plugin', 'marketplace', 'add', 'jl-cmd-projects/mod-deck'],
        ['claude', 'plugin', 'install', 'usage-wrapup@mod-deck', '--scope', 'user'],
    ]);
    for (const call of runner.calls) {
        assert.deepEqual(call.environment, { CLAUDE_CONFIG_DIR: ROOTS.claudeRoot });
    }
});

test('an absent claude command skips usage-wrapup and names the plugin in the warning', () => {
    const runner = recordingRunner(() => ({
        status: null,
        error: Object.assign(new Error('spawn claude ENOENT'), { code: 'ENOENT' }),
    }));
    const outcome = installMarketplacePlugins([USAGE_WRAPUP_PLUGIN_SPEC], ROOTS, runner);
    assert.equal(outcome.status, 'skipped');
    assert.match(outcome.warning, /usage-wrapup was not installed for claude/);
});

test('the usage-wrapup opt-out flag and variable turn off only usage-wrapup', () => {
    assert.equal(shouldInstallMarketplacePlugin(USAGE_WRAPUP_PLUGIN_SPEC, [], {}), true);
    assert.equal(shouldInstallMarketplacePlugin(USAGE_WRAPUP_PLUGIN_SPEC, ['--no-usage-wrapup'], {}), false);
    assert.equal(
        shouldInstallMarketplacePlugin(USAGE_WRAPUP_PLUGIN_SPEC, [], { CDE_INSTALL_USAGE_WRAPUP: '0' }),
        false,
    );
    assert.equal(shouldInstallMarketplacePlugin(USAGE_WRAPUP_PLUGIN_SPEC, ['--no-pstack'], { CDE_INSTALL_PSTACK: '0' }), true);
    assert.equal(
        shouldInstallMarketplacePlugin(PSTACK_PLUGIN_SPEC, ['--no-usage-wrapup'], { CDE_INSTALL_USAGE_WRAPUP: '0' }),
        true,
    );
});

for (const spec of [DRAWER_CORE_PLUGIN_SPEC, USAGE_WRAPUP_PLUGIN_SPEC, SUBAGENT_MODELS_PLUGIN_SPEC]) {
    test(`${spec.name} comes from the whole mods framework marketplace`, () => {
        assert.equal(spec.marketplaceRepository, 'jl-cmd-projects/mod-deck');
        assert.equal(spec.pluginIdentifier, `${spec.name}@mod-deck`);
        assert.deepEqual(spec.sparsePaths, []);
    });
}

test('should add the mods framework marketplace once for drawer-core, usage-wrapup and subagent-models', () => {
    const runner = recordingRunner();
    const outcome = installMarketplacePlugins(
        [DRAWER_CORE_PLUGIN_SPEC, USAGE_WRAPUP_PLUGIN_SPEC, SUBAGENT_MODELS_PLUGIN_SPEC], ROOTS, runner,
    );
    assert.equal(outcome.status, 'installed');
    assert.deepEqual(outcome.hosts.map(host => host.host), ['claude']);
    assert.deepEqual(runner.calls.map(call => [call.executable, ...call.commandArguments]), [
        ['claude', 'plugin', 'marketplace', 'add', 'jl-cmd-projects/mod-deck'],
        ['claude', 'plugin', 'install', 'drawer-core@mod-deck', '--scope', 'user'],
        ['claude', 'plugin', 'install', 'usage-wrapup@mod-deck', '--scope', 'user'],
        ['claude', 'plugin', 'install', 'subagent-models@mod-deck', '--scope', 'user'],
    ]);
});

test('the repository marketplace no longer lists a retired plugin', () => {
    const marketplace = JSON.parse(readFileSync(
        new URL('../../../.claude-plugin/marketplace.json', import.meta.url),
        'utf8',
    ));
    const allListedNames = marketplace.plugins.map(plugin => plugin.name);
    for (const eachRetiredSpec of ALL_RETIRED_PLUGIN_SPECS) {
        assert.equal(allListedNames.includes(eachRetiredSpec.name), false, `${eachRetiredSpec.name} is retired`);
    }
    assert.deepEqual(ALL_RETIRED_PLUGIN_SPECS.map(spec => spec.pluginIdentifier), ['html-plan@claude-community', 'deepen-first-prompt@claude-dev-env']);
    for (const eachReplacedSpec of ALL_REPLACED_PLUGIN_SPECS) {
        assert.equal(allListedNames.includes(eachReplacedSpec.name), false, `${eachReplacedSpec.name} moved out`);
    }
});

test('should remove each old copy whose mods framework replacement installed', () => {
    assert.deepEqual(
        replacedSpecsToRemove(
            ALL_REPLACED_PLUGIN_SPECS,
            [DRAWER_CORE_PLUGIN_SPEC, USAGE_WRAPUP_PLUGIN_SPEC, SUBAGENT_MODELS_PLUGIN_SPEC],
            { status: 'installed' },
        ).map(spec => spec.pluginIdentifier),
        [
            'usage-wrapup@claude-dev-env',
            'subagent-models@claude-dev-env',
            'drawer-core@claude-mods-framework',
            'usage-wrapup@claude-mods-framework',
            'subagent-models@claude-mods-framework',
        ],
    );
});

test('should keep the old usage-wrapup copy when the install skipped usage-wrapup', () => {
    assert.deepEqual(
        replacedSpecsToRemove(
            ALL_REPLACED_PLUGIN_SPECS,
            [DRAWER_CORE_PLUGIN_SPEC, SUBAGENT_MODELS_PLUGIN_SPEC],
            { status: 'installed' },
        ).map(spec => spec.pluginIdentifier),
        ['subagent-models@claude-dev-env', 'drawer-core@claude-mods-framework', 'subagent-models@claude-mods-framework'],
    );
});

for (const status of ['failed', 'skipped']) {
    test(`should keep every old copy when the mods framework install ${status}`, () => {
        assert.deepEqual(
            replacedSpecsToRemove(
                ALL_REPLACED_PLUGIN_SPECS,
                [DRAWER_CORE_PLUGIN_SPEC, USAGE_WRAPUP_PLUGIN_SPEC, SUBAGENT_MODELS_PLUGIN_SPEC],
                { status },
            ),
            [],
        );
    });
}

test('a Claude home that holds the old subagent-models copy gets only that copy uninstalled', (context) => {
    const claudeRoot = mkdtempSync(join(tmpdir(), 'retired-plugin-'));
    context.after(() => rmSync(claudeRoot, { recursive: true, force: true }));
    mkdirSync(join(claudeRoot, 'plugins', 'cache', 'claude-dev-env', 'subagent-models', '0.3.0'), { recursive: true });
    mkdirSync(join(claudeRoot, 'plugins', 'cache', 'mod-deck', 'usage-wrapup', '0.4.0'), { recursive: true });
    const runner = recordingRunner();
    const outcome = removeRetiredMarketplacePlugins(ALL_REPLACED_PLUGIN_SPECS, { claudeRoot, environment: {} }, runner);
    assert.deepEqual(runner.calls.map(call => [call.executable, ...call.commandArguments]), [
        ['claude', 'plugin', 'uninstall', 'subagent-models@claude-dev-env'],
    ]);
    assert.deepEqual(outcome.removedIdentifiers, ['subagent-models@claude-dev-env']);
});

test('a Claude home that holds a copy from the former marketplace name has it uninstalled', (context) => {
    const claudeRoot = mkdtempSync(join(tmpdir(), 'renamed-marketplace-'));
    context.after(() => rmSync(claudeRoot, { recursive: true, force: true }));
    mkdirSync(join(claudeRoot, 'plugins', 'cache', 'claude-mods-framework', 'drawer-core', '0.4.0'), { recursive: true });
    mkdirSync(join(claudeRoot, 'plugins', 'cache', 'mod-deck', 'drawer-core', '0.4.0'), { recursive: true });
    const runner = recordingRunner();
    const outcome = removeRetiredMarketplacePlugins(ALL_REPLACED_PLUGIN_SPECS, { claudeRoot, environment: {} }, runner);
    assert.deepEqual(runner.calls.map(call => [call.executable, ...call.commandArguments]), [
        ['claude', 'plugin', 'uninstall', 'drawer-core@claude-mods-framework'],
    ]);
    assert.deepEqual(outcome.removedIdentifiers, ['drawer-core@claude-mods-framework']);
    assert.equal(existsSync(join(claudeRoot, 'plugins', 'cache', 'mod-deck', 'drawer-core', '0.4.0')), true);
});

test('a Claude home that holds a retired plugin gets it uninstalled and its orphaned versions deleted', (context) => {
    const claudeRoot = mkdtempSync(join(tmpdir(), 'retired-plugin-'));
    context.after(() => rmSync(claudeRoot, { recursive: true, force: true }));
    const versionsDirectory = join(claudeRoot, 'plugins', 'cache', 'claude-dev-env', 'deepen-first-prompt');
    const orphanedVersion = join(versionsDirectory, '0.1.0');
    mkdirSync(orphanedVersion, { recursive: true });
    const runner = recordingRunner(() => {
        writeFileSync(join(orphanedVersion, '.orphaned_at'), '1');
        return { status: 0, stderr: '' };
    });
    const outcome = removeRetiredMarketplacePlugins(ALL_RETIRED_PLUGIN_SPECS, { claudeRoot, environment: {} }, runner);
    assert.deepEqual(runner.calls.map(call => [call.executable, ...call.commandArguments]), [
        ['claude', 'plugin', 'uninstall', 'deepen-first-prompt@claude-dev-env'],
    ]);
    assert.deepEqual(runner.calls[0].environment, { CLAUDE_CONFIG_DIR: claudeRoot });
    assert.deepEqual(outcome.removedIdentifiers, ['deepen-first-prompt@claude-dev-env']);
    assert.equal(existsSync(orphanedVersion), false);
    assert.equal(existsSync(versionsDirectory), false);
});

test('should run no command for a retired plugin whose cache folder holds no version', (context) => {
    const claudeRoot = mkdtempSync(join(tmpdir(), 'retired-plugin-'));
    context.after(() => rmSync(claudeRoot, { recursive: true, force: true }));
    mkdirSync(join(claudeRoot, 'plugins', 'cache', 'claude-dev-env', 'subagent-models'), { recursive: true });
    const runner = recordingRunner();
    const outcome = removeRetiredMarketplacePlugins(ALL_REPLACED_PLUGIN_SPECS, { claudeRoot, environment: {} }, runner);
    assert.deepEqual(runner.calls, []);
    assert.deepEqual(outcome.failedRemovals, []);
});

test('a Claude home with no retired plugin runs no command', (context) => {
    const claudeRoot = mkdtempSync(join(tmpdir(), 'retired-plugin-'));
    context.after(() => rmSync(claudeRoot, { recursive: true, force: true }));
    const runner = recordingRunner();
    const outcome = removeRetiredMarketplacePlugins(ALL_RETIRED_PLUGIN_SPECS, { claudeRoot, environment: {} }, runner);
    assert.deepEqual(runner.calls, []);
    assert.deepEqual(outcome, { removedIdentifiers: [], removedVersionPaths: [], failedRemovals: [] });
});

test('a failed retired plugin uninstall is reported as failed and keeps its cached versions', (context) => {
    const claudeRoot = mkdtempSync(join(tmpdir(), 'retired-plugin-'));
    context.after(() => rmSync(claudeRoot, { recursive: true, force: true }));
    const cachedVersion = join(claudeRoot, 'plugins', 'cache', 'claude-dev-env', 'deepen-first-prompt', '0.1.0');
    mkdirSync(cachedVersion, { recursive: true });
    const runner = recordingRunner(() => ({ status: 1, stderr: 'Plugin not found\n' }));
    const outcome = removeRetiredMarketplacePlugins(ALL_RETIRED_PLUGIN_SPECS, { claudeRoot, environment: {} }, runner);
    assert.deepEqual(outcome.removedIdentifiers, []);
    assert.deepEqual(outcome.failedRemovals, [
        { pluginIdentifier: 'deepen-first-prompt@claude-dev-env', detail: 'Plugin not found' },
    ]);
    assert.equal(existsSync(cachedVersion), true);
});

test('uninstalls a retired plugin across user, project, and local scopes using each entry projectPath', (context) => {
    const home = mkdtempSync(join(tmpdir(), 'retired-scopes-'));
    context.after(() => rmSync(home, { recursive: true, force: true }));
    const claudeRoot = join(home, '.claude');
    const projectA = join(home, 'repo-a');
    const projectB = join(home, 'repo-b');
    const cachedVersion = join(claudeRoot, 'plugins', 'cache', 'claude-community', 'html-plan', '1.0.0');
    mkdirSync(projectA, { recursive: true });
    mkdirSync(projectB, { recursive: true });
    mkdirSync(cachedVersion, { recursive: true });
    mkdirSync(join(claudeRoot, 'plugins'), { recursive: true });
    writeFileSync(join(claudeRoot, 'plugins', 'installed_plugins.json'), JSON.stringify({
        version: 2,
        plugins: {
            'html-plan@claude-community': [
                { scope: 'user', installPath: cachedVersion, version: '1.0.0' },
                { scope: 'project', projectPath: projectA, installPath: cachedVersion, version: '1.0.0' },
                { scope: 'local', projectPath: projectB, installPath: cachedVersion, version: '1.0.0' },
            ],
        },
    }));
    const runner = recordingRunner(() => {
        writeFileSync(join(cachedVersion, '.orphaned_at'), '1');
        return { status: 0, stderr: '' };
    });
    const outcome = removeRetiredMarketplacePlugins(ALL_RETIRED_PLUGIN_SPECS, { claudeRoot, environment: {} }, runner);
    assert.deepEqual(
        runner.calls.map(call => ({ args: call.commandArguments, cwd: call.cwd })),
        [
            { args: ['plugin', 'uninstall', 'html-plan@claude-community'], cwd: undefined },
            { args: ['plugin', 'uninstall', 'html-plan@claude-community', '--scope', 'project'], cwd: projectA },
            { args: ['plugin', 'uninstall', 'html-plan@claude-community', '--scope', 'local'], cwd: projectB },
        ],
    );
    assert.deepEqual(outcome.failedRemovals, []);
    assert.deepEqual(outcome.removedIdentifiers, ['html-plan@claude-community']);
    assert.equal(existsSync(cachedVersion), false);
});

test('prunes a retired plugin registry entry whose projectPath no longer exists on disk', (context) => {
    const home = mkdtempSync(join(tmpdir(), 'retired-missing-proj-'));
    context.after(() => rmSync(home, { recursive: true, force: true }));
    const claudeRoot = join(home, '.claude');
    const deletedProject = join(home, 'deleted-repo');
    const cachedVersion = join(claudeRoot, 'plugins', 'cache', 'claude-community', 'html-plan', '1.0.0');
    mkdirSync(cachedVersion, { recursive: true });
    mkdirSync(join(claudeRoot, 'plugins'), { recursive: true });
    writeFileSync(join(claudeRoot, 'plugins', 'installed_plugins.json'), JSON.stringify({
        version: 2,
        plugins: {
            'html-plan@claude-community': [
                { scope: 'project', projectPath: deletedProject, installPath: cachedVersion, version: '1.0.0' },
            ],
            'other@marketplace': [
                { scope: 'user', version: '1.0.0' },
            ],
        },
    }));
    const runner = recordingRunner();
    const outcome = removeRetiredMarketplacePlugins(ALL_RETIRED_PLUGIN_SPECS, { claudeRoot, environment: {} }, runner);
    assert.deepEqual(runner.calls, []);
    assert.deepEqual(outcome.failedRemovals, []);
    assert.deepEqual(outcome.removedIdentifiers, ['html-plan@claude-community']);
    assert.equal(existsSync(cachedVersion), false);
    const registryAfter = JSON.parse(readFileSync(join(claudeRoot, 'plugins', 'installed_plugins.json'), 'utf8'));
    assert.deepEqual(Object.keys(registryAfter.plugins), ['other@marketplace']);
});

test('cleans leftover cache and retired enabledPlugins when installed_plugins.json holds no record', (context) => {
    const home = mkdtempSync(join(tmpdir(), 'retired-orphan-cache-'));
    context.after(() => rmSync(home, { recursive: true, force: true }));
    const claudeRoot = join(home, '.claude');
    const cachedVersion = join(claudeRoot, 'plugins', 'cache', 'claude-dev-env', 'usage-wrapup', '0.3.0');
    mkdirSync(cachedVersion, { recursive: true });
    mkdirSync(join(claudeRoot, 'plugins'), { recursive: true });
    writeFileSync(join(claudeRoot, 'plugins', 'installed_plugins.json'), JSON.stringify({
        version: 2,
        plugins: {},
    }));
    writeFileSync(join(claudeRoot, 'settings.json'), JSON.stringify({
        enabledPlugins: {
            'usage-wrapup@claude-dev-env': true,
            'usage-wrapup@mod-deck': true,
        },
    }, null, 2));
    const runner = recordingRunner();
    const outcome = removeRetiredMarketplacePlugins(
        ALL_REPLACED_PLUGIN_SPECS,
        { claudeRoot, environment: {}, pruneEnabledPlugins: true },
        runner,
    );
    assert.deepEqual(runner.calls, []);
    assert.deepEqual(outcome.failedRemovals, []);
    assert.deepEqual(outcome.removedIdentifiers, ['usage-wrapup@claude-dev-env']);
    assert.equal(existsSync(cachedVersion), false);
    assert.deepEqual(JSON.parse(readFileSync(join(claudeRoot, 'settings.json'), 'utf8')).enabledPlugins, {
        'usage-wrapup@mod-deck': true,
    });
});

test('account-synced cleanup preserves enabledPlugins while pruning marketplace copy', (context) => {
    const claudeRoot = claudeHomeWithAccountSync(context, [{ name: 'pstack', marketplaceName: 'pstack-claude' }]);
    const cachedVersion = join(claudeRoot, 'plugins', 'cache', 'pstack-claude', 'pstack', '0.9.155');
    mkdirSync(cachedVersion, { recursive: true });
    writeFileSync(join(claudeRoot, 'plugins', 'installed_plugins.json'), JSON.stringify({
        version: 2,
        plugins: {
            [PSTACK_PLUGIN_IDENTIFIER]: [
                { scope: 'user', installPath: cachedVersion, version: '0.9.155' },
            ],
        },
    }));
    writeFileSync(join(claudeRoot, 'settings.json'), JSON.stringify({
        enabledPlugins: { [PSTACK_PLUGIN_IDENTIFIER]: true },
    }));
    const runner = recordingRunner(() => {
        writeFileSync(join(claudeRoot, 'plugins', 'installed_plugins.json'), JSON.stringify({ version: 2, plugins: {} }));
        writeFileSync(join(cachedVersion, '.orphaned_at'), '1');
        return { status: 0, stderr: '' };
    });
    const outcome = installMarketplacePlugins(
        [PSTACK_PLUGIN_SPEC],
        { claudeRoot, hosts: ['claude'], environment: {} },
        { ...runner, writeLine: () => {} },
    );
    assert.equal(outcome.status, 'skipped');
    assert.deepEqual(JSON.parse(readFileSync(join(claudeRoot, 'settings.json'), 'utf8')).enabledPlugins, {
        [PSTACK_PLUGIN_IDENTIFIER]: true,
    });
});

test('live claude CLI uninstalls retired and replaced plugins across project scope and leftover caches without warnings', (context) => {
    if (runHostCommand('claude', ['--version']).status !== 0) {
        context.skip('claude CLI is not installed');
        return;
    }
    const home = mkdtempSync(join(tmpdir(), 'retired-live-'));
    context.after(() => rmSync(home, { recursive: true, force: true }));
    const claudeRoot = join(home, '.claude');
    const projectDir = join(home, 'project');
    mkdirSync(join(projectDir, '.claude'), { recursive: true });
    const specsAndScopes = [
        { id: 'html-plan@claude-community', mp: 'claude-community', name: 'html-plan', scopes: ['project'] },
        { id: 'drawer-core@claude-mods-framework', mp: 'claude-mods-framework', name: 'drawer-core', scopes: ['user', 'project'] },
        { id: 'usage-wrapup@claude-mods-framework', mp: 'claude-mods-framework', name: 'usage-wrapup', scopes: ['project'] },
        { id: 'subagent-models@claude-mods-framework', mp: 'claude-mods-framework', name: 'subagent-models', scopes: ['project'] },
    ];
    const pluginsMap = {};
    const projectEnabled = {};
    for (const item of specsAndScopes) {
        const cacheDir = join(claudeRoot, 'plugins', 'cache', item.mp, item.name, '0.4.0');
        mkdirSync(join(cacheDir, '.claude-plugin'), { recursive: true });
        writeFileSync(join(cacheDir, '.claude-plugin', 'plugin.json'), JSON.stringify({ name: item.name, version: '0.4.0' }));
        pluginsMap[item.id] = item.scopes.map(scope => (
            scope === 'project'
                ? { scope, projectPath: projectDir, installPath: cacheDir, version: '0.4.0' }
                : { scope, installPath: cacheDir, version: '0.4.0' }
        ));
        if (item.scopes.includes('project')) projectEnabled[item.id] = true;
    }
    for (const name of ['usage-wrapup', 'subagent-models']) {
        const leftoverDir = join(claudeRoot, 'plugins', 'cache', 'claude-dev-env', name, '0.3.0');
        mkdirSync(join(leftoverDir, '.claude-plugin'), { recursive: true });
        writeFileSync(join(leftoverDir, '.claude-plugin', 'plugin.json'), JSON.stringify({ name, version: '0.3.0' }));
    }
    writeFileSync(join(projectDir, '.claude', 'settings.json'), JSON.stringify({ enabledPlugins: projectEnabled }));
    writeFileSync(join(claudeRoot, 'settings.json'), JSON.stringify({
        enabledPlugins: {
            'html-plan@claude-community': true,
            'usage-wrapup@claude-dev-env': true,
            'subagent-models@claude-dev-env': true,
        },
    }));
    writeFileSync(join(claudeRoot, 'plugins', 'installed_plugins.json'), JSON.stringify({ version: 2, plugins: pluginsMap }));

    const retiredOutcome = removeRetiredMarketplacePlugins(ALL_RETIRED_PLUGIN_SPECS, {
        claudeRoot,
        environment: {},
        pruneEnabledPlugins: true,
    });
    const replacedOutcome = removeRetiredMarketplacePlugins(ALL_REPLACED_PLUGIN_SPECS, {
        claudeRoot,
        environment: {},
        pruneEnabledPlugins: true,
    });

    assert.deepEqual(retiredOutcome.failedRemovals, []);
    assert.deepEqual(replacedOutcome.failedRemovals, []);
    assert.deepEqual(JSON.parse(readFileSync(join(claudeRoot, 'plugins', 'installed_plugins.json'), 'utf8')).plugins, {});
    assert.deepEqual(JSON.parse(readFileSync(join(claudeRoot, 'settings.json'), 'utf8')).enabledPlugins, {});
    assert.deepEqual(JSON.parse(readFileSync(join(projectDir, '.claude', 'settings.json'), 'utf8')).enabledPlugins, {});
    for (const item of specsAndScopes) {
        assert.equal(existsSync(join(claudeRoot, 'plugins', 'cache', item.mp, item.name)), false);
    }
    assert.equal(existsSync(join(claudeRoot, 'plugins', 'cache', 'claude-dev-env', 'usage-wrapup')), false);
    assert.equal(existsSync(join(claudeRoot, 'plugins', 'cache', 'claude-dev-env', 'subagent-models')), false);
});

test('should refuse one plan for plugins from two marketplaces', () => {
    assert.throws(
        () => marketplacePluginsPlan([PSTACK_PLUGIN_SPEC, SUBAGENT_MODELS_PLUGIN_SPEC], 'claude'),
        /subagent-models comes from jl-cmd-projects\/mod-deck/,
    );
});

for (const [optOutArguments, optOutEnvironment, expectedNames] of [
    [[], {}, ['drawer-core', 'usage-wrapup', 'subagent-models']],
    [['--no-subagent-models'], {}, ['drawer-core', 'usage-wrapup']],
    [[], { CDE_INSTALL_USAGE_WRAPUP: '0' }, ['drawer-core', 'subagent-models']],
    [['--no-usage-wrapup', '--no-subagent-models'], {}, []],
]) {
    test(`should install drawer-core with each plugin that needs it for ${JSON.stringify([optOutArguments, optOutEnvironment])}`, () => {
        assert.deepEqual(
            modsFrameworkPluginSpecs(optOutArguments, optOutEnvironment).map(spec => spec.name),
            expectedNames,
        );
    });
}

test('should turn off only subagent-models with its opt-out flag or variable', () => {
    assert.equal(shouldInstallMarketplacePlugin(SUBAGENT_MODELS_PLUGIN_SPEC, [], {}), true);
    assert.equal(shouldInstallMarketplacePlugin(SUBAGENT_MODELS_PLUGIN_SPEC, ['--no-subagent-models'], {}), false);
    assert.equal(
        shouldInstallMarketplacePlugin(SUBAGENT_MODELS_PLUGIN_SPEC, [], { CDE_INSTALL_SUBAGENT_MODELS: '0' }),
        false,
    );
    assert.equal(
        shouldInstallMarketplacePlugin(USAGE_WRAPUP_PLUGIN_SPEC, ['--no-subagent-models'], { CDE_INSTALL_SUBAGENT_MODELS: '0' }),
        true,
    );
});

test('a clean install deletes the orphaned pstack versions and keeps the installed one', () => {
    const claudeRoot = mkdtempSync(join(tmpdir(), 'pstack-orphans-'));
    const versionsDirectory = join(claudeRoot, 'plugins', 'cache', 'pstack-claude', 'pstack');
    mkdirSync(join(versionsDirectory, '0.9.55'), { recursive: true });
    writeFileSync(join(versionsDirectory, '0.9.55', '.orphaned_at'), '1');
    mkdirSync(join(versionsDirectory, '0.9.64'), { recursive: true });
    const outcome = installMarketplacePlugins(
        [PSTACK_PLUGIN_SPEC],
        { claudeRoot, hosts: ['claude'], environment: {} },
        recordingRunner(),
    );
    assert.equal(outcome.status, 'installed');
    assert.equal(existsSync(join(versionsDirectory, '0.9.55')), false);
    assert.equal(existsSync(join(versionsDirectory, '0.9.64')), true);
    assert.deepEqual(removeOrphanedPluginVersions(versionsDirectory), []);
});

test('a plugin folder held by another program names the process to close', () => {
    const lockedError = 'Failed to install plugin "pstack@pstack-claude": The installed copy of this plugin version'
        + ' could not be replaced: it is in use by another program (EPERM).';
    const searchedFolders = [];
    const runner = recordingRunner((executable, commandArguments) => (
        executable === 'claude' && commandArguments[1] === 'install'
            ? { status: 1, stderr: lockedError }
            : { status: 0, stderr: '' }));
    const outcome = installMarketplacePlugins([PSTACK_PLUGIN_SPEC], ROOTS, {
        runCommand: runner.runCommand,
        findLockers: folderPath => {
            searchedFolders.push(folderPath);
            return [{ pid: 19056, name: 'Cursor.exe', reason: 'command-line' }];
        },
    });
    const claude = outcome.hosts.find(host => host.host === 'claude');
    assert.equal(claude.status, 'failed');
    assert.deepEqual(searchedFolders, [join('/managed/.claude', 'plugins', 'cache', 'pstack-claude', 'pstack')]);
    assert.match(claude.warning, /Close Cursor\.exe \(PID 19056, was started on a path inside it\)/);
});

test('a failure that is not a held folder runs no locker search', () => {
    const runner = recordingRunner((executable, commandArguments) => (
        executable === 'claude' && commandArguments[2] === 'add'
            ? { status: 1, stderr: 'owner: Invalid input: expected object, received undefined' }
            : { status: 0, stderr: '' }));
    let searched = false;
    installMarketplacePlugins([PSTACK_PLUGIN_SPEC], ROOTS, {
        runCommand: runner.runCommand,
        findLockers: () => {
            searched = true;
            return [];
        },
    });
    assert.equal(searched, false);
});

test('a held folder that was not searched adds no claim about what holds it', () => {
    const lockedError = 'Failed to install plugin "pstack@pstack-claude": EPERM: operation not permitted';
    const runner = recordingRunner((executable, commandArguments) => (
        executable === 'claude' && commandArguments[1] === 'install'
            ? { status: 1, stderr: lockedError }
            : { status: 0, stderr: '' }));
    const outcome = installMarketplacePlugins([PSTACK_PLUGIN_SPEC], ROOTS, {
        runCommand: runner.runCommand,
        findLockers: () => null,
    });
    const claude = outcome.hosts.find(host => host.host === 'claude');
    assert.equal(claude.status, 'failed');
    assert.match(claude.warning, /EPERM: operation not permitted$/);
    assert.doesNotMatch(claude.warning, /likely holder|Close /);
});

test('should delete a half-made marketplace clone before the shared marketplace add', () => {
    const claudeRoot = mkdtempSync(join(tmpdir(), 'cde-stale-clone-'));
    const cloneDirectory = join(claudeRoot, 'plugins', 'marketplaces', 'jl-cmd-projects-mod-deck..clone');
    mkdirSync(join(cloneDirectory, '.git'), { recursive: true });
    writeFileSync(join(cloneDirectory, '.git', 'shallow.lock'), '');
    const allCloneStatesAtAdd = [];
    const outcome = installMarketplacePlugins([USAGE_WRAPUP_PLUGIN_SPEC], { claudeRoot, hosts: ['claude'] }, {
        runCommand: (executable, commandArguments) => {
            if (commandArguments[2] === 'add') allCloneStatesAtAdd.push(existsSync(cloneDirectory));
            return { status: 0, stderr: '' };
        },
    });
    assert.equal(outcome.status, 'installed');
    assert.deepEqual(allCloneStatesAtAdd, [false]);
    rmSync(claudeRoot, { recursive: true, force: true });
});

test('should report no removal when no stale marketplace clone exists', () => {
    assert.equal(removeStaleMarketplaceClone(join(tmpdir(), 'cde-no-such-clone')), false);
});

test('an install prints one restart notice that names each plugin and host', () => {
    const allLoggedLines = [];
    const outcome = installMarketplacePlugins([PSTACK_PLUGIN_SPEC], ROOTS, {
        ...recordingRunner(),
        writeLine: line => allLoggedLines.push(line),
    });
    assert.deepEqual(allLoggedLines, [restartNotice([PSTACK_PLUGIN_SPEC], ['claude', 'codex'])]);
    assert.equal(outcome.restartNotice, allLoggedLines[0]);
    assert.match(allLoggedLines[0], /Restart each open claude and codex session to load Pstack\./);
});

test('a run that installs nothing prints no restart notice', () => {
    const allLoggedLines = [];
    const outcome = installMarketplacePlugins([PSTACK_PLUGIN_SPEC], ROOTS, {
        ...recordingRunner(() => ({ status: null, error: Object.assign(new Error('spawn ENOENT'), { code: 'ENOENT' }) })),
        writeLine: line => allLoggedLines.push(line),
    });
    assert.equal(outcome.status, 'skipped');
    assert.deepEqual(allLoggedLines, []);
    assert.equal(outcome.restartNotice, null);
});

test('should install security-guidance from the official marketplace on Claude only', () => {
    const runner = recordingRunner();
    const outcome = installMarketplacePlugins([SECURITY_GUIDANCE_PLUGIN_SPEC], ROOTS, runner);
    assert.equal(outcome.status, 'installed');
    assert.deepEqual(outcome.hosts.map(host => host.host), ['claude']);
    assert.deepEqual(runner.calls.map(call => [call.executable, ...call.commandArguments]), [
        ['claude', 'plugin', 'marketplace', 'add', 'anthropics/claude-plugins-official'],
        ['claude', 'plugin', 'install', 'security-guidance@claude-plugins-official', '--scope', 'user'],
    ]);
    assert.equal(runner.calls[0].environment.CLAUDE_CONFIG_DIR, ROOTS.claudeRoot);
});

test('should install against an official marketplace already known under another source', () => {
    const runner = recordingRunner((executable, commandArguments) => (
        commandArguments[2] === 'add'
            ? { status: 1, stderr: "its source doesn't match its extraKnownMarketplaces entry" }
            : { status: 0, stderr: '' }));
    const outcome = installMarketplacePlugins([SECURITY_GUIDANCE_PLUGIN_SPEC], ROOTS, runner);
    assert.equal(outcome.status, 'installed');
    assert.deepEqual(runner.calls.map(call => call.commandArguments), [
        ['plugin', 'marketplace', 'add', 'anthropics/claude-plugins-official'],
        ['plugin', 'marketplace', 'update', 'claude-plugins-official'],
        ['plugin', 'install', 'security-guidance@claude-plugins-official', '--scope', 'user'],
        ['plugin', 'update', 'security-guidance@claude-plugins-official', '--scope', 'user'],
    ]);
});

test('should leave the shared official marketplace in place when its refresh needs a rebuild', () => {
    const runner = recordingRunner((executable, commandArguments) => (
        commandArguments[1] === 'install'
            ? { status: 1, stderr: 'Source path does not exist: plugins/security-guidance' }
            : { status: 0, stderr: '' }));
    const outcome = installMarketplacePlugins([SECURITY_GUIDANCE_PLUGIN_SPEC], ROOTS, runner);
    assert.equal(outcome.status, 'failed');
    assert.match(outcome.warning, /Source path does not exist/);
    assert.equal(
        runner.calls.some(call => call.commandArguments.includes('remove') || call.commandArguments.includes('uninstall')),
        false,
    );
});

test('should turn off only security-guidance with its opt-out flag or variable', () => {
    assert.equal(shouldInstallMarketplacePlugin(SECURITY_GUIDANCE_PLUGIN_SPEC, [], {}), true);
    assert.equal(shouldInstallMarketplacePlugin(SECURITY_GUIDANCE_PLUGIN_SPEC, ['--no-security-guidance'], {}), false);
    assert.equal(
        shouldInstallMarketplacePlugin(SECURITY_GUIDANCE_PLUGIN_SPEC, [], { CDE_INSTALL_SECURITY_GUIDANCE: '0' }),
        false,
    );
    assert.equal(
        shouldInstallMarketplacePlugin(PSTACK_PLUGIN_SPEC, ['--no-security-guidance'], { CDE_INSTALL_SECURITY_GUIDANCE: '0' }),
        true,
    );
});

test('should install ibelick-skills from jl-cmd-projects/ibelick-skills on Claude and Codex', () => {
    const runner = recordingRunner();
    const outcome = installMarketplacePlugins([IBELICK_SKILLS_PLUGIN_SPEC], ROOTS, runner);
    assert.equal(outcome.status, 'installed');
    assert.deepEqual(outcome.hosts.map(host => host.host), ['claude', 'codex']);
    assert.deepEqual(IBELICK_SKILLS_PLUGIN_HOSTS, ['claude', 'codex']);
    assert.deepEqual(runner.calls.map(call => [call.executable, ...call.commandArguments]), [
        ['claude', 'plugin', 'marketplace', 'add', IBELICK_SKILLS_MARKETPLACE_REPOSITORY],
        ['claude', 'plugin', 'install', IBELICK_SKILLS_PLUGIN_IDENTIFIER, '--scope', 'user'],
        ['codex', 'plugin', 'remove', IBELICK_SKILLS_PLUGIN_IDENTIFIER],
        ['codex', 'plugin', 'marketplace', 'remove', 'ibelick-skills'],
        ['codex', 'plugin', 'marketplace', 'add', IBELICK_SKILLS_MARKETPLACE_REPOSITORY],
        ['codex', 'plugin', 'add', IBELICK_SKILLS_PLUGIN_IDENTIFIER],
    ]);
    assert.equal(runner.calls[0].environment.CLAUDE_CONFIG_DIR, ROOTS.claudeRoot);
    assert.equal(runner.calls[2].environment.CODEX_HOME, ROOTS.codexHome);
    assert.throws(() => marketplacePluginsPlan([IBELICK_SKILLS_PLUGIN_SPEC], 'cursor'), /ibelick-skills plugin host cursor/);
});

test('should turn off only ibelick-skills with its opt-out flag or variable', () => {
    assert.equal(shouldInstallMarketplacePlugin(IBELICK_SKILLS_PLUGIN_SPEC, [], {}), true);
    assert.equal(shouldInstallMarketplacePlugin(IBELICK_SKILLS_PLUGIN_SPEC, ['--no-ibelick-skills'], {}), false);
    assert.equal(
        shouldInstallMarketplacePlugin(IBELICK_SKILLS_PLUGIN_SPEC, [], { CDE_INSTALL_IBELICK_SKILLS: '0' }),
        false,
    );
    assert.equal(
        shouldInstallMarketplacePlugin(IBELICK_SKILLS_PLUGIN_SPEC, [], { CDE_INSTALL_IBELICK_SKILLS: '1' }),
        true,
    );
    assert.equal(
        shouldInstallMarketplacePlugin(PSTACK_PLUGIN_SPEC, ['--no-ibelick-skills'], { CDE_INSTALL_IBELICK_SKILLS: '0' }),
        true,
    );
    assert.equal(
        shouldInstallMarketplacePlugin(IBELICK_SKILLS_PLUGIN_SPEC, ['--no-pstack'], { CDE_INSTALL_PSTACK: '0' }),
        true,
    );
});

function claudeHomeWithAccountSync(context, allSyncedPlugins, allFolderNames = allSyncedPlugins.map(eachPlugin => eachPlugin.name)) {
    const claudeRoot = mkdtempSync(join(tmpdir(), 'account-sync-'));
    context.after(() => rmSync(claudeRoot, { recursive: true, force: true }));
    const accountDirectory = join(claudeRoot, 'plugins', 'synced', 'organization_account');
    mkdirSync(accountDirectory, { recursive: true });
    writeFileSync(join(accountDirectory, 'manifest.json'), JSON.stringify({ plugins: allSyncedPlugins }));
    for (const eachFolderName of allFolderNames) {
        mkdirSync(join(accountDirectory, eachFolderName, 'skills'), { recursive: true });
    }
    return claudeRoot;
}

test('should read each account-synced plugin whose folder is on disk', (context) => {
    const claudeRoot = claudeHomeWithAccountSync(context, [
        { name: 'pstack', marketplaceName: 'pstack-claude' },
        { name: 'deepstack', marketplaceName: 'DeepStack' },
        { name: 'not-downloaded', marketplaceName: 'elsewhere' },
    ], ['pstack', 'deepstack']);
    assert.deepEqual([...accountSyncedPluginIdentifiers(claudeRoot)].sort(), [
        'deepstack@DeepStack',
        PSTACK_PLUGIN_IDENTIFIER,
    ]);
});

function addAccountSync(claudeRoot, accountFolderName, allSyncedPlugins) {
    const accountDirectory = join(claudeRoot, 'plugins', 'synced', accountFolderName);
    mkdirSync(accountDirectory, { recursive: true });
    writeFileSync(join(accountDirectory, 'manifest.json'), JSON.stringify({ plugins: allSyncedPlugins }));
    for (const eachPlugin of allSyncedPlugins) {
        mkdirSync(join(accountDirectory, eachPlugin.name, 'skills'), { recursive: true });
    }
}

test('should read only the plugins every account sync folder in the home supplies', (context) => {
    const claudeRoot = claudeHomeWithAccountSync(context, [
        { name: 'pstack', marketplaceName: 'pstack-claude' },
        { name: 'deepstack', marketplaceName: 'DeepStack' },
    ]);
    addAccountSync(claudeRoot, 'other-organization_other-account', [
        { name: 'deepstack', marketplaceName: 'DeepStack' },
        { name: 'cowork-plugin-management', marketplaceName: 'knowledge-work-plugins' },
    ]);
    assert.deepEqual([...accountSyncedPluginIdentifiers(claudeRoot)], ['deepstack@DeepStack']);
});

test('should read a synced plugin the account sync stored in its generation folder', (context) => {
    const claudeRoot = claudeHomeWithAccountSync(
        context,
        [{ name: 'pstack', marketplaceName: 'pstack-claude', generation: 2 }],
        ['pstack~g2'],
    );
    assert.deepEqual([...accountSyncedPluginIdentifiers(claudeRoot)], [PSTACK_PLUGIN_IDENTIFIER]);
});

test('should install pstack for Claude when another account sharing the home does not sync it', (context) => {
    const claudeRoot = claudeHomeWithAccountSync(context, [{ name: 'pstack', marketplaceName: 'pstack-claude' }]);
    addAccountSync(claudeRoot, 'desktop-organization_desktop-account', [
        { name: 'cowork-plugin-management', marketplaceName: 'knowledge-work-plugins' },
    ]);
    const runner = recordingRunner();
    const outcome = installMarketplacePlugins(
        [PSTACK_PLUGIN_SPEC],
        { claudeRoot, hosts: ['claude'], environment: {} },
        { ...runner, writeLine: () => {} },
    );
    assert.equal(outcome.status, 'installed');
    assert.ok(runner.calls.some(call => call.commandArguments.join(' ') === `plugin install ${PSTACK_PLUGIN_IDENTIFIER} --scope user`));
    assert.ok(!runner.calls.some(call => call.commandArguments[1] === 'uninstall'));
});

function homeFolderWithInstalledEntries(context, entriesForHomeFolder) {
    const homeFolder = mkdtempSync(join(tmpdir(), 'home-folder-'));
    context.after(() => rmSync(homeFolder, { recursive: true, force: true }));
    const claudeRoot = join(homeFolder, '.claude');
    mkdirSync(join(claudeRoot, 'plugins'), { recursive: true });
    writeFileSync(
        join(claudeRoot, 'plugins', 'installed_plugins.json'),
        JSON.stringify({ version: 2, plugins: { [PSTACK_PLUGIN_IDENTIFIER]: entriesForHomeFolder(homeFolder) } }),
    );
    return { homeFolder, claudeRoot };
}

test('should update the home folder project install that pins an older version than the user install', (context) => {
    const { homeFolder, claudeRoot } = homeFolderWithInstalledEntries(context, eachHomeFolder => [
        { scope: 'project', projectPath: eachHomeFolder, version: '0.9.100' },
        { scope: 'project', projectPath: join(eachHomeFolder, 'some-repository'), version: '0.9.100' },
        { scope: 'user', version: '0.9.155' },
    ]);
    const runner = recordingRunner();
    const outcome = installMarketplacePlugins(
        [PSTACK_PLUGIN_SPEC],
        { claudeRoot, hosts: ['claude'], environment: {} },
        { ...runner, writeLine: () => {} },
    );
    assert.equal(outcome.status, 'installed');
    const allProjectUpdates = runner.calls.filter(call => call.commandArguments.includes('project'));
    assert.deepEqual(
        allProjectUpdates.map(call => ({ commandArguments: call.commandArguments, cwd: call.cwd })),
        [{ commandArguments: ['plugin', 'update', PSTACK_PLUGIN_IDENTIFIER, '--scope', 'project'], cwd: homeFolder }],
    );
    assert.equal(allProjectUpdates[0].environment.CLAUDE_CONFIG_DIR, claudeRoot);
});

test('should leave the home folder project install alone when it holds the user version', (context) => {
    const { claudeRoot } = homeFolderWithInstalledEntries(context, eachHomeFolder => [
        { scope: 'project', projectPath: eachHomeFolder, version: '0.9.155' },
        { scope: 'user', version: '0.9.155' },
    ]);
    const runner = recordingRunner();
    installMarketplacePlugins(
        [PSTACK_PLUGIN_SPEC],
        { claudeRoot, hosts: ['claude'], environment: {} },
        { ...runner, writeLine: () => {} },
    );
    assert.deepEqual(runner.calls.filter(call => call.commandArguments.includes('project')), []);
});

test('should report a home folder project install it could not update and keep the host installed', (context) => {
    const { homeFolder, claudeRoot } = homeFolderWithInstalledEntries(context, eachHomeFolder => [
        { scope: 'project', projectPath: eachHomeFolder, version: '0.9.100' },
        { scope: 'user', version: '0.9.155' },
    ]);
    const runner = recordingRunner((executable, commandArguments) => (
        commandArguments.includes('project')
            ? { status: 1, stderr: 'update failed: network' }
            : { status: 0, stderr: '' }
    ));
    const outcome = installMarketplacePlugins(
        [PSTACK_PLUGIN_SPEC],
        { claudeRoot, hosts: ['claude'], environment: {} },
        { ...runner, writeLine: () => {} },
    );
    assert.equal(outcome.status, 'installed');
    assert.ok(outcome.warning.includes(homeFolder));
    assert.match(outcome.warning, /update failed: network/);
});

test('should read no synced plugin from a home without a sync folder or with a broken manifest', (context) => {
    const claudeRoot = mkdtempSync(join(tmpdir(), 'account-sync-empty-'));
    context.after(() => rmSync(claudeRoot, { recursive: true, force: true }));
    assert.deepEqual([...accountSyncedPluginIdentifiers(claudeRoot)], []);
    mkdirSync(join(claudeRoot, 'plugins', 'synced', 'organization_account'), { recursive: true });
    writeFileSync(join(claudeRoot, 'plugins', 'synced', 'organization_account', 'manifest.json'), '{not json');
    assert.deepEqual([...accountSyncedPluginIdentifiers(claudeRoot)], []);
    assert.deepEqual([...accountSyncedPluginIdentifiers(undefined)], []);
});

test('should run no Claude command for pstack when the account sync supplies it, and still install it for Codex', (context) => {
    const claudeRoot = claudeHomeWithAccountSync(context, [{ name: 'pstack', marketplaceName: 'pstack-claude' }]);
    const runner = recordingRunner();
    const outcome = installMarketplacePlugins(
        [PSTACK_PLUGIN_SPEC],
        { claudeRoot, codexHome: ROOTS.codexHome, environment: {} },
        { ...runner, writeLine: () => {} },
    );
    assert.deepEqual(runner.calls.filter(call => call.executable === 'claude'), []);
    const claudeOutcome = outcome.hosts.find(eachHost => eachHost.host === 'claude');
    assert.equal(claudeOutcome.status, 'skipped');
    assert.match(claudeOutcome.warning, /account plugin sync/);
    assert.equal(outcome.hosts.find(eachHost => eachHost.host === 'codex').status, 'installed');
    assert.equal(outcome.status, 'installed');
});

test('should install the mods framework plugins the account sync does not supply', (context) => {
    const claudeRoot = claudeHomeWithAccountSync(context, [
        { name: 'drawer-core', marketplaceName: 'mod-deck' },
    ]);
    const runner = recordingRunner();
    const allSpecs = [DRAWER_CORE_PLUGIN_SPEC, USAGE_WRAPUP_PLUGIN_SPEC];
    const outcome = installMarketplacePlugins(allSpecs, { claudeRoot, environment: {} }, {
        ...runner,
        writeLine: () => {},
    });
    assert.equal(outcome.status, 'installed');
    const allInstalledIdentifiers = runner.calls
        .filter(call => call.commandArguments[1] === 'install')
        .map(call => call.commandArguments[2]);
    assert.deepEqual(allInstalledIdentifiers, [USAGE_WRAPUP_PLUGIN_SPEC.pluginIdentifier]);
});

test('should install pstack for Claude when the sync manifest lists it but its folder is absent', (context) => {
    const claudeRoot = claudeHomeWithAccountSync(context, [{ name: 'pstack', marketplaceName: 'pstack-claude' }], []);
    const runner = recordingRunner();
    const outcome = installMarketplacePlugins(
        [PSTACK_PLUGIN_SPEC],
        { claudeRoot, hosts: ['claude'], environment: {} },
        { ...runner, writeLine: () => {} },
    );
    assert.equal(outcome.status, 'installed');
    assert.ok(runner.calls.some(call => call.commandArguments.includes(PSTACK_PLUGIN_IDENTIFIER)));
});

test('should uninstall a marketplace pstack an earlier run left beside the account-synced copy', (context) => {
    const claudeRoot = claudeHomeWithAccountSync(context, [{ name: 'pstack', marketplaceName: 'pstack-claude' }]);
    const versionsDirectory = join(claudeRoot, 'plugins', 'cache', 'pstack-claude', 'pstack');
    mkdirSync(join(versionsDirectory, '0.9.155'), { recursive: true });
    const runner = recordingRunner();
    const outcome = installMarketplacePlugins(
        [PSTACK_PLUGIN_SPEC],
        { claudeRoot, hosts: ['claude'], environment: {} },
        { ...runner, writeLine: () => {} },
    );
    assert.equal(outcome.status, 'skipped');
    assert.deepEqual(runner.calls.map(call => call.commandArguments), [
        ['plugin', 'uninstall', PSTACK_PLUGIN_IDENTIFIER],
    ]);
    assert.equal(runner.calls[0].environment.CLAUDE_CONFIG_DIR, claudeRoot);
});

test('saved options stay when the marketplace copy beside an account-synced plugin is uninstalled', (context) => {
    const claudeRoot = claudeHomeWithAccountSync(context, [{ name: 'pstack', marketplaceName: 'pstack-claude' }]);
    mkdirSync(join(claudeRoot, 'plugins', 'cache', 'pstack-claude', 'pstack', '0.9.155'), { recursive: true });
    const settingsPath = join(claudeRoot, 'settings.json');
    const pluginConfigs = { [PSTACK_PLUGIN_IDENTIFIER]: { options: { theme: 'dark' } } };
    writeFileSync(settingsPath, JSON.stringify({ model: 'opus', pluginConfigs }));
    const runner = recordingRunner((executable, commandArguments) => {
        if (commandArguments[1] === 'uninstall') {
            writeFileSync(settingsPath, JSON.stringify({ model: 'opus', pluginConfigs: {} }));
        }
        return { status: 0, stderr: '' };
    });
    installMarketplacePlugins(
        [PSTACK_PLUGIN_SPEC],
        { claudeRoot, hosts: ['claude'], environment: {} },
        { ...runner, writeLine: () => {} },
    );
    assert.equal(runner.calls.length, 1);
    assert.deepEqual(JSON.parse(readFileSync(settingsPath, 'utf8')), { model: 'opus', pluginConfigs });
});

test('the plugin is installed again when its saved options cannot be put back', (context) => {
    const claudeRoot = mkdtempSync(join(tmpdir(), 'claude-home-'));
    context.after(() => rmSync(claudeRoot, { recursive: true, force: true }));
    const warnings = context.mock.method(console, 'warn', () => {});
    const settingsPath = join(claudeRoot, 'settings.json');
    writeFileSync(settingsPath, JSON.stringify({ pluginConfigs: { [PSTACK_PLUGIN_IDENTIFIER]: { options: { theme: 'dark' } } } }));
    let isRemoved = false;
    const runner = recordingRunner((executable, commandArguments) => {
        if (commandArguments.includes('remove')) {
            isRemoved = true;
            writeFileSync(settingsPath, '[]');
        }
        return isRemoved
            ? { status: 0, stderr: '' }
            : { status: 1, stderr: 'Source path does not exist: plugins/pstack' };
    });
    installMarketplacePlugins(
        [PSTACK_PLUGIN_SPEC],
        { claudeRoot, hosts: ['claude'], environment: {} },
        { ...runner, writeLine: () => {} },
    );
    assert.equal(runner.calls.at(-1).commandArguments[1], 'install');
    assert.match(warnings.mock.calls[0].arguments[0], /Could not put saved plugin options back/);
});

test('should leave pstack to the account sync in a cloud session that holds only an orphaned copy', (context) => {
    const claudeRoot = claudeHomeWithAccountSync(context, [{ name: 'pstack', marketplaceName: 'pstack-claude' }]);
    const orphanedVersion = join(claudeRoot, 'plugins', 'cache', 'pstack-claude', 'pstack', '0.9.55');
    mkdirSync(orphanedVersion, { recursive: true });
    writeFileSync(join(orphanedVersion, '.orphaned_at'), '1');
    writeFileSync(join(claudeRoot, 'plugins', 'installed_plugins.json'), JSON.stringify({
        plugins: { [PSTACK_PLUGIN_IDENTIFIER]: [{ scope: 'user', installPath: orphanedVersion, version: '0.9.55' }] },
    }));
    const runner = recordingRunner();
    const outcome = installMarketplacePlugins(
        [PSTACK_PLUGIN_SPEC],
        { claudeRoot, hosts: ['claude'], environment: { CLAUDE_CODE_REMOTE: 'true' } },
        { ...runner, writeLine: () => {} },
    );
    assert.equal(outcome.status, 'skipped');
    assert.deepEqual(runner.calls.filter(call => call.commandArguments[1] === 'install'), []);
});

const MODS_FRAMEWORK_CHECKOUT = resolve(
    process.env.MODS_FRAMEWORK_CHECKOUT || join(import.meta.dirname, '..', '..', '..', '..', 'mod-deck'),
);
const MODS_FRAMEWORK_REMOTE_URL = `https://github.com/${MODS_FRAMEWORK_MARKETPLACE_REPOSITORY}.git`;

test(
    'should install the mods plugins through the production installer from a marketplace checkout',
    {
        skip: !existsSync(join(MODS_FRAMEWORK_CHECKOUT, '.claude-plugin', 'marketplace.json'))
            && 'no mod-deck checkout (set MODS_FRAMEWORK_CHECKOUT)',
    },
    (context) => {
        if (runHostCommand('claude', ['--version']).status !== 0) {
            context.skip('claude CLI is not installed');
            return;
        }
        const claudeRoot = mkdtempSync(join(tmpdir(), 'mods-marketplace-'));
        context.after(() => rmSync(claudeRoot, { recursive: true, force: true }));
        const environment = {
            CLAUDE_CONFIG_DIR: claudeRoot,
            GIT_CONFIG_COUNT: '1',
            GIT_CONFIG_KEY_0: `url.${MODS_FRAMEWORK_CHECKOUT}.insteadOf`,
            GIT_CONFIG_VALUE_0: MODS_FRAMEWORK_REMOTE_URL,
        };
        const allSpecs = modsFrameworkPluginSpecs([], {});
        const runWithCheckoutRewrite = (executable, commandArguments, options = {}) => runHostCommand(
            executable,
            commandArguments,
            { ...options, environment: { ...environment, ...options.environment } },
        );
        const outcome = installMarketplacePlugins(
            allSpecs,
            { claudeRoot, hosts: ['claude'], environment },
            { runCommand: runWithCheckoutRewrite, writeLine: () => {} },
        );
        assert.equal(outcome.status, 'installed', JSON.stringify(outcome));
        const listed = runHostCommand('claude', ['plugin', 'list'], { environment });
        assert.equal(listed.status, 0, listed.stdout + listed.stderr);
        for (const eachSpec of allSpecs) {
            assert.ok(listed.stdout.includes(eachSpec.pluginIdentifier), listed.stdout);
        }
    },
);

test('the session strip installs for Claude from this repository marketplace and can be turned off', () => {
    const plan = marketplacePluginsPlan([SESSION_STRIP_PLUGIN_SPEC], 'claude');
    assert.ok(JSON.stringify(plan).includes('session-strip@claude-dev-env'));
    assert.ok(JSON.stringify(plan).includes('jl-cmd-projects/claude-dev-env'));
    assert.equal(shouldInstallMarketplacePlugin(SESSION_STRIP_PLUGIN_SPEC, [], {}), true);
    assert.equal(shouldInstallMarketplacePlugin(SESSION_STRIP_PLUGIN_SPEC, ['--no-session-strip'], {}), false);
    assert.equal(shouldInstallMarketplacePlugin(SESSION_STRIP_PLUGIN_SPEC, [], { CDE_INSTALL_SESSION_STRIP: '0' }), false);
});

function withSettingsFile(initialSettings, check) {
    const claudeRoot = mkdtempSync(join(tmpdir(), 'auto-update-'));
    const settingsPath = join(claudeRoot, 'settings.json');
    try {
        if (initialSettings) writeFileSync(settingsPath, JSON.stringify(initialSettings));
        check(settingsPath, () => JSON.parse(readFileSync(settingsPath, 'utf8')));
    } finally {
        rmSync(claudeRoot, { recursive: true, force: true });
    }
}

const SESSION_STRIP_MARKETPLACE_ENTRY = {
    source: { source: 'github', repo: 'jl-cmd-projects/claude-dev-env' },
};

test('auto-update adds the marketplace entry to a home without settings', () => {
    withSettingsFile(null, (settingsPath, readSettings) => {
        writeMarketplaceAutoUpdate(SESSION_STRIP_PLUGIN_SPEC, settingsPath, true, [], {});
        assert.deepEqual(readSettings(), {
            extraKnownMarketplaces: { 'claude-dev-env': { ...SESSION_STRIP_MARKETPLACE_ENTRY, autoUpdate: true } },
        });
    });
});

test('auto-update keeps every other key', () => {
    const initialSettings = {
        model: 'opus',
        env: { OTHER: 'x' },
        extraKnownMarketplaces: {
            'claude-dev-env': SESSION_STRIP_MARKETPLACE_ENTRY,
            other: { source: { source: 'github', repo: 'owner/other' } },
        },
    };
    withSettingsFile(initialSettings, (settingsPath, readSettings) => {
        writeMarketplaceAutoUpdate(SESSION_STRIP_PLUGIN_SPEC, settingsPath, true, [], {});
        assert.deepEqual(readSettings(), {
            ...initialSettings,
            extraKnownMarketplaces: {
                ...initialSettings.extraKnownMarketplaces,
                'claude-dev-env': { ...SESSION_STRIP_MARKETPLACE_ENTRY, autoUpdate: true },
            },
        });
    });
});

test('auto-update leaves settings alone when the session strip is opted out', () => {
    for (const [argumentList, environment] of [
        [['--no-session-strip'], {}],
        [[], { CDE_INSTALL_SESSION_STRIP: '0' }],
    ]) {
        withSettingsFile({ model: 'opus' }, (settingsPath, readSettings) => {
            writeMarketplaceAutoUpdate(SESSION_STRIP_PLUGIN_SPEC, settingsPath, true, argumentList, environment);
            assert.deepEqual(readSettings(), { model: 'opus' });
        });
    }
});

test('a second auto-update run changes nothing', () => {
    withSettingsFile({ model: 'opus' }, (settingsPath) => {
        writeMarketplaceAutoUpdate(SESSION_STRIP_PLUGIN_SPEC, settingsPath, true, [], {});
        const afterFirstRun = readFileSync(settingsPath, 'utf8');
        const secondRun = writeMarketplaceAutoUpdate(SESSION_STRIP_PLUGIN_SPEC, settingsPath, true, [], {});
        assert.deepEqual(secondRun.addedKeys, []);
        assert.equal(readFileSync(settingsPath, 'utf8'), afterFirstRun);
    });
});

test('auto-update keeps the indentation the settings file already uses', () => {
    withSettingsFile(null, (settingsPath) => {
        writeFileSync(settingsPath, '{\n  "model": "opus"\n}\n');
        writeMarketplaceAutoUpdate(SESSION_STRIP_PLUGIN_SPEC, settingsPath, true, [], {});
        assert.match(readFileSync(settingsPath, 'utf8'), /\n {2}"model": "opus",\n/);
    });
});

test('auto-update names the file to fix when settings cannot be read', () => {
    for (const brokenText of ['{"model": "opus",}', 'null', '[]']) {
        withSettingsFile(null, (settingsPath) => {
            writeFileSync(settingsPath, brokenText);
            assert.throws(
                () => writeMarketplaceAutoUpdate(SESSION_STRIP_PLUGIN_SPEC, settingsPath, true, [], {}),
                /settings\.json .*Fix it and rerun\./,
            );
            assert.equal(readFileSync(settingsPath, 'utf8'), brokenText);
        });
    }
});

test('auto-update leaves a marketplace list or entry that is not an object', () => {
    for (const extraKnownMarketplaces of [{ 'claude-dev-env': true }, 5, 'x', []]) {
        withSettingsFile({ extraKnownMarketplaces }, (settingsPath, readSettings) => {
            const outcome = writeMarketplaceAutoUpdate(SESSION_STRIP_PLUGIN_SPEC, settingsPath, true, [], {});
            assert.deepEqual(outcome.addedKeys, []);
            assert.deepEqual(readSettings(), { extraKnownMarketplaces });
        });
    }
});
