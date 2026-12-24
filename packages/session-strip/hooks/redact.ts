import { holdsPlainWords, isJoiningWord, isProseParagraph, readsAsProse, startsPlainly } from './prose.ts'

export const HIDDEN = '[hidden]'
const ANSI = /(?:\u001b\[|\u009b)[0-?]*[ -/]*[@-~]|(?:\u001b\]|\u009d)[^\u0007\u001b\u009c\u009d]*(?:\u0007|\u001b\\|\u009c)/g
const CONTROL_INSIDE_A_CODE = /[\u0000-\u0006\u0008\u000e-\u001a\u001c-\u001f\u007f-\u009a\u009e\u009f]+/g
const CONTROL = /[\u0000-\u0008\u000e-\u001f\u007f-\u009f]+/g
const UNSEEN = /(?![\u200c\u200d])\p{Cf}/gu
const JOINER_BESIDE_PLAIN_TEXT = /(?<![^\u0000-\u009f])[\u200c\u200d]+|(?<![\u200c\u200d])[\u200c\u200d]+(?![^\u0000-\u009f])/g

const SCAN_LIMIT = 8000
const LONGEST_PLAIN_RUN = 20
const SHORTEST_MIXED_VALUE = 6

const PRIVATE_KEY = /-----BEGIN [A-Z ]{0,40}PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]{0,40}PRIVATE KEY-----|$)/g
const ORPHAN_KEY_END = /^[\s\S]*-----END [A-Z ]{0,40}PRIVATE KEY-----/
const BARE_BASE64_LINE = /^[ \t]*(?=[A-Za-z+/]{0,200}\d)(?=[a-z\d+/]{0,200}[A-Z])(?=[A-Z\d+/]{0,200}[a-z])[A-Za-z0-9+/]{40,}={0,2}[ \t]*$/gm
const LOGIN_IN_ADDRESS = /(\b[a-z][a-z0-9+.-]{0,30}:\/\/)[^\s/]{0,300}@/gi
const PASSWORD_IN_ADDRESS = /(\b[a-z][a-z0-9+.-]{0,30}:\/\/)[^\s/:]{0,200}:(?!\d{1,5}[/?#])\S{0,300}@/gi
const anyCase = (words: string): string => words.replace(/[a-z]/g, letter => `[${letter}${letter.toUpperCase()}]`)

export const SECRET_WORDS = ['password', 'passwd', 'passphrase', 'passcode', 'pswd', 'pwd', 'secret', 'token', 'credential', 'cookie']
export const CAMEL_SHORT_NAME = '(?<=[a-z0-9])(?:Pin|Otp|PIN|OTP)'
const KEY_NAMES = ['(?:api|access|private|auth|secret|signing|encryption|master)[ _-]?key']
const SHORT_NAME = `(?:(?<![A-Za-z])${anyCase('(?:pin|otp)')}|${CAMEL_SHORT_NAME})[sS]?(?![a-z])`
const PASS_NAME = `(?<!${anyCase('(?:by|com|sur)')})(?<!\\b${anyCase('(?:tests|test|checks|suites|cases|all)')} )${anyCase('pass')}(?![A-Za-z])`
const SECRET_NAME = `(?:${anyCase([...KEY_NAMES, ...SECRET_WORDS].join('|'))}|${PASS_NAME}|${SHORT_NAME})`
const SAID_WORDS = [...SECRET_WORDS.filter(word => word !== 'cookie'), 'credentials', ...KEY_NAMES]
const SAID_NAME = `(?:(?<![\\w.-])[\\w.-]{0,80}?(?:${anyCase(SAID_WORDS.join('|'))}|${PASS_NAME})|${SHORT_NAME})`
const SAID_VERB = anyCase('(?:(?:(?:is|was|will be|should be|must be|has been) )?(?:now )?(?:set|changed|reset|updated) to|is|was|to|will be|should be|must be)').replaceAll(' ', '\\s+')

const GAP = '[^\\S\\n]'
const NAMED = `(?<![\\w.-])[\\w.-]{0,80}?${SECRET_NAME}[\\w.-]{0,80}`
const ASSIGNABLE_NAME = `(?:${NAMED}|${anyCase('authorization')})`
const BARE_CHARACTER = '(?:\\\\.|[^\\s"\'\\\\])'
const CLOSED_ON_ITS_LINE = '(?:"(?:\\\\.|[^"\\\\\\n])*"|\'[^\'\\n]*\')'

const ASSIGNMENT = new RegExp(`(${ASSIGNABLE_NAME})[*\`]{0,3}\\\\?["']?${GAP}{0,200}([:=]{1,3}>?)[*\`]{0,3}`, 'g')
const FLAG = new RegExp(`((?<![\\w-])--?[\\w-]{0,80}?${SECRET_NAME}[\\w-]{0,80})(?=\\s)(?!\\s*[:=])`, 'g')
const LOGIN = /(?<![\w-])(?:(?:-u|--user)(?=[\s=])|-u(?=\S))/g
const DATABASE_PASSWORD = /\b(?:mysql|mysqldump|mysqladmin|mariadb|sshpass)\b[^\n|;&]{0,200}?\s-p[ \t]*(?=\S)/g
const SAID = new RegExp(`${SAID_NAME}[*\`"']{0,3}\\s+${SAID_VERB}:?(?=\\s)`, 'g')
const SAID_BEFORE_A_QUOTE = new RegExp(`${SAID_NAME}[*\`]{0,3}\\s+(?=\\\\?["'\\u2018\\u201c])`, 'g')
const SAID_ANYWHERE = new RegExp(`${SAID_NAME}[sS]?(?![A-Za-z])`, 'g')
const BEARER = new RegExp(`\\b${anyCase('bearer')}\\s+(?!(?:auth\\w*|tokens?|headers?|schemes?|credentials?)\\b)(?=[A-Za-z0-9._~+/=-]{6})`, 'g')

const BEARER_VALUE = /[A-Za-z0-9._~+/=-]+/y
const SHELL_WORD = new RegExp(`(?:${BARE_CHARACTER}|${CLOSED_ON_ITS_LINE})*`, 'y')
const BALANCED = new RegExp(`^(?:${BARE_CHARACTER}|${CLOSED_ON_ITS_LINE}|\\s)*$`)
const CLOSED_VALUE =
  /\[hidden\](?![\w$#@%^+=~-])|(?:\\"[^"\\\n]*\\"|"(?:\\[^"\n]|[^"\\\n])*"|'[^'\\\n]*'|\u2018[^\u2019\n]*\u2019|\u201c[^\u201d\n]*\u201d)(?=[\s;&|<>(){}\]`.!?*]|,(?:\s|["{\\]|$)|$)/y
const LABEL_AFTER = /[^\S\n]+(?:button|field|label|link|page|toggle|icon|text|box|tab|menu|option|column|input|hint|message|prompt|screen|form|dialog|heading|row|rule)s?\b/y
const PLAIN_LABEL = /^\W*[A-Z]?[a-z]+(?: [a-z]+)*\W*$/
const QUERY_VALUE = /[^\s&"'\\]+(?=&[\w.%[\]-]+=)/y
const IN_A_QUERY = /[?&][\w.%-]*[:=]$/
const SPACED_VALUE = /pass(?:word|wd|phrase)|pswd|pwd|(?<![a-z])pass(?![a-z])/i
const AUTHORIZATION = /authorization$/i
const COUNTED_NAME = /tokens$|(?:^|[_.-])(?:max|min|limit|count|budget|size|length|usage|ttl|age)(?:$|[_.-])/i
const COUNT = /^\d[\d,.]*[kKmM]?(?![\w$@#%^*+=-])/
const NUMBER_NEXT = /\s+\d{4,}(?![\w-])/y
const TALLY = /^\d{1,3}(?![\w$@#%^*+=-])|^\d+ ?(?:of|\/) ?\d+\b/
const CODE_FILE = /\.(?:[cm]?[jt]sx?|py|md|css|html|json|ya?ml|sh|go|rs|rb|java|kt|swift|sql|txt)[\W\d]*$/
const FLAG_NOUN = /^(?:flags?|options?|arguments?|switch|parameters?|settings?)\b/
const WEB_COMMAND = /(?<![\w/.-])(?:curl|wget|https?|xh)\s(?:(?!&&|, )[^\n|;])*$/
const NAME_MOVED = /\b(?:renam|mak|mov|add|attach|send|sent|pass|cop[iy]|bind|map|migrat|convert|link|connect|writ|sav|stor|expos|append|forward|give)\w*\s+(?:\S+\s+){0,3}$/i
const CONTRACTION = /(?<=(?:^|\s)[A-Za-z]{1,20})'(?=(?:t|s|re|ve|ll|d|m)\b)/g
const APOSTROPHE_OR_ESCAPE = /(?<=[A-Za-z])'(?=[A-Za-z])|\\./g
const QUOTED_LATER = /(?<=[\s(=:,])(["'`\u201c])(?=\S)[^\n]*?(?:["'`\u201d](?![A-Za-z0-9])|$)/g
const WORD = /[^\s"'`=:<>(*[{|]\S*/g

type Span = readonly [start: number, end: number]
type Found = { text: string; index: number; from: number; name: string; mark: string }
type Hidden = { spans: readonly Span[]; readFrom?: number }

const NOTHING: Hidden = { spans: [] }
const isCodeFile = (word: string): boolean => CODE_FILE.test(word)
const isMixed = (word: string): boolean => word.length >= SHORTEST_MIXED_VALUE && /[A-Za-z]/.test(word) && /\d/.test(word) && !isCodeFile(word)
const looksLikeAValue = (word: string): boolean => isMixed(word) || /^(?!#)\W*\d{4,}\W*$/.test(word) || (/[a-z][A-Z]/.test(word) && !isCodeFile(word))

const isBalanced = (said: string): boolean => !/["'\\]/.test(said) || BALANCED.test(said.replace(CONTRACTION, '\u2019'))

function lineEndOf(text: string, from: number): number {
  const at = text.indexOf('\n', from)
  return at === -1 ? text.length : at
}

function endOf(pattern: RegExp, text: string, from: number): number {
  pattern.lastIndex = from
  const found = pattern.exec(text)
  return found ? from + found[0].length : -1
}

function skipGap(text: string, from: number): number {
  let at = from
  while (at < text.length && /\s/.test(text[at]!)) at += 1
  return at
}

function outerQuoteEnd(text: string, from: number): number {
  const line = text.slice(from, lineEndOf(text, from))
  if (!/["'`]/.test(line)) return -1
  const before = text.slice(text.lastIndexOf('\n', from - 1) + 1, from).replace(APOSTROPHE_OR_ESCAPE, '')
  for (const quote of ['"', "'", '`']) {
    if (before.split(quote).length % 2 === 1) continue
    let at = 0
    while (at < line.length && line[at] !== quote) at += line[at] === '\\' ? 2 : 1
    if (at > 0 && at < line.length && /^(?:[\s.,;:)\]}!?]|$)/.test(line.slice(at + 1, at + 2))) return from + at
  }
  return -1
}

function isOpen(text: string, from: number, lineEnd: number): boolean {
  const line = text.slice(from, lineEnd)
  const below = /^\n(?:[^\S\n]*\n)*([^\S\n]*)\S/.exec(text.slice(lineEnd))
  if (/^\s*(?:[\d+-]{1,2}\s*)?$/.test(line)) return below !== null
  if (/^\s*(?:[|>!&#[{(]|\\?["'])/.test(line) || /\\["']|\\$/.test(line) || !isBalanced(line)) return true
  return below !== null && (below[1] !== '' || /^\s{2}/.test(line))
}

function wordEnd(text: string, at: number): number {
  const end = endOf(SHELL_WORD, text, at)
  const outer = outerQuoteEnd(text, at)
  const isCutShort = /["'\\]/.test(text[end] ?? '')
  if (outer !== -1) return isCutShort ? outer : Math.min(outer, end)
  return isCutShort ? text.length : end
}

function wordsEnd(text: string, at: number): number {
  let end = wordEnd(text, at)
  if (isMixed(text.slice(at, end))) return end
  const outer = outerQuoteEnd(text, at)
  for (const [whole, word] of text.slice(end, outer === -1 ? lineEndOf(text, at) : outer).matchAll(/[^\S\n]+(\S+)/g)) {
    if (/[,.;:!?)|\]]$/.test(text.slice(at, end)) || !/^\w/.test(word!) || isJoiningWord(word!)) break
    end += whole.length
  }
  return end
}

function isLabel(text: string, start: number, end: number): boolean {
  return PLAIN_LABEL.test(text.slice(start, end)) && endOf(LABEL_AFTER, text, end) !== -1
}

function wordsWhere(isValue: (word: string) => boolean, text: string, from: number, lineEnd: number): Span[] {
  return [...text.slice(from, lineEnd).matchAll(WORD)].filter(([word]) => isValue(word)).map(({ 0: word, index }) => [from + index, from + index + word.length])
}

function valuesIn(text: string, from: number, lineEnd: number): Span[] {
  const quoted = [...text.slice(from, lineEnd).matchAll(QUOTED_LATER)].map(({ 0: said, index }): Span => [from + index, from + index + said.length])
  return [...quoted.filter(([start, end]) => !isLabel(text, start, end)), ...wordsWhere(looksLikeAValue, text, from, lineEnd)]
}

function hideAssigned({ text, from, name, mark }: Found): Hidden {
  const at = skipGap(text, from)
  const lineEnd = lineEndOf(text, from)
  const said = text.slice(at, lineEnd)
  const isPass = /^pass$/i.test(name)
  const isSpaced = SPACED_VALUE.test(name)
  const isInQuery = IN_A_QUERY.test(text.slice(Math.max(0, from - name.length - 100), from))
  const queryEnd = isInQuery ? endOf(QUERY_VALUE, text, at) : -1
  if (queryEnd !== -1) return { spans: [[at, queryEnd]] }
  if (at >= lineEnd) return { spans: (!isSpaced || /s$/i.test(name)) && isProseParagraph(text.slice(at)) ? [] : [[at, text.length]] }
  if ((COUNTED_NAME.test(name) && COUNT.test(said)) || (isPass && TALLY.test(said))) return NOTHING
  const closed = endOf(CLOSED_VALUE, text, at)
  if (closed !== -1) return isLabel(text, at, closed) ? NOTHING : { spans: [[at, closed]] }
  const isProse = mark === ':' && at > from && (!isSpaced || isPass) && isBalanced(said) && readsAsProse(said)
  if (isCodeFile(name) || isProse) return { spans: [], readFrom: at }
  const outer = outerQuoteEnd(text, at)
  if (outer === -1 && isOpen(text, from, lineEnd)) return { spans: [[at, text.length]] }
  const isWhole = AUTHORIZATION.test(name) || (isSpaced && !isInQuery) || (/cookie$/i.test(name) && /^[^\s=;]+=/.test(said))
  if (isWhole) return { spans: [[at, outer === -1 ? at + said.trimEnd().length : outer]] }
  return { spans: [[at, mark === ':' ? wordsEnd(text, at) : wordEnd(text, at)]], readFrom: at }
}

function hideAfterFlag({ text, from, name }: Found): Hidden {
  const at = skipGap(text, from)
  const lineEnd = lineEndOf(text, from)
  if (at >= lineEnd) return isProseParagraph(text.slice(at)) ? NOTHING : { spans: [[at, text.length]] }
  const said = text.slice(at, lineEnd)
  if (isJoiningWord(said.split(/\s/, 1)[0]!) || FLAG_NOUN.test(said) || (COUNTED_NAME.test(name) && COUNT.test(said))) return NOTHING
  const closed = endOf(CLOSED_VALUE, text, at)
  if (closed !== -1) return { spans: [[at, closed]] }
  const isLeftOpen = outerQuoteEnd(text, at) === -1 && isOpen(text, from, lineEnd)
  return { spans: [[at, isLeftOpen ? text.length : wordEnd(text, at)]] }
}

function hideLogin({ text, index, from }: Found): Hidden {
  const at = from + /^[\s=]*/.exec(text.slice(from))![0].length
  const end = wordEnd(text, at)
  const login = text.slice(at, Math.min(end, lineEndOf(text, at)))
  const isWeb = WEB_COMMAND.test(text.slice(Math.max(0, index - 400), index)) && (at > from || /^["']/.test(login))
  return isWeb || /:\S/.test(login) ? { spans: [[at, end]] } : NOTHING
}

function hideSaid({ text, index, from }: Found): Hidden {
  const at = skipGap(text, from)
  if (at > lineEndOf(text, from)) return isProseParagraph(text.slice(at)) ? NOTHING : { spans: [[at, text.length]] }
  const closed = endOf(CLOSED_VALUE, text, at)
  if (closed !== -1) return { spans: isLabel(text, at, closed) ? [] : [[at, closed]], readFrom: closed }
  if (/^\\?["'\u2018\u201c]/.test(text.slice(at, at + 2))) return { spans: [[at, text.length]] }
  const lineStart = text.lastIndexOf('\n', index) + 1
  const isMoved = /\bto:?$/i.test(text.slice(index, from)) && NAME_MOVED.test(text.slice(Math.max(lineStart, index - 80), index))
  const isProse = isMoved || startsPlainly(text.slice(at, lineEndOf(text, at)))
  return { spans: isProse ? [] : [[at, wordsEnd(text, at)]], readFrom: at }
}

function hideQuoted({ text, from }: Found): Hidden {
  const closed = endOf(CLOSED_VALUE, text, from)
  if (closed !== -1 && isLabel(text, from, closed)) return NOTHING
  return { spans: [[from, closed === -1 ? text.length : closed]] }
}

function hideBearer({ text, from }: Found): Hidden {
  return startsPlainly(text.slice(from, lineEndOf(text, from))) ? NOTHING : { spans: [[from, endOf(BEARER_VALUE, text, from)]] }
}

const NAMED_RULES: readonly (readonly [RegExp, (found: Found) => Hidden])[] = [
  [ASSIGNMENT, hideAssigned],
  [FLAG, hideAfterFlag],
  [LOGIN, hideLogin],
  [DATABASE_PASSWORD, ({ text, from }) => ({ spans: [[from, wordEnd(text, from)]] })],
  [BEARER, hideBearer],
  [SAID, hideSaid],
  [SAID_BEFORE_A_QUOTE, hideQuoted],
]

function mentionedSpans(text: string): Span[] {
  const spans: Span[] = []
  let readTo = 0
  for (const { 0: name, index } of text.matchAll(SAID_ANYWHERE)) {
    const from = index + name.length
    const number = /s$/i.test(name) ? -1 : endOf(NUMBER_NEXT, text, from)
    if (number !== -1) spans.push([skipGap(text, from), number])
    if (from <= readTo) continue
    readTo = lineEndOf(text, from)
    spans.push(...wordsWhere(isMixed, text, from, readTo))
  }
  return spans
}

function outside(text: string, [start, end]: Span, named: readonly Span[]): Span[] {
  const inside = named.filter(([from, to]) => start < to && from < end)
  if (inside.length === 0) return [[start, end]]
  const first = Math.min(...inside.map(([from]) => from))
  const last = Math.max(...inside.map(([, to]) => to))
  const pieces: Span[] = [[start, first], [last, end]]
  return pieces.filter(([from, to]) => from < to && text[from] !== '&' && looksLikeAValue(text.slice(from, to)))
}

function secretSpans(text: string): Span[] {
  const named: Span[] = []
  const readFrom = new Map<number, number>()
  for (const [opener, hide] of NAMED_RULES) {
    let openFrom = text.trimEnd().length
    for (const found of text.matchAll(opener)) {
      const from = found.index + found[0].length
      if (from >= openFrom) break
      const hidden = hide({ text, index: found.index, from, name: found[1] ?? '', mark: found[2] ?? '' })
      named.push(...hidden.spans)
      for (const [start, end] of hidden.spans) if (end === text.length) openFrom = Math.min(openFrom, start)
      if (hidden.readFrom === undefined) continue
      const lineEnd = lineEndOf(text, hidden.readFrom)
      readFrom.set(lineEnd, Math.min(hidden.readFrom, readFrom.get(lineEnd) ?? lineEnd))
    }
  }
  const later = [...readFrom].flatMap(([lineEnd, from]) => valuesIn(text, from, lineEnd))
  const guessed = [...later, ...mentionedSpans(text)].flatMap(guess => outside(text, guess, named))
  return [...named, ...guessed].sort(([one], [other]) => one - other)
}

const KNOWN_TOKEN =
  /\b(?:sk-[\w-]{8,}|[sr]k_(?:live|test)_\w+|whsec_\w+|gh[pousr]_\w{16,}|github_pat_\w{16,}|glpat-[\w-]{12,}|xox[a-z]-[\w-]{8,}|xapp-[\w-]{8,}|A(?:KIA|SIA)[A-Z0-9]{12,}|AIza[\w-]{20,}|ya29\.[\w-]+|npm_\w{20,}|eyJ[\w-]{8,}(?:\.[\w-]+){1,2})/g
const CLOUD_KEY = /(?<![\w/+=.-])(?!\/)(?=[A-Za-z/+]*\d)(?=[a-z\d/+]*[A-Z])[A-Za-z0-9/+]{40}(?![\w/+=.-])/g
const LONG_RUN = /[A-Za-z0-9_+=-]{32,}/g
const IDENTIFIER = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i
function looksGenerated(run: string): boolean {
  if (IDENTIFIER.test(run)) return true
  const isLettered = /[A-Za-z]/.test(run) && /\d/.test(run)
  return isLettered && run.split(/[-_]/).some(part => part.length >= LONGEST_PLAIN_RUN && /\d/.test(part))
}

export const boundedHead = (text: string): string => (text.length > SCAN_LIMIT ? text.slice(0, SCAN_LIMIT).replace(/(?<!\S)\S*$/, '') : text)

function lastLines(text: string, limit: number): string {
  if (text.length <= limit) return text
  const tail = text.slice(-limit - 1)
  const firstBreak = tail.indexOf('\n')
  return firstBreak === -1 ? '' : tail.slice(firstBreak + 1)
}

const MOST_CODE_PASSES = 3
const SHORTEST_VALUE_HUNTED = 4

const FIXED_SHAPES: readonly (readonly [RegExp, string])[] = [
  [PRIVATE_KEY, ''],
  [ORPHAN_KEY_END, ''],
  [BARE_BASE64_LINE, ''],
  [PASSWORD_IN_ADDRESS, '@'],
  [LOGIN_IN_ADDRESS, '@'],
]

function withoutCodes(text: string): string {
  let held = text
  for (let pass = 0; pass < MOST_CODE_PASSES; pass += 1) {
    const stripped = held.replace(ANSI, '')
    if (stripped === held) break
    held = stripped
  }
  return held
}

type Masked = { shown: string; covered: readonly string[] }

function masked(text: string): Masked {
  const covered: string[] = []
  const cover = (secret: string): string => {
    covered.push(secret.trim().replace(/^\\?["']|\\?["']$/g, ''))
    return HIDDEN
  }
  const shaped = FIXED_SHAPES.reduce((held, [shape, suffix]) => {
    const hide = (match: string, first: unknown): string => {
      const kept = typeof first === 'string' ? first : ''
      return `${kept}${cover(match.slice(kept.length, match.length - suffix.length))}${suffix}`
    }
    return held.replace(shape, hide)
  }, text)
  let named = ''
  let at = 0
  for (const [start, end] of secretSpans(shaped)) {
    if (end <= at) continue
    if (start > at || at === 0) named += shaped.slice(at, start) + HIDDEN
    cover(shaped.slice(Math.max(at, start), end))
    at = end
  }
  named += shaped.slice(at)
  const shown = named.replace(KNOWN_TOKEN, cover).replace(CLOUD_KEY, cover).replace(LONG_RUN, run => (looksGenerated(run) ? cover(run) : run))
  return { shown, covered }
}

function hiddenIn(text: string): Masked {
  const uncoded = withoutCodes(text.replace(UNSEEN, '').replace(JOINER_BESIDE_PLAIN_TEXT, '').replace(/\r\n/g, '\n').replace(/\r/g, ' '))
  const joined = withoutCodes(uncoded.replace(CONTROL_INSIDE_A_CODE, '')).replace(CONTROL, '')
  const { shown, covered } = masked(joined)
  const spaced = uncoded.replace(CONTROL, ' ')
  if (spaced === joined) return { shown, covered }
  const apart = masked(spaced).covered
  const found = new Set(apart.flatMap(value => [value, ...value.split(/\s+/)]))
  const hunted = [...found].filter(value => value.length >= SHORTEST_VALUE_HUNTED && !value.includes(HIDDEN)).sort((one, other) => other.length - one.length)
  if (hunted.length === 0) return { shown, covered: [...covered, ...apart] }
  const anyHunted = new RegExp(hunted.map(value => value.replace(/[\\^$.*+?()[\]{}|]/g, '\\$&')).join('|'), 'g')
  return { shown: shown.replace(anyHunted, HIDDEN), covered: [...covered, ...apart] }
}

export const redact = (text: string): string => hiddenIn(boundedHead(text)).shown

export function closingRead(answer: string): { said: string; hidesWords: boolean } {
  const { shown, covered } = hiddenIn(lastLines(answer, SCAN_LIMIT * 2))
  return { said: lastLines(shown, SCAN_LIMIT), hidesWords: covered.some(holdsPlainWords) }
}
