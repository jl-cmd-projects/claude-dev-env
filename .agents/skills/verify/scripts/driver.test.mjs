import test from 'node:test';
import assert from 'node:assert/strict';

import { mkdirSync, mkdtempSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

import { inspectInstalledGuidance, inspectInstalledSkills, resolveDriverPaths } from './driver.mjs';

function withInstalledHome(guidanceText, allInstalledRelativePaths, inspect) {
    const home = mkdtempSync(join(tmpdir(), 'cde-guidance-'));
    try {
        const claudeHome = join(home, '.claude');
        const guidancePath = join(home, '.agents', 'AGENTS.md');
        mkdirSync(join(home, '.agents'), { recursive: true });
        writeFileSync(guidancePath, guidanceText);
        for (const eachRelativePath of allInstalledRelativePaths) {
            const installedPath = join(claudeHome, ...eachRelativePath.split('/'));
            mkdirSync(join(installedPath, '..'), { recursive: true });
            writeFileSync(installedPath, '# guide\n');
        }
        return inspect(inspectInstalledGuidance(guidancePath, claudeHome));
    } finally {
        rmSync(home, { recursive: true, force: true });
    }
}

const TRUNK_TEXT = '- **Prose** ([`~/.claude/docs/agents-guidance/prose.md`](docs/agents-guidance/prose.md)). Read it.';

test('inspectInstalledGuidance should pass when every pointed-to file is installed', () => {
    withInstalledHome(TRUNK_TEXT, ['docs/agents-guidance/prose.md'], (result) => {
        assert.equal(result.allPointerPaths.length, 1);
        assert.deepEqual(result.allMissingPaths, []);
    });
});

test('inspectInstalledGuidance should name a pointed-to file the install did not write', () => {
    withInstalledHome(TRUNK_TEXT, [], (result) => {
        assert.equal(result.allMissingPaths.length, 1);
        assert.match(result.allMissingPaths[0].replaceAll('\\', '/'), /docs\/agents-guidance\/prose\.md$/);
    });
});

const SAMPLE_REPOSITORY_ROOT = resolve(tmpdir(), 'workspace');
const SAMPLE_DRIVER_DIRECTORY = join(SAMPLE_REPOSITORY_ROOT, '.agents', 'skills', 'verify', 'scripts');

test('resolveDriverPaths should reach the repository root from the skill scripts directory', () => {
    const paths = resolveDriverPaths(SAMPLE_DRIVER_DIRECTORY);

    assert.equal(paths.repositoryRoot, SAMPLE_REPOSITORY_ROOT);
});

test('resolveDriverPaths should point the package root at the published package', () => {
    const paths = resolveDriverPaths(SAMPLE_DRIVER_DIRECTORY);

    assert.equal(
        paths.packageRoot,
        join(SAMPLE_REPOSITORY_ROOT, 'packages', 'claude-dev-env'),
    );
});

test('resolveDriverPaths should name the installer entry point inside the package', () => {
    const paths = resolveDriverPaths(SAMPLE_DRIVER_DIRECTORY);

    assert.equal(
        paths.installEntry,
        join(SAMPLE_REPOSITORY_ROOT, 'packages', 'claude-dev-env', 'bin', 'install.mjs'),
    );
});

test('inspectInstalledSkills passes when model-invocable skills link to agents and named-only skills register in skills.json', () => {
    const home = mkdtempSync(join(tmpdir(), 'cde-skills-layout-'));
    try {
        const agentsSkills = join(home, '.agents', 'skills');
        const claudeSkills = join(home, '.claude', 'skills');
        const manifestPath = join(home, '.gemini', 'config', 'skills.json');
        mkdirSync(join(agentsSkills, 'open-skill'), { recursive: true });
        mkdirSync(join(claudeSkills, 'target-sweep'), { recursive: true });
        mkdirSync(join(home, '.gemini', 'config'), { recursive: true });
        symlinkSync(
            join(agentsSkills, 'open-skill'),
            join(claudeSkills, 'open-skill'),
            process.platform === 'win32' ? 'junction' : 'dir',
        );
        writeFileSync(manifestPath, JSON.stringify({
            entries: [{ path: claudeSkills, include_only: ['target-sweep'] }],
        }));

        const result = inspectInstalledSkills(claudeSkills, agentsSkills, manifestPath);
        assert.equal(result.passed, true);
        assert.equal(result.linkedSkills.length, 1);
        assert.equal(result.directSkills.length, 1);

        writeFileSync(manifestPath, JSON.stringify({
            entries: [{ path: join(home, 'other-skills'), include_only: ['target-sweep'] }],
        }));
        assert.equal(inspectInstalledSkills(claudeSkills, agentsSkills, manifestPath).passed, false);

        writeFileSync(manifestPath, JSON.stringify({ entries: [] }));
        assert.equal(inspectInstalledSkills(claudeSkills, agentsSkills, manifestPath).passed, false);

        rmSync(manifestPath);
        assert.equal(inspectInstalledSkills(claudeSkills, agentsSkills, manifestPath).passed, false);

        writeFileSync(manifestPath, JSON.stringify({
            entries: [{ path: claudeSkills, include_only: ['target-sweep'] }],
        }));
        mkdirSync(join(agentsSkills, 'target-sweep'), { recursive: true });
        assert.equal(inspectInstalledSkills(claudeSkills, agentsSkills, manifestPath).passed, false);
        rmSync(join(agentsSkills, 'target-sweep'), { recursive: true, force: true });

        rmSync(join(claudeSkills, 'open-skill'), { recursive: true, force: true });
        const decoySkill = join(home, 'decoy-skill');
        mkdirSync(decoySkill, { recursive: true });
        symlinkSync(
            decoySkill,
            join(claudeSkills, 'open-skill'),
            process.platform === 'win32' ? 'junction' : 'dir',
        );
        assert.equal(inspectInstalledSkills(claudeSkills, agentsSkills, manifestPath).passed, false);
    } finally {
        rmSync(home, { recursive: true, force: true });
    }
});
