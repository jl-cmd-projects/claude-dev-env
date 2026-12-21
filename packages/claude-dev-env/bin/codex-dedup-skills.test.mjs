import { test } from 'node:test';
import { strict as assert } from 'node:assert';
import { mkdtempSync, mkdirSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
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
    const nativePstackSkill = makeSkill(join(box.codexHome, 'plugins', 'cache', 'pstack-claude', 'pstack', '1.0.0', 'skills', 'architect'));
    makeSkill(join(box.codexHome, 'plugins', 'cache', 'disabled-mkt', 'off-plugin', '1.0.0', 'skills', 'keep-shared'));
    makeSkill(join(box.codexHome, 'skills', '.system', 'skill-creator'));
    symlinkSync(join(nativePstackSkill, '..'), join(box.agentsHome, 'skills', 'architect'), 'junction');
    makeSkill(join(box.agentsHome, 'skills', 'keep-shared'));
    makeSkill(join(box.agentsHome, 'skills', 'only-shared'));
    makeSkill(join(box.agentsHome, 'skills', 'synced', 'bucket-a', 'docs'));
    makeSkill(join(box.agentsHome, 'skills', 'synced', 'bucket-b', 'docs'));
    makeSkill(join(box.agentsHome, 'skills', 'synced', 'bucket-a', 'skill-creator'));
    writeFileSync(
        box.configPath,
        '[plugins."pstack@pstack-claude"]\nenabled = true\n\n[plugins."off-plugin@disabled-mkt"]\nenabled = false\n',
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

test('write is idempotent and remove restores surrounding config bytes', (context) => {
    const box = makeSandbox(context);
    makeSkill(join(box.codexHome, 'plugins', 'cache', 'DeepStack', 'deepstack', '0.2.0', 'skills', 'deepstack-mode'));
    makeSkill(join(box.agentsHome, 'skills', 'deepstack-mode'));
    const original = 'model = "gpt-6-luna"\n\n[plugins."deepstack@DeepStack"]\nenabled = true\n';
    writeFileSync(box.configPath, original);

    const first = writeCodexSkillDedup(box.codexHome, box.agentsHome);
    assert.equal(first?.disabledCount, 1);
    const written = readFileSync(box.configPath, 'utf8');
    assert.ok(written.startsWith(original));
    assert.ok(written.includes(SKILL_DEDUP_BLOCK_START));
    assert.ok(written.includes('enabled = false'));
    assert.ok(written.includes(SKILL_DEDUP_BLOCK_END));

    assert.equal(writeCodexSkillDedup(box.codexHome, box.agentsHome), null);
    assert.equal(removeCodexSkillDedup(box.codexHome), box.configPath);
    assert.equal(readFileSync(box.configPath, 'utf8'), original);
    assert.equal(removeCodexSkillDedup(box.codexHome), null);
});
