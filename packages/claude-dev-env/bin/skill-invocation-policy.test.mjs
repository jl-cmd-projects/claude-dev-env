import { test } from 'node:test';
import { strict as assert } from 'node:assert';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
    ANTIGRAVITY_NAMED_SKILL_ALLOWLIST,
    CODEX_IMPLICIT_INVOCATION_OFF,
    CODEX_POLICY_RELATIVE_PATH,
    activeHarnessNamedSkillDirectories,
    ensureHarnessNamedSkillLink,
    hasCodexImplicitInvocationDisabled,
    isModelInvocationDisabled,
    isOwnedHarnessSkillLink,
    removeAntigravitySkillsManifestEntry,
    removeOwnedHarnessSkillLink,
    resolveSkillMirrorTargets,
    writeAntigravitySkillsManifest,
} from './skill-invocation-policy.mjs';

const PACKAGE_DIRECTORY = dirname(dirname(fileURLToPath(import.meta.url)));
const SHIPPED_SKILLS_DIRECTORY = join(PACKAGE_DIRECTORY, '.agents', 'skills');
const CHECK_TARGET_SWEEP_SCRIPT = join(SHIPPED_SKILLS_DIRECTORY, 'target-sweep', 'scripts', 'check_target_sweep.mjs');

function skillWithManifest(manifestText) {
    const skillDirectory = mkdtempSync(join(tmpdir(), 'cdev-skill-policy-'));
    writeFileSync(join(skillDirectory, 'SKILL.md'), manifestText);
    return skillDirectory;
}

test('a frontmatter line disable-model-invocation: true turns model invocation off', () => {
    const skillDirectory = skillWithManifest('---\nname: quiet\ndescription: Hidden.\ndisable-model-invocation: true\n---\nBody.\n');
    try {
        assert.equal(isModelInvocationDisabled(skillDirectory), true);
    } finally {
        rmSync(skillDirectory, { recursive: true, force: true });
    }
});

test('CRLF frontmatter with the flag still turns model invocation off', () => {
    const skillDirectory = skillWithManifest('---\r\nname: quiet\r\ndisable-model-invocation: true\r\n---\r\nBody.\r\n');
    try {
        assert.equal(isModelInvocationDisabled(skillDirectory), true);
    } finally {
        rmSync(skillDirectory, { recursive: true, force: true });
    }
});

test('a skill without the flag, with the flag false, or naming it only in the body stays model-invocable', () => {
    for (const manifestText of [
        '---\nname: open\ndescription: Shown.\n---\nBody.\n',
        '---\nname: open\ndisable-model-invocation: false\n---\nBody.\n',
        '---\nname: open\n---\ndisable-model-invocation: true\n',
        'disable-model-invocation: true\n',
    ]) {
        const skillDirectory = skillWithManifest(manifestText);
        try {
            assert.equal(isModelInvocationDisabled(skillDirectory), false, manifestText);
        } finally {
            rmSync(skillDirectory, { recursive: true, force: true });
        }
    }
});

test('a folder without SKILL.md stays model-invocable', () => {
    const skillDirectory = mkdtempSync(join(tmpdir(), 'cdev-skill-policy-'));
    try {
        mkdirSync(join(skillDirectory, 'scripts'));
        assert.equal(isModelInvocationDisabled(skillDirectory), false);
    } finally {
        rmSync(skillDirectory, { recursive: true, force: true });
    }
});

test('each shipped skill carries the Codex implicit-invocation policy exactly when its SKILL.md turns model invocation off', () => {
    const allMismatches = [];
    for (const eachEntry of readdirSync(SHIPPED_SKILLS_DIRECTORY, { withFileTypes: true })) {
        if (!eachEntry.isDirectory()) continue;
        const skillDirectory = join(SHIPPED_SKILLS_DIRECTORY, eachEntry.name);
        const hasCodexPolicyOff = hasCodexImplicitInvocationDisabled(skillDirectory);
        if (isModelInvocationDisabled(skillDirectory) !== hasCodexPolicyOff) {
            allMismatches.push(eachEntry.name);
        }
    }
    assert.deepEqual(allMismatches, []);
});

test('hasCodexImplicitInvocationDisabled returns false when openai.yaml is a directory', () => {
    const skillDirectory = skillWithManifest('---\nname: dir-policy\ndisable-model-invocation: true\n---\n');
    try {
        mkdirSync(join(skillDirectory, CODEX_POLICY_RELATIVE_PATH), { recursive: true });
        assert.equal(hasCodexImplicitInvocationDisabled(skillDirectory), false);
    } finally {
        rmSync(skillDirectory, { recursive: true, force: true });
    }
});

test('target-sweep checker uses the same Codex implicit-invocation policy string as the central module', () => {
    const checkerText = readFileSync(CHECK_TARGET_SWEEP_SCRIPT, 'utf8');
    assert.equal(
        checkerText.includes(`const CODEX_OFF = '${CODEX_IMPLICIT_INVOCATION_OFF.replaceAll('\n', '\\n')}';`),
        true,
    );
});

test('resolveSkillMirrorTargets routes named-only skills out of .agents, into .codex when openai.yaml opts out, and into Antigravity only when allowlisted', () => {
    const roots = {
        skillsInstallDirectory: join('home', '.agents', 'skills'),
        skillsLookupDirectory: join('home', '.claude', 'skills'),
        codexSkillsInstallDirectory: join('home', '.codex', 'skills'),
        antigravitySkillsInstallDirectory: join('home', '.gemini', 'config', 'skills'),
    };
    const namedWithCodex = skillWithManifest('---\nname: target-sweep\ndisable-model-invocation: true\n---\n');
    const namedWithoutCodex = skillWithManifest('---\nname: unguarded\ndisable-model-invocation: true\n---\n');
    const openSkill = skillWithManifest('---\nname: open\n---\n');
    try {
        mkdirSync(join(namedWithCodex, 'agents'), { recursive: true });
        writeFileSync(join(namedWithCodex, CODEX_POLICY_RELATIVE_PATH), CODEX_IMPLICIT_INVOCATION_OFF);
        assert.deepEqual([...ANTIGRAVITY_NAMED_SKILL_ALLOWLIST].sort(), [
            'e-code-review',
            'e-simplify',
            'target-sweep',
        ]);
        assert.deepEqual(resolveSkillMirrorTargets(namedWithCodex, 'target-sweep', roots), {
            visibility: 'named-only',
            copyDestination: join(roots.skillsLookupDirectory, 'target-sweep'),
            codexLinkPath: join(roots.codexSkillsInstallDirectory, 'target-sweep'),
            antigravityLinkPath: join(roots.antigravitySkillsInstallDirectory, 'target-sweep'),
            withdrawFromAgentsHome: true,
        });
        assert.deepEqual(resolveSkillMirrorTargets(namedWithCodex, 'eli5', roots), {
            visibility: 'named-only',
            copyDestination: join(roots.skillsLookupDirectory, 'eli5'),
            codexLinkPath: join(roots.codexSkillsInstallDirectory, 'eli5'),
            antigravityLinkPath: null,
            withdrawFromAgentsHome: true,
        });
        assert.deepEqual(resolveSkillMirrorTargets(namedWithoutCodex, 'unguarded', roots), {
            visibility: 'named-only',
            copyDestination: join(roots.skillsLookupDirectory, 'unguarded'),
            codexLinkPath: null,
            antigravityLinkPath: null,
            withdrawFromAgentsHome: true,
        });
        assert.deepEqual(resolveSkillMirrorTargets(openSkill, 'open', roots), {
            visibility: 'model-invocable',
            copyDestination: join(roots.skillsInstallDirectory, 'open'),
            codexLinkPath: null,
            antigravityLinkPath: null,
            withdrawFromAgentsHome: false,
        });
    } finally {
        rmSync(namedWithCodex, { recursive: true, force: true });
        rmSync(namedWithoutCodex, { recursive: true, force: true });
        rmSync(openSkill, { recursive: true, force: true });
    }
});

test('activeHarnessNamedSkillDirectories isolates non-default installs and blocks Claude/agents/harness collisions', () => {
    const explicitRoots = {
        source: 'explicit-target',
        homeDirectory: 'home',
        skillsInstallDirectory: join('tmp', 'target.agents', 'skills'),
        skillsLookupDirectory: join('tmp', 'target', 'skills'),
        codexSkillsInstallDirectory: join('home', '.codex', 'skills'),
        antigravitySkillsInstallDirectory: join('home', '.gemini', 'config', 'skills'),
    };
    assert.deepEqual(activeHarnessNamedSkillDirectories(explicitRoots, {}), {
        codexSkillsInstallDirectory: null,
        antigravitySkillsInstallDirectory: null,
    });
    assert.deepEqual(
        activeHarnessNamedSkillDirectories(explicitRoots, { CODEX_HOME: join('home', '.codex') }),
        {
            codexSkillsInstallDirectory: null,
            antigravitySkillsInstallDirectory: null,
        },
    );
    assert.deepEqual(
        activeHarnessNamedSkillDirectories(
            { ...explicitRoots, codexSkillsInstallDirectory: join('custom', '.codex', 'skills') },
            { CODEX_HOME: join('custom', '.codex') },
        ),
        {
            codexSkillsInstallDirectory: join('custom', '.codex', 'skills'),
            antigravitySkillsInstallDirectory: null,
        },
    );
    const collidingRoots = {
        source: 'default-home',
        skillsInstallDirectory: join('home', '.agents', 'skills'),
        skillsLookupDirectory: join('home', '.claude', 'skills'),
        codexSkillsInstallDirectory: join('home', '.agents', 'skills'),
        antigravitySkillsInstallDirectory: join('home', '.claude', 'skills'),
    };
    assert.deepEqual(activeHarnessNamedSkillDirectories(collidingRoots, {}), {
        codexSkillsInstallDirectory: null,
        antigravitySkillsInstallDirectory: null,
    });
    const crossHarnessRoots = {
        source: 'default-home',
        skillsInstallDirectory: join('home', '.agents', 'skills'),
        skillsLookupDirectory: join('home', '.claude', 'skills'),
        codexSkillsInstallDirectory: join('home', '.gemini', 'config', 'skills'),
        antigravitySkillsInstallDirectory: join('home', '.gemini', 'config', 'skills'),
    };
    assert.deepEqual(activeHarnessNamedSkillDirectories(crossHarnessRoots, {}), {
        codexSkillsInstallDirectory: null,
        antigravitySkillsInstallDirectory: null,
    });
});

test('ensureHarnessNamedSkillLink and removeOwnedHarnessSkillLink preserve user entries and remove dangling owned links', () => {
    const sandbox = mkdtempSync(join(tmpdir(), 'cdev-harness-link-'));
    const lookupRoot = join(sandbox, '.claude', 'skills');
    const codexRoot = join(sandbox, '.codex', 'skills');
    const skillTarget = join(lookupRoot, 'target-sweep');
    const userDir = join(codexRoot, 'target-sweep');
    try {
        mkdirSync(skillTarget, { recursive: true });
        mkdirSync(userDir, { recursive: true });
        assert.equal(ensureHarnessNamedSkillLink(skillTarget, userDir, lookupRoot).action, 'skipped-user-entry');
        assert.equal(removeOwnedHarnessSkillLink(userDir, lookupRoot), false);
        rmSync(userDir, { recursive: true, force: true });

        assert.equal(ensureHarnessNamedSkillLink(skillTarget, userDir, lookupRoot).action, 'created');
        assert.equal(ensureHarnessNamedSkillLink(skillTarget, userDir, lookupRoot).action, 'already-pointing');
        assert.equal(isOwnedHarnessSkillLink(userDir, lookupRoot), true);

        rmSync(skillTarget, { recursive: true, force: true });
        assert.equal(isOwnedHarnessSkillLink(userDir, lookupRoot), true);
        assert.equal(removeOwnedHarnessSkillLink(userDir, lookupRoot), true);
    } finally {
        rmSync(sandbox, { recursive: true, force: true });
    }
});

test('writeAntigravitySkillsManifest and removeAntigravitySkillsManifestEntry preserve user entries and manage only the Claude skills entry', () => {
    const sandbox = mkdtempSync(join(tmpdir(), 'cdev-ag-manifest-'));
    const configDir = join(sandbox, '.gemini', 'config');
    const claudeSkills = join(sandbox, '.claude', 'skills');
    const manifestPath = join(configDir, 'skills.json');
    try {
        mkdirSync(configDir, { recursive: true });
        writeFileSync(
            manifestPath,
            `${JSON.stringify({ inherits: [{ path: '/shared/skills.json' }], entries: [{ path: '/user/skills' }] }, null, 2)}\n`,
        );
        assert.equal(
            writeAntigravitySkillsManifest({
                antigravityConfigDirectory: configDir,
                skillsLookupDirectory: claudeSkills,
                includeOnlySkillNames: ['target-sweep', 'e-code-review', 'e-simplify'],
            }),
            manifestPath,
        );
        const written = JSON.parse(readFileSync(manifestPath, 'utf8'));
        assert.deepEqual(written.inherits, [{ path: '/shared/skills.json' }]);
        assert.deepEqual(written.entries, [
            { path: '/user/skills' },
            {
                path: claudeSkills.replaceAll('\\', '/'),
                include_only: ['e-code-review', 'e-simplify', 'target-sweep'],
            },
        ]);
        assert.equal(
            writeAntigravitySkillsManifest({
                antigravityConfigDirectory: configDir,
                skillsLookupDirectory: claudeSkills,
                includeOnlySkillNames: ['target-sweep', 'e-code-review', 'e-simplify'],
            }),
            null,
        );
        assert.equal(
            removeAntigravitySkillsManifestEntry({
                antigravityConfigDirectory: configDir,
                skillsLookupDirectory: claudeSkills,
            }),
            manifestPath,
        );
        const afterRemove = JSON.parse(readFileSync(manifestPath, 'utf8'));
        assert.deepEqual(afterRemove, {
            inherits: [{ path: '/shared/skills.json' }],
            entries: [{ path: '/user/skills' }],
        });
        assert.equal(
            removeAntigravitySkillsManifestEntry({
                antigravityConfigDirectory: configDir,
                skillsLookupDirectory: claudeSkills,
            }),
            null,
        );
        writeFileSync(manifestPath, '{ "entries": "not-an-array" }\n');
        assert.equal(
            writeAntigravitySkillsManifest({
                antigravityConfigDirectory: configDir,
                skillsLookupDirectory: claudeSkills,
                includeOnlySkillNames: ['target-sweep'],
            }),
            null,
        );
        writeFileSync(manifestPath, '{invalid json');
        assert.equal(
            writeAntigravitySkillsManifest({
                antigravityConfigDirectory: configDir,
                skillsLookupDirectory: claudeSkills,
                includeOnlySkillNames: ['target-sweep'],
            }),
            null,
        );
        rmSync(manifestPath, { force: true });
        assert.equal(
            writeAntigravitySkillsManifest({
                antigravityConfigDirectory: configDir,
                skillsLookupDirectory: claudeSkills,
                includeOnlySkillNames: [],
            }),
            null,
        );
        assert.equal(existsSync(manifestPath), false);
    } finally {
        rmSync(sandbox, { recursive: true, force: true });
    }
});
