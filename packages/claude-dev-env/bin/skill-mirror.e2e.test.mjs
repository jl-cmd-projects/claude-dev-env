import { test } from 'node:test';
import { strict as assert } from 'node:assert';
import { spawnSync } from 'node:child_process';
import {
    existsSync,
    lstatSync,
    mkdirSync,
    mkdtempSync,
    readFileSync,
    readdirSync,
    rmSync,
    writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { isDirectoryPointerTo } from './publish-directory-pointer.mjs';
import {
    ANTIGRAVITY_NAMED_SKILL_ALLOWLIST,
    CODEX_IMPLICIT_INVOCATION_OFF,
    CODEX_POLICY_RELATIVE_PATH,
    hasCodexImplicitInvocationDisabled,
    isModelInvocationDisabled,
} from './skill-invocation-policy.mjs';

const BIN_DIRECTORY = dirname(fileURLToPath(import.meta.url));
const PACKAGE_DIRECTORY = dirname(BIN_DIRECTORY);
const REPO_ROOT = dirname(dirname(PACKAGE_DIRECTORY));
const INSTALLER_SCRIPT = join(BIN_DIRECTORY, 'install.mjs');
const SHIPPED_SKILLS_DIRECTORY = join(PACKAGE_DIRECTORY, '.agents', 'skills');
const VISUAL_PLAN_SKILL_DIRECTORY = join(REPO_ROOT, 'packages', 'visual-plan', 'skills', 'visual-plan');
const LINK_PLUGIN_SKILLS_SCRIPT = join(
    SHIPPED_SKILLS_DIRECTORY,
    'sync-dev-env',
    'scripts',
    'link_plugin_skills.py',
);
const START_CONTEXT_SCRIPT = join(PACKAGE_DIRECTORY, 'scripts', 'start_context_projection.py');

function installerEnv(homeDirectory) {
    return {
        ...process.env,
        HOME: homeDirectory,
        USERPROFILE: homeDirectory,
        HOMEDRIVE: '',
        HOMEPATH: '',
        CODEX_HOME: join(homeDirectory, '.codex'),
        CLAUDE_CONFIG_DIR: '',
        CDE_NO_GIT_HOOKS: '1',
        CDE_INSTALL_PELE: '0',
        CDE_INSTALL_SECURITY_GUIDANCE: '0',
        CDE_INSTALL_USAGE_WRAPUP: '0',
        CDE_INSTALL_SUBAGENT_MODELS: '0',
        CDE_INSTALL_IBELICK_SKILLS: '0',
        CDE_INSTALL_PSTACK: '0',
        CDE_INSTALL_DEEPSTACK: '0',
    };
}

function runInstaller(homeDirectory, args = []) {
    const result = spawnSync(
        process.execPath,
        [INSTALLER_SCRIPT, '--no-git-hooks', ...args],
        {
            env: installerEnv(homeDirectory),
            encoding: 'utf8',
        },
    );
    assert.equal(result.status, 0, `installer failed:\nSTDOUT:\n${result.stdout}\nSTDERR:\n${result.stderr}`);
    return result;
}

function pythonCommand() {
    for (const candidate of ['python3', 'python']) {
        const probe = spawnSync(candidate, ['--version'], { encoding: 'utf8' });
        if (probe.status === 0) return candidate;
    }
    throw new Error('No Python interpreter found on PATH');
}

function shippedSkillPartitions() {
    const modelInvocable = [];
    const namedOnly = [];
    for (const entry of readdirSync(SHIPPED_SKILLS_DIRECTORY, { withFileTypes: true })) {
        if (!entry.isDirectory()) continue;
        const skillDirectory = join(SHIPPED_SKILLS_DIRECTORY, entry.name);
        if (!existsSync(join(skillDirectory, 'SKILL.md'))) continue;
        if (isModelInvocationDisabled(skillDirectory)) namedOnly.push(entry.name);
        else modelInvocable.push(entry.name);
    }
    return {
        modelInvocable: modelInvocable.sort(),
        namedOnly: namedOnly.sort(),
    };
}

test('E2E: full install routes model-invocable skills to .agents, named-only skills to .claude and .codex only, and keeps Antigravity context unbloated', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cde-skill-mirror-e2e-'));
    const claudeSkills = join(homeDirectory, '.claude', 'skills');
    const agentsSkills = join(homeDirectory, '.agents', 'skills');
    const codexSkills = join(homeDirectory, '.codex', 'skills');
    const antigravityConfig = join(homeDirectory, '.gemini', 'config');
    const antigravitySkills = join(antigravityConfig, 'skills');
    const antigravityManifest = join(antigravityConfig, 'skills.json');
    const personalCodexSkill = join(codexSkills, 'personal-codex-skill');
    const personalAgSkill = join(antigravitySkills, 'personal-ag-skill');
    mkdirSync(personalCodexSkill, { recursive: true });
    writeFileSync(join(personalCodexSkill, 'SKILL.md'), '---\nname: personal-codex-skill\ndescription: User owned.\n---\n');
    mkdirSync(personalAgSkill, { recursive: true });
    writeFileSync(join(personalAgSkill, 'SKILL.md'), '---\nname: personal-ag-skill\ndescription: User owned.\n---\n');
    try {
        const { modelInvocable, namedOnly } = shippedSkillPartitions();
        assert.ok(namedOnly.includes('target-sweep'));
        assert.ok(modelInvocable.includes('cleanup'));
        assert.ok(modelInvocable.includes('suggest'));

        runInstaller(homeDirectory);

        for (const name of modelInvocable) {
            const agentsEntry = join(agentsSkills, name);
            const claudeEntry = join(claudeSkills, name);
            const codexEntry = join(codexSkills, name);
            assert.equal(existsSync(join(agentsEntry, 'SKILL.md')), true, `${name} must exist in .agents/skills`);
            assert.equal(lstatSync(claudeEntry).isSymbolicLink(), true, `${name} must be linked in .claude/skills`);
            assert.equal(isDirectoryPointerTo(claudeEntry, agentsEntry), true, `${name} link must point to .agents/skills`);
            assert.equal(lstatSync(codexEntry, { throwIfNoEntry: false }), undefined, `${name} must not duplicate in .codex/skills`);
        }

        for (const name of namedOnly) {
            const agentsEntry = join(agentsSkills, name);
            const claudeEntry = join(claudeSkills, name);
            const codexEntry = join(codexSkills, name);
            assert.equal(lstatSync(agentsEntry, { throwIfNoEntry: false }), undefined, `${name} must stay out of .agents/skills`);
            assert.equal(lstatSync(claudeEntry).isDirectory(), true, `${name} must live in .claude/skills`);
            assert.equal(lstatSync(claudeEntry).isSymbolicLink(), false, `${name} must be its own folder in .claude/skills`);
            assert.equal(lstatSync(codexEntry).isSymbolicLink(), true, `${name} must be linked in .codex/skills`);
            assert.equal(isDirectoryPointerTo(codexEntry, claudeEntry), true, `${name} Codex link must point to .claude/skills`);
            assert.equal(hasCodexImplicitInvocationDisabled(codexEntry), true, `${name} must hide from Codex prompt`);
            const antigravityEntry = join(antigravitySkills, name);
            assert.equal(lstatSync(antigravityEntry, { throwIfNoEntry: false }), undefined, `${name} must not rely on a link in .gemini/config/skills`);
        }

        const expectedAllowlist = [...ANTIGRAVITY_NAMED_SKILL_ALLOWLIST].sort();
        assert.deepEqual(expectedAllowlist, ['e-code-review', 'e-simplify', 'target-sweep']);
        assert.deepEqual(readdirSync(antigravitySkills).sort(), ['personal-ag-skill']);
        assert.deepEqual(JSON.parse(readFileSync(antigravityManifest, 'utf8')), {
            entries: [
                {
                    path: resolve(claudeSkills).replaceAll('\\', '/'),
                    include_only: expectedAllowlist,
                },
            ],
        });

        const agentsSkillNamesWithFlagOff = readdirSync(agentsSkills, { withFileTypes: true })
            .filter(entry => entry.isDirectory() && isModelInvocationDisabled(join(agentsSkills, entry.name)))
            .map(entry => entry.name);
        assert.deepEqual(agentsSkillNamesWithFlagOff, []);

        runInstaller(homeDirectory);
        assert.equal(isDirectoryPointerTo(join(codexSkills, 'target-sweep'), join(claudeSkills, 'target-sweep')), true);

        const uninstallResult = spawnSync(
            process.execPath,
            [INSTALLER_SCRIPT, '--uninstall'],
            {
                env: installerEnv(homeDirectory),
                encoding: 'utf8',
            },
        );
        assert.equal(uninstallResult.status, 0, uninstallResult.stderr || uninstallResult.stdout);
        assert.equal(lstatSync(join(codexSkills, 'target-sweep'), { throwIfNoEntry: false }), undefined);
        assert.equal(existsSync(antigravityManifest), false);
        assert.equal(existsSync(join(personalCodexSkill, 'SKILL.md')), true);
        assert.equal(existsSync(join(personalAgSkill, 'SKILL.md')), true);
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

test('E2E: plugin skill linker routes named-only skills with Codex opt-out to .codex only and fails closed without openai.yaml', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cde-plugin-mirror-e2e-'));
    const claudeHome = join(homeDirectory, '.claude');
    const agentsHome = join(homeDirectory, '.agents');
    const codexHome = join(homeDirectory, '.codex');
    const pluginInstall = join(claudeHome, 'plugins', 'cache', 'local', 'kit', '1.0.0');
    const pluginSkills = join(pluginInstall, 'skills');
    const openSkill = join(pluginSkills, 'open-plugin-skill');
    const visualPlanSkill = join(pluginSkills, 'visual-plan');
    const unguardedSkill = join(pluginSkills, 'unguarded-named-only');

    try {
        mkdirSync(openSkill, { recursive: true });
        writeFileSync(join(openSkill, 'SKILL.md'), '---\nname: open-plugin-skill\ndescription: Auto-invocable.\n---\n');

        mkdirSync(join(visualPlanSkill, 'agents'), { recursive: true });
        writeFileSync(
            join(visualPlanSkill, 'SKILL.md'),
            readFileSync(join(VISUAL_PLAN_SKILL_DIRECTORY, 'SKILL.md'), 'utf8'),
        );
        writeFileSync(
            join(visualPlanSkill, CODEX_POLICY_RELATIVE_PATH),
            readFileSync(join(VISUAL_PLAN_SKILL_DIRECTORY, CODEX_POLICY_RELATIVE_PATH), 'utf8'),
        );

        mkdirSync(unguardedSkill, { recursive: true });
        writeFileSync(
            join(unguardedSkill, 'SKILL.md'),
            '---\nname: unguarded-named-only\ndescription: Missing openai.yaml.\ndisable-model-invocation: true\n---\n',
        );

        mkdirSync(join(claudeHome, 'plugins'), { recursive: true });
        writeFileSync(
            join(claudeHome, 'settings.json'),
            JSON.stringify({ enabledPlugins: { 'kit@local': true } }),
        );
        writeFileSync(
            join(claudeHome, 'plugins', 'installed_plugins.json'),
            JSON.stringify({
                plugins: {
                    'kit@local': [{ installPath: pluginInstall, lastUpdated: '2026-12-21T00:00:00Z' }],
                },
            }),
        );

        const python = pythonCommand();
        const result = spawnSync(
            python,
            [
                LINK_PLUGIN_SKILLS_SCRIPT,
                '--claude-home', claudeHome,
                '--agents-home', agentsHome,
                '--codex-home', codexHome,
            ],
            { encoding: 'utf8' },
        );
        assert.equal(result.status, 0, result.stderr || result.stdout);

        assert.deepEqual(readdirSync(join(agentsHome, 'skills')).sort(), ['open-plugin-skill']);
        assert.deepEqual(readdirSync(join(codexHome, 'skills')).sort(), ['visual-plan']);
        assert.equal(
            isDirectoryPointerTo(join(codexHome, 'skills', 'visual-plan'), visualPlanSkill),
            true,
        );
        assert.equal(
            readFileSync(join(VISUAL_PLAN_SKILL_DIRECTORY, CODEX_POLICY_RELATIVE_PATH), 'utf8').replace(/\r\n?/g, '\n'),
            CODEX_IMPLICIT_INVOCATION_OFF,
        );
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});

test('E2E: JS policy module, plugin linker, and start context projection agree on every shipped skill', () => {
    const python = pythonCommand();
    const script = [
        'import json, sys',
        'from pathlib import Path',
        `sys.path.insert(0, ${JSON.stringify(resolve(dirname(LINK_PLUGIN_SKILLS_SCRIPT)))})`,
        `sys.path.insert(0, ${JSON.stringify(resolve(dirname(START_CONTEXT_SCRIPT)))})`,
        'import link_plugin_skills as lps',
        'import start_context_projection as scp',
        `root = Path(${JSON.stringify(SHIPPED_SKILLS_DIRECTORY)})`,
        'result = {}',
        'for manifest in sorted(root.glob("*/SKILL.md")):',
        '    d = manifest.parent',
        '    fields, _ = scp._split_frontmatter(manifest.read_text(encoding="utf-8"))',
        '    result[d.name] = {',
        '        "linker": lps._is_model_invocation_disabled(d),',
        '        "projection": fields.get("disable-model-invocation", "").lower() == "true",',
        '        "codex_off": lps._has_codex_implicit_invocation_disabled(d),',
        '    }',
        'print(json.dumps(result))',
    ].join('\n');
    const result = spawnSync(python, ['-c', script], { encoding: 'utf8' });
    assert.equal(result.status, 0, result.stderr || result.stdout);
    const pythonView = JSON.parse(result.stdout);

    for (const [skillName, flags] of Object.entries(pythonView)) {
        const skillDirectory = join(SHIPPED_SKILLS_DIRECTORY, skillName);
        const jsDisabled = isModelInvocationDisabled(skillDirectory);
        const jsCodexOff = hasCodexImplicitInvocationDisabled(skillDirectory);
        assert.equal(flags.linker, jsDisabled, `${skillName}: link_plugin_skills disagrees with skill-invocation-policy.mjs`);
        assert.equal(flags.projection, jsDisabled, `${skillName}: start_context_projection disagrees with skill-invocation-policy.mjs`);
        assert.equal(flags.codex_off, jsCodexOff, `${skillName}: Codex opt-out check disagrees between Python and JS`);
    }
});

test('E2E: --target install without CODEX_HOME leaves default .codex and .gemini/config/skills untouched', () => {
    const homeDirectory = mkdtempSync(join(tmpdir(), 'cde-target-isolation-e2e-'));
    const targetDirectory = join(homeDirectory, 'disposable', '.claude');
    try {
        const result = spawnSync(
            process.execPath,
            [INSTALLER_SCRIPT, '--no-git-hooks', '--target', targetDirectory],
            {
                env: {
                    ...installerEnv(homeDirectory),
                    CODEX_HOME: '',
                },
                encoding: 'utf8',
            },
        );
        assert.equal(result.status, 0, result.stderr || result.stdout);
        assert.equal(existsSync(join(targetDirectory, 'skills', 'target-sweep', 'SKILL.md')), true);
        assert.equal(existsSync(join(homeDirectory, '.codex', 'skills', 'target-sweep')), false);
        assert.equal(existsSync(join(homeDirectory, 'disposable', '.codex', 'skills', 'target-sweep')), false);
        assert.equal(existsSync(join(homeDirectory, '.gemini', 'config', 'skills', 'target-sweep')), false);
        assert.equal(existsSync(join(homeDirectory, '.gemini', 'config', 'skills.json')), false);
    } finally {
        rmSync(homeDirectory, { recursive: true, force: true });
    }
});
