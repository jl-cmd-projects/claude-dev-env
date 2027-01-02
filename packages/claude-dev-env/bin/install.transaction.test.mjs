/**
 * Install transaction journal and fault-injection recovery (control-plane E2 / P-18).
 */

import { test } from 'node:test';
import { strict as assert } from 'node:assert';
import {
    existsSync,
    lstatSync,
    mkdtempSync,
    mkdirSync,
    readFileSync,
    realpathSync,
    rmSync,
    symlinkSync,
    writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { execFileSync, spawnSync } from 'node:child_process';
import {
    FAULT_PHASES,
    INSTALL_FAULT_ENV,
    InstallTransactionFaultError,
    capturePriorInstallSnapshot,
    discardInstallTransactionJournal,
    readGlobalCoreHooksPath,
    resolveFaultPhaseFromEnvironment,
    restorePriorInstallSnapshot,
    runWithInstallTransaction,
    throwIfFaultPhase,
    writeGlobalCoreHooksPath,
} from './install-transaction.mjs';

const THIS_DIRECTORY = dirname(fileURLToPath(import.meta.url));
const INSTALLER_PATH = join(THIS_DIRECTORY, 'install.mjs');

function sandbox() {
    const root = mkdtempSync(join(tmpdir(), 'cdev-txn-'));
    const managedRoot = join(root, 'managed');
    mkdirSync(managedRoot, { recursive: true });
    return {
        root,
        managedRoot,
        settingsPath: join(managedRoot, 'settings.json'),
        manifestFilePath: join(managedRoot, '.claude-dev-env-manifest.json'),
        journalParent: join(managedRoot, '.claude-dev-env-txn'),
    };
}

function writeFileWithParents(filePath, contents) {
    mkdirSync(dirname(filePath), { recursive: true });
    writeFileSync(filePath, contents);
}

test('resolveFaultPhaseFromEnvironment accepts known phases and rejects unknown', () => {
    assert.equal(resolveFaultPhaseFromEnvironment({}), null);
    assert.equal(
        resolveFaultPhaseFromEnvironment({ [INSTALL_FAULT_ENV]: FAULT_PHASES.AFTER_SETTINGS_WRITE }),
        FAULT_PHASES.AFTER_SETTINGS_WRITE,
    );
    assert.throws(
        () => resolveFaultPhaseFromEnvironment({ [INSTALL_FAULT_ENV]: 'not-a-phase' }),
        /Unknown/,
    );
});

test('throwIfFaultPhase throws only on the matching phase', () => {
    assert.doesNotThrow(() => throwIfFaultPhase(FAULT_PHASES.AFTER_FILE_STAGING, null));
    assert.doesNotThrow(
        () => throwIfFaultPhase(FAULT_PHASES.AFTER_FILE_STAGING, FAULT_PHASES.AFTER_SETTINGS_WRITE),
    );
    assert.throws(
        () => throwIfFaultPhase(FAULT_PHASES.AFTER_GIT_CONFIG, FAULT_PHASES.AFTER_GIT_CONFIG),
        (error) => error instanceof InstallTransactionFaultError
            && error.phase === FAULT_PHASES.AFTER_GIT_CONFIG,
    );
});

test('capture and restore recover settings, manifest, files, and hooksPath', () => {
    const box = sandbox();
    const gitConfigPath = join(box.root, '.gitconfig');
    writeFileSync(gitConfigPath, '');
    const priorHooksDirectory = join(box.managedRoot, 'hooks', 'git-hooks');
    mkdirSync(priorHooksDirectory, { recursive: true });
    const env = {
        ...process.env,
        CLAUDE_CONFIG_DIR: undefined,
        LLM_SETTINGS_PROFILES_ROOT: undefined,
        CDE_INSTALL_PSTACK: '0',
        CDE_INSTALL_DEEPSTACK: '0',
        CDE_INSTALL_PELE: '0',
        CDE_INSTALL_USAGE_WRAPUP: '0',
        CDE_INSTALL_SUBAGENT_MODELS: '0',
        CDE_INSTALL_SECURITY_GUIDANCE: '0',
        CDE_INSTALL_IBELICK_SKILLS: '0',
        CDE_INSTALL_SESSION_STRIP: '0',
        CDE_INSTALL_STANDING_RULES: '0',
        HOME: box.root,
        USERPROFILE: box.root,
        GIT_CONFIG_GLOBAL: gitConfigPath,
    };
    const io = { env, execFileSync };

    writeFileWithParents(box.settingsPath, '{"hooks":{"SessionStart":[]}}\n');
    const priorFile = join(box.managedRoot, 'rules', 'keep.md');
    writeFileWithParents(priorFile, 'prior-rules\n');
    writeFileWithParents(
        box.manifestFilePath,
        `${JSON.stringify({ files: [priorFile], skills: ['keep'] }, null, 2)}\n`,
    );
    writeGlobalCoreHooksPath(priorHooksDirectory, io);

    const snapshot = capturePriorInstallSnapshot({
        managedRoot: box.managedRoot,
        manifestFilePath: box.manifestFilePath,
        settingsPath: box.settingsPath,
        priorManifestFiles: [priorFile],
        journalParentDirectory: box.journalParent,
        io,
    });
    assert.equal(snapshot.settingsExisted, true);
    assert.equal(snapshot.manifestExisted, true);
    assert.equal(snapshot.priorHooksPath, priorHooksDirectory);
    assert.equal(snapshot.allFileEntries.length, 1);

    const newFile = join(box.managedRoot, 'rules', 'new.md');
    writeFileWithParents(newFile, 'new-content\n');
    writeFileSync(priorFile, 'corrupted\n');
    writeFileSync(box.settingsPath, '{"hooks":{"broken":true}}\n');
    writeFileSync(box.manifestFilePath, '{"files":[],"skills":[]}\n');
    writeGlobalCoreHooksPath(join(box.managedRoot, 'other-hooks'), io);

    restorePriorInstallSnapshot(snapshot, {
        allWrittenPaths: [newFile, priorFile, box.settingsPath, box.manifestFilePath],
        io,
    });

    assert.equal(readFileSync(priorFile, 'utf8'), 'prior-rules\n');
    assert.equal(readFileSync(box.settingsPath, 'utf8'), '{"hooks":{"SessionStart":[]}}\n');
    assert.deepEqual(JSON.parse(readFileSync(box.manifestFilePath, 'utf8')).skills, ['keep']);
    assert.equal(existsSync(newFile), false);
    assert.equal(readGlobalCoreHooksPath(io), priorHooksDirectory);

    discardInstallTransactionJournal(snapshot);
    rmSync(box.root, { recursive: true, force: true });
});

test(
    'restore should write the prior settings through a linked settings.json and keep the link',
    { skip: process.platform === 'win32' ? 'creating a file link on Windows needs a privilege the runner may lack' : false },
    () => {
        const box = sandbox();
        const gitConfigPath = join(box.root, '.gitconfig');
        writeFileSync(gitConfigPath, '');
        const io = { env: { ...process.env, HOME: box.root, USERPROFILE: box.root, GIT_CONFIG_GLOBAL: gitConfigPath }, execFileSync };
        const sharedSettingsPath = join(box.root, 'shared', 'settings.json');
        writeFileWithParents(sharedSettingsPath, '{"prior":true}\n');
        symlinkSync(sharedSettingsPath, box.settingsPath);
        try {
            const snapshot = capturePriorInstallSnapshot({
                managedRoot: box.managedRoot,
                manifestFilePath: box.manifestFilePath,
                settingsPath: box.settingsPath,
                priorManifestFiles: [],
                journalParentDirectory: box.journalParent,
                io,
            });
            writeFileSync(sharedSettingsPath, '{"hooks":{"broken":true}}\n');

            restorePriorInstallSnapshot(snapshot, { allWrittenPaths: [box.settingsPath], io });

            assert.equal(lstatSync(box.settingsPath).isSymbolicLink(), true, 'settings.json is still a link');
            assert.equal(readFileSync(sharedSettingsPath, 'utf8'), '{"prior":true}\n');
            discardInstallTransactionJournal(snapshot);
        } finally {
            rmSync(box.root, { recursive: true, force: true });
        }
    },
);

test('capture and restore recover an additional host settings file', () => {
    const box = sandbox();
    const gitConfigPath = join(box.root, '.gitconfig');
    const codexHooksPath = join(box.root, '.codex', 'hooks.json');
    writeFileSync(gitConfigPath, '');
    writeFileWithParents(box.settingsPath, '{"host":"claude"}\n');
    writeFileWithParents(codexHooksPath, '{"host":"codex"}\n');
    const io = {
        env: {
            ...process.env,
            CLAUDE_CONFIG_DIR: undefined,
            LLM_SETTINGS_PROFILES_ROOT: undefined,
            CDE_INSTALL_PSTACK: '0',
            CDE_INSTALL_DEEPSTACK: '0',
            CDE_INSTALL_PELE: '0',
            CDE_INSTALL_USAGE_WRAPUP: '0',
            CDE_INSTALL_SUBAGENT_MODELS: '0',
            CDE_INSTALL_SECURITY_GUIDANCE: '0',
            CDE_INSTALL_IBELICK_SKILLS: '0',
            CDE_INSTALL_SESSION_STRIP: '0',
            CDE_INSTALL_STANDING_RULES: '0',
            HOME: box.root,
            USERPROFILE: box.root,
            GIT_CONFIG_GLOBAL: gitConfigPath,
        },
        execFileSync,
    };

    const snapshot = capturePriorInstallSnapshot({
        managedRoot: box.managedRoot,
        manifestFilePath: box.manifestFilePath,
        settingsPath: box.settingsPath,
        additionalSettingsPaths: [codexHooksPath],
        priorManifestFiles: [],
        journalParentDirectory: box.journalParent,
        io,
    });
    writeFileSync(box.settingsPath, '{"host":"changed"}\n');
    writeFileSync(codexHooksPath, '{"host":"changed"}\n');

    restorePriorInstallSnapshot(snapshot, { io });

    assert.equal(readFileSync(box.settingsPath, 'utf8'), '{"host":"claude"}\n');
    assert.equal(readFileSync(codexHooksPath, 'utf8'), '{"host":"codex"}\n');
    discardInstallTransactionJournal(snapshot);
    rmSync(box.root, { recursive: true, force: true });
});

test('runWithInstallTransaction restores prior state on injected fault', () => {
    const box = sandbox();
    const gitConfigPath = join(box.root, '.gitconfig');
    writeFileSync(gitConfigPath, '');
    const env = {
        ...process.env,
        CLAUDE_CONFIG_DIR: undefined,
        LLM_SETTINGS_PROFILES_ROOT: undefined,
        CDE_INSTALL_PSTACK: '0',
        CDE_INSTALL_DEEPSTACK: '0',
        CDE_INSTALL_PELE: '0',
        CDE_INSTALL_USAGE_WRAPUP: '0',
        CDE_INSTALL_SUBAGENT_MODELS: '0',
        CDE_INSTALL_SECURITY_GUIDANCE: '0',
        CDE_INSTALL_IBELICK_SKILLS: '0',
        CDE_INSTALL_SESSION_STRIP: '0',
        CDE_INSTALL_STANDING_RULES: '0',
        HOME: box.root,
        USERPROFILE: box.root,
        GIT_CONFIG_GLOBAL: gitConfigPath,
    };
    const io = { env, execFileSync };
    const priorFile = join(box.managedRoot, 'docs', 'a.md');
    writeFileWithParents(priorFile, 'keep-me\n');
    writeFileWithParents(box.settingsPath, '{"ok":true}\n');
    writeFileWithParents(
        box.manifestFilePath,
        `${JSON.stringify({ files: [priorFile], skills: [] })}\n`,
    );

    const snapshot = capturePriorInstallSnapshot({
        managedRoot: box.managedRoot,
        manifestFilePath: box.manifestFilePath,
        settingsPath: box.settingsPath,
        priorManifestFiles: [priorFile],
        journalParentDirectory: box.journalParent,
        io,
    });

    assert.throws(
        () => runWithInstallTransaction({
            snapshot,
            faultPhase: FAULT_PHASES.AFTER_SETTINGS_WRITE,
            io,
            runMutations: ({ throwIfFault, recordWrittenPath }) => {
                writeFileSync(priorFile, 'mutated\n');
                recordWrittenPath(priorFile);
                writeFileSync(box.settingsPath, '{"ok":false}\n');
                recordWrittenPath(box.settingsPath);
                throwIfFault(FAULT_PHASES.AFTER_SETTINGS_WRITE);
                writeFileSync(box.manifestFilePath, '{"files":[]}\n');
            },
        }),
        (error) => error instanceof InstallTransactionFaultError,
    );

    assert.equal(readFileSync(priorFile, 'utf8'), 'keep-me\n');
    assert.equal(readFileSync(box.settingsPath, 'utf8'), '{"ok":true}\n');
    assert.deepEqual(JSON.parse(readFileSync(box.manifestFilePath, 'utf8')).files, [priorFile]);
    rmSync(box.root, { recursive: true, force: true });
});

test('runWithInstallTransaction keeps core.hooksPath unset on restore once the mutation released it', () => {
    const box = sandbox();
    const gitConfigPath = join(box.root, '.gitconfig');
    writeFileSync(gitConfigPath, '');
    const env = {
        ...process.env,
        HOME: box.root,
        USERPROFILE: box.root,
        GIT_CONFIG_GLOBAL: gitConfigPath,
    };
    const io = { env, execFileSync };
    const priorHooksDirectory = join(box.managedRoot, 'hooks', 'git-hooks');
    mkdirSync(priorHooksDirectory, { recursive: true });
    writeGlobalCoreHooksPath(priorHooksDirectory, io);
    writeFileWithParents(box.settingsPath, '{"ok":true}\n');

    const snapshot = capturePriorInstallSnapshot({
        managedRoot: box.managedRoot,
        manifestFilePath: box.manifestFilePath,
        settingsPath: box.settingsPath,
        priorManifestFiles: [],
        journalParentDirectory: box.journalParent,
        io,
    });

    assert.throws(
        () => runWithInstallTransaction({
            snapshot,
            faultPhase: FAULT_PHASES.AFTER_GIT_CONFIG,
            io,
            runMutations: ({ throwIfFault, releaseGlobalHooksPath }) => {
                writeGlobalCoreHooksPath(null, io);
                releaseGlobalHooksPath();
                throwIfFault(FAULT_PHASES.AFTER_GIT_CONFIG);
            },
        }),
        (error) => error instanceof InstallTransactionFaultError,
    );

    assert.equal(readGlobalCoreHooksPath(io), null);
    rmSync(box.root, { recursive: true, force: true });
});

test('runWithInstallTransaction restores core.hooksPath when the mutation never released it', () => {
    const box = sandbox();
    const gitConfigPath = join(box.root, '.gitconfig');
    writeFileSync(gitConfigPath, '');
    const env = {
        ...process.env,
        HOME: box.root,
        USERPROFILE: box.root,
        GIT_CONFIG_GLOBAL: gitConfigPath,
    };
    const io = { env, execFileSync };
    const priorHooksDirectory = join(box.managedRoot, 'hooks', 'git-hooks');
    mkdirSync(priorHooksDirectory, { recursive: true });
    writeGlobalCoreHooksPath(priorHooksDirectory, io);
    writeFileWithParents(box.settingsPath, '{"ok":true}\n');

    const snapshot = capturePriorInstallSnapshot({
        managedRoot: box.managedRoot,
        manifestFilePath: box.manifestFilePath,
        settingsPath: box.settingsPath,
        priorManifestFiles: [],
        journalParentDirectory: box.journalParent,
        io,
    });

    assert.throws(
        () => runWithInstallTransaction({
            snapshot,
            faultPhase: FAULT_PHASES.AFTER_GIT_CONFIG,
            io,
            runMutations: ({ throwIfFault }) => {
                writeGlobalCoreHooksPath(null, io);
                throwIfFault(FAULT_PHASES.AFTER_GIT_CONFIG);
            },
        }),
        (error) => error instanceof InstallTransactionFaultError,
    );

    assert.equal(readGlobalCoreHooksPath(io), priorHooksDirectory);
    rmSync(box.root, { recursive: true, force: true });
});

test('runWithInstallTransaction commits and discards journal on success', () => {
    const box = sandbox();
    const gitConfigPath = join(box.root, '.gitconfig');
    writeFileSync(gitConfigPath, '');
    const io = {
        env: {
            ...process.env,
            CLAUDE_CONFIG_DIR: undefined,
            LLM_SETTINGS_PROFILES_ROOT: undefined,
            CDE_INSTALL_PSTACK: '0',
            CDE_INSTALL_DEEPSTACK: '0',
            CDE_INSTALL_PELE: '0',
            CDE_INSTALL_USAGE_WRAPUP: '0',
            CDE_INSTALL_SUBAGENT_MODELS: '0',
            CDE_INSTALL_SECURITY_GUIDANCE: '0',
            CDE_INSTALL_IBELICK_SKILLS: '0',
            CDE_INSTALL_SESSION_STRIP: '0',
            CDE_INSTALL_STANDING_RULES: '0',
            HOME: box.root,
            USERPROFILE: box.root,
            GIT_CONFIG_GLOBAL: gitConfigPath,
        },
        execFileSync,
    };
    const priorFile = join(box.managedRoot, 'docs', 'a.md');
    writeFileWithParents(priorFile, 'v1\n');
    writeFileWithParents(
        box.manifestFilePath,
        `${JSON.stringify({ files: [priorFile], skills: [] })}\n`,
    );
    const snapshot = capturePriorInstallSnapshot({
        managedRoot: box.managedRoot,
        manifestFilePath: box.manifestFilePath,
        settingsPath: box.settingsPath,
        priorManifestFiles: [priorFile],
        journalParentDirectory: box.journalParent,
        io,
    });
    const journalRoot = snapshot.journalRoot;

    runWithInstallTransaction({
        snapshot,
        faultPhase: null,
        io,
        runMutations: ({ throwIfFault, recordWrittenPath }) => {
            writeFileSync(priorFile, 'v2\n');
            recordWrittenPath(priorFile);
            throwIfFault(FAULT_PHASES.AFTER_FILE_STAGING);
        },
    });

    assert.equal(readFileSync(priorFile, 'utf8'), 'v2\n');
    assert.equal(existsSync(journalRoot), false);
    rmSync(box.root, { recursive: true, force: true });
});

function runInstaller(homeDirectory, extraArguments, options = {}) {
    const childEnvironment = {
        ...process.env,
        CLAUDE_CONFIG_DIR: undefined,
        LLM_SETTINGS_PROFILES_ROOT: undefined,
        CDE_INSTALL_PSTACK: '0',
        CDE_INSTALL_DEEPSTACK: '0',
        CDE_INSTALL_PELE: '0',
        CDE_INSTALL_USAGE_WRAPUP: '0',
        CDE_INSTALL_SUBAGENT_MODELS: '0',
        CDE_INSTALL_SECURITY_GUIDANCE: '0',
        CDE_INSTALL_IBELICK_SKILLS: '0',
        CDE_INSTALL_SESSION_STRIP: '0',
        CDE_INSTALL_STANDING_RULES: '0',
        HOME: homeDirectory,
        USERPROFILE: homeDirectory,
        GIT_CONFIG_GLOBAL: join(homeDirectory, '.gitconfig'),
        CODEX_HOME: join(homeDirectory, '.codex'),
        ...options.environment,
    };
    if (options.faultPhase) {
        childEnvironment[INSTALL_FAULT_ENV] = options.faultPhase;
    } else {
        delete childEnvironment[INSTALL_FAULT_ENV];
    }
    return spawnSync(process.execPath, [INSTALLER_PATH, ...extraArguments], {
        cwd: THIS_DIRECTORY,
        encoding: 'utf8',
        env: childEnvironment,
    });
}

test('a later install fault removes newly seeded Codex pstack files', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-txn-codex-pstack-'));
    try {
        const codexCommandPath = join(
            homeDirectory,
            process.platform === 'win32' ? 'codex.cmd' : 'codex',
        );
        writeFileSync(
            codexCommandPath,
            process.platform === 'win32' ? '@echo off\r\nexit /b 0\r\n' : '#!/bin/sh\nexit 0\n',
            { mode: 0o755 },
        );
        const failedRun = runInstaller(homeDirectory, [], {
            faultPhase: FAULT_PHASES.AFTER_MANIFEST_WRITE,
            environment: {
                CDE_INSTALL_PSTACK: '1',
                CDE_INSTALL_DEEPSTACK: '0',
                CDE_INSTALL_PELE: '0',
                CDE_INSTALL_USAGE_WRAPUP: '0',
                CDE_INSTALL_SUBAGENT_MODELS: '0',
                CDE_INSTALL_SECURITY_GUIDANCE: '0',
                CDE_INSTALL_IBELICK_SKILLS: '0',
                CDE_INSTALL_SESSION_STRIP: '0',
                CDE_INSTALL_STANDING_RULES: '0',
                CDE_CODEX_EXECUTABLE: codexCommandPath,
            },
        });
        assert.notEqual(failedRun.status, 0, failedRun.stdout + failedRun.stderr);
        assert.match(`${failedRun.stdout}${failedRun.stderr}`, /after_manifest_write/);
        assert.equal(existsSync(join(homeDirectory, '.codex', 'pstack-models.md')), false);
        assert.equal(existsSync(join(homeDirectory, '.codex', 'AGENTS.md')), false);
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

function seedPriorInstall(homeDirectory) {
    const claudeDirectory = join(homeDirectory, '.claude');
    const rulesFile = join(claudeDirectory, 'rules', 'prior.md');
    writeFileWithParents(rulesFile, 'prior-body\n');
    writeFileWithParents(
        join(claudeDirectory, 'settings.json'),
        `${JSON.stringify({ hooks: { UserPromptSubmit: [] }, customMarker: 'prior-settings' }, null, 2)}\n`,
    );
    writeFileWithParents(
        join(claudeDirectory, '.claude-dev-env-manifest.json'),
        `${JSON.stringify({
            packageName: 'claude-dev-env',
            files: [rulesFile],
            skills: [],
        }, null, 2)}\n`,
    );
    writeFileSync(join(homeDirectory, '.gitconfig'), '');
    return { claudeDirectory, rulesFile };
}

test('installer fault after_file_staging restores prior managed installation', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-txn-e2e-'));
    try {
        const { claudeDirectory, rulesFile } = seedPriorInstall(homeDirectory);
        const priorSettings = readFileSync(join(claudeDirectory, 'settings.json'), 'utf8');
        const priorManifest = readFileSync(
            join(claudeDirectory, '.claude-dev-env-manifest.json'),
            'utf8',
        );

        const failedRun = runInstaller(homeDirectory, ['--only', 'core'], {
            faultPhase: FAULT_PHASES.AFTER_FILE_STAGING,
        });
        assert.notEqual(failedRun.status, 0, failedRun.stdout + failedRun.stderr);
        assert.match(`${failedRun.stdout}${failedRun.stderr}`, /fault|restored|aborted/i);

        assert.equal(readFileSync(rulesFile, 'utf8'), 'prior-body\n');
        assert.equal(readFileSync(join(claudeDirectory, 'settings.json'), 'utf8'), priorSettings);
        assert.equal(
            readFileSync(join(claudeDirectory, '.claude-dev-env-manifest.json'), 'utf8'),
            priorManifest,
        );
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

test('installer fault after_settings_write restores prior settings and files', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-txn-e2e-settings-'));
    try {
        const { claudeDirectory, rulesFile } = seedPriorInstall(homeDirectory);
        const priorSettings = readFileSync(join(claudeDirectory, 'settings.json'), 'utf8');
        const codexHooksPath = join(homeDirectory, '.codex', 'hooks.json');
        writeFileWithParents(codexHooksPath, JSON.stringify({
            enabled: false,
            hooks: {
                PreToolUse: [{ matcher: 'custom' }],
                SessionEnd: [{ hooks: [{ type: 'command', command: `python "${join(homeDirectory, '.codex', 'hooks', 'lifecycle', 'session_end_cleanup.py')}"` }] }],
            },
        }) + '\n');
        const priorCodexHooks = readFileSync(codexHooksPath, 'utf8');

        const failedRun = runInstaller(homeDirectory, [], {
            faultPhase: FAULT_PHASES.AFTER_SETTINGS_WRITE,
        });
        assert.notEqual(failedRun.status, 0, failedRun.stdout + failedRun.stderr);
        assert.equal(readFileSync(join(claudeDirectory, 'settings.json'), 'utf8'), priorSettings);
        assert.equal(readFileSync(codexHooksPath, 'utf8'), priorCodexHooks);
        assert.equal(readFileSync(rulesFile, 'utf8'), 'prior-body\n');
        assert.match(
            readFileSync(join(claudeDirectory, '.claude-dev-env-manifest.json'), 'utf8'),
            /prior\.md|prior-body|claude-dev-env/,
        );
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

test('installer fault after_settings_write removes a newly created Codex hooks file', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-txn-e2e-absent-codex-hooks-'));
    try {
        const { claudeDirectory } = seedPriorInstall(homeDirectory);
        const codexHooksPath = join(homeDirectory, '.codex', 'hooks.json');
        const failedRun = runInstaller(homeDirectory, [], {
            faultPhase: FAULT_PHASES.AFTER_SETTINGS_WRITE,
        });
        assert.notEqual(failedRun.status, 0, failedRun.stdout + failedRun.stderr);
        assert.equal(existsSync(codexHooksPath), false);
        assert.equal(
            existsSync(join(claudeDirectory, '.claude-dev-env-manifest.json')),
            true,
        );
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

test('installer fault after_manifest_write restores prior manifest', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-txn-e2e-manifest-'));
    try {
        const { claudeDirectory } = seedPriorInstall(homeDirectory);
        const priorManifest = readFileSync(
            join(claudeDirectory, '.claude-dev-env-manifest.json'),
            'utf8',
        );

        const failedRun = runInstaller(homeDirectory, ['--only', 'core'], {
            faultPhase: FAULT_PHASES.AFTER_MANIFEST_WRITE,
        });
        assert.notEqual(failedRun.status, 0, failedRun.stdout + failedRun.stderr);
        assert.equal(
            readFileSync(join(claudeDirectory, '.claude-dev-env-manifest.json'), 'utf8'),
            priorManifest,
        );
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

test('installer fault after_git_config restores prior core.hooksPath', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-txn-e2e-git-'));
    try {
        seedPriorInstall(homeDirectory);
        const gitConfigPath = join(homeDirectory, '.gitconfig');
        const priorHooksPath = join(homeDirectory, 'prior-git-hooks');
        mkdirSync(priorHooksPath, { recursive: true });
        writeGlobalCoreHooksPath(priorHooksPath, {
            env: {
                ...process.env,
                CLAUDE_CONFIG_DIR: undefined,
                LLM_SETTINGS_PROFILES_ROOT: undefined,
                CDE_INSTALL_PSTACK: '0',
                CDE_INSTALL_DEEPSTACK: '0',
                CDE_INSTALL_PELE: '0',
                CDE_INSTALL_USAGE_WRAPUP: '0',
                CDE_INSTALL_SUBAGENT_MODELS: '0',
                CDE_INSTALL_SECURITY_GUIDANCE: '0',
                CDE_INSTALL_IBELICK_SKILLS: '0',
                CDE_INSTALL_SESSION_STRIP: '0',
                CDE_INSTALL_STANDING_RULES: '0',
                HOME: homeDirectory,
                USERPROFILE: homeDirectory,
                GIT_CONFIG_GLOBAL: gitConfigPath,
            },
            execFileSync,
        });

        const failedRun = runInstaller(homeDirectory, [], {
            faultPhase: FAULT_PHASES.AFTER_GIT_CONFIG,
        });
        assert.notEqual(failedRun.status, 0, failedRun.stdout + failedRun.stderr);

        const restored = readGlobalCoreHooksPath({
            env: {
                ...process.env,
                CLAUDE_CONFIG_DIR: undefined,
                LLM_SETTINGS_PROFILES_ROOT: undefined,
                CDE_INSTALL_PSTACK: '0',
                CDE_INSTALL_DEEPSTACK: '0',
                CDE_INSTALL_PELE: '0',
                CDE_INSTALL_USAGE_WRAPUP: '0',
                CDE_INSTALL_SUBAGENT_MODELS: '0',
                CDE_INSTALL_SECURITY_GUIDANCE: '0',
                CDE_INSTALL_IBELICK_SKILLS: '0',
                CDE_INSTALL_SESSION_STRIP: '0',
                CDE_INSTALL_STANDING_RULES: '0',
                HOME: homeDirectory,
                USERPROFILE: homeDirectory,
                GIT_CONFIG_GLOBAL: gitConfigPath,
            },
            execFileSync,
        });
        assert.equal(restored, priorHooksPath);
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

test('successful install after prior install leaves one manifest and no fault', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-txn-e2e-ok-'));
    try {
        seedPriorInstall(homeDirectory);
        const okRun = runInstaller(homeDirectory, ['--only', 'core']);
        assert.equal(okRun.status, 0, okRun.stdout + okRun.stderr);
        const manifestPath = join(homeDirectory, '.claude', '.claude-dev-env-manifest.json');
        assert.equal(existsSync(manifestPath), true);
        const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
        assert.ok(Array.isArray(manifest.files));
        assert.equal(existsSync(join(homeDirectory, '.claude', '.claude-dev-env-txn')), false);
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

test('installer fault keeps the lookup pointers a prior install published', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-txn-e2e-pointers-'));
    try {
        writeFileSync(join(homeDirectory, '.gitconfig'), '');
        const homeOnlyEnvironment = { CLAUDE_CONFIG_DIR: '' };
        const okRun = runInstaller(homeDirectory, ['--only', 'core'], {
            environment: homeOnlyEnvironment,
        });
        assert.equal(okRun.status, 0, okRun.stdout + okRun.stderr);
        const allPointerTargets = [
            ...['agents', 'hooks', 'scripts'].map((name) => ({
                pointerPath: join(homeDirectory, '.claude', name),
                targetPath: realpathSync(join(homeDirectory, '.agents', name)),
            })),
            {
                pointerPath: join(homeDirectory, '.codex', 'hooks'),
                targetPath: realpathSync(join(homeDirectory, '.agents', 'hooks')),
            },
        ];

        for (const faultPhase of [FAULT_PHASES.AFTER_FILE_STAGING, FAULT_PHASES.AFTER_MANIFEST_WRITE]) {
            const failedRun = runInstaller(homeDirectory, ['--only', 'core'], {
                faultPhase,
                environment: homeOnlyEnvironment,
            });
            assert.notEqual(failedRun.status, 0, failedRun.stdout + failedRun.stderr);
            assert.match(`${failedRun.stdout}${failedRun.stderr}`, /prior installation restored/);
            for (const { pointerPath, targetPath } of allPointerTargets) {
                assert.equal(
                    lstatSync(pointerPath, { throwIfNoEntry: false })?.isSymbolicLink(),
                    true,
                    `${pointerPath} survives a fault at ${faultPhase}`,
                );
                assert.equal(realpathSync(pointerPath), targetPath);
            }
            assert.equal(
                lstatSync(join(homeDirectory, '.claude', 'skills')).isDirectory(),
                true,
                `the skills folder survives a fault at ${faultPhase}`,
            );
        }
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

test('installer fault from a linked home profile preserves restored prior files and removes new ones', () => {
    const workspaceRoot = mkdtempSync(join(tmpdir(), 'cdev-txn-e2e-linked-home-'));
    try {
        const primaryHome = join(workspaceRoot, 'primary');
        const linkedHome = join(workspaceRoot, 'linked');
        mkdirSync(primaryHome, { recursive: true });
        mkdirSync(linkedHome, { recursive: true });
        writeFileSync(join(primaryHome, '.gitconfig'), '');
        writeFileSync(join(linkedHome, '.gitconfig'), '');
        const homeOnlyEnvironment = { CLAUDE_CONFIG_DIR: '' };

        const primaryInstall = runInstaller(primaryHome, ['--only', 'core'], {
            environment: homeOnlyEnvironment,
        });
        assert.equal(primaryInstall.status, 0, primaryInstall.stdout + primaryInstall.stderr);

        const manifestPath = join(primaryHome, '.claude', '.claude-dev-env-manifest.json');
        const parsedManifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
        const removedPriorRule = parsedManifest.files.find(
            (eachPath) => eachPath.replaceAll('\\', '/').endsWith('/rules/testing.md'),
        );
        assert.ok(removedPriorRule, 'core install should ship rules/testing.md');
        rmSync(removedPriorRule);
        parsedManifest.files = parsedManifest.files.filter((eachPath) => eachPath !== removedPriorRule);
        const priorManifestText = `${JSON.stringify(parsedManifest, null, 2)}\n`;
        writeFileSync(manifestPath, priorManifestText);
        const priorSettingsText = readFileSync(join(primaryHome, '.claude', 'settings.json'), 'utf8');

        const pointerType = process.platform === 'win32' ? 'junction' : 'dir';
        symlinkSync(join(primaryHome, '.claude'), join(linkedHome, '.claude'), pointerType);
        symlinkSync(join(primaryHome, '.agents'), join(linkedHome, '.agents'), pointerType);

        const failedLinkedRun = runInstaller(linkedHome, ['--only', 'core'], {
            faultPhase: FAULT_PHASES.AFTER_SETTINGS_WRITE,
            environment: homeOnlyEnvironment,
        });
        assert.notEqual(failedLinkedRun.status, 0, failedLinkedRun.stdout + failedLinkedRun.stderr);
        assert.match(`${failedLinkedRun.stdout}${failedLinkedRun.stderr}`, /prior installation restored/);

        const missingPriorFiles = parsedManifest.files.filter((eachPath) => !existsSync(eachPath));
        assert.deepEqual(missingPriorFiles, [], 'every prior manifest file must survive linked-home rollback');
        assert.equal(
            existsSync(removedPriorRule),
            false,
            'a file added through the linked home during the failed run must be removed on rollback',
        );
        assert.equal(
            existsSync(join(linkedHome, '.codex', 'hooks.json')),
            false,
            'a newly created Codex hooks file under the linked home must be removed on rollback',
        );
        assert.equal(readFileSync(join(primaryHome, '.claude', 'settings.json'), 'utf8'), priorSettingsText);
        assert.equal(readFileSync(manifestPath, 'utf8'), priorManifestText);
    } finally {
        rmSync(workspaceRoot, { recursive: true, force: true });
    }
});

test('restore preserves prior files reached via parent-traversing directory links and recreates removed directory links', () => {
    const box = sandbox();
    const gitConfigPath = join(box.root, '.gitconfig');
    writeFileSync(gitConfigPath, '');
    const io = {
        env: { ...process.env, HOME: box.root, USERPROFILE: box.root, GIT_CONFIG_GLOBAL: gitConfigPath },
        execFileSync,
    };
    const pointerType = process.platform === 'win32' ? 'junction' : 'dir';
    const targetRoot = join(box.managedRoot, 'target-root');
    const nestedDir = join(targetRoot, 'nested');
    const protectedFile = join(targetRoot, 'keep.md');
    const skillTarget = join(box.managedRoot, 'skills-store', 'alpha');
    const skillLink = join(box.managedRoot, 'skills', 'alpha');
    const linkedSub = join(box.root, 'alias', 'sub');
    const danglingLinkTarget = join(box.root, 'ephemeral-target');
    const danglingLink = join(box.managedRoot, 'skills', 'dangling');

    writeFileWithParents(protectedFile, 'keep me\n');
    mkdirSync(nestedDir, { recursive: true });
    mkdirSync(skillTarget, { recursive: true });
    mkdirSync(join(box.managedRoot, 'skills'), { recursive: true });
    mkdirSync(join(box.root, 'alias'), { recursive: true });
    symlinkSync(skillTarget, skillLink, pointerType);
    symlinkSync(nestedDir, linkedSub, pointerType);

    try {
        const snapshot = capturePriorInstallSnapshot({
            managedRoot: box.managedRoot,
            manifestFilePath: box.manifestFilePath,
            settingsPath: box.settingsPath,
            priorManifestFiles: [protectedFile, skillLink],
            journalParentDirectory: box.journalParent,
            io,
        });

        rmSync(skillLink, { force: true });
        mkdirSync(danglingLinkTarget, { recursive: true });
        symlinkSync(danglingLinkTarget, danglingLink, pointerType);
        rmSync(danglingLinkTarget, { recursive: true, force: true });

        const writtenThroughDotDot = `${linkedSub}${sep}..${sep}keep.md`;
        restorePriorInstallSnapshot(snapshot, {
            allWrittenPaths: [writtenThroughDotDot, danglingLink, '', null],
            io,
        });

        assert.equal(readFileSync(protectedFile, 'utf8'), 'keep me\n');
        assert.equal(lstatSync(skillLink).isSymbolicLink(), true, 'removed directory link must be recreated');
        assert.equal(lstatSync(danglingLink, { throwIfNoEntry: false }), undefined, 'dangling written link must be removed');
        discardInstallTransactionJournal(snapshot);
    } finally {
        rmSync(box.root, { recursive: true, force: true });
    }
});
