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
  assert.ok(classifyTargets('x/status_core.js').categories.includes('ui-dashboard'));
  assert.deepEqual(classifyTargets('packages/claude-dev-env/.agents/skills/agent-hub/hub_core.js').categories, ['ui-dashboard', 'data-shared-core']);
  assert.deepEqual(classifyTargets('packages/claude-dev-env/.agents/skills/work-board/board_core.js').categories, ['ui-dashboard', 'data-shared-core']);
  assert.deepEqual(classifyTargets('packages/claude-dev-env/.agents/skills/agent-status-page/status_core.js').categories, ['ui-dashboard', 'data-shared-core']);
  assert.deepEqual(classifyTargets('packages/claude-dev-env/.agents/skills/agent-status-watchdog/index.js').categories, ['ui-dashboard']);
  assert.deepEqual(classifyTargets('packages/claude-dev-env/.agents/skills/agent-status-watchdog/watchdog_core.mjs').categories, ['ui-dashboard', 'data-shared-core']);
  assert.ok(classifyTargets('packages/claude-dev-env/scripts/local_report_publisher.py').categories.includes('export-submission'));
  assert.ok(classifyTargets('packages/claude-dev-env/scripts/verify_installable_package.py').categories.includes('export-submission'));
  assert.ok(classifyTargets('CDP Automations/portal_recapture/nine_patch_editor_check.py').categories.includes('theme-pipelines'));
  assert.deepEqual(classifyTargets('tools/review_model_eval.py').categories, ['tests-evals', 'ci-hooks-tooling']);
  assert.deepEqual(classifyTargets('shared_utils/theme_db/migrations/apply_theme_translations_table.py').categories, ['data-shared-core']);
  assert.deepEqual(classifyTargets('shared_utils/theme_db/theme_queue_reader.py').categories, ['data-shared-core']);
  assert.deepEqual(classifyTargets('shared_utils/theme_db/tests/test_theme_status_db_parity.py').categories, ['tests-evals', 'data-shared-core']);
  assert.deepEqual(classifyTargets('packages\\claude-dev-env\\hooks\\pre.py').categories, ['ci-hooks-tooling']);
  assert.deepEqual(classifyTargets('packages/claude-dev-env/hooks-archived/publish.py').categories, ['export-submission', 'data-shared-core']);
  assert.deepEqual(classifyTargets('packages/claude-dev-env/.agents/skills-archived/foo/bar.css').categories, ['ui-dashboard', 'data-shared-core']);
  assert.deepEqual(classifyTargets('fix all dashboard bugs').categories, ['ui-dashboard']);
  assert.deepEqual(classifyTargets('consolidate all hooks').categories, ['ci-hooks-tooling']);
  assert.deepEqual(classifyTargets('everything in tests/test_login.py').categories, ['tests-evals']);
  assert.equal(classifyTargets('packages/claude-dev-env/docs/all.md').categories.includes('repo-wide'), false);
  assert.equal(classifyTargets('all-in-one.py').categories.includes('repo-wide'), false);
});

test('classify_target CLI emits valid routing JSON for separate and quoted args', () => {
  const out = execFileSync(process.execPath, [CLI_PATH, 'test_login.py', 'dashboard.html'], { encoding: 'utf8' });
  const parsed = JSON.parse(out);
  assert.deepEqual(parsed.categories, ['ui-dashboard', 'tests-evals']);
  assert.equal(parsed.fan_out, true);
  const quoted = JSON.parse(execFileSync(process.execPath, [CLI_PATH, 'foo.yml dashboard.html'], { encoding: 'utf8' }));
  assert.deepEqual(quoted.categories, ['ui-dashboard', 'ci-hooks-tooling']);
  const quotedTsx = JSON.parse(execFileSync(process.execPath, [CLI_PATH, 'a.tsx README.md'], { encoding: 'utf8' }));
  assert.deepEqual(quotedTsx.categories, ['ui-dashboard']);
});

test('classifyTargets matches multi-word phrases, unquoted CLI phrases, and per-token theme_db skips', () => {
  const phrases = [
    ['status page', ['ui-dashboard']],
    ['review page', ['ui-dashboard']],
    ['batch page', ['ui-dashboard']],
    ['work board', ['ui-dashboard']],
    ['agent status page', ['ui-dashboard']],
    ['agent status watchdog', ['ui-dashboard']],
    ['cert fix', ['theme-pipelines']],
    ['ace step', ['theme-pipelines']],
    ['nine patch', ['theme-pipelines']],
    ['api client', ['export-submission']],
    ['verify installable package', ['export-submission']],
    ['merge queue', ['ci-hooks-tooling']],
    ['fast check', ['tests-evals']],
    ['shared utils dashboard', ['ui-dashboard', 'data-shared-core']],
    ['theme db', ['data-shared-core']],
    ['whole repo', ['repo-wide']],
    ['entire repo', ['repo-wide']],
  ];
  for (const [text, expected] of phrases) {
    assert.deepEqual(classifyTargets(text).categories, expected, `quoted phrase: ${text}`);
    assert.deepEqual(classifyTargets(text.split(' ')).categories, expected, `split phrase: ${text}`);
  }
  assert.deepEqual(
    JSON.parse(execFileSync(process.execPath, [CLI_PATH, 'whole', 'repo'], { encoding: 'utf8' })).categories,
    ['repo-wide'],
  );
  assert.deepEqual(
    JSON.parse(execFileSync(process.execPath, [CLI_PATH, 'fix', 'all', 'dashboard', 'bugs'], { encoding: 'utf8' })).categories,
    ['ui-dashboard'],
  );
  assert.deepEqual(
    JSON.parse(execFileSync(process.execPath, [CLI_PATH, 'everything', 'in', 'tests/test_login.py'], { encoding: 'utf8' })).categories,
    ['tests-evals'],
  );
  assert.deepEqual(
    JSON.parse(execFileSync(process.execPath, [CLI_PATH, 'shared_utils/theme_db/reader.py icons'], { encoding: 'utf8' })).categories,
    ['theme-pipelines', 'data-shared-core'],
  );
  assert.deepEqual(
    classifyTargets('shared_utils/theme_db/a.py stp_version_promoter/x.py'),
    classifyTargets(['shared_utils/theme_db/a.py', 'stp_version_promoter/x.py']),
  );
  assert.deepEqual(
    classifyTargets('shared_utils/theme_db/reader.py New Theme Automation').categories,
    ['theme-pipelines', 'data-shared-core'],
  );
  assert.deepEqual(
    classifyTargets('shared_utils/theme_db/foo.py shared_utils/theme_assets/bar.py').categories,
    ['theme-pipelines', 'data-shared-core'],
  );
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
