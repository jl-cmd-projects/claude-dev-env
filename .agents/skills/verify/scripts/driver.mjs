#!/usr/bin/env node
/**
 * Smoke driver for the claude-dev-env installer.
 *
 * The installer (bin/install.mjs) writes into os.homedir()/.claude and
 * os.homedir()/.agents and has
 * three global side effects: it copies files under ~/.claude/ and ~/.agents/, sets
 * `git config --global core.hooksPath`, and writes ~/.mypy.ini. There is no
 * flag to redirect the target, so this driver isolates every side effect by
 * spawning the installer with HOME, USERPROFILE, CODEX_HOME, and
 * GIT_CONFIG_GLOBAL all pointed at a throwaway sandbox directory. Node's
 * os.homedir() follows
 * USERPROFILE on Windows and HOME on POSIX, so setting both redirects the
 * install target on either platform without touching the real ~/.claude/.
 *
 * The isolated GIT_CONFIG_GLOBAL is seeded with `safe.directory = *` so the
 * installer's `git status` source-conflict guard runs even when the checkout
 * lives somewhere git flags as dubious ownership (for example a UNC network
 * share), while the installer's `git config --global core.hooksPath` write
 * still lands only in the sandbox config.
 *
 * It runs `--help`, a full install, and `--uninstall`, and asserts the
 * observable result of each against the sandbox tree. Exit code 0 means
 * every assertion held.
 *
 * Usage: node .agents/skills/verify/scripts/driver.mjs
 */

import { spawnSync } from 'node:child_process';
import {
    mkdtempSync,
    existsSync,
    lstatSync,
    readFileSync,
    realpathSync,
    writeFileSync,
    readdirSync,
    rmSync,
} from 'node:fs';
import { join, resolve, dirname } from 'node:path';
import { tmpdir } from 'node:os';
import { fileURLToPath } from 'node:url';

/**
 * Resolve the package paths the driver spawns, given the directory holding this
 * file. The driver sits four levels below the repository root at
 * `.agents/skills/verify/scripts/`.
 *
 * @param {string} driverDirectory Directory holding this driver file.
 * @returns {{repositoryRoot: string, packageRoot: string, installEntry: string}} The resolved roots and the installer entry point.
 */
export function resolveDriverPaths(driverDirectory) {
    const repositoryRoot = resolve(driverDirectory, '..', '..', '..', '..');
    const packageRoot = join(repositoryRoot, 'packages', 'claude-dev-env');
    return {
        repositoryRoot,
        packageRoot,
        installEntry: join(packageRoot, 'bin', 'install.mjs'),
    };
}

const DRIVER_DIRECTORY = dirname(fileURLToPath(import.meta.url));
const { packageRoot: PACKAGE_ROOT, installEntry: INSTALL_ENTRY } = resolveDriverPaths(DRIVER_DIRECTORY);

const CLAUDE_HOME_POINTER_PATTERN = /`~\/\.claude\/([^`]+\.md)`/g;

/**
 * Read the installed shared guidance and resolve every file it points to.
 *
 * The guidance names each pointer as a backticked `~/.claude/...` path, so a
 * fresh install passes when every pointed-to file exists under the installed
 * Claude home.
 *
 * @param {string} guidancePath Installed `~/.agents/AGENTS.md` path.
 * @param {string} claudeHome Installed `~/.claude` directory.
 * @returns {{allPointerPaths: string[], allMissingPaths: string[]}} The pointer resolution.
 */
export function inspectInstalledGuidance(guidancePath, claudeHome) {
    if (!existsSync(guidancePath)) {
        return { allPointerPaths: [], allMissingPaths: [guidancePath] };
    }
    const guidanceText = readFileSync(guidancePath, 'utf8');
    const allPointerPaths = [...new Set(
        [...guidanceText.matchAll(CLAUDE_HOME_POINTER_PATTERN)].map((match) => join(claudeHome, ...match[1].split('/'))),
    )];
    return {
        allPointerPaths,
        allMissingPaths: allPointerPaths.filter((eachPath) => !existsSync(eachPath)),
    };
}

/**
 * Verify that model-invocable skills link to `.agents/skills` and named-only skills stay in `.claude/skills` and `skills.json`.
 *
 * @param {string} skillsDirectory Installed `~/.claude/skills` directory.
 * @param {string} agentsHomeSkillsDirectory Installed `~/.agents/skills` directory.
 * @param {string} antigravityManifestPath Installed `~/.gemini/config/skills.json` path.
 * @returns {{ passed: boolean, linkedSkills: import('node:fs').Dirent[], directSkills: import('node:fs').Dirent[] }}
 */
export function inspectInstalledSkills(skillsDirectory, agentsHomeSkillsDirectory, antigravityManifestPath) {
    if (!existsSync(skillsDirectory) || !lstatSync(skillsDirectory).isDirectory()) {
        return { passed: false, linkedSkills: [], directSkills: [] };
    }
    const installedSkills = readdirSync(skillsDirectory, { withFileTypes: true })
        .filter((entry) => entry.isDirectory() || entry.isSymbolicLink());
    const linkedSkills = installedSkills.filter((entry) => entry.isSymbolicLink());
    const directSkills = installedSkills.filter((entry) => !entry.isSymbolicLink());
    const antigravityManifest = existsSync(antigravityManifestPath)
        ? JSON.parse(readFileSync(antigravityManifestPath, 'utf8'))
        : null;
    const normalizeManifestPath = (value) => {
        if (typeof value !== 'string' || !value.trim()) return '';
        const normalized = resolve(value.replace(/^\\\\\?\\UNC\\/i, '\\\\').replace(/^\\\\\?\\/, '')).replaceAll('\\', '/');
        return process.platform === 'win32' ? normalized.toLowerCase() : normalized;
    };
    const expectedSkillsPath = normalizeManifestPath(skillsDirectory);
    const manifestNames = new Set(
        Array.isArray(antigravityManifest?.entries)
            ? antigravityManifest.entries
                .filter((item) => normalizeManifestPath(item?.path) === expectedSkillsPath)
                .flatMap((item) => (Array.isArray(item?.include_only) ? item.include_only : []))
            : [],
    );
    const passed = linkedSkills.length > 0
        && linkedSkills.every((entry) => existsSync(join(skillsDirectory, entry.name))
            && existsSync(join(agentsHomeSkillsDirectory, entry.name))
            && realpathSync.native(join(skillsDirectory, entry.name)) === realpathSync.native(join(agentsHomeSkillsDirectory, entry.name)))
        && directSkills.every((entry) => entry.isDirectory()
            && !existsSync(join(agentsHomeSkillsDirectory, entry.name))
            && manifestNames.has(entry.name));
    return { passed, linkedSkills, directSkills };
}

const checks = [];

function record(label, passed, detail) {
    checks.push({ label, passed, detail });
    const mark = passed ? 'PASS' : 'FAIL';
    console.log(`  [${mark}] ${label}${detail ? ` — ${detail}` : ''}`);
}

function collectFilesRecursive(directory) {
    const collected = [];
    if (!existsSync(directory)) return collected;
    for (const entry of readdirSync(directory, { withFileTypes: true })) {
        const entryPath = join(directory, entry.name);
        if (entry.isDirectory()) {
            collected.push(...collectFilesRecursive(entryPath));
        } else {
            collected.push(entryPath);
        }
    }
    return collected;
}

function runInstaller(sandboxHome, installerArguments) {
    const gitConfigGlobal = join(sandboxHome, '.gitconfig-sandbox');
    const installerRun = spawnSync(process.execPath, [INSTALL_ENTRY, ...installerArguments], {
        cwd: PACKAGE_ROOT,
        encoding: 'utf8',
        env: {
            ...process.env,
            HOME: sandboxHome,
            USERPROFILE: sandboxHome,
            CODEX_HOME: join(sandboxHome, '.codex'),
            GIT_CONFIG_GLOBAL: gitConfigGlobal,
        },
    });
    return installerRun;
}

function main() {
    const sandboxHome = mkdtempSync(join(tmpdir(), 'cde-driver-'));
    const claudeHome = join(sandboxHome, '.claude');
    writeFileSync(join(sandboxHome, '.gitconfig-sandbox'), '[safe]\n\tdirectory = *\n');
    console.log(`Sandbox HOME: ${sandboxHome}`);
    console.log(`Install entry: ${INSTALL_ENTRY}\n`);

    try {
        console.log('Step 1: node bin/install.mjs --help');
        const help = runInstaller(sandboxHome, ['--help']);
        record('--help exits 0', help.status === 0, `exit=${help.status}`);
        record('--help prints usage', /Usage:/.test(help.stdout), '');
        record('--help wrote nothing to ~/.claude', !existsSync(claudeHome), '');

        console.log('\nStep 2: node bin/install.mjs (full install)');
        const install = runInstaller(sandboxHome, []);
        if (install.status !== 0) {
            console.log(install.stdout);
            console.log(install.stderr);
        }
        record('install exits 0', install.status === 0, `exit=${install.status}`);

        const manifestPath = join(claudeHome, '.claude-dev-env-manifest.json');
        let manifest = null;
        if (existsSync(manifestPath)) {
            manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
        }
        record('manifest written', manifest !== null, manifestPath);
        record(
            'manifest names this package',
            manifest?.package === 'claude-dev-env',
            manifest ? `package=${manifest.package} version=${manifest.version}` : 'missing',
        );
        record(
            'manifest tracks installed files',
            Array.isArray(manifest?.files) && manifest.files.length > 0,
            manifest?.files ? `${manifest.files.length} files` : 'none',
        );

        const skillsDirectory = join(claudeHome, 'skills');
        const agentsHomeSkillsDirectory = join(sandboxHome, '.agents', 'skills');
        const installedSkills = existsSync(skillsDirectory)
            ? readdirSync(skillsDirectory, { withFileTypes: true }).filter((entry) => entry.isDirectory() || entry.isSymbolicLink())
            : [];
        record('skills installed', installedSkills.length > 0, `${installedSkills.length} skill dirs`);
        record(
            'skills live under ~/.agents/skills',
            existsSync(agentsHomeSkillsDirectory)
                && installedSkills.some((entry) => existsSync(join(agentsHomeSkillsDirectory, entry.name))),
            agentsHomeSkillsDirectory,
        );
        const antigravityManifestPath = join(sandboxHome, '.gemini', 'config', 'skills.json');
        const skillLayout = inspectInstalledSkills(skillsDirectory, agentsHomeSkillsDirectory, antigravityManifestPath);
        const { linkedSkills, directSkills } = skillLayout;
        record(
            '~/.claude/skills links model-invocable skills and isolates named-only skills',
            skillLayout.passed,
            `${linkedSkills.length} linked, ${directSkills.length} named-only`,
        );
        const sampleSkillName = linkedSkills.find((entry) => existsSync(join(skillsDirectory, entry.name, 'SKILL.md')))?.name;
        if (sampleSkillName) {
            const lookupSkillPath = join(skillsDirectory, sampleSkillName, 'SKILL.md');
            const canonicalSkillPath = join(agentsHomeSkillsDirectory, sampleSkillName, 'SKILL.md');
            record(
                'skill files match through the lookup pointer',
                existsSync(lookupSkillPath)
                    && existsSync(canonicalSkillPath)
                    && realpathSync.native(lookupSkillPath) === realpathSync.native(canonicalSkillPath),
                sampleSkillName,
            );
        } else {
            record('skill files match through the lookup pointer', false, 'no skill dirs');
        }

        const agentsLookupDirectory = join(claudeHome, 'agents');
        const agentsHomeAgentsDirectory = join(sandboxHome, '.agents', 'agents');
        record(
            'agents live under ~/.agents/agents',
            existsSync(agentsHomeAgentsDirectory)
                && readdirSync(agentsHomeAgentsDirectory).some((name) => name.endsWith('.md')),
            agentsHomeAgentsDirectory,
        );
        record(
            '~/.claude/agents is a directory pointer',
            existsSync(agentsLookupDirectory) && lstatSync(agentsLookupDirectory).isSymbolicLink(),
            agentsLookupDirectory,
        );

        const hookFiles = collectFilesRecursive(join(claudeHome, 'hooks')).filter((file) =>
            file.endsWith('.py'),
        );
        record('hook scripts installed', hookFiles.length > 0, `${hookFiles.length} .py files`);

        const ruleFiles = existsSync(join(claudeHome, 'rules'))
            ? readdirSync(join(claudeHome, 'rules')).filter((name) => name.endsWith('.md'))
            : [];
        record('rules installed', ruleFiles.length > 0, `${ruleFiles.length} .md files`);

        record('CLAUDE.md hub installed', existsSync(join(claudeHome, 'CLAUDE.md')), '');

        const installedGuidance = inspectInstalledGuidance(join(sandboxHome, '.agents', 'AGENTS.md'), claudeHome);
        record(
            'every file installed AGENTS.md points to is installed',
            installedGuidance.allPointerPaths.length > 0 && installedGuidance.allMissingPaths.length === 0,
            installedGuidance.allMissingPaths.length > 0
                ? `missing: ${installedGuidance.allMissingPaths.join(', ')}`
                : `${installedGuidance.allPointerPaths.length} pointed-to files`,
        );

        const settingsPath = join(claudeHome, 'settings.json');
        let managedHookCount = 0;
        if (existsSync(settingsPath)) {
            const settings = JSON.parse(readFileSync(settingsPath, 'utf8'));
            for (const matcherGroups of Object.values(settings.hooks ?? {})) {
                for (const group of matcherGroups) {
                    for (const hook of group.hooks ?? []) {
                        if ((hook.command ?? '').replace(/\\/g, '/').includes('/.claude/hooks')) {
                            managedHookCount += 1;
                        }
                    }
                }
            }
        }
        record('settings.json carries managed hooks', managedHookCount > 0, `${managedHookCount} hook commands`);

        const gitConfigGlobalPath = join(sandboxHome, '.gitconfig-sandbox');
        const gitHooksPathRedirectedIntoSandbox =
            existsSync(gitConfigGlobalPath) &&
            readFileSync(gitConfigGlobalPath, 'utf8').replace(/\\/g, '/').includes('/.claude/hooks/git-hooks');
        record(
            'global git hooksPath isolated to sandbox',
            gitHooksPathRedirectedIntoSandbox,
            'GIT_CONFIG_GLOBAL kept the global ~/.gitconfig untouched',
        );

        const sampleInstalledFile = manifest?.files?.find((file) => existsSync(file));

        console.log('\nStep 3: node bin/install.mjs --uninstall');
        const uninstall = runInstaller(sandboxHome, ['--uninstall']);
        if (uninstall.status !== 0) {
            console.log(uninstall.stdout);
            console.log(uninstall.stderr);
        }
        record('uninstall exits 0', uninstall.status === 0, `exit=${uninstall.status}`);
        record('manifest removed', !existsSync(manifestPath), '');
        record(
            'tracked file removed',
            sampleInstalledFile ? !existsSync(sampleInstalledFile) : false,
            sampleInstalledFile ? sampleInstalledFile : 'no sample file captured',
        );
    } finally {
        rmSync(sandboxHome, { recursive: true, force: true });
        console.log(`\nSandbox removed: ${sandboxHome}`);
    }

    const failures = checks.filter((check) => !check.passed);
    console.log(`\n${checks.length - failures.length}/${checks.length} checks passed.`);
    if (failures.length > 0) {
        console.log('FAILED:');
        for (const failure of failures) {
            console.log(`  - ${failure.label}`);
        }
        process.exit(1);
    }
    console.log('ALL CHECKS PASSED');
}

if (process.argv[1] && realpathSync(resolve(process.argv[1])) === fileURLToPath(import.meta.url)) {
    main();
}
