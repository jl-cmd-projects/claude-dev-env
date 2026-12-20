import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';
import { classifyTargets, PLAYBOOKS } from './classify_target.mjs';

const SKILL_DIR = join(import.meta.dirname, '..');

test('every playbook path referenced in PLAYBOOKS and SKILL.md exists on disk', () => {
  const skillMd = readFileSync(join(SKILL_DIR, 'SKILL.md'), 'utf8');
  for (const [cat, rel] of Object.entries(PLAYBOOKS)) {
    const abs = join(SKILL_DIR, rel);
    assert.equal(existsSync(abs), true, `missing playbook for ${cat}: ${abs}`);
    assert.ok(skillMd.includes(rel), `SKILL.md missing link to ${rel}`);
  }
  assert.equal(existsSync(join(SKILL_DIR, 'references/inverse-trust-pyramid.md')), true);
});

test('SKILL.md frontmatter has name and description within context budget', () => {
  const md = readFileSync(join(SKILL_DIR, 'SKILL.md'), 'utf8');
  assert.match(md, /^---\r?\nname: target-sweep\r?\ndisable-model-invocation: true\r?\ndescription: .+\r?\n---/);
  const desc = /description: (.+)/.exec(md)?.[1] ?? '';
  assert.ok(desc.length <= 280, `description too long for start-context ceiling: ${desc.length}`);
});

test('classifyTargets routes every single category accurately', () => {
  assert.deepEqual(classifyTargets('agent-hub dashboard.html').categories, ['ui-dashboard']);
  assert.deepEqual(classifyTargets('New Theme Automation convert icons').categories, ['theme-pipelines']);
  assert.deepEqual(classifyTargets('Seller Portal export submission').categories, ['export-submission']);
  assert.deepEqual(classifyTargets('tests/test_login.py').categories, ['tests-evals']);
  assert.deepEqual(classifyTargets('.github/workflows/ci.yml').categories, ['ci-hooks-tooling']);
  assert.deepEqual(classifyTargets('packages/claude-dev-env/hooks/pre.py').categories, ['ci-hooks-tooling']);
  assert.deepEqual(classifyTargets('packages/claude-dev-env/bin/ever-shipped-skills.mjs').categories, ['ci-hooks-tooling']);
  assert.deepEqual(classifyTargets('shared_utils/theme_db SQL').categories, ['data-shared-core']);
  assert.deepEqual(classifyTargets('entire repo').categories, ['repo-wide']);
});

test('classifyTargets fans out to repo-wide when 3+ categories match', () => {
  const res = classifyTargets(['dashboard.html', 'New Theme Automation', 'tests/e2e.py']);
  assert.equal(res.fan_out, true);
  assert.ok(res.categories.includes('repo-wide'));
  assert.ok(res.categories.includes('ui-dashboard'));
  assert.ok(res.categories.includes('theme-pipelines'));
  assert.ok(res.categories.includes('tests-evals'));
});

test('classifyTargets is deterministic, deduplicated, and handles empty or unknown input', () => {
  assert.deepEqual(classifyTargets([]).categories, ['repo-wide']);
  assert.deepEqual(classifyTargets('mystery-folder').categories, ['data-shared-core']);
  const a = classifyTargets(['ui', 'ui', 'css', 'dashboard']);
  assert.deepEqual(a.categories, ['ui-dashboard']);
  assert.equal(new Set(a.playbooks).size, a.playbooks.length);
});
