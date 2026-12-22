/**
 * End-to-end install layout: skills and agents live under the agents home,
 * and the Claude lookup paths are directory pointers to that home.
 */

import { test } from 'node:test';
import { strict as assert } from 'node:assert';
import { execFileSync } from 'node:child_process';
import {
    existsSync,
    lstatSync,
    mkdirSync,
    mkdtempSync,
    readFileSync,
    readdirSync,
    realpathSync,
    renameSync,
    rmSync,
    symlinkSync,
    unlinkSync,
    writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { CONTENT_DIRECTORIES } from './install.mjs';
import {
    MANAGED_AGENTS_DIRECTORY_NAME,
    MANAGED_SKILLS_DIRECTORY_NAME,
} from './install-constants.mjs';
import { isDirectoryPointerTo } from './publish-directory-pointer.mjs';
import { resolvePackageManagedDirectory } from './resolve-package-managed-directory.mjs';

const THIS_DIRECTORY = dirname(fileURLToPath(import.meta.url));
const INSTALLER_PATH = join(THIS_DIRECTORY, 'install.mjs');
const PACKAGE_DIRECTORY = dirname(THIS_DIRECTORY);
const SHIPPED_SKILL_NAME = 'fresh-branch';
const ELI5_SKILL_NAME = 'eli5';
const E_CODE_REVIEW_SKILL_NAME = 'e-code-review';
const TEAM_ADVISOR_SKILL_NAME = 'team-advisor';
const REFERENCE_DIRECTORY_NAME = 'reference';
const SHIPPED_AGENT_FILE_NAME = 'AGENTS.md';
const RETIRED_AGENT_FILE_NAMES = ['clean-coder.md', 'code-quality-agent.md', 'pr-description-writer.md'];
const PERSONAL_SKILL_NAME = 'my-notes';
const REVIEW_PROCEDURE_FILE_NAME = 'high.md';

function entryExistsWithoutFollowing(entryPath) {
    try {
        lstatSync(entryPath);
        return true;
    } catch {
        return false;
    }
}

/**
 * @param {string} homeDirectory
 * @param {string[]} extraArguments
 * @param {Record<string, string | undefined>} [environmentOverrides]
 * @returns {string}
 */
function runInstaller(homeDirectory, extraArguments, environmentOverrides = {}) {
    const installerEnvironment = {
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
        HOME: homeDirectory,
        USERPROFILE: homeDirectory,
        GIT_CONFIG_GLOBAL: join(homeDirectory, '.gitconfig'),
        CODEX_HOME: join(homeDirectory, '.codex'),
        ...environmentOverrides,
    };
    for (const [eachName, eachValue] of Object.entries(environmentOverrides)) {
        if (eachValue === undefined) delete installerEnvironment[eachName];
    }
    return execFileSync('node', [INSTALLER_PATH, ...extraArguments], {
        cwd: PACKAGE_DIRECTORY,
        encoding: 'utf8',
        env: installerEnvironment,
    });
}

/**
 * @param {{ skillsInstallDirectory: string }} installationPaths
 */
function assertReviewProcedureInstallation(installationPaths) {
    const { skillsInstallDirectory } = installationPaths;
    const allProcedurePathSegments = [
        E_CODE_REVIEW_SKILL_NAME,
        REFERENCE_DIRECTORY_NAME,
        REVIEW_PROCEDURE_FILE_NAME,
    ];
    const installedProcedurePath = join(skillsInstallDirectory, ...allProcedurePathSegments);
    const sourceSkillsDirectory = resolvePackageManagedDirectory(
        PACKAGE_DIRECTORY,
        MANAGED_SKILLS_DIRECTORY_NAME,
    );
    const sourceProcedurePath = join(sourceSkillsDirectory, ...allProcedurePathSegments);

    assert.equal(existsSync(installedProcedurePath), true);
    assert.equal(readFileSync(installedProcedurePath, 'utf8'), readFileSync(sourceProcedurePath, 'utf8'));
}


test('CONTENT_DIRECTORIES omits agents because that tree installs to the agents home', () => {
    assert.equal(CONTENT_DIRECTORIES.includes(MANAGED_AGENTS_DIRECTORY_NAME), false);
});

test('full install archives recorded retired agents and preserves third-party agents', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-agent-retirement-'));
    try {
        runInstaller(homeDirectory, []);
        const agentsDirectory = join(homeDirectory, '.agents', 'agents');
        const retiredPath = join(agentsDirectory, 'clean-coder.md');
        const pluginPath = join(agentsDirectory, 'poteto-agent.md');
        const activePath = join(agentsDirectory, 'AGENTS.md');
        const sourcePluginPath = join(PACKAGE_DIRECTORY, '.agents', 'agents', 'poteto-agent.md');
        assert.equal(readFileSync(pluginPath, 'utf8'), readFileSync(sourcePluginPath, 'utf8'));
        writeFileSync(retiredPath, 'recover this retired definition\n');
        writeFileSync(pluginPath, 'preserve this plugin definition\n');
        const manifestPath = join(homeDirectory, '.claude', '.claude-dev-env-manifest.json');
        const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
        manifest.files.push(retiredPath);
        manifest.files.push(activePath);
        writeFileSync(manifestPath, JSON.stringify(manifest));

        runInstaller(homeDirectory, []);

        assert.equal(existsSync(retiredPath), false);
        assert.ok(existsSync(activePath));
        const backupRoot = join(homeDirectory, '.claude', '.claude-dev-env-pruned');
        const backupNames = readdirSync(backupRoot, { recursive: true });
        const retiredBackup = backupNames.find(name => name.endsWith('clean-coder.md'));
        assert.ok(retiredBackup);
        assert.equal(readFileSync(join(backupRoot, retiredBackup), 'utf8'), 'recover this retired definition\n');
        assert.equal(readFileSync(pluginPath, 'utf8'), 'preserve this plugin definition\n');
        const updatedManifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
        assert.equal(updatedManifest.files.includes(retiredPath), false);
        runInstaller(homeDirectory, []);
        assert.equal(readFileSync(pluginPath, 'utf8'), 'preserve this plugin definition\n');
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

test('a full install writes skills and agents under .agents and points .claude at them', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-agents-home-'));
    const claudeHome = join(homeDirectory, '.claude');
    const agentsHome = join(homeDirectory, '.agents');
    const skillsInstallDirectory = join(agentsHome, MANAGED_SKILLS_DIRECTORY_NAME);
    const agentsInstallDirectory = join(agentsHome, MANAGED_AGENTS_DIRECTORY_NAME);
    const skillsLookupDirectory = join(claudeHome, MANAGED_SKILLS_DIRECTORY_NAME);
    const agentsLookupDirectory = join(claudeHome, MANAGED_AGENTS_DIRECTORY_NAME);
    try {
        runInstaller(homeDirectory, []);

        const canonicalSkillFile = join(
            skillsInstallDirectory, SHIPPED_SKILL_NAME, 'SKILL.md',
        );
        const lookupSkillFile = join(
            skillsLookupDirectory, SHIPPED_SKILL_NAME, 'SKILL.md',
        );
        const lookupEli5SkillFile = join(
            skillsLookupDirectory, ELI5_SKILL_NAME, 'SKILL.md',
        );
        const canonicalAgentFile = join(agentsInstallDirectory, SHIPPED_AGENT_FILE_NAME);
        const lookupAgentFile = join(agentsLookupDirectory, SHIPPED_AGENT_FILE_NAME);

        const webglSkillDirectory = join(skillsLookupDirectory, 'webgl-presents');
        assert.match(readFileSync(join(webglSkillDirectory, 'SKILL.md'), 'utf8'), /^name: webgl-presents$/m);
        assert.ok(existsSync(join(webglSkillDirectory, 'references', 'engine-architecture.md')));
        assert.ok(existsSync(join(webglSkillDirectory, 'scripts', 'bundle_single_html.py')));
        assert.ok(existsSync(join(webglSkillDirectory, 'scripts', 'config', 'webgl_bundle.py')));

        assert.equal(existsSync(canonicalSkillFile), true, 'skill file lives under .agents/skills');
        assert.equal(
            entryExistsWithoutFollowing(join(skillsInstallDirectory, ELI5_SKILL_NAME)),
            false,
            'a skill whose SKILL.md turns model invocation off stays out of .agents/skills',
        );
        assert.equal(lstatSync(join(skillsLookupDirectory, ELI5_SKILL_NAME)).isDirectory(), true);
        assert.match(readFileSync(lookupEli5SkillFile, 'utf8'), /^disable-model-invocation: true$/m);
        assert.equal(existsSync(canonicalAgentFile), true, 'agent file lives under .agents/agents');
        assert.equal(lstatSync(skillsLookupDirectory).isDirectory(), true);
        assert.equal(lstatSync(skillsLookupDirectory).isSymbolicLink(), false);
        assert.equal(lstatSync(join(skillsLookupDirectory, SHIPPED_SKILL_NAME)).isSymbolicLink(), true);
        assert.equal(
            isDirectoryPointerTo(
                join(skillsLookupDirectory, SHIPPED_SKILL_NAME),
                join(skillsInstallDirectory, SHIPPED_SKILL_NAME),
            ),
            true,
        );
        assert.equal(lstatSync(agentsLookupDirectory).isSymbolicLink(), true);
        assert.equal(
            isDirectoryPointerTo(agentsLookupDirectory, agentsInstallDirectory),
            true,
        );
        assert.equal(
            readFileSync(lookupSkillFile, 'utf8'),
            readFileSync(canonicalSkillFile, 'utf8'),
        );
        assert.equal(
            readFileSync(lookupEli5SkillFile, 'utf8'),
            readFileSync(join(PACKAGE_DIRECTORY, '.agents', MANAGED_SKILLS_DIRECTORY_NAME, ELI5_SKILL_NAME, 'SKILL.md'), 'utf8'),
        );
        assert.equal(realpathSync(lookupSkillFile), realpathSync(canonicalSkillFile));
        assertReviewProcedureInstallation({ skillsInstallDirectory: skillsLookupDirectory });
        const projectedAdvisorPaths = [
            join(skillsInstallDirectory, TEAM_ADVISOR_SKILL_NAME, 'SKILL.md'),
            join(claudeHome, 'docs', 'references', 'advisor-tool.md'),
            join(claudeHome, '_shared', 'advisor', 'advisor-protocol.md'),
            join(agentsInstallDirectory, 'poteto-agent.md'),
        ];
        for (const eachPath of projectedAdvisorPaths) {
            assert.ok(existsSync(eachPath), eachPath);
        }
        assert.equal(
            readFileSync(lookupAgentFile, 'utf8'),
            readFileSync(canonicalAgentFile, 'utf8'),
        );
        assert.equal(realpathSync(lookupAgentFile), realpathSync(canonicalAgentFile));
        assert.equal(
            lstatSync(skillsInstallDirectory).isSymbolicLink(),
            false,
            'the agents-home skills directory is a real directory',
        );
        assert.equal(
            lstatSync(agentsInstallDirectory).isSymbolicLink(),
            false,
            'the agents-home agents directory is a real directory',
        );
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

/**
 * @param {string} hubPath
 * @returns {string}
 */
function resolveHubImportTarget(hubPath) {
    const hubText = readFileSync(hubPath, 'utf8').trim();
    assert.match(hubText, /^@\S+$/, 'the Claude hub holds one import line');
    return resolve(dirname(hubPath), hubText.slice(1));
}

for (const eachLayout of [
    { label: 'default home', extraArguments: [], claudeHomeName: '.claude', agentsHomeName: '.agents' },
    {
        label: 'profile root',
        extraArguments: ['--target', '.claude-profile-a'],
        claudeHomeName: '.claude-profile-a',
        agentsHomeName: '.claude-profile-a.agents',
    },
]) {
    test(`a ${eachLayout.label} install loads the package guidance from the agents home through the Claude hub`, () => {
        const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-agents-hub-'));
        const claudeHome = join(homeDirectory, eachLayout.claudeHomeName);
        const sharedGuidancePath = join(homeDirectory, eachLayout.agentsHomeName, 'AGENTS.md');
        try {
            runInstaller(homeDirectory, eachLayout.extraArguments.map(
                (eachArgument) => (eachArgument.startsWith('.') ? join(homeDirectory, eachArgument) : eachArgument),
            ));

            assert.equal(
                readFileSync(sharedGuidancePath, 'utf8'),
                readFileSync(join(PACKAGE_DIRECTORY, 'AGENTS.md'), 'utf8'),
                'the package guidance lives once in the agents home',
            );
            assert.equal(
                resolveHubImportTarget(join(claudeHome, 'CLAUDE.md')),
                sharedGuidancePath,
                'the Claude hub import resolves to the shared guidance file',
            );
            assert.equal(
                existsSync(join(claudeHome, 'AGENTS.md')),
                false,
                'no second guidance copy lands in the Claude home',
            );
        } finally {
            rmSync(homeDirectory, { recursive: true, force: true });
        }
    });
}

test('a core install ships the page kit at the place each page guide names', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-page-kit-'));
    try {
        runInstaller(homeDirectory, ['--only', 'core']);
        for (const eachGuide of ['artifact-page', 'html-plan']) {
            const guideText = readFileSync(join(homeDirectory, '.claude', 'docs', 'templates', eachGuide, 'README.md'), 'utf8');
            const [, kitPath] = /`~\/([^`]+kit\.css)`/.exec(guideText);
            assert.match(readFileSync(join(homeDirectory, kitPath), 'utf8'), /^:root \{/, eachGuide);
        }
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

test('an upgrade moves the guidance copy an earlier install left in the Claude home into the run backup', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-agents-hub-upgrade-'));
    const claudeHome = join(homeDirectory, '.claude');
    const retiredGuidancePath = join(claudeHome, 'AGENTS.md');
    const retiredGuidanceText = 'guidance an earlier install copied here\n';
    try {
        runInstaller(homeDirectory, []);
        writeFileSync(retiredGuidancePath, retiredGuidanceText);
        const manifestPath = join(claudeHome, '.claude-dev-env-manifest.json');
        const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
        manifest.files.push(retiredGuidancePath);
        writeFileSync(manifestPath, JSON.stringify(manifest));

        runInstaller(homeDirectory, []);

        assert.equal(existsSync(retiredGuidancePath), false, 'the old Claude-home copy is gone');
        const backupRoot = join(claudeHome, '.claude-dev-env-pruned');
        const backupName = readdirSync(backupRoot, { recursive: true })
            .find(name => name.endsWith('AGENTS.md'));
        assert.ok(backupName, 'the old copy sits in the run backup');
        assert.equal(readFileSync(join(backupRoot, backupName), 'utf8'), retiredGuidanceText);
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

test('installs omit retired agents in each active agents home', () => {
    const runRoot = mkdtempSync(join(tmpdir(), 'cdev-active-roots-'));
    const homeDirectory = join(runRoot, 'home');
    const configRoot = join(runRoot, 'config-profile');
    const explicitRoot = join(runRoot, 'explicit-target');
    const inheritedProfilesRoot = join(runRoot, 'inherited-profiles');
    const inheritedProfileMarker = join(inheritedProfilesRoot, 'untouched.txt');
    mkdirSync(homeDirectory, { recursive: true });
    mkdirSync(inheritedProfilesRoot, { recursive: true });
    writeFileSync(inheritedProfileMarker, 'leave this profile root alone\n');
    try {
        const installCases = [
            {
                name: 'default',
                arguments: ['--only', 'core'],
                environment: { CLAUDE_CONFIG_DIR: undefined },
                managedRoot: join(homeDirectory, '.claude'),
                agentsHome: join(homeDirectory, '.agents'),
            },
            {
                name: 'CLAUDE_CONFIG_DIR',
                arguments: ['--only', 'core'],
                environment: { CLAUDE_CONFIG_DIR: configRoot },
                managedRoot: configRoot,
                agentsHome: `${configRoot}.agents`,
            },
            {
                name: 'named profile',
                arguments: ['--profile', 'editor', '--only', 'core'],
                environment: {
                    CLAUDE_CONFIG_DIR: undefined,
                    LLM_SETTINGS_PROFILES_ROOT: undefined,
                },
                managedRoot: join(homeDirectory, '.claude-profiles', 'editor'),
                agentsHome: join(homeDirectory, '.claude-profiles', 'editor.agents'),
            },
            {
                name: 'explicit target',
                arguments: ['--target', explicitRoot, '--only', 'core'],
                environment: { CLAUDE_CONFIG_DIR: configRoot },
                managedRoot: explicitRoot,
                agentsHome: `${explicitRoot}.agents`,
            },
        ];

        for (const eachInstallCase of installCases) {
            runInstaller(
                homeDirectory,
                eachInstallCase.arguments,
                {
                    LLM_SETTINGS_PROFILES_ROOT: inheritedProfilesRoot,
                    ...eachInstallCase.environment,
                },
            );
            for (const eachAgentFileName of RETIRED_AGENT_FILE_NAMES) {
                const installedAgentPath = join(
                    eachInstallCase.agentsHome,
                    MANAGED_AGENTS_DIRECTORY_NAME,
                    eachAgentFileName,
                );
                assert.equal(
                    existsSync(installedAgentPath),
                    false,
                    `${eachInstallCase.name}: retired agent is absent`,
                );
            }
            assert.equal(
                isDirectoryPointerTo(
                    join(eachInstallCase.managedRoot, MANAGED_AGENTS_DIRECTORY_NAME),
                    join(eachInstallCase.agentsHome, MANAGED_AGENTS_DIRECTORY_NAME),
                ),
                true,
                `${eachInstallCase.name}: lookup path points to the active agents home`,
            );
        }
        assert.equal(
            readFileSync(inheritedProfileMarker, 'utf8'),
            'leave this profile root alone\n',
            'an inherited profile root stays untouched',
        );
        assert.equal(
            existsSync(join(inheritedProfilesRoot, 'editor')),
            false,
            'the named profile does not use the inherited profile root',
        );
    } finally {
        rmSync(runRoot, { recursive: true, force: true });
    }
});

test('a personal skill folder under .claude stays in the Claude folder and is not copied into .agents', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-agents-relocate-'));
    const claudeHome = join(homeDirectory, '.claude');
    const skillsLookupDirectory = join(claudeHome, MANAGED_SKILLS_DIRECTORY_NAME);
    const personalSkillFile = join(
        skillsLookupDirectory, PERSONAL_SKILL_NAME, 'notes.md',
    );
    try {
        mkdirSync(join(skillsLookupDirectory, PERSONAL_SKILL_NAME), { recursive: true });
        writeFileSync(personalSkillFile, 'keep this personal skill\n');

        runInstaller(homeDirectory, []);

        const canonicalPersonalFile = join(
            homeDirectory, '.agents', MANAGED_SKILLS_DIRECTORY_NAME,
            PERSONAL_SKILL_NAME, 'notes.md',
        );
        assert.equal(lstatSync(join(claudeHome, MANAGED_SKILLS_DIRECTORY_NAME)).isSymbolicLink(), false);
        assert.equal(
            lstatSync(join(claudeHome, MANAGED_SKILLS_DIRECTORY_NAME, PERSONAL_SKILL_NAME)).isSymbolicLink(),
            false,
            'the personal skill stays a folder in the Claude folder, not a link',
        );
        assert.equal(existsSync(canonicalPersonalFile), false, 'the personal skill is not copied into .agents');
        assert.equal(
            readFileSync(join(claudeHome, MANAGED_SKILLS_DIRECTORY_NAME, PERSONAL_SKILL_NAME, 'notes.md'), 'utf8'),
            'keep this personal skill\n',
        );
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

test('uninstall removes the shipped skills and keeps a personal skill in the Claude folder', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-agents-uninstall-'));
    const claudeHome = join(homeDirectory, '.claude');
    const skillsLookupDirectory = join(claudeHome, MANAGED_SKILLS_DIRECTORY_NAME);
    try {
        mkdirSync(join(skillsLookupDirectory, PERSONAL_SKILL_NAME), { recursive: true });
        writeFileSync(
            join(skillsLookupDirectory, PERSONAL_SKILL_NAME, 'notes.md'),
            'keep this personal skill\n',
        );
        runInstaller(homeDirectory, []);
        runInstaller(homeDirectory, ['--uninstall']);

        const shippedSkillFile = join(
            homeDirectory, '.agents', MANAGED_SKILLS_DIRECTORY_NAME,
            SHIPPED_SKILL_NAME, 'SKILL.md',
        );
        const personalSkillFile = join(
            homeDirectory, '.agents', MANAGED_SKILLS_DIRECTORY_NAME,
            PERSONAL_SKILL_NAME, 'notes.md',
        );
        assert.equal(existsSync(shippedSkillFile), false);
        assert.equal(existsSync(personalSkillFile), false, 'a personal skill never enters .agents');
        assert.equal(
            entryExistsWithoutFollowing(join(claudeHome, MANAGED_SKILLS_DIRECTORY_NAME, SHIPPED_SKILL_NAME)),
            false,
            'the shipped skill link is removed',
        );
        assert.equal(
            lstatSync(join(claudeHome, MANAGED_SKILLS_DIRECTORY_NAME)).isSymbolicLink(),
            false,
            'the Claude skills folder stays a folder, not a link',
        );
        assert.equal(
            readFileSync(join(claudeHome, MANAGED_SKILLS_DIRECTORY_NAME, PERSONAL_SKILL_NAME, 'notes.md'), 'utf8'),
            'keep this personal skill\n',
        );
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

test('an old skills pointer becomes a folder that links each shipped skill', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-agents-migrate-'));
    const claudeHome = join(homeDirectory, '.claude');
    const agentsSkillsDirectory = join(homeDirectory, '.agents', MANAGED_SKILLS_DIRECTORY_NAME);
    const skillsLookupDirectory = join(claudeHome, MANAGED_SKILLS_DIRECTORY_NAME);
    try {
        runInstaller(homeDirectory, []);
        rmSync(skillsLookupDirectory, { recursive: true, force: true });
        symlinkSync(agentsSkillsDirectory, skillsLookupDirectory, 'dir');
        assert.equal(lstatSync(skillsLookupDirectory).isSymbolicLink(), true);

        runInstaller(homeDirectory, []);

        assert.equal(lstatSync(skillsLookupDirectory).isSymbolicLink(), false);
        assert.equal(
            isDirectoryPointerTo(
                join(skillsLookupDirectory, SHIPPED_SKILL_NAME),
                join(agentsSkillsDirectory, SHIPPED_SKILL_NAME),
            ),
            true,
        );
        assert.equal(
            readFileSync(join(skillsLookupDirectory, SHIPPED_SKILL_NAME, 'SKILL.md'), 'utf8'),
            readFileSync(join(agentsSkillsDirectory, SHIPPED_SKILL_NAME, 'SKILL.md'), 'utf8'),
        );
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

test('full install links enabled plugin skills into agents skills and removes them when disabled', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-agents-plugin-links-'));
    const claudeHome = join(homeDirectory, '.claude');
    const agentsSkillsDirectory = join(homeDirectory, '.agents', MANAGED_SKILLS_DIRECTORY_NAME);
    const skillsLookupDirectory = join(claudeHome, MANAGED_SKILLS_DIRECTORY_NAME);
    const cachedPluginRoot = join(claudeHome, 'plugins', 'cache', 'pstack-claude', 'pstack', '0.9.155');
    const cachedSkillDirectory = join(cachedPluginRoot, 'skills', 'poteto-mode');
    const settingsPath = join(claudeHome, 'settings.json');
    try {
        mkdirSync(cachedSkillDirectory, { recursive: true });
        writeFileSync(join(cachedSkillDirectory, 'SKILL.md'), '---\nname: poteto-mode\n---\n');
        writeFileSync(
            join(claudeHome, 'plugins', 'installed_plugins.json'),
            JSON.stringify({
                version: 2,
                plugins: {
                    'pstack@pstack-claude': [
                        {
                            scope: 'user',
                            installPath: cachedPluginRoot,
                            version: '0.9.155',
                            lastUpdated: '2026-12-14T00:00:00.000Z',
                        },
                    ],
                },
            }, null, 2),
        );
        writeFileSync(
            settingsPath,
            JSON.stringify({ enabledPlugins: { 'pstack@pstack-claude': true } }, null, 2),
        );

        runInstaller(homeDirectory, []);

        const linkedSkillPath = join(agentsSkillsDirectory, 'poteto-mode');
        assert.equal(entryExistsWithoutFollowing(linkedSkillPath), true);
        assert.equal(lstatSync(linkedSkillPath).isSymbolicLink(), true);
        assert.equal(realpathSync(linkedSkillPath), realpathSync(cachedSkillDirectory));
        assert.equal(entryExistsWithoutFollowing(join(skillsLookupDirectory, 'poteto-mode')), false);

        runInstaller(homeDirectory, []);

        assert.equal(lstatSync(linkedSkillPath).isSymbolicLink(), true);
        assert.equal(realpathSync(linkedSkillPath), realpathSync(cachedSkillDirectory));

        const updatedSettings = JSON.parse(readFileSync(settingsPath, 'utf8'));
        updatedSettings.enabledPlugins['pstack@pstack-claude'] = false;
        writeFileSync(settingsPath, JSON.stringify(updatedSettings, null, 2));

        runInstaller(homeDirectory, []);

        assert.equal(entryExistsWithoutFollowing(linkedSkillPath), false);
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

test('full install installs Claude marketplace plugins at user scope and links their skills into agents skills', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-agents-plugin-scope-'));
    const shimDirectory = join(homeDirectory, 'shim-bin');
    const claudeHome = join(homeDirectory, '.claude');
    const agentsSkillsDirectory = join(homeDirectory, '.agents', MANAGED_SKILLS_DIRECTORY_NAME);
    const skillsLookupDirectory = join(claudeHome, MANAGED_SKILLS_DIRECTORY_NAME);
    const fakeScriptPath = join(shimDirectory, 'fake-claude.mjs');
    const shimPath = join(shimDirectory, process.platform === 'win32' ? 'fake-claude.cmd' : 'fake-claude');
    const absentCodexPath = join(shimDirectory, 'missing-codex');
    try {
        mkdirSync(shimDirectory, { recursive: true });
        writeFileSync(
            fakeScriptPath,
            [
                "import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';",
                "import { join } from 'node:path';",
                'const args = process.argv.slice(2);',
                'const claudeHome = process.env.CLAUDE_CONFIG_DIR;',
                "if (args[0] === 'plugin' && args[1] === 'install') {",
                "    const hasUserScope = args.includes('--scope') && args[args.indexOf('--scope') + 1] === 'user';",
                '    if (!hasUserScope) {',
                "        console.error('missing --scope user on plugin install');",
                '        process.exit(1);',
                '    }',
                "    const pluginId = args[2];",
                "    const [pluginName, marketplaceName] = pluginId.split('@');",
                "    const cacheRoot = join(claudeHome, 'plugins', 'cache', marketplaceName, pluginName, '1.0.0');",
                "    const skillDir = join(cacheRoot, 'skills', 'poteto-mode');",
                '    mkdirSync(skillDir, { recursive: true });',
                "    writeFileSync(join(skillDir, 'SKILL.md'), '---\\nname: poteto-mode\\n---\\n');",
                "    const installedPath = join(claudeHome, 'plugins', 'installed_plugins.json');",
                "    writeFileSync(installedPath, JSON.stringify({ version: 2, plugins: { [pluginId]: [{ scope: 'user', installPath: cacheRoot, version: '1.0.0', lastUpdated: '2026-12-14T00:00:00.000Z' }] } }, null, 2));",
                "    const settingsPath = join(claudeHome, 'settings.json');",
                "    const settings = existsSync(settingsPath) ? JSON.parse(readFileSync(settingsPath, 'utf8')) : {};",
                '    settings.enabledPlugins = { ...(settings.enabledPlugins || {}), [pluginId]: true };',
                '    writeFileSync(settingsPath, JSON.stringify(settings, null, 2));',
                '}',
            ].join('\n'),
        );
        if (process.platform === 'win32') {
            writeFileSync(shimPath, `@echo off\r\n"${process.execPath}" "${fakeScriptPath}" %*\r\n`);
        } else {
            writeFileSync(shimPath, `#!/bin/sh\nexec "${process.execPath}" "${fakeScriptPath}" "$@"\n`, { mode: 0o755 });
        }

        runInstaller(homeDirectory, [], {
            CDE_INSTALL_PSTACK: '1',
            CDE_CLAUDE_EXECUTABLE: shimPath,
            CDE_CODEX_EXECUTABLE: absentCodexPath,
        });

        const linkedSkillPath = join(agentsSkillsDirectory, 'poteto-mode');
        const expectedCacheSkill = join(
            claudeHome, 'plugins', 'cache', 'pstack-claude', 'pstack', '1.0.0', 'skills', 'poteto-mode',
        );
        assert.equal(entryExistsWithoutFollowing(linkedSkillPath), true);
        assert.equal(lstatSync(linkedSkillPath).isSymbolicLink(), true);
        assert.equal(realpathSync(linkedSkillPath), realpathSync(expectedCacheSkill));
        assert.equal(entryExistsWithoutFollowing(join(skillsLookupDirectory, 'poteto-mode')), false);
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

test('full install links account-synced plugin skills into agents skills without marketplace settings', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-agents-synced-plugin-'));
    const claudeHome = join(homeDirectory, '.claude');
    const agentsSkillsDirectory = join(homeDirectory, '.agents', MANAGED_SKILLS_DIRECTORY_NAME);
    const skillsLookupDirectory = join(claudeHome, MANAGED_SKILLS_DIRECTORY_NAME);
    const syncedAccountDirectory = join(claudeHome, 'plugins', 'synced', 'org_account');
    const syncedSkillDirectory = join(syncedAccountDirectory, 'pstack', 'skills', 'poteto-mode');
    try {
        mkdirSync(syncedSkillDirectory, { recursive: true });
        writeFileSync(join(syncedSkillDirectory, 'SKILL.md'), '---\nname: poteto-mode\n---\n');
        writeFileSync(
            join(syncedAccountDirectory, 'manifest.json'),
            JSON.stringify({
                plugins: [
                    {
                        name: 'pstack',
                        marketplaceName: 'pstack-claude',
                        updatedAt: '2026-12-14T00:58:26Z',
                    },
                ],
            }, null, 2),
        );

        runInstaller(homeDirectory, []);

        const linkedSkillPath = join(agentsSkillsDirectory, 'poteto-mode');
        assert.equal(entryExistsWithoutFollowing(linkedSkillPath), true);
        assert.equal(lstatSync(linkedSkillPath).isSymbolicLink(), true);
        assert.equal(realpathSync(linkedSkillPath), realpathSync(syncedSkillDirectory));
        assert.equal(entryExistsWithoutFollowing(join(skillsLookupDirectory, 'poteto-mode')), false);
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

test('a link left behind by a retired skill is removed on the next install', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-agents-retired-link-'));
    const claudeHome = join(homeDirectory, '.claude');
    const agentsSkillsDirectory = join(homeDirectory, '.agents', MANAGED_SKILLS_DIRECTORY_NAME);
    const skillsLookupDirectory = join(claudeHome, MANAGED_SKILLS_DIRECTORY_NAME);
    try {
        runInstaller(homeDirectory, []);
        symlinkSync(
            join(agentsSkillsDirectory, 'retired-skill'),
            join(skillsLookupDirectory, 'retired-skill'),
            'dir',
        );

        runInstaller(homeDirectory, []);

        assert.equal(entryExistsWithoutFollowing(join(skillsLookupDirectory, 'retired-skill')), false);
        assert.equal(
            isDirectoryPointerTo(
                join(skillsLookupDirectory, SHIPPED_SKILL_NAME),
                join(agentsSkillsDirectory, SHIPPED_SKILL_NAME),
            ),
            true,
        );
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

test('an install moves an earlier agents-home copy of a model-invocation-off skill into the run backup', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-agents-claude-only-'));
    const claudeHome = join(homeDirectory, '.claude');
    const agentsSkillsDirectory = join(homeDirectory, '.agents', MANAGED_SKILLS_DIRECTORY_NAME);
    const skillsLookupDirectory = join(claudeHome, MANAGED_SKILLS_DIRECTORY_NAME);
    const plantedSkillDirectory = join(agentsSkillsDirectory, ELI5_SKILL_NAME);
    const lookupSkillDirectory = join(skillsLookupDirectory, ELI5_SKILL_NAME);
    try {
        runInstaller(homeDirectory, []);
        rmSync(lookupSkillDirectory, { recursive: true, force: true });
        mkdirSync(plantedSkillDirectory, { recursive: true });
        writeFileSync(join(plantedSkillDirectory, 'SKILL.md'), 'an earlier agents-home copy\n');
        symlinkSync(plantedSkillDirectory, lookupSkillDirectory, 'dir');

        runInstaller(homeDirectory, []);

        assert.equal(entryExistsWithoutFollowing(plantedSkillDirectory), false);
        assert.equal(lstatSync(lookupSkillDirectory).isDirectory(), true);
        assert.match(readFileSync(join(lookupSkillDirectory, 'SKILL.md'), 'utf8'), /^disable-model-invocation: true$/m);
        const backupRoot = join(claudeHome, '.claude-dev-env-pruned');
        const backupEntries = readdirSync(backupRoot, { recursive: true }).map(String);
        const movedCopy = backupEntries.find(
            eachEntry => eachEntry.endsWith(join('agents-home', MANAGED_SKILLS_DIRECTORY_NAME, ELI5_SKILL_NAME, 'SKILL.md')),
        );
        assert.ok(movedCopy, 'the earlier agents-home copy is recoverable from the run backup');
        assert.equal(readFileSync(join(backupRoot, movedCopy), 'utf8'), 'an earlier agents-home copy\n');
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

test('an install returns a skill to the agents home once its SKILL.md stops turning model invocation off', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cdev-agents-flag-removed-'));
    const claudeHome = join(homeDirectory, '.claude');
    const agentsSkillsDirectory = join(homeDirectory, '.agents', MANAGED_SKILLS_DIRECTORY_NAME);
    const skillsLookupDirectory = join(claudeHome, MANAGED_SKILLS_DIRECTORY_NAME);
    const agentsSkillDirectory = join(agentsSkillsDirectory, SHIPPED_SKILL_NAME);
    const lookupSkillDirectory = join(skillsLookupDirectory, SHIPPED_SKILL_NAME);
    try {
        runInstaller(homeDirectory, []);
        unlinkSync(lookupSkillDirectory);
        renameSync(agentsSkillDirectory, lookupSkillDirectory);
        const manifestPath = join(claudeHome, '.claude-dev-env-manifest.json');
        const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
        manifest.files = manifest.files
            .filter(eachPath => resolve(eachPath) !== resolve(lookupSkillDirectory))
            .map(eachPath => eachPath.startsWith(`${agentsSkillDirectory}${sep}`)
                ? join(lookupSkillDirectory, eachPath.slice(agentsSkillDirectory.length + 1))
                : eachPath);
        writeFileSync(manifestPath, JSON.stringify(manifest));

        runInstaller(homeDirectory, []);

        assert.equal(lstatSync(agentsSkillDirectory).isDirectory(), true);
        assert.equal(isDirectoryPointerTo(lookupSkillDirectory, agentsSkillDirectory), true);
        assert.equal(
            readFileSync(join(agentsSkillDirectory, 'SKILL.md'), 'utf8'),
            readFileSync(join(PACKAGE_DIRECTORY, '.agents', MANAGED_SKILLS_DIRECTORY_NAME, SHIPPED_SKILL_NAME, 'SKILL.md'), 'utf8'),
        );
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});
