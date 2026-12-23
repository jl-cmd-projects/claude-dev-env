const HIDDEN = '[hidden]'
const ANSI = /(?:\u001b\[|\u009b)[0-?]*[ -/]*[@-~]|(?:\u001b\]|\u009d)[^\u0007\u001b\u009c\u009d]*(?:\u0007|\u001b\\|\u009c)/g
const CONTROL_INSIDE_A_CODE = /[\u0000-\u0006\u0008\u000e-\u001a\u001c-\u001f\u007f-\u009a\u009e\u009f]+/g
const CONTROL = /[\u0000-\u0008\u000e-\u001f\u007f-\u009f]+/g
const UNSEEN = /(?![\u200c\u200d])\p{Cf}/gu
const JOINER_BESIDE_PLAIN_TEXT = /(?<![^\u0000-\u009f])[\u200c\u200d]+|(?<![\u200c\u200d])[\u200c\u200d]+(?![^\u0000-\u009f])/g

const SCAN_LIMIT = 8000
const LONGEST_PLAIN_RUN = 20

const PRIVATE_KEY = /-----BEGIN [A-Z ]{0,40}PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]{0,40}PRIVATE KEY-----|$)/g
const ORPHAN_KEY_END = /^[\s\S]*-----END [A-Z ]{0,40}PRIVATE KEY-----/
const BARE_BASE64_LINE = /^[ \t]*(?=[A-Za-z+/]{0,200}\d)(?=[a-z\d+/]{0,200}[A-Z])(?=[A-Z\d+/]{0,200}[a-z])[A-Za-z0-9+/]{40,}={0,2}[ \t]*$/gm
const LOGIN_IN_ADDRESS = /(\b[a-z][a-z0-9+.-]{0,30}:\/\/)[^\s/]{0,300}@/gi
const PASSWORD_IN_ADDRESS = /(\b[a-z][a-z0-9+.-]{0,30}:\/\/)[^\s/:]{0,200}:(?!\d{1,5}[/?#])\S{0,300}@/gi
const AUTHORIZATION = /(authorization\\?["']?\s*[:=]\s*\\?["']?)[^\r\n"'\\]+/gi
const BEARER = /\b(bearer\s+)[A-Za-z0-9._~+/=-]{8,}/gi
const LOGIN_FLAG = /(\s(?:-u|--user)[\s=]+)\S+/g
const ATTACHED_LOGIN_FLAG = /(\s-u)(?=[^\s:-][^\s:]{0,100}:)\S+/g
const SECRET_NAME = '(?:password|passwd|passphrase|(?<!by|com|sur)pass(?![a-z])|pwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key|auth[_-]?key|credential|cookie)'
const QUOTED = `\\\\"[^"\\n]*"|"[^"\\n]*"|'[^'\\n]*'`
const PASSWORD_FLAG = new RegExp(`(\\b(?:mysql|mysqldump|mysqladmin|mariadb|sshpass)\\b[^\\n|;&]{0,200}?\\s-p[ \\t]*)(?:${QUOTED}|[^\\s"']+)`, 'g')
const NAMED = `(?<![\\w.-])[\\w.-]{0,80}?${SECRET_NAME}[\\w.-]{0,80}`
const NAMED_BY_EQUALS = new RegExp(`(${NAMED}[^\\S\\r\\n]{0,200}=[^\\S\\r\\n]{0,200})(?:${QUOTED}|[^\\s"';&]+(?:${QUOTED})?)`, 'gi')
const NAMED_BY_COLON = new RegExp(`(${NAMED}[*\`]{0,3}\\\\?["']?[^\\S\\r\\n]{0,200}:[*\`]{0,3}[^\\S\\r\\n]{0,200})(?:${QUOTED}|[^\\r\\n"',}]+)`, 'gi')
const GAP = '[^\\S\\n]'
const CLOSED_VALUE = `${GAP}*(?:\\\\"[^"\\\\\\n]*\\\\"|"[^"\\\\\\n]*"|'[^'\\\\\\n]*')(?:[\\s,;&|<>(){}\\]\`.]|$)`
const EMPTY_OR_MARKED = `${GAP}*(?:(?:[\\d+-]{1,2}${GAP}*)?\\n|[|>!&#[{(])`
const QUOTED_OR_ESCAPED = `[^\\n]*["'\\\\]`
const GOES_ON_BELOW = `${GAP}{2}[^\\n]*\\n|[^\\n]*\\n(?:${GAP}*\\n)*${GAP}+\\S`
const OPEN_VALUE = `(?!${CLOSED_VALUE})(?=${EMPTY_OR_MARKED}|${QUOTED_OR_ESCAPED}|${GOES_ON_BELOW})`
const NAME_AND_MARK = `${NAMED}[*\`]{0,3}\\\\?["']?${GAP}{0,200}[:=][*\`]{0,3}`
const SECRET_FLAG = `(?<![\\w-])--?[\\w-]{0,80}?${SECRET_NAME}[\\w-]{0,80}(?=\\s)`
const ALL_AFTER_AN_OPEN_VALUE = new RegExp(`((?:${NAME_AND_MARK}|${SECRET_FLAG})${OPEN_VALUE}\\s*)\\S[\\s\\S]*`, 'i')
const ALL_AFTER_OPEN_WORDS =
  /\b((?:password|passphrase|passcode|pin|secret|token|api key)[*`]{0,3}(?:\s+(?:is|was|to):?[^\S\n]*\n\s*|\s+(?:(?:is|was|to):?\s+)?(?=\\?["'\u2018\u201c])))\S[\s\S]*/i
const NAMED_BY_FLAG = new RegExp(`((?<![\\w-])--?[\\w-]{0,80}?${SECRET_NAME}[\\w-]{0,80}\\s+)(?:${QUOTED}|\\S+)`, 'gi')
const NAMED_IN_WORDS = /\b((?:password|passphrase|passcode|pin|secret|token|api key)[*`]{0,3}\s+(?:is|was|to):?\s+)\S+/gi
const NAMED_BEFORE_A_VALUE = /\b((?:password|passphrase|passcode|secret|token|api key)[*`]{0,3}\s+)(?=[^\s?!,;'"]{0,200}[A-Za-z])(?=[^\s?!,;'"]{0,200}\d)[^\s?!,;'"]{6,}/gi
const KNOWN_TOKEN =
  /\b(?:sk-[\w-]{8,}|[sr]k_(?:live|test)_\w+|whsec_\w+|gh[pousr]_\w{16,}|github_pat_\w{16,}|glpat-[\w-]{12,}|xox[a-z]-[\w-]{8,}|xapp-[\w-]{8,}|A(?:KIA|SIA)[A-Z0-9]{12,}|AIza[\w-]{20,}|ya29\.[\w-]+|npm_\w{20,}|eyJ[\w-]{8,}(?:\.[\w-]+){1,2})/g
const CLOUD_KEY = /(?<![\w/+=.-])(?!\/)(?=[A-Za-z/+]*\d)(?=[a-z\d/+]*[A-Z])[A-Za-z0-9/+]{40}(?![\w/+=.-])/g
const LONG_RUN = /[A-Za-z0-9_+=-]{32,}/g
const IDENTIFIER = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i
function looksGenerated(run: string): boolean {
  if (IDENTIFIER.test(run)) return true
  const isMixed = /[A-Za-z]/.test(run) && /\d/.test(run)
  return isMixed && run.split(/[-_]/).some(part => part.length >= LONGEST_PLAIN_RUN && /\d/.test(part))
}

export const boundedHead = (text: string): string => (text.length > SCAN_LIMIT ? text.slice(0, SCAN_LIMIT).replace(/(?<!\S)\S*$/, '') : text)

export const boundedTail = (text: string): string => {
  if (text.length <= SCAN_LIMIT) return text
  const tail = text.slice(-SCAN_LIMIT - 1)
  const firstBreak = tail.indexOf('\n')
  return firstBreak === -1 ? '' : tail.slice(firstBreak + 1)
}

const MOST_CODE_PASSES = 3
const SHORTEST_VALUE_HUNTED = 4

const RULES: readonly (readonly [RegExp, string])[] = [
  [PRIVATE_KEY, ''],
  [ORPHAN_KEY_END, ''],
  [ALL_AFTER_AN_OPEN_VALUE, ''],
  [ALL_AFTER_OPEN_WORDS, ''],
  [BARE_BASE64_LINE, ''],
  [PASSWORD_IN_ADDRESS, '@'],
  [LOGIN_IN_ADDRESS, '@'],
  [AUTHORIZATION, ''],
  [BEARER, ''],
  [LOGIN_FLAG, ''],
  [ATTACHED_LOGIN_FLAG, ''],
  [PASSWORD_FLAG, ''],
  [NAMED_BY_EQUALS, ''],
  [NAMED_BY_COLON, ''],
  [NAMED_BY_FLAG, ''],
  [NAMED_IN_WORDS, ''],
  [NAMED_BEFORE_A_VALUE, ''],
  [KNOWN_TOKEN, ''],
  [CLOUD_KEY, ''],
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

function masked(text: string, found: Set<string>): string {
  const hide = (match: string, first: unknown, suffix: string): string => {
    const kept = typeof first === 'string' ? first : ''
    const value = match.slice(kept.length, match.length - suffix.length).trim().replace(/^\\?["']|\\?["']$/g, '')
    for (const each of [value, ...value.split(/\s+/)]) found.add(each)
    return `${kept}${HIDDEN}${suffix}`
  }
  return RULES.reduce((held, [rule, suffix]) => held.replace(rule, (match: string, first: unknown) => hide(match, first, suffix)), text).replace(LONG_RUN, run =>
    looksGenerated(run) ? hide(run, '', '') : run,
  )
}

export function redact(text: string): string {
  const uncoded = withoutCodes(boundedHead(text).replace(UNSEEN, '').replace(JOINER_BESIDE_PLAIN_TEXT, '').replace(/\r\n/g, '\n').replace(/\r/g, ' '))
  const joined = withoutCodes(uncoded.replace(CONTROL_INSIDE_A_CODE, '')).replace(CONTROL, '')
  const shown = masked(joined, new Set())
  const spaced = uncoded.replace(CONTROL, ' ')
  if (spaced === joined) return shown
  const found = new Set<string>()
  masked(spaced, found)
  const hunted = [...found].filter(value => value.length >= SHORTEST_VALUE_HUNTED && !value.includes(HIDDEN)).sort((one, other) => other.length - one.length)
  if (hunted.length === 0) return shown
  return shown.replace(new RegExp(hunted.map(value => value.replace(/[\\^$.*+?()[\]{}|]/g, '\\$&')).join('|'), 'g'), HIDDEN)
}
