import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';
import { classifyTargets, PLAYBOOKS } from './classify_target.mjs';

const SKILL_DIR = join(import.meta.dirname, '..');
const CLI_PATH = join(import.meta.dirname, 'classify_target.mjs');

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
  assert.deepEqual(classifyTargets('packages/claude-dev-env/scripts/foo.py').categories, ['ci-hooks-tooling']);
  assert.deepEqual(classifyTargets('packages/claude-dev-env/scripts/foo.test.mjs').categories, ['tests-evals', 'ci-hooks-tooling']);
  assert.deepEqual(classifyTargets('shared_utils/theme_db SQL').categories, ['data-shared-core']);
  assert.deepEqual(classifyTargets('entire repo').categories, ['repo-wide']);
  assert.deepEqual(classifyTargets('all').categories, ['repo-wide']);
});

test('classifyTargets is order-independent across multi-item arrays', () => {
  const pairs = [
    ['tools/x.py', 'README.md'],
    ['scripts/x.py', 'README.md'],
    ['bin/x.mjs', 'README.md'],
    ['.github/CODEOWNERS', 'README.md'],
    ['packages/file_store/x.py', 'dashboard.html'],
    ['test_login.py', 'dashboard.html'],
    ['foo.yml', 'dashboard.html'],
    ['a.tsx', 'README.md'],
    ['a.htm', 'README.md'],
  ];
  for (const [a, b] of pairs) {
    assert.deepEqual(classifyTargets([a, b]), classifyTargets([b, a]), `order-dependent: ${a}, ${b}`);
  }
  assert.deepEqual(classifyTargets(['test_login.py', 'dashboard.html']).categories, ['ui-dashboard', 'tests-evals']);
  assert.deepEqual(classifyTargets(['foo.yml', 'dashboard.html']).categories, ['ui-dashboard', 'ci-hooks-tooling']);
  assert.deepEqual(classifyTargets(['a.tsx', 'README.md']).categories, ['ui-dashboard']);
});

test('classifyTargets matches snake_case playbook paths and ignores all inside filenames', () => {
  assert.ok(classifyTargets('theme_dialer_pipeline/cli_commands.py').categories.includes('theme-pipelines'));
  assert.ok(classifyTargets('theme_sounds/sound_scripts/make_theme_sounds.py').categories.includes('theme-pipelines'));
  assert.ok(classifyTargets('stp_static_wallpaper_strip').categories.includes('theme-pipelines'));
  assert.ok(classifyTargets('stp_version_promoter/atomic_write.py').categories.includes('theme-pipelines'));
  assert.ok(classifyTargets('cert_fix_queue/pipeline/run.py').categories.includes('theme-pipelines'));
  assert.ok(classifyTargets('01_prep.bat').categories.includes('theme-pipelines'));
  assert.ok(classifyTargets('02_convert.bat').categories.includes('theme-pipelines'));
  assert.ok(classifyTargets('discount_automation/src/set/journal.py').categories.includes('export-submission'));
  assert.ok(classifyTargets('tools/nightly_findings_dashboard/app.py').categories.includes('ui-dashboard'));
  assert.ok(classifyTargets('tools/review_model_eval.py').categories.includes('tests-evals'));
  assert.ok(classifyTargets('shared_utils/files/drive_staged_upload.py').categories.includes('export-submission'));
  assert.ok(classifyTargets('x/board_core.js').categories.includes('ui-dashboard'));
  assert.equal(classifyTargets('packages/claude-dev-env/docs/all.md').categories.includes('repo-wide'), false);
  assert.equal(classifyTargets('all-in-one.py').categories.includes('repo-wide'), false);
});

test('classify_target CLI emits valid routing JSON', () => {
  const out = execFileSync(process.execPath, [CLI_PATH, 'test_login.py', 'dashboard.html'], { encoding: 'utf8' });
  const parsed = JSON.parse(out);
  assert.deepEqual(parsed.categories, ['ui-dashboard', 'tests-evals']);
  assert.equal(parsed.fan_out, true);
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
