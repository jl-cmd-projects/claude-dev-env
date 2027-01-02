import { test } from 'node:test';
import { strict as assert } from 'node:assert';
import { execFileSync, spawnSync } from 'node:child_process';
import {
    mkdtempSync,
    rmSync,
    mkdirSync,
    writeFileSync,
    symlinkSync,
    readFileSync,
    readlinkSync,
    readdirSync,
    existsSync,
    copyFileSync,
    lstatSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { FAULT_PHASES, INSTALL_FAULT_ENV } from './install-transaction.mjs';

import {
    collectPackageSourceConflicts,
    CONTENT_DIRECTORIES,
    CORE_INCLUDE_DIRECTORIES,
    CORE_SKILLS,
    INSTALL_GROUPS,
    FOLDED_HOOK_RELATIVE_PATHS,
    POST_FOLDED_HOOK_RELATIVE_PATHS,
    RETIRED_HOOK_REGISTRATION_RELATIVE_PATHS,
    pythonCandidatesForPlatform,
    isWindowsStorePythonStub,
    interpreterCommandFromPath,
    commandArgumentFromPath,
    invokedAsEntryPoint,
    managedHookScriptRelativePaths,
    managedHookScriptRelativePathsFromSourceRoots,
    commandReferencesManagedHook,
    mergeHooksIntoSettings,
    pruneManagedHooksFromSettings,
    pruneStaleInstalledFiles,
    comparisonKeyForPath,
    collectFiles,
    copyTree,
    caseOnlyRenameSourceName,
    retiredManagedHookRelativePaths,
    pruneRetiredHookEntriesFromSettings,
    settingsHookCommandsAtPath,
    retiredHookPathsNamedByCommands,
    writeRetiredHookStandIns,
    ownedHookRootComparisonKeys,
    commandNamesOwnedHookScript,
    hookCommandComparisonSpelling,
    detectPython,
    pythonVersionMeetsFloor,
    pythonFileAndPrefixArguments,
    retainNewestRunBackupOnly,
    unshippedEverRegisteredHookRelativePaths,
} from './install.mjs';
import { EVER_SHIPPED_SKILL_NAMES } from './ever-shipped-skills.mjs';
import {
    DEEPEN_GUIDANCE_BLOCK_END,
    DEEPEN_GUIDANCE_BLOCK_START,
    PACKAGE_GUIDANCE_BLOCK_END,
    PACKAGE_GUIDANCE_BLOCK_START,
    QUESTION_PRESENTATION_BLOCK_START,
    SKILL_LOAD_BLOCK_END,
    SKILL_LOAD_BLOCK_START,
} from './codex-skill-load-block.mjs';


test('installer reports the authoritative Git hook names', () => {
    const installerSource = readFileSync(new URL('./install.mjs', import.meta.url), 'utf8');
    assert.match(installerSource, /KNOWN_GIT_HOOK_NAMES\.join\(', '\)/);
    assert.doesNotMatch(installerSource, /pre-commit, pre-push, post-commit/);
});


function createTemporaryGitRepository() {
    const repositoryRoot = mkdtempSync(join(tmpdir(), 'cdev-installer-validation-'));
    const gitOptions = { cwd: repositoryRoot, stdio: 'ignore' };
    execFileSync('git', ['init', '--initial-branch=main'], gitOptions);
    execFileSync('git', ['config', 'user.email', 'test@example.com'], gitOptions);
    execFileSync('git', ['config', 'user.name', 'Test'], gitOptions);
    execFileSync('git', ['config', 'commit.gpgsign', 'false'], gitOptions);
    execFileSync('git', ['config', 'core.autocrlf', 'false'], gitOptions);
    return repositoryRoot;
}


function commitAllChanges(repositoryRoot, commitMessage) {
    execFileSync('git', ['add', '.'], { cwd: repositoryRoot, stdio: 'ignore' });
    execFileSync('git', ['commit', '-m', commitMessage], {
        cwd: repositoryRoot,
        stdio: 'ignore',
    });
}


function tryMergeAllowingConflict(repositoryRoot, branchName) {
    try {
        execFileSync('git', ['merge', '--no-edit', branchName], {
            cwd: repositoryRoot,
            stdio: 'ignore',
        });
    } catch {
        return;
    }
}


test('collectPackageSourceConflicts returns empty list when working tree is clean', () => {
    const repositoryRoot = createTemporaryGitRepository();
    try {
        const packageDirectory = join(repositoryRoot, 'packages', 'thing');
        mkdirSync(packageDirectory, { recursive: true });
        writeFileSync(join(packageDirectory, 'README.md'), 'hello\n');
        commitAllChanges(repositoryRoot, 'init');

        const conflicts = collectPackageSourceConflicts(packageDirectory);
        assert.deepEqual(conflicts, []);
    } finally {
        rmSync(repositoryRoot, { recursive: true, force: true });
    }
});


test('collectPackageSourceConflicts surfaces both-modified paths under the package directory', () => {
    const repositoryRoot = createTemporaryGitRepository();
    try {
        const packageDirectory = join(repositoryRoot, 'packages', 'thing');
        mkdirSync(packageDirectory, { recursive: true });
        const conflictedFile = join(packageDirectory, 'shared.txt');
        writeFileSync(conflictedFile, 'base content\n');
        commitAllChanges(repositoryRoot, 'base');

        execFileSync('git', ['checkout', '-b', 'branch-a'], { cwd: repositoryRoot, stdio: 'ignore' });
        writeFileSync(conflictedFile, 'a side\n');
        commitAllChanges(repositoryRoot, 'a');

        execFileSync('git', ['checkout', '-b', 'branch-b', 'main'], { cwd: repositoryRoot, stdio: 'ignore' });
        writeFileSync(conflictedFile, 'b side\n');
        commitAllChanges(repositoryRoot, 'b');

        tryMergeAllowingConflict(repositoryRoot, 'branch-a');

        const conflicts = collectPackageSourceConflicts(packageDirectory);
        assert.equal(conflicts.length, 1);
        assert.equal(conflicts[0].statusCode, 'UU');
        assert.match(conflicts[0].path, /shared\.txt/);
    } finally {
        rmSync(repositoryRoot, { recursive: true, force: true });
    }
});


test('collectPackageSourceConflicts ignores conflicts outside the package directory', () => {
    const repositoryRoot = createTemporaryGitRepository();
    try {
        const packageDirectory = join(repositoryRoot, 'packages', 'thing');
        const otherDirectory = join(repositoryRoot, 'packages', 'other');
        mkdirSync(packageDirectory, { recursive: true });
        mkdirSync(otherDirectory, { recursive: true });
        writeFileSync(join(packageDirectory, 'inside.txt'), 'inside\n');
        const otherFile = join(otherDirectory, 'outside.txt');
        writeFileSync(otherFile, 'base outside\n');
        commitAllChanges(repositoryRoot, 'init');

        execFileSync('git', ['checkout', '-b', 'side'], { cwd: repositoryRoot, stdio: 'ignore' });
        writeFileSync(otherFile, 'side change\n');
        commitAllChanges(repositoryRoot, 'side');

        execFileSync('git', ['checkout', 'main'], { cwd: repositoryRoot, stdio: 'ignore' });
        writeFileSync(otherFile, 'main change\n');
        commitAllChanges(repositoryRoot, 'main');

        tryMergeAllowingConflict(repositoryRoot, 'side');

        const conflicts = collectPackageSourceConflicts(packageDirectory);
        assert.deepEqual(conflicts, []);
    } finally {
        rmSync(repositoryRoot, { recursive: true, force: true });
    }
});


test('collectPackageSourceConflicts returns empty when directory is not inside a git repo', () => {
    const standaloneDirectory = mkdtempSync(join(tmpdir(), 'cdev-installer-no-git-'));
    try {
        const conflicts = collectPackageSourceConflicts(standaloneDirectory);
        assert.deepEqual(conflicts, []);
    } finally {
        rmSync(standaloneDirectory, { recursive: true, force: true });
    }
});


test('CONTENT_DIRECTORIES includes _shared so installer copies _shared/pr-loop/ to ~/.claude/_shared/', () => {
    assert.ok(
        CONTENT_DIRECTORIES.includes('_shared'),
        '_shared must be in CONTENT_DIRECTORIES so the installer copies _shared/pr-loop/ alongside skills/',
    );
});


test('CONTENT_DIRECTORIES omits agents because that tree installs to the agents home', () => {
    assert.equal(
        CONTENT_DIRECTORIES.includes('agents'),
        false,
        'agents copies into ~/.agents/agents; ~/.claude/agents is the lookup pointer',
    );
});


test('core includeDirectories ships _shared and scripts for advisor protocol and CLI fallback', () => {
    assert.ok(
        CORE_INCLUDE_DIRECTORIES.includes('_shared'),
        '_shared must ship with --only core so advisor-protocol.md lands for team-advisor',
    );
    assert.ok(
        CORE_INCLUDE_DIRECTORIES.includes('scripts'),
        'scripts must ship with --only core so account_broker.py is available for advisor CLI fallback',
    );
});


test('team-advisor records fallback repair and consult evidence', () => {
    const skillPath = new URL('../.agents/skills/team-advisor/SKILL.md', import.meta.url);
    const skillSource = readFileSync(skillPath, 'utf8');
    assert.match(skillSource, /Mark `fallback_kind: broken` only when the selected bind or reply path fails/);
    assert.match(skillSource, /Record the selected tier, fallback reason, and reply path/);
    assert.match(skillSource, /changed evidence, validation, unresolved risks, and report-back status/);
    assert.match(skillSource, /reference gap.*bind status separate/);
    assert.match(skillSource, /selected_tier: Astra.*reply_path: native/);
    assert.match(skillSource, /model-tier-run\.json/);
    const advisorReferenceDocumentUrl = new URL('../docs/references/advisor-tool.md', import.meta.url);
    assert.match(readFileSync(advisorReferenceDocumentUrl, 'utf8'), /"schema_version": 1/);
});


test('CORE_SKILLS ships issue-tracker so the core group installs the skill the SessionStart injector needs', () => {
    assert.ok(
        CORE_SKILLS.includes('issue-tracker'),
        'issue-tracker must be in CORE_SKILLS so --only core ships it alongside the SessionStart hooks',
    );
    assert.ok(
        INSTALL_GROUPS.core.skills.includes('issue-tracker'),
        'the resolved core group must ship issue-tracker',
    );
    assert.equal(
        INSTALL_GROUPS.core.skills,
        CORE_SKILLS,
        'the core group skills array must read CORE_SKILLS so the two never drift',
    );
});


test('CORE_SKILLS ships ELI5 as the leaf presentation skill', () => {
    assert.ok(CORE_SKILLS.includes('eli5'), 'eli5 must be in CORE_SKILLS');
    assert.equal(INSTALL_GROUPS.core.skills.includes('eli5'), true);
});

test('CORE_SKILLS leaves out the retired deepen skill', () => {
    assert.equal(CORE_SKILLS.includes('deepen'), false);
    assert.equal(INSTALL_GROUPS.core.skills.includes('deepen'), false);
});

test('CORE_SKILLS ships efficient-review so a core install includes the skill', () => {
    assert.ok(CORE_SKILLS.includes('efficient-review'), 'efficient-review must be in CORE_SKILLS');
    assert.equal(INSTALL_GROUPS.core.skills.includes('efficient-review'), true);
});

test('CORE_SKILLS ships test-runner for explicit Django and Playwright readiness checks', () => {
    assert.ok(CORE_SKILLS.includes('test-runner'));
    assert.equal(INSTALL_GROUPS.core.skills.includes('test-runner'), true);
});


test('EVER_SHIPPED_SKILL_NAMES retains imagegen so reinstall prunes the retired skill', () => {
    assert.ok(
        EVER_SHIPPED_SKILL_NAMES.has('imagegen'),
        'imagegen must remain in the retirement registry after the package stops shipping it',
    );
});


test('EVER_SHIPPED_SKILL_NAMES retains recovering-codex-startup so reinstall prunes the retired skill', () => {
    assert.ok(
        EVER_SHIPPED_SKILL_NAMES.has('recovering-codex-startup'),
        'recovering-codex-startup must remain in the retirement registry after the package stops shipping it',
    );
});


test('EVER_SHIPPED_SKILL_NAMES retains repairing-hook-boundaries so reinstall prunes the retired skill', () => {
    assert.ok(
        EVER_SHIPPED_SKILL_NAMES.has('repairing-hook-boundaries'),
        'repairing-hook-boundaries must remain in the retirement registry after the package stops shipping it',
    );
});


test('CONTENT_DIRECTORIES includes audit-rubrics so installer copies the Category O rubric to ~/.claude/audit-rubrics/', () => {
    assert.ok(
        CONTENT_DIRECTORIES.includes('audit-rubrics'),
        'audit-rubrics must be in CONTENT_DIRECTORIES so the docstring rules can resolve $HOME/.claude/audit-rubrics/category_rubrics/category-o-docstring-vs-impl-drift.md',
    );
});


test('collectPackageSourceConflicts surfaces both-added and deleted-by-them entries', () => {
    const repositoryRoot = createTemporaryGitRepository();
    try {
        const packageDirectory = join(repositoryRoot, 'packages', 'thing');
        mkdirSync(packageDirectory, { recursive: true });
        writeFileSync(join(packageDirectory, 'shared.txt'), 'base\n');
        writeFileSync(join(packageDirectory, 'about_to_disappear.txt'), 'will be removed\n');
        commitAllChanges(repositoryRoot, 'base');

        execFileSync('git', ['checkout', '-b', 'theirs'], { cwd: repositoryRoot, stdio: 'ignore' });
        rmSync(join(packageDirectory, 'about_to_disappear.txt'));
        writeFileSync(join(packageDirectory, 'fresh.txt'), 'theirs version\n');
        commitAllChanges(repositoryRoot, 'theirs');

        execFileSync('git', ['checkout', '-b', 'ours', 'main'], { cwd: repositoryRoot, stdio: 'ignore' });
        writeFileSync(join(packageDirectory, 'about_to_disappear.txt'), 'ours edit\n');
        writeFileSync(join(packageDirectory, 'fresh.txt'), 'ours version\n');
        commitAllChanges(repositoryRoot, 'ours');

        tryMergeAllowingConflict(repositoryRoot, 'theirs');

        const conflicts = collectPackageSourceConflicts(packageDirectory);
        const allStatusCodes = new Set(conflicts.map(conflictEntry => conflictEntry.statusCode));
        assert.ok(allStatusCodes.has('UD'), `expected UD in ${[...allStatusCodes].join(',')}`);
        assert.ok(allStatusCodes.has('AA'), `expected AA in ${[...allStatusCodes].join(',')}`);
    } finally {
        rmSync(repositoryRoot, { recursive: true, force: true });
    }
});


test('pythonCandidatesForPlatform uses Windows Python launchers on win32', () => {
    const commands = pythonCandidatesForPlatform('win32').map(candidate => candidate.command);
    assert.deepEqual(commands, ['py -3', 'python']);
});


test('pythonCandidatesForPlatform keeps python3 first on non-Windows platforms', () => {
    const commands = pythonCandidatesForPlatform('linux').map(candidate => candidate.command);
    assert.equal(commands[0], 'python3');
});


test('pythonCandidatesForPlatform still offers python as a win32 fallback when py -3 is absent', () => {
    const commands = pythonCandidatesForPlatform('win32').map(candidate => candidate.command);
    assert.ok(commands.includes('python'));
});


test('pythonVersionMeetsFloor accepts 3.11 and newer and refuses older minors by number', () => {
    assert.equal(pythonVersionMeetsFloor('Python 3.11.0'), true);
    assert.equal(pythonVersionMeetsFloor('Python 3.13.5'), true);
    assert.equal(pythonVersionMeetsFloor('Python 3.10.14'), false);
    assert.equal(pythonVersionMeetsFloor('Python 3.8.10'), false);
    assert.equal(pythonVersionMeetsFloor('Python 3.9.18'), false);
    assert.equal(pythonVersionMeetsFloor('Python 2.7.18'), false);
    assert.equal(pythonVersionMeetsFloor(''), false);
});


function probeRunnerFromVersions(versionByCommand) {
    const allProbedCommandLines = [];
    const runProbe = (commandLine) => {
        allProbedCommandLines.push(commandLine);
        const matchedCommand = Object.keys(versionByCommand).find(
            (eachCommand) => commandLine === `${eachCommand} --version`,
        );
        if (matchedCommand === undefined) throw new Error(`no stub for ${commandLine}`);
        return versionByCommand[matchedCommand];
    };
    return { runProbe, allProbedCommandLines };
}


test('detectPython skips a candidate below the floor and takes the next one at the floor', () => {
    const { runProbe, allProbedCommandLines } = probeRunnerFromVersions({
        python3: 'Python 3.8.10',
        python: 'Python 3.11.9',
    });
    assert.equal(detectPython(runProbe, 'linux'), 'python');
    assert.deepEqual(allProbedCommandLines, ['python3 --version', 'python --version']);
});


test('detectPython takes the first candidate when it is at the floor', () => {
    const { runProbe } = probeRunnerFromVersions({ python3: 'Python 3.11.0' });
    assert.equal(detectPython(runProbe, 'linux'), 'python3');
});


test('detectPython finds no interpreter when every candidate is below the floor', () => {
    const { runProbe } = probeRunnerFromVersions({
        python3: 'Python 3.8.10',
        python: 'Python 3.10.12',
        'py -3': 'Python 3.9.2',
    });
    assert.equal(detectPython(runProbe, 'linux'), null);
});


test('detectPython on win32 never resolves the path of a candidate below the floor', () => {
    const { runProbe, allProbedCommandLines } = probeRunnerFromVersions({
        'py -3': 'Python 3.8.10',
    });
    assert.equal(detectPython(runProbe, 'win32'), null);
    assert.deepEqual(allProbedCommandLines, ['py -3 --version', 'python --version']);
});


test('isWindowsStorePythonStub flags the Microsoft Store WindowsApps alias paths', () => {
    assert.equal(
        isWindowsStorePythonStub('C:\\Program Files\\WindowsApps\\PythonSoftwareFoundation.Python.3.13_3.13.3824.0_x64__qbz5n2kfra8p0\\python3.13.exe'),
        true,
    );
    assert.equal(
        isWindowsStorePythonStub('C:/Users/example/AppData/Local/Microsoft/WindowsApps/python.exe'),
        true,
    );
});


test('isWindowsStorePythonStub does not flag a real interpreter install path', () => {
    assert.equal(isWindowsStorePythonStub('C:\\Python313\\python.exe'), false);
    assert.equal(isWindowsStorePythonStub('/usr/bin/python3'), false);
});


test('interpreterCommandFromPath forward-slashes a Windows interpreter path and leaves a space-free path unquoted', () => {
    assert.equal(interpreterCommandFromPath('C:\\Python313\\python.exe'), 'C:/Python313/python.exe');
});


test('interpreterCommandFromPath quotes an interpreter path that contains a space', () => {
    assert.equal(
        interpreterCommandFromPath('C:\\Program Files\\Python313\\python.exe'),
        '"C:/Program Files/Python313/python.exe"',
    );
});


test('mergeHooksIntoSettings expands residual $HOME in preserved user hooks', () => {
    const hooksConfig = {
        hooks: {
            SessionStart: [
                {
                    matcher: '',
                    hooks: [
                        {
                            type: 'command',
                            command: 'python3 ${CLAUDE_PLUGIN_ROOT}/hooks/session/session_env_cleanup.py',
                        },
                    ],
                },
            ],
        },
    };
    const settings = {
        hooks: {
            SessionStart: [
                {
                    matcher: '',
                    hooks: [
                        {
                            type: 'command',
                            command: 'python $HOME/.claude/hooks/session/fix_worktree_hookspath.py',
                        },
                    ],
                },
            ],
        },
    };
    mergeHooksIntoSettings(
        settings, hooksConfig, 'C:/Users/x/.claude', 'C:/Python313/python.exe', null, 'C:/Users/x',
    );
    const allCommands = settings.hooks.SessionStart[0].hooks.map(eachHook => eachHook.command);
    assert.ok(
        allCommands.includes(
            'python C:/Users/x/.claude/hooks/session/fix_worktree_hookspath.py',
        ),
    );
    assert.ok(
        allCommands.includes(
            'C:/Python313/python.exe C:/Users/x/.claude/hooks/session/session_env_cleanup.py',
        ),
    );
    for (const eachCommand of allCommands) {
        assert.equal(eachCommand.includes('$HOME'), false);
        assert.equal(eachCommand.includes('${HOME}'), false);
    }
});


test('mergeHooksIntoSettings inserts dollar characters in plugin root and interpreter literally', () => {
    const pluginRootWithReplaceMetacharacters = 'C:/Users/$&evil$1/.claude';
    const pythonWithReplaceMetacharacters = 'C:/Users/$&evil$1/Python/python.exe';
    const hooksConfig = {
        hooks: {
            SessionStart: [
                {
                    matcher: '',
                    hooks: [
                        {
                            type: 'command',
                            command: 'python3 ${CLAUDE_PLUGIN_ROOT}/hooks/session/session_env_cleanup.py',
                        },
                    ],
                },
            ],
        },
    };
    const settings = {};
    mergeHooksIntoSettings(
        settings,
        hooksConfig,
        pluginRootWithReplaceMetacharacters,
        pythonWithReplaceMetacharacters,
    );
    const rewrittenCommand = settings.hooks.SessionStart[0].hooks[0].command;
    assert.equal(
        rewrittenCommand,
        process.platform === 'win32'
            ? 'C:/Users/$&evil$1/Python/python.exe "C:/Users/$&evil$1/.claude/hooks/session/session_env_cleanup.py"'
            : "C:/Users/$&evil$1/Python/python.exe 'C:/Users/$&evil$1/.claude/hooks/session/session_env_cleanup.py'",
    );
    assert.equal(rewrittenCommand.includes('${CLAUDE_PLUGIN_ROOT}'), false);
});


test('mergeHooksIntoSettings substitutes a quoted absolute interpreter path for the python3 prefix', () => {
    const hooksConfig = {
        hooks: {
            PostToolUse: [
                {
                    matcher: 'Edit',
                    hooks: [{ type: 'command', command: 'python3 ${CLAUDE_PLUGIN_ROOT}/hooks/workflow/auto_formatter.py' }],
                },
            ],
        },
    };
    const settings = {};
    mergeHooksIntoSettings(settings, hooksConfig, 'C:/Users/x/.claude', '"C:/Program Files/Python313/python.exe"');
    assert.equal(
        settings.hooks.PostToolUse[0].hooks[0].command,
        '"C:/Program Files/Python313/python.exe" C:/Users/x/.claude/hooks/workflow/auto_formatter.py',
    );
});

test('a native hook registration returns to the Python command when the binary is unavailable on update', () => {
    const pluginRoot = '/install/.claude';
    const options = [pluginRoot, 'python3', null, '/home/test'];
    const shippedHook = { type: 'command', command: 'python3 ${CLAUDE_PLUGIN_ROOT}/hooks/blocking/image_read_size_gate.py' };
    const userHook = { type: 'command', command: 'notify-user' };
    const config = { hooks: { PreToolUse: [{ matcher: 'Read', hooks: [shippedHook] }] } };
    const settings = { hooks: { PreToolUse: [{ matcher: 'Read', hooks: [userHook] }] } };
    mergeHooksIntoSettings(settings, config, ...options, {
        path: `${pluginRoot}/hooks/cde-hooks`, digest: 'a'.repeat(64), launcher: 'exit 1', nodeExecutable: process.execPath,
    });
    assert.equal(settings.hooks.PreToolUse[0].hooks[1].command.includes('managed-hook read-image'), process.platform !== 'win32');
    mergeHooksIntoSettings(settings, config, ...options);
    assert.deepEqual(settings.hooks.PreToolUse[0].hooks, [
        userHook,
        { ...shippedHook, command: 'python3 /install/.claude/hooks/blocking/image_read_size_gate.py' },
    ]);
});


test('mergeHooksIntoSettings quotes standalone plugin-root hook paths and preserves existing quotes', () => {
    const hooksConfig = {
        hooks: {
            PreToolUse: [{
                matcher: 'Write|Edit|MultiEdit',
                hooks: [
                    { type: 'command', command: 'python3 ${CLAUDE_PLUGIN_ROOT}/hooks/blocking/pre_tool_use_dispatcher.py' },
                    { type: 'command', command: 'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/blocking/pre_tool_use_dispatcher.py"' },
                    { type: 'command', command: 'python3 -c "import sys; sys.path.insert(0, r\'${CLAUDE_PLUGIN_ROOT}/hooks\')"' },
                    { type: 'command', command: 'python3 -c "import sys; sys.path.insert(0, r\"${CLAUDE_PLUGIN_ROOT}/hooks\")"' },
                    { type: 'command', command: "python3 -c \"print('${CLAUDE_PLUGIN_ROOT}/hooks/foo.py')\"" },
                ],
            }],
        },
    };
    const settings = {};

    mergeHooksIntoSettings(settings, hooksConfig, 'C:/Program Files/Claude/.claude', 'python3');

    assert.deepEqual(
        settings.hooks.PreToolUse[0].hooks.map(eachHook => eachHook.command),
        [
            process.platform === 'win32'
                ? 'python3 "C:/Program Files/Claude/.claude/hooks/blocking/pre_tool_use_dispatcher.py"'
                : "python3 'C:/Program Files/Claude/.claude/hooks/blocking/pre_tool_use_dispatcher.py'",
            process.platform === 'win32'
                ? 'python3 "C:/Program Files/Claude/.claude/hooks/blocking/pre_tool_use_dispatcher.py"'
                : "python3 'C:/Program Files/Claude/.claude/hooks/blocking/pre_tool_use_dispatcher.py'",
            "python3 -c \"import sys; sys.path.insert(0, (__import__('base64').b64decode('QzovUHJvZ3JhbSBGaWxlcy9DbGF1ZGUvLmNsYXVkZS9ob29rcw==').decode(), '__claude_dev_env_managed_hooks__')[0])\"",
            "python3 -c \"import sys; sys.path.insert(0, (__import__('base64').b64decode('QzovUHJvZ3JhbSBGaWxlcy9DbGF1ZGUvLmNsYXVkZS9ob29rcw==').decode(), '__claude_dev_env_managed_hooks__')[0])\"",
            "python3 -c \"print('C:/Program Files/Claude/.claude/hooks/foo.py')\"",
        ],
    );
});


test('mergeHooksIntoSettings embeds a decodable inline plugin-root path', () => {
    const hooksConfig = {
        hooks: {
            SessionStart: [{
                matcher: '',
                hooks: [{
                    type: 'command',
                    command: 'python3 -c "import sys; sys.path.insert(0, r\'${CLAUDE_PLUGIN_ROOT}/hooks\'); print(sys.path[0])"',
                }],
            }],
        },
    };
    const settings = {};
    const pluginRootDirectory = 'C:/Program Files/Claude/.claude';

    mergeHooksIntoSettings(settings, hooksConfig, pluginRootDirectory, 'python3');

    const rewrittenCommand = settings.hooks.SessionStart[0].hooks[0].command;
    const pythonCommand = process.platform === 'win32' ? 'python' : 'python3';
    const inlineRun = spawnSync(rewrittenCommand.replace(/^python3\b/, pythonCommand), {
        encoding: 'utf8',
        shell: process.platform === 'win32' ? true : '/bin/sh',
        timeout: 30000,
    });
    assert.equal(inlineRun.status, 0, inlineRun.stderr);
    assert.equal(inlineRun.stdout.trim(), `${pluginRootDirectory}/hooks`);
    assert.equal(rewrittenCommand.includes("r'${CLAUDE_PLUGIN_ROOT}/hooks'"), false);
});


test('commandArgumentFromPath returns raw shell-safe paths', () => {
    assert.equal(
        commandArgumentFromPath('/opt/claude/hooks/pre_tool_use_dispatcher.py', 'linux'),
        '/opt/claude/hooks/pre_tool_use_dispatcher.py',
    );
    assert.equal(
        commandArgumentFromPath('C:\\Python313\\python.exe', 'win32'),
        'C:/Python313/python.exe',
    );
});


test('commandArgumentFromPath quotes POSIX shell metacharacters', () => {
    assert.equal(
        commandArgumentFromPath("/opt/Claude's $hooks `pre_tool_use_dispatcher`.py", 'linux'),
        "'/opt/Claude'\\''s $hooks `pre_tool_use_dispatcher`.py'",
    );
});


test('commandArgumentFromPath quotes Windows percent and shell metacharacters', () => {
    assert.equal(
        commandArgumentFromPath('C:\\Program Files\\%PATH% & (x) ! ^.py', 'win32'),
        '"C:/Program Files/"^%"PATH"^%" & (x) ! ^.py"',
    );
    assert.equal(
        commandArgumentFromPath('C:\\safe\\%PATH%.py', 'win32'),
        '"C:/safe/"^%"PATH"^%".py"',
    );
});


test('commandArgumentFromPath launches a script from a metacharacter path', () => {
    const temporaryDirectory = mkdtempSync(join(tmpdir(), 'cdev command & (path)!-'));
    const isWindows = process.platform === 'win32';
    const scriptPath = join(
        temporaryDirectory,
        isWindows ? 'launcher script %PATH% & (x) !.py' : "launcher script & (x) '$'.py",
    );
    try {
        writeFileSync(scriptPath, 'print("launched")\n');
        const pythonCommand = isWindows ? 'python' : 'python3';
        const shellCommand = `${pythonCommand} ${commandArgumentFromPath(scriptPath, process.platform)}`;
        const launcherRun = spawnSync(shellCommand, {
            encoding: 'utf8',
            shell: isWindows ? true : '/bin/sh',
            timeout: 30000,
        });
        assert.equal(launcherRun.error, undefined);
        assert.equal(launcherRun.signal, null);
        assert.equal(launcherRun.status, 0, launcherRun.stderr);
        assert.equal(launcherRun.stdout.trim(), 'launched');
    } finally {
        rmSync(temporaryDirectory, { recursive: true, force: true });
    }
});


test('commandArgumentFromPath launches a no-space percent path', () => {
    const temporaryDirectory = mkdtempSync(join(tmpdir(), 'cdev-command-launch-'));
    const isWindows = process.platform === 'win32';
    const scriptName = isWindows ? 'launcher%PATH%.py' : 'launcher.py';
    const scriptPath = join(temporaryDirectory, scriptName);
    try {
        writeFileSync(scriptPath, 'print("launched")\n');
        const pythonCommand = isWindows ? 'python' : 'python3';
        const shellCommand = `${pythonCommand} ${commandArgumentFromPath(scriptPath, process.platform)}`;
        const launcherRun = spawnSync(shellCommand, {
            encoding: 'utf8',
            shell: isWindows ? true : '/bin/sh',
            timeout: 30000,
        });
        assert.equal(launcherRun.error, undefined);
        assert.equal(launcherRun.signal, null);
        assert.equal(launcherRun.status, 0, launcherRun.stderr);
        assert.equal(launcherRun.stdout.trim(), 'launched');
    } finally {
        rmSync(temporaryDirectory, { recursive: true, force: true });
    }
});


test('mergeHooksIntoSettings matches full standalone arguments at boundaries', () => {
    const hooksConfig = {
        hooks: {
            PreToolUse: [{
                matcher: 'Write',
                hooks: [
                    { type: 'command', command: 'python3 prefix${CLAUDE_PLUGIN_ROOT}/hooks/a.py' },
                    { type: 'command', command: 'python3 ${CLAUDE_PLUGIN_ROOT}/hooks/a.py.bak' },
                    { type: 'command', command: 'python3 ${CLAUDE_PLUGIN_ROOT}/hooks/a.py' },
                    { type: 'command', command: 'python3 ${CLAUDE_PLUGIN_ROOT}/hooks/a.py; next' },
                    { type: 'command', command: 'python3 ${CLAUDE_PLUGIN_ROOT}/hooks/a.py& next' },
                    { type: 'command', command: 'python3 ${CLAUDE_PLUGIN_ROOT}/hooks/a.py| next' },
                ],
            }],
        },
    };
    const settings = {};

    mergeHooksIntoSettings(settings, hooksConfig, 'C:/Program Files/Claude/.claude', 'python3');

    const expectedQuotedHookPath = process.platform === 'win32'
        ? '"C:/Program Files/Claude/.claude/hooks/a.py"'
        : "'C:/Program Files/Claude/.claude/hooks/a.py'";
    assert.deepEqual(
        settings.hooks.PreToolUse[0].hooks.map(eachHook => eachHook.command),
        [
            'python3 prefixC:/Program Files/Claude/.claude/hooks/a.py',
            'python3 C:/Program Files/Claude/.claude/hooks/a.py.bak',
            `python3 ${expectedQuotedHookPath}`,
            `python3 ${expectedQuotedHookPath}; next`,
            `python3 ${expectedQuotedHookPath}& next`,
            `python3 ${expectedQuotedHookPath}| next`,
        ],
    );
});


test('mergeHooksIntoSettings substitutes an absolute interpreter path for the python prefix', () => {
    const hooksConfig = {
        hooks: {
            PreToolUse: [
                {
                    matcher: 'Agent',
                    hooks: [{ type: 'command', command: 'python ${CLAUDE_PLUGIN_ROOT}/hooks/blocking/luna_fast_mode_gate.py' }],
                },
            ],
        },
    };
    const settings = {};
    mergeHooksIntoSettings(settings, hooksConfig, 'C:/Users/x/.claude', 'C:/Python313/python.exe');
    assert.equal(
        settings.hooks.PreToolUse[0].hooks[0].command,
        'C:/Python313/python.exe C:/Users/x/.claude/hooks/blocking/luna_fast_mode_gate.py',
    );
});


test('mergeHooksIntoSettings prunes a prior py -3 managed hook when reinstalling with an absolute interpreter path', () => {
    const hooksConfig = {
        hooks: {
            PostToolUse: [
                {
                    matcher: 'Edit',
                    hooks: [{ type: 'command', command: 'python3 ${CLAUDE_PLUGIN_ROOT}/hooks/workflow/auto_formatter.py' }],
                },
            ],
        },
    };
    const settings = {
        hooks: {
            PostToolUse: [
                {
                    matcher: 'Edit',
                    hooks: [{ type: 'command', command: 'py -3 C:/Users/x/.claude/hooks/workflow/auto_formatter.py' }],
                },
            ],
        },
    };
    mergeHooksIntoSettings(settings, hooksConfig, 'C:/Users/x/.claude', 'C:/Python313/python.exe');
    assert.deepEqual(
        settings.hooks.PostToolUse[0].hooks.map(hook => hook.command),
        ['C:/Python313/python.exe C:/Users/x/.claude/hooks/workflow/auto_formatter.py'],
    );
});


test('invokedAsEntryPoint is true when the module url matches the invoked script path', () => {
    const scriptPath = process.platform === 'win32' ? 'C:\\pkg\\bin\\install.mjs' : '/pkg/bin/install.mjs';
    assert.equal(invokedAsEntryPoint(pathToFileURL(scriptPath).href, scriptPath), true);
});


test('invokedAsEntryPoint is false when the module is imported by another script', () => {
    const modulePath = process.platform === 'win32' ? 'C:\\pkg\\bin\\install.mjs' : '/pkg/bin/install.mjs';
    const entryScriptPath = process.platform === 'win32' ? 'C:\\pkg\\bin\\install.test.mjs' : '/pkg/bin/install.test.mjs';
    assert.equal(invokedAsEntryPoint(pathToFileURL(modulePath).href, entryScriptPath), false);
});


test('invokedAsEntryPoint is false when there is no invoked script path', () => {
    assert.equal(invokedAsEntryPoint('file:///pkg/bin/install.mjs', undefined), false);
});


test('invokedAsEntryPoint is true when the module is reached through a bin symlink', () => {
    const linkRoot = mkdtempSync(join(tmpdir(), 'cdev-bin-symlink-'));
    try {
        const realModulePath = join(linkRoot, 'install.mjs');
        const symlinkLauncherPath = join(linkRoot, 'claude-dev-env');
        writeFileSync(realModulePath, 'export const sentinel = true;\n');
        symlinkSync(realModulePath, symlinkLauncherPath);
        const realModuleUrl = pathToFileURL(realModulePath).href;
        assert.equal(invokedAsEntryPoint(realModuleUrl, symlinkLauncherPath), true);
    } finally {
        rmSync(linkRoot, { recursive: true, force: true });
    }
});


test('invokedAsEntryPoint is false when a sibling script imports the real module', () => {
    const importerRoot = mkdtempSync(join(tmpdir(), 'cdev-bin-importer-'));
    try {
        const realModulePath = join(importerRoot, 'install.mjs');
        const importerScriptPath = join(importerRoot, 'install.test.mjs');
        writeFileSync(realModulePath, 'export const sentinel = true;\n');
        writeFileSync(importerScriptPath, 'import "./install.mjs";\n');
        const realModuleUrl = pathToFileURL(realModulePath).href;
        assert.equal(invokedAsEntryPoint(realModuleUrl, importerScriptPath), false);
    } finally {
        rmSync(importerRoot, { recursive: true, force: true });
    }
});


const SAMPLE_HOOKS_CONFIG = {
    hooks: {
        Stop: [
            {
                matcher: '',
                hooks: [
                    { command: 'python3 ${CLAUDE_PLUGIN_ROOT}/hooks/notification/attention_needed_notify.py', timeout: 15 },
                    { command: 'python3 ${CLAUDE_PLUGIN_ROOT}/hooks/blocking/hedging_language_blocker.py', timeout: 10 },
                ],
            },
        ],
        PreToolUse: [
            {
                matcher: 'Write',
                hooks: [
                    { command: 'python3 -c "import sys; sys.path.insert(0, r\'${CLAUDE_PLUGIN_ROOT}/hooks\'); print(1)"', timeout: 5 },
                ],
            },
        ],
    },
};


test('managedHookScriptRelativePaths collects every installed hook script path and ignores inline -c commands', () => {
    const relativePaths = managedHookScriptRelativePaths(SAMPLE_HOOKS_CONFIG);
    assert.ok(relativePaths.has('notification/attention_needed_notify.py'));
    assert.ok(relativePaths.has('blocking/hedging_language_blocker.py'));
    for (const foldedPath of FOLDED_HOOK_RELATIVE_PATHS) {
        assert.ok(relativePaths.has(foldedPath), `folded hook ${foldedPath} must always be in the managed set`);
    }
});


test('commandReferencesManagedHook matches managed scripts written with $HOME, ~, ${HOME}, and absolute path styles', () => {
    const managedPaths = new Set(['notification/attention_needed_notify.py']);
    assert.ok(commandReferencesManagedHook('python $HOME/.claude/hooks/notification/attention_needed_notify.py', managedPaths));
    assert.ok(commandReferencesManagedHook('python ~/.claude/hooks/notification/attention_needed_notify.py', managedPaths));
    assert.ok(commandReferencesManagedHook('python ${HOME}/.claude/hooks/notification/attention_needed_notify.py', managedPaths));
    assert.ok(commandReferencesManagedHook('py -3 C:/Users/example/.claude/hooks/notification/attention_needed_notify.py', managedPaths));
    assert.ok(commandReferencesManagedHook('python /Users/example/.claude/hooks/notification/attention_needed_notify.py', managedPaths));
});


test('commandReferencesManagedHook matches Windows backslash paths', () => {
    const managedPaths = new Set(['blocking/hedging_language_blocker.py']);
    assert.ok(commandReferencesManagedHook('py -3 C:\\Users\\example\\.claude\\hooks\\blocking\\hedging_language_blocker.py', managedPaths));
});


test('commandReferencesManagedHook leaves user hooks outside the managed set untouched', () => {
    const managedPaths = new Set(['notification/attention_needed_notify.py']);
    assert.equal(commandReferencesManagedHook('python /home/me/custom-tools/my_own_hook.py', managedPaths), false);
    assert.equal(commandReferencesManagedHook('py -3 ~/.claude/hooks/blocking/some_unmanaged_user_hook.py', managedPaths), false);
});


test('commandReferencesManagedHook leaves a user hook whose path is a managed tail plus a suffix untouched', () => {
    const managedPaths = new Set(['blocking/code_rules_enforcer.py']);
    assert.equal(commandReferencesManagedHook('python ~/.claude/hooks/blocking/code_rules_enforcer.py.bak', managedPaths), false);
    assert.equal(commandReferencesManagedHook('python ~/.claude/hooks/blocking/code_rules_enforcer.py2', managedPaths), false);
});


test('commandReferencesManagedHook leaves a command whose managed tail is mid-path untouched', () => {
    const managedPaths = new Set(['blocking/a.py']);
    assert.equal(commandReferencesManagedHook('python /x/.claude/hooks/blocking/a.py/extra/thing.py', managedPaths), false);
});


test('commandReferencesManagedHook matches a managed script followed by a whitespace-separated argument', () => {
    const managedPaths = new Set(['blocking/code_rules_enforcer.py']);
    assert.ok(commandReferencesManagedHook('python ~/.claude/hooks/blocking/code_rules_enforcer.py PreToolUse', managedPaths));
});


test('commandReferencesManagedHook matches a shipped script name under a hooks root this installer never writes', () => {
    const managedPaths = new Set(['blocking/code_rules_enforcer.py']);

    assert.ok(
        commandReferencesManagedHook(
            'python3 "/other-tool/.claude/hooks/blocking/code_rules_enforcer.py"',
            managedPaths,
        ),
        'the merge matcher reads the /.claude/hooks/ tail alone, so another tool\'s copy of a shipped script name is inside the managed set',
    );
});


test('commandReferencesManagedHook matches the rewritten inline validators-runner hook that carries no script tail', () => {
    const managedPaths = new Set(['blocking/code_rules_enforcer.py']);
    const rewrittenInlineCommand =
        "py -3 -c \"import sys; sys.path.insert(0, r'C:/Users/example/.claude/hooks'); from validators.run_all_validators import main; sys.exit(main())\"";
    assert.ok(commandReferencesManagedHook(rewrittenInlineCommand, managedPaths));
    const base64InlineCommand =
        "py -3 -c \"import sys; sys.path.insert(0, (__import__('base64').b64decode('QzovVXNlcnMvZXhhbXBsZS8uY2xhdWRlL2hvb2tz').decode(), '__claude_dev_env_managed_hooks__')[0]); from validators.run_all_validators import main; sys.exit(main())\"";
    assert.ok(commandReferencesManagedHook(base64InlineCommand, managedPaths));
    const unmarkedBase64InlineCommand =
        "py -3 -c \"import sys; sys.path.insert(0, __import__('base64').b64decode('QzovVXNlcnMvZXhhbXBsZS8uY2xhdWRlL2hvb2tz').decode()); from validators.run_all_validators import main; sys.exit(main())\"";
    assert.equal(commandReferencesManagedHook(unmarkedBase64InlineCommand, managedPaths), false);
});


test('commandReferencesManagedHook leaves an unmanaged inline -c command that imports a different module untouched', () => {
    const managedPaths = new Set(['blocking/code_rules_enforcer.py']);
    const userInlineCommand =
        "python -c \"import sys; sys.path.insert(0, r'/home/me/tools'); from my_tools.runner import main; sys.exit(main())\"";
    assert.equal(commandReferencesManagedHook(userInlineCommand, managedPaths), false);
    const similarlyNamedUserInlineCommand =
        "python -c \"import sys; sys.path.insert(0, r'/home/me/tools'); from mypkg.run_all_validators import main; sys.exit(main())\"";
    assert.equal(commandReferencesManagedHook(similarlyNamedUserInlineCommand, managedPaths), false);
    const userPathWithManagedImport =
        "python -c \"import sys; sys.path.insert(0, r'/home/me/tools'); from validators.run_all_validators import main; sys.exit(main())\"";
    assert.equal(commandReferencesManagedHook(userPathWithManagedImport, managedPaths), false);
});



function isPreToolUseDispatcherCommand(command) {
    // Basename-anchored match: bash_pre_tool_use_dispatcher.py must not count.
    return /(?:^|[/\\])pre_tool_use_dispatcher\.py(?![A-Za-z0-9_])/.test(command);
}

function matcherCoversWriteAndEdit(matcher) {
    const allToolNames = String(matcher || '').split('|');
    return allToolNames.includes('Write') && allToolNames.includes('Edit');
}

function countManagedRunAllValidatorsHooks(settings) {
    // The runner is registered inline on the write path. Which mutation tools
    // that path lists is the gate's business, so this counts any matcher
    // carrying Write and Edit rather than one exact tool list.
    const writeEditGroups = (settings.hooks.PreToolUse || []).filter(group =>
        matcherCoversWriteAndEdit(group.matcher)
    );
    let runAllValidatorsCount = 0;
    for (const group of writeEditGroups) {
        for (const hook of group.hooks) {
            if ((hook.command ?? '').includes('run_all_validators')) {
                runAllValidatorsCount++;
            }
        }
    }
    return runAllValidatorsCount;
}


test('mergeHooksIntoSettings is idempotent for the inline -c validators hook across two installs', () => {
    const hooksConfig = {
        hooks: {
            'PreToolUse': [
                {
                    matcher: 'Write|Edit',
                    hooks: [
                        { command: 'python3 ${CLAUDE_PLUGIN_ROOT}/hooks/blocking/code_rules_enforcer.py', timeout: 30 },
                        {
                            command:
                                'python3 -c "import sys; sys.path.insert(0, r\'${CLAUDE_PLUGIN_ROOT}/hooks\'); from validators.run_all_validators import main; sys.exit(main())"',
                            timeout: 15,
                        },
                    ],
                },
            ],
        },
    };
    const settings = {};
    const pluginRootDir = 'C:/Users/example/.claude';

    mergeHooksIntoSettings(settings, hooksConfig, pluginRootDir, 'py -3');
    mergeHooksIntoSettings(settings, hooksConfig, pluginRootDir, 'py -3');

    assert.equal(countManagedRunAllValidatorsHooks(settings), 1);
    const writeEditGroup = settings.hooks.PreToolUse.find(group => group.matcher === 'Write|Edit');
    assert.equal(writeEditGroup.hooks.length, 2);
});


test('mergeHooksIntoSettings preserves user hooks in a managed matcher group across re-merges', () => {
    const hooksConfig = {
        hooks: {
            'PreToolUse': [
                {
                    matcher: 'Write|Edit',
                    hooks: [
                        {
                            command:
                                'python3 -c "import sys; sys.path.insert(0, r\'${CLAUDE_PLUGIN_ROOT}/hooks\'); from validators.run_all_validators import main; sys.exit(main())"',
                            timeout: 15,
                        },
                    ],
                },
            ],
        },
    };
    const userHookCommand = 'python /home/me/custom-tools/my_own_hook.py';
    const settings = {
        hooks: {
            PreToolUse: [
                { matcher: 'Write|Edit', hooks: [{ command: userHookCommand, timeout: 5 }] },
            ],
        },
    };

    mergeHooksIntoSettings(settings, hooksConfig, 'C:/Users/example/.claude', 'py -3');
    mergeHooksIntoSettings(settings, hooksConfig, 'C:/Users/example/.claude', 'py -3');

    const writeEditGroup = settings.hooks.PreToolUse.find(group => group.matcher === 'Write|Edit');
    const userHookSurvivors = writeEditGroup.hooks.filter(hook => hook.command === userHookCommand);
    assert.equal(userHookSurvivors.length, 1);
    assert.equal(countManagedRunAllValidatorsHooks(settings), 1);
});

test('pruneManagedHooksFromSettings removes a managed hook command written with the ~ home-path style', () => {
    const managedPaths = new Set(['blocking/code_rules_enforcer.py']);
    const settings = {
        hooks: {
            PreToolUse: [
                {
                    matcher: 'Write|Edit',
                    hooks: [
                        { command: 'python ~/.claude/hooks/blocking/code_rules_enforcer.py', timeout: 30 },
                    ],
                },
            ],
        },
    };

    pruneManagedHooksFromSettings(settings, managedPaths);

    assert.equal(settings.hooks, undefined);
});


test('pruneManagedHooksFromSettings removes managed hooks in every home-path and separator style while keeping user hooks', () => {
    const managedPaths = new Set(['notification/attention_needed_notify.py']);
    const userHookCommand = 'python /home/me/custom-tools/my_own_hook.py';
    const settings = {
        hooks: {
            Stop: [
                {
                    matcher: '',
                    hooks: [
                        { command: 'python $HOME/.claude/hooks/notification/attention_needed_notify.py', timeout: 15 },
                        { command: 'python ${HOME}/.claude/hooks/notification/attention_needed_notify.py', timeout: 15 },
                        { command: 'py -3 C:\\Users\\example\\.claude\\hooks\\notification\\attention_needed_notify.py', timeout: 15 },
                        { command: userHookCommand, timeout: 5 },
                    ],
                },
            ],
        },
    };

    pruneManagedHooksFromSettings(settings, managedPaths);

    const stopGroup = settings.hooks.Stop.find(group => group.matcher === '');
    assert.equal(stopGroup.hooks.length, 1);
    assert.equal(stopGroup.hooks[0].command, userHookCommand);
});

function writeHooksJsonAtRoot(sourceRoot, hooksConfig) {
    mkdirSync(join(sourceRoot, 'hooks'), { recursive: true });
    writeFileSync(join(sourceRoot, 'hooks', 'hooks.json'), JSON.stringify(hooksConfig));
}


test('managedHookScriptRelativePathsFromSourceRoots reads each root hooks.json so purge matches every installed script', () => {
    const sourceRoot = mkdtempSync(join(tmpdir(), 'cdev-purge-set-'));
    try {
        writeHooksJsonAtRoot(sourceRoot, SAMPLE_HOOKS_CONFIG);

        const relativePaths = managedHookScriptRelativePathsFromSourceRoots([sourceRoot]);

        assert.ok(relativePaths.has('notification/attention_needed_notify.py'));
        assert.ok(relativePaths.has('blocking/hedging_language_blocker.py'));
        for (const foldedPath of FOLDED_HOOK_RELATIVE_PATHS) {
            assert.ok(relativePaths.has(foldedPath), `folded hook ${foldedPath} must always be in the managed set`);
        }
    } finally {
        rmSync(sourceRoot, { recursive: true, force: true });
    }
});


test('managedHookScriptRelativePathsFromSourceRoots unions managed scripts across multiple package roots', () => {
    const builtinRoot = mkdtempSync(join(tmpdir(), 'cdev-purge-builtin-'));
    const dependencyRoot = mkdtempSync(join(tmpdir(), 'cdev-purge-dependency-'));
    try {
        writeHooksJsonAtRoot(builtinRoot, {
            hooks: { Stop: [{ matcher: '', hooks: [{ command: 'python3 ${CLAUDE_PLUGIN_ROOT}/hooks/blocking/code_rules_enforcer.py' }] }] },
        });
        writeHooksJsonAtRoot(dependencyRoot, {
            hooks: { PreToolUse: [{ matcher: 'Bash', hooks: [{ command: 'python3 ${CLAUDE_PLUGIN_ROOT}/hooks/blocking/example_hook.py' }] }] },
        });

        const relativePaths = managedHookScriptRelativePathsFromSourceRoots([builtinRoot, dependencyRoot]);

        assert.ok(relativePaths.has('blocking/code_rules_enforcer.py'));
        assert.ok(relativePaths.has('blocking/example_hook.py'));
        for (const foldedPath of FOLDED_HOOK_RELATIVE_PATHS) {
            assert.ok(relativePaths.has(foldedPath), `folded hook ${foldedPath} must always be in the managed set`);
        }
    } finally {
        rmSync(builtinRoot, { recursive: true, force: true });
        rmSync(dependencyRoot, { recursive: true, force: true });
    }
});


test('managedHookScriptRelativePathsFromSourceRoots skips roots whose hooks.json is absent', () => {
    const rootWithoutHooks = mkdtempSync(join(tmpdir(), 'cdev-purge-empty-'));
    try {
        const relativePaths = managedHookScriptRelativePathsFromSourceRoots([rootWithoutHooks]);
        assert.equal([...relativePaths].length, 0);
    } finally {
        rmSync(rootWithoutHooks, { recursive: true, force: true });
    }
});


test('purge set sourced from package hooks.json prunes standalone managed script hooks and keeps user hooks', () => {
    const sourceRoot = mkdtempSync(join(tmpdir(), 'cdev-purge-prune-'));
    try {
        writeHooksJsonAtRoot(sourceRoot, {
            hooks: {
                PreToolUse: [
                    {
                        matcher: 'Write|Edit',
                        hooks: [
                            { command: 'python3 ${CLAUDE_PLUGIN_ROOT}/hooks/blocking/code_rules_enforcer.py', timeout: 30 },
                        ],
                    },
                ],
            },
        });
        const userHookCommand = 'python /home/me/custom-tools/my_own_hook.py';
        const settings = {
            hooks: {
                PreToolUse: [
                    {
                        matcher: 'Write|Edit',
                        hooks: [
                            { command: 'py -3 C:\\Users\\example\\.claude\\hooks\\blocking\\code_rules_enforcer.py', timeout: 30 },
                            { command: userHookCommand, timeout: 5 },
                        ],
                    },
                ],
            },
        };

        const managedHookRelativePaths = managedHookScriptRelativePathsFromSourceRoots([sourceRoot]);
        pruneManagedHooksFromSettings(settings, managedHookRelativePaths);

        const writeEditGroup = settings.hooks.PreToolUse.find(group => group.matcher === 'Write|Edit');
        assert.equal(writeEditGroup.hooks.length, 1);
        assert.equal(writeEditGroup.hooks[0].command, userHookCommand);
    } finally {
        rmSync(sourceRoot, { recursive: true, force: true });
    }
});


const DISPATCHER_HOOKS_CONFIG = {
    hooks: {
        PreToolUse: [
            {
                matcher: 'Write|Edit',
                hooks: [
                    {
                        type: 'command',
                        command: 'python3 -c "import sys; sys.path.insert(0, r\'${CLAUDE_PLUGIN_ROOT}/hooks\'); from validators.run_all_validators import main; sys.exit(main())"',
                        timeout: 15,
                    },
                ],
            },
            {
                matcher: 'Write|Edit|MultiEdit',
                hooks: [
                    {
                        type: 'command',
                        command: 'python3 ${CLAUDE_PLUGIN_ROOT}/hooks/blocking/pre_tool_use_dispatcher.py',
                        timeout: 60,
                    },
                ],
            },
        ],
    },
};

const OLD_FOLDED_HOOKS_SETTINGS = {
    hooks: {
        PreToolUse: [
            {
                matcher: 'Write|Edit',
                hooks: [
                    { type: 'command', command: 'py -3 C:/Users/x/.claude/hooks/blocking/write_existing_file_blocker.py', timeout: 10 },
                    { type: 'command', command: 'py -3 C:/Users/x/.claude/hooks/blocking/sensitive_file_protector.py', timeout: 10 },
                    { type: 'command', command: 'py -3 C:/Users/x/.claude/hooks/validation/hook_format_validator.py', timeout: 15 },
                    { type: 'command', command: 'py -3 C:/Users/x/.claude/hooks/blocking/code_rules_enforcer.py', timeout: 30 },
                    { type: 'command', command: 'py -3 -c "import sys; sys.path.insert(0, r\'C:/Users/x/.claude/hooks\'); from validators.run_all_validators import main; sys.exit(main())"', timeout: 15 },
                    { type: 'command', command: 'py -3 C:/Users/x/.claude/hooks/blocking/tdd_enforcer.py', timeout: 10 },
                    { type: 'command', command: 'py -3 C:/Users/x/.claude/hooks/blocking/windows_rmtree_blocker.py', timeout: 10 },
                    { type: 'command', command: 'py -3 C:/Users/x/.claude/hooks/blocking/state_description_blocker.py', timeout: 10 },
                    { type: 'command', command: 'py -3 C:/Users/x/.claude/hooks/blocking/subprocess_budget_completeness.py', timeout: 10 },
                    { type: 'command', command: 'py -3 C:/Users/x/.claude/hooks/blocking/hook_prose_detector_consistency.py', timeout: 10 },
                ],
            },
            {
                matcher: 'Write|Edit|MultiEdit',
                hooks: [
                    { type: 'command', command: 'py -3 C:/Users/x/.claude/hooks/blocking/workflow_substitution_slot_blocker.py', timeout: 10 },
                    { type: 'command', command: 'py -3 C:/Users/x/.claude/hooks/blocking/claude_md_orphan_file_blocker.py', timeout: 10 },
                    { type: 'command', command: 'py -3 C:/Users/x/.claude/hooks/blocking/pytest_testpaths_orphan_blocker.py', timeout: 10 },
                    { type: 'command', command: 'py -3 C:/Users/x/.claude/hooks/blocking/open_questions_in_plans_blocker.py', timeout: 10 },
                ],
            },
        ],
    },
};


test('FOLDED_HOOK_RELATIVE_PATHS contains folded hooks plus retired entries', () => {
    assert.equal(FOLDED_HOOK_RELATIVE_PATHS.size, 22);
    assert.ok(FOLDED_HOOK_RELATIVE_PATHS.has('blocking/write_existing_file_blocker.py'));
    assert.ok(FOLDED_HOOK_RELATIVE_PATHS.has('blocking/code_rules_enforcer.py'));
    assert.ok(FOLDED_HOOK_RELATIVE_PATHS.has('blocking/pytest_testpaths_orphan_blocker.py'));
    assert.ok(FOLDED_HOOK_RELATIVE_PATHS.has('blocking/md_to_html_blocker.py'));
    assert.ok(FOLDED_HOOK_RELATIVE_PATHS.has('session/untracked_repo_detector.py'));
    assert.ok(FOLDED_HOOK_RELATIVE_PATHS.has('session/npx_pele_guidance.py'));
});


test('retired hook registrations stay managed so reinstall removes them', () => {
    const retiredPaths = new Set([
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
    const shippedHooks = JSON.parse(
        readFileSync(new URL('../hooks/hooks.json', import.meta.url), 'utf8')
    );
    const shippedCommands = Object.values(shippedHooks.hooks).flatMap(matcherGroups => (
        matcherGroups.flatMap(matcherGroup => matcherGroup.hooks.map(hook => hook.command ?? ''))
    ));
    assert.deepEqual(RETIRED_HOOK_REGISTRATION_RELATIVE_PATHS, retiredPaths);
    for (const retiredPath of retiredPaths) {
        assert.ok(managedHookScriptRelativePaths({ hooks: {} }).has(retiredPath));
        assert.ok(shippedCommands.every(command => !command.includes(retiredPath)));
    }
});


test('FOLDED_HOOK_RELATIVE_PATHS lists every hook the PreToolUse dispatcher hosts', () => {
    const dispatcherHostedHooks = [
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
        'session/npx_pele_guidance.py',
    ];
    const retiredHooks = [
        'blocking/md_to_html_blocker.py',
        'blocking/gh_body_arg_blocker.py',
        'blocking/volatile_path_in_post_blocker.py',
        'blocking/conventional_pr_title_gate.py',
        'blocking/gh_pr_author_enforcer.py',
        'blocking/pr_description_writer_gate.py',
        'session/untracked_repo_detector.py',
    ];
    for (const hostedPath of dispatcherHostedHooks) {
        assert.ok(
            FOLDED_HOOK_RELATIVE_PATHS.has(hostedPath),
            `dispatcher-hosted hook ${hostedPath} must be in FOLDED_HOOK_RELATIVE_PATHS so a reinstall prunes its stale standalone entry and it does not double-run`
        );
    }
    for (const retiredPath of retiredHooks) {
        assert.ok(
            FOLDED_HOOK_RELATIVE_PATHS.has(retiredPath),
            `retired hook ${retiredPath} must be in FOLDED_HOOK_RELATIVE_PATHS so a reinstall prunes its stale standalone entry pointing at a script no longer on disk`
        );
    }
    assert.equal(
        FOLDED_HOOK_RELATIVE_PATHS.size,
        dispatcherHostedHooks.length + retiredHooks.length,
        'FOLDED_HOOK_RELATIVE_PATHS must hold exactly the dispatcher-hosted hooks plus the retired hooks, no more, no fewer'
    );
});


test('mergeHooksIntoSettings removes the retired SessionStart detector and keeps user hooks', () => {
    const retiredCommand = 'py -3 C:/Users/x/.claude/hooks/session/untracked_repo_detector.py';
    const userCommand = 'py -3 C:/Users/x/custom/session_gate.py';
    const settings = {
        hooks: {
            SessionStart: [{
                matcher: '',
                hooks: [
                    { type: 'command', command: retiredCommand },
                    { type: 'command', command: userCommand },
                ],
            }],
        },
    };
    const currentHooksConfig = {
        hooks: {
            SessionStart: [{
                matcher: '',
                hooks: [{
                    type: 'command',
                    command: 'python3 ${CLAUDE_PLUGIN_ROOT}/hooks/session/plugin_data_dir_cleanup.py',
                }],
            }],
        },
    };

    mergeHooksIntoSettings(settings, currentHooksConfig, 'C:/Users/x/.claude', 'py -3');

    const commands = settings.hooks.SessionStart[0].hooks.map(hook => hook.command);
    assert.equal(commands.includes(retiredCommand), false);
    assert.equal(commands.includes(userCommand), true);
    assert.equal(commands.some(command => command.includes('plugin_data_dir_cleanup.py')), true);
});


test('managedHookScriptRelativePaths includes the dispatcher and all folded hooks so old entries are prunable', () => {
    const relativePaths = managedHookScriptRelativePaths(DISPATCHER_HOOKS_CONFIG);
    assert.ok(relativePaths.has('blocking/pre_tool_use_dispatcher.py'), 'dispatcher must be in managed set');
    for (const foldedPath of FOLDED_HOOK_RELATIVE_PATHS) {
        assert.ok(relativePaths.has(foldedPath), `folded hook ${foldedPath} must be in managed set`);
    }
});


test('mergeHooksIntoSettings into old folded-hooks settings yields exactly one dispatcher entry and no folded entries', () => {
    const settings = JSON.parse(JSON.stringify(OLD_FOLDED_HOOKS_SETTINGS));
    mergeHooksIntoSettings(settings, DISPATCHER_HOOKS_CONFIG, 'C:/Users/x/.claude', 'py -3');

    const allPreToolUseGroups = settings.hooks.PreToolUse || [];
    const allHookCommands = allPreToolUseGroups.flatMap(group => group.hooks.map(hook => hook.command ?? ''));

    const allDispatcherCommands = allHookCommands.filter(isPreToolUseDispatcherCommand);
    assert.equal(allDispatcherCommands.length, 1, 'exactly one dispatcher entry must be present');

    for (const foldedPath of FOLDED_HOOK_RELATIVE_PATHS) {
        const foldedBasename = foldedPath.split('/').pop();
        const foldedCommands = allHookCommands.filter(
            cmd => cmd.includes(foldedBasename) && !cmd.includes('pre_tool_use_dispatcher')
        );
        assert.equal(foldedCommands.length, 0, `folded hook ${foldedBasename} must not appear as a separate entry`);
    }
});


test('mergeHooksIntoSettings into old folded-hooks settings preserves the inline validators runner', () => {
    const settings = JSON.parse(JSON.stringify(OLD_FOLDED_HOOKS_SETTINGS));
    mergeHooksIntoSettings(settings, DISPATCHER_HOOKS_CONFIG, 'C:/Users/x/.claude', 'py -3');

    assert.equal(
        countManagedRunAllValidatorsHooks(settings),
        1,
        'exactly one run_all_validators hook must remain in Write|Edit',
    );
});


test('mergeHooksIntoSettings is idempotent when run twice against an already-updated settings shape', () => {
    const settings = JSON.parse(JSON.stringify(OLD_FOLDED_HOOKS_SETTINGS));
    mergeHooksIntoSettings(settings, DISPATCHER_HOOKS_CONFIG, 'C:/Users/x/.claude', 'py -3');
    mergeHooksIntoSettings(settings, DISPATCHER_HOOKS_CONFIG, 'C:/Users/x/.claude', 'py -3');

    const allPreToolUseGroups = settings.hooks.PreToolUse || [];
    const allHookCommands = allPreToolUseGroups.flatMap(group => group.hooks.map(hook => hook.command ?? ''));

    const allDispatcherCommands = allHookCommands.filter(isPreToolUseDispatcherCommand);
    assert.equal(allDispatcherCommands.length, 1, 'dispatcher must appear exactly once after two merges');
    assert.equal(countManagedRunAllValidatorsHooks(settings), 1, 'run_all_validators must appear exactly once after two merges');
});


test('shipped SessionEnd hook timeouts stay within the Codex runtime limit', () => {
    const shippedHooksConfig = JSON.parse(
        readFileSync(new URL('../hooks/hooks.json', import.meta.url), 'utf8')
    );
    const allSessionEndHooks = (shippedHooksConfig.hooks.SessionEnd || [])
        .flatMap(eachMatcherGroup => eachMatcherGroup.hooks);

    assert.ok(allSessionEndHooks.length > 0, 'shipped hooks.json must register SessionEnd hooks');
    for (const eachSessionEndHook of allSessionEndHooks) {
        assert.ok(
            eachSessionEndHook.timeout <= 3,
            `${eachSessionEndHook.command} exceeds the Codex SessionEnd runtime limit`,
        );
    }
});


test('shipped hooks.json keeps only nonblocking policy handlers and lifecycle hooks', () => {
    const shippedHooksConfig = JSON.parse(
        readFileSync(new URL('../hooks/hooks.json', import.meta.url), 'utf8')
    );

    const allPreToolUseGroups = shippedHooksConfig.hooks.PreToolUse || [];
    const allPreCommands = allPreToolUseGroups.flatMap(group => group.hooks.map(hook => hook.command ?? ''));
    const preDispatcherCommands = allPreCommands.filter(isPreToolUseDispatcherCommand);
    assert.equal(preDispatcherCommands.length, 1, 'shipped hooks.json must register the PreToolUse dispatcher exactly once');

    assert.equal(
        countManagedRunAllValidatorsHooks(shippedHooksConfig),
        0,
        'shipped hooks.json must retire the inline run_all_validators runner from the write path',
    );

    const allPostToolUseGroups = shippedHooksConfig.hooks.PostToolUse || [];
    const postDispatcherCommands = allPostToolUseGroups
        .flatMap(group => group.hooks.map(hook => hook.command ?? ''))
        .filter(cmd => cmd.includes('post_tool_use_dispatcher.py'));
    assert.equal(postDispatcherCommands.length, 1, 'shipped hooks.json must register the PostToolUse dispatcher exactly once');
    const allCommands = Object.values(shippedHooksConfig.hooks).flatMap(matcherGroups => (
        matcherGroups.flatMap(matcherGroup => matcherGroup.hooks.map(hook => hook.command ?? ''))
    ));
    for (const retiredPath of RETIRED_HOOK_REGISTRATION_RELATIVE_PATHS) {
        assert.ok(allCommands.every(command => !command.includes(retiredPath)), retiredPath);
    }

    const allSessionStartCommands = (shippedHooksConfig.hooks.SessionStart || [])
        .flatMap(group => group.hooks.map(hook => hook.command ?? ''));
    assert.equal(
        allSessionStartCommands.some(command => command.includes('untracked_repo_detector.py')),
        false,
        'shipped hooks.json must not register the retired untracked-repo detector',
    );

    const writePathCommands = allPreToolUseGroups
        .filter(group => /Write|Edit|MultiEdit/.test(group.matcher || ''))
        .flatMap(group => group.hooks.map(hook => hook.command ?? ''));
    for (const foldedPath of FOLDED_HOOK_RELATIVE_PATHS) {
        const foldedBasename = foldedPath.split('/').pop();
        const standaloneFoldedCommands = writePathCommands.filter(
            cmd => cmd.includes(foldedBasename) && !cmd.includes('pre_tool_use_dispatcher')
        );
        assert.equal(
            standaloneFoldedCommands.length,
            0,
            `folded hook ${foldedBasename} must not ship as a standalone write-path PreToolUse entry`,
        );
    }
});


const POST_DISPATCHER_HOOKS_CONFIG = {
    hooks: {
        PostToolUse: [
            {
                matcher: 'Write|Edit',
                hooks: [
                    {
                        type: 'command',
                        command: 'python3 ${CLAUDE_PLUGIN_ROOT}/hooks/validation/post_tool_use_dispatcher.py',
                        timeout: 60,
                    },
                ],
            },
        ],
    },
};

const OLD_POST_FOLDED_HOOKS_SETTINGS = {
    hooks: {
        PostToolUse: [
            {
                matcher: 'Write|Edit',
                hooks: [
                    { type: 'command', command: 'py -3 C:/Users/x/.claude/hooks/validation/mypy_validator.py', timeout: 30 },
                    { type: 'command', command: 'py -3 C:/Users/x/.claude/hooks/workflow/auto_formatter.py', timeout: 30 },
                    { type: 'command', command: 'py -3 C:/Users/x/.claude/hooks/workflow/doc_gist_auto_publish.py C:/Users/x/.claude', timeout: 60 },
                ],
            },
        ],
    },
};


test('POST_FOLDED_HOOK_RELATIVE_PATHS contains hosted and retired post-tool hooks', () => {
    assert.equal(POST_FOLDED_HOOK_RELATIVE_PATHS.size, 5);
    assert.ok(POST_FOLDED_HOOK_RELATIVE_PATHS.has('validation/mypy_validator.py'));
    assert.ok(POST_FOLDED_HOOK_RELATIVE_PATHS.has('workflow/auto_formatter.py'));
    assert.ok(POST_FOLDED_HOOK_RELATIVE_PATHS.has('workflow/doc_gist_auto_publish.py'));
    assert.ok(POST_FOLDED_HOOK_RELATIVE_PATHS.has('workflow/md_to_html_companion.py'));
    assert.ok(POST_FOLDED_HOOK_RELATIVE_PATHS.has('blocking/gh_pr_author_restore.py'));
});


test('managedHookScriptRelativePaths includes the PostToolUse dispatcher and all post-folded hooks so old entries are prunable', () => {
    const relativePaths = managedHookScriptRelativePaths(POST_DISPATCHER_HOOKS_CONFIG);
    assert.ok(relativePaths.has('validation/post_tool_use_dispatcher.py'), 'PostToolUse dispatcher must be in managed set');
    for (const foldedPath of POST_FOLDED_HOOK_RELATIVE_PATHS) {
        assert.ok(relativePaths.has(foldedPath), `post-folded hook ${foldedPath} must be in managed set`);
    }
});


test('mergeHooksIntoSettings into the old three PostToolUse entries yields exactly one post_tool_use_dispatcher entry and none of the three', () => {
    const settings = JSON.parse(JSON.stringify(OLD_POST_FOLDED_HOOKS_SETTINGS));
    mergeHooksIntoSettings(settings, POST_DISPATCHER_HOOKS_CONFIG, 'C:/Users/x/.claude', 'py -3');

    const writeEditGroup = settings.hooks.PostToolUse.find(group => group.matcher === 'Write|Edit');
    const allCommands = writeEditGroup.hooks.map(hook => hook.command);

    const dispatcherCommands = allCommands.filter(cmd => cmd.includes('post_tool_use_dispatcher.py'));
    assert.equal(dispatcherCommands.length, 1, 'exactly one PostToolUse dispatcher entry must be present');

    for (const foldedPath of POST_FOLDED_HOOK_RELATIVE_PATHS) {
        const foldedBasename = foldedPath.split('/').pop();
        const foldedCommands = allCommands.filter(cmd => cmd.includes(foldedBasename));
        assert.equal(foldedCommands.length, 0, `post-folded hook ${foldedBasename} must not appear as a separate entry`);
    }
});


test('mergeHooksIntoSettings installs the PostToolUse dispatcher cleanly into an empty settings object', () => {
    const settings = {};
    mergeHooksIntoSettings(settings, POST_DISPATCHER_HOOKS_CONFIG, 'C:/Users/x/.claude', 'py -3');

    const writeEditGroup = settings.hooks.PostToolUse.find(group => group.matcher === 'Write|Edit');
    assert.equal(writeEditGroup.hooks.length, 1);
    assert.equal(
        writeEditGroup.hooks[0].command,
        'py -3 C:/Users/x/.claude/hooks/validation/post_tool_use_dispatcher.py',
    );
});


test('mergeHooksIntoSettings is idempotent for the PostToolUse dispatcher across two installs', () => {
    const settings = JSON.parse(JSON.stringify(OLD_POST_FOLDED_HOOKS_SETTINGS));
    mergeHooksIntoSettings(settings, POST_DISPATCHER_HOOKS_CONFIG, 'C:/Users/x/.claude', 'py -3');
    mergeHooksIntoSettings(settings, POST_DISPATCHER_HOOKS_CONFIG, 'C:/Users/x/.claude', 'py -3');

    const writeEditGroup = settings.hooks.PostToolUse.find(group => group.matcher === 'Write|Edit');
    const dispatcherCommands = writeEditGroup.hooks.filter(hook => (hook.command ?? '').includes('post_tool_use_dispatcher.py'));
    assert.equal(dispatcherCommands.length, 1, 'PostToolUse dispatcher must appear exactly once after two merges');
    assert.equal(writeEditGroup.hooks.length, 1);
});


const PRE_DISPATCHER_ONLY_HOOKS_CONFIG = {
    hooks: {
        PreToolUse: [
            {
                matcher: 'Write|Edit|MultiEdit',
                hooks: [
                    {
                        type: 'command',
                        command: 'python3 ${CLAUDE_PLUGIN_ROOT}/hooks/blocking/pre_tool_use_dispatcher.py',
                        timeout: 60,
                    },
                ],
            },
        ],
    },
};

const SETTINGS_WITH_INLINE_RUNNER = {
    hooks: {
        PreToolUse: [
            {
                matcher: 'Write|Edit',
                hooks: [
                    {
                        type: 'command',
                        command: "py -3 -c \"import sys; sys.path.insert(0, r'C:/Users/x/.claude/hooks'); from validators.run_all_validators import main; sys.exit(main())\"",
                        timeout: 15,
                    },
                ],
            },
            {
                matcher: 'Write|Edit|MultiEdit',
                hooks: [
                    { type: 'command', command: 'py -3 C:/Users/x/.claude/hooks/blocking/pre_tool_use_dispatcher.py', timeout: 60 },
                ],
            },
        ],
    },
};


test('mergeHooksIntoSettings prunes the inline run_all_validators runner when the new shape no longer ships it', () => {
    const settings = JSON.parse(JSON.stringify(SETTINGS_WITH_INLINE_RUNNER));
    mergeHooksIntoSettings(settings, PRE_DISPATCHER_ONLY_HOOKS_CONFIG, 'C:/Users/x/.claude', 'py -3');

    assert.equal(countManagedRunAllValidatorsHooks(settings), 0, 'the inline validators runner must be pruned');

    const writeEditGroup = (settings.hooks.PreToolUse || []).find(group => group.matcher === 'Write|Edit');
    if (writeEditGroup) {
        const runnerSurvivors = writeEditGroup.hooks.filter(hook => (hook.command ?? '').includes('run_all_validators'));
        assert.equal(runnerSurvivors.length, 0);
    }

    const dispatcherGroup = settings.hooks.PreToolUse.find(group => group.matcher === 'Write|Edit|MultiEdit');
    const dispatcherCommands = dispatcherGroup.hooks.filter(hook => isPreToolUseDispatcherCommand(hook.command));
    assert.equal(dispatcherCommands.length, 1, 'the PreToolUse dispatcher must remain exactly once');
});


const README_BASENAME_PATTERN = /^readme\.md$/i;


/**
 * Build a sandbox holding one installed managed root and a run backup root.
 *
 * @param {object} installedFiles Forward-slash relative paths under the installed root mapped to contents.
 * @param {string} [managedRootName] The managed top-level directory the files sit under.
 * @returns {{root: string, skillsRoot: string, installedRoot: string, backupRoot: string}} The sandbox paths.
 */
function createStalePruneSandbox(installedFiles, managedRootName = 'skills') {
    const root = mkdtempSync(join(tmpdir(), 'cdev-stale-prune-'));
    const installedRoot = join(root, managedRootName);
    const backupRoot = join(root, 'pruned', 'run-timestamp');
    mkdirSync(installedRoot, { recursive: true });
    for (const [relativePath, contents] of Object.entries(installedFiles)) {
        const targetPath = join(installedRoot, relativePath);
        mkdirSync(dirname(targetPath), { recursive: true });
        writeFileSync(targetPath, contents);
    }
    return { root, skillsRoot: installedRoot, installedRoot, backupRoot };
}


test('pruneStaleInstalledFiles leaves a retained unmanaged path the package stopped shipping in place', () => {
    const sandbox = createStalePruneSandbox({
        'profile-isolation-launchers/config/mcp-bundles.json': '{"schemaVersion":1}\n',
        'sync-to-cursor.py': 'print("shipped")\n',
    }, 'scripts');
    try {
        const shippedFilePath = join(sandbox.installedRoot, 'sync-to-cursor.py');
        const retainedFilePath = join(
            sandbox.installedRoot, 'profile-isolation-launchers', 'config', 'mcp-bundles.json',
        );

        const pruneOutcome = pruneStaleInstalledFiles(
            [shippedFilePath, retainedFilePath],
            [shippedFilePath],
            sandbox.installedRoot,
            sandbox.backupRoot,
            { managedHomeDirectory: sandbox.root },
        );

        assert.equal(pruneOutcome.prunedCount, 0, 'a retained unmanaged path never counts as pruned');
        assert.deepEqual(pruneOutcome.failedPaths, [], 'skipping a retained path reports no failed move');
        assert.equal(
            existsSync(retainedFilePath),
            true,
            'the launcher file a prior install recorded stays where the live launcher reads it',
        );
        assert.equal(existsSync(shippedFilePath), true, 'a file this run wrote stays in place');
    } finally {
        rmSync(sandbox.root, { recursive: true, force: true });
    }
});


/**
 * Run a callable with console.warn captured, returning its value and the warnings.
 *
 * @param {Function} runnable The zero-argument callable to run.
 * @returns {{returnedValue: *, allWarnings: string[]}} The result and captured warnings.
 */
function captureWarnings(runnable) {
    const originalWarn = console.warn;
    const allWarnings = [];
    console.warn = (warningMessage) => allWarnings.push(String(warningMessage));
    try {
        return { returnedValue: runnable(), allWarnings };
    } finally {
        console.warn = originalWarn;
    }
}


test('pruneStaleInstalledFiles moves a file the prior manifest recorded and this run no longer writes', () => {
    const sandbox = createStalePruneSandbox({
        'demo/SKILL.md': '# demo\n',
        'demo/scripts/retired_module.py': 'from constants import OLD_NAME\n',
    });
    try {
        const keptFilePath = join(sandbox.skillsRoot, 'demo', 'SKILL.md');
        const staleFilePath = join(sandbox.skillsRoot, 'demo', 'scripts', 'retired_module.py');

        const pruneOutcome = pruneStaleInstalledFiles(
            [keptFilePath, staleFilePath],
            [keptFilePath],
            sandbox.skillsRoot,
            sandbox.backupRoot,
            { managedHomeDirectory: sandbox.root },
        );

        assert.equal(pruneOutcome.prunedCount, 1, 'exactly the one no-longer-written file moves');
        assert.deepEqual(pruneOutcome.failedPaths, [], 'a move that succeeds reports no failed path');
        assert.equal(existsSync(staleFilePath), false, 'the stale file leaves the installed tree');
        assert.equal(
            existsSync(join(sandbox.backupRoot, 'demo', 'scripts', 'retired_module.py')),
            true,
            'the stale file lands under its mirrored relative path in the backup root',
        );
        assert.equal(existsSync(keptFilePath), true, 'a file this run wrote stays in place');
    } finally {
        rmSync(sandbox.root, { recursive: true, force: true });
    }
});


test('pruneStaleInstalledFiles leaves a __pycache__ artifact the prior manifest never recorded in place', () => {
    const sandbox = createStalePruneSandbox({
        'demo/SKILL.md': '# demo\n',
        'demo/scripts/__pycache__/helper.cpython-312.pyc': 'compiled bytecode\n',
        'demo/notes.md': 'a file the user authored\n',
    });
    try {
        const shippedFilePath = join(sandbox.skillsRoot, 'demo', 'SKILL.md');
        const runtimeArtifactPath = join(
            sandbox.skillsRoot, 'demo', 'scripts', '__pycache__', 'helper.cpython-312.pyc',
        );
        const userFilePath = join(sandbox.skillsRoot, 'demo', 'notes.md');

        const pruneOutcome = pruneStaleInstalledFiles(
            [shippedFilePath],
            [shippedFilePath],
            sandbox.skillsRoot,
            sandbox.backupRoot,
            { managedHomeDirectory: sandbox.root },
        );

        assert.equal(pruneOutcome.prunedCount, 0, 'a file the installer never wrote is outside the diff');
        assert.equal(existsSync(runtimeArtifactPath), true, 'the compiled bytecode stays in place');
        assert.equal(existsSync(userFilePath), true, 'the user-authored file stays in place');
        assert.equal(existsSync(sandbox.backupRoot), false, 'an empty prune creates no backup root');
    } finally {
        rmSync(sandbox.root, { recursive: true, force: true });
    }
});


test('pruneStaleInstalledFiles returns zero and moves nothing when the prior manifest record is unknown', () => {
    const sandbox = createStalePruneSandbox({ 'demo/SKILL.md': '# demo\n' });
    try {
        const pruneOutcome = pruneStaleInstalledFiles(null, [], sandbox.skillsRoot, sandbox.backupRoot);

        assert.equal(pruneOutcome.prunedCount, 0, 'an unknown prior record holds the prune for that run');
        assert.deepEqual(pruneOutcome.failedPaths, [], 'an unknown prior record reports no failed path');
        assert.equal(existsSync(join(sandbox.skillsRoot, 'demo', 'SKILL.md')), true);
    } finally {
        rmSync(sandbox.root, { recursive: true, force: true });
    }
});


test('comparisonKeyForPath folds letter case when the filesystem does', () => {
    const lowercaseKey = comparisonKeyForPath('/home/user/.claude/skills/demo/readme.md', {
        isCaseInsensitive: true,
    });
    const uppercaseKey = comparisonKeyForPath('/home/user/.claude/skills/demo/README.md', {
        isCaseInsensitive: true,
    });

    assert.equal(lowercaseKey, uppercaseKey, 'two spellings of one name share a key');
});


test('comparisonKeyForPath keeps letter case when the filesystem does', () => {
    const lowercaseKey = comparisonKeyForPath('/home/user/.claude/skills/demo/readme.md', {
        isCaseInsensitive: false,
    });
    const uppercaseKey = comparisonKeyForPath('/home/user/.claude/skills/demo/README.md', {
        isCaseInsensitive: false,
    });

    assert.notEqual(lowercaseKey, uppercaseKey, 'two spellings name two distinct files');
});


test('pruneStaleInstalledFiles keeps a case-only renamed readme when keys fold case', () => {
    const sandbox = createStalePruneSandbox({
        'demo/README.md': '# demo readme\n',
    });
    try {
        const priorReadmePath = join(sandbox.skillsRoot, 'demo', 'Readme.md');
        const copiedReadmePath = join(sandbox.skillsRoot, 'demo', 'README.md');

        const pruneOutcome = pruneStaleInstalledFiles(
            [priorReadmePath],
            [copiedReadmePath],
            sandbox.skillsRoot,
            sandbox.backupRoot,
            { isCaseInsensitive: true, managedHomeDirectory: sandbox.root },
        );

        assert.equal(pruneOutcome.prunedCount, 0, 'the recorded spelling names the file this run wrote');
        assert.equal(existsSync(copiedReadmePath), true, 'the freshly shipped readme stays in place');
        assert.equal(existsSync(sandbox.backupRoot), false, 'nothing reaches the backup root');
    } finally {
        rmSync(sandbox.root, { recursive: true, force: true });
    }
});


test('should preserve a case-only rename on a case-insensitive filesystem (host-dependent)', () => {
    const sandbox = createStalePruneSandbox({
        'demo/Readme.md': 'the readme an earlier install wrote\n',
    });
    try {
        const shippedReadmeContents = '# demo readme\n';
        const shippedReadmeSource = join(sandbox.root, 'README.md');
        writeFileSync(shippedReadmeSource, shippedReadmeContents);
        const priorReadmePath = join(sandbox.skillsRoot, 'demo', 'Readme.md');
        const copiedReadmePath = join(sandbox.skillsRoot, 'demo', 'README.md');
        copyFileSync(shippedReadmeSource, copiedReadmePath);

        pruneStaleInstalledFiles(
            [priorReadmePath],
            [copiedReadmePath],
            sandbox.skillsRoot,
            sandbox.backupRoot,
            { managedHomeDirectory: sandbox.root },
        );

        const survivingReadmeNames = readdirSync(join(sandbox.skillsRoot, 'demo'))
            .filter(entryName => README_BASENAME_PATTERN.test(entryName));
        assert.equal(survivingReadmeNames.length, 1, 'the skill keeps exactly one readme');
        assert.equal(
            readFileSync(join(sandbox.skillsRoot, 'demo', survivingReadmeNames[0]), 'utf8'),
            shippedReadmeContents,
            'the surviving readme holds the freshly shipped content',
        );
    } finally {
        rmSync(sandbox.root, { recursive: true, force: true });
    }
});


test('pruneStaleInstalledFiles leaves a file in place and warns when the move fails', () => {
    const sandbox = createStalePruneSandbox({
        'demo/scripts/retired_module.py': 'stale module\n',
    });
    try {
        mkdirSync(dirname(sandbox.backupRoot), { recursive: true });
        writeFileSync(sandbox.backupRoot, 'a file standing where the backup root belongs\n');
        const staleFilePath = join(sandbox.skillsRoot, 'demo', 'scripts', 'retired_module.py');

        const { returnedValue, allWarnings } = captureWarnings(() => pruneStaleInstalledFiles(
            [staleFilePath],
            [],
            sandbox.skillsRoot,
            sandbox.backupRoot,
            { managedHomeDirectory: sandbox.root },
        ));

        assert.equal(returnedValue.prunedCount, 0, 'a failed move counts as nothing moved');
        assert.deepEqual(
            returnedValue.failedPaths,
            [staleFilePath],
            'the failed path is reported so the caller keeps it on the manifest record',
        );
        assert.equal(existsSync(staleFilePath), true, 'the file stays in the installed tree');
        assert.equal(allWarnings.length, 1, 'the failed move is reported once');
        assert.match(allWarnings[0], /leaving in place/, 'the warning states the file was left in place');
    } finally {
        rmSync(sandbox.root, { recursive: true, force: true });
    }
});


test('pruneStaleInstalledFiles leaves a directory standing where a file was recorded and warns', () => {
    const sandbox = createStalePruneSandbox({
        'demo/scripts/former_file/inner.py': 'content the user put inside\n',
    });
    try {
        const recordedFilePath = join(sandbox.skillsRoot, 'demo', 'scripts', 'former_file');

        const { returnedValue, allWarnings } = captureWarnings(() => pruneStaleInstalledFiles(
            [recordedFilePath],
            [],
            sandbox.skillsRoot,
            sandbox.backupRoot,
            { managedHomeDirectory: sandbox.root },
        ));

        assert.equal(returnedValue.prunedCount, 0, 'a directory is never renamed into the backup');
        assert.deepEqual(returnedValue.failedPaths, [], 'a skipped directory is no failed move');
        assert.equal(existsSync(join(recordedFilePath, 'inner.py')), true, 'the directory keeps its contents');
        assert.equal(allWarnings.length, 1, 'the skipped path is reported once');
    } finally {
        rmSync(sandbox.root, { recursive: true, force: true });
    }
});


test('pruneStaleInstalledFiles skips a path the user already deleted without warning', () => {
    const sandbox = createStalePruneSandbox({ 'demo/SKILL.md': '# demo\n' });
    try {
        const deletedFilePath = join(sandbox.skillsRoot, 'demo', 'scripts', 'already_gone.py');

        const { returnedValue, allWarnings } = captureWarnings(() => pruneStaleInstalledFiles(
            [deletedFilePath],
            [],
            sandbox.skillsRoot,
            sandbox.backupRoot,
            { managedHomeDirectory: sandbox.root },
        ));

        assert.equal(returnedValue.prunedCount, 0, 'a path that no longer exists moves nothing');
        assert.deepEqual(returnedValue.failedPaths, [], 'a path that vanished is no failed move');
        assert.deepEqual(allWarnings, [], 'an already-deleted path is skipped in silence');
    } finally {
        rmSync(sandbox.root, { recursive: true, force: true });
    }
});


test('pruneStaleInstalledFiles removes emptied parents up to the destination root and keeps a populated one', () => {
    const sandbox = createStalePruneSandbox({
        'kept/SKILL.md': '# kept\n',
        'kept/scripts/retired_module.py': 'stale module\n',
        'emptied/nested/only_module.py': 'the sole file under this tree\n',
    });
    try {
        const populatedParentStalePath = join(sandbox.skillsRoot, 'kept', 'scripts', 'retired_module.py');
        const solitaryStalePath = join(sandbox.skillsRoot, 'emptied', 'nested', 'only_module.py');

        const pruneOutcome = pruneStaleInstalledFiles(
            [populatedParentStalePath, solitaryStalePath],
            [join(sandbox.skillsRoot, 'kept', 'SKILL.md')],
            sandbox.skillsRoot,
            sandbox.backupRoot,
            { managedHomeDirectory: sandbox.root },
        );

        assert.equal(pruneOutcome.prunedCount, 2, 'both recorded files move');
        assert.equal(
            existsSync(join(sandbox.skillsRoot, 'kept', 'scripts')),
            false,
            'the emptied scripts directory is removed',
        );
        assert.equal(
            existsSync(join(sandbox.skillsRoot, 'kept')),
            true,
            'a parent still holding SKILL.md is left alone',
        );
        assert.equal(
            existsSync(join(sandbox.skillsRoot, 'emptied')),
            false,
            'the walk climbs through every emptied parent',
        );
        assert.equal(existsSync(sandbox.skillsRoot), true, 'the destination root itself stays');
    } finally {
        rmSync(sandbox.root, { recursive: true, force: true });
    }
});


test('pruneStaleInstalledFiles ignores a recorded path outside the destination root', () => {
    const sandbox = createStalePruneSandbox({ 'demo/SKILL.md': '# demo\n' });
    try {
        const outsideFilePath = join(sandbox.root, 'rules', 'some-rule.md');
        mkdirSync(dirname(outsideFilePath), { recursive: true });
        writeFileSync(outsideFilePath, 'a rule wired to another root\n');

        const pruneOutcome = pruneStaleInstalledFiles(
            [outsideFilePath],
            [],
            sandbox.skillsRoot,
            sandbox.backupRoot,
            { managedHomeDirectory: sandbox.root },
        );

        assert.equal(pruneOutcome.prunedCount, 0, 'only the wired root is pruned');
        assert.equal(existsSync(outsideFilePath), true, 'content under another root stays in place');
    } finally {
        rmSync(sandbox.root, { recursive: true, force: true });
    }
});


test('collectFiles returns the source file and skips the build artifacts beside it', () => {
    const sourceRoot = mkdtempSync(join(tmpdir(), 'cdev-collect-files-'));
    try {
        const sourceFilePath = join(sourceRoot, 'scripts', 'helper.py');
        mkdirSync(dirname(sourceFilePath), { recursive: true });
        writeFileSync(sourceFilePath, 'the module the package ships\n');
        const bytecodePath = join(sourceRoot, 'scripts', '__pycache__', 'helper.cpython-313.pyc');
        mkdirSync(dirname(bytecodePath), { recursive: true });
        writeFileSync(bytecodePath, 'compiled bytecode\n');

        const collectedFiles = collectFiles(sourceRoot);

        assert.deepEqual(
            collectedFiles,
            [sourceFilePath],
            'the walk returns the source file alone',
        );
    } finally {
        rmSync(sourceRoot, { recursive: true, force: true });
    }
});


test('collectFiles skips every named cache directory and loose bytecode file', () => {
    const sourceRoot = mkdtempSync(join(tmpdir(), 'cdev-collect-caches-'));
    try {
        const sourceFilePath = join(sourceRoot, 'SKILL.md');
        writeFileSync(sourceFilePath, '# a shipped skill\n');
        for (const cacheDirectoryName of ['.ruff_cache', '.pytest_cache', '.mypy_cache', 'node_modules']) {
            const cachedFilePath = join(sourceRoot, cacheDirectoryName, 'entry.json');
            mkdirSync(dirname(cachedFilePath), { recursive: true });
            writeFileSync(cachedFilePath, '{}\n');
        }
        writeFileSync(join(sourceRoot, '.DS_Store'), 'finder metadata\n');
        writeFileSync(join(sourceRoot, 'loose_module.pyc'), 'bytecode outside a cache\n');
        writeFileSync(join(sourceRoot, 'loose_module.pyo'), 'optimized bytecode\n');

        const collectedFiles = collectFiles(sourceRoot);

        assert.deepEqual(collectedFiles, [sourceFilePath], 'only the shipped file survives the walk');
    } finally {
        rmSync(sourceRoot, { recursive: true, force: true });
    }
});


test('copyTree copies AGENTS.md with agent definitions', () => {
    const sourceRoot = mkdtempSync(join(tmpdir(), 'cdev-copy-agents-source-'));
    const destinationRoot = mkdtempSync(join(tmpdir(), 'cdev-copy-agents-destination-'));
    try {
        writeFileSync(join(sourceRoot, 'AGENTS.md'), '# Shared guidance\n');
        const agentDefinitionPath = join(sourceRoot, 'clean-coder.md');
        writeFileSync(
            agentDefinitionPath,
            '---\nname: clean-coder\ndescription: fixture agent\n---\n',
        );

        const copyStats = copyTree(sourceRoot, destinationRoot);
        const copiedAgentsPath = join(destinationRoot, 'AGENTS.md');
        const copiedAgentPath = join(destinationRoot, 'clean-coder.md');

        assert.equal(existsSync(copiedAgentsPath), true, 'the canonical instructions install');
        assert.equal(existsSync(copiedAgentPath), true, 'the real agent definition installs');
        assert.deepEqual(copyStats.paths, [copiedAgentsPath, copiedAgentPath]);
    } finally {
        rmSync(sourceRoot, { recursive: true, force: true });
        rmSync(destinationRoot, { recursive: true, force: true });
    }
});


test('copyTree preserves an existing file named in the preserve set', () => {
    const sourceRoot = mkdtempSync(join(tmpdir(), 'cdev-copy-preserve-source-'));
    const destinationRoot = mkdtempSync(join(tmpdir(), 'cdev-copy-preserve-destination-'));
    try {
        const sourceFilePath = join(sourceRoot, 'poteto-agent.md');
        const destinationFilePath = join(destinationRoot, 'poteto-agent.md');
        writeFileSync(sourceFilePath, 'package wrapper\n');
        writeFileSync(destinationFilePath, 'user wrapper\n');

        copyTree(sourceRoot, destinationRoot, { preserveExistingFileNames: ['poteto-agent.md'] });

        assert.equal(readFileSync(destinationFilePath, 'utf8'), 'user wrapper\n');
    } finally {
        rmSync(sourceRoot, { recursive: true, force: true });
        rmSync(destinationRoot, { recursive: true, force: true });
    }
});


const SHIPPED_README_NAME = 'README.md';
const INSTALLED_README_NAME = 'Readme.md';
const RETIRED_HOOK_RELATIVE_PATH = 'blocking/retired_gate.py';
const SANDBOX_HOOKS_ROOT = join('/home', 'user', '.claude', 'hooks');


test('caseOnlyRenameSourceName names the installed entry when the filesystem folds letter case', () => {
    const caseOnlyMatchName = caseOnlyRenameSourceName(
        SHIPPED_README_NAME,
        [INSTALLED_README_NAME, 'SKILL.md'],
        { isCaseInsensitive: true },
    );

    assert.equal(
        caseOnlyMatchName,
        INSTALLED_README_NAME,
        'the entry the copy would fill through its installed spelling is named for the rename',
    );
});


test('caseOnlyRenameSourceName renames nothing when the filesystem keeps letter case', () => {
    const caseOnlyMatchName = caseOnlyRenameSourceName(
        SHIPPED_README_NAME,
        [INSTALLED_README_NAME],
        { isCaseInsensitive: false },
    );

    assert.equal(caseOnlyMatchName, null, 'two spellings name two files, so the copy writes its own');
});


test('caseOnlyRenameSourceName renames nothing when the shipped spelling already sits on disk', () => {
    const caseOnlyMatchName = caseOnlyRenameSourceName(
        SHIPPED_README_NAME,
        [SHIPPED_README_NAME, INSTALLED_README_NAME],
        { isCaseInsensitive: true },
    );

    assert.equal(caseOnlyMatchName, null, 'the destination already carries the shipped spelling');
});


test('copyTree gives the destination entry the shipped letter case (host-dependent)', () => {
    const sandboxRoot = mkdtempSync(join(tmpdir(), 'cdev-copy-tree-case-'));
    try {
        const sourceDirectory = join(sandboxRoot, 'source');
        const destinationDirectory = join(sandboxRoot, 'destination');
        mkdirSync(sourceDirectory, { recursive: true });
        mkdirSync(destinationDirectory, { recursive: true });
        const shippedContents = '# the readme the package ships\n';
        writeFileSync(join(sourceDirectory, SHIPPED_README_NAME), shippedContents);
        writeFileSync(
            join(destinationDirectory, INSTALLED_README_NAME),
            'the readme an earlier install wrote\n',
        );

        copyTree(sourceDirectory, destinationDirectory);

        const survivingReadmeNames = readdirSync(destinationDirectory)
            .filter(entryName => README_BASENAME_PATTERN.test(entryName));
        assert.ok(
            survivingReadmeNames.includes(SHIPPED_README_NAME),
            'the destination carries the spelling the package ships',
        );
        assert.equal(
            readFileSync(join(destinationDirectory, SHIPPED_README_NAME), 'utf8'),
            shippedContents,
            'the entry under the shipped spelling holds the shipped bytes',
        );
    } finally {
        rmSync(sandboxRoot, { recursive: true, force: true });
    }
});


test('retiredManagedHookRelativePaths names the hook scripts a prior install wrote and this run leaves out', () => {
    const retiredScriptPath = join(SANDBOX_HOOKS_ROOT, 'blocking', 'retired_gate.py');
    const liveScriptPath = join(SANDBOX_HOOKS_ROOT, 'blocking', 'live_gate.py');
    const ruleFilePath = join('/home', 'user', '.claude', 'rules', 'a-rule.md');

    const retiredRelativePaths = retiredManagedHookRelativePaths(
        [retiredScriptPath, liveScriptPath, ruleFilePath],
        [liveScriptPath],
        SANDBOX_HOOKS_ROOT,
    );

    assert.deepEqual(
        [...retiredRelativePaths],
        [RETIRED_HOOK_RELATIVE_PATH],
        'the diff names the retired script alone, leaving the live script and every other root out',
    );
});


test('retiredManagedHookRelativePaths names nothing when no prior install recorded anything', () => {
    const retiredRelativePaths = retiredManagedHookRelativePaths(null, [], SANDBOX_HOOKS_ROOT);

    assert.equal(retiredRelativePaths.size, 0, 'with no record to diff, no entry counts as retired');
});


/**
 * Write a settings.json fixture and return its path.
 *
 * @param {object} settings The settings object to serialize.
 * @param {number} indentWidth The JSON indent width the fixture is written with.
 * @returns {{settingsPath: string, sandboxRoot: string}} The fixture path and its sandbox root.
 */
function createSettingsFixture(settings, indentWidth) {
    const sandboxRoot = mkdtempSync(join(tmpdir(), 'cdev-retired-hook-settings-'));
    const settingsPath = join(sandboxRoot, 'settings.json');
    writeFileSync(settingsPath, JSON.stringify(settings, null, indentWidth) + '\n');
    return { settingsPath, sandboxRoot };
}


/**
 * Build the ownership one sandbox's own ~/.claude/hooks root supplies.
 *
 * A retirement walk that falls back to its own defaults reads the installed hook
 * roots and the home directory of the machine running the test, so the answer
 * changes with the host. Handing every walk a sandbox ownership keeps the test
 * reading the fixture it wrote and nothing else.
 *
 * @param {string} sandboxRoot The sandbox home the `$HOME` and `~` spellings expand to.
 * @returns {{allOwnedHookRootKeys: Set<string>, homeDirectory: string}} The ownership.
 */
function sandboxClaudeHooksOwnership(sandboxRoot) {
    return sandboxHookOwnership(sandboxRoot, [join(sandboxRoot, '.claude', 'hooks')]);
}


test('pruneRetiredHookEntriesFromSettings removes the retired entry and keeps the user-authored one', () => {
    const retiredCommand = `python3 "$HOME/.claude/hooks/${RETIRED_HOOK_RELATIVE_PATH}"`;
    const userCommand = 'python3 my_own_gate.py --user-authored';
    const lookalikeCommand = `python3 "$HOME/.claude/hooks/${RETIRED_HOOK_RELATIVE_PATH}.bak"`;
    const { settingsPath, sandboxRoot } = createSettingsFixture({
        hooks: {
            PreToolUse: [{
                matcher: 'Write|Edit',
                hooks: [
                    { type: 'command', command: retiredCommand },
                    { type: 'command', command: userCommand },
                    { type: 'command', command: lookalikeCommand },
                ],
            }],
            PreCompact: [{
                matcher: '*',
                hooks: [{ type: 'command', command: retiredCommand }],
            }],
        },
    }, 4);
    try {
        const removedCount = pruneRetiredHookEntriesFromSettings(
            settingsPath,
            new Set([RETIRED_HOOK_RELATIVE_PATH]),
            sandboxClaudeHooksOwnership(sandboxRoot),
        );

        assert.equal(removedCount, 2, 'both entries running the retired script are removed');
        const settings = JSON.parse(readFileSync(settingsPath, 'utf8'));
        assert.deepEqual(
            settings.hooks.PreToolUse[0].hooks.map(hook => hook.command),
            [userCommand, lookalikeCommand],
            'the user entry and the suffix-path entry stay exactly as written',
        );
        assert.equal(
            Object.hasOwn(settings.hooks, 'PreCompact'),
            false,
            'an event type the current config leaves out is reached and, left empty, dropped',
        );
    } finally {
        rmSync(sandboxRoot, { recursive: true, force: true });
    }
});


test('pruneRetiredHookEntriesFromSettings keeps every settings shape the installer never wrote and still removes the retired entry', () => {
    const retiredCommand = `python3 "$HOME/.claude/hooks/${RETIRED_HOOK_RELATIVE_PATH}"`;
    const entryWithoutCommand = { type: 'command' };
    const entryWithNumericCommand = { type: 'command', command: 42 };
    const entryWithObjectCommand = { type: 'command', command: { path: 'gate.py' } };
    const groupWithoutHooksArray = { matcher: '*' };
    const eventValueThatIsNotAnArray = { enabled: true };
    const { settingsPath, sandboxRoot } = createSettingsFixture({
        hooks: {
            PreToolUse: [{
                matcher: 'Write|Edit',
                hooks: [
                    { type: 'command', command: retiredCommand },
                    entryWithoutCommand,
                    entryWithNumericCommand,
                    entryWithObjectCommand,
                ],
            }],
            Notification: [groupWithoutHooksArray],
            SessionStart: eventValueThatIsNotAnArray,
        },
    }, 4);
    try {
        const removedCount = pruneRetiredHookEntriesFromSettings(
            settingsPath,
            new Set([RETIRED_HOOK_RELATIVE_PATH]),
            sandboxClaudeHooksOwnership(sandboxRoot),
        );

        assert.equal(removedCount, 1, 'the one entry running the retired script is the only removal');
        const settings = JSON.parse(readFileSync(settingsPath, 'utf8'));
        assert.deepEqual(
            settings.hooks.PreToolUse[0].hooks,
            [entryWithoutCommand, entryWithNumericCommand, entryWithObjectCommand],
            'an entry whose command is absent, a number, or an object counts as unmanaged and stays',
        );
        assert.deepEqual(
            settings.hooks.Notification,
            [groupWithoutHooksArray],
            'a matcher group carrying no hooks array is handed back untouched',
        );
        assert.deepEqual(
            settings.hooks.SessionStart,
            eventValueThatIsNotAnArray,
            'an event type whose value is not an array of groups is left as the file holds it',
        );
    } finally {
        rmSync(sandboxRoot, { recursive: true, force: true });
    }
});


test('mergeHooksIntoSettings merges its groups into a settings file holding shapes it never wrote', () => {
    const entryWithoutCommand = { type: 'command' };
    const settings = {
        hooks: {
            Stop: [{ matcher: '', hooks: [entryWithoutCommand] }],
            Notification: [{ matcher: '*' }],
            SessionStart: { enabled: true },
        },
    };

    const groupCount = mergeHooksIntoSettings(
        settings, SAMPLE_HOOKS_CONFIG, '/home/user/.claude', 'python3',
    );

    assert.equal(groupCount, 2, 'both sample matcher groups merge');
    assert.deepEqual(
        settings.hooks.Stop[0].hooks[0],
        entryWithoutCommand,
        'the entry carrying no command string keeps its place ahead of the merged hooks',
    );
    assert.equal(
        settings.hooks.Stop[0].hooks.length,
        3,
        'the two managed Stop hooks append behind the entry the installer never wrote',
    );
    assert.deepEqual(
        settings.hooks.Notification,
        [{ matcher: '*' }],
        'an event the package does not ship stays exactly as the file holds it',
    );
});


test('mergeHooksIntoSettings replaces a non-list value at a shipped event type and warns', () => {
    const settings = { hooks: { PreToolUse: { enabled: true, note: 'user authored shape' } } };

    const { allWarnings } = captureWarnings(
        () => mergeHooksIntoSettings(settings, SAMPLE_HOOKS_CONFIG, '/home/user/.claude', 'python3'),
    );

    assert.deepEqual(
        settings.hooks.PreToolUse.map(group => group.matcher),
        ['Write'],
        'the shipped PreToolUse group takes the place of the value the file held',
    );
    assert.equal(
        allWarnings.filter(warning => warning.includes('PreToolUse')).length,
        1,
        'one warning names the event type whose value was replaced',
    );
    assert.match(
        allWarnings.find(warning => warning.includes('PreToolUse')),
        /not a list of hook groups/,
        'the warning states what the replaced value was',
    );
});


test('mergeHooksIntoSettings keeps a non-list value at an event type the package does not ship', () => {
    const unshippedEventValue = { enabled: true, note: 'user authored shape' };
    const settings = { hooks: { SessionStart: unshippedEventValue } };

    const { allWarnings } = captureWarnings(
        () => mergeHooksIntoSettings(settings, SAMPLE_HOOKS_CONFIG, '/home/user/.claude', 'python3'),
    );

    assert.deepEqual(
        settings.hooks.SessionStart,
        unshippedEventValue,
        'an event type the sample config ships no groups for keeps the value the file holds',
    );
    assert.deepEqual(allWarnings, [], 'the merge warns about nothing it leaves in place');
});


test('pruneManagedHooksFromSettings keeps every settings shape the installer never wrote', () => {
    const managedPaths = new Set(['notification/attention_needed_notify.py']);
    const managedCommand = 'python3 $HOME/.claude/hooks/notification/attention_needed_notify.py';
    const entryWithoutCommand = { type: 'command' };
    const settings = {
        hooks: {
            Stop: [{
                matcher: '',
                hooks: [{ type: 'command', command: managedCommand }, entryWithoutCommand],
            }],
            Notification: [{ matcher: '*' }],
            SessionStart: { enabled: true },
        },
    };

    pruneManagedHooksFromSettings(settings, managedPaths);

    assert.deepEqual(
        settings.hooks.Stop[0].hooks,
        [entryWithoutCommand],
        'the managed entry leaves and the entry carrying no command string stays',
    );
    assert.deepEqual(settings.hooks.Notification, [{ matcher: '*' }], 'the group with no hooks array stays');
    assert.deepEqual(settings.hooks.SessionStart, { enabled: true }, 'the non-array event value stays');
});


test('pruneRetiredHookEntriesFromSettings leaves settings.json byte-identical when it retires nothing', () => {
    const { settingsPath, sandboxRoot } = createSettingsFixture({
        hooks: {
            PreToolUse: [{
                matcher: 'Write|Edit',
                hooks: [{ type: 'command', command: 'python3 my_own_gate.py --user-authored' }],
            }],
        },
    }, 2);
    try {
        const bytesBefore = readFileSync(settingsPath, 'utf8');

        const removedCount = pruneRetiredHookEntriesFromSettings(
            settingsPath,
            new Set([RETIRED_HOOK_RELATIVE_PATH]),
            sandboxClaudeHooksOwnership(sandboxRoot),
        );

        assert.equal(removedCount, 0, 'no entry runs a retired script');
        assert.equal(
            readFileSync(settingsPath, 'utf8'),
            bytesBefore,
            'the file keeps its own formatting, so a run that retires nothing writes nothing',
        );
    } finally {
        rmSync(sandboxRoot, { recursive: true, force: true });
    }
});


const FILE_SIZE_LIMIT_COMMAND = 'prlimit';
const isFileSizeLimitAvailable = spawnSync(FILE_SIZE_LIMIT_COMMAND, ['--version']).status === 0;


test(
    'a settings.json write that fails part way through leaves the prior settings.json whole',
    { skip: isFileSizeLimitAvailable ? false : `${FILE_SIZE_LIMIT_COMMAND} is not on PATH` },
    () => {
        const settings = settingsRegisteringRetiredAndUserHooks(RETIRED_HOOK_RELATIVE_PATH);
        settings.userNotes = 'n'.repeat(8192);
        const { settingsPath, sandboxRoot } = createSettingsFixture(settings, 4);
        const pruneScriptPath = join(sandboxRoot, 'prune-under-limit.mjs');
        writeFileSync(pruneScriptPath, [
            `import { ownedHookRootComparisonKeys, pruneRetiredHookEntriesFromSettings } from ${JSON.stringify(new URL('./install.mjs', import.meta.url).href)};`,
            `const sandboxRoot = ${JSON.stringify(sandboxRoot)};`,
            `pruneRetiredHookEntriesFromSettings(${JSON.stringify(settingsPath)}, new Set([${JSON.stringify(RETIRED_HOOK_RELATIVE_PATH)}]), {`,
            `    allOwnedHookRootKeys: ownedHookRootComparisonKeys([${JSON.stringify(join(sandboxRoot, '.claude', 'hooks'))}]),`,
            '    homeDirectory: sandboxRoot,',
            '});',
        ].join('\n'));
        try {
            const settingsTextBefore = readFileSync(settingsPath, 'utf8');
            const fileSizeLimitBytes = Math.floor(settingsTextBefore.length / 2);

            const limitedRun = spawnSync(
                FILE_SIZE_LIMIT_COMMAND,
                [`--fsize=${fileSizeLimitBytes}`, process.execPath, pruneScriptPath],
                { encoding: 'utf8', env: { ...process.env, HOME: sandboxRoot, USERPROFILE: sandboxRoot } },
            );

            assert.notEqual(limitedRun.status, 0, 'the write past the file size limit fails the run');
            assert.match(limitedRun.stderr, /EFBIG/, 'the run fails on the file size limit');
            const settingsTextAfter = readFileSync(settingsPath, 'utf8');
            assert.equal(
                settingsTextAfter,
                settingsTextBefore,
                `expected settings.json to keep its prior ${settingsTextBefore.length} bytes after the failed write, found ${settingsTextAfter.length} bytes`,
            );
            assert.deepEqual(
                readdirSync(sandboxRoot).sort(),
                ['prune-under-limit.mjs', 'settings.json'],
                'the failed write leaves no temporary file beside settings.json',
            );

            const unlimitedRun = spawnSync(process.execPath, [pruneScriptPath], {
                encoding: 'utf8',
                env: { ...process.env, HOME: sandboxRoot, USERPROFILE: sandboxRoot },
            });

            assert.equal(unlimitedRun.status, 0, unlimitedRun.stderr);
            const prunedSettings = JSON.parse(readFileSync(settingsPath, 'utf8'));
            assert.deepEqual(
                prunedSettings.hooks.PreToolUse[0].hooks.map(hook => hook.command),
                ['python3 my_own_gate.py --user-authored'],
                'the next write completes and drops the retired entry',
            );
            assert.equal(prunedSettings.userNotes, settings.userNotes, 'the user key survives whole');
        } finally {
            rmSync(sandboxRoot, { recursive: true, force: true });
        }
    },
);


const ALL_HOST_CONFIGURATION_INDENT_WIDTHS = [2, 4];


/**
 * Build a settings fixture whose one matcher group registers a retired hook
 * beside a user-authored entry, so a prune removes one entry and rewrites the file.
 *
 * @param {string} relativePath The retired hook path the registration runs.
 * @returns {object} A settings object holding both entries.
 */
function settingsRegisteringRetiredAndUserHooks(relativePath) {
    return {
        hooks: {
            PreToolUse: [{
                matcher: 'Write|Edit',
                hooks: [
                    { type: 'command', command: `python3 "$HOME/.claude/hooks/${relativePath}"` },
                    { type: 'command', command: 'python3 my_own_gate.py --user-authored' },
                ],
            }],
        },
    };
}


test('pruneRetiredHookEntriesFromSettings writes back the indentation the host configuration file already used', () => {
    for (const indentWidth of ALL_HOST_CONFIGURATION_INDENT_WIDTHS) {
        const { settingsPath, sandboxRoot } = createSettingsFixture(
            settingsRegisteringRetiredAndUserHooks(RETIRED_HOOK_RELATIVE_PATH), indentWidth,
        );
        try {
            const removedCount = pruneRetiredHookEntriesFromSettings(
                settingsPath,
                new Set([RETIRED_HOOK_RELATIVE_PATH]),
                sandboxClaudeHooksOwnership(sandboxRoot),
            );

            assert.equal(removedCount, 1, `the retired entry leaves the ${indentWidth}-space file`);
            const settingsText = readFileSync(settingsPath, 'utf8');
            assert.equal(
                settingsText,
                JSON.stringify(JSON.parse(settingsText), null, indentWidth) + '\n',
                `a file written with ${indentWidth} spaces is handed back with ${indentWidth} spaces`,
            );
        } finally {
            rmSync(sandboxRoot, { recursive: true, force: true });
        }
    }
});


const SECOND_RETIRED_HOOK_RELATIVE_PATH = 'blocking/retired_second_gate.py';


/**
 * Build a sandbox holding a ~/.claude/hooks root and a settings.json beside it.
 *
 * @param {object} settings The settings object to serialize.
 * @returns {{sandboxRoot: string, hooksRoot: string, settingsPath: string}} The sandbox paths.
 */
function createRetiredHookSandbox(settings) {
    const sandboxRoot = mkdtempSync(join(tmpdir(), 'cdev-retired-hook-stand-in-'));
    const hooksRoot = join(sandboxRoot, '.claude', 'hooks');
    mkdirSync(hooksRoot, { recursive: true });
    const settingsPath = join(sandboxRoot, 'settings.json');
    writeFileSync(settingsPath, JSON.stringify(settings, null, 4) + '\n');
    return { sandboxRoot, hooksRoot, settingsPath };
}


/**
 * Build a settings fixture registering one retired hook command.
 *
 * @param {string} relativePath The retired hook path the registration runs.
 * @returns {object} A settings object holding that registration and a user entry.
 */
function settingsRegistering(relativePath) {
    return {
        hooks: {
            PreToolUse: [{
                matcher: 'AskUserQuestion',
                hooks: [
                    { type: 'command', command: `python3 "$HOME/.claude/hooks/${relativePath}"` },
                    { type: 'command', command: 'python3 my_own_gate.py --user-authored' },
                ],
            }],
        },
    };
}


test('retiredHookPathsNamedByCommands names only the retired scripts a live registration runs', () => {
    const { sandboxRoot, settingsPath } = createRetiredHookSandbox(
        settingsRegistering(RETIRED_HOOK_RELATIVE_PATH),
    );
    try {
        const namedPaths = retiredHookPathsNamedByCommands(
            settingsHookCommandsAtPath(settingsPath),
            new Set([RETIRED_HOOK_RELATIVE_PATH, SECOND_RETIRED_HOOK_RELATIVE_PATH]),
            sandboxClaudeHooksOwnership(sandboxRoot),
        );

        assert.deepEqual(
            [...namedPaths],
            [RETIRED_HOOK_RELATIVE_PATH],
            'the registered retired script is named and the unregistered one is left out',
        );
    } finally {
        rmSync(sandboxRoot, { recursive: true, force: true });
    }
});


test('settingsHookCommandsAtPath reads no command from a settings file it cannot use', () => {
    const { sandboxRoot, settingsPath } = createRetiredHookSandbox({ hooks: {} });
    try {
        writeFileSync(settingsPath, '{ this is not JSON');

        assert.deepEqual(
            settingsHookCommandsAtPath(settingsPath),
            [],
            'settings the installer cannot parse hold no command',
        );
        assert.deepEqual(
            settingsHookCommandsAtPath(join(sandboxRoot, 'absent.json')),
            [],
            'a settings file that is not there holds no command',
        );
        assert.equal(
            retiredHookPathsNamedByCommands(
                [],
                new Set([RETIRED_HOOK_RELATIVE_PATH]),
                sandboxClaudeHooksOwnership(sandboxRoot),
            ).size,
            0,
            'with no command to read, no retired script is named',
        );
    } finally {
        rmSync(sandboxRoot, { recursive: true, force: true });
    }
});


test('a stale registration keeps working because the retired hook leaves an inert stand-in behind', () => {
    const { sandboxRoot, hooksRoot, settingsPath } = createRetiredHookSandbox(
        settingsRegistering(RETIRED_HOOK_RELATIVE_PATH),
    );
    try {
        const namedPaths = retiredHookPathsNamedByCommands(
            settingsHookCommandsAtPath(settingsPath),
            new Set([RETIRED_HOOK_RELATIVE_PATH, SECOND_RETIRED_HOOK_RELATIVE_PATH]),
            sandboxClaudeHooksOwnership(sandboxRoot),
        );

        const standInPaths = writeRetiredHookStandIns(hooksRoot, namedPaths);

        const standInPath = join(hooksRoot, ...RETIRED_HOOK_RELATIVE_PATH.split('/'));
        assert.deepEqual(standInPaths, [standInPath], 'one stand-in is written, for the registered path');
        assert.equal(
            existsSync(join(hooksRoot, ...SECOND_RETIRED_HOOK_RELATIVE_PATH.split('/'))),
            false,
            'a retired path no registration names gets no stand-in',
        );

        const pythonCommand = pythonFileAndPrefixArguments(detectPython());
        const standInRun = spawnSync(
            pythonCommand.file,
            [...pythonCommand.prefixArguments, standInPath],
            { encoding: 'utf8' },
        );

        assert.equal(standInRun.status, 0, 'the stand-in exits 0, so a stale registration allows the tool');
        assert.equal(standInRun.stdout, '', 'the stand-in writes nothing to stdout');
        assert.equal(standInRun.stderr, '', 'the stand-in writes nothing to stderr');
    } finally {
        rmSync(sandboxRoot, { recursive: true, force: true });
    }
});


test('writeRetiredHookStandIns leaves a hook file the prune could not move exactly as it stands', () => {
    const { sandboxRoot, hooksRoot } = createRetiredHookSandbox({ hooks: {} });
    try {
        const survivingPath = join(hooksRoot, ...RETIRED_HOOK_RELATIVE_PATH.split('/'));
        mkdirSync(dirname(survivingPath), { recursive: true });
        const survivingContents = 'raise SystemExit(2)\n';
        writeFileSync(survivingPath, survivingContents);

        const standInPaths = writeRetiredHookStandIns(
            hooksRoot, new Set([RETIRED_HOOK_RELATIVE_PATH]),
        );

        assert.deepEqual(standInPaths, [], 'a path still holding a file gets no stand-in');
        assert.equal(
            readFileSync(survivingPath, 'utf8'),
            survivingContents,
            'the file a failed prune left behind keeps its own bytes',
        );
    } finally {
        rmSync(sandboxRoot, { recursive: true, force: true });
    }
});


const AGENTS_HOOKS_ROOT_SEGMENTS = ['.agents', 'hooks'];
const CODEX_HOOKS_ROOT_SEGMENTS = ['.codex', 'hooks'];
const FOREIGN_HOOKS_ROOT_SEGMENTS = ['other-tool', '.claude', 'hooks'];


/**
 * Build the ownership one retirement walk reads for one sandbox.
 *
 * @param {string} sandboxRoot The sandbox home the `$HOME` spelling expands to.
 * @param {string[]} allHookRootPaths The hooks directories the installer owns there.
 * @returns {{allOwnedHookRootKeys: Set<string>, homeDirectory: string}} The ownership.
 */
function sandboxHookOwnership(sandboxRoot, allHookRootPaths) {
    return {
        allOwnedHookRootKeys: ownedHookRootComparisonKeys(allHookRootPaths),
        homeDirectory: sandboxRoot,
    };
}


/**
 * Build the command one hook registration runs for a script under a hooks root.
 *
 * @param {string} hooksRoot The hooks directory the registration names.
 * @param {string} relativePath The script path under that directory.
 * @returns {string} The registration command.
 */
function hookCommandUnder(hooksRoot, relativePath) {
    const scriptPath = join(hooksRoot, ...relativePath.split('/')).replace(/\\/g, '/');
    return `python3 "${scriptPath}"`;
}


test('a retired registration spelled under the agents hooks root is named, because both roots are owned', () => {
    const sandboxRoot = mkdtempSync(join(tmpdir(), 'cdev-owned-hook-roots-'));
    try {
        const claudeHooksRoot = join(sandboxRoot, '.claude', 'hooks');
        const agentsHooksRoot = join(sandboxRoot, ...AGENTS_HOOKS_ROOT_SEGMENTS);
        const codexHooksRoot = join(sandboxRoot, ...CODEX_HOOKS_ROOT_SEGMENTS);

        const namedPaths = retiredHookPathsNamedByCommands(
            [
                hookCommandUnder(agentsHooksRoot, RETIRED_HOOK_RELATIVE_PATH),
                hookCommandUnder(codexHooksRoot, SECOND_RETIRED_HOOK_RELATIVE_PATH),
            ],
            new Set([RETIRED_HOOK_RELATIVE_PATH, SECOND_RETIRED_HOOK_RELATIVE_PATH]),
            sandboxHookOwnership(
                sandboxRoot, [claudeHooksRoot, agentsHooksRoot, codexHooksRoot],
            ),
        );

        assert.deepEqual(
            [...namedPaths].sort(),
            [RETIRED_HOOK_RELATIVE_PATH, SECOND_RETIRED_HOOK_RELATIVE_PATH].sort(),
            'a registration under any owned hooks root names its retired script',
        );
    } finally {
        rmSync(sandboxRoot, { recursive: true, force: true });
    }
});


test('a retired registration reaching an owned root through a junction is named', () => {
    const sandboxRoot = mkdtempSync(join(tmpdir(), 'cdev-owned-hook-junction-'));
    try {
        const agentsHooksRoot = join(sandboxRoot, ...AGENTS_HOOKS_ROOT_SEGMENTS);
        const claudeHooksRoot = join(sandboxRoot, '.claude', 'hooks');
        mkdirSync(agentsHooksRoot, { recursive: true });
        mkdirSync(dirname(claudeHooksRoot), { recursive: true });
        symlinkSync(agentsHooksRoot, claudeHooksRoot, 'junction');

        const namedPaths = retiredHookPathsNamedByCommands(
            [hookCommandUnder(agentsHooksRoot, RETIRED_HOOK_RELATIVE_PATH)],
            new Set([RETIRED_HOOK_RELATIVE_PATH]),
            sandboxHookOwnership(sandboxRoot, [claudeHooksRoot]),
        );

        assert.deepEqual(
            [...namedPaths],
            [RETIRED_HOOK_RELATIVE_PATH],
            'the junction and the directory it reaches are one owned hooks root',
        );
    } finally {
        rmSync(sandboxRoot, { recursive: true, force: true });
    }
});


test('a missing script spelled through a link from an unowned spelling into an owned root is named', () => {
    const sandboxRoot = mkdtempSync(join(tmpdir(), 'cdev-linked-hook-spelling-'));
    try {
        const agentsHooksRoot = join(sandboxRoot, ...AGENTS_HOOKS_ROOT_SEGMENTS);
        const priorUserHooksLink = join(sandboxRoot, 'prior-user', '.claude', 'hooks');
        mkdirSync(agentsHooksRoot, { recursive: true });
        mkdirSync(dirname(priorUserHooksLink), { recursive: true });
        symlinkSync(agentsHooksRoot, priorUserHooksLink, 'junction');
        const linkedCommand = `python3 ${join(priorUserHooksLink, ...RETIRED_HOOK_RELATIVE_PATH.split('/')).replace(/\\/g, '/')}`;

        const namedPaths = retiredHookPathsNamedByCommands(
            [linkedCommand],
            new Set([RETIRED_HOOK_RELATIVE_PATH]),
            sandboxHookOwnership(sandboxRoot, [agentsHooksRoot]),
        );

        assert.deepEqual(
            [...namedPaths],
            [RETIRED_HOOK_RELATIVE_PATH],
            'the directory in front of the script resolves into the owned root',
        );
    } finally {
        rmSync(sandboxRoot, { recursive: true, force: true });
    }
});


test('unshippedEverRegisteredHookRelativePaths names a once-registered script no source root ships', () => {
    const sandboxRoot = mkdtempSync(join(tmpdir(), 'cdev-unshipped-hooks-'));
    try {
        const shippedRelativePath = 'blocking/pre_tool_use_dispatcher.py';
        const unshippedRelativePath = 'blocking/merge_over_review_offer_gate.py';
        const sourceHooksDirectory = join(sandboxRoot, 'hooks');
        mkdirSync(join(sourceHooksDirectory, 'blocking'), { recursive: true });
        writeFileSync(join(sourceHooksDirectory, ...shippedRelativePath.split('/')), '');

        const unshippedPaths = unshippedEverRegisteredHookRelativePaths([sourceHooksDirectory]);

        assert.equal(unshippedPaths.has(unshippedRelativePath), true);
        assert.equal(unshippedPaths.has(shippedRelativePath), false);
        assert.equal(
            unshippedPaths.has('blocking/codemap_first_redirector.py'),
            false,
            'a script no release registered never counts as retired',
        );
    } finally {
        rmSync(sandboxRoot, { recursive: true, force: true });
    }
});


test('a registration under a hooks root the installer does not own is never named or pruned', () => {
    const sandboxRoot = mkdtempSync(join(tmpdir(), 'cdev-foreign-hook-root-'));
    try {
        const claudeHooksRoot = join(sandboxRoot, '.claude', 'hooks');
        const foreignHooksRoot = join(sandboxRoot, ...FOREIGN_HOOKS_ROOT_SEGMENTS);
        const foreignCommand = hookCommandUnder(foreignHooksRoot, RETIRED_HOOK_RELATIVE_PATH);
        const settingsPath = join(sandboxRoot, 'settings.json');
        writeFileSync(settingsPath, JSON.stringify({
            hooks: {
                PreToolUse: [{
                    matcher: '*',
                    hooks: [{ type: 'command', command: foreignCommand }],
                }],
            },
        }, null, 4) + '\n');
        const ownership = sandboxHookOwnership(sandboxRoot, [claudeHooksRoot]);

        const namedPaths = retiredHookPathsNamedByCommands(
            [foreignCommand], new Set([RETIRED_HOOK_RELATIVE_PATH]), ownership,
        );
        const removedCount = pruneRetiredHookEntriesFromSettings(
            settingsPath, new Set([RETIRED_HOOK_RELATIVE_PATH]), ownership,
        );

        assert.equal(namedPaths.size, 0, 'a foreign registration earns no stand-in');
        assert.equal(removedCount, 0, 'a foreign registration is never pruned');
        assert.equal(
            JSON.parse(readFileSync(settingsPath, 'utf8')).hooks.PreToolUse[0].hooks[0].command,
            foreignCommand,
            'the foreign entry stays exactly as the other tool wrote it',
        );
    } finally {
        rmSync(sandboxRoot, { recursive: true, force: true });
    }
});


const SANDBOX_HOME_DIRECTORY = process.platform === 'win32'
    ? 'c:/cdev-sandbox-home'
    : '/cdev-sandbox-home';


test('a hook command spelled with a leading tilde expands to the home directory the tilde stands for', () => {
    const tildeCommand = `python3 ~/.claude/hooks/${RETIRED_HOOK_RELATIVE_PATH}`;

    const comparisonSpelling = hookCommandComparisonSpelling(
        tildeCommand, SANDBOX_HOME_DIRECTORY,
    );

    assert.equal(
        comparisonSpelling,
        `python3 ${SANDBOX_HOME_DIRECTORY}/.claude/hooks/${RETIRED_HOOK_RELATIVE_PATH}`,
        'the home directory replaces the tilde rather than following it',
    );
    assert.ok(
        commandNamesOwnedHookScript(
            tildeCommand,
            RETIRED_HOOK_RELATIVE_PATH,
            sandboxHookOwnership(
                SANDBOX_HOME_DIRECTORY,
                [join(SANDBOX_HOME_DIRECTORY, '.claude', 'hooks')],
            ),
        ),
        'the expanded command reaches the owned hooks root',
    );
});


const PRIOR_RUN_BACKUP_NAMES = ['2020-01-01T00-00-00-000Z', '2021-06-15T12-30-45-123Z'];
const THIS_RUN_BACKUP_NAME = '2026-07-25T18-04-11-923Z';
const MOVED_SKILL_BACKUP_SEGMENTS = ['skills', 'demo'];


/**
 * Build a pruned-backup directory holding two prior run backups and this run's
 * own root, with the directories a move creates ahead of its rename already there.
 *
 * @param {boolean} doesThisRunHoldMovedContent Whether this run's root holds a moved file.
 * @returns {{root: string, prunedDirectory: string, runBackupRoot: string, movedFilePath: string}} The sandbox paths.
 */
function createRunBackupSandbox(doesThisRunHoldMovedContent) {
    const root = mkdtempSync(join(tmpdir(), 'cdev-run-backup-'));
    const prunedDirectory = join(root, '.claude-dev-env-pruned');
    for (const priorRunName of PRIOR_RUN_BACKUP_NAMES) {
        const priorRunDirectory = join(prunedDirectory, priorRunName);
        mkdirSync(priorRunDirectory, { recursive: true });
        writeFileSync(join(priorRunDirectory, 'recovered.md'), `content ${priorRunName} holds\n`);
    }
    const runBackupRoot = join(prunedDirectory, THIS_RUN_BACKUP_NAME);
    mkdirSync(join(runBackupRoot, ...MOVED_SKILL_BACKUP_SEGMENTS), { recursive: true });
    const movedFilePath = join(runBackupRoot, ...MOVED_SKILL_BACKUP_SEGMENTS, 'SKILL.md');
    if (doesThisRunHoldMovedContent) writeFileSync(movedFilePath, '# a skill moved aside\n');
    return { root, prunedDirectory, runBackupRoot, movedFilePath };
}


/**
 * List the run backup directory names under a pruned-backup directory, sorted.
 *
 * @param {string} prunedDirectory The directory holding the run backups.
 * @returns {string[]} The directory names in sorted order.
 */
function listRunBackupNames(prunedDirectory) {
    return readdirSync(prunedDirectory, { withFileTypes: true })
        .filter(entry => entry.isDirectory())
        .map(entry => entry.name)
        .sort();
}


test('retainNewestRunBackupOnly keeps every prior run backup and clears the empty root of a run that moved nothing', () => {
    const sandbox = createRunBackupSandbox(false);
    try {
        retainNewestRunBackupOnly(sandbox.runBackupRoot, false);

        assert.deepEqual(
            listRunBackupNames(sandbox.prunedDirectory),
            [...PRIOR_RUN_BACKUP_NAMES].sort(),
            'every recovery point the user holds stays where it is',
        );
        assert.equal(
            existsSync(sandbox.runBackupRoot),
            false,
            'the empty directories the attempted moves created leave the pruned-backup directory',
        );
    } finally {
        rmSync(sandbox.root, { recursive: true, force: true });
    }
});


test('retainNewestRunBackupOnly retires every older run backup once this run holds moved content', () => {
    const sandbox = createRunBackupSandbox(true);
    try {
        retainNewestRunBackupOnly(sandbox.runBackupRoot, true);

        assert.deepEqual(
            listRunBackupNames(sandbox.prunedDirectory),
            [THIS_RUN_BACKUP_NAME],
            'the run that moved content leaves its own backup as the only recovery point',
        );
        assert.equal(
            existsSync(sandbox.movedFilePath),
            true,
            'the surviving backup holds the content this run moved aside',
        );
    } finally {
        rmSync(sandbox.root, { recursive: true, force: true });
    }
});


test('retainNewestRunBackupOnly keeps a run backup root that holds content when the run reports no move', () => {
    const sandbox = createRunBackupSandbox(true);
    try {
        retainNewestRunBackupOnly(sandbox.runBackupRoot, false);

        assert.deepEqual(
            listRunBackupNames(sandbox.prunedDirectory),
            [...PRIOR_RUN_BACKUP_NAMES, THIS_RUN_BACKUP_NAME].sort(),
            'every run backup stays, so clearing an empty root never reaches a file',
        );
        assert.equal(existsSync(sandbox.movedFilePath), true, 'the file inside the root stays');
    } finally {
        rmSync(sandbox.root, { recursive: true, force: true });
    }
});


test('pruneStaleInstalledFiles leaves the run backup root standing when the rename fails', () => {
    const sandbox = createStalePruneSandbox({
        'demo/scripts/retired_module.py': 'stale module\n',
    });
    try {
        const occupiedDestination = join(sandbox.backupRoot, 'demo', 'scripts', 'retired_module.py');
        mkdirSync(occupiedDestination, { recursive: true });
        writeFileSync(join(occupiedDestination, 'inner.md'), 'content standing where the move lands\n');
        const staleFilePath = join(sandbox.skillsRoot, 'demo', 'scripts', 'retired_module.py');

        const { returnedValue } = captureWarnings(() => pruneStaleInstalledFiles(
            [staleFilePath],
            [],
            sandbox.skillsRoot,
            sandbox.backupRoot,
            { managedHomeDirectory: sandbox.root },
        ));

        assert.equal(returnedValue.prunedCount, 0, 'a rename onto an occupied path moves nothing');
        assert.deepEqual(
            returnedValue.failedPaths,
            [staleFilePath],
            'the failed path is reported so the caller keeps it on the manifest record',
        );
        assert.equal(existsSync(staleFilePath), true, 'the file stays in the installed tree');
        assert.equal(
            existsSync(sandbox.backupRoot),
            true,
            'the mover creates the run backup root ahead of the rename, so retention reads the move count rather than the directory',
        );
    } finally {
        rmSync(sandbox.root, { recursive: true, force: true });
    }
});

const RETIRED_SKILLS = ['pr-small-cl', 'session-log', 'session-tidy'];

test('each core skill has a shipped entry point', () => {
    for (const skillName of CORE_SKILLS) {
        assert.ok(existsSync(new URL(`../.agents/skills/${skillName}/SKILL.md`, import.meta.url)), skillName);
    }
});

test('retired skills leave install groups and stay in the cleanup registry', () => {
    const selectedSkills = Object.values(INSTALL_GROUPS).flatMap(group => group.skills ?? []);
    assert.equal(Object.hasOwn(INSTALL_GROUPS, 'journal'), false);
    for (const skillName of RETIRED_SKILLS) {
        assert.equal(selectedSkills.includes(skillName), false, skillName);
        assert.ok(EVER_SHIPPED_SKILL_NAMES.has(skillName), skillName);
    }
});

test('the README agents section names the shipped agent, not archived personal agents', () => {
    const readme = readFileSync(new URL('../../../README.md', import.meta.url), 'utf8');
    const agentsSection = readme.slice(
        readme.indexOf('### Agents'),
        readme.indexOf('### Commands'),
    );
    assert.match(agentsSection, /`poteto-agent`/);
    for (const archivedAgentName of [
        'clean-coder',
        'code-quality-agent',
        'git-commit-crafter',
        'issue-tracker',
        'plan-packet-validator',
        'pr-description-writer',
        'session-advisor',
        'skill-writer-agent',
    ]) {
        assert.equal(
            agentsSection.includes(`\`${archivedAgentName}\``),
            false,
            `${archivedAgentName} is archived and should not appear as a shipped agent`,
        );
    }
});

test('the README names current session tools', () => {
    const readme = readFileSync(new URL('../../../README.md', import.meta.url), 'utf8');
    assert.doesNotMatch(readme, /--only journal|session-log|session-tidy/);
});

test('the help output states that the installer reads only flags', () => {
    const helpRun = spawnSync(
        process.execPath,
        [fileURLToPath(new URL('./install.mjs', import.meta.url)), '--help'],
        { encoding: 'utf8', env: { ...process.env, CLAUDE_CONFIG_DIR: undefined, LLM_SETTINGS_PROFILES_ROOT: undefined } },
    );

    assert.equal(helpRun.status, 0, helpRun.stderr);
    assert.match(helpRun.stdout, /reads only flags/i);
    assert.match(helpRun.stdout, /bare path argument carries no meaning/i);
    assert.match(
        helpRun.stdout,
        /--update\s+Full install: copy the package over the prior install, then prune files it no longer ships/,
    );
});



test('pruneRetiredHookEntriesFromSettings warns and returns 0 when the host configuration file cannot be read', () => {
    const sandboxRoot = mkdtempSync(join(tmpdir(), 'cdev-unreadable-host-configuration-'));
    const unreadableConfigurationPath = join(sandboxRoot, 'hooks.json');
    mkdirSync(unreadableConfigurationPath);
    try {
        const { returnedValue, allWarnings } = captureWarnings(() => (
            pruneRetiredHookEntriesFromSettings(
                unreadableConfigurationPath,
                new Set([RETIRED_HOOK_RELATIVE_PATH]),
                sandboxClaudeHooksOwnership(sandboxRoot),
            )
        ));

        assert.equal(returnedValue, 0, 'an unreadable file removes no entry and ends the walk of that file');
        assert.equal(allWarnings.length, 1, 'the unreadable file is reported once');
        assert.match(allWarnings[0], /hooks\.json/, 'the warning names the file it left alone');
    } finally {
        rmSync(sandboxRoot, { recursive: true, force: true });
    }
});

const PSTACK_TEST_PACKAGE_ROOT = dirname(fileURLToPath(new URL('./install.mjs', import.meta.url)));
const PSTACK_TEST_INSTALLER_PATH = fileURLToPath(new URL('./install.mjs', import.meta.url));

test('a failed update preserves an existing skills lookup folder of links', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-install-pointer-'));
    try {
        writeFileSync(join(homeDirectory, '.gitconfig'), '');
        const environment = {
            ...process.env,
            LLM_SETTINGS_PROFILES_ROOT: undefined,
            HOME: homeDirectory,
            USERPROFILE: homeDirectory,
            CLAUDE_CONFIG_DIR: '',
            GIT_CONFIG_GLOBAL: join(homeDirectory, '.gitconfig'),
            CDE_INSTALL_PSTACK: '0',
            CDE_INSTALL_DEEPSTACK: '0',
            CDE_INSTALL_PELE: '0',
            CDE_INSTALL_USAGE_WRAPUP: '0',
            CDE_INSTALL_SUBAGENT_MODELS: '0',
            CDE_INSTALL_SECURITY_GUIDANCE: '0',
            CDE_INSTALL_IBELICK_SKILLS: '0',
            CDE_INSTALL_SESSION_STRIP: '0',
        };
        const argumentsForCoreInstall = [PSTACK_TEST_INSTALLER_PATH, '--only', 'core'];
        const firstRun = spawnSync(process.execPath, argumentsForCoreInstall, {
            encoding: 'utf8',
            env: environment,
        });
        assert.equal(firstRun.status, 0, firstRun.stdout + firstRun.stderr);
        const skillsLookupPath = join(homeDirectory, '.claude', 'skills');
        const skillLinkTargets = new Map(
            readdirSync(skillsLookupPath)
                .filter(eachName => lstatSync(join(skillsLookupPath, eachName)).isSymbolicLink())
                .map(eachName => [eachName, readlinkSync(join(skillsLookupPath, eachName))]),
        );
        assert.ok(skillLinkTargets.size > 0);

        const failedRun = spawnSync(process.execPath, argumentsForCoreInstall, {
            encoding: 'utf8',
            env: { ...environment, [INSTALL_FAULT_ENV]: FAULT_PHASES.AFTER_FILE_STAGING },
        });
        assert.notEqual(failedRun.status, 0, failedRun.stdout + failedRun.stderr);
        assert.equal(lstatSync(skillsLookupPath).isDirectory(), true);
        for (const [eachName, eachTarget] of skillLinkTargets) {
            assert.equal(readlinkSync(join(skillsLookupPath, eachName)), eachTarget);
        }
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

function writeRecordingHostCommand(directory, name, logPath) {
    mkdirSync(directory, { recursive: true });
    if (process.platform === 'win32') {
        const batchPath = join(directory, `${name}.cmd`);
        writeFileSync(batchPath, `@echo off\r\n>>"${logPath}" echo ${name} %*\r\n`);
        return batchPath;
    }
    const commandPath = join(directory, name);
    writeFileSync(
        commandPath,
        `#!/bin/sh\nprintf '%s %s\\n' "${name}" "$*" >> "${logPath}"\n`,
        { mode: 0o755 },
    );
    return commandPath;
}

function runPstackInstaller(homeDirectory, extraArguments, environmentOverrides = {}) {
    return execFileSync('node', [PSTACK_TEST_INSTALLER_PATH, ...extraArguments], {
        cwd: dirname(PSTACK_TEST_PACKAGE_ROOT),
        encoding: 'utf8',
        env: {
            ...process.env,
            LLM_SETTINGS_PROFILES_ROOT: undefined,
            HOME: homeDirectory,
            USERPROFILE: homeDirectory,
            CODEX_HOME: join(homeDirectory, '.codex'),
            CLAUDE_CONFIG_DIR: join(homeDirectory, '.claude'),
            GIT_CONFIG_GLOBAL: join(homeDirectory, '.gitconfig'),
            CDE_INSTALL_PSTACK: '1',
            CDE_INSTALL_DEEPSTACK: '0',
            CDE_INSTALL_PELE: '0',
            CDE_INSTALL_USAGE_WRAPUP: '0',
            CDE_INSTALL_SUBAGENT_MODELS: '0',
            CDE_INSTALL_SECURITY_GUIDANCE: '0',
            CDE_INSTALL_IBELICK_SKILLS: '0',
            CDE_INSTALL_SESSION_STRIP: '0',
            ...environmentOverrides,
        },
    });
}

function pstackPluginSandbox(t) {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-install-pstack-run-'));
    t.after(() => rmSync(homeDirectory, { recursive: true, force: true }));
    const commandLogPath = join(homeDirectory, 'host-commands.log');
    const commandDirectory = join(homeDirectory, 'host-commands');
    return {
        homeDirectory,
        commandLogPath,
        environment: {
            CDE_CLAUDE_EXECUTABLE: writeRecordingHostCommand(commandDirectory, 'claude', commandLogPath),
            CDE_CODEX_EXECUTABLE: writeRecordingHostCommand(commandDirectory, 'codex', commandLogPath),
        },
        recordedCommands() {
            if (!existsSync(commandLogPath)) return [];
            return readFileSync(commandLogPath, 'utf8')
                .split(/\r?\n/)
                .map(eachLine => eachLine.trim())
                .filter(Boolean);
        },
    };
}

test('a core install refreshes the managed Codex rule index', (t) => {
    const { homeDirectory, environment } = pstackPluginSandbox(t);
    const guidance = join(homeDirectory, '.codex', 'AGENTS.md');
    mkdirSync(dirname(guidance), { recursive: true });
    writeFileSync(guidance, 'Keep my notes\n<!-- claude-dev-env package guidance: start -->\nOld rules\n<!-- claude-dev-env package guidance: end -->\n');

    runPstackInstaller(homeDirectory, ['--only', 'core'], environment);

    const installed = readFileSync(guidance, 'utf8');
    assert.match(installed, /^Keep my notes\n/u);
    assert.match(installed, /File-scoped rules/u);
    assert.match(installed, /anti-corollary-tests\.md/u);
    assert.ok(!installed.includes('Old rules'));
});

const STALE_SKILL_LOAD_SENTENCE = 'Load the pstack:poteto-mode skill before your first tool call or reply: '
    + 'open its SKILL.md from your skills list and follow it. This binds every Codex agent, '
    + 'including a helper started with spawn_agent, whatever its task message says.';

function assertOmitsSkillLoadSentence(codexGuidance) {
    assert.equal(codexGuidance.includes(SKILL_LOAD_BLOCK_START), false);
    assert.equal(codexGuidance.includes(SKILL_LOAD_BLOCK_END), false);
    assert.equal(codexGuidance.includes('pstack:poteto-mode'), false);
    assert.equal(codexGuidance.includes(STALE_SKILL_LOAD_SENTENCE), false);
}

test('a full install adds the pstack marketplace and plugin on both hosts', t => {
    const sandbox = pstackPluginSandbox(t);

    const installerOutput = runPstackInstaller(sandbox.homeDirectory, [], sandbox.environment);

    assert.deepEqual(sandbox.recordedCommands(), [
        'claude plugin marketplace add jl-cmd-projects/pstack-claude',
        'claude plugin marketplace update pstack-claude',
        'claude plugin install pstack@pstack-claude --scope user',
        'claude plugin update pstack@pstack-claude --scope user',
        'codex plugin remove pstack@pstack-claude',
        'codex plugin marketplace remove pstack-claude',
        'codex plugin marketplace add jl-cmd-projects/pstack-claude',
        'codex plugin add pstack@pstack-claude',
    ]);
    assert.match(installerOutput, /Pstack \(claude\): installed/);
    assert.match(installerOutput, /Pstack \(codex\): installed/);
    const codexHome = join(sandbox.homeDirectory, '.codex');
    const sheet = readFileSync(join(codexHome, 'pstack-models.md'), 'utf8');
    const agents = readFileSync(join(codexHome, 'AGENTS.md'), 'utf8');
    assert.match(sheet, /^session hook: on$/m);
    assert.match(agents, /^# pstack model configuration\n/);
    assert.match(agents, /^feature, refactoring: gpt-6\.2-sol$/m);
    assert.doesNotMatch(agents, /^session hook:/m);
    assertOmitsSkillLoadSentence(agents);
    const manifestPath = join(sandbox.homeDirectory, '.claude', '.claude-dev-env-manifest.json');
    const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
    assert.equal(manifest.files.includes(join(codexHome, 'pstack-models.md')), false);
    assert.equal(manifest.files.includes(join(codexHome, 'AGENTS.md')), false);
});

test('a full install adds DeepStack for Claude, Codex, and Cursor', t => {
    const sandbox = pstackPluginSandbox(t);
    const sourceDirectory = join(sandbox.homeDirectory, 'deepstack-source');
    mkdirSync(join(sourceDirectory, 'skills', 'deepstack-mode'), { recursive: true });
    mkdirSync(join(sourceDirectory, 'hooks'), { recursive: true });
    writeFileSync(join(sourceDirectory, 'skills', 'deepstack-mode', 'SKILL.md'), 'DeepStack intake\n');
    writeFileSync(join(sourceDirectory, 'hooks', 'session-start.sh'), '#!/bin/sh\n', { mode: 0o755 });

    const installerOutput = runPstackInstaller(sandbox.homeDirectory, [], {
        ...sandbox.environment,
        CDE_INSTALL_PSTACK: '0',
        CDE_INSTALL_DEEPSTACK: '1',
        CDE_INSTALL_PELE: '0',
        CDE_DEEPSTACK_SOURCE: sourceDirectory,
    });

    assert.deepEqual(sandbox.recordedCommands(), [
        'claude plugin marketplace add jl-cmd-projects/DeepStack',
        'claude plugin marketplace update DeepStack',
        'claude plugin install deepstack@DeepStack --scope user',
        'claude plugin update deepstack@DeepStack --scope user',
        'codex plugin remove deepstack@DeepStack',
        'codex plugin marketplace remove DeepStack',
        'codex plugin marketplace add jl-cmd-projects/DeepStack',
        'codex plugin add deepstack@DeepStack',
    ]);
    assert.match(installerOutput, /DeepStack \(claude\): installed/);
    assert.match(installerOutput, /DeepStack \(codex\): installed/);
    assert.match(installerOutput, /DeepStack \(cursor\): installed/);
    const cursorPlugin = join(sandbox.homeDirectory, '.cursor', 'plugins', 'deepstack');
    assert.equal(
        readFileSync(join(cursorPlugin, 'skills', 'deepstack-mode', 'SKILL.md'), 'utf8'),
        'DeepStack intake\n',
    );
    const hooks = JSON.parse(readFileSync(join(sandbox.homeDirectory, '.cursor', 'hooks.json'), 'utf8'));
    assert.equal(hooks.version, 1);
    assert.deepEqual(
        hooks.hooks.sessionStart.filter(entry => entry.command.includes('session-start.sh')).length,
        1,
    );
    assert.equal(JSON.stringify(hooks).includes('deepen_first_prompt.py'), false, 'no retired first-task hook');
    assert.equal(JSON.stringify(hooks).includes('"hooks":[{'), false, 'no Claude-style group entries');
    const sheet = readFileSync(join(sandbox.homeDirectory, '.codex', 'deepstack-models.md'), 'utf8');
    assert.match(sheet, /^session hook: on$/m);
});

test('a repeat install preserves Codex pstack configuration', t => {
    const sandbox = pstackPluginSandbox(t);
    const codexHome = join(sandbox.homeDirectory, '.codex');
    runPstackInstaller(sandbox.homeDirectory, [], sandbox.environment);
    writeFileSync(
        join(codexHome, 'AGENTS.md'),
        `${SKILL_LOAD_BLOCK_START}\n${STALE_SKILL_LOAD_SENTENCE}\n${SKILL_LOAD_BLOCK_END}\nCustom Codex guidance\n`
        + `${DEEPEN_GUIDANCE_BLOCK_START}\nDeepen the first interactive user task.\n${DEEPEN_GUIDANCE_BLOCK_END}\n`,
    );
    writeFileSync(join(codexHome, 'pstack-models.md'), 'session hook: off\n');

    runPstackInstaller(sandbox.homeDirectory, [], sandbox.environment);

    const codexGuidance = readFileSync(join(codexHome, 'AGENTS.md'), 'utf8');
    assert.ok(codexGuidance.startsWith('Custom Codex guidance\n'));
    assertOmitsSkillLoadSentence(codexGuidance);
    assert.ok(codexGuidance.includes(QUESTION_PRESENTATION_BLOCK_START));
    assert.equal(codexGuidance.includes(DEEPEN_GUIDANCE_BLOCK_START), false);
    assert.equal(readFileSync(join(codexHome, 'pstack-models.md'), 'utf8'), 'session hook: off\n');
});

test('a Codex guidance link to the retired Claude copy becomes a file Codex can read', t => {
    const sandbox = pstackPluginSandbox(t);
    const codexHome = join(sandbox.homeDirectory, '.codex');
    const codexAgentsPath = join(codexHome, 'AGENTS.md');
    mkdirSync(codexHome, { recursive: true });
    symlinkSync(join(sandbox.homeDirectory, '.claude', 'AGENTS.md'), codexAgentsPath);

    runPstackInstaller(sandbox.homeDirectory, [], sandbox.environment);

    const packageGuidance = readFileSync(
        join(dirname(fileURLToPath(import.meta.url)), '..', 'AGENTS.md'),
        'utf8',
    );
    assert.equal(lstatSync(codexAgentsPath).isSymbolicLink(), false);
    const codexGuidance = readFileSync(codexAgentsPath, 'utf8');
    assertOmitsSkillLoadSentence(codexGuidance);
    assert.ok(codexGuidance.includes(packageGuidance));
});

test('an absent host command is reported and leaves the other host installed', t => {
    const sandbox = pstackPluginSandbox(t);

    const installerOutput = runPstackInstaller(sandbox.homeDirectory, [], {
        ...sandbox.environment,
        CDE_CODEX_EXECUTABLE: join(sandbox.homeDirectory, 'host-commands', 'absent-codex-command'),
    });

    assert.match(installerOutput, /Pstack \(claude\): installed/);
    assert.match(
        installerOutput,
        /Pstack \(codex\): (skipped|failed)/,
        'the absent host is reported either way, and the two unit tests pin which signal maps to skipped',
    );
    assert.doesNotMatch(installerOutput, /Pstack \(codex\): installed/);
    assert.deepEqual(
        sandbox.recordedCommands().filter(eachCommand => eachCommand.startsWith('codex')),
        [],
    );
    assert.equal(existsSync(join(sandbox.homeDirectory, '.codex', 'pstack-models.md')), false);
    assert.match(
        readFileSync(join(sandbox.homeDirectory, '.codex', 'AGENTS.md'), 'utf8'),
        /<!-- claude-dev-env question presentation: start -->/,
    );
});

test('--no-pstack skips the plugin and delivers Codex question guidance', t => {
    const sandbox = pstackPluginSandbox(t);

    const installerOutput = runPstackInstaller(
        sandbox.homeDirectory, ['--no-pstack'], sandbox.environment,
    );

    assert.deepEqual(sandbox.recordedCommands(), []);
    assert.doesNotMatch(installerOutput, /Pstack \(/);
    assert.equal(existsSync(join(sandbox.homeDirectory, '.codex', 'pstack-models.md')), false);
    assert.match(
        readFileSync(join(sandbox.homeDirectory, '.codex', 'AGENTS.md'), 'utf8'),
        /<!-- claude-dev-env question presentation: start -->/,
    );
});

const PSTACK_TEST_PACKAGE_GUIDANCE = readFileSync(
    join(dirname(fileURLToPath(import.meta.url)), '..', 'AGENTS.md'),
    'utf8',
);

function assertHoldsPackageGuidance(codexGuidance) {
    assert.ok(codexGuidance.includes(`${PACKAGE_GUIDANCE_BLOCK_START}\n${PSTACK_TEST_PACKAGE_GUIDANCE}`));
    assert.ok(codexGuidance.includes(PACKAGE_GUIDANCE_BLOCK_END));
}

test('a fresh full install writes the package guidance into Codex AGENTS.md', t => {
    const sandbox = pstackPluginSandbox(t);

    runPstackInstaller(sandbox.homeDirectory, [], sandbox.environment);

    const codexGuidance = readFileSync(join(sandbox.homeDirectory, '.codex', 'AGENTS.md'), 'utf8');
    assertHoldsPackageGuidance(codexGuidance);
    assertOmitsSkillLoadSentence(codexGuidance);
    assert.ok(codexGuidance.includes(QUESTION_PRESENTATION_BLOCK_START));
    assert.equal(codexGuidance.includes(DEEPEN_GUIDANCE_BLOCK_START), false);
});

test('--no-pstack writes package and question guidance without the skill-load block', t => {
    const sandbox = pstackPluginSandbox(t);

    runPstackInstaller(sandbox.homeDirectory, ['--no-pstack'], sandbox.environment);

    assert.deepEqual(
        sandbox.recordedCommands().filter(eachCommand => eachCommand.startsWith('codex plugin')),
        [],
    );
    const codexGuidance = readFileSync(join(sandbox.homeDirectory, '.codex', 'AGENTS.md'), 'utf8');
    assertHoldsPackageGuidance(codexGuidance);
    assert.ok(codexGuidance.includes(QUESTION_PRESENTATION_BLOCK_START));
    assert.equal(codexGuidance.includes(SKILL_LOAD_BLOCK_START), false);
});

test('--no-pstack replaces an outdated package block and keeps the text around it', t => {
    const sandbox = pstackPluginSandbox(t);
    const codexHome = join(sandbox.homeDirectory, '.codex');
    mkdirSync(codexHome, { recursive: true });
    writeFileSync(
        join(codexHome, 'AGENTS.md'),
        `My notes\n${PACKAGE_GUIDANCE_BLOCK_START}\nOld guidance\n${PACKAGE_GUIDANCE_BLOCK_END}\nMore notes\n`,
    );

    runPstackInstaller(sandbox.homeDirectory, ['--no-pstack'], sandbox.environment);

    const codexGuidance = readFileSync(join(codexHome, 'AGENTS.md'), 'utf8');
    assert.ok(codexGuidance.startsWith(`My notes\n${PACKAGE_GUIDANCE_BLOCK_START}\n${PSTACK_TEST_PACKAGE_GUIDANCE}`));
    assert.ok(codexGuidance.includes(`${PACKAGE_GUIDANCE_BLOCK_END}\nMore notes\n`));
    assert.equal(codexGuidance.includes('Old guidance'), false);
    assert.equal(codexGuidance.includes(SKILL_LOAD_BLOCK_START), false);
});

for (const linkTargetDirectory of ['.claude', '.agents']) {
    test(`--no-pstack turns a Codex link to the ${linkTargetDirectory} package guidance into a file`, t => {
        const sandbox = pstackPluginSandbox(t);
        const codexHome = join(sandbox.homeDirectory, '.codex');
        const codexAgentsPath = join(codexHome, 'AGENTS.md');
        mkdirSync(codexHome, { recursive: true });
        symlinkSync(join(sandbox.homeDirectory, linkTargetDirectory, 'AGENTS.md'), codexAgentsPath);

        runPstackInstaller(sandbox.homeDirectory, ['--no-pstack'], sandbox.environment);

        assert.equal(lstatSync(codexAgentsPath).isSymbolicLink(), false);
        const codexGuidance = readFileSync(codexAgentsPath, 'utf8');
        assertHoldsPackageGuidance(codexGuidance);
        assert.ok(codexGuidance.includes(QUESTION_PRESENTATION_BLOCK_START));
        assert.equal(codexGuidance.includes(SKILL_LOAD_BLOCK_START), false);
    });
}

test('--no-pstack leaves a Codex link to a file the package does not own unchanged', t => {
    const sandbox = pstackPluginSandbox(t);
    const codexHome = join(sandbox.homeDirectory, '.codex');
    const codexAgentsPath = join(codexHome, 'AGENTS.md');
    const ownGuidancePath = join(sandbox.homeDirectory, 'notes', 'codex.md');
    mkdirSync(codexHome, { recursive: true });
    mkdirSync(dirname(ownGuidancePath), { recursive: true });
    writeFileSync(ownGuidancePath, 'My own Codex notes\n');
    symlinkSync(ownGuidancePath, codexAgentsPath);

    runPstackInstaller(sandbox.homeDirectory, ['--no-pstack'], sandbox.environment);

    assert.equal(lstatSync(codexAgentsPath).isSymbolicLink(), true);
    assert.equal(readFileSync(ownGuidancePath, 'utf8'), 'My own Codex notes\n');
});

test('a pstack install after a --no-pstack install seeds the Codex model sheet', t => {
    const sandbox = pstackPluginSandbox(t);
    const codexHome = join(sandbox.homeDirectory, '.codex');
    runPstackInstaller(sandbox.homeDirectory, ['--no-pstack'], sandbox.environment);

    runPstackInstaller(sandbox.homeDirectory, [], sandbox.environment);

    assert.match(readFileSync(join(codexHome, 'pstack-models.md'), 'utf8'), /^session hook: on$/m);
    const codexGuidance = readFileSync(join(codexHome, 'AGENTS.md'), 'utf8');
    assert.match(codexGuidance, /^feature, refactoring: gpt-6\.2-sol$/m);
    assertOmitsSkillLoadSentence(codexGuidance);
    assertHoldsPackageGuidance(codexGuidance);
    assert.ok(codexGuidance.includes(QUESTION_PRESENTATION_BLOCK_START));
    assert.equal(codexGuidance.includes(DEEPEN_GUIDANCE_BLOCK_START), false);
});

const USAGE_WRAPUP_CLAUDE_COMMANDS = Object.freeze([
    'claude plugin marketplace add jl-cmd-projects/mod-deck',
    'claude plugin marketplace update mod-deck',
    'claude plugin install drawer-core@mod-deck --scope user',
    'claude plugin install usage-wrapup@mod-deck --scope user',
    'claude plugin update drawer-core@mod-deck --scope user',
    'claude plugin update usage-wrapup@mod-deck --scope user',
]);

function usageWrapupCommands(allRecordedCommands) {
    return allRecordedCommands.filter(eachCommand => eachCommand.includes('mod-deck') || eachCommand.includes('claude-mods-framework'));
}

test('a full install adds the mods framework marketplace and installs usage-wrapup with drawer-core on Claude only', t => {
    const sandbox = pstackPluginSandbox(t);

    const installerOutput = runPstackInstaller(sandbox.homeDirectory, [], {
        ...sandbox.environment,
        CDE_INSTALL_USAGE_WRAPUP: '1',
    });

    assert.deepEqual(usageWrapupCommands(sandbox.recordedCommands()), USAGE_WRAPUP_CLAUDE_COMMANDS);
    assert.match(installerOutput, /Usage-wrapup \(claude\): installed/);
    assert.doesNotMatch(installerOutput, /Usage-wrapup \(codex\)/);
    assert.match(installerOutput, /Pstack \(claude\): installed/);
});

for (const [caseName, extraArguments, environmentOverrides] of [
    ['--no-usage-wrapup', ['--no-usage-wrapup'], { CDE_INSTALL_USAGE_WRAPUP: '1' }],
    ['CDE_INSTALL_USAGE_WRAPUP=0', [], { CDE_INSTALL_USAGE_WRAPUP: '0' }],
    ['an --only run', ['--only', 'core'], { CDE_INSTALL_USAGE_WRAPUP: '1' }],
]) {
    test(`${caseName} skips usage-wrapup`, t => {
        const sandbox = pstackPluginSandbox(t);

        const installerOutput = runPstackInstaller(sandbox.homeDirectory, extraArguments, {
            ...sandbox.environment,
            ...environmentOverrides,
        });

        assert.deepEqual(usageWrapupCommands(sandbox.recordedCommands()), []);
        assert.doesNotMatch(installerOutput, /Usage-wrapup \(/);
    });
}

test('a failing usage-wrapup command is reported and the install still succeeds', t => {
    const sandbox = pstackPluginSandbox(t);
    const failingCommandPath = join(
        sandbox.homeDirectory,
        process.platform === 'win32' ? 'failing-claude.cmd' : 'failing-claude',
    );
    writeFileSync(
        failingCommandPath,
        process.platform === 'win32'
            ? '@echo off\r\necho marketplace unreachable 1>&2\r\nexit /b 1\r\n'
            : '#!/bin/sh\necho marketplace unreachable >&2\nexit 1\n',
        { mode: 0o755 },
    );

    const installerOutput = runPstackInstaller(sandbox.homeDirectory, ['--no-pstack'], {
        ...sandbox.environment,
        CDE_CLAUDE_EXECUTABLE: failingCommandPath,
        CDE_INSTALL_USAGE_WRAPUP: '1',
    });

    assert.match(installerOutput, /Usage-wrapup \(claude\): failed .*marketplace unreachable/);
    assert.ok(existsSync(join(sandbox.homeDirectory, '.claude', '.claude-dev-env-manifest.json')));
});

test('the help output names the usage-wrapup opt-out beside the pstack one', () => {
    const helpRun = spawnSync(process.execPath, [PSTACK_TEST_INSTALLER_PATH, '--help'], {
        encoding: 'utf8',
        env: { ...process.env, CLAUDE_CONFIG_DIR: undefined, LLM_SETTINGS_PROFILES_ROOT: undefined },
    });

    assert.equal(helpRun.status, 0, helpRun.stderr);
    assert.match(helpRun.stdout, /--no-pstack .*\n.*--no-deepstack .*CDE_INSTALL_DEEPSTACK=0.*\n.*--no-usage-wrapup .*CDE_INSTALL_USAGE_WRAPUP=0/);
    assert.match(helpRun.stdout, /--no-security-guidance .*\n.*--no-pele .*CDE_INSTALL_PELE=0/);
    assert.doesNotMatch(helpRun.stdout, /--no-deepen-first-prompt/);
});

const MODS_FRAMEWORK_PLUGIN_CLAUDE_COMMANDS = Object.freeze([
    'claude plugin marketplace add jl-cmd-projects/mod-deck',
    'claude plugin marketplace update mod-deck',
    'claude plugin install drawer-core@mod-deck --scope user',
    'claude plugin install usage-wrapup@mod-deck --scope user',
    'claude plugin install subagent-models@mod-deck --scope user',
    'claude plugin update drawer-core@mod-deck --scope user',
    'claude plugin update usage-wrapup@mod-deck --scope user',
    'claude plugin update subagent-models@mod-deck --scope user',
]);

test('should install drawer-core and subagent-models beside usage-wrapup with one marketplace add on a full install', t => {
    const sandbox = pstackPluginSandbox(t);

    const installerOutput = runPstackInstaller(sandbox.homeDirectory, ['--no-pstack'], {
        ...sandbox.environment,
        CDE_INSTALL_USAGE_WRAPUP: '1',
        CDE_INSTALL_SUBAGENT_MODELS: '1',
    });

    assert.deepEqual(usageWrapupCommands(sandbox.recordedCommands()), MODS_FRAMEWORK_PLUGIN_CLAUDE_COMMANDS);
    assert.match(installerOutput, /Usage-wrapup \(claude\): installed/);
    assert.match(installerOutput, /Subagent-models \(claude\): installed/);
    assert.match(installerOutput, /Drawer-core \(claude\): installed/);
    assert.doesNotMatch(installerOutput, /Deepen-first-prompt \(/);
});

for (const [caseName, extraArguments, environmentOverrides] of [
    ['--no-subagent-models', ['--no-subagent-models'], { CDE_INSTALL_SUBAGENT_MODELS: '1' }],
    ['CDE_INSTALL_SUBAGENT_MODELS=0', [], { CDE_INSTALL_SUBAGENT_MODELS: '0' }],
    ['an --only run', ['--only', 'core'], { CDE_INSTALL_SUBAGENT_MODELS: '1' }],
]) {
    test(`should skip subagent-models on ${caseName}`, t => {
        const sandbox = pstackPluginSandbox(t);

        const installerOutput = runPstackInstaller(sandbox.homeDirectory, extraArguments, {
            ...sandbox.environment,
            ...environmentOverrides,
        });

        assert.equal(
            sandbox.recordedCommands().some(eachCommand => eachCommand.includes('subagent-models') || eachCommand.includes('drawer-core')),
            false,
        );
        assert.doesNotMatch(installerOutput, /Subagent-models \(|Drawer-core \(/);
    });
}

test('a full install adds the session strip from this repository marketplace', t => {
    const sandbox = pstackPluginSandbox(t);

    const installerOutput = runPstackInstaller(sandbox.homeDirectory, ['--no-pstack'], {
        ...sandbox.environment,
        CDE_INSTALL_SESSION_STRIP: '1',
    });

    assert.deepEqual(sandbox.recordedCommands(), [
        'claude plugin marketplace add jl-cmd-projects/claude-dev-env',
        'claude plugin marketplace update claude-dev-env',
        'claude plugin install session-strip@claude-dev-env --scope user',
        'claude plugin update session-strip@claude-dev-env --scope user',
    ]);
    assert.match(installerOutput, /Session-strip \(claude\): installed/);
});

test('should install security-guidance from the official marketplace on a full install', t => {
    const sandbox = pstackPluginSandbox(t);

    const installerOutput = runPstackInstaller(sandbox.homeDirectory, ['--no-pstack'], {
        ...sandbox.environment,
        CDE_INSTALL_SECURITY_GUIDANCE: '1',
    });

    assert.deepEqual(sandbox.recordedCommands(), [
        'claude plugin marketplace add anthropics/claude-plugins-official',
        'claude plugin marketplace update claude-plugins-official',
        'claude plugin install security-guidance@claude-plugins-official --scope user',
        'claude plugin update security-guidance@claude-plugins-official --scope user',
    ]);
    assert.match(installerOutput, /Security-guidance \(claude\): installed/);
});

for (const [caseName, extraArguments, environmentOverrides] of [
    ['--no-security-guidance', ['--no-security-guidance'], { CDE_INSTALL_SECURITY_GUIDANCE: '1' }],
    ['CDE_INSTALL_SECURITY_GUIDANCE=0', [], { CDE_INSTALL_SECURITY_GUIDANCE: '0' }],
    ['an --only run', ['--only', 'core'], { CDE_INSTALL_SECURITY_GUIDANCE: '1' }],
]) {
    test(`should skip security-guidance on ${caseName}`, t => {
        const sandbox = pstackPluginSandbox(t);

        const installerOutput = runPstackInstaller(sandbox.homeDirectory, extraArguments, {
            ...sandbox.environment,
            ...environmentOverrides,
        });

        assert.equal(
            sandbox.recordedCommands().some(eachCommand => eachCommand.includes('security-guidance')),
            false,
        );
        assert.doesNotMatch(installerOutput, /Security-guidance \(/);
    });
}

test('should name the security-guidance opt-out in the help output', () => {
    const helpRun = spawnSync(process.execPath, [PSTACK_TEST_INSTALLER_PATH, '--help'], {
        encoding: 'utf8',
        env: process.env,
    });

    assert.equal(helpRun.status, 0, helpRun.stderr);
    assert.match(helpRun.stdout, /--no-security-guidance .*CDE_INSTALL_SECURITY_GUIDANCE=0/);
});

test('should install ibelick-skills for Claude and Codex on a full install', t => {
    const sandbox = pstackPluginSandbox(t);

    const installerOutput = runPstackInstaller(sandbox.homeDirectory, ['--no-pstack'], {
        ...sandbox.environment,
        CDE_INSTALL_IBELICK_SKILLS: '1',
    });

    assert.deepEqual(sandbox.recordedCommands(), [
        'claude plugin marketplace add jl-cmd-projects/ibelick-skills',
        'claude plugin marketplace update ibelick-skills',
        'claude plugin install ibelick-skills@ibelick-skills --scope user',
        'claude plugin update ibelick-skills@ibelick-skills --scope user',
        'codex plugin remove ibelick-skills@ibelick-skills',
        'codex plugin marketplace remove ibelick-skills',
        'codex plugin marketplace add jl-cmd-projects/ibelick-skills',
        'codex plugin add ibelick-skills@ibelick-skills',
    ]);
    assert.match(installerOutput, /Ibelick-skills \(claude\): installed/);
    assert.match(installerOutput, /Ibelick-skills \(codex\): installed/);
});

for (const [caseName, extraArguments, environmentOverrides] of [
    ['--no-ibelick-skills', ['--no-ibelick-skills'], { CDE_INSTALL_IBELICK_SKILLS: '1' }],
    ['CDE_INSTALL_IBELICK_SKILLS=0', [], { CDE_INSTALL_IBELICK_SKILLS: '0' }],
    ['an --only run', ['--only', 'core'], { CDE_INSTALL_IBELICK_SKILLS: '1' }],
]) {
    test(`should skip ibelick-skills on ${caseName}`, t => {
        const sandbox = pstackPluginSandbox(t);

        const installerOutput = runPstackInstaller(sandbox.homeDirectory, extraArguments, {
            ...sandbox.environment,
            ...environmentOverrides,
        });

        assert.equal(
            sandbox.recordedCommands().some(eachCommand => eachCommand.includes('ibelick-skills')),
            false,
        );
        assert.doesNotMatch(installerOutput, /Ibelick-skills \(/);
    });
}

test('should name the ibelick-skills opt-out in the help output', () => {
    const helpRun = spawnSync(process.execPath, [PSTACK_TEST_INSTALLER_PATH, '--help'], {
        encoding: 'utf8',
        env: process.env,
    });

    assert.equal(helpRun.status, 0, helpRun.stderr);
    assert.match(helpRun.stdout, /--no-ibelick-skills .*CDE_INSTALL_IBELICK_SKILLS=0/);
});

test('should name the subagent-models opt-out in the help output', () => {
    const helpRun = spawnSync(process.execPath, [PSTACK_TEST_INSTALLER_PATH, '--help'], {
        encoding: 'utf8',
        env: process.env,
    });

    assert.equal(helpRun.status, 0, helpRun.stderr);
    assert.match(helpRun.stdout, /--no-subagent-models .*CDE_INSTALL_SUBAGENT_MODELS=0/);
});

function continuityCommandCount(configurationPath) {
    if (!existsSync(configurationPath)) return 0;
    const configuration = JSON.parse(readFileSync(configurationPath, 'utf8'));
    const allCommands = Object.values(configuration.hooks || {})
        .flat()
        .flatMap(entry => (entry.hooks ? entry.hooks.map(eachHook => eachHook.command) : [entry.command]));
    return allCommands.filter(
        eachCommand => typeof eachCommand === 'string'
            && eachCommand.includes('session-continuity/continuity.mjs'),
    ).length;
}

test('a full install removes the retired pstack pointers and release store', t => {
    const sandbox = pstackPluginSandbox(t);
    const managedRoot = join(sandbox.homeDirectory, '.claude');
    const agentsSkillsRoot = join(sandbox.homeDirectory, '.agents', 'skills');
    const releaseSkillsRoot = join(managedRoot, 'pstack', 'releases', 'abc123', 'runtime', 'pstack', 'skills');
    mkdirSync(join(releaseSkillsRoot, 'poteto-mode'), { recursive: true });
    mkdirSync(join(managedRoot, 'skills'), { recursive: true });
    mkdirSync(agentsSkillsRoot, { recursive: true });
    const allPointerPaths = [
        join(managedRoot, 'skills', 'pstack'),
        join(agentsSkillsRoot, 'pstack'),
    ];
    for (const pointerPath of allPointerPaths) {
        symlinkSync(releaseSkillsRoot, pointerPath, 'dir');
    }

    const installerOutput = runPstackInstaller(sandbox.homeDirectory, [], sandbox.environment);

    for (const pointerPath of allPointerPaths) {
        assert.equal(
            existsSync(pointerPath),
            false,
            `the install removes ${pointerPath}, which Claude Code would load as a second pstack plugin`,
        );
    }
    assert.equal(existsSync(join(managedRoot, 'pstack')), false);
    assert.match(installerOutput, /Pstack: retired release store removed/);
});

test('a full install clears a retired session-continuity registration from every host', t => {
    const sandbox = pstackPluginSandbox(t);
    const companionCommand = 'node "/stale/.agents/skills/session-continuity/continuity.mjs" hook claude';
    const allConfigurationPaths = [
        join(sandbox.homeDirectory, '.claude', 'settings.json'),
        join(sandbox.homeDirectory, '.codex', 'hooks.json'),
        join(sandbox.homeDirectory, '.cursor', 'hooks.json'),
    ];
    for (const configurationPath of allConfigurationPaths) {
        mkdirSync(dirname(configurationPath), { recursive: true });
        writeFileSync(configurationPath, JSON.stringify({
            hooks: {
                SessionStart: [{ hooks: [{ type: 'command', command: companionCommand }] }],
            },
        }, null, 2) + '\n');
    }

    runPstackInstaller(sandbox.homeDirectory, [], sandbox.environment);

    for (const configurationPath of allConfigurationPaths) {
        assert.equal(
            continuityCommandCount(configurationPath),
            0,
            `the install leaves no registration in ${configurationPath} pointing at a removed script`,
        );
    }
});

test('a full install removes a whole-event native dispatcher registration and runs each Stop gate once', t => {
    const sandbox = pstackPluginSandbox(t);
    const settingsPath = join(sandbox.homeDirectory, '.claude', 'settings.json');
    const dispatchCommand = `${join(sandbox.homeDirectory, '.claude', 'bin', 'cde-hooks.exe').replaceAll('\\', '/')} claude Stop`;
    mkdirSync(dirname(settingsPath), { recursive: true });
    writeFileSync(settingsPath, JSON.stringify({
        hooks: {
            Stop: [{ matcher: '*', hooks: [{ type: 'command', command: dispatchCommand, timeout: 120 }] }],
        },
    }, null, 2) + '\n');

    const installerOutput = runPstackInstaller(sandbox.homeDirectory, [], sandbox.environment);

    const settings = JSON.parse(readFileSync(settingsPath, 'utf8'));
    const allStopCommands = settings.hooks.Stop.flatMap(eachGroup => eachGroup.hooks.map(eachHook => eachHook.command));
    assert.deepEqual(allStopCommands.filter(eachCommand => eachCommand.includes('cde-hooks')), []);
    assert.equal(allStopCommands.filter(eachCommand => eachCommand.includes('open_tasks_stop_gate.py')).length, 1);
    assert.match(installerOutput, /Native dispatcher: 1 duplicate hook registration\(s\) removed/);
});

test('one full install removes a Codex dispatcher registration and leaves each Codex Stop gate once', t => {
    const sandbox = pstackPluginSandbox(t);
    const codexHooksPath = join(sandbox.homeDirectory, '.codex', 'hooks.json');
    mkdirSync(dirname(codexHooksPath), { recursive: true });
    writeFileSync(codexHooksPath, JSON.stringify({
        hooks: {
            Stop: [
                { hooks: [{ type: 'command', command: '/stale/bin/cde-hooks codex Stop', timeout: 120 }] },
            ],
        },
    }, null, 2) + '\n');

    runPstackInstaller(sandbox.homeDirectory, [], sandbox.environment);

    const codexHooks = JSON.parse(readFileSync(codexHooksPath, 'utf8'));
    const allStopCommands = codexHooks.hooks.Stop.flatMap(eachGroup => eachGroup.hooks.map(eachHook => eachHook.command));
    assert.deepEqual(allStopCommands.filter(eachCommand => eachCommand.includes('cde-hooks')), []);
    assert.equal(allStopCommands.filter(eachCommand => eachCommand.includes('open_tasks_stop_gate.py')).length, 1);
});

test('should install over an empty settings.json and leave a settings object', t => {
    const sandbox = pstackPluginSandbox(t);
    const settingsPath = join(sandbox.homeDirectory, '.claude', 'settings.json');
    mkdirSync(dirname(settingsPath), { recursive: true });
    writeFileSync(settingsPath, '');

    runPstackInstaller(sandbox.homeDirectory, [], sandbox.environment);

    const settings = JSON.parse(readFileSync(settingsPath, 'utf8'));
    assert.equal(typeof settings.hooks, 'object');
});

test('should refuse a settings.json that holds malformed JSON and leave it unchanged', t => {
    const sandbox = pstackPluginSandbox(t);
    const settingsPath = join(sandbox.homeDirectory, '.claude', 'settings.json');
    mkdirSync(dirname(settingsPath), { recursive: true });
    writeFileSync(settingsPath, '{ "hooks": ');

    assert.throws(
        () => runPstackInstaller(sandbox.homeDirectory, [], sandbox.environment),
        error => error.status === 1,
    );
    assert.equal(readFileSync(settingsPath, 'utf8'), '{ "hooks": ');
});

function installWithGlobalPrefix(context, globalPrefix) {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cde-action-needed-'));
    context.after(() => rmSync(homeDirectory, { recursive: true, force: true }));
    return spawnSync(process.execPath, [join(dirname(fileURLToPath(import.meta.url)), 'install.mjs')], {
        cwd: dirname(dirname(fileURLToPath(import.meta.url))),
        encoding: 'utf8',
        env: {
            ...process.env,
            CLAUDE_CONFIG_DIR: undefined,
            LLM_SETTINGS_PROFILES_ROOT: undefined,
            CLAUDE_DEV_ENV_INSTALL_FAULT: undefined,
            CDE_INSTALL_PSTACK: '0',
            CDE_INSTALL_DEEPSTACK: '0',
            CDE_INSTALL_PELE: '0',
            CDE_INSTALL_USAGE_WRAPUP: '0',
            CDE_INSTALL_SUBAGENT_MODELS: '0',
            CDE_INSTALL_SECURITY_GUIDANCE: '0',
            CDE_INSTALL_IBELICK_SKILLS: '0',
            CDE_INSTALL_SESSION_STRIP: '0',
            HOME: homeDirectory,
            USERPROFILE: homeDirectory,
            APPDATA: join(homeDirectory, 'AppData', 'Roaming'),
            CODEX_HOME: join(homeDirectory, '.codex'),
            GIT_CONFIG_GLOBAL: join(homeDirectory, '.gitconfig'),
            TEMP: homeDirectory,
            TMP: homeDirectory,
            npm_config_prefix: undefined,
            npm_config_global_prefix: globalPrefix ?? join(homeDirectory, 'no-global-prefix'),
        },
    });
}

test('install ends with an Action needed block naming an older global copy that shadows npx', (context) => {
    const globalPrefix = mkdtempSync(join(tmpdir(), 'cde-global-prefix-'));
    context.after(() => rmSync(globalPrefix, { recursive: true, force: true }));
    const globalPackage = process.platform === 'win32'
        ? join(globalPrefix, 'node_modules', 'claude-dev-env')
        : join(globalPrefix, 'lib', 'node_modules', 'claude-dev-env');
    mkdirSync(globalPackage, { recursive: true });
    writeFileSync(join(globalPackage, 'package.json'), JSON.stringify({ name: 'claude-dev-env', version: '0.0.1' }));

    const result = installWithGlobalPrefix(context, globalPrefix);

    assert.equal(result.status, 0, result.stderr);
    const actionIndex = result.stderr.lastIndexOf('Action needed (1):');
    assert.ok(actionIndex >= 0, result.stderr);
    assert.match(result.stderr.slice(actionIndex), /claude-dev-env 0\.0\.1/);
    assert.match(result.stderr.slice(actionIndex), /npm uninstall -g claude-dev-env/);
});

test('install prints no Action needed block when every side step finished', (context) => {
    const result = installWithGlobalPrefix(context, null);

    assert.equal(result.status, 0, result.stderr);
    assert.equal(result.stderr.includes('Action needed'), false, result.stderr);
});

test('install adds the open tasks Stop gate to every profile with its own settings.json and removes an older closing question round entry, and uninstall removes the gate', (context) => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cde-profile-gate-install-'));
    context.after(() => rmSync(homeDirectory, { recursive: true, force: true }));
    const profileSettingsPath = join(homeDirectory, '.claude-profiles', 'prefs-only', 'settings.json');
    mkdirSync(dirname(profileSettingsPath), { recursive: true });
    const mainSettingsPath = join(homeDirectory, '.claude', 'settings.json');
    mkdirSync(dirname(mainSettingsPath), { recursive: true });
    const olderClosingRoundEntry = {
        type: 'command',
        command: `python3 ${join(homeDirectory, '.claude', 'hooks', 'blocking', 'closing_question_round_gate.py').replace(/\\/g, '/')}`,
        timeout: 10,
    };
    const olderStopHooks = { Stop: [{ hooks: [olderClosingRoundEntry] }] };
    writeFileSync(mainSettingsPath, JSON.stringify({ hooks: olderStopHooks }, null, 4));
    writeFileSync(profileSettingsPath, JSON.stringify({ outputStyle: 'plain', hooks: olderStopHooks }, null, 4));
    const runInstaller = (argumentsList) => spawnSync(process.execPath, [join(dirname(fileURLToPath(import.meta.url)), 'install.mjs'), ...argumentsList], {
        cwd: dirname(dirname(fileURLToPath(import.meta.url))),
        encoding: 'utf8',
        env: {
            ...process.env,
            CLAUDE_CONFIG_DIR: undefined,
            LLM_SETTINGS_PROFILES_ROOT: undefined,
            CLAUDE_DEV_ENV_INSTALL_FAULT: undefined,
            CDE_INSTALL_PSTACK: '0',
            CDE_INSTALL_DEEPSTACK: '0',
            CDE_INSTALL_PELE: '0',
            CDE_INSTALL_USAGE_WRAPUP: '0',
            CDE_INSTALL_SUBAGENT_MODELS: '0',
            CDE_INSTALL_SECURITY_GUIDANCE: '0',
            CDE_INSTALL_IBELICK_SKILLS: '0',
            CDE_INSTALL_SESSION_STRIP: '0',
            HOME: homeDirectory,
            USERPROFILE: homeDirectory,
            CODEX_HOME: join(homeDirectory, '.codex'),
            GIT_CONFIG_GLOBAL: join(homeDirectory, '.gitconfig'),
            TEMP: homeDirectory,
            TMP: homeDirectory,
        },
    });
    const stopCommands = (settingsPath) => (JSON.parse(readFileSync(settingsPath, 'utf8')).hooks?.Stop ?? [])
        .flatMap((eachGroup) => eachGroup.hooks.map((eachHook) => eachHook.command));
    const profileStopCommands = () => stopCommands(profileSettingsPath);

    const installation = runInstaller([]);
    assert.equal(installation.status, 0, installation.stderr);
    assert.deepEqual(
        profileStopCommands().map((eachCommand) => eachCommand.replace(/\\/g, '/').split('/').pop()),
        ['open_tasks_stop_gate.py'],
    );
    assert.equal(
        stopCommands(mainSettingsPath).some((eachCommand) => eachCommand.includes('closing_question_round_gate.py')),
        false,
    );
    assert.ok(installation.stdout.includes(`Profile settings: Stop gates added to ${profileSettingsPath}`), installation.stdout);

    const uninstallation = runInstaller(['--uninstall']);
    assert.equal(uninstallation.status, 0, uninstallation.stderr);
    assert.deepEqual(JSON.parse(readFileSync(profileSettingsPath, 'utf8')), { outputStyle: 'plain' });
});

test('a profile settings.json that is not valid JSON is left alone and named under Action needed, and the rest of the install and uninstall go through', (context) => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cde-profile-gate-malformed-'));
    context.after(() => rmSync(homeDirectory, { recursive: true, force: true }));
    const brokenSettingsPath = join(homeDirectory, '.claude-profiles', 'broken', 'settings.json');
    const goodSettingsPath = join(homeDirectory, '.claude-profiles', 'good', 'settings.json');
    const brokenSettingsText = '{"hooks":{},}\n';
    mkdirSync(dirname(brokenSettingsPath), { recursive: true });
    mkdirSync(dirname(goodSettingsPath), { recursive: true });
    writeFileSync(brokenSettingsPath, brokenSettingsText);
    writeFileSync(goodSettingsPath, JSON.stringify({ outputStyle: 'plain' }, null, 4));
    const runInstaller = (argumentsList) => spawnSync(process.execPath, [join(dirname(fileURLToPath(import.meta.url)), 'install.mjs'), ...argumentsList], {
        cwd: dirname(dirname(fileURLToPath(import.meta.url))),
        encoding: 'utf8',
        env: {
            ...process.env,
            CLAUDE_CONFIG_DIR: undefined,
            LLM_SETTINGS_PROFILES_ROOT: undefined,
            CLAUDE_DEV_ENV_INSTALL_FAULT: undefined,
            CDE_INSTALL_PSTACK: '0',
            CDE_INSTALL_DEEPSTACK: '0',
            CDE_INSTALL_PELE: '0',
            CDE_INSTALL_USAGE_WRAPUP: '0',
            CDE_INSTALL_SUBAGENT_MODELS: '0',
            CDE_INSTALL_SECURITY_GUIDANCE: '0',
            CDE_INSTALL_IBELICK_SKILLS: '0',
            CDE_INSTALL_SESSION_STRIP: '0',
            HOME: homeDirectory,
            USERPROFILE: homeDirectory,
            CODEX_HOME: join(homeDirectory, '.codex'),
            GIT_CONFIG_GLOBAL: join(homeDirectory, '.gitconfig'),
            TEMP: homeDirectory,
            TMP: homeDirectory,
        },
    });
    const goodGateCount = () => (JSON.parse(readFileSync(goodSettingsPath, 'utf8')).hooks?.Stop ?? [])
        .flatMap((eachGroup) => eachGroup.hooks.map((eachHook) => eachHook.command))
        .filter((eachCommand) => eachCommand.includes('open_tasks_stop_gate.py')).length;
    const actionNeededSection = (stderrText) => stderrText.slice(stderrText.indexOf('Action needed'));

    const installation = runInstaller([]);
    assert.equal(installation.status, 0, installation.stderr);
    assert.equal(readFileSync(brokenSettingsPath, 'utf8'), brokenSettingsText);
    assert.equal(goodGateCount(), 1);
    assert.match(actionNeededSection(installation.stderr), /Action needed \(1\):/);
    assert.ok(actionNeededSection(installation.stderr).includes(brokenSettingsPath));
    assert.match(actionNeededSection(installation.stderr), /not valid JSON \(.+\)/);

    const uninstallation = runInstaller(['--uninstall']);
    assert.equal(uninstallation.status, 0, uninstallation.stderr);
    assert.equal(readFileSync(brokenSettingsPath, 'utf8'), brokenSettingsText);
    assert.equal(goodGateCount(), 0);
});

test('uninstall stops before changing anything while a profile settings.json that is not valid JSON still names the gate, and a rerun after the fix removes it', (context) => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cde-profile-gate-uninstall-malformed-'));
    context.after(() => rmSync(homeDirectory, { recursive: true, force: true }));
    const profileSettingsPath = join(homeDirectory, '.claude-profiles', 'prefs-only', 'settings.json');
    mkdirSync(dirname(profileSettingsPath), { recursive: true });
    writeFileSync(profileSettingsPath, JSON.stringify({ outputStyle: 'plain' }, null, 4));
    const runInstaller = (argumentsList) => spawnSync(process.execPath, [join(dirname(fileURLToPath(import.meta.url)), 'install.mjs'), ...argumentsList], {
        cwd: dirname(dirname(fileURLToPath(import.meta.url))),
        encoding: 'utf8',
        env: {
            ...process.env,
            CLAUDE_CONFIG_DIR: undefined,
            LLM_SETTINGS_PROFILES_ROOT: undefined,
            CLAUDE_DEV_ENV_INSTALL_FAULT: undefined,
            CDE_INSTALL_PSTACK: '0',
            CDE_INSTALL_DEEPSTACK: '0',
            CDE_INSTALL_PELE: '0',
            CDE_INSTALL_USAGE_WRAPUP: '0',
            CDE_INSTALL_SUBAGENT_MODELS: '0',
            CDE_INSTALL_SECURITY_GUIDANCE: '0',
            CDE_INSTALL_IBELICK_SKILLS: '0',
            CDE_INSTALL_SESSION_STRIP: '0',
            HOME: homeDirectory,
            USERPROFILE: homeDirectory,
            CODEX_HOME: join(homeDirectory, '.codex'),
            GIT_CONFIG_GLOBAL: join(homeDirectory, '.gitconfig'),
            TEMP: homeDirectory,
            TMP: homeDirectory,
        },
    });
    const manifestPath = join(homeDirectory, '.claude', '.claude-dev-env-manifest.json');

    const installation = runInstaller([]);
    assert.equal(installation.status, 0, installation.stderr);
    const validText = readFileSync(profileSettingsPath, 'utf8');
    assert.ok(validText.includes('open_tasks_stop_gate.py'));
    const brokenText = validText.trimEnd().replace(/\}$/, ',}') + '\n';
    writeFileSync(profileSettingsPath, brokenText);

    const stoppedUninstall = runInstaller(['--uninstall']);
    assert.equal(stoppedUninstall.status, 1, stoppedUninstall.stdout);
    assert.ok(stoppedUninstall.stderr.includes(profileSettingsPath), stoppedUninstall.stderr);
    assert.match(stoppedUninstall.stderr, /not valid JSON \(.+\)/);
    assert.match(stoppedUninstall.stderr, /run --uninstall again/);
    assert.equal(readFileSync(profileSettingsPath, 'utf8'), brokenText);
    assert.ok(existsSync(manifestPath));

    writeFileSync(profileSettingsPath, validText);
    const rerunUninstall = runInstaller(['--uninstall']);
    assert.equal(rerunUninstall.status, 0, rerunUninstall.stderr);
    assert.deepEqual(JSON.parse(readFileSync(profileSettingsPath, 'utf8')), { outputStyle: 'plain' });
    assert.equal(existsSync(manifestPath), false);
});

test('install reports that global git hook shims chain an opted-in repository .githooks/<hook>', (context) => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cde-git-hook-chain-notice-'));
    context.after(() => rmSync(homeDirectory, { recursive: true, force: true }));
    writeFileSync(join(homeDirectory, '.gitconfig'), '');
    const installation = spawnSync(
        process.execPath,
        [join(dirname(fileURLToPath(import.meta.url)), 'install.mjs'), '--only', 'core'],
        {
            cwd: dirname(dirname(fileURLToPath(import.meta.url))),
            encoding: 'utf8',
            env: {
                ...process.env,
                CLAUDE_CONFIG_DIR: undefined,
                LLM_SETTINGS_PROFILES_ROOT: undefined,
                CLAUDE_DEV_ENV_INSTALL_FAULT: undefined,
                CDE_INSTALL_PSTACK: '0',
                CDE_INSTALL_DEEPSTACK: '0',
                CDE_INSTALL_PELE: '0',
                CDE_INSTALL_USAGE_WRAPUP: '0',
                CDE_INSTALL_SUBAGENT_MODELS: '0',
                CDE_INSTALL_SECURITY_GUIDANCE: '0',
                CDE_INSTALL_IBELICK_SKILLS: '0',
                CDE_INSTALL_SESSION_STRIP: '0',
                HOME: homeDirectory,
                USERPROFILE: homeDirectory,
                CODEX_HOME: join(homeDirectory, '.codex'),
                GIT_CONFIG_GLOBAL: join(homeDirectory, '.gitconfig'),
                TEMP: homeDirectory,
                TMP: homeDirectory,
            },
        },
    );
    assert.equal(installation.status, 0, installation.stderr);
    assert.match(installation.stderr, /chains <repo>\/\.githooks\/<hook> in a repository that sets cde\.chainRepoHooks/);
    const installedShim = readFileSync(
        join(homeDirectory, '.claude', 'hooks', 'git-hooks', 'pre-commit'),
        'utf8',
    );
    assert.match(installedShim, /_chain_repository_hook/);
});

test('a full install uninstalls project-scoped retired plugins and prunes retired enabledPlugins entries', t => {
    const sandbox = pstackPluginSandbox(t);
    const claudeRoot = join(sandbox.homeDirectory, '.claude');
    const projectDirectory = join(sandbox.homeDirectory, 'my-project');
    const htmlPlanCache = join(claudeRoot, 'plugins', 'cache', 'claude-community', 'html-plan', '1.0.0');
    const leftoverDeepenCache = join(claudeRoot, 'plugins', 'cache', 'claude-dev-env', 'deepen-first-prompt', '0.1.0');
    mkdirSync(projectDirectory, { recursive: true });
    mkdirSync(htmlPlanCache, { recursive: true });
    mkdirSync(leftoverDeepenCache, { recursive: true });
    mkdirSync(join(claudeRoot, 'plugins'), { recursive: true });
    writeFileSync(join(claudeRoot, 'plugins', 'installed_plugins.json'), JSON.stringify({
        version: 2,
        plugins: {
            'html-plan@claude-community': [
                { scope: 'project', projectPath: projectDirectory, installPath: htmlPlanCache, version: '1.0.0' },
            ],
        },
    }));
    writeFileSync(join(claudeRoot, 'settings.json'), JSON.stringify({
        enabledPlugins: {
            'deepen-first-prompt@claude-dev-env': true,
            'keep@other': true,
        },
    }, null, 2));

    const installerOutput = runPstackInstaller(
        sandbox.homeDirectory,
        [
            '--no-pstack',
            '--no-deepstack',
            '--no-pele',
            '--no-usage-wrapup',
            '--no-subagent-models',
            '--no-session-strip',
            '--no-security-guidance',
            '--no-ibelick-skills',
        ],
        sandbox.environment,
    );

    assert.deepEqual(sandbox.recordedCommands(), [
        'claude plugin uninstall html-plan@claude-community --scope project',
    ]);
    assert.match(installerOutput, /Retired plugin uninstalled: html-plan@claude-community/);
    assert.match(installerOutput, /Retired plugin uninstalled: deepen-first-prompt@claude-dev-env/);
    assert.equal(existsSync(leftoverDeepenCache), false);
    assert.deepEqual(JSON.parse(readFileSync(join(claudeRoot, 'settings.json'), 'utf8')).enabledPlugins, {
        'keep@other': true,
    });
});
