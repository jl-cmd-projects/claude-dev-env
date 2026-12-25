export const HIDDEN = '[hidden]'
const ANSI = /(?:\u001b\[|\u009b)[0-?]*[ -/]*[@-~]|(?:\u001b\]|\u009d)[^\u0007\u001b\u009c\u009d]*(?:\u0007|\u001b\\|\u009c)/g
const CONTROL_INSIDE_A_CODE = /[\u0000-\u0006\u0008\u000e-\u001a\u001c-\u001f\u007f-\u009a\u009e\u009f]+/g
const CONTROL = /[\u0000-\u0008\u000e-\u001f\u007f-\u009f]+/g
const UNSEEN = /(?![\u200c\u200d])\p{Cf}/gu
const JOINER_BESIDE_PLAIN_TEXT = /(?<![^\u0000-\u009f])[\u200c\u200d]+|(?<![\u200c\u200d])[\u200c\u200d]+(?![^\u0000-\u009f])/g

const SCAN_LIMIT = 8000
export const LONGEST_READ = 10 * SCAN_LIMIT
const LONGEST_PLAIN_RUN = 20
const LONGEST_CUT_SECRET = 1000
const LONGEST_CLOSING_TAG = 100

const PRIVATE_KEY = /-----BEGIN [A-Z ]{0,40}PRIVATE KEY(?: BLOCK)?-----[\s\S]*?(?:-----END [A-Z ]{0,40}PRIVATE KEY(?: BLOCK)?-----|$)/g
const ORPHAN_KEY_END = /^[\s\S]*-----END [A-Z ]{0,40}PRIVATE KEY(?: BLOCK)?-----/
const BARE_BASE64_LINE = /^[ \t]*(?=[A-Za-z+/]{0,200}\d)(?=[a-z\d+/]{0,200}[A-Z])(?=[A-Z\d+/]{0,200}[a-z])[A-Za-z0-9+/]{40,}={0,2}[ \t]*$/gm
const LOGIN_IN_ADDRESS = /(\b[a-z][a-z0-9+.-]{0,30}:\/\/)[^\s/]{0,300}(?=@)/gi
const PASSWORD_IN_ADDRESS = /(\b[a-z][a-z0-9+.-]{0,30}:\/\/)[^\s/:]{0,200}:(?!\d{1,5}[/?#])\S{0,300}(?=@)/gi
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
const SERVICES = 'account|anthropic|encryption|license|master|openai|service|shared|signing|stripe'
const SERVICE_KEY = `(?:${SERVICES})[ _-]?key`
const SETTING_KEY = '(?<=[A-Z0-9])(?<!PUBLIC|PRIMARY|FOREIGN|CACHE|SORT|PARTITION|GROUP|ROUTING)_KEY(?![A-Za-z])'
const NAME_BEFORE_A_SIGN = `(?:(?:(?<![A-Za-z])|(?<=[a-z0-9])(?=[A-Z]))${anyCase('(?:jwt|bearer|pw|passkey|creds?|totp|(?:mfa|2fa|tfa)[ _-]?code)')}[sS]?(?![a-z])|${anyCase(SERVICE_KEY)}|${SETTING_KEY})`
const SAID_WORDS = [...SECRET_WORDS.filter(word => !NAMES_NOT_SAID_IN_PROSE.includes(word)), 'api key']
const SAID_NAME = `(?:\\b${anyCase(`(?:${SAID_WORDS.join('|')})`)}|${SHORT_NAME})`

const STILL = `(?:${anyCase('(?:now|still|currently)')}|${anyCase('(?:set|changed|reset)')}\\s+${anyCase('to')})`
const SAYS = `(?!${anyCase('to')}\\s+${anyCase('use')}\\s*[:=])(?:${anyCase('is|was|to')}):?(?:\\s+${STILL}:?){0,3}`
const PROSE = anyCase('(?:a|an|the|and|or|but|so|for|from|of|on|in|at|by|to|as|if|with|when|while|until|before|after|because|then|than|that|this|it|we|you|they|is|was|are|be|not)')

const GAP = '[^\\S\\n]'
const SAME_LINE = '[^\\S\\r\\n]{0,200}'
const QUOTED = `\\\\"[^"\\n]*"|"(?:\\\\.|[^"\\\\\\n])*"|'[^'\\n]*'`
const TICK_THAT_ENDS_A_NAME = `(?<=\`[\\w.-]{1,160}\\*{0,3}${GAP}{0,3}[:=]{1,3}>?\\*{0,3}${GAP}{0,3})\``
const IN_TICKS = `(?!${TICK_THAT_ENDS_A_NAME})(?:\`{3}[\\s\\S]*?(?:\`{3}|$)|\`{2}(?=[^\\s\`])[\\s\\S]*?(?:\`{2}|$)|\`(?!\`)[\\s\\S]*?(?:\`|$))`
const IN_TICKS_OR_CURLY_QUOTES = `(?:${IN_TICKS}|[\\u201c-\\u201e][^\\u201c\\u201d]*(?:[\\u201c\\u201d]|$)|\\u2018(?:[^\\u2019]|\\u2019(?=\\w))*(?:\\u2019|$))`
const WORD_FROM_A_SPAN = `${IN_TICKS_OR_CURLY_QUOTES}(?:${IN_TICKS_OR_CURLY_QUOTES}|${QUOTED}|\\\\[\\s\\S]?|[^\\s"'\\\\])*(?:["'][\\s\\S]*)?`
const SHELL_VALUE = `(?:${WORD_FROM_A_SPAN}|(?:${QUOTED}|\\\\[\\s\\S]?|[^\\s"'\\\\])+(?:["'][\\s\\S]*)?|["'][\\s\\S]*)`
const NOT_A_LOGIN = `(?!https?://|(?:flag|option|switch|argument)s?:(?:\\s|$))`
const SPAN_THEN_COLON = `(?![^:\\n]{0,300}?(?:${SECRET_NAME}|${NAME_BEFORE_A_SIGN}))(?:\`[^\`\\n]{1,200}\`|[\\u201c-\\u201e][^\\u201c\\u201d\\n]{1,200}[\\u201c\\u201d]|\\u2018[^\\u2019\\n]{1,200}\\u2019)[^\\s:]{0,100}:(?=\\S)`
const NAME_THEN_COLON = `(?=${SPAN_THEN_COLON}|(?:\\\\(?:[^:]|(?=:))|"(?:\\\\.|[^"\\\\:])*(?:"|(?=:))|'[^':]*(?:'|(?=:))|[^\\s:"'\\\\])*:)`
const LOGIN_FLAG = new RegExp(`((?<![\\w-])(?:-[A-Za-z]{0,8}[uU]|--(?:proxy-)?user)(?:[\\s=]|\\\\\\n)+)${NOT_A_LOGIN}${NAME_THEN_COLON}${SHELL_VALUE}`, 'g')
const ATTACHED_LOGIN_FLAG = new RegExp(`((?<![\\w-])-[sSfLkivgGNIOjJ0-9#]{0,8}[uU])(?=${SPAN_THEN_COLON}|["'][^"'\\n]{0,100}["']?:|:(?=\\S)|(?:\\\\.|[^\\s:"'\\\\-])(?:\\\\.|[^\\s:\\\\]){0,100}:)${SHELL_VALUE}`, 'g')
const SAME_COMMAND = `(?:\\\\\\n|[^\\n|;&]){0,200}?`
const DATABASE_TOOL = '(?:mysql(?:dump|admin|check|import|pump|show|slap|binlog|sh)?|mariadb|mongo(?:sh|dump|restore|export|import)?)'
const LOGIN_TOOL = '(?:docker|podman|nerdctl|buildah|skopeo|helm|az|oc)'
const PASSWORD_FLAG = new RegExp(
  `((?:\\b${DATABASE_TOOL}\\b${SAME_COMMAND}\\s-p|\\bsshpass\\b${SAME_COMMAND}\\s-[A-Za-z]{0,3}p|\\b${LOGIN_TOOL}\\b${SAME_COMMAND}\\slogin\\b${SAME_COMMAND}\\s-p|\\bredis-cli\\b${SAME_COMMAND}\\s-a)(?:[ \\t=]|\\\\\\n)*)(?!(?<=\\s)${PROSE}(?!\\S))${SHELL_VALUE}`,
  'g',
)
const NAMED = `(?<![\\w.-])[\\w.-]{0,80}?(?:${SECRET_NAME}|${NAME_BEFORE_A_SIGN})[\\w.-]{0,80}`
const ANY_NAME = new RegExp(`${SECRET_NAME}|${NAME_BEFORE_A_SIGN}|${anyCase('authorization')}`)
const WORD_ABOUT_IT = '(?:\\[hidden\\]|(?:https?://)?[^\\s:=,;()[\\]{}<>|?!]{1,60})'
const FIRST_ABOUT_IT = `(?<!s${GAP}{1,3}${anyCase('pass')})[*\`"']{0,3}(?:${GAP}{1,3}${anyCase('(?:for|of|to|on|in|at|from)')}${GAP}{1,3}|(?:${GAP}{0,3}#|${GAP}{1,3})(?=\\d{1,3}(?:[*\`"']{0,3}(?:[\\s:=([]|$))))`
const ABOUT_IT = `${FIRST_ABOUT_IT}${WORD_ABOUT_IT}(?:${GAP}{1,3}${WORD_ABOUT_IT}){0,4}`
const NAMED_ABOUT = `${NAMED}(?:${ABOUT_IT})?`
const NOTE = `${GAP}{1,3}(?!\\[hidden\\])[([{<][^()[\\]{}<>\\r\\n]{0,60}[)\\]}>]`
const NOTE_BEFORE_EQUALS = `\\([^()\\r\\n]{0,60}\\)(?=${SAME_LINE}=(?![=>]))`
const CLOSING_BRACKET = `(?:(?:\\\\?["'\`]|(?<=[\\w)\\]]\\[:?[\\w.-]{1,160}))\\]|%5[Dd])`
const BRACKETS = `${CLOSING_BRACKET}?(?:(?!\\[hidden\\])\\[[^\\[\\]\\r\\n]{0,60}\\]){0,3}(?:${NOTE}|${NOTE_BEFORE_EQUALS})?`
const ASSIGNED_BY = '(?:\\|\\||\\?\\?|[?+])?'
const EQUALS = `${BRACKETS}[*\`]{0,3}\\\\?["']?${SAME_LINE}${ASSIGNED_BY}={1,3}>?${SAME_LINE}`
const IN_A_QUERY = `(?:://|(?<!\\S)/)\\S{0,300}[?&]`
const OWNER_IN_A_QUERY = '(?:[\\w.-]{1,80}(?:\\[|%5[Bb]))?'
const NAMED_IN_A_QUERY = new RegExp(`((?<=${IN_A_QUERY})${OWNER_IN_A_QUERY}${NAMED}${EQUALS})(?:${QUOTED}|[^\\s&"'])+`, 'g')
const NAMED_BY_EQUALS = new RegExp(`((?<!${IN_A_QUERY}${OWNER_IN_A_QUERY})${NAMED}${EQUALS})(?:${WORD_FROM_A_SPAN}|(?:${QUOTED}|\\S)+)`, 'g')
const NAMED_ABOUT_BY_EQUALS = new RegExp(`(${NAMED}${ABOUT_IT}${EQUALS})(?:${WORD_FROM_A_SPAN}|(?:${QUOTED}|\\S)+)`, 'g')
const COLON = `[^\\S\\r\\n]{0,200}:(?:\\*|${TICK_THAT_ENDS_A_NAME}){0,3}${SAME_LINE}`
const NEXT_KEY = `[,}](?=\\s+["']?[\\w.-]+["']?\\s*:)`
const TO_THE_NEXT_KEY = `(?:(?!${NEXT_KEY})[^\\r\\n])`
const WEAK_NAME = anyCase(`(?:pass|(?:pin|otp|token|secret|cookie|bearer|jwt|totp|api[ -]?key)s?|(?:${SERVICES})[ -]?keys)`)
const KEY_LIKE_NAME = `(?:${anyCase(`(?:credential|cred|passkey|${KEY_NAMES.join('|')}|${SERVICE_KEY})s?`)}|[A-Z\\d_]{1,80}_KEY)`
const NO_NAME = `(?!\\S{0,60}?(?:${SECRET_NAME}|${NAME_BEFORE_A_SIGN}))`
const WEAKLY_ABOUT_IT = `${FIRST_ABOUT_IT}${NO_NAME}${WORD_ABOUT_IT}(?:${GAP}{1,3}${NO_NAME}${WORD_ABOUT_IT}){0,4}`
const NAME_ENDS = '(?:[.-][a-z]{1,8}){0,3}'
const AFTER_THE_COLON = `[*\`]{0,3}${GAP}{0,200}:[*\`]{0,3}${GAP}{0,200}`
const AFTER_A_WEAK_NAME = `(?<=(?<![\\w.]|${anyCase('client')}[ -]{1,3})(?:${WEAK_NAME}${NAME_ENDS}(?:${WEAKLY_ABOUT_IT})?(?:${NOTE})?|${anyCase('auth')}${WEAKLY_ABOUT_IT})${AFTER_THE_COLON})`
const AFTER_A_WEAK_OR_KEY_LIKE_NAME = `(?<=(?<![\\w.])(?:${WEAK_NAME}|${KEY_LIKE_NAME})${NAME_ENDS}(?:${NOTE})?${AFTER_THE_COLON})`
const LETTER = '[A-Za-z\\u00c0-\\u1fff\\u2c00-\\ud7ff]'
const LETTERS = `(?![a-z]*[A-Z]+[a-z]+[A-Z]+[a-z]+[A-Z])${LETTER}{1,20}`
const PLAIN_WORD = `\\(?${LETTERS}(?:['\\u2019-]${LETTERS}){0,4}[.,;!?)]{0,3}`
const CUT_SHORT = "(?:['\\u2019(&\\u2013\\u2014-]?\\u2026)?"
const JOINING_WORD = `(?:${PROSE}|${anyCase('(?:all|its|our|out|new|into|your|them|they|each|also|only|have|been)')})(?!${LETTER})`
const equalGroups = (length: number, more: number): string => `(?:(?!${JOINING_WORD})${LETTER}{${length}}(?:${GAP}|-){1,3}){${more}}(?!${JOINING_WORD})${LETTER}{${length}}(?!${LETTER})`
const GROUP_LENGTHS = [4, 5, 6, 7, 8]
const FOUR_EQUAL_GROUPS = `[^\\n]{0,400}?(?<!${LETTER})(?:${[3, ...GROUP_LENGTHS].map(length => equalGroups(length, 3)).join('|')})`
const ONLY_EQUAL_GROUPS = `[*\`]{0,3}${GAP}{0,200}(?:${GROUP_LENGTHS.map(length => equalGroups(length, 2)).join('|')})[.,;!?)]{0,3}${GAP}{0,200}(?:\\n|$)`
const PLAIN_WORDS = `(?=[*\`]{0,3}${GAP}{0,200}${PLAIN_WORD}(?:${GAP}{1,3}(?:[&\\u2013\\u2014-]${GAP}{1,3})?${PLAIN_WORD})+${GAP}{0,200}${CUT_SHORT}${GAP}{0,200}(?:\\n|$))`
const PLAIN_PHRASE = `${AFTER_A_WEAK_NAME}${PLAIN_WORDS}(?!${FOUR_EQUAL_GROUPS}|${ONLY_EQUAL_GROUPS})`
const QUOTED_NAME_BY_COLON = new RegExp(`(${NAMED}[*\`]{0,3}\\\\?["']${COLON})(?:${IN_TICKS_OR_CURLY_QUOTES}|${QUOTED}|[^\\r\\n"',}]|[,}](?=\\w))+`, 'g')
const namedByColon = (name: string, kept: string): RegExp => new RegExp(`(${name}${BRACKETS}[*\`]{0,3}${COLON})(?!${kept})(?:${IN_TICKS_OR_CURLY_QUOTES}${TO_THE_NEXT_KEY}*|(?:${QUOTED})(?=${SAME_LINE}(?:[,}\\]]|\\r?\\n|$))|${TO_THE_NEXT_KEY}+)`, 'g')
const NAMED_BY_COLON = namedByColon(NAMED, `${AFTER_A_WEAK_OR_KEY_LIKE_NAME}${PLAIN_WORDS}`)
const NAMED_ABOUT_BY_COLON = namedByColon(NAMED_ABOUT, PLAIN_PHRASE)
const SECRET_FLAG = `(?<![\\w-])--?[\\w-]{0,80}?${SECRET_NAME}[\\w-]{0,80}`
const NAMED_BY_FLAG = new RegExp(`(${SECRET_FLAG}\\s+)${SHELL_VALUE}`, 'g')

const CLOSED_VALUE = `${GAP}*(?:\\\\"[^"\\\\\\n]*\\\\"|"[^"\\\\\\n]*"|'[^'\\\\\\n]*'|\\[hidden\\])(?:[\\s,;&|<>(){}\\]\`.]|$)`
const FENCE_ON_THE_LINE = '(?<=`)``|(?<=``)`|[^\\n]*?```'
const TILDES_OR_TAG_ON_THE_LINE = '(?=[^\\n~<]*[~<])(?:(?<=~)~~|(?<=~~)~|[^\\n]*?~~~|[^\\n]*?<[A-Za-z])'
const BLOCK_ON_THE_LINE = `(?=[^\\n\`~<]*[\`~<])(?:${FENCE_ON_THE_LINE}|${TILDES_OR_TAG_ON_THE_LINE})`
const OPEN_TICKS = `(?!${TICK_THAT_ENDS_A_NAME}|(?:\`[^\`\\n]+\`|\`\`[^\`\\n]+\`\`)(?!\`))\``
const EMPTY_OR_MARKED = `${GAP}*(?:(?:[\\d+-]{1,2}${GAP}*)?\\n|[|<>!&#[{(])`
const QUOTED_OR_ESCAPED = `(?!${PLAIN_PHRASE})[^\\n]*["'\\\\]`
const GOES_ON_BELOW = `${GAP}{2}[^\\n]*\\n|[^\\n]*\\n(?:${GAP}*\\n)*${GAP}+\\S`
const OPEN_VALUE = `(?!${CLOSED_VALUE})(?=${EMPTY_OR_MARKED}|${QUOTED_OR_ESCAPED}|${GOES_ON_BELOW}|${BLOCK_ON_THE_LINE})`
const MARK = `${BRACKETS}[*\`]{0,3}\\\\?["']?${GAP}{0,200}${ASSIGNED_BY}[:=]{1,3}(?:>|(?!>))[*\`]{0,3}`
const OPEN_AUTHORIZATION = `${anyCase('authorization')}${MARK}(?!${CLOSED_VALUE})(?=${EMPTY_OR_MARKED}|${BLOCK_ON_THE_LINE}|${GAP}*${OPEN_TICKS})`
const WRAP = `(?<![.!?]${GAP}{0,3})\\n(?!${GAP}*\\n)`
const ALL_AFTER_AN_OPEN_VALUE = new RegExp(`((?:(?:${NAMED_ABOUT}${MARK}|${SECRET_FLAG}(?=\\s))${OPEN_VALUE}|${OPEN_AUTHORIZATION})\\s*)\\S[\\s\\S]*`)
const ALL_AFTER_OPEN_WORDS = new RegExp(
  `(${SAID_NAME}[*\`]{0,3}(?:\\s+${SAYS}[^\\S\\n]*\\n\\s*|\\s+(?:${SAYS}\\s+(?=${BLOCK_ON_THE_LINE})|(?:${SAYS}\\s+)?(?=\\\\?["'\\u2018\\u201c]|[<~]|${OPEN_TICKS}))))\\S[\\s\\S]*`,
)
const ALL_AFTER_A_PASSPHRASE = new RegExp(`(${anyCase('pass')}[ _-]?(?:\\n${GAP}*)?${anyCase('phrase')}(?:(?!<[A-Za-z])[^\\n:=]|${WRAP})*(?:[:=][:=>*]*|(?=<[A-Za-z]))\\s*)(?![\\s:=>*])[\\s\\S]+`)
const PASSPHRASE_IN_WORDS = new RegExp(`(\\b${anyCase('passphrase')}[*\`]{0,3}\\s+${SAYS}\\s+)(?!${STILL}\\b|\\[hidden\\]|\`)\\S+(?:(?<![.,;!?])${GAP}+(?!${PROSE}\\b|\\[hidden\\])\\S+){1,23}`, 'g')
const SECRET_TAG = `<(?:[\\w-]{1,40}:)?([\\w.-]{0,80}?${anyCase(`(?:${KEY_NAMES.join('|')}|${SERVICE_KEY})`)}[\\w.-]{0,80}|${NAMED})(?:\\s[^<>]{0,200})?>`
const CLOSES_A_TAG = '</(?:[\\w-]{1,40}:)?'
const INSIDE_A_TAG = new RegExp(`(${SECRET_TAG})(?!\\s*</)[\\s\\S]+?(?=${CLOSES_A_TAG}\\2\\s*>)`, 'g')
const NO_VALUE = '(?:[.,;:!?()[\\]{}"\'`|@/=>\\u2019\\u201d\\u2026]|s(?=[\\s.,;:!?)"\'\\u2019]|$)|[*&_~]{1,3}(?=[\\s.,;:!?)"\'\\u2019]|$)(?=(?:[\'\\u2019]s)?[.,;:!?)\\]}"\'\\u2019\\u201d\\u2026`>{*_~]{0,6}(?:\\s|$))|-(?:based|like|style|only|protected|free|related)\\b)'
const BESIDE_AN_OPEN_TAG = new RegExp(`(${SECRET_TAG})(?!\\[hidden\\])(?:(?!${NO_VALUE})[^\\s<][^\\n<]*|\\s*(?=[^\\s<]{0,200}[A-Za-z])(?=[^\\s<]{0,200}\\d)[^\\s<]{6,})`, 'g')
const ONLY_A_TAG = new RegExp(`^${SECRET_TAG}$`)
const OPEN_AT_THE_CUT = new RegExp(`${SECRET_TAG}(?![\\s\\S]*${CLOSES_A_TAG}\\1\\s*>)`, 'g')
const ANY_TAG_END = new RegExp(`${CLOSES_A_TAG}([^<>]*)>`, 'g')
const TAG_OR_ITS_END = new RegExp(`${SECRET_TAG}|${CLOSES_A_TAG}([^<>]*)>`, 'g')
const LIKELY_VALUE = `(?=[^\\s?!,;'"]{0,200}[A-Za-z])(?=[^\\s?!,;'"]{0,200}\\d)[^\\s?!,;'"]{6,}`
const VALUE_AFTER_A_SIGN = `(?:(?<=[:=])${GAP}{1,3}${NO_NAME}(?:${LIKELY_VALUE}|\\S+(?=${GAP}*(?:\\n|$))))?`
const NAMED_IN_WORDS = new RegExp(`(${SAID_NAME}[*\`]{0,3}\\s+${SAYS}\\s+)(?:${WORD_FROM_A_SPAN}|\\S+${VALUE_AFTER_A_SIGN})`, 'g')
const NAMED_THEN_WORDS = new RegExp(`(${NAMED}[*\`]{0,3}(?:${GAP}{1,3}${WORD_ABOUT_IT}){1,5}${GAP}{0,3}[:=]{1,2}${GAP}{0,3}["'\`]?)${LIKELY_VALUE}`, 'g')
const NAMED_BEFORE_A_VALUE = new RegExp(`(${SAID_NAME}[*\`]{0,3}\\s+)${LIKELY_VALUE}${VALUE_AFTER_A_SIGN}`, 'g')
const KNOWN_TOKEN =
  /\b(?:sk-[\w-]{8,}|[sr]k_(?:live|test)_\w+|whsec_\w+|gh[pousr]_\w{16,}|github_pat_\w{16,}|gl(?:pat|oas|dt|rtr?|cbt|ptt|ft|imt|agent|wt|soat|ffct)-[\w-]{12,}|hf_[A-Za-z0-9]{16,}|xox[a-z]-[\w-]{8,}|xapp-[\w-]{8,}|A(?:KIA|SIA)[A-Z0-9]{12,}|AIza[\w-]{20,}|ya29\.[\w-]+|npm_\w{20,}|eyJ[\w-]{8,}(?:\.[\w-]+){1,2})/g
const VAULT_TOKEN = /\bhv[sbr]\.(?:\[hidden\]|[\w-]{24,})/g
const CLOUD_KEY = /(?<![\w/+=.-])(?!\/)(?=[A-Za-z/+]*\d)(?=[a-z\d/+]*[A-Z])[A-Za-z0-9/+]{40}(?![\w/+=.-])/g
const LONG_RUN = /[A-Za-z0-9_+=-]{32,}/g
export const IDENTIFIER = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i
function looksGenerated(run: string): boolean {
  if (IDENTIFIER.test(run)) return true
  const isMixed = /[A-Za-z]/.test(run) && /\d/.test(run)
  return isMixed && run.split(/[-_]/).some(part => part.length >= LONGEST_PLAIN_RUN && /\d/.test(part))
}

export const boundedHead = (text: string, limit = SCAN_LIMIT): string => (text.length > limit ? text.slice(0, limit).replace(/(?<!\S)\S*$/, '').trimEnd() || HIDDEN : text)

function lastLines(text: string, limit: number): string {
  if (text.length <= limit) return text
  const tail = text.slice(-limit - 1)
  const firstBreak = tail.indexOf('\n')
  return firstBreak === -1 ? '' : tail.slice(firstBreak + 1)
}

const MOST_CODE_PASSES = 3
const SHORTEST_VALUE_HUNTED = 4

type Stage = readonly [gate: RegExp, rules: readonly RegExp[]]
const ANY_TEXT = /(?:)/
const STAGES: readonly Stage[] = [
  [ANY_TEXT, [PRIVATE_KEY, ORPHAN_KEY_END]],
  [ANY_NAME, [ALL_AFTER_AN_OPEN_VALUE, ALL_AFTER_OPEN_WORDS, ALL_AFTER_A_PASSPHRASE]],
  [ANY_TEXT, [BARE_BASE64_LINE, PASSWORD_IN_ADDRESS, LOGIN_IN_ADDRESS, AUTHORIZATION_IN_QUOTES, AUTHORIZATION, BEARER, LOGIN_FLAG, ATTACHED_LOGIN_FLAG, PASSWORD_FLAG]],
  [ANY_NAME, [INSIDE_A_TAG, NAMED_IN_A_QUERY, NAMED_BY_EQUALS, QUOTED_NAME_BY_COLON, NAMED_BY_COLON, NAMED_BY_FLAG, PASSPHRASE_IN_WORDS, NAMED_IN_WORDS, NAMED_BEFORE_A_VALUE, BESIDE_AN_OPEN_TAG]],
  [ANY_TEXT, [KNOWN_TOKEN, CLOUD_KEY]],
]
const STAGES_ONCE_THE_REST_IS_HIDDEN: readonly Stage[] = [
  [ANY_TEXT, [VAULT_TOKEN]],
  [ANY_NAME, [NAMED_ABOUT_BY_COLON, NAMED_THEN_WORDS, NAMED_ABOUT_BY_EQUALS]],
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

const WHOLE_KEY = /^-----BEGIN [A-Z ]{0,40}PRIVATE KEY(?: BLOCK)?-----\S*(?:\n[ \t]*(?:[\w-]+: [^\n]*|\S*))*-----END [A-Z ]{0,40}PRIVATE KEY(?: BLOCK)?-----$/
const PLAIN_COUNT = /^(?:(\d+) of \1|\d+ (?:unit|live|tests?)(?:, \d+ (?:unit|live|tests?))*)[\s.,;:!)\]*`]*$/
const LOGIN_SCHEME = /^(?:basic|bearer|token)\s+/i
const QUOTED_VALUE = /^(?:[^\s"'`:]*:)?(?:\\?"[^"\n]*"|'[^'\n]*'|`{1,3}[^`\n]+`{1,3}|[\u201c-\u201e][^\u201c\u201d\n]*[\u201c\u201d]|\u2018[^\u2019\n]*\u2019)/
const BETWEEN_WORDS = /[\s\u2013\u2014\u2026]+/
const IN_A_WORD = /[^\p{P}|~<>+=$^`]/u
const NEVER_IN_A_VALUE = /[^\u0000-\u024f\u2000-\u206f]|^(?:not|no|never)$/i

function holdsMoreThanAValue(covered: string): boolean {
  const said = covered.trim()
  if (WHOLE_KEY.test(said) || PLAIN_COUNT.test(said)) return false
  const rest = said.replace(LOGIN_SCHEME, '').replace(QUOTED_VALUE, 'x')
  return NEVER_IN_A_VALUE.test(rest) || rest.split(BETWEEN_WORDS).filter(word => IN_A_WORD.test(word)).length > 1
}

type LeftOut = { name: string; tagEnd: string; at: number }
type Masked = { text: string; wordCuts: readonly number[]; leftOut?: readonly LeftOut[] }
type Covered = 'plain' | 'value' | 'words'

const tagNames = (name: string): readonly string[] => [name, name.split(' ')[0]!]

const endNames = (name: string): readonly string[] => tagNames(name).filter(each => each === name || ONLY_A_TAG.test(`<${each}>`))

type SecretTag = { name: string; nth: number; at: number; nameStop: number; stop: number; closedBy?: { at: number; nameAt: number; stop: number; around?: SecretTag } }

const lastNamed = (open: readonly SecretTag[], end: string): number => open.findLastIndex(tag => tagNames(tag.name).includes(end))

function pairedTags(text: string): { opened: SecretTag[]; closed: SecretTag[]; strays: Map<string, number>; lastEnds: Map<string, number> } {
  const opened: SecretTag[] = []
  const closed: SecretTag[] = []
  const open: SecretTag[] = []
  const strays = new Map<string, number>()
  const lastEnds = new Map<string, number>()
  for (const { 0: tag, 1: name, 2: end, index: at } of text.matchAll(TAG_OR_ITS_END)) {
    const stop = at + tag.length
    if (name !== undefined) {
      const secret = { name, nth: opened.length, at, nameStop: at + tag.indexOf(name) + name.length, stop }
      opened.push(secret)
      open.push(secret)
    }
    if (end === undefined) continue
    lastEnds.set(end.trimEnd(), at)
    const its = lastNamed(open, end.trimEnd())
    if (its === -1) {
      strays.set(end.trimEnd(), at)
      continue
    }
    const [closing] = open.splice(its, 1)
    closing!.closedBy = { at, nameAt: stop - 1 - end.length, stop, around: open[lastNamed(open, end.trimEnd())] }
    closed.push(closing!)
  }
  return { opened, closed, strays, lastEnds }
}

function tagEndsIn(text: string, leaveOut: (name: string, tagEnd: string) => void): (start: number, end: number) => string {
  let paired: ReturnType<typeof pairedTags> | undefined
  let nextOpened = 0
  let nextClosed = 0
  return (start, end) => {
    if (!text.slice(start, end).includes('</')) return ''
    const { opened, closed, strays, lastEnds } = (paired ??= pairedTags(text))
    const isAfter = (ends: Map<string, number>, name: string): boolean => endNames(name).some(each => (ends.get(each) ?? -1) >= end)
    while (opened[nextOpened] !== undefined && opened[nextOpened]!.at < start) nextOpened += 1
    while (closed[nextClosed] !== undefined && closed[nextClosed]!.closedBy!.at < start) nextClosed += 1
    const kept = new Set<string>()
    for (let next = nextClosed; closed[next] !== undefined && closed[next]!.closedBy!.at < end; next += 1) {
      const { name, nth, at, closedBy } = closed[next]!
      if (at >= start) continue
      const tagEnd = `</${text.slice(closedBy!.nameAt, Math.min(closedBy!.stop, end))}`
      if (isAfter(closedBy!.stop < end ? lastEnds : strays, name)) {
        leaveOut(name, tagEnd)
        continue
      }
      const isAnotherOpen = opened.slice(closedBy!.around?.nth ?? nth, nth).some(tag => tag.closedBy !== undefined && tag.closedBy.at >= end)
      if (isAnotherOpen) return ''
      kept.add(tagEnd)
    }
    for (const [name, at] of strays) if (at >= start && at < end && opened.some(tag => tag.at < start && tagNames(tag.name).includes(name))) kept.add(`</${name}>`)
    if (kept.size === 0) return ''
    for (let next = nextOpened; opened[next] !== undefined && opened[next]!.at < end; next += 1) {
      const { at, nameStop, stop, closedBy } = opened[next]!
      if (closedBy === undefined || closedBy.at < end) continue
      const isCutInItsName = end <= nameStop
      kept.add(`${text.slice(at, Math.min(nameStop, end))}${isCutInItsName ? '' : stop <= end ? '>' : ' '}`)
    }
    return [...kept].join('')
  }
}

function withMissingEnds(held: Masked, leftOut: readonly LeftOut[]): Masked {
  return [...leftOut].reverse().sort((one, other) => other.at - one.at).reduce<Masked>((shown, left) => {
    const { name, tagEnd, at } = left
    const isStillThere = Array.from(shown.text.slice(at).matchAll(ANY_TAG_END), ([, end]) => end!.trimEnd()).some(end => endNames(name).includes(end))
    if (isStillThere) return { ...shown, leftOut: [left, ...shown.leftOut!] }
    const moved = (cut: number): number => (cut >= at ? cut + tagEnd.length : cut)
    return { text: `${shown.text.slice(0, at)}${tagEnd}${shown.text.slice(at)}`, wordCuts: shown.wordCuts.map(moved), leftOut: shown.leftOut!.map(each => ({ ...each, at: moved(each.at) })) }
  }, { ...held, leftOut: [] })
}

function hide(held: Masked, rule: RegExp, read: (covered: string) => Covered): Masked {
  const leftOut = new Map<string, LeftOut>()
  const waiting = [...(held.leftOut ?? [])]
  let shownEnd = 0
  const tagEnds = tagEndsIn(held.text, (name, tagEnd) => leftOut.set(name, { name, tagEnd, at: shownEnd }))
  const wordCuts: number[] = []
  let next = 0
  let grown = 0
  const keepCutsBefore = (end: number): void => {
    for (; held.wordCuts[next]! < end; next += 1) wordCuts.push(held.wordCuts[next]! + grown)
  }
  const keepEndsUpTo = (end: number, at?: number): void => {
    while (waiting[0] !== undefined && waiting[0].at <= end) {
      const left = waiting.shift()!
      leftOut.set(left.name, { ...left, at: at ?? left.at + grown })
    }
  }
  const text = held.text.replace(rule, (match: string, ...groups: unknown[]) => {
    const kept = typeof groups[0] === 'string' ? groups[0] : ''
    const covered = read(match.slice(kept.length))
    if (covered === 'plain') return match
    const end = (groups.at(-2) as number) + match.length
    const start = end - match.length + kept.length
    keepCutsBefore(start)
    keepEndsUpTo(start)
    const isOverACut = held.wordCuts[next]! < end
    while (held.wordCuts[next]! < end) next += 1
    if (covered === 'words' || isOverACut) wordCuts.push(start + grown)
    shownEnd = start + grown + HIDDEN.length
    keepEndsUpTo(end, shownEnd)
    const shown = `${HIDDEN}${tagEnds(start, end)}`
    grown += shown.length - (end - start)
    return `${kept}${shown}`
  })
  keepCutsBefore(Infinity)
  keepEndsUpTo(Infinity)
  return withMissingEnds({ text, wordCuts }, [...leftOut.values()])
}

function masked(text: string, found: Set<string>, hunt: (shown: Masked) => Masked = shown => shown): Masked {
  const noted = (covered: string): Covered => {
    const unquoted = covered.trim().replace(/^\\?["']|\\?["']$/g, '')
    for (const each of [unquoted, ...unquoted.split(/\s+/)]) found.add(each)
    return holdsMoreThanAValue(covered) ? 'words' : 'value'
  }
  let unnamed: string | undefined
  const applied = (stages: readonly Stage[], said: Masked): Masked => {
    let held = said
    for (const [gate, rules] of stages) {
      if (gate === ANY_NAME && held.text === unnamed) continue
      if (gate.test(held.text)) held = rules.reduce((shown, rule) => hide(shown, rule, noted), held)
      else unnamed = held.text
    }
    return held
  }
  const shown = hide(applied(STAGES, { text, wordCuts: [] }), LONG_RUN, run => (looksGenerated(run) ? noted(run) : 'plain'))
  return applied(STAGES_ONCE_THE_REST_IS_HIDDEN, hunt(shown))
}

const uncodedIn = (text: string): string => withoutCodes(text.replace(UNSEEN, '').replace(JOINER_BESIDE_PLAIN_TEXT, '').replace(/\r\n/g, '\n').replace(/\r/g, ' '))
const joinedIn = (uncoded: string): string => withoutCodes(uncoded.replace(CONTROL_INSIDE_A_CODE, '')).replace(CONTROL, '')

function hidden(text: string): Masked {
  const uncoded = uncodedIn(text)
  const joined = joinedIn(uncoded)
  const spaced = uncoded.replace(CONTROL, ' ')
  if (spaced === joined) return masked(joined, new Set())
  const found = new Set<string>()
  const { wordCuts } = masked(spaced, found)
  const hunted = [...found].filter(value => value.length >= SHORTEST_VALUE_HUNTED && !value.includes(HIDDEN)).sort((one, other) => other.length - one.length)
  if (hunted.length === 0) return masked(joined, new Set())
  const anyHunted = new RegExp(hunted.map(value => value.replace(/[\\^$.*+?()[\]{}|]/g, '\\$&')).join('|'), 'g')
  return masked(joined, new Set(), shown => hide(shown, anyHunted, () => (wordCuts.length > 0 ? 'words' : 'value')))
}

function hiddenWhenCut(text: string, whole: string, end: number): Masked {
  const said = joinedIn(uncodedIn(text))
  const opened = [...said.matchAll(OPEN_AT_THE_CUT)]
  const anyOpened = pairedTags(said).opened
  if (anyOpened.length === 0) return hidden(text)
  const rest = joinedIn(uncodedIn(whole.slice(Math.max(0, end - LONGEST_CLOSING_TAG))))
  const { strays } = pairedTags(rest)
  const closedLater = new Set([...strays.keys(), ...Array.from(opened.length > 0 ? rest.matchAll(ANY_TAG_END) : [], ([, name]) => name!.trimEnd())])
  const names = new Set([...opened.reverse().flatMap(([, name]) => tagNames(name!)), ...anyOpened.reverse().flatMap(({ name }) => endNames(name).filter(each => strays.has(each)))])
  return hidden(`${text}${Array.from(names, name => (closedLater.has(name) ? `\n</${name}>` : '')).join('')}`)
}

export function redact(text: string): string {
  const head = boundedHead(text)
  return (text.length > SCAN_LIMIT ? hiddenWhenCut(head, text, head.length) : hidden(text)).text
}

export function redactHead(text: string, limit: number): string {
  const head = boundedHead(text, limit)
  if (text.length <= limit) return hidden(head).text
  if (head.length >= limit - LONGEST_CUT_SECRET) return hiddenWhenCut(head, text, head.length).text
  return hiddenWhenCut(text.slice(0, limit), text, limit).text.slice(0, -LONGEST_CUT_SECRET)
}

export function redactUpTo(text: string, kept: number, limit: number, read = kept + 2 * LONGEST_CUT_SECRET): string {
  const reach = Math.min(read, limit)
  const shown = redactHead(text, reach)
  const isEnough = reach >= Math.min(text.length, limit) || shown.length >= kept + LONGEST_CUT_SECRET
  return isEnough ? shown.slice(0, kept) : redactUpTo(text, kept, limit, 2 * read)
}

type Read = { said: string; isMissingWords: boolean }
const UNREAD: Read = { said: '', isMissingWords: true }
const MARK_CHARACTER = '\ue000'
const MARKER = `x${MARK_CHARACTER.repeat(SHORTEST_VALUE_HUNTED)}`

const markedAt = (text: string, at: number): string => `${text.slice(0, at)}${MARKER}${text.slice(at)}`

const isOpenAtItsEnd = (part: string, answer: string, end: number): boolean => !hiddenWhenCut(`${markedAt(part, part.length - SCAN_LIMIT / 2)}x\n\n${MARKER}`, answer, end).text.includes(MARKER)

function isInsideAValue(answer: string, at: number): boolean {
  for (let end = at; end > SCAN_LIMIT; end -= SCAN_LIMIT) if (isOpenAtItsEnd(answer.slice(Math.max(0, end - 2 * SCAN_LIMIT), end), answer, end)) return true
  return false
}

const endingIn = (said: string, { text, wordCuts }: Masked): Read => ({ said, isMissingWords: wordCuts.some(at => at >= text.length - said.length) })

export function closingRead(answer: string): Read {
  if (answer.length > LONGEST_READ) return UNREAD
  if (answer.length <= 2 * SCAN_LIMIT) {
    const all = hidden(answer)
    return endingIn(lastLines(all.text, SCAN_LIMIT), all)
  }
  const unmarked = answer.replaceAll(MARK_CHARACTER, ' ')
  const shownFrom = unmarked.indexOf('\n', unmarked.length - SCAN_LIMIT - 1) + 1
  if (shownFrom === 0 || isInsideAValue(unmarked, shownFrom)) return UNREAD
  const read = unmarked.slice(shownFrom - SCAN_LIMIT)
  const said = hidden(markedAt(read, SCAN_LIMIT)).text.split(MARKER)[1]
  const all = hidden(read)
  return said !== undefined && all.text.endsWith(said) ? endingIn(said, all) : UNREAD
}

export const closingPart = (answer: string): string => closingRead(answer).said
