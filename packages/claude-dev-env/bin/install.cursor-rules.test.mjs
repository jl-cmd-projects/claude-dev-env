import { test } from 'node:test';
import { strict as assert } from 'node:assert';
import {
    mkdtempSync,
    mkdirSync,
    writeFileSync,
    readFileSync,
    existsSync,
    copyFileSync,
    rmSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { execFileSync, execSync } from 'node:child_process';
import {
    resolveInstallRoot,
} from './resolve-install-root.mjs';
import {
    DEFAULT_CURSOR_DIRECTORY_NAME,
    CURSOR_RULES_DIRECTORY_NAME,
} from './install-constants.mjs';

const THIS_DIRECTORY = dirname(fileURLToPath(import.meta.url));
const INSTALLER_PATH = join(THIS_DIRECTORY, 'install.mjs');
const PACKAGE_DIRECTORY = dirname(THIS_DIRECTORY);

function runInstaller(homeDirectory, extraArguments, environmentOverrides = {}) {
    return execFileSync('node', [INSTALLER_PATH, ...extraArguments], {
        cwd: PACKAGE_DIRECTORY,
        encoding: 'utf8',
        env: {
            ...process.env,
            LLM_SETTINGS_PROFILES_ROOT: undefined,
            CDE_INSTALL_PSTACK: '0',
            CDE_INSTALL_DEEPSTACK: '0',
            CDE_INSTALL_PELE: '0',
            CDE_INSTALL_USAGE_WRAPUP: '0',
            CDE_INSTALL_SUBAGENT_MODELS: '0',
            CDE_INSTALL_SECURITY_GUIDANCE: '0',
            CDE_INSTALL_IBELICK_SKILLS: '0',
            HOME: homeDirectory,
            USERPROFILE: homeDirectory,
            CODEX_HOME: join(homeDirectory, '.codex'),
            CLAUDE_CONFIG_DIR: join(homeDirectory, '.claude'),
            GIT_CONFIG_GLOBAL: join(homeDirectory, '.gitconfig'),
            ...environmentOverrides,
        },
    });
}

test('a reinstall moves the Cursor rules an older install generated and keeps a local mdc', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-cursor-install-'));
    try {
        runInstaller(homeDirectory, []);
        const cursorDirectory = join(homeDirectory, DEFAULT_CURSOR_DIRECTORY_NAME);
        const rulesDirectory = join(cursorDirectory, CURSOR_RULES_DIRECTORY_NAME);
        const generatedRulePath = join(rulesDirectory, 'asd-ste100-language.mdc');
        const syncManifestPath = join(cursorDirectory, '.sync-manifest.json');
        const localRulePath = join(rulesDirectory, 'user-local.mdc');
        mkdirSync(rulesDirectory, { recursive: true });
        writeFileSync(generatedRulePath, 'generated\n');
        writeFileSync(syncManifestPath, '{}\n');
        writeFileSync(localRulePath, 'keep-me\n');
        const manifestPath = join(homeDirectory, '.claude', '.claude-dev-env-manifest.json');
        const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
        manifest.files.push(generatedRulePath, syncManifestPath);
        writeFileSync(manifestPath, JSON.stringify(manifest, null, 2) + '\n');

        runInstaller(homeDirectory, []);

        assert.equal(existsSync(generatedRulePath), false);
        assert.equal(existsSync(syncManifestPath), false);
        assert.equal(readFileSync(localRulePath, 'utf8'), 'keep-me\n');
        const reinstalledManifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
        assert.equal(reinstalledManifest.files.includes(generatedRulePath), false);
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

test('--only journal is rejected before the policy is seeded; --only core seeds it and writes no Cursor rules', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-cursor-groups-'));
    try {
        const cursorRulesDirectory = join(
            homeDirectory,
            DEFAULT_CURSOR_DIRECTORY_NAME,
            CURSOR_RULES_DIRECTORY_NAME,
        );
        const policyPath = join(homeDirectory, '.agents', 'rules', 'subagent-model-policy.json');
        assert.throws(
            () => runInstaller(homeDirectory, ['--only', 'journal']),
            error => error.status === 1 && /Unknown group\(s\): journal/.test(error.stderr),
        );
        assert.equal(existsSync(policyPath), false);

        runInstaller(homeDirectory, ['--only', 'core']);
        assert.equal(existsSync(policyPath), true);
        assert.equal(existsSync(cursorRulesDirectory), false);
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});


test('installs the files needed to open verified native replies', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-verified-reply-install-'));
    try {
        const { managedRoot } = resolveInstallRoot({ homeDirectory, environment: {}, explicitTarget: null });
        runInstaller(homeDirectory, ['--only', 'core']);
        const plugin = join(managedRoot, 'hooks', 'claude', 'reply-verification');
        const registration = JSON.parse(readFileSync(join(plugin, 'hooks', 'hooks.json'), 'utf8'));
        assert.equal(existsSync(join(plugin, '.claude-plugin', 'plugin.json')), true);
        for (const modulePath of registration.modules) {
            assert.equal(existsSync(join(plugin, 'hooks', modulePath)), true);
        }
        assert.equal(existsSync(join(managedRoot, 'hooks', 'omp', 'verified-display.yml')), true);
        assert.equal(existsSync(join(managedRoot, 'scripts', 'codex_verified_display.py')), true);
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});


test('registers the turn review Stop hook in the background on Claude Code only', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-turn-review-install-'));
    try {
        const resolution = resolveInstallRoot({ homeDirectory, environment: {}, explicitTarget: null });

        runInstaller(homeDirectory, ['--only', 'core']);

        const claudeSettings = JSON.parse(readFileSync(join(resolution.managedRoot, 'settings.json'), 'utf8'));
        const turnReviewHooks = eventName => claudeSettings.hooks[eventName].flatMap(
            group => group.hooks.filter(hook => String(hook.command).includes('blocking/turn_review_gate.py')),
        );
        const [stopHook] = turnReviewHooks('Stop');
        assert.equal(turnReviewHooks('Stop').length, 1);
        assert.equal(stopHook.asyncRewake, true);
        assert.equal(stopHook.timeout, 300);
        assert.equal(typeof stopHook.rewakeSummary, 'string');
        const [promptHook] = turnReviewHooks('UserPromptSubmit');
        assert.equal(promptHook.asyncRewake, undefined);
        const codexHooksText = readFileSync(join(homeDirectory, '.codex', 'hooks.json'), 'utf8');
        assert.equal(codexHooksText.includes('turn_review_gate.py'), false, 'Codex gets no turn review');
        const cursorHooksPath = join(homeDirectory, DEFAULT_CURSOR_DIRECTORY_NAME, 'hooks.json');
        const cursorHooksText = existsSync(cursorHooksPath) ? readFileSync(cursorHooksPath, 'utf8') : '';
        assert.equal(cursorHooksText.includes('turn_review_gate.py'), false, 'Cursor gets no turn review');
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});


test('seeds one editable policy and one native Codex routing hook', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-routing-install-'));
    try {
        const resolution = resolveInstallRoot({
            homeDirectory,
            environment: {},
            explicitTarget: null,
        });
        const policyPath = join(resolution.agentsHome, 'rules', 'subagent-model-policy.json');
        const installedRulesPolicyPath = join(
            resolution.managedRoot,
            'rules',
            'subagent-model-policy.json',
        );
        const codexHooksPath = join(homeDirectory, '.codex', 'hooks.json');

        runInstaller(homeDirectory, ['--only', 'core']);

        assert.equal(existsSync(policyPath), true);
        assert.equal(existsSync(installedRulesPolicyPath), false);
        const firstCodexHooks = JSON.parse(readFileSync(codexHooksPath, 'utf8'));
        const firstRoutingGroups = firstCodexHooks.hooks.PreToolUse.filter(
            group => group.matcher === 'multi_agent_v1__spawn_agent',
        );
        assert.equal(firstRoutingGroups.length, 1);
        assert.equal(firstRoutingGroups[0].hooks.length, 3);
        assert.match(firstRoutingGroups[0].hooks[0].command, /subagent_model_routing\.mjs/);
        assert.match(firstRoutingGroups[0].hooks[1].command, /spawn_readiness_hook\.py/);
        assert.match(firstRoutingGroups[0].hooks[2].command, /spawn_oversight_hook\.py/);
        assert.deepEqual(
            firstCodexHooks.hooks.PreToolUse.map(group => group.matcher),
            ['multi_agent_v1__spawn_agent'],
        );
        assert.deepEqual(Object.keys(firstCodexHooks.hooks), ['PreToolUse', 'UserPromptSubmit', 'PostToolUse', 'Stop', 'SubagentStop', 'SessionStart']);
        const allCodexPostToolUseCommands = firstCodexHooks.hooks.PostToolUse.flatMap(
            group => group.hooks.map(hook => hook.command),
        );
        assert.equal(allCodexPostToolUseCommands.length, 1, 'Codex gets the owned PR review loop and no other PostToolUse hook');
        assert.match(allCodexPostToolUseCommands[0], /advisory\/owned_pr_review_loop\.py/);
        assert.equal(
            firstCodexHooks.hooks.PostToolUse[0].matcher,
            'Bash|PowerShell|exec_command|shell_command|mcp__.*__(create_pull_request|github_create_pull_request)',
            'Codex has no shell dispatcher, so its review loop group matches the shell tool names itself',
        );
        const allCodexStopCommands = firstCodexHooks.hooks.Stop.flatMap(group => group.hooks.map(hook => hook.command));
        assert.equal(allCodexStopCommands.length, 1, 'Codex gets the open tasks Stop gate and no other Stop hook');
        assert.match(allCodexStopCommands[0], /open_tasks_stop_gate\.py/);
        const subagentCommands = firstCodexHooks.hooks.SubagentStop.flatMap(group => group.hooks.map(hook => hook.command));
        assert.equal(subagentCommands.length, 1);
        assert.match(subagentCommands[0], /open_tasks_stop_gate\.py["']? --codex-child-stop$/);
        const allCodexSessionStartGroups = firstCodexHooks.hooks.SessionStart;
        assert.deepEqual(allCodexSessionStartGroups.map(group => group.matcher), ['compact']);
        const allCodexSessionStartCommands = allCodexSessionStartGroups.flatMap(group => group.hooks.map(hook => hook.command));
        assert.equal(allCodexSessionStartCommands.length, 1, 'Codex gets the compaction recall and no other SessionStart hook');
        assert.match(allCodexSessionStartCommands[0], /compaction_recall_prompt\.py["']? --codex$/);
        assert.equal(
            (firstCodexHooks.hooks.UserPromptSubmit ?? []).some(group =>
                group.hooks.some(hook => String(hook.command).includes('deepen_first_prompt.py')),
            ),
            false,
        );
        assert.equal(
            firstCodexHooks.hooks.PreToolUse.some(group => group.matcher === 'Write|Edit|MultiEdit|apply_patch'),
            false,
        );
        const allFirstCodexPromptCommands = firstCodexHooks.hooks.UserPromptSubmit.flatMap(
            group => group.hooks.map(hook => String(hook.command)),
        );
        assert.ok(allFirstCodexPromptCommands.length > 0);
        assert.equal(allFirstCodexPromptCommands.some(command => command.includes('turn_review_gate.py')), false);
        const claudeSettings = JSON.parse(readFileSync(join(resolution.managedRoot, 'settings.json'), 'utf8'));
        for (const eachEvent of ['UserPromptSubmit', 'Stop']) {
            assert.equal(
                claudeSettings.hooks[eachEvent].some(group =>
                    group.hooks.some(hook => String(hook.command).includes('blocking/turn_review_gate.py')),
                ),
                true,
                `Claude Code keeps the turn review gate on ${eachEvent}`,
            );
        }
        const managedPromptCommand = firstCodexHooks.hooks.UserPromptSubmit[0].hooks[0].command;
        const managedPromptScriptPath = managedPromptCommand.match(/\S+\.py/)[0];
        firstCodexHooks.hooks.UserPromptSubmit.push({
            matcher: '',
            hooks: [{
                type: 'command',
                command: managedPromptCommand.replace(
                    managedPromptScriptPath,
                    join(dirname(dirname(managedPromptScriptPath)), 'blocking', 'turn_review_gate.py'),
                ),
            }],
        });

        const editedPolicy = '{"schemaVersion":1,"edited":true}\n';
        writeFileSync(policyPath, editedPolicy);
        firstCodexHooks.hooks.PreToolUse.push({
            matcher: 'custom',
            hooks: [{ type: 'command', command: 'python user-hook.py' }],
        });
        writeFileSync(codexHooksPath, JSON.stringify(firstCodexHooks, null, 2) + '\n');

        runInstaller(homeDirectory, ['--only', 'core']);

        assert.equal(readFileSync(policyPath, 'utf8'), editedPolicy);
        const secondCodexHooks = JSON.parse(readFileSync(codexHooksPath, 'utf8'));
        assert.equal(
            secondCodexHooks.hooks.UserPromptSubmit.some(group =>
                group.hooks.some(hook => String(hook.command).includes('turn_review_gate.py')),
            ),
            false,
            'an update strips the turn review gate from the Codex prompt hooks',
        );
        assert.equal(
            secondCodexHooks.hooks.PreToolUse.filter(
                group => group.matcher === 'multi_agent_v1__spawn_agent',
            ).length,
            1,
        );
        assert.equal(
            secondCodexHooks.hooks.PreToolUse.some(
                group => group.matcher === 'custom'
                    && group.hooks.some(hook => hook.command === 'python user-hook.py'),
            ),
            true,
        );
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

test('reinstall moves the old routing hook and keeps user hooks', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-routing-hook-upgrade-'));
    try {
        const resolution = resolveInstallRoot({
            homeDirectory,
            environment: {},
            explicitTarget: null,
        });
        const codexHooksPath = join(homeDirectory, '.codex', 'hooks.json');
        const manifestPath = resolution.manifestFilePath;
        const routingHookPath = join(
            homeDirectory,
            '.codex',
            'hooks',
            'routing',
            'subagent_model_routing.mjs',
        );
        const oldRoutingHookPath = join(
            homeDirectory,
            '.codex',
            'hooks',
            'blocking',
            'subagent_model_routing.mjs',
        );

        runInstaller(homeDirectory, []);
        const firstCodexHooks = JSON.parse(readFileSync(codexHooksPath, 'utf8'));
        const firstRoutingGroup = firstCodexHooks.hooks.PreToolUse.find(
            group => group.matcher === 'multi_agent_v1__spawn_agent',
        );
        firstRoutingGroup.hooks[0].command = firstRoutingGroup.hooks[0].command.replace(
            /routing([\\/])subagent_model_routing\.mjs$/,
            'blocking$1subagent_model_routing.mjs',
        );
        firstCodexHooks.hooks.PreToolUse.push({
            matcher: 'custom',
            hooks: [{ type: 'command', command: 'node user-hook.mjs' }],
        });
        writeFileSync(codexHooksPath, JSON.stringify(firstCodexHooks, null, 2) + '\n');
        copyFileSync(routingHookPath, oldRoutingHookPath);
        rmSync(routingHookPath);

        const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
        manifest.files = manifest.files.map(file => file.replace(
            /([\\/])routing([\\/]subagent_model_routing\.mjs)$/,
            '$1blocking$2',
        ));
        writeFileSync(manifestPath, JSON.stringify(manifest, null, 2) + '\n');

        runInstaller(homeDirectory, []);

        const secondCodexHooks = JSON.parse(readFileSync(codexHooksPath, 'utf8'));
        const routingGroups = secondCodexHooks.hooks.PreToolUse.filter(
            group => group.matcher === 'multi_agent_v1__spawn_agent',
        );
        assert.equal(routingGroups.length, 1);
        assert.match(routingGroups[0].hooks[0].command, /[\\/]hooks[\\/]routing[\\/]subagent_model_routing\.mjs/);
        assert.doesNotMatch(
            JSON.stringify(secondCodexHooks),
            /[\\/]hooks[\\/]blocking[\\/]subagent_model_routing\.mjs/,
        );
        assert.equal(existsSync(routingHookPath), true);
        assert.equal(existsSync(oldRoutingHookPath), false);
        assert.equal(
            secondCodexHooks.hooks.PreToolUse.some(
                group => group.matcher === 'custom'
                    && group.hooks.some(hook => hook.command === 'node user-hook.mjs'),
            ),
            true,
        );
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

test('Codex reinstall removes omitted package hooks and preserves user configuration', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-codex-migration-'));
    try {
        const codexHome = join(homeDirectory, 'custom-codex');
        const codexHooksPath = join(codexHome, 'hooks.json');
        const configPath = join(codexHome, 'config.toml');
        const disabledConfig = '[features]\nhooks = false\n';
        const allLegacyRegistrations = [
            ['PreToolUse', 'Edit', '.claude', 'blocking/pre_tool_use_dispatcher.py'],
            ['PreToolUse', 'Bash', '.agents', 'blocking/bash_pre_tool_use_dispatcher.py'],
            ['PreToolUse', 'Agent|Task', 'custom-codex', 'session/skill_loaded_reminder.py'],
            ['SessionStart', '*', 'custom-codex', 'session/issue_tracker_session_starter.py'],
            ['Stop', '*', '.claude', 'session/skill_loaded_reminder.py'],
            ['SessionEnd', '*', 'custom-codex', 'lifecycle/session_end_cleanup.py'],
        ];
        const hooksByEvent = {};
        for (const [event, matcher, root, script] of allLegacyRegistrations) {
            hooksByEvent[event] ??= [];
            hooksByEvent[event].push({
                matcher,
                metadata: 'keep-group',
                hooks: [
                    { type: 'command', command: `python "${join(homeDirectory, root, 'hooks', script)}"` },
                    { type: 'command', command: `user-${event}-${matcher}`, timeout: 7 },
                ],
            });
        }
        const foreignCommand = `python "${join(homeDirectory, 'foreign', '.claude', 'hooks', 'blocking', 'pre_tool_use_dispatcher.py')}"`;
        hooksByEvent.PreToolUse.push({ matcher: 'foreign', hooks: [{ type: 'command', command: foreignCommand }] });
        const suffixCommand = `python "${join(codexHome, 'hooks', 'blocking', 'pre_tool_use_dispatcher.py.backup')}"`;
        hooksByEvent.PreToolUse.push({ matcher: 'suffix', hooks: [{ type: 'command', command: suffixCommand }] });
        hooksByEvent.SubagentStop = [{ matcher: 'custom-child', hooks: [{ type: 'command', command: 'user-child-hook' }] }];
        hooksByEvent.CustomEvent = { metadata: 'keep-event' };
        hooksByEvent.PostToolUse = [{ matcher: 'Write', hooks: [{ type: 'command', command: 'python user-post-tool-use.py' }] }];
        const expectedUserHooks = JSON.parse(JSON.stringify(hooksByEvent));
        for (const eachGroup of Object.values(expectedUserHooks).flat()) {
            if (eachGroup.hooks && eachGroup.metadata) eachGroup.hooks.shift();
        }
        hooksByEvent.LegacyValidator = [{ hooks: [{ type: 'command', command: 'python -c "sys.path.insert(0, __claude_dev_env_managed_hooks__); from validators.run_all_validators import main; main()"' }] }];
        mkdirSync(codexHome, { recursive: true });
        writeFileSync(configPath, disabledConfig);
        writeFileSync(codexHooksPath, JSON.stringify({ enabled: false, metadata: 'keep-file', hooks: hooksByEvent }));

        runInstaller(homeDirectory, ['--only', 'core'], { CODEX_HOME: codexHome });

        const migratedHooks = JSON.parse(readFileSync(codexHooksPath, 'utf8'));
        const allSpawnGroups = migratedHooks.hooks.PreToolUse.filter(eachGroup =>
            eachGroup.matcher === 'multi_agent_v1__spawn_agent');
        assert.equal(allSpawnGroups.length, 1);
        assert.equal(
            migratedHooks.hooks.PreToolUse.flatMap(eachGroup => eachGroup.hooks)
                .some(eachHook => String(eachHook.command).includes('skill_loaded_reminder.py')),
            false,
        );
        migratedHooks.hooks.PreToolUse = migratedHooks.hooks.PreToolUse.filter(eachGroup => !allSpawnGroups.includes(eachGroup));
        const allPackagePromptCommands = (migratedHooks.hooks.UserPromptSubmit ?? [])
            .flatMap(eachGroup => eachGroup.hooks)
            .map(eachHook => eachHook.command);
        assert.equal(allPackagePromptCommands.some(eachCommand => eachCommand.includes('deepen_first_prompt.py')), false);
        delete migratedHooks.hooks.UserPromptSubmit;
        const allPackageStopGroups = migratedHooks.hooks.Stop.filter(eachGroup =>
            eachGroup.hooks.some(eachHook => eachHook.command.includes('open_tasks_stop_gate.py')));
        assert.equal(allPackageStopGroups.length, 1);
        migratedHooks.hooks.Stop = migratedHooks.hooks.Stop.filter(eachGroup => !allPackageStopGroups.includes(eachGroup));
        const managedChildGroups = migratedHooks.hooks.SubagentStop.filter(group =>
            group.hooks.some(hook => hook.command.includes('open_tasks_stop_gate.py')));
        assert.equal(managedChildGroups.length, 1);
        migratedHooks.hooks.SubagentStop = migratedHooks.hooks.SubagentStop.filter(group => !managedChildGroups.includes(group));
        const allPackageSessionStartGroups = migratedHooks.hooks.SessionStart.filter(eachGroup =>
            eachGroup.hooks.some(eachHook => eachHook.command.includes('compaction_recall_prompt.py')));
        assert.equal(allPackageSessionStartGroups.length, 1);
        migratedHooks.hooks.SessionStart = migratedHooks.hooks.SessionStart.filter(
            eachGroup => !allPackageSessionStartGroups.includes(eachGroup));
        const allPackagePostToolUseGroups = migratedHooks.hooks.PostToolUse.filter(eachGroup =>
            eachGroup.hooks.some(eachHook => eachHook.command.includes('owned_pr_review_loop.py')));
        assert.equal(allPackagePostToolUseGroups.length, 1);
        assert.equal(allPackagePostToolUseGroups[0].hooks.length, 1);
        migratedHooks.hooks.PostToolUse = migratedHooks.hooks.PostToolUse.filter(eachGroup => !allPackagePostToolUseGroups.includes(eachGroup));
        assert.deepEqual(migratedHooks, { enabled: false, metadata: 'keep-file', hooks: expectedUserHooks });
        assert.equal(readFileSync(configPath, 'utf8'), disabledConfig);
        const firstInstall = readFileSync(codexHooksPath, 'utf8');
        runInstaller(homeDirectory, ['--only', 'core'], { CODEX_HOME: codexHome });
        assert.equal(readFileSync(codexHooksPath, 'utf8'), firstInstall);
        const claudeSettings = JSON.parse(readFileSync(join(homeDirectory, '.claude', 'settings.json'), 'utf8'));
        assert.ok(claudeSettings.hooks.SessionStart.length > 0);
        assert.ok(claudeSettings.hooks.PreToolUse.some(eachGroup => eachGroup.matcher === 'Bash'));
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

test('uninstall removes the routing hook and keeps a Codex user hook', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-routing-uninstall-'));
    try {
        const profileRoot = join(homeDirectory, 'named-profile');
        const codexHooksPath = join(profileRoot, '.codex', 'hooks.json');
        const targetArguments = ['--target', profileRoot];
        runInstaller(homeDirectory, [...targetArguments, '--only', 'core']);
        const codexHooks = JSON.parse(readFileSync(codexHooksPath, 'utf8'));
        codexHooks.hooks.PreToolUse.push({
            matcher: 'custom',
            hooks: [{ type: 'command', command: 'python user-hook.py' }],
        });
        writeFileSync(codexHooksPath, JSON.stringify(codexHooks, null, 2) + '\n');

        runInstaller(homeDirectory, [...targetArguments, '--uninstall']);

        const remainingHooks = JSON.parse(readFileSync(codexHooksPath, 'utf8'));
        assert.equal(
            remainingHooks.hooks.PreToolUse.some(group => group.matcher === 'multi_agent_v1__spawn_agent'),
            false,
        );
        assert.equal(
            remainingHooks.hooks.PreToolUse.some(
                group => group.matcher === 'custom'
                    && group.hooks.some(hook => hook.command === 'python user-hook.py'),
            ),
            true,
        );
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

const RETIRED_DEEPEN_CODEX_BLOCK = '<!-- claude-dev-env deepen: start -->\nDeepen the first interactive user task.\n<!-- claude-dev-env deepen: end -->\n';

function allSettingsHookCommands(settingsPath) {
    const settings = JSON.parse(readFileSync(settingsPath, 'utf8'));
    return Object.values(settings.hooks ?? {})
        .flatMap(allGroups => allGroups)
        .flatMap(group => group.hooks ?? [])
        .map(hook => String(hook.command));
}

function assertNoDeepenPieceInstalled(homeDirectory, cursorSkillPath, codexGuidancePath, settingsPath) {
    assert.equal(existsSync(cursorSkillPath), false, 'the Cursor deepen skill is gone');
    assert.equal(existsSync(join(homeDirectory, '.claude', 'skills', 'deepen')), false, 'the Claude deepen skill is gone');
    assert.equal(existsSync(join(homeDirectory, '.claude', 'commands', 'deepen.md')), false, 'the /deepen command is gone');
    const codexGuidance = existsSync(codexGuidancePath) ? readFileSync(codexGuidancePath, 'utf8') : '';
    assert.doesNotMatch(codexGuidance, /claude-dev-env deepen/);
    assert.equal(
        allSettingsHookCommands(settingsPath).some(command => command.includes('deepen_first_prompt.py')),
        false,
        'settings.json runs no deepen hook',
    );
    const cursorHooksPath = join(homeDirectory, DEFAULT_CURSOR_DIRECTORY_NAME, 'hooks.json');
    const cursorHooksText = existsSync(cursorHooksPath) ? readFileSync(cursorHooksPath, 'utf8') : '';
    assert.equal(cursorHooksText.includes('deepen_first_prompt.py'), false, 'Cursor runs no deepen hook');
    const installedHookPath = join(homeDirectory, '.claude', 'hooks', 'session', 'deepen_first_prompt.py');
    if (existsSync(installedHookPath)) {
        assert.match(readFileSync(installedHookPath, 'utf8'), /claude-dev-env retired hook stand-in/);
    }
}

test('a full install over an old deepen install removes every deepen piece, and a repeat install keeps them out', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-deepen-retired-'));
    try {
        const claudeDirectory = join(homeDirectory, '.claude');
        const cursorSkillPath = join(homeDirectory, DEFAULT_CURSOR_DIRECTORY_NAME, 'skills', 'deepen', 'SKILL.md');
        const codexGuidancePath = join(homeDirectory, '.codex', 'AGENTS.md');
        const manifestPath = join(claudeDirectory, '.claude-dev-env-manifest.json');
        const settingsPath = join(claudeDirectory, 'settings.json');
        const retiredPluginVersion = join(claudeDirectory, 'plugins', 'cache', 'claude-dev-env', 'deepen-first-prompt', '0.1.0');
        const fakeClaudeLogPath = join(homeDirectory, 'fake-claude.log');
        const orphanedMarkerPath = join(retiredPluginVersion, '.orphaned_at');
        const isWindows = process.platform === 'win32';
        const fakeClaudePath = join(homeDirectory, isWindows ? 'fake-claude.cmd' : 'fake-claude.sh');
        writeFileSync(
            fakeClaudePath,
            isWindows
                ? `@echo off\r\n>>"${fakeClaudeLogPath}" echo %*\r\ntype nul > "${orphanedMarkerPath}"\r\n`
                : `#!/bin/sh\necho "$@" >> '${fakeClaudeLogPath}'\ntouch '${orphanedMarkerPath}'\n`,
            { mode: 0o755 },
        );
        const environment = { CDE_CLAUDE_EXECUTABLE: fakeClaudePath };

        runInstaller(homeDirectory, [], environment);

        mkdirSync(dirname(cursorSkillPath), { recursive: true });
        writeFileSync(cursorSkillPath, '# deepen\n');
        const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
        manifest.files.push(cursorSkillPath);
        writeFileSync(manifestPath, JSON.stringify(manifest, null, 2));
        writeFileSync(codexGuidancePath, `${readFileSync(codexGuidancePath, 'utf8')}${RETIRED_DEEPEN_CODEX_BLOCK}`);
        const settings = JSON.parse(readFileSync(settingsPath, 'utf8'));
        const reminderCommand = settings.hooks.UserPromptSubmit
            .flatMap(group => group.hooks)
            .map(hook => hook.command)
            .find(command => command.includes('skill_loaded_reminder.py'));
        settings.hooks.UserPromptSubmit.push({
            matcher: '',
            hooks: [{ type: 'command', command: reminderCommand.replace('skill_loaded_reminder.py', 'deepen_first_prompt.py'), timeout: 10 }],
        });
        writeFileSync(settingsPath, JSON.stringify(settings, null, 2));
        const cursorHooksPath = join(homeDirectory, DEFAULT_CURSOR_DIRECTORY_NAME, 'hooks.json');
        const cursorHooks = JSON.parse(readFileSync(cursorHooksPath, 'utf8'));
        cursorHooks.hooks.beforeSubmitPrompt = [{ command: "python3 '/old/hooks/session/deepen_first_prompt.py'", timeout: 10 }];
        writeFileSync(cursorHooksPath, JSON.stringify(cursorHooks, null, 2));
        mkdirSync(retiredPluginVersion, { recursive: true });

        runInstaller(homeDirectory, [], environment);

        assertNoDeepenPieceInstalled(homeDirectory, cursorSkillPath, codexGuidancePath, settingsPath);
        assert.match(readFileSync(fakeClaudeLogPath, 'utf8'), /^plugin uninstall deepen-first-prompt@claude-dev-env\r?$/m);
        assert.equal(existsSync(retiredPluginVersion), false, 'the retired plugin cache is gone');

        runInstaller(homeDirectory, [], environment);

        assertNoDeepenPieceInstalled(homeDirectory, cursorSkillPath, codexGuidancePath, settingsPath);
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

test('malformed Codex hooks restore the staged install', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-routing-malformed-'));
    try {
        const codexHooksPath = join(homeDirectory, '.codex', 'hooks.json');
        const claudeSettingsPath = join(homeDirectory, '.claude', 'settings.json');
        const originalCodexHooks = '{ malformed\n';
        const originalClaudeSettings = '{"hooks":{"PreToolUse":[{"matcher":"user","hooks":[{"type":"command","command":"user-hook"}]}]}}\n';
        mkdirSync(dirname(codexHooksPath), { recursive: true });
        mkdirSync(dirname(claudeSettingsPath), { recursive: true });
        writeFileSync(codexHooksPath, originalCodexHooks);
        writeFileSync(claudeSettingsPath, originalClaudeSettings);

        assert.throws(
            () => runInstaller(homeDirectory, ['--only', 'core']),
            error => error.status === 1,
        );
        assert.equal(readFileSync(codexHooksPath, 'utf8'), originalCodexHooks);
        assert.equal(readFileSync(claudeSettingsPath, 'utf8'), originalClaudeSettings);
        assert.equal(existsSync(join(homeDirectory, '.claude', 'hooks')), false);
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

test('malformed Codex hooks restore an uninstall', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-routing-uninstall-malformed-'));
    try {
        runInstaller(homeDirectory, ['--only', 'core']);
        const codexHooksPath = join(homeDirectory, '.codex', 'hooks.json');
        const manifestPath = join(homeDirectory, '.claude', '.claude-dev-env-manifest.json');
        const managedHookPath = join(
            homeDirectory,
            '.claude',
            'hooks',
            'routing',
            'subagent_model_routing.mjs',
        );
        writeFileSync(codexHooksPath, '{ malformed\n');

        assert.throws(
            () => runInstaller(homeDirectory, ['--uninstall']),
            error => error.status === 1,
        );
        assert.equal(existsSync(manifestPath), true);
        assert.equal(existsSync(managedHookPath), true);
        assert.equal(readFileSync(codexHooksPath, 'utf8'), '{ malformed\n');
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

test('two profiles keep separate Codex routing hooks', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-routing-profiles-'));
    try {
        const profileRoot = join(homeDirectory, 'named-profile');
        const mainCodexHooksPath = join(homeDirectory, '.codex', 'hooks.json');
        const profileCodexHooksPath = join(profileRoot, '.codex', 'hooks.json');
        runInstaller(homeDirectory, ['--only', 'core']);
        runInstaller(homeDirectory, ['--target', profileRoot, '--only', 'core']);

        const mainCodexHooks = JSON.parse(readFileSync(mainCodexHooksPath, 'utf8'));
        const profileCodexHooks = JSON.parse(readFileSync(profileCodexHooksPath, 'utf8'));
        const mainRoutingGroups = (mainCodexHooks.hooks?.PreToolUse ?? []).filter(
            group => group.matcher === 'multi_agent_v1__spawn_agent',
        );
        const profileRoutingGroups = profileCodexHooks.hooks.PreToolUse.filter(
            group => group.matcher === 'multi_agent_v1__spawn_agent',
        );
        assert.equal(mainRoutingGroups.length, 1);
        assert.equal(profileRoutingGroups.length, 1);
        assert.match(mainRoutingGroups[0].hooks[0].command, /[\\/]\.codex[\\/]hooks[\\/]routing[\\/]subagent_model_routing\.mjs/);
        assert.match(profileRoutingGroups[0].hooks[0].command, /named-profile[\\/]\.codex[\\/]hooks[\\/]routing[\\/]subagent_model_routing\.mjs/);
        assert.notEqual(mainRoutingGroups[0].hooks[0].command, profileRoutingGroups[0].hooks[0].command);

        const profileHookPath = join(
            profileRoot,
            '.codex',
            'hooks',
            'routing',
            'subagent_model_routing.mjs',
        );
        const profileHookResponse = JSON.parse(execFileSync(
            'node',
            [profileHookPath],
            {
                encoding: 'utf8',
                input: JSON.stringify({
                    tool_name: 'multi_agent_v1__spawn_agent',
                    tool_input: { model: 'Terra', reasoning_effort: 'medium' },
                }),
            },
        ));
        assert.equal(
            profileHookResponse.hookSpecificOutput.updatedInput.model,
            'gpt-5.6-luna',
        );
        assert.equal(
            profileHookResponse.hookSpecificOutput.updatedInput.reasoning_effort,
            'xhigh',
        );
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

test('uninstalling one profile keeps routing for another installed profile', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-routing-profile-uninstall-'));
    try {
        const profileRoot = join(homeDirectory, 'named-profile');
        const mainCodexHooksPath = join(homeDirectory, '.codex', 'hooks.json');
        const profileCodexHooksPath = join(profileRoot, '.codex', 'hooks.json');
        runInstaller(homeDirectory, ['--only', 'core']);
        runInstaller(homeDirectory, ['--target', profileRoot, '--only', 'core']);
        runInstaller(homeDirectory, ['--uninstall']);

        const mainCodexHooks = JSON.parse(readFileSync(mainCodexHooksPath, 'utf8'));
        const profileCodexHooks = JSON.parse(readFileSync(profileCodexHooksPath, 'utf8'));
        const mainRoutingGroups = (mainCodexHooks.hooks?.PreToolUse ?? []).filter(
            group => group.matcher === 'multi_agent_v1__spawn_agent',
        );
        const profileRoutingGroups = profileCodexHooks.hooks.PreToolUse.filter(
            group => group.matcher === 'multi_agent_v1__spawn_agent',
        );
        assert.equal(mainRoutingGroups.length, 0);
        assert.equal(profileRoutingGroups.length, 1);
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

test('a blocked shared rule destination fails the install and keeps the existing file', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-pstack-rollback-'));
    try {
        const sharedRulesPath = join(homeDirectory, '.agents', 'rules');
        mkdirSync(dirname(sharedRulesPath), { recursive: true });
        writeFileSync(sharedRulesPath, 'keep-existing-file');
        assert.throws(() => runInstaller(homeDirectory, ['--only', 'core']));
        assert.equal(readFileSync(sharedRulesPath, 'utf8'), 'keep-existing-file');
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});


test('a full install writes only native Cursor hooks: AGENTS.md on sessionStart and the open tasks gate on stop; uninstall removes exactly those', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-cursor-guidance-'));
    try {
        const cursorHooksPath = join(homeDirectory, DEFAULT_CURSOR_DIRECTORY_NAME, 'hooks.json');
        mkdirSync(dirname(cursorHooksPath), { recursive: true });
        const userStopEntry = { command: './user-stop.sh' };
        writeFileSync(cursorHooksPath, JSON.stringify({
            hooks: {
                SessionStart: [{
                    matcher: 'startup|resume|clear|compact',
                    hooks: [{ type: 'command', command: "python3 '/old/hooks/session/cursor_agents_guidance.py' AGENTS.md" }],
                }, {
                    matcher: 'startup|resume|clear|compact',
                    hooks: [{ type: 'command', command: "'/old/.cursor/plugins/deepstack/hooks/session-start.sh' cursor" }],
                }],
                UserPromptSubmit: [{
                    matcher: '',
                    hooks: [{ type: 'command', command: "python3 '/old/hooks/session/deepen_first_prompt.py'", timeout: 10 }],
                }],
                stop: [userStopEntry],
            },
        }));
        runInstaller(homeDirectory, []);
        const cursorHooks = JSON.parse(readFileSync(cursorHooksPath, 'utf8'));
        assert.equal(cursorHooks.version, 1);
        for (const [eventName, allEntries] of Object.entries(cursorHooks.hooks)) {
            assert.match(eventName, /^[a-z]/, `${eventName} is a Cursor event name`);
            for (const eachEntry of allEntries) assert.equal(typeof eachEntry.command, 'string', 'every entry is a flat native entry');
        }
        const guidanceCommands = cursorHooks.hooks.sessionStart
            .map(entry => entry.command)
            .filter(command => command.includes('cursor_agents_guidance.py'));
        assert.equal(guidanceCommands.length, 1);
        const guidancePath = join(homeDirectory, '.agents', 'AGENTS.md');
        assert.ok(guidanceCommands[0].replace(/\\/g, '/').includes(guidancePath.replace(/\\/g, '/')));
        assert.match(readFileSync(guidancePath, 'utf8'), /\*\*Asks\*\*/);
        const sessionOutput = execSync(guidanceCommands[0], { input: '{}', encoding: 'utf8' });
        assert.equal(JSON.parse(sessionOutput).additional_context, readFileSync(guidancePath, 'utf8'));
        const gateCommands = cursorHooks.hooks.stop.map(entry => entry.command).filter(command => command.includes('open_tasks_stop_gate.py'));
        assert.equal(gateCommands.length, 1);
        assert.deepEqual(cursorHooks.hooks.stop.filter(entry => entry.command === userStopEntry.command), [userStopEntry]);
        assert.equal(execSync(gateCommands[0], { input: '{"conversation_id": "c-1", "status": "completed"}', encoding: 'utf8' }), '');
        assert.equal(cursorHooks.hooks.beforeSubmitPrompt, undefined);

        runInstaller(homeDirectory, ['--uninstall']);
        const remainingHooks = JSON.parse(readFileSync(cursorHooksPath, 'utf8'));
        assert.equal(JSON.stringify(remainingHooks).includes('cursor_agents_guidance.py'), false);
        assert.equal(JSON.stringify(remainingHooks).includes('open_tasks_stop_gate.py'), false);
        assert.equal(JSON.stringify(remainingHooks).includes('deepen_first_prompt.py'), false);
        assert.equal(JSON.stringify(remainingHooks).includes('plugins/deepstack/hooks/session-start'), false);
        assert.deepEqual(remainingHooks.hooks.stop, [userStopEntry]);
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});
