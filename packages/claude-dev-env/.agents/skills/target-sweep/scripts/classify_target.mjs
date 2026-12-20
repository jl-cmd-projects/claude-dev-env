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

const tok = body => new RegExp(`(?:^|[^a-z0-9])(?:${body})(?:[^a-z0-9]|$)`, 'i');
const THEME_DB_RE = /(?:^|[/\\])theme_db(?:[/\\]|$)/i;
const THEME_DB_PHRASE_RE = /(?:^|[^a-z0-9])theme[-_ ]db(?:[^a-z0-9]|$)/ig;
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
    phraseRe: tok('theme(?![-_ ]?db)|convert|prep|icons?|dialer|sounds?|ace[-_ ]?step|wallpaper|stp|cert[-_ ]?fix|studio|build_theme_icons|nine[-_ ]?patch|new theme automation'),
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
    pathRe: /\.test\.[cm]?[jt]s$|test_[^/\\]+\.py$/i,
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

export function classifyTargets(inputs = []) {
  const parts = (Array.isArray(inputs) ? inputs : [inputs])
    .flatMap(x => String(x ?? '').trim().split(/\s+/))
    .filter(Boolean);
  if (!parts.length) return { categories: ['repo-wide'], playbooks: [PLAYBOOKS['repo-wide']], fan_out: true };
  const phraseText = parts.join(' ');
  const themePhrase = parts.filter(p => !THEME_DB_RE.test(p)).join(' ').replace(THEME_DB_PHRASE_RE, ' ');
  const ciParts = parts.filter(p => !(UI_SKILL_PATH_RE.test(p) && !/\.ya?ml$/i.test(p)));
  const ciPhrase = ciParts.join(' ');
  const matched = new Set();
  for (const { cat, phraseRe, pathRe } of RULES) {
    const activeParts = cat === 'ci-hooks-tooling' ? ciParts : parts;
    const activePhrase = cat === 'theme-pipelines' ? themePhrase : cat === 'ci-hooks-tooling' ? ciPhrase : phraseText;
    if (phraseRe.test(activePhrase) || (pathRe && activeParts.some(p => pathRe.test(p)))) {
      matched.add(cat);
    }
  }
  if (WHOLE_REPO_RE.test(phraseText) || matched.size >= 3) matched.add('repo-wide');
  if (!matched.size) matched.add('data-shared-core');
  const order = Object.keys(PLAYBOOKS).filter(k => matched.has(k));
  return { categories: order, playbooks: order.map(k => PLAYBOOKS[k]), fan_out: order.length > 1 };
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  const routing = classifyTargets(process.argv.slice(2));
  process.stdout.write(`${JSON.stringify(routing, null, 2)}\n`);
}
