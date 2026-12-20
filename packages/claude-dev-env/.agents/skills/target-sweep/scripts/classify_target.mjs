#!/usr/bin/env node
import { pathToFileURL } from 'node:url';

export const PLAYBOOKS = {
  'ui-dashboard': 'references/playbooks/ui-dashboard.md',
  'theme-pipelines': 'references/playbooks/theme-pipelines.md',
  'export-submission': 'references/playbooks/export-submission.md',
  'tests-evals': 'references/playbooks/tests-evals.md',
  'ci-hooks-tooling': 'references/playbooks/ci-hooks-tooling.md',
  'data-shared-core': 'references/playbooks/data-shared-core.md',
  'repo-wide': 'references/playbooks/repo-wide.md',
};

const RULES = [
  ['ui-dashboard', /\b(ui|dashboard|status[-_ ]?page|agent[-_ ]?hub|hub|html|css|review[-_ ]?page|batch[-_ ]?page|frontend|electron|panel|drawer)\b|\.html?$|\.css$|\.tsx?$/i],
  ['theme-pipelines', /\b(theme|convert|prep|icons?|dialer|sounds?|ace[-_ ]?step|wallpaper|stp|cert[-_ ]?fix|studio|build_theme_icons|new theme automation)\b/i],
  ['export-submission', /\b(export|submi(?:t|ssion)|portal|cdp|seller|discount|youtube|upload|publish|delivery|promot(?:e|er)|api[-_ ]?client)\b/i],
  ['tests-evals', /\b(tests?|pytest|evals?|playwright|e2e|property|fast[-_ ]?check|hypothesis|fixtures?|bench(?:mark)?)\b|\.test\.[cm]?[jt]s$|test_[^/\\]+\.py$/i],
  ['ci-hooks-tooling', /(^|[/\\])(\.github|\.claude[/\\]hooks|hooks|bin|scripts|tools|\.agents[/\\]skills)([/\\]|$)|\b(ci|workflow|hooks?|merge[-_ ]?queue|shepherd|lint|gate|tooling|cli|skills?|installer|ever[-_ ]?shipped)\b|\.ya?ml$/i],
  ['data-shared-core', /\b(shared[-_ ]?utils|data|sql|neon|postgres|db|database|config|schema|migration|core|model)\b|(^|[/\\])packages[/\\](?!claude-dev-env[/\\](hooks|bin|\.agents[/\\]skills))|\.sql$/i],
];

const WHOLE_REPO_RE = /\b(whole[-_ ]?repo|entire[-_ ]?repo|all|everything|repo[-_ ]?wide|monorepo)\b/i;

export function classifyTargets(inputs = []) {
  const list = (Array.isArray(inputs) ? inputs : [inputs]).map(x => String(x ?? '').trim()).filter(Boolean);
  if (!list.length) return { categories: ['repo-wide'], playbooks: [PLAYBOOKS['repo-wide']], fan_out: true };
  const joined = list.join(' ');
  const matched = new Set();
  for (const [cat, re] of RULES) if (re.test(joined)) matched.add(cat);
  const whole = WHOLE_REPO_RE.test(joined) || matched.size >= 3;
  if (whole) matched.add('repo-wide');
  if (!matched.size) matched.add('data-shared-core');
  const order = Object.keys(PLAYBOOKS).filter(k => matched.has(k));
  return { categories: order, playbooks: order.map(k => PLAYBOOKS[k]), fan_out: order.length > 1 };
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  const routing = classifyTargets(process.argv.slice(2));
  process.stdout.write(`${JSON.stringify(routing, null, 2)}\n`);
}
