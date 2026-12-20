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

function routeCli(...args) {
  return JSON.parse(execFileSync(process.execPath, [ROUTER_CLI, ...args], { encoding: 'utf8' }));
}

function loadBundleText(playbookRel) {
  return [
    readFileSync(join(SKILL_DIR, playbookRel), 'utf8'),
    readFileSync(join(SKILL_DIR, 'references/shared-rules.md'), 'utf8'),
    readFileSync(join(SKILL_DIR, 'references/inverse-trust-pyramid.md'), 'utf8'),
  ].join('\n');
}

async function withTempSkillCopy(mutate, options = {}) {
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
  {
    playbook: 'ui-dashboard',
    target: 'tools/theme_batch_page',
    expectedCategories: ['ui-dashboard'],
    requiredTerms: ['16.6', '390x844', '4.5:1', 'keep-alive', 'AbortController', 'requestAnimationFrame', 'cleanup', 'suggest'],
  },
  {
    playbook: 'theme-pipelines',
    target: 'build_theme_icons/export_ship_size.py',
    expectedCategories: ['theme-pipelines'],
    requiredTerms: ['nine_patch_validity.py', 'drive_production_backup.py', '.ace-step-turn.lock', 'offline_studio_preview', 'atomic_write.py', 'shell=False', 'cleanup', 'suggest'],
  },
  {
    playbook: 'export-submission',
    target: 'CDP Automations/theme_exports',
    expectedCategories: ['export-submission'],
    requiredTerms: ['mock_portal', 'per_page=100', 'network_guard.py', 'live_portal_access.py', 'journal.py', 'create-github-app-token', 'cleanup', 'suggest'],
  },
  {
    playbook: 'tests-evals',
    target: 'tests/test_doc_cross_references.py',
    expectedCategories: ['tests-evals'],
    requiredTerms: ['check_test_quality.py', 'hung_test_guard.py', 'collected_test_counts.py', 'time.sleep', 'fast-check', 'hypothesis', 'cleanup', 'suggest'],
  },
  {
    playbook: 'ci-hooks-tooling',
    target: '.github/workflows/ci-tests.yml',
    expectedCategories: ['ci-hooks-tooling'],
    requiredTerms: ['pre_tool_use_gates.py', 'managed_native_hook_launcher.mjs', 'ever-shipped-skills.mjs', 'ever-registered-hooks.mjs', 'check_pr_description.py', 'permissions:', '--no-verify', 'cleanup', 'suggest'],
  },
  {
    playbook: 'data-shared-core',
    target: 'shared_utils/theme_db/theme_queue_reader.py',
    expectedCategories: ['data-shared-core'],
    requiredTerms: ['status_core.js', 'hub_core.js', 'board_core.js', 'start_context_projection.py', 'context-budget.json', 'Object.hasOwn', 'cleanup', 'suggest'],
  },
  {
    playbook: 'repo-wide',
    target: 'whole repo',
    expectedCategories: ['repo-wide'],
    requiredTerms: ['scripts/classify_target.mjs', 'separate-before-serializing-shared-state', 'TBD', 'cleanup', 'suggest'],
  },
];

for (const tc of REPLAY_CASES) {
  test(`replay: ${tc.playbook} routes cleanly and keeps verified guards reachable`, () => {
    const routing = routeCli(tc.target);
    assert.deepEqual(routing.categories, tc.expectedCategories);
    assert.equal(routing.playbooks.includes(`references/playbooks/${tc.playbook}.md`), true);
    const bundle = loadBundleText(`references/playbooks/${tc.playbook}.md`);
    for (const term of tc.requiredTerms) {
      assert.equal(bundle.includes(term), true, `${tc.playbook} bundle missing required term: ${term}`);
    }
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
  assert.equal(parsed.ok, true);
  assert.equal(parsed.playbook_count, 7);
  assert.equal(parsed.doc_count, 10);
  assert.equal(parsed.script_count, 4);

  const dir = mkdtempSync(join(tmpdir(), 'target-sweep-cli-fail-'));
  try {
    cpSync(SKILL_DIR, dir, { recursive: true });
    unlinkSync(join(dir, 'references/playbooks/ui-dashboard.md'));
    const failRes = spawnSync(process.execPath, [CHECKER_CLI, '--skill-dir', dir, '--repo-root', REPO_ROOT], { encoding: 'utf8' });
    assert.equal(failRes.status, 1, failRes.stdout + failRes.stderr);
    const failParsed = JSON.parse(failRes.stdout);
    assert.equal(failParsed.errors.some(e => e.rule === 'playbook-registry'), true);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test('check_target_sweep negative fixtures fail for each promoted rule', async () => {
  const bannedSample = 're' + 'al';
  const cases = [
    ['missing-playbook', dir => unlinkSync(join(dir, 'references/playbooks/ui-dashboard.md')), 'playbook-registry'],
    ['orphan-playbook', dir => writeFileSync(join(dir, 'references/playbooks/orphan.md'), '# Orphan\n[s](../shared-rules.md)\n[p](../inverse-trust-pyramid.md)\n'), 'playbook-registry'],
    ['empty-playbooks', dir => {
      for (const f of ['ui-dashboard', 'theme-pipelines', 'export-submission', 'tests-evals', 'ci-hooks-tooling', 'data-shared-core', 'repo-wide']) {
        unlinkSync(join(dir, `references/playbooks/${f}.md`));
      }
    }, 'playbook-registry'],
    ['duplicate-clause', dir => {
      const line = '\n- Always freeze five alternating benchmark rounds before editing any file.\n';
      for (const f of ['ui-dashboard.md', 'tests-evals.md']) {
        const p = join(dir, 'references/playbooks', f);
        writeFileSync(p, readFileSync(p, 'utf8') + line);
      }
    }, 'deduplication'],
    ['over-60-lines', dir => {
      const p = join(dir, 'references/playbooks/ui-dashboard.md');
      writeFileSync(p, readFileSync(p, 'utf8') + '\n' + Array.from({ length: 65 }, (_, i) => `l${i}`).join('\n') + '\n');
    }, 'one-screen'],
    ['over-120-prose', dir => {
      const p = join(dir, 'references/playbooks/ui-dashboard.md');
      writeFileSync(p, readFileSync(p, 'utf8') + '\n' + 'word '.repeat(30).trim() + '\n');
    }, 'one-screen'],
    ['broken-link', dir => {
      const p = join(dir, 'references/playbooks/ui-dashboard.md');
      writeFileSync(p, readFileSync(p, 'utf8') + '\n[bad](../does-not-exist.md)\n');
    }, 'link-integrity'],
    ['traversal-link', dir => {
      const p = join(dir, 'references/playbooks/ui-dashboard.md');
      writeFileSync(p, readFileSync(p, 'utf8') + '\n[bad](../../../README.md)\n');
    }, 'link-integrity'],
    ['missing-disable-model-invocation', dir => {
      const p = join(dir, 'SKILL.md');
      writeFileSync(p, readFileSync(p, 'utf8').replace('disable-model-invocation: true\n', ''));
    }, 'manifest'],
    ['openai-policy-mismatch', dir => {
      writeFileSync(join(dir, 'agents/openai.yaml'), 'policy:\n  allow_implicit_invocation: true\n');
    }, 'manifest'],
    ['description-scalar-block', dir => {
      const p = join(dir, 'SKILL.md');
      writeFileSync(p, readFileSync(p, 'utf8').replace(/^description: .+$/m, 'description: >\n  wrapped'));
    }, 'manifest'],
    ['banned-word', dir => {
      const p = join(dir, 'references/playbooks/ui-dashboard.md');
      writeFileSync(p, readFileSync(p, 'utf8') + `\nCheck ${bannedSample} failures.\n`);
    }, 'banned-words'],
    ['adjectival-true', dir => {
      const p = join(dir, 'references/playbooks/ui-dashboard.md');
      writeFileSync(p, readFileSync(p, 'utf8') + '\nIt is true that a tr' + 'ue bug failed.\n');
    }, 'banned-words'],
    ['excuse-comment', dir => {
      const p = join(dir, 'scripts/classify_target.mjs');
      const lines = readFileSync(p, 'utf8').split('\n');
      lines.splice(1, 0, '//' + ' hack: temporary bypass');
      writeFileSync(p, lines.join('\n'));
    }, 'excuse-comments'],
    ['inline-excuse-comment-in-test', dir => {
      const p = join(dir, 'scripts/classify_target.test.mjs');
      writeFileSync(p, readFileSync(p, 'utf8') + '\nconst x = 1; //' + ' TODO remove\n');
    }, 'excuse-comments'],
    ['command-surface', dir => {
      const p = join(dir, 'references/playbooks/repo-wide.md');
      writeFileSync(p, readFileSync(p, 'utf8').replaceAll('scripts/classify_target.mjs', 'scripts/other.mjs'));
    }, 'command-surface'],
    ['missing-repo-path', dir => {
      const p = join(dir, 'references/playbooks/ui-dashboard.md');
      writeFileSync(p, readFileSync(p, 'utf8') + '\nSee `packages/claude-dev-env/scripts/no_such_file.py`.\n');
    }, 'repo-paths'],
    ['missing-companion-path', dir => {
      const p = join(dir, 'references/playbooks/ci-hooks-tooling.md');
      writeFileSync(p, readFileSync(p, 'utf8') + '\nSee `.github/ci/no_such_companion_check.py`.\n');
    }, 'repo-paths', { companionRoot: tmpdir() }],
  ];
  for (const [name, mutate, expectedRule, opts] of cases) {
    const parsed = await withTempSkillCopy(mutate, opts);
    assert.equal(parsed.ok, false, `${name} unexpectedly passed`);
    assert.equal(
      parsed.errors.some(e => e.rule === expectedRule),
      true,
      `${name} missing rule ${expectedRule}: ${JSON.stringify(parsed.errors)}`,
    );
  }
});
