#!/usr/bin/env node
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { dirname, isAbsolute, join, relative, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const MAX_DESCRIPTION_CHARS = 280;
const MAX_PLAYBOOK_LINES = 60;
const MAX_PROSE_LINE_CHARS = 120;
const REQUIRED_SHARED_REFS = [
  'references/inverse-trust-pyramid.md',
  'references/shared-rules.md',
];
const CODEX_POLICY_OFF = 'policy:\n  allow_implicit_invocation: false\n';
const BANNED_WORD_RE = /\b(?:real-world|really|real|actually|actual|genuine)\b/ig;
const ADJECTIVAL_TRUE_RE = /\btrue\b/ig;
const PREDICATIVE_TRUE_LEADS = new Set([
  'is', 'are', 'was', 'were', 'be', 'been', 'being',
  'stays', 'remains', 'holds', 'returns', 'sets', 'equals',
]);
const EXCUSE_COMMENT_RE = /(?:\/\/|\/\*)\s*(?:hack|workaround|TODO|FIXME|XXX|eslint-disable|@ts-ignore|@ts-expect-error)\b/i;
const CDE_ONLY_PATH_RE = /`((?:packages\/claude-dev-env|\.agents\/skills\/verify)\/[A-Za-z0-9_./-]+\.(?:py|mjs|js|md|json|yml|yaml|sh|ps1))`/g;
const COMPANION_OR_SHARED_PATH_RE = /`((?:\.github|scripts)\/[A-Za-z0-9_./-]+\.(?:py|mjs|js|md|json|yml|yaml|sh|ps1))`/g;
const LOCAL_LINK_RE = /\]\(([^)#\s"']+)(?:#[^)\s"']*)?(?:\s+["'][^"']*["'])?\)/g;

let importSeq = 0;

function normalizeLf(text) {
  return text.replace(/\r\n/g, '\n').replace(/\r/g, '\n');
}

function listFilesRecursive(dir) {
  if (!existsSync(dir)) return [];
  const results = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) results.push(...listFilesRecursive(full));
    else if (entry.isFile()) results.push(full);
  }
  return results.sort();
}

function isInsideRoot(root, candidate) {
  const rel = relative(root, candidate);
  return !rel.startsWith('..') && !isAbsolute(rel);
}

function normalizeClause(line) {
  let s = line.trim();
  if (!s || s.startsWith('#') || s.startsWith('| ---')) return null;
  s = s.replace(/^[-*+]\s+/, '').replace(/^\d+\.\s+/, '');
  s = s.replace(/\[([^\]]+)\]\([^)]+\)/g, '$1');
  s = s.replace(/[*_`]+/g, '');
  s = s.replace(/\s+/g, ' ').trim().toLowerCase().replace(/[.:;]+$/, '');
  return s.split(' ').length >= 6 ? s : null;
}

function isProseLineExempt(line) {
  const s = line.trim();
  if (!s || s.startsWith('|') || s.startsWith('```')) return true;
  if (/https?:\/\/\S+/.test(s) && s.replace(/https?:\/\/\S+/g, '<URL>').length <= MAX_PROSE_LINE_CHARS) return true;
  if (/\]\([^)]+\)/.test(s) && s.replace(/\]\([^)]+\)/g, ']()').length <= MAX_PROSE_LINE_CHARS) return true;
  if (/^(?:[-*+]|\d+\.)?\s*`[^`]+`$/.test(s)) return true;
  if (/(?:python|node|gh|git|pytest|npm)\s+/.test(s) && s.includes('`')) {
    if (s.replace(/`[^`]+`/g, '<CMD>').length <= MAX_PROSE_LINE_CHARS) return true;
  }
  if (/[A-Za-z0-9_.-]+\/[A-Za-z0-9_./-]{25,}/.test(s)) {
    if (s.replace(/[A-Za-z0-9_.-]+\/[A-Za-z0-9_./-]+/g, '<PATH>').length <= MAX_PROSE_LINE_CHARS) return true;
  }
  return false;
}

function stripInlineNonProse(line) {
  return line
    .replace(/`[^`]*`/g, ' ')
    .replace(/\]\([^)]*\)/g, ']()')
    .replace(/https?:\/\/\S+/g, ' ')
    .replace(/<[A-Za-z_][^>]*>/g, ' ');
}

function findBannedWords(text) {
  const hits = [];
  const rawLf = normalizeLf(text);
  const body = rawLf.replace(/^---\n[\s\S]*?\n---(?:\n|$)/, match => '\n'.repeat(match.split('\n').length - 1));
  const lines = body.split('\n');
  let fenceLen = 0;
  for (let i = 0; i < lines.length; i++) {
    const raw = lines[i];
    const fenceMatch = /^\s*(`{3,})/.exec(raw);
    if (fenceMatch) {
      if (fenceLen === 0) fenceLen = fenceMatch[1].length;
      else if (fenceMatch[1].length >= fenceLen && raw.trim() === fenceMatch[1]) fenceLen = 0;
      continue;
    }
    if (fenceLen > 0) continue;
    const prose = stripInlineNonProse(raw);
    for (const m of prose.matchAll(BANNED_WORD_RE)) {
      hits.push({ line: i + 1, word: m[0] });
    }
    for (const tm of prose.matchAll(ADJECTIVAL_TRUE_RE)) {
      const before = prose.slice(0, tm.index).trim().toLowerCase().split(/\s+/);
      const prev = (before[before.length - 1] ?? '').replace(/[,;:("']+$/, '');
      if (!PREDICATIVE_TRUE_LEADS.has(prev)) hits.push({ line: i + 1, word: 'true' });
    }
  }
  return hits;
}

async function loadPlaybooksMap(skillDir) {
  const classifierPath = join(skillDir, 'scripts', 'classify_target.mjs');
  if (!existsSync(classifierPath)) return null;
  const mod = await import(`${pathToFileURL(classifierPath).href}?t=${++importSeq}`);
  return mod.PLAYBOOKS ?? null;
}

export async function checkTargetSweep(skillDir, options = {}) {
  const root = resolve(skillDir);
  const repoRoot = options.repoRoot ? resolve(options.repoRoot) : null;
  const companionRoot = options.companionRoot ? resolve(options.companionRoot) : null;
  const errors = [];
  const docTexts = new Map();
  const addError = (rule, message) => errors.push({ rule, message });
  const readCached = file => {
    if (!docTexts.has(file)) docTexts.set(file, normalizeLf(readFileSync(file, 'utf8')));
    return docTexts.get(file);
  };

  const skillMdPath = join(root, 'SKILL.md');
  const openaiPath = join(root, 'agents', 'openai.yaml');
  const playbooksDir = join(root, 'references', 'playbooks');

  if (!existsSync(skillMdPath)) {
    addError('manifest', 'SKILL.md is missing');
    return { ok: false, errors, playbook_count: 0, doc_count: 0, script_count: 0 };
  }

  const skillMd = readCached(skillMdPath);
  const fmMatch = /^---\n([\s\S]*?)\n---(?:\n|$)/.exec(skillMd);
  if (!fmMatch) {
    addError('manifest', 'SKILL.md is missing YAML frontmatter');
  } else {
    const fm = fmMatch[1];
    if (!/^name:\s*target-sweep$/m.test(fm)) addError('manifest', 'SKILL.md frontmatter must set name: target-sweep');
    if (!/^disable-model-invocation:\s*true$/m.test(fm)) addError('manifest', 'SKILL.md frontmatter must set disable-model-invocation: true');
    const descMatch = /^description:\s*(.+)$/m.exec(fm);
    if (!descMatch) addError('manifest', 'SKILL.md frontmatter must set description');
    else {
      const desc = descMatch[1].trim();
      if (/^[>|][+-]?$/.test(desc)) addError('manifest', 'SKILL.md description must be a single-line scalar');
      else if (desc.length > MAX_DESCRIPTION_CHARS) {
        addError('manifest', `SKILL.md description exceeds ${MAX_DESCRIPTION_CHARS} chars (${desc.length})`);
      }
    }
  }

  if (!existsSync(openaiPath) || normalizeLf(readFileSync(openaiPath, 'utf8')) !== CODEX_POLICY_OFF) {
    addError('manifest', 'agents/openai.yaml must set policy.allow_implicit_invocation: false');
  }

  const playbookPaths = listFilesRecursive(playbooksDir).filter(p => p.endsWith('.md'));
  if (playbookPaths.length === 0) {
    addError('playbook-registry', 'references/playbooks/ contains zero playbook markdown files');
  }

  const playbooksMap = await loadPlaybooksMap(root);
  if (!playbooksMap || typeof playbooksMap !== 'object' || Array.isArray(playbooksMap)) {
    addError('playbook-registry', 'scripts/classify_target.mjs must export PLAYBOOKS object');
  } else {
    const mapKeys = Object.keys(playbooksMap);
    const expectedRel = new Set(Object.values(playbooksMap));
    if (expectedRel.size !== mapKeys.length) {
      addError('playbook-registry', 'PLAYBOOKS maps multiple keys to the same path');
    }
    const diskRel = new Set(playbookPaths.map(p => relative(root, p).replace(/\\/g, '/')));
    for (const rel of expectedRel) {
      if (!diskRel.has(rel)) addError('playbook-registry', `missing playbook listed in PLAYBOOKS: ${rel}`);
      if (!skillMd.includes(rel)) addError('link-integrity', `SKILL.md missing link to ${rel}`);
    }
    for (const rel of diskRel) {
      if (!expectedRel.has(rel)) addError('playbook-registry', `orphan playbook absent from PLAYBOOKS: ${rel}`);
    }
  }

  for (const reqRef of REQUIRED_SHARED_REFS) {
    if (!existsSync(join(root, reqRef))) addError('link-integrity', `missing required reference: ${reqRef}`);
    if (!skillMd.includes(reqRef)) addError('link-integrity', `SKILL.md missing link to ${reqRef}`);
  }

  const docFiles = [skillMdPath, ...listFilesRecursive(join(root, 'references')).filter(p => p.endsWith('.md'))];
  for (const file of docFiles) {
    const rel = relative(root, file).replace(/\\/g, '/');
    const text = readCached(file);
    let m;
    LOCAL_LINK_RE.lastIndex = 0;
    while ((m = LOCAL_LINK_RE.exec(text)) !== null) {
      const target = m[1].trim();
      if (/^(?:https?:|mailto:)/.test(target)) continue;
      const targetPath = resolve(dirname(file), target);
      if (!isInsideRoot(root, targetPath) || !existsSync(targetPath)) {
        addError('link-integrity', `${rel} has broken local link: ${target}`);
      }
    }
    for (const hit of findBannedWords(text)) {
      addError('banned-words', `${rel}:${hit.line} contains banned word "${hit.word}"`);
    }
    if (repoRoot) {
      CDE_ONLY_PATH_RE.lastIndex = 0;
      while ((m = CDE_ONLY_PATH_RE.exec(text)) !== null) {
        if (!existsSync(join(repoRoot, m[1]))) {
          addError('repo-paths', `${rel} references missing repo path: ${m[1]}`);
        }
      }
      if (companionRoot) {
        COMPANION_OR_SHARED_PATH_RE.lastIndex = 0;
        while ((m = COMPANION_OR_SHARED_PATH_RE.exec(text)) !== null) {
          if (!existsSync(join(repoRoot, m[1])) && !existsSync(join(companionRoot, m[1]))) {
            addError('repo-paths', `${rel} references missing path in both repos: ${m[1]}`);
          }
        }
      }
    }
  }

  const clauseOwners = new Map();
  for (const full of playbookPaths) {
    const rel = relative(root, full).replace(/\\/g, '/');
    const text = readCached(full);
    const lines = text.split('\n');
    const lineCount = text.endsWith('\n') ? lines.length - 1 : lines.length;
    if (lineCount > MAX_PLAYBOOK_LINES) {
      addError('one-screen', `${rel} has ${lineCount} lines (limit ${MAX_PLAYBOOK_LINES})`);
    }
    if (!text.includes('../shared-rules.md')) {
      addError('link-integrity', `${rel} missing link to ../shared-rules.md`);
    }
    if (!text.includes('../inverse-trust-pyramid.md')) {
      addError('link-integrity', `${rel} missing link to ../inverse-trust-pyramid.md`);
    }
    let fenceLen = 0;
    for (let i = 0; i < lines.length; i++) {
      const line = lines[i];
      const fenceMatch = /^\s*(`{3,})/.exec(line);
      if (fenceMatch) {
        if (fenceLen === 0) fenceLen = fenceMatch[1].length;
        else if (fenceMatch[1].length >= fenceLen && line.trim() === fenceMatch[1]) fenceLen = 0;
        continue;
      }
      if (fenceLen > 0) continue;
      if (line.length > MAX_PROSE_LINE_CHARS && !isProseLineExempt(line)) {
        addError('one-screen', `${rel}:${i + 1} prose line is ${line.length} chars (limit ${MAX_PROSE_LINE_CHARS})`);
      }
      const nc = normalizeClause(line);
      if (nc) {
        if (!clauseOwners.has(nc)) clauseOwners.set(nc, new Set());
        clauseOwners.get(nc).add(rel);
      }
    }
    if (fenceLen > 0) addError('one-screen', `${rel} has an unclosed code fence`);
  }

  for (const [clause, owners] of clauseOwners.entries()) {
    if (owners.size >= 2) {
      addError('deduplication', `clause repeated across ${[...owners].sort().join(', ')}: ${clause.slice(0, 80)}`);
    }
  }

  const scriptFiles = listFilesRecursive(join(root, 'scripts')).filter(p => p.endsWith('.mjs'));
  for (const file of scriptFiles) {
    const rel = relative(root, file).replace(/\\/g, '/');
    const lines = normalizeLf(readFileSync(file, 'utf8')).split('\n');
    for (let i = 0; i < lines.length; i++) {
      if (EXCUSE_COMMENT_RE.test(lines[i])) {
        addError('excuse-comments', `${rel}:${i + 1} contains workaround-excuse comment`);
      }
    }
  }

  const routerPath = join(root, 'scripts', 'classify_target.mjs');
  if (!existsSync(routerPath)) addError('command-surface', 'missing scripts/classify_target.mjs');
  if (!skillMd.includes('scripts/classify_target.mjs')) {
    addError('command-surface', 'SKILL.md missing scripts/classify_target.mjs command');
  }
  const repoWidePath = join(playbooksDir, 'repo-wide.md');
  if (existsSync(repoWidePath) && !readCached(repoWidePath).includes('scripts/classify_target.mjs')) {
    addError('command-surface', 'references/playbooks/repo-wide.md missing scripts/classify_target.mjs command');
  }

  return {
    ok: errors.length === 0,
    errors,
    playbook_count: playbookPaths.length,
    doc_count: docFiles.length,
    script_count: scriptFiles.length,
  };
}

function requireValue(argv, index, flag) {
  const val = argv[index];
  if (!val || val.startsWith('--')) throw new Error(`missing value for ${flag}`);
  return resolve(val);
}

function parseArgs(argv) {
  const opts = { skillDir: resolve(import.meta.dirname, '..'), repoRoot: null, companionRoot: null };
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg === '--skill-dir') opts.skillDir = requireValue(argv, ++i, arg);
    else if (arg === '--repo-root') opts.repoRoot = requireValue(argv, ++i, arg);
    else if (arg === '--companion-root') opts.companionRoot = requireValue(argv, ++i, arg);
    else if (arg === '--help' || arg === '-h') {
      process.stdout.write('usage: check_target_sweep.mjs [--skill-dir <dir>] [--repo-root <dir>] [--companion-root <dir>]\n');
      process.exit(0);
    } else {
      throw new Error(`unknown argument: ${arg}`);
    }
  }
  return opts;
}

if (process.argv[1] && pathToFileURL(resolve(process.argv[1])).href === import.meta.url) {
  const opts = parseArgs(process.argv.slice(2));
  const result = await checkTargetSweep(opts.skillDir, { repoRoot: opts.repoRoot, companionRoot: opts.companionRoot });
  process.stdout.write(`${JSON.stringify(result, null, 2)}\n`);
  process.exit(result.ok ? 0 : 1);
}
