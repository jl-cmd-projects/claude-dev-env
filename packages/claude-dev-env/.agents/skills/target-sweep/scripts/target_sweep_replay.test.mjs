import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { cpSync, mkdtempSync, readFileSync, rmSync, unlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import test from 'node:test';
import { checkTargetSweep } from './check_target_sweep.mjs';
import { classifyTargets } from './classify_target.mjs';

const SKILL_DIR = resolve(import.meta.dirname, '..');
const REPO_ROOT = resolve(SKILL_DIR, '../../../../..');
const ROUTER_CLI = join(import.meta.dirname, 'classify_target.mjs');
const CHECKER_CLI = join(import.meta.dirname, 'check_target_sweep.mjs');
const UI_PB = 'references/playbooks/ui-dashboard.md';

const routeCli = (...args) => JSON.parse(execFileSync(process.execPath, [ROUTER_CLI, ...args], { encoding: 'utf8' }));
const append = (dir, rel, extra) => writeFileSync(join(dir, rel), readFileSync(join(dir, rel), 'utf8') + extra);

async function withTempCopy(mutate, options = {}) {
  const dir = mkdtempSync(join(tmpdir(), 'target-sweep-proof-'));
  try {
    cpSync(SKILL_DIR, dir, { recursive: true });
    mutate(dir);
    return await checkTargetSweep(dir, { repoRoot: REPO_ROOT, ...options });
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

const REPLAY_CASES = [
  ['ui-dashboard', 'tools/theme_batch_page', ['ui-dashboard'], ['16.6', '390x844', '4.5:1', 'keep-alive', 'AbortController', 'requestAnimationFrame', 'cleanup', 'suggest']],
  ['theme-pipelines', 'build_theme_icons/export_ship_size.py', ['theme-pipelines'], ['nine_patch_validity.py', 'drive_production_backup.py', '.ace-step-turn.lock', 'offline_studio_preview', 'atomic_write.py', 'shell=False', 'cleanup', 'suggest']],
  ['export-submission', 'CDP Automations/theme_exports', ['export-submission'], ['mock_portal', 'per_page=100', 'network_guard.py', 'live_portal_access.py', 'journal.py', 'create-github-app-token', 'cleanup', 'suggest']],
  ['tests-evals', 'tests/test_doc_cross_references.py', ['tests-evals'], ['check_test_quality.py', 'hung_test_guard.py', 'collected_test_counts.py', 'time.sleep', 'fast-check', 'hypothesis', 'cleanup', 'suggest']],
  ['ci-hooks-tooling', '.github/workflows/ci-tests.yml', ['ci-hooks-tooling'], ['pre_tool_use_gates.py', 'managed_native_hook_launcher.mjs', 'ever-shipped-skills.mjs', 'ever-registered-hooks.mjs', 'check_pr_description.py', 'permissions:', '--no-verify', 'cleanup', 'suggest']],
  ['data-shared-core', 'shared_utils/theme_db/theme_queue_reader.py', ['data-shared-core'], ['status_core.js', 'hub_core.js', 'board_core.js', 'start_context_projection.py', 'context-budget.json', 'Object.hasOwn', 'cleanup', 'suggest']],
  ['repo-wide', 'whole repo', ['repo-wide'], ['scripts/classify_target.mjs', 'separate-before-serializing-shared-state', 'TBD', 'cleanup', 'suggest']],
];

for (const [pb, target, expected, terms] of REPLAY_CASES) {
  test(`replay: ${pb} routes cleanly and keeps verified guards reachable`, () => {
    const routing = routeCli(target);
    assert.deepEqual(routing.categories, expected);
    assert.equal(routing.playbooks.includes(`references/playbooks/${pb}.md`), true);
    const bundle = [`references/playbooks/${pb}.md`, 'references/shared-rules.md', 'references/inverse-trust-pyramid.md']
      .map(r => readFileSync(join(SKILL_DIR, r), 'utf8')).join('\n');
    for (const term of terms) assert.equal(bundle.includes(term), true, `${pb} missing term: ${term}`);
  });
}

test('expanded edge cases reject prior false-positive cross-category routes', () => {
  assert.deepEqual(routeCli('tools/nightly_findings_dashboard/app.py').categories, ['ui-dashboard']);
  assert.deepEqual(routeCli('theme_dialer_pipeline/cli_commands.py').categories, ['theme-pipelines']);
  assert.deepEqual(routeCli('stp_static_wallpaper_strip/cli.py').categories, ['theme-pipelines']);
  assert.deepEqual(routeCli('cert_fix_queue/run_cli.py').categories, ['theme-pipelines']);
  assert.deepEqual(classifyTargets('stp_version_promoter/atomic_write.py').categories, ['theme-pipelines', 'export-submission']);
  assert.deepEqual(classifyTargets('packages/claude-dev-env/.agents/skills/build-eval/SKILL.md').categories, ['tests-evals', 'ci-hooks-tooling']);
  assert.deepEqual(classifyTargets('shared_utils/theme_db/reader.py icons').categories, ['theme-pipelines', 'data-shared-core']);
  assert.deepEqual(classifyTargets('theme_db/sub dir/theme_reader.py').categories, ['data-shared-core']);
  assert.equal(classifyTargets('contest_runner.py').categories.includes('tests-evals'), false);
  assert.equal(classifyTargets('packages/claude-dev-env/docs/all.md').categories.includes('repo-wide'), false);
  assert.equal(classifyTargets('all-in-one.py').categories.includes('repo-wide'), false);
});

test('check_target_sweep CLI passes on live skill dir and exits 1 on broken fixture', () => {
  const okRes = spawnSync(process.execPath, [CHECKER_CLI, '--skill-dir', SKILL_DIR, '--repo-root', REPO_ROOT], { encoding: 'utf8' });
  assert.equal(okRes.status, 0, okRes.stdout + okRes.stderr);
  const parsed = JSON.parse(okRes.stdout);
  assert.deepEqual([parsed.ok, parsed.playbook_count, parsed.doc_count, parsed.script_count], [true, 7, 10, 4]);
  const dir = mkdtempSync(join(tmpdir(), 'target-sweep-cli-fail-'));
  try {
    cpSync(SKILL_DIR, dir, { recursive: true });
    unlinkSync(join(dir, UI_PB));
    const failRes = spawnSync(process.execPath, [CHECKER_CLI, '--skill-dir', dir, '--repo-root', REPO_ROOT], { encoding: 'utf8' });
    assert.equal(failRes.status, 1, failRes.stdout + failRes.stderr);
    assert.equal(JSON.parse(failRes.stdout).errors.some(e => e.rule === 'playbook-registry'), true);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test('check_target_sweep negative fixtures fail for each promoted rule', async () => {
  const allPbs = ['ui-dashboard', 'theme-pipelines', 'export-submission', 'tests-evals', 'ci-hooks-tooling', 'data-shared-core', 'repo-wide'];
  const cases = [
    ['missing-playbook', d => unlinkSync(join(d, UI_PB)), 'playbook-registry'],
    ['orphan-playbook', d => writeFileSync(join(d, 'references/playbooks/orphan.md'), '# O\n[s](../shared-rules.md)\n[p](../inverse-trust-pyramid.md)\n'), 'playbook-registry'],
    ['empty-playbooks', d => allPbs.forEach(f => unlinkSync(join(d, `references/playbooks/${f}.md`))), 'playbook-registry'],
    ['duplicate-clause', d => ['ui-dashboard.md', 'tests-evals.md'].forEach(f => append(d, `references/playbooks/${f}`, '\n- Always freeze five alternating benchmark rounds before editing any file.\n')), 'deduplication'],
    ['over-60-lines', d => append(d, UI_PB, '\n' + Array.from({ length: 65 }, (_, i) => `l${i}`).join('\n') + '\n'), 'one-screen'],
    ['over-120-prose', d => append(d, UI_PB, '\n' + 'word '.repeat(30).trim() + '\n'), 'one-screen'],
    ['broken-link', d => append(d, UI_PB, '\n[bad](../does-not-exist.md)\n'), 'link-integrity'],
    ['traversal-link', d => append(d, UI_PB, '\n[bad](../../../README.md)\n'), 'link-integrity'],
    ['missing-disable-model-invocation', d => writeFileSync(join(d, 'SKILL.md'), readFileSync(join(d, 'SKILL.md'), 'utf8').replace('disable-model-invocation: true\n', '')), 'manifest'],
    ['openai-policy-mismatch', d => writeFileSync(join(d, 'agents/openai.yaml'), 'policy:\n  allow_implicit_invocation: true\n'), 'manifest'],
    ['description-scalar-block', d => writeFileSync(join(d, 'SKILL.md'), readFileSync(join(d, 'SKILL.md'), 'utf8').replace(/^description: .+$/m, 'description: >\n  wrapped')), 'manifest'],
    ['banned-word', d => append(d, UI_PB, `\nCheck ${'re' + 'al'} failures.\n`), 'banned-words'],
    ['adjectival-true', d => append(d, UI_PB, `\nIt is true that a tr${'ue'} bug failed.\n`), 'banned-words'],
    ['excuse-comment', d => { const p = join(d, 'scripts/classify_target.mjs'); const l = readFileSync(p, 'utf8').split('\n'); l.splice(1, 0, '//' + ' hack: bypass'); writeFileSync(p, l.join('\n')); }, 'excuse-comments'],
    ['inline-excuse-comment-in-test', d => append(d, 'scripts/classify_target.test.mjs', `\nconst x = 1; //${' TODO'} remove\n`), 'excuse-comments'],
    ['command-surface', d => writeFileSync(join(d, 'references/playbooks/repo-wide.md'), readFileSync(join(d, 'references/playbooks/repo-wide.md'), 'utf8').replaceAll('scripts/classify_target.mjs', 'scripts/other.mjs')), 'command-surface'],
    ['missing-repo-path', d => append(d, UI_PB, '\nSee `packages/claude-dev-env/scripts/no_such_file.py`.\n'), 'repo-paths'],
    ['missing-companion-path', d => append(d, 'references/playbooks/ci-hooks-tooling.md', '\nSee `.github/ci/no_such_companion_check.py`.\n'), 'repo-paths', { companionRoot: tmpdir() }],
  ];
  for (const [name, mutate, rule, opts] of cases) {
    const parsed = await withTempCopy(mutate, opts);
    assert.equal(parsed.ok, false, `${name} unexpectedly passed`);
    assert.equal(parsed.errors.some(e => e.rule === rule), true, `${name} missing rule ${rule}: ${JSON.stringify(parsed.errors)}`);
  }
});
