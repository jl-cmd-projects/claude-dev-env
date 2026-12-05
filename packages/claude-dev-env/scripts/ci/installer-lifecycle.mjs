#!/usr/bin/env node

import {
    existsSync,
    lstatSync,
    readFileSync,
    realpathSync,
    readdirSync,
} from 'node:fs';
import { join } from 'node:path';
import {
    INSTALL_ENTRY,
    SANDBOX_GIT_CONFIG_NAME,
    createScratchHome,
    removeScratchHome,
    runInstaller,
} from './scratch-home-install.mjs';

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

function main() {
    const sandboxHome = createScratchHome();
    const claudeHome = join(sandboxHome, '.claude');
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
            ? readdirSync(skillsDirectory, { withFileTypes: true }).filter((entry) => entry.isSymbolicLink())
            : [];
        record('skills installed', installedSkills.length > 0, `${installedSkills.length} skill links`);
        record(
            'skills live under ~/.agents/skills',
            existsSync(agentsHomeSkillsDirectory)
                && installedSkills.some((entry) => existsSync(join(agentsHomeSkillsDirectory, entry.name))),
            agentsHomeSkillsDirectory,
        );
        record(
            '~/.claude/skills is a folder of skill links',
            existsSync(skillsDirectory)
                && lstatSync(skillsDirectory).isDirectory()
                && installedSkills.length > 0
                && installedSkills.every((entry) => existsSync(join(skillsDirectory, entry.name))
                    && existsSync(join(agentsHomeSkillsDirectory, entry.name))
                    && realpathSync.native(join(skillsDirectory, entry.name)) === realpathSync.native(join(agentsHomeSkillsDirectory, entry.name))),
            skillsDirectory,
        );
        const sampleSkillName = installedSkills.find((entry) => existsSync(join(skillsDirectory, entry.name, 'SKILL.md')))?.name;
        if (sampleSkillName) {
            const lookupSkillPath = join(skillsDirectory, sampleSkillName, 'SKILL.md');
            const canonicalSkillPath = join(agentsHomeSkillsDirectory, sampleSkillName, 'SKILL.md');
            record(
                'skill files match through the lookup link',
                existsSync(lookupSkillPath)
                    && existsSync(canonicalSkillPath)
                    && realpathSync.native(lookupSkillPath) === realpathSync.native(canonicalSkillPath),
                sampleSkillName,
            );
        } else {
            record('skill files match through the lookup link', false, 'no skill links');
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

        const gitConfigGlobalPath = join(sandboxHome, SANDBOX_GIT_CONFIG_NAME);
        const gitHooksPathRedirectedIntoSandbox =
            existsSync(gitConfigGlobalPath) &&
            readFileSync(gitConfigGlobalPath, 'utf8').replace(/\\/g, '/').includes('/.claude/hooks/git-hooks');
        record(
            'global git hooksPath isolated to sandbox',
            gitHooksPathRedirectedIntoSandbox,
            'GIT_CONFIG_GLOBAL kept the real ~/.gitconfig untouched',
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
        removeScratchHome(sandboxHome);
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

main();
