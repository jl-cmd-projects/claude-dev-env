import { test } from 'node:test';
import { strict as assert } from 'node:assert';
import { existsSync, mkdtempSync, mkdirSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import {
    SKILL_DEDUP_BLOCK_END,
    SKILL_DEDUP_BLOCK_START,
    findDuplicateCodexSkillPaths,
    removeCodexSkillDedup,
    writeCodexSkillDedup,
} from './codex-dedup-skills.mjs';

function makeSkill(directory) {
    mkdirSync(directory, { recursive: true });
    const skillPath = join(directory, 'SKILL.md');
    writeFileSync(skillPath, '---\nname: sample\ndescription: sample\n---\n');
    return skillPath;
}

function makeSandbox(context) {
    const root = mkdtempSync(join(tmpdir(), 'cde-codex-dedup-'));
    context.after(() => rmSync(root, { recursive: true, force: true }));
    const codexHome = join(root, '.codex');
    const agentsHome = join(root, '.agents');
    mkdirSync(codexHome, { recursive: true });
    mkdirSync(join(agentsHome, 'skills'), { recursive: true });
    return { root, codexHome, agentsHome, configPath: join(codexHome, 'config.toml') };
}

test('disables shared plugin symlinks and duplicate synced buckets while keeping unique skills', (context) => {
    const box = makeSandbox(context);
    const nativePstackSkill = makeSkill(join(box.codexHome, 'plugins', 'cache', 'pstack-claude', 'pstack', '0.9.0', 'skills', 'old-only'));
    makeSkill(join(box.codexHome, 'plugins', 'cache', 'pstack-claude', 'pstack', '0.10.0', 'skills', 'architect'));
    makeSkill(join(box.codexHome, 'plugins', 'cache', 'disabled-mkt', 'off-plugin', '1.0.0', 'skills', 'keep-shared'));
    makeSkill(join(box.codexHome, 'skills', '.system', 'skill-creator'));
    symlinkSync(join(nativePstackSkill, '..'), join(box.agentsHome, 'skills', 'old-only'), 'junction');
    symlinkSync(join(box.codexHome, 'plugins', 'cache', 'pstack-claude', 'pstack', '0.10.0', 'skills', 'architect'), join(box.agentsHome, 'skills', 'architect'), 'junction');
    makeSkill(join(box.agentsHome, 'skills', 'keep-shared'));
    makeSkill(join(box.agentsHome, 'skills', 'only-shared'));
    makeSkill(join(box.agentsHome, 'skills', 'synced', 'bucket-a', 'docs'));
    makeSkill(join(box.agentsHome, 'skills', 'synced', 'bucket-b', 'docs'));
    makeSkill(join(box.agentsHome, 'skills', 'synced', 'bucket-a', 'skill-creator'));
    writeFileSync(
        box.configPath,
        '[plugins."pstack@pstack-claude"] # comment\n# note\nenabled = true\n\n[plugins."off-plugin@disabled-mkt"]\nenabled = false\n',
    );

    const duplicates = findDuplicateCodexSkillPaths(
        box.codexHome,
        box.agentsHome,
        readFileSync(box.configPath, 'utf8'),
    );

    assert.deepEqual(duplicates, [
        join(box.agentsHome, 'skills', 'architect', 'SKILL.md').replaceAll('\\', '/'),
        join(box.agentsHome, 'skills', 'synced', 'bucket-a', 'skill-creator', 'SKILL.md').replaceAll('\\', '/'),
        join(box.agentsHome, 'skills', 'synced', 'bucket-b', 'docs', 'SKILL.md').replaceAll('\\', '/'),
    ]);
});

test('supports single-quoted, dotted, and inline TOML plugins while rejecting traversal segments', (context) => {
    const box = makeSandbox(context);
    makeSkill(join(box.codexHome, 'plugins', 'cache', 'mkt-a', 'plug-a', '1.0.0', 'skills', 'from-single'));
    makeSkill(join(box.codexHome, 'plugins', 'cache', 'mkt-b', 'plug-b', '1.0.0', 'skills', 'from-dotted'));
    makeSkill(join(box.codexHome, 'plugins', 'cache', 'mkt-c', 'plug-c', '1.0.0', 'skills', 'from-inline'));
    makeSkill(join(box.root, 'escape', '1.0.0', 'skills', 'escaped'));
    makeSkill(join(box.agentsHome, 'skills', 'from-single'));
    makeSkill(join(box.agentsHome, 'skills', 'from-dotted'));
    makeSkill(join(box.agentsHome, 'skills', 'from-inline'));
    makeSkill(join(box.agentsHome, 'skills', 'escaped'));
    makeSkill(join(box.codexHome, 'plugins', 'cache', 'mkt-d', 'plug-d', '1.0.0', 'skills', 'nested-ignored'));
    makeSkill(join(box.agentsHome, 'skills', 'nested-ignored'));
    const config = [
        'plugins."plug-b@mkt-b".enabled = true',
        'plugins."plug-c@mkt-c" = { enabled = true }',
        'plugins."../escape@../../.." = { enabled = true }',
        '',
        "[plugins.'plug-a@mkt-a']",
        'enabled = true',
        '',
        '[profiles.work]',
        'plugins."plug-d@mkt-d".enabled = true',
        '',
    ].join('\n');

    const duplicates = findDuplicateCodexSkillPaths(box.codexHome, box.agentsHome, config);

    assert.deepEqual(duplicates, [
        join(box.agentsHome, 'skills', 'from-dotted', 'SKILL.md').replaceAll('\\', '/'),
        join(box.agentsHome, 'skills', 'from-inline', 'SKILL.md').replaceAll('\\', '/'),
        join(box.agentsHome, 'skills', 'from-single', 'SKILL.md').replaceAll('\\', '/'),
    ]);
});

test('detects duplicate sibling symlinks sharing one target and stops cycles', (context) => {
    const box = makeSandbox(context);
    const sharedTarget = join(box.root, 'shared-skill');
    makeSkill(sharedTarget);
    mkdirSync(join(box.agentsHome, 'skills', 'bucket-a'), { recursive: true });
    mkdirSync(join(box.agentsHome, 'skills', 'bucket-b'), { recursive: true });
    symlinkSync(sharedTarget, join(box.agentsHome, 'skills', 'bucket-a', 'shared-skill'), 'junction');
    symlinkSync(sharedTarget, join(box.agentsHome, 'skills', 'bucket-b', 'shared-skill'), 'junction');
    const skillDir = join(box.agentsHome, 'skills', 'loop-skill');
    makeSkill(skillDir);
    symlinkSync(join(box.agentsHome, 'skills'), join(skillDir, 'cycle'), 'junction');

    const duplicates = findDuplicateCodexSkillPaths(box.codexHome, box.agentsHome, '');

    assert.deepEqual(duplicates, [
        join(box.agentsHome, 'skills', 'bucket-b', 'shared-skill', 'SKILL.md').replaceAll('\\', '/'),
    ]);
});

test('write is idempotent, preserves CRLF, ignores mid-line markers, and removes cleanly', (context) => {
    const box = makeSandbox(context);
    makeSkill(join(box.codexHome, 'plugins', 'cache', 'DeepStack', 'deepstack', '0.2.0', 'skills', 'deepstack-mode'));
    makeSkill(join(box.agentsHome, 'skills', 'deepstack-mode'));
    const original = 'model = "gpt-6-luna"\r\nnote = "# claude-dev-env codex skill dedup: start"\r\n\r\n[plugins."deepstack@DeepStack"]\r\nenabled = true\r\n';
    writeFileSync(box.configPath, original);

    const first = writeCodexSkillDedup(box.codexHome, box.agentsHome);
    assert.equal(first?.disabledCount, 1);
    const written = readFileSync(box.configPath, 'utf8');
    assert.ok(written.startsWith(original));
    assert.ok(written.includes(`${SKILL_DEDUP_BLOCK_START}\r\n`));
    assert.ok(written.includes(`${SKILL_DEDUP_BLOCK_END}\r\n`));

    assert.equal(writeCodexSkillDedup(box.codexHome, box.agentsHome), null);
    assert.equal(removeCodexSkillDedup(box.codexHome), box.configPath);
    assert.equal(readFileSync(box.configPath, 'utf8'), original);
    assert.equal(removeCodexSkillDedup(box.codexHome), null);
});

test('skips directories and dangling symlinks and unlinks config left empty', (context) => {
    const box = makeSandbox(context);
    mkdirSync(box.configPath);
    assert.equal(writeCodexSkillDedup(box.codexHome, box.agentsHome), null);
    assert.equal(removeCodexSkillDedup(box.codexHome), null);
    rmSync(box.configPath, { recursive: true });

    const onlyDir = makeSandbox(context);
    makeSkill(join(onlyDir.agentsHome, 'skills', 'a', 'dup'));
    makeSkill(join(onlyDir.agentsHome, 'skills', 'b', 'dup'));
    assert.equal(writeCodexSkillDedup(onlyDir.codexHome, onlyDir.agentsHome)?.disabledCount, 1);
    assert.equal(removeCodexSkillDedup(onlyDir.codexHome), onlyDir.configPath);
    assert.equal(existsSync(onlyDir.configPath), false);
});
