#!/usr/bin/env node
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { dirname, isAbsolute, join, relative, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const MAX_DESC = 280;
const MAX_LINES = 60;
const MAX_PROSE = 120;
const SHARED_REFS = ['references/inverse-trust-pyramid.md', 'references/shared-rules.md'];
const CODEX_OFF = 'policy:\n  allow_implicit_invocation: false\n';
const BANNED_RE = /\b(?:real-world|really|real|actually|actual|genuine)\b/ig;
const TRUE_RE = /\btrue\b/ig;
const PRED_TRUE = new Set(['is', 'are', 'was', 'were', 'be', 'been', 'being', 'stays', 'remains', 'holds', 'returns', 'sets', 'equals']);
const EXCUSE_RE = /(?:\/\/|\/\*)\s*(?:hack|workaround|TODO|FIXME|XXX|eslint-disable|@ts-ignore|@ts-expect-error)\b/i;
const CDE_PATH_RE = /`((?:packages\/claude-dev-env|\.agents\/skills\/verify)\/[A-Za-z0-9_./-]+\.(?:py|mjs|js|md|json|yml|yaml|sh|ps1))`/g;
const SHARED_PATH_RE = /`((?:\.github|scripts)\/[A-Za-z0-9_./-]+\.(?:py|mjs|js|md|json|yml|yaml|sh|ps1))`/g;
const LINK_RE = /\]\(([^)#\s"']+)(?:#[^)\s"']*)?(?:\s+["'][^"']*["'])?\)/g;

let importSeq = 0;

const normLf = t => t.replace(/\r\n?/g, '\n');
const posixRel = (root, p) => relative(root, p).replace(/\\/g, '/');
const isInside = (root, p) => { const r = relative(root, p); return !r.startsWith('..') && !isAbsolute(r); };

function walk(dir) {
  if (!existsSync(dir)) return [];
  return readdirSync(dir, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name)).flatMap(e => {
    const full = join(dir, e.name);
    return e.isDirectory() ? walk(full) : e.isFile() ? [full] : [];
  });
}

function eachProseLine(text, fn) {
  let fence = 0;
  const lines = text.split('\n');
  for (let i = 0; i < lines.length; i++) {
    const m = /^\s*(`{3,})/.exec(lines[i]);
    if (m) {
      if (!fence) fence = m[1].length;
      else if (m[1].length >= fence && lines[i].trim() === m[1]) fence = 0;
      continue;
    }
    if (!fence) fn(lines[i], i + 1);
  }
  return fence === 0;
}

function normalizeClause(line) {
  const s = line.trim()
    .replace(/^(?:[-*+]|\d+\.)\s+/, '')
    .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
    .replace(/[*_`]+/g, '')
    .replace(/\s+/g, ' ').trim().toLowerCase().replace(/[.:;]+$/, '');
  return !s || s.startsWith('#') || s.startsWith('| ---') || s.split(' ').length < 6 ? null : s;
}

function isExemptLine(line) {
  const s = line.trim();
  if (!s || s.startsWith('|') || s.startsWith('```')) return true;
  if (/https?:\/\/\S+/.test(s) && s.replace(/https?:\/\/\S+/g, '<URL>').length <= MAX_PROSE) return true;
  if (/\]\([^)]+\)/.test(s) && s.replace(/\]\([^)]+\)/g, ']()').length <= MAX_PROSE) return true;
  if (/^(?:[-*+]|\d+\.)?\s*`[^`]+`$/.test(s)) return true;
  if (/(?:python|node|gh|git|pytest|npm)\s+/.test(s) && s.includes('`') && s.replace(/`[^`]+`/g, '<CMD>').length <= MAX_PROSE) return true;
  return /[A-Za-z0-9_.-]+\/[A-Za-z0-9_./-]{25,}/.test(s) && s.replace(/[A-Za-z0-9_.-]+\/[A-Za-z0-9_./-]+/g, '<PATH>').length <= MAX_PROSE;
}

function scanBanned(text, rel, add) {
  const body = text.replace(/^---\n[\s\S]*?\n---(?:\n|$)/, m => '\n'.repeat(m.split('\n').length - 1));
  eachProseLine(body, (raw, lineNo) => {
    const prose = raw.replace(/`[^`]*`/g, ' ').replace(/\]\([^)]*\)/g, ']()').replace(/https?:\/\/\S+/g, ' ').replace(/<[A-Za-z_][^>]*>/g, ' ');
    for (const m of prose.matchAll(BANNED_RE)) add('banned-words', `${rel}:${lineNo} contains banned word "${m[0]}"`);
    for (const m of prose.matchAll(TRUE_RE)) {
      const prev = (prose.slice(0, m.index).trim().toLowerCase().split(/\s+/).pop() ?? '').replace(/[,;:("']+$/, '');
      if (!PRED_TRUE.has(prev)) add('banned-words', `${rel}:${lineNo} contains banned word "true"`);
    }
  });
}

function checkRegexPaths(re, text, ok, onFail) {
  re.lastIndex = 0;
  let m;
  while ((m = re.exec(text)) !== null) if (!ok(m[1])) onFail(m[1]);
}

async function loadPlaybooks(skillDir) {
  const p = join(skillDir, 'scripts', 'classify_target.mjs');
  return existsSync(p) ? (await import(`${pathToFileURL(p).href}?t=${++importSeq}`)).PLAYBOOKS ?? null : null;
}

export async function checkTargetSweep(skillDir, options = {}) {
  const root = resolve(skillDir);
  const repoRoot = options.repoRoot ? resolve(options.repoRoot) : null;
  const companionRoot = options.companionRoot ? resolve(options.companionRoot) : null;
  const errors = [];
  const cache = new Map();
  const add = (rule, message) => errors.push({ rule, message });
  const read = f => (cache.has(f) || cache.set(f, normLf(readFileSync(f, 'utf8'))), cache.get(f));

  const skillMdPath = join(root, 'SKILL.md');
  if (!existsSync(skillMdPath)) {
    add('manifest', 'SKILL.md is missing');
    return { ok: false, errors, playbook_count: 0, doc_count: 0, script_count: 0 };
  }

  const skillMd = read(skillMdPath);
  const fm = /^---\n([\s\S]*?)\n---(?:\n|$)/.exec(skillMd)?.[1];
  if (!fm) add('manifest', 'SKILL.md is missing YAML frontmatter');
  else {
    if (!/^name:\s*target-sweep$/m.test(fm)) add('manifest', 'SKILL.md frontmatter must set name: target-sweep');
    if (!/^disable-model-invocation:\s*true$/m.test(fm)) add('manifest', 'SKILL.md frontmatter must set disable-model-invocation: true');
    const desc = /^description:\s*(.+)$/m.exec(fm)?.[1]?.trim();
    if (!desc) add('manifest', 'SKILL.md frontmatter must set description');
    else if (/^[>|][+-]?$/.test(desc)) add('manifest', 'SKILL.md description must be a single-line scalar');
    else if (desc.length > MAX_DESC) add('manifest', `SKILL.md description exceeds ${MAX_DESC} chars (${desc.length})`);
  }

  const openaiPath = join(root, 'agents', 'openai.yaml');
  if (!existsSync(openaiPath) || normLf(readFileSync(openaiPath, 'utf8')) !== CODEX_OFF) {
    add('manifest', 'agents/openai.yaml must set policy.allow_implicit_invocation: false');
  }

  const playbooksDir = join(root, 'references', 'playbooks');
  const playbookPaths = walk(playbooksDir).filter(p => p.endsWith('.md'));
  if (!playbookPaths.length) add('playbook-registry', 'references/playbooks/ contains zero playbook markdown files');

  const playbooks = await loadPlaybooks(root);
  if (!playbooks || typeof playbooks !== 'object' || Array.isArray(playbooks)) {
    add('playbook-registry', 'scripts/classify_target.mjs must export PLAYBOOKS object');
  } else {
    const expected = new Set(Object.values(playbooks));
    const disk = new Set(playbookPaths.map(p => posixRel(root, p)));
    if (expected.size !== Object.keys(playbooks).length) add('playbook-registry', 'PLAYBOOKS maps multiple keys to the same path');
    for (const rel of expected) {
      if (!disk.has(rel)) add('playbook-registry', `missing playbook listed in PLAYBOOKS: ${rel}`);
      if (!skillMd.includes(rel)) add('link-integrity', `SKILL.md missing link to ${rel}`);
    }
    for (const rel of disk) if (!expected.has(rel)) add('playbook-registry', `orphan playbook absent from PLAYBOOKS: ${rel}`);
  }

  for (const ref of SHARED_REFS) {
    if (!existsSync(join(root, ref))) add('link-integrity', `missing required reference: ${ref}`);
    if (!skillMd.includes(ref)) add('link-integrity', `SKILL.md missing link to ${ref}`);
  }

  const docFiles = [skillMdPath, ...walk(join(root, 'references')).filter(p => p.endsWith('.md'))];
  for (const file of docFiles) {
    const rel = posixRel(root, file);
    const text = read(file);
    checkRegexPaths(LINK_RE, text, target => {
      if (/^(?:https?:|mailto:)/.test(target)) return true;
      const dest = resolve(dirname(file), target);
      return isInside(root, dest) && existsSync(dest);
    }, target => add('link-integrity', `${rel} has broken local link: ${target}`));
    scanBanned(text, rel, add);
    if (repoRoot) {
      checkRegexPaths(CDE_PATH_RE, text, p => existsSync(join(repoRoot, p)), p => add('repo-paths', `${rel} references missing repo path: ${p}`));
      if (companionRoot) {
        checkRegexPaths(SHARED_PATH_RE, text, p => existsSync(join(repoRoot, p)) || existsSync(join(companionRoot, p)), p => add('repo-paths', `${rel} references missing path in both repos: ${p}`));
      }
    }
  }

  const clauses = new Map();
  for (const full of playbookPaths) {
    const rel = posixRel(root, full);
    const text = read(full);
    const lineCount = text.split('\n').length - (text.endsWith('\n') ? 1 : 0);
    if (lineCount > MAX_LINES) add('one-screen', `${rel} has ${lineCount} lines (limit ${MAX_LINES})`);
    for (const req of ['../shared-rules.md', '../inverse-trust-pyramid.md']) {
      if (!text.includes(req)) add('link-integrity', `${rel} missing link to ${req}`);
    }
    const closed = eachProseLine(text, (line, lineNo) => {
      if (line.length > MAX_PROSE && !isExemptLine(line)) add('one-screen', `${rel}:${lineNo} prose line is ${line.length} chars (limit ${MAX_PROSE})`);
      const nc = normalizeClause(line);
      if (nc) (clauses.get(nc) ?? clauses.set(nc, new Set()).get(nc)).add(rel);
    });
    if (!closed) add('one-screen', `${rel} has an unclosed code fence`);
  }
  for (const [clause, owners] of clauses) {
    if (owners.size >= 2) add('deduplication', `clause repeated across ${[...owners].sort().join(', ')}: ${clause.slice(0, 80)}`);
  }

  const scriptFiles = walk(join(root, 'scripts')).filter(p => p.endsWith('.mjs'));
  for (const file of scriptFiles) {
    const rel = posixRel(root, file);
    normLf(readFileSync(file, 'utf8')).split('\n').forEach((line, i) => {
      if (EXCUSE_RE.test(line)) add('excuse-comments', `${rel}:${i + 1} contains workaround-excuse comment`);
    });
  }

  if (!skillMd.includes('scripts/classify_target.mjs')) add('command-surface', 'SKILL.md missing scripts/classify_target.mjs command');
  const repoWide = join(playbooksDir, 'repo-wide.md');
  if (existsSync(repoWide) && !read(repoWide).includes('scripts/classify_target.mjs')) {
    add('command-surface', 'references/playbooks/repo-wide.md missing scripts/classify_target.mjs command');
  }

  return { ok: !errors.length, errors, playbook_count: playbookPaths.length, doc_count: docFiles.length, script_count: scriptFiles.length };
}

function parseArgs(argv) {
  const opts = { skillDir: resolve(import.meta.dirname, '..'), repoRoot: null, companionRoot: null };
  const flags = { '--skill-dir': 'skillDir', '--repo-root': 'repoRoot', '--companion-root': 'companionRoot' };
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg === '--help' || arg === '-h') {
      process.stdout.write('usage: check_target_sweep.mjs [--skill-dir <dir>] [--repo-root <dir>] [--companion-root <dir>]\n');
      process.exit(0);
    }
    const key = flags[arg];
    if (!key) throw new Error(`unknown argument: ${arg}`);
    const optionPath = argv[++i];
    if (!optionPath || optionPath.startsWith('--')) throw new Error(`missing value for ${arg}`);
    opts[key] = resolve(optionPath);
  }
  return opts;
}

if (process.argv[1] && pathToFileURL(resolve(process.argv[1])).href === import.meta.url) {
  const opts = parseArgs(process.argv.slice(2));
  const report = await checkTargetSweep(opts.skillDir, { repoRoot: opts.repoRoot, companionRoot: opts.companionRoot });
  process.stdout.write(`${JSON.stringify(report, null, 2)}\n`);
  process.exit(report.ok ? 0 : 1);
}
