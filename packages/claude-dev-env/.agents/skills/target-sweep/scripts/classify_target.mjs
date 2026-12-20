#!/usr/bin/env node
import { resolve } from 'node:path';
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

const tok = body => new RegExp(`(?:^|[^a-z0-9])(?:${body})(?:[^a-z0-9]|$)`, 'i');
const THEME_DB_RE = /(?:^|[/\\])theme_db(?:[/\\]|$)/i;
const UI_TOOL_PATH_RE = /(?:^|[/\\])tools[/\\](?:theme_batch_page|nightly_findings_dashboard)(?:[/\\]|$)/i;
const THEME_EXPORT_PATH_RE = /(?:^|[/\\])theme_exports(?:[/\\]|$)/i;
const BUILD_THEME_ICONS_PATH_RE = /(?:^|[/\\])build_theme_icons(?:[/\\]|$)/i;
const WORKFLOW_PATH_RE = /(?:^|[/\\])\.github[/\\]workflows[/\\]/i;
const CLI_MODULE_FILENAME_RE = /[/\\](?:run_)?cli(?:_[a-z0-9]+)?\.py(?::\d+)?$/i;
const UI_SKILL_RE = '(?:agent[-_ ]?hub|agent[-_ ]?status[-_ ]?(?:page|watchdog)|work[-_ ]?board)';
const UI_SKILL_PATH_RE = new RegExp(`(?:^|[/\\\\])\\.agents[/\\\\]skills[/\\\\]${UI_SKILL_RE}(?:[/\\\\]|$)`, 'i');

const RULES = [
  {
    cat: 'ui-dashboard',
    phraseRe: tok('ui|dashboard|status[-_ ]?page|status[-_ ]?core|agent[-_ ]?hub|agent[-_ ]?status[-_ ]?watchdog|hub|html|css|review[-_ ]?page|batch[-_ ]?page|frontend|electron|panel|drawer|work[-_ ]?board|board[-_ ]?core'),
    pathRe: /\.html?$|\.css$|\.tsx?$/i,
  },
  {
    cat: 'theme-pipelines',
    phraseRe: tok('theme(?![-_ ]?db)|convert|prep|icons?|dialer|sounds?|ace[-_ ]?step|wallpaper|stp|cert[-_ ]?fix|studio|nine[-_ ]?patch'),
    pathRe: null,
  },
  {
    cat: 'export-submission',
    phraseRe: tok('export|submi(?:t|ssion)|portal|cdp|seller|discount|youtube|upload|publish(?:er)?|delivery|promot(?:e|er)|api[-_ ]?client|verify[-_ ]?installable[-_ ]?package'),
    pathRe: null,
  },
  {
    cat: 'tests-evals',
    phraseRe: tok('tests?|pytest|evals?|playwright|e2e|property|fast[-_ ]?check|hypothesis|fixtures?|bench(?:mark)?'),
    pathRe: /\.test\.[cm]?[jt]s$|(?:^|[/\\])test_[^/\\]+\.py$/i,
  },
  {
    cat: 'ci-hooks-tooling',
    phraseRe: tok('ci|workflow|hooks?(?![-_ ]?archived)|merge[-_ ]?queue|shepherd|lint|gate|tooling|cli|skills?(?![-_ ]?archived)|installer|ever[-_ ]?shipped'),
    pathRe: new RegExp(`(^|[/\\\\])(\\.github|\\.claude[/\\\\]hooks|hooks|bin|scripts|tools)([/\\\\]|$)|(^|[/\\\\])\\.agents[/\\\\]skills([/\\\\](?!${UI_SKILL_RE}([/\\\\]|$))|$)|\\.ya?ml$`, 'i'),
  },
  {
    cat: 'data-shared-core',
    phraseRe: tok('shared[-_ ]?utils|data|sql|neon|postgres|db|database|config|schema|migration|core|data[-_ ]?model'),
    pathRe: /(^|[/\\])packages[/\\](?!claude-dev-env[/\\](hooks|bin|scripts|\.agents[/\\]skills)([/\\]|$))|\.sql$/i,
  },
];

const WHOLE_REPO_RE = /^(?:whole[-_ ]?repo|entire[-_ ]?repo|all|everything|repo[-_ ]?wide|monorepo)$/i;

function splitInputTokens(raw) {
  const s = String(raw ?? '').trim();
  if (!s) return [];
  const pieces = s.split(/\s+/);
  const out = [];
  for (const piece of pieces) {
    const prev = out[out.length - 1];
    if (prev && /[/\\]/.test(prev) && !/\.[a-z0-9]{1,8}(?::\d+)?$/i.test(prev) && /[/\\]/.test(piece)) {
      out[out.length - 1] = `${prev} ${piece}`;
    } else {
      out.push(piece);
    }
  }
  return out;
}

export function classifyTargets(inputs = []) {
  const parts = (Array.isArray(inputs) ? inputs : [inputs])
    .flatMap(splitInputTokens)
    .filter(Boolean);
  if (!parts.length) return { categories: ['repo-wide'], playbooks: [PLAYBOOKS['repo-wide']], fan_out: true };
  const phraseText = parts.join(' ');
  const themePhrase = parts
    .filter(p => !THEME_DB_RE.test(p) && !THEME_EXPORT_PATH_RE.test(p) && !UI_TOOL_PATH_RE.test(p))
    .join(' ');
  const exportPhrase = parts.filter(p => !BUILD_THEME_ICONS_PATH_RE.test(p)).join(' ');
  const testsPhrase = parts.filter(p => !WORKFLOW_PATH_RE.test(p)).join(' ');
  const ciParts = parts.filter(p => !((UI_SKILL_PATH_RE.test(p) || UI_TOOL_PATH_RE.test(p)) && !/\.ya?ml$/i.test(p)));
  const ciPhrase = ciParts.map(p => p.replace(CLI_MODULE_FILENAME_RE, '/module.py')).join(' ');
  const matched = new Set();
  for (const { cat, phraseRe, pathRe } of RULES) {
    const activeParts = cat === 'ci-hooks-tooling' ? ciParts : parts;
    const activePhrase =
      cat === 'theme-pipelines' ? themePhrase
        : cat === 'export-submission' ? exportPhrase
          : cat === 'tests-evals' ? testsPhrase
            : cat === 'ci-hooks-tooling' ? ciPhrase
              : phraseText;
    if (phraseRe.test(activePhrase) || (pathRe && activeParts.some(p => pathRe.test(p)))) {
      matched.add(cat);
    }
  }
  if (WHOLE_REPO_RE.test(phraseText) || matched.size >= 3) matched.add('repo-wide');
  if (!matched.size) matched.add('data-shared-core');
  const order = Object.keys(PLAYBOOKS).filter(k => matched.has(k));
  return { categories: order, playbooks: order.map(k => PLAYBOOKS[k]), fan_out: order.length > 1 };
}

if (process.argv[1] && pathToFileURL(resolve(process.argv[1])).href === import.meta.url) {
  const routing = classifyTargets(process.argv.slice(2));
  process.stdout.write(`${JSON.stringify(routing, null, 2)}\n`);
}
