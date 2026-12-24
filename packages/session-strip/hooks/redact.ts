export const HIDDEN = '[hidden]'
const ANSI = /(?:\u001b\[|\u009b)[0-?]*[ -/]*[@-~]|(?:\u001b\]|\u009d)[^\u0007\u001b\u009c\u009d]*(?:\u0007|\u001b\\|\u009c)/g
const CONTROL_INSIDE_A_CODE = /[\u0000-\u0006\u0008\u000e-\u001a\u001c-\u001f\u007f-\u009a\u009e\u009f]+/g
const CONTROL = /[\u0000-\u0008\u000e-\u001f\u007f-\u009f]+/g
const UNSEEN = /(?![\u200c\u200d])\p{Cf}/gu
const JOINER_BESIDE_PLAIN_TEXT = /(?<![^\u0000-\u009f])[\u200c\u200d]+|(?<![\u200c\u200d])[\u200c\u200d]+(?![^\u0000-\u009f])/g

const SCAN_LIMIT = 8000
const LONGEST_PLAIN_RUN = 20

const PRIVATE_KEY = /-----BEGIN [A-Z ]{0,40}PRIVATE KEY(?: BLOCK)?-----[\s\S]*?(?:-----END [A-Z ]{0,40}PRIVATE KEY(?: BLOCK)?-----|$)/g
const ORPHAN_KEY_END = /^[\s\S]*-----END [A-Z ]{0,40}PRIVATE KEY(?: BLOCK)?-----/
const BARE_BASE64_LINE = /^[ \t]*(?=[A-Za-z+/]{0,200}\d)(?=[a-z\d+/]{0,200}[A-Z])(?=[A-Z\d+/]{0,200}[a-z])[A-Za-z0-9+/]{40,}={0,2}[ \t]*$/gm
const LOGIN_IN_ADDRESS = /(\b[a-z][a-z0-9+.-]{0,30}:\/\/)[^\s/]{0,300}@/gi
const PASSWORD_IN_ADDRESS = /(\b[a-z][a-z0-9+.-]{0,30}:\/\/)[^\s/:]{0,200}:(?!\d{1,5}[/?#])\S{0,300}@/gi
const AUTHORIZATION_IN_QUOTES = /((["'])[\w-]{0,40}?authorization[^\S\r\n]*[:=]\s*)(?:\\.|(?!\2(?:[\s,;|&)\]}]|$))[^\r\n\\])+/gi
const AUTHORIZATION =
  /((?:(?<!["'][\w-]{0,40})authorization[^\S\r\n]*|authorization\\?["'\u0060]\]?[^\S\r\n]*)[:=]\s*)(?:(?:\\"[^"\r\n]*?\\"|"(?:\\.|[^"\\\r\n])*"|'(?:\\.|[^'\\\r\n])*')(?=[^\S\r\n]*(?:[,}\]\r\n]|$))|[^\r\n]+)/gi
const BEARER = /\b(bearer\s+)[A-Za-z0-9._~+/=-]{8,}/gi
const anyCase = (words: string): string => words.replace(/[a-z]/g, letter => `[${letter}${letter.toUpperCase()}]`)

const SECRET_WORDS = ['password', 'passwd', 'passphrase', 'passcode', 'pswd', 'pwd', 'secret', 'token', 'credential', 'cookie']
const CAMEL_SHORT_NAME = '(?<=[a-z0-9])(?:Pin|Otp|PIN|OTP)'
const KEY_NAMES = ['(?:api|access|private|auth|secret)[ _-]?key']
const NAMES_NOT_SAID_IN_PROSE = ['pwd', 'credential', 'cookie']
const SHORT_NAME = `(?:(?<![A-Za-z])${anyCase('(?:pin|otp)')}|${CAMEL_SHORT_NAME})[sS]?(?![a-z])`
const PASS_NAME = `(?<!${anyCase('(?:by|com|sur)')})${anyCase('pass')}(?![A-Za-z])`
const BARE_AUTH_TITLE = `(?!(?<=(?<![\\w."'-])${anyCase('auth')})[*\`]{0,3}[^\\S\\n]{0,200}:)`
const AUTH_NAME = `(?:(?<![A-Za-z])(?:${anyCase('auth')})|(?<=[a-z0-9])Auth)(?![A-Za-z])${BARE_AUTH_TITLE}`
const SECRET_NAME = `(?:${anyCase([...SECRET_WORDS, ...KEY_NAMES].join('|'))}|${PASS_NAME}|${AUTH_NAME}|${SHORT_NAME})`
const SERVICE_KEY = '(?:account|anthropic|encryption|license|master|openai|service|shared|signing|stripe)[ _-]?key'
const SETTING_KEY = '(?<=[A-Z0-9])(?<!PUBLIC|PRIMARY|FOREIGN|CACHE|SORT|PARTITION|GROUP|ROUTING)_KEY(?![A-Za-z])'
const NAME_BEFORE_A_SIGN = `(?:(?:(?<![A-Za-z])|(?<=[a-z0-9])(?=[A-Z]))${anyCase('(?:jwt|bearer|pw|passkey|creds?|totp|(?:mfa|2fa|tfa)[ _-]?code)')}[sS]?(?![a-z])|${anyCase(SERVICE_KEY)}|${SETTING_KEY})`
const SAID_WORDS = [...SECRET_WORDS.filter(word => !NAMES_NOT_SAID_IN_PROSE.includes(word)), 'api key']
const SAID_NAME = `(?:\\b${anyCase(`(?:${SAID_WORDS.join('|')})`)}|${SHORT_NAME})`

const STILL = `(?:${anyCase('(?:now|still|currently)')}|${anyCase('(?:set|changed|reset)')}\\s+${anyCase('to')})`
const SAYS = `(?:${anyCase('is|was|to')}):?(?:\\s+${STILL}:?){0,3}`
const PROSE = anyCase('(?:a|an|the|and|or|but|so|for|from|of|on|in|at|by|to|as|if|with|when|while|until|before|after|because|then|than|that|this|it|we|you|they|is|was|are|be|not)')

const GAP = '[^\\S\\n]'
const SAME_LINE = '[^\\S\\r\\n]{0,200}'
const QUOTED = `\\\\"[^"\\n]*"|"(?:\\\\.|[^"\\\\\\n])*"|'[^'\\n]*'`
const TICK_THAT_ENDS_A_NAME = `(?<=\`[\\w.-]{1,160}\\*{0,3}${GAP}{0,3}[:=]{1,3}>?\\*{0,3}${GAP}{0,3})\``
const IN_TICKS = `(?!${TICK_THAT_ENDS_A_NAME})(?<tick>\`{3}|\`{2}(?=[^\\s\`])|\`(?!\`))[\\s\\S]*?(?:\\k<tick>|$)`
const IN_TICKS_OR_CURLY_QUOTES = `(?:${IN_TICKS}|[\\u201c-\\u201e][^\\u201c\\u201d]*(?:[\\u201c\\u201d]|$)|\\u2018(?:[^\\u2019]|\\u2019(?=\\w))*(?:\\u2019|$))`
const SHELL_VALUE = `(?:${IN_TICKS_OR_CURLY_QUOTES}\\S*|(?:${QUOTED}|\\\\[\\s\\S]?|[^\\s"'\\\\])+(?:["'][\\s\\S]*)?|["'][\\s\\S]*)`
const NOT_A_LOGIN = `(?!https?://|(?:flag|option|switch|argument)s?:(?:\\s|$))`
const NAME_THEN_COLON = `(?=(?:\\\\(?:[^:]|(?=:))|"(?:\\\\.|[^"\\\\:])*(?:"|(?=:))|'[^':]*(?:'|(?=:))|[^\\s:"'\\\\])*:)`
const LOGIN_FLAG = new RegExp(`((?<![\\w-])(?:-[A-Za-z]{0,8}[uU]|--(?:proxy-)?user)(?:[\\s=]|\\\\\\n)+)${NOT_A_LOGIN}${NAME_THEN_COLON}${SHELL_VALUE}`, 'g')
const ATTACHED_LOGIN_FLAG = new RegExp(`((?<![\\w-])-[sSfLkivgGNIOjJ0-9#]{0,8}[uU])(?=["'][^"'\\n]{0,100}["']?:|:(?=\\S)|(?:\\\\.|[^\\s:"'\\\\-])(?:\\\\.|[^\\s:\\\\]){0,100}:)${SHELL_VALUE}`, 'g')
const SAME_COMMAND = `(?:\\\\\\n|[^\\n|;&]){0,200}?`
const DATABASE_TOOL = '(?:mysql(?:dump|admin|check|import|pump|show|slap|binlog|sh)?|mariadb|mongo(?:sh|dump|restore|export|import)?)'
const LOGIN_TOOL = '(?:docker|podman|nerdctl|buildah|skopeo|helm|az|oc)'
const PASSWORD_FLAG = new RegExp(
  `((?:\\b${DATABASE_TOOL}\\b${SAME_COMMAND}\\s-p|\\bsshpass\\b${SAME_COMMAND}\\s-[A-Za-z]{0,3}p|\\b${LOGIN_TOOL}\\b${SAME_COMMAND}\\slogin\\b${SAME_COMMAND}\\s-p|\\bredis-cli\\b${SAME_COMMAND}\\s-a)(?:[ \\t=]|\\\\\\n)*)(?!(?<=\\s)${PROSE}(?!\\S))${SHELL_VALUE}`,
  'g',
)
const NAMED = `(?<![\\w.-])[\\w.-]{0,80}?(?:${SECRET_NAME}|${NAME_BEFORE_A_SIGN})[\\w.-]{0,80}`
const NOTE = `${GAP}{1,3}(?!\\[hidden\\])[([{<][^()[\\]{}<>\\r\\n]{0,60}[)\\]}>]`
const NOTE_BEFORE_EQUALS = `\\([^()\\r\\n]{0,60}\\)(?=${SAME_LINE}=(?![=>]))`
const CLOSING_BRACKET = `(?:(?:\\\\?["'\`]|(?<=[\\w)\\]]\\[[\\w.-]{1,160}))\\]|%5[Dd])`
const BRACKETS = `${CLOSING_BRACKET}?(?:(?!\\[hidden\\])\\[[^\\[\\]\\r\\n]{0,60}\\]){0,3}(?:${NOTE}|${NOTE_BEFORE_EQUALS})?`
const ASSIGNED_BY = '(?:\\|\\||\\?\\?|[?+])?'
const EQUALS = `${BRACKETS}[*\`]{0,3}\\\\?["']?${SAME_LINE}${ASSIGNED_BY}={1,3}>?${SAME_LINE}`
const IN_A_QUERY = `(?:://|(?<!\\S)/)\\S{0,300}[?&]`
const OWNER_IN_A_QUERY = '(?:[\\w.-]{1,80}(?:\\[|%5[Bb]))?'
const NAMED_IN_A_QUERY = new RegExp(`((?<=${IN_A_QUERY})${OWNER_IN_A_QUERY}${NAMED}${EQUALS})(?:${QUOTED}|[^\\s&"'])+`, 'g')
const NAMED_BY_EQUALS = new RegExp(`((?<!${IN_A_QUERY}${OWNER_IN_A_QUERY})${NAMED}${EQUALS})(?:${IN_TICKS_OR_CURLY_QUOTES}(?:${QUOTED}|\\S)*|(?:${QUOTED}|\\S)+)`, 'g')
const COLON = `[^\\S\\r\\n]{0,200}:(?:\\*|${TICK_THAT_ENDS_A_NAME}){0,3}${SAME_LINE}`
const NEXT_KEY = `[,}](?=\\s+["']?[\\w.-]+["']?\\s*:)`
const TO_THE_NEXT_KEY = `(?:(?!${NEXT_KEY})[^\\r\\n])`
const WEAK_NAME = `(?:${anyCase(`(?:pass|(?:pin|otp|token|secret|cookie|credential|cred|bearer|jwt|passkey|totp|${KEY_NAMES.join('|')}|${SERVICE_KEY})s?)`)}|[A-Z\\d_]{1,80}_KEY)`
const AFTER_A_WEAK_NAME = `(?<=(?<![\\w.])${WEAK_NAME}(?:[.-][a-z]{1,8}){0,3}(?:${NOTE})?[*\`]{0,3}${GAP}{0,200}:[*\`]{0,3}${GAP}{0,200})`
const LETTERS = '(?![a-z]*[A-Z]+[a-z]+[A-Z]+[a-z]+[A-Z])[A-Za-z\\u00c0-\\u1fff\\u2c00-\\ud7ff]{1,20}'
const PLAIN_WORD = `\\(?${LETTERS}(?:['\\u2019-]${LETTERS}){0,4}[.,;!?)]{0,3}`
const CUT_SHORT = "(?:['\\u2019(&\\u2013\\u2014-]?\\u2026)?"
const PLAIN_PHRASE = `${AFTER_A_WEAK_NAME}(?=[*\`]{0,3}${GAP}{0,200}${PLAIN_WORD}(?:${GAP}{1,3}(?:[&\\u2013\\u2014-]${GAP}{1,3})?${PLAIN_WORD})+${GAP}{0,200}${CUT_SHORT}${GAP}{0,200}(?:\\n|$))`
const QUOTED_NAME_BY_COLON = new RegExp(`(${NAMED}[*\`]{0,3}\\\\?["']${COLON})(?:${IN_TICKS_OR_CURLY_QUOTES}|${QUOTED}|[^\\r\\n"',}]|[,}](?=\\w))+`, 'g')
const NAMED_BY_COLON = new RegExp(`(${NAMED}${BRACKETS}[*\`]{0,3}${COLON})(?!${PLAIN_PHRASE})(?:${IN_TICKS_OR_CURLY_QUOTES}${TO_THE_NEXT_KEY}*|(?:${QUOTED})(?=${SAME_LINE}(?:[,}\\]]|\\r?\\n|$))|${TO_THE_NEXT_KEY}+)`, 'g')
const SECRET_FLAG = `(?<![\\w-])--?[\\w-]{0,80}?${SECRET_NAME}[\\w-]{0,80}`
const NAMED_BY_FLAG = new RegExp(`(${SECRET_FLAG}\\s+)${SHELL_VALUE}`, 'g')

const CLOSED_VALUE = `${GAP}*(?:\\\\"[^"\\\\\\n]*\\\\"|"[^"\\\\\\n]*"|'[^'\\\\\\n]*'|\\[hidden\\])(?:[\\s,;&|<>(){}\\]\`.]|$)`
const EMPTY_OR_MARKED = `${GAP}*(?:(?:[\\d+-]{1,2}${GAP}*)?\\n|[|>!&#[{(])`
const QUOTED_OR_ESCAPED = `(?!${PLAIN_PHRASE})[^\\n]*["'\\\\]`
const GOES_ON_BELOW = `${GAP}{2}[^\\n]*\\n|[^\\n]*\\n(?:${GAP}*\\n)*${GAP}+\\S`
const OPEN_VALUE = `(?!${CLOSED_VALUE})(?=${EMPTY_OR_MARKED}|${QUOTED_OR_ESCAPED}|${GOES_ON_BELOW})`
const MARK = `${BRACKETS}[*\`]{0,3}\\\\?["']?${GAP}{0,200}${ASSIGNED_BY}[:=]{1,3}(?:>|(?!>))[*\`]{0,3}`
const OPEN_AUTHORIZATION = `${anyCase('authorization')}${MARK}(?!${CLOSED_VALUE})(?=${EMPTY_OR_MARKED})`
const ALL_AFTER_AN_OPEN_VALUE = new RegExp(`((?:(?:${NAMED}${MARK}|${SECRET_FLAG}(?=\\s))${OPEN_VALUE}|${OPEN_AUTHORIZATION})\\s*)\\S[\\s\\S]*`)
const ALL_AFTER_OPEN_WORDS = new RegExp(
  `(${SAID_NAME}[*\`]{0,3}(?:\\s+${SAYS}[^\\S\\n]*\\n\\s*|\\s+(?:${SAYS}\\s+)?(?=\\\\?["'\\u2018\\u201c])))\\S[\\s\\S]*`,
)
const PASSPHRASE_IN_WORDS = new RegExp(`(\\b${anyCase('passphrase')}[*\`]{0,3}\\s+${SAYS}\\s+)(?!${STILL}\\b|\\[hidden\\]|\`)\\S+(?:(?<![.,;!?])${GAP}+(?!${PROSE}\\b|\\[hidden\\])\\S+){1,23}`, 'g')
const NAMED_IN_WORDS = new RegExp(`(${SAID_NAME}[*\`]{0,3}\\s+${SAYS}\\s+)(?:${IN_TICKS_OR_CURLY_QUOTES}\\S*|\\S+)`, 'g')
const NAMED_BEFORE_A_VALUE = new RegExp(`(${SAID_NAME}[*\`]{0,3}\\s+)(?=[^\\s?!,;'"]{0,200}[A-Za-z])(?=[^\\s?!,;'"]{0,200}\\d)[^\\s?!,;'"]{6,}`, 'g')
const KNOWN_TOKEN =
  /\b(?:sk-[\w-]{8,}|[sr]k_(?:live|test)_\w+|whsec_\w+|gh[pousr]_\w{16,}|github_pat_\w{16,}|gl(?:pat|oas|dt|rtr?|cbt|ptt|ft|imt|agent|wt|soat|ffct)-[\w-]{12,}|hf_[A-Za-z0-9]{16,}|xox[a-z]-[\w-]{8,}|xapp-[\w-]{8,}|A(?:KIA|SIA)[A-Z0-9]{12,}|AIza[\w-]{20,}|ya29\.[\w-]+|npm_\w{20,}|eyJ[\w-]{8,}(?:\.[\w-]+){1,2})/g
const CLOUD_KEY = /(?<![\w/+=.-])(?!\/)(?=[A-Za-z/+]*\d)(?=[a-z\d/+]*[A-Z])[A-Za-z0-9/+]{40}(?![\w/+=.-])/g
const LONG_RUN = /[A-Za-z0-9_+=-]{32,}/g
const IDENTIFIER = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i
function looksGenerated(run: string): boolean {
  if (IDENTIFIER.test(run)) return true
  const isMixed = /[A-Za-z]/.test(run) && /\d/.test(run)
  return isMixed && run.split(/[-_]/).some(part => part.length >= LONGEST_PLAIN_RUN && /\d/.test(part))
}

export const boundedHead = (text: string): string => (text.length > SCAN_LIMIT ? text.slice(0, SCAN_LIMIT).replace(/(?<!\S)\S*$/, '').trimEnd() || HIDDEN : text)

function lastLines(text: string, limit: number): string {
  if (text.length <= limit) return text
  const tail = text.slice(-limit - 1)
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
  [AUTHORIZATION_IN_QUOTES, ''],
  [AUTHORIZATION, ''],
  [BEARER, ''],
  [LOGIN_FLAG, ''],
  [ATTACHED_LOGIN_FLAG, ''],
  [PASSWORD_FLAG, ''],
  [NAMED_IN_A_QUERY, ''],
  [NAMED_BY_EQUALS, ''],
  [QUOTED_NAME_BY_COLON, ''],
  [NAMED_BY_COLON, ''],
  [NAMED_BY_FLAG, ''],
  [PASSPHRASE_IN_WORDS, ''],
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
    const covered = match.slice(kept.length, match.length - suffix.length).trim().replace(/^\\?["']|\\?["']$/g, '')
    for (const each of [covered, ...covered.split(/\s+/)]) found.add(each)
    return `${kept}${HIDDEN}${suffix}`
  }
  return RULES.reduce((held, [rule, suffix]) => held.replace(rule, (match: string, first: unknown) => hide(match, first, suffix)), text).replace(LONG_RUN, run =>
    looksGenerated(run) ? hide(run, '', '') : run,
  )
}

function hidden(text: string): string {
  const uncoded = withoutCodes(text.replace(UNSEEN, '').replace(JOINER_BESIDE_PLAIN_TEXT, '').replace(/\r\n/g, '\n').replace(/\r/g, ' '))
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

export const redact = (text: string): string => hidden(boundedHead(text))

export function closingPart(answer: string): string {
  const read = answer.slice(-2 * SCAN_LIMIT)
  const shown = hidden(read)
  return lastLines(shown, read === answer ? SCAN_LIMIT : Math.min(SCAN_LIMIT, Math.floor(shown.length / 2)))
}
