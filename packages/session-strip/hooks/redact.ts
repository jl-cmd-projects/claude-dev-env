export const HIDDEN = '[hidden]'
const ANSI = /(?:\u001b\[|\u009b)[0-?]*[ -/]*[@-~]|(?:\u001b\]|\u009d)[^\u0007\u001b\u009c\u009d]*(?:\u0007|\u001b\\|\u009c)/g
const CONTROL_INSIDE_A_CODE = /[\u0000-\u0006\u0008\u000e-\u001a\u001c-\u001f\u007f-\u009a\u009e\u009f]+/g
const CONTROL = /[\u0000-\u0008\u000e-\u001f\u007f-\u009f]+/g
const UNSEEN = /(?![\u200c\u200d])\p{Cf}/gu
const JOINER_BESIDE_PLAIN_TEXT = /(?<![^\u0000-\u009f])[\u200c\u200d]+|(?<![\u200c\u200d])[\u200c\u200d]+(?![^\u0000-\u009f])/g

const SCAN_LIMIT = 8000
export const LONGEST_READ = 10 * SCAN_LIMIT
const LONGEST_PLAIN_RUN = 20
const LEAST_SWITCHING = 0.4
const MOST_BESIDE_WORDS = 0.6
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
const LOGIN_FLAG_NAME = '(?<![\\w-])(?:-[A-Za-z]{0,8}[uU]|--(?:proxy-)?user)'
const LOGIN_FLAG = new RegExp(`(${LOGIN_FLAG_NAME}(?:[\\s=]|\\\\\\n)+)${NOT_A_LOGIN}${NAME_THEN_COLON}${SHELL_VALUE}`, 'g')
const ATTACHED_LOGIN_FLAG_NAME = '(?<![\\w-])-[sSfLkivgGNIOjJ0-9#]{0,8}[uU]'
const ATTACHED_LOGIN_FLAG = new RegExp(`(${ATTACHED_LOGIN_FLAG_NAME})(?=${SPAN_THEN_COLON}|["'][^"'\\n]{0,100}["']?:|:(?=\\S)|(?:\\\\.|[^\\s:"'\\\\-])(?:\\\\.|[^\\s:\\\\]){0,100}:)${SHELL_VALUE}`, 'g')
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
const PLAIN_PHRASE = `${PLAIN_WORDS}${AFTER_A_WEAK_NAME}(?!${FOUR_EQUAL_GROUPS}|${ONLY_EQUAL_GROUPS})`
const QUOTED_NAME_BY_COLON = new RegExp(`(${NAMED}[*\`]{0,3}\\\\?["']${COLON})(?:${IN_TICKS_OR_CURLY_QUOTES}|${QUOTED}|[^\\r\\n"',}]|[,}](?=\\w))+`, 'g')
const namedByColon = (name: string): RegExp => new RegExp(`(${name}${BRACKETS}[*\`]{0,3}${COLON})(?:${IN_TICKS_OR_CURLY_QUOTES}${TO_THE_NEXT_KEY}*|(?:${QUOTED})(?=${SAME_LINE}(?:[,}\\]]|\\r?\\n|$))|${TO_THE_NEXT_KEY}+)`, 'g')
const namedByColonSimple = (name: string): RegExp => new RegExp(`(${name}${BRACKETS}[*\`]{0,3}${COLON})[^\\r\\n]+`, 'g')
const NAMED_BY_COLON = namedByColon(NAMED)
const NAMED_ABOUT_BY_COLON = namedByColon(NAMED_ABOUT)
const NAMED_BY_COLON_SIMPLE = namedByColonSimple(NAMED)
const NAMED_ABOUT_BY_COLON_SIMPLE = namedByColonSimple(NAMED_ABOUT)
const KEPT_BY_COLON = new RegExp(`${PLAIN_WORDS}${AFTER_A_WEAK_OR_KEY_LIKE_NAME}`, 'y')
const KEPT_ABOUT_BY_COLON = new RegExp(PLAIN_PHRASE, 'y')
const RULE_KEPT = new Map<RegExp, RegExp>([
  [NAMED_BY_COLON, KEPT_BY_COLON],
  [NAMED_ABOUT_BY_COLON, KEPT_ABOUT_BY_COLON],
])
const SECRET_FLAG = `(?<![\\w-])--?[\\w-]{0,80}?${SECRET_NAME}[\\w-]{0,80}`
const NAMED_BY_FLAG = new RegExp(`(${SECRET_FLAG}\\s+)${SHELL_VALUE}`, 'g')
const NAMED_CALL_START = new RegExp(`${NAMED}\\(`, 'g')
const LINE_COMMENT_AT = new RegExp(`(?<!:)//|(?<=:)//(?=\\s)|(?<![\\w.])#(?!\\d{1,9}[),]|(?<=\\(#)[\\w-]{1,80}\\)(?!\\n))|(?<=[\\w.])#(?=\\s)|(?<=[,(]\\s{0,20})--(?=\\s)|(?<=\\s)(?<![,(]\\s{0,20})--(?=\\s[^\\n]*\\n)`, 'y')
const APOSTROPHE_AT = /(?<=\w)(?<!(?<!\w)[bfruBFRU]{1,2})'(?=[a-z])/y
const CALL_STRING_AT = new RegExp([...['"', "'"].map(quote => `${quote}(?:\\\\.|[^${quote}\\\\\\n])*${quote}`), '`(?:\\\\.|[^`\\\\])*`', '\\u201c[^\\u201d]*\\u201d', '\\u2018[^\\u2019\\n]*\\u2019'].join('|'), 'y')
const ESCAPED_QUOTE_AT = /\\"[^"\n]*\\"/y
const LETTERS_AND_DIGITS = '(?=\\S{0,200}[A-Za-z])(?=\\S{0,200}\\d)\\S{6}'
const BARE_KEY = `(?<![A-Za-z]|${anyCase('(?:public|primary|foreign|cache|sort|partition|group|routing)')}[ _-])${anyCase('key')}(?![\\w.-])`
const NUMBERED_WORD = '(["\'`]?)(?:value|item|row|col|column|index|section|step|page|tab|field|node|name|key|lambda)[ _-]?\\d{1,4}\\2[,;)]?(?:\\s|$)'
const MEMBER_IN_BRACES = '\\{[A-Za-z_$][\\w$]*(?:\\??\\.[A-Za-z_$][\\w$]*)+\\}(?=[\\s>/]|$)'
const LETTERS_AND_DIGITS_IN_QUOTES = [
  ['\\\\"', '(?!\\\\")[^\\n]', '\\\\"'],
  ['"', '(?:\\\\.|[^"\\\\\\n])', '"'],
  ["'", "[^'\\n]", "'"],
  ['`{1,3}', '[^`]', '`'],
  ['[\\u201c-\\u201e]', '[^\\u201c\\u201d]', '[\\u201c\\u201d]'],
  ['\\u2018', '[^\\u2019]', '\\u2019'],
].map(([opens, inside, closes]) => `${opens}(?=(?:${inside})*[A-Za-z])(?=(?:${inside})*\\d)(?:${inside}){4,}${closes}`).join('|')
const KEY_BY_EQUALS = new RegExp(`(${BARE_KEY}${EQUALS})(?!${NUMBERED_WORD}|${MEMBER_IN_BRACES})(?=${LETTERS_AND_DIGITS}|${LETTERS_AND_DIGITS_IN_QUOTES})(?:${WORD_FROM_A_SPAN}|(?:${QUOTED}|\\S)+)`, 'g')
const NO_SPACES_BETWEEN_WORDS = '\\u2e80-\\ud7ff\\uff00-\\uffef'
const SET_ASIDE = '\ue001'
const AFTER_A_COMMAND = `(?<=[!-~]\\s{1,8}["'\`(\\\\]{0,3}[-${SET_ASIDE}]p\\\\?["']?)`
const PROSE_WITH_NO_SPACES = `(?=[${NO_SPACES_BETWEEN_WORDS}])(?!${AFTER_A_COMMAND}|\\S{0,200}(?:\\d[A-Za-z@$#^+~&=]|[A-Za-z]\\d{3}))`
const ONLY_WIDE_TO_THE_END = '[\\u2e80-\\ud7ff\\uff01-\\uff0f\\uff1a-\\uff20]*(?=\\s|$)'
const PORT_RANGE = '\\d{1,5}(?:-\\d{1,5})?'
const HOST_ADDRESS = '(?:\\d{1,3}(?:\\.\\d{1,3}){3}|\\[[0-9a-fA-F:]+\\])'
const CONTAINER_PORTS = `(?<=\\b(?:docker|podman|nerdctl)\\b(?:(?!\\blogin\\b)[^\\n|;&]){0,200}[-${SET_ASIDE}]p\\\\?["']?)(["']?)(?:(?:${HOST_ADDRESS}:(?:${PORT_RANGE})?|${PORT_RANGE}):)?${PORT_RANGE}(?:/(?:tcp|udp|sctp))?\\2(?=[.,;:!?)]*(?:\\s|$))`
const PORTS_OR_LONG_FLAG = `(?:(?:[\\d.:-]+(?:/\\w+)?|(?:arallel|arams?|ath|lugin|ort|reset|rofile|roject|rompt|thread|ython)[\\d.]*)(?=[.,;:!?)\\]}"'\`*]*(?:\\s|$)|(?=[\\u3001\\u3002\\uff01\\uff09\\uff0c\\uff1b\\uff1f])${ONLY_WIDE_TO_THE_END})|${CONTAINER_PORTS}|[a-z]+=|[a-z]+[\\uff1a\\uff1d]\\d{1,5}${ONLY_WIDE_TO_THE_END}|${PROSE_WITH_NO_SPACES})`
const ATTACHED_PASSWORD_FLAG = new RegExp(`((?<![\\w-])-p)(?!${PORTS_OR_LONG_FLAG})(?=(?:\\$|\\\\)?["'][^\\s"']|${LETTERS_AND_DIGITS})${SHELL_VALUE}`, 'g')
const AFTER_A_GAP = `(?<![^\\s([{=:,|/\`*_~>\\u2010-\\u2bff${NO_SPACES_BETWEEN_WORDS}])`
const OPENS_A_STRING = `(?:${AFTER_A_GAP}|(?<=(?<![\\w-])-[A-Za-z]{1,8}))`
const STRINGS_AND_STRAYS = [
  { quote: '\\\\"', inside: '(?!\\\\")[^\\n]', stray: '\\\\"' },
  { quote: '"', inside: '(?:[^"\\\\\\n]|\\\\[^\\n])', stray: '(?<!\\\\)"' },
  { quote: "'", inside: "[^'\\n]", stray: "(?<!\\w)'|'(?!\\w)" },
].map(({ quote, inside, stray }) => new RegExp(`${OPENS_A_STRING}${quote}(?=\\S)(?:${inside})*${quote}|(?<stray>${stray})`, 'g'))
const FLAG_AT_THE_END = /(?<![\w-])-(?=p\\?["']$)/
const NOT_A_VALUE = '(?!\\s|s\\s|[.,;:!?)\\]}]+[\\s"\'`]|[-\ue001]-?[a-z][a-z-]*\\\\?["\'])'
const VALUE_IN_QUOTES = `(?:\\\\"${NOT_A_VALUE}(?=(?:(?!\\\\")[^\\n])*(?:[A-Za-z\\d]|[^\\s"'\\\\]{2}))(?:(?!\\\\")[^\\n])+\\\\"|(?<!\\\\)"${NOT_A_VALUE}(?=(?:\\\\.|[^"\\\\\\n])*(?:[A-Za-z\\d]|[^\\s"'\\\\]{2}))(?:\\\\.|[^"\\\\\\n])+"|'${NOT_A_VALUE}(?=[^'\\n]*(?:[A-Za-z\\d]|[^\\s'\\\\]{2}))[^'\\n]+')`
const VALUE_LEFT_OPEN = `(?:"${NOT_A_VALUE}(?=[A-Za-z\\d]|[^\\s"'\\\\]{2})(?![^\\n]*")|\\\\"${NOT_A_VALUE}(?=[A-Za-z\\d]|[^\\s"'\\\\]{2})(?![^\\n]*\\\\")|'${NOT_A_VALUE}(?=[A-Za-z\\d]|[^\\s'\\\\]{2})(?![^\\n]*'))[\\s\\S]*`
const REST_OF_THE_WORD = `(?:${QUOTED}|\\\\[^\\n]|[^\\s"'\`\\\\])*(?:["'](?=[A-Za-z\\d])(?!s\\s)[\\s\\S]*)?`
const IN_A_VALUE = '[A-Za-z\\d\\u00c0-\\u024f\\u0370-\\u052f]'
const WORD_OR_HIDDEN_VALUE = `(?!(?:s|ed|ing)(?:[\\u2010-\\u2bff]|[.,;:!?)\\]}*/|-]*(?:[\\s"'\`]|$)))(?=[_@$%#^+~!*]{0,3}${IN_A_VALUE}|[_@$%#^+~!][^\\s"'\`]{0,200}${IN_A_VALUE}|[^\\s"'\`]{0,200}\\[hidden\\])`
const FLAGS_BESIDE_IT = '(?:[:.|/]\\\\?["\'`](?:[-\ue001][A-Za-z]|--[a-z][a-z-]*)\\\\?["\'`]){0,20}'
const JOINED_VALUE = `${FLAGS_BESIDE_IT}(?:[/|.:=+]{0,3}${VALUE_LEFT_OPEN}|(?:[\\w$/.|+=:@%#^~!\\\\-]{0,20}${VALUE_IN_QUOTES}|${WORD_OR_HIDDEN_VALUE}|(?=[${NO_SPACES_BETWEEN_WORDS}])(?!${PROSE_WITH_NO_SPACES})(?=${LETTERS_AND_DIGITS})|(?![${NO_SPACES_BETWEEN_WORDS}])(?=(?:\\\\\\s)?[^\\s"'\`]{0,200}[A-Za-z])(?=(?:\\\\\\s)?[^\\s"'\`]{0,200}\\d)(?=(?:\\\\\\s)?[^\\s"'\`]{6}))${REST_OF_THE_WORD})`
const QUOTED_PASSWORD_FLAG = new RegExp(`(${SET_ASIDE}p\\\\?["'])(?!${CONTAINER_PORTS})${JOINED_VALUE}`, 'g')
const PLAINLY_QUOTED_FLAG = new RegExp(`((?:${AFTER_A_GAP}|(?<!\\w)(?=\\\\?(["'])-p\\\\?\\2["'][^\\s"']))(\\\\?["']))-(?=p\\3)`, 'g')
const AFTER_A_CLOSING_QUOTE = /^(?:[.,;:!?)\]}*]*(?:\s|$)|[,)\]}`|\u2010-\u2bff]|\/-)/
const asideInALine = (line: string): string =>
  QUOTED_PASSWORD_FLAG_HINT.test(line)
    ? STRINGS_AND_STRAYS.reduce((text, parts) => {
        const lastStray = [...text.matchAll(parts)].filter(({ groups }) => groups?.stray).at(-1)?.index ?? -1
        return text.replace(parts, (part: string, _stray: string | undefined, at: number) => (at <= lastStray && !AFTER_A_CLOSING_QUOTE.test(text.slice(at + part.length)) ? part : part.replace(FLAG_AT_THE_END, SET_ASIDE)))
      }, line)
    : line
const QUOTED_PASSWORD_FLAG_HINT = /-p\\?["']/
const withQuotedFlagsAside = (said: string): string =>
  said.includes('-p') && (PLAINLY_QUOTED_FLAG.test(said) || QUOTED_PASSWORD_FLAG_HINT.test(said))
    ? said.replace(PLAINLY_QUOTED_FLAG, `$1${SET_ASIDE}`).replace(/[^\n]+/g, asideInALine)
    : said
const FROM_A_NAME = new RegExp(`(?:${ANY_NAME.source}|${BARE_KEY}|${LOGIN_FLAG_NAME}\\b|${ATTACHED_LOGIN_FLAG_NAME})[^\\n]*(?:\\n${GAP}*[\\uff1a\\uff1d][^\\n]*)?`, 'g')
const WIDE_SIGN = /[\uff1a\uff1d]/
const replaceWideSigns = (s: string): string => {
  const col = s.includes('\uff1a') ? s.replace(/\uff1a/g, ':') : s
  return col.includes('\uff1d') ? col.replace(/\uff1d/g, '=') : col
}
const withPlainSigns = (said: string): string => {
  if (!WIDE_SIGN.test(said)) return said
  if (!said.includes('\n')) {
    const at = said.search(FROM_A_NAME)
    return at === -1 ? said : said.slice(0, at) + replaceWideSigns(said.slice(at))
  }
  return said.replace(FROM_A_NAME, replaceWideSigns)
}
const MAY_HOLD_A_SECRET = new RegExp(
  [
    '(?<![a-z])(?:pin|pass|auth)(?![a-z])',
    ...SECRET_WORDS,
    ...KEY_NAMES,
    'bearer|authorization',
    ':\\/\\/(?:\\S{0,200}@|[^\\s/:]{0,200}:(?!\\d))',
    '(?<!\\S)-(?:[pu]\\S|-user\\b|u\\s{1,8}\\S{1,100}:)',
    '(?:sshpass|mysql\\w{0,8}|mariadb)\\b.{0,200}\\s-p',
    '\\b(?:sk|gh[ops]|github_pat|xox[abp]|AKIA)[-\\w]{8}',
    '(?=[a-z\\d+_=]{0,19}\\d)[a-z\\d+_=]{20}',
    '\\w\\s?=\\s?\\S',
  ].join('|'),
  'i',
)

const CLOSED_VALUE = `${GAP}*(?:\\\\"[^"\\\\\\n]*\\\\"|"[^"\\\\\\n]*"|'[^'\\\\\\n]*'|\\[hidden\\])(?:[\\s,;&|<>(){}\\]\`.]|$)`
const FENCE_ON_THE_LINE = '(?<=`)``|(?<=``)`|[^\\n]*?```'
const TILDES_OR_TAG_ON_THE_LINE = '(?=[^\\n~<]*[~<])(?:(?<=~)~~|(?<=~~)~|[^\\n]*?~~~|[^\\n]*?<[A-Za-z])'
const BLOCK_ON_THE_LINE = `(?=[^\\n\`~<]*[\`~<])(?:${FENCE_ON_THE_LINE}|${TILDES_OR_TAG_ON_THE_LINE})`
const OPEN_TICKS = `(?!${TICK_THAT_ENDS_A_NAME}|(?:\`[^\`\\n]+\`|\`\`[^\`\\n]+\`\`)(?!\`))\``
const EMPTY_OR_MARKED = `${GAP}*(?:(?:[\\d+-]{1,2}${GAP}*)?\\n|[|<>!&#[{(])`
const QUOTED_OR_ESCAPED = `(?!${PLAIN_PHRASE})[^\\n]*["'\\\\]`
const GOES_ON_BELOW = `${GAP}{2}[^\\n]*\\n|[^\\n]*\\n(?:${GAP}*\\n)*${GAP}+\\S`
const PLAIN_RUN = '[^\\n"\'\\\\`~<]*'
const REST_IS_PLAIN = `(?!${GAP}{2}|(?<=\`)\`)${PLAIN_RUN}(?:(?:\`(?!\`\`)|~(?!~~)|<(?![A-Za-z]))${PLAIN_RUN})*(?:$|\\n(?!(?:${GAP}*\\n)*${GAP}+\\S))`
const OPEN_VALUE = `(?!${CLOSED_VALUE})(?=${EMPTY_OR_MARKED}|(?!${REST_IS_PLAIN})(?:${QUOTED_OR_ESCAPED}|${GOES_ON_BELOW}|${BLOCK_ON_THE_LINE}))`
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
const OPEN_AT_THE_CUT = new RegExp(`${SECRET_TAG}(?![\\s\\S]*${CLOSES_A_TAG}\\1\\s*>)`, 'g')
const ANY_TAG_END = new RegExp(`${CLOSES_A_TAG}([^<>]*)>`, 'g')
const ONLY_A_TAG = new RegExp(`^${SECRET_TAG}$`)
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
const MIXED_RUN = new RegExp(`(?<![A-Za-z0-9])(?=[A-Za-z]*\\d)[A-Za-z0-9]{${LONGEST_PLAIN_RUN},}`, 'g')
const SWITCH = /[a-z](?=[A-Z\d])|[A-Z](?=[a-z\d])|\d(?=[A-Za-z])/g
export const IDENTIFIER = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i
function looksGenerated(run: string): boolean {
  if (IDENTIFIER.test(run)) return true
  const isMixed = /[A-Za-z]/.test(run) && /\d/.test(run)
  return isMixed && run.split(/[-_]/).some(part => part.length >= LONGEST_PLAIN_RUN && /\d/.test(part))
}

const SPELLED_WORD = /(?:^|[A-Z])[a-z]{2,}/g
const LONG_UNSPELLED_PART = /[^ ]{6}/
function isSpelled(run: string): boolean {
  const besideWords = run.replace(SPELLED_WORD, word => (/[aeiouy]/i.test(word) ? ' ' : word))
  return besideWords.length <= run.length * MOST_BESIDE_WORDS && !LONG_UNSPELLED_PART.test(besideWords)
}

const switchesOften = (run: string): boolean => (run.match(SWITCH)?.length ?? 0) >= run.length * LEAST_SWITCHING && !isSpelled(run)

export const boundedHead = (text: string, limit = SCAN_LIMIT): string => (text.length > limit ? text.slice(0, limit).replace(/(?<!\S)\S*$/, '').trimEnd() || HIDDEN : text)

function lastLines(text: string, limit: number): string {
  if (text.length <= limit) return text
  const tail = text.slice(-limit - 1)
  const firstBreak = tail.indexOf('\n')
  return firstBreak === -1 ? '' : tail.slice(firstBreak + 1)
}

const MOST_CODE_PASSES = 3
const SHORTEST_VALUE_HUNTED = 4

const HAS_CONTROL = /[\x00-\x08\x0e-\x1f\x7f-\x9f]/
const HAS_SPECIAL = /[^\t\n -~]/
const HAS_DIGIT = /\d/
const HAS_SAYS = /\s(?:is|was|to)[:=*`\s\uff08\uff1a\uff1d]/i
const HAS_ABOUT_IT = /(?:[^\S\n](?:for|of|to|on|in|at|from)[^\S\n]|(?:#|[^\S\n])\d)/i
const HAS_PASS_FLAG_TOOL = new RegExp(`\\b(?:${DATABASE_TOOL}|sshpass|${LOGIN_TOOL}|redis-cli)\\b`)
const SAID_NAME_HINT = /pass(?:word|phrase|code)|passwd|pswd|secret|token|cookie|api key|(?:pin|otp)s?/i
const HAS_SAID_VALUE = new RegExp(`(?:${SAID_NAME_HINT.source})[*\`]{0,3}\\s+${LIKELY_VALUE}`, 'i')
const HAS_SIGN_VALUE = new RegExp(`[:=][^\\S\\n]{0,3}["'\`]?${LIKELY_VALUE}`)
const KNOWN_TOKEN_HINT = /(?:sk-|rk_|sk_|whsec_|gh[pousr]_|github_pat_|gl[a-z]{2,5}-|hf_|xox[a-z]-|xapp-|A[KS]IA|AIza|ya29\.|npm_|eyJ)/
const HAS_ADDED_FORM = /[\uff08*_\u201d\u2019"'`\\]/
const MAY_NAME = /p(?:ass|swd|wd?|in)|secret|token|cred|cookie|key|otp|auth|jwt|bearer|[m2t]fa/i
const HAS_QUOTES_OR_SPANS = /["'`\u2018\u201c-\u201e]/
const HAS_OPEN_VALUE_BODY = /[\n|<>!&#[{("'\\`~]/
const HAS_HIDDEN_OPEN = /\[hidden\][^\s,;&|<>(){}\]\`.]/
const HAS_MAY_NAME_COLON = new RegExp(`(?:${MAY_NAME.source})[\\w.-]{0,80}[^\\S\\r\\n]{0,200}:`, 'i')
const HAS_WIDE_THEN_WORDS = new RegExp(`(?:${MAY_NAME.source})[^\\n=]{0,300}:[^\\S\\n]{0,3}["'\`]?${LIKELY_VALUE}`, 'i')
const HAS_UNSAFE_OR_CTRL = /[\x00-\x08\x0e-\x1f\x7f-\x9f\r\p{Cf}\u200c\u200d\uff08\uff1a\uff1d\ue001]/u
const withoutHidden = (t: string): string => (t.includes(HIDDEN) ? t.replaceAll(HIDDEN, '@') : t)
const hasSign = (t: string): boolean => t.includes(':') || t.includes('=')
const hasSaidAfterNote = (t: string): boolean => /[:=\uff08\uff1a\uff1d]/.test(t) && SAID_NAME_HINT.test(t) && HAS_SAYS.test(t)
const hasRunOf = (text: string, min: number, extra = true): boolean => {
  let run = 0
  for (let i = 0; i < text.length; i += 1) {
    const c = text.charCodeAt(i)
    const ok = (c >= 48 && c <= 57) || (c >= 65 && c <= 90) || (c >= 97 && c <= 122) || (extra && (c === 95 || c === 43 || c === 61 || c === 45 || c === 47))
    if ((run = ok ? run + 1 : 0) >= min) return true
  }
  return false
}
const hasAnyCleanTrigger = (t: string): boolean =>
  MAY_NAME.test(t) || t.includes('://') || t.includes('PRIVATE KEY') || t.includes('hvs.') || t.includes('hvb.') || t.includes('hvr.') ||
  (t.includes('-') && (t.includes('-p') || t.includes('-a') || /-[A-Za-z0-9#]{0,8}[uU]|--(?:proxy-)?user/.test(t))) ||
  (t.length >= 6 && KNOWN_TOKEN_HINT.test(t)) || (t.length >= 20 && HAS_DIGIT.test(t) && hasRunOf(t, 20)) || (t.length >= 32 && hasRunOf(t, 32))
const BARE_COLON = `${SAME_LINE}:${SAME_LINE}`
const NAMED_BY_COLON_BARE = new RegExp(`(${NAMED}${BARE_COLON})[^\\r\\n]+`, 'g')
const EQUALS_SWAP = new Map<RegExp, readonly [RegExp, RegExp, RegExp]>([
  [NAMED_BY_EQUALS, [new RegExp(`(${NAMED}${EQUALS})(?:${WORD_FROM_A_SPAN}|(?:${QUOTED}|\\S)+)`, 'g'), new RegExp(`(${NAMED}${EQUALS})\\S+`, 'g'), new RegExp(`(${NAMED}${SAME_LINE}={1,3}${SAME_LINE})\\S+`, 'g')]],
])
const COLON_SWAP = new Map<RegExp, readonly [RegExp, RegExp, RegExp]>([
  [NAMED_BY_COLON, [NAMED_BY_COLON_SIMPLE, NAMED_BY_COLON_SIMPLE, NAMED_BY_COLON_BARE]],
  [NAMED_ABOUT_BY_COLON, [NAMED_ABOUT_BY_COLON_SIMPLE, NAMED_BY_COLON_SIMPLE, NAMED_BY_COLON_BARE]],
])
const hasKeyMarker = (t: string): boolean => t.includes('PRIVATE KEY')
const hasAddressMarker = (t: string): boolean => t.includes('://') && t.includes('@')
const hasLoginFlag = (t: string): boolean => t.includes('-') && t.includes(':') && /[uU]/.test(t)
const hasColon = (t: string): boolean => t.includes(':')
const hasEquals = (t: string): boolean => t.includes('=')
const RULE_GUARDS = new Map<RegExp, (t: string) => boolean>([
  [PRIVATE_KEY, hasKeyMarker],
  [ORPHAN_KEY_END, hasKeyMarker],
  [ALL_AFTER_AN_OPEN_VALUE, t => (hasSign(t) || t.includes('-')) && (HAS_OPEN_VALUE_BODY.test(withoutHidden(t)) || HAS_HIDDEN_OPEN.test(t))],
  [ALL_AFTER_OPEN_WORDS, t => /[\n"'`\u2018\u201c<~]/.test(t) && SAID_NAME_HINT.test(t)],
  [ALL_AFTER_A_PASSPHRASE, t => (hasSign(t) || t.includes('<')) && /pass[ _-]?\s*phrase/i.test(t)],
  [BARE_BASE64_LINE, t => t.length >= 40 && HAS_DIGIT.test(t) && hasRunOf(t, 40) && /[A-Za-z0-9+/]{40}/.test(t)],
  [PASSWORD_IN_ADDRESS, hasAddressMarker],
  [LOGIN_IN_ADDRESS, hasAddressMarker],
  [AUTHORIZATION_IN_QUOTES, t => (t.includes('"') || t.includes("'")) && hasSign(t) && /authorization/i.test(t)],
  [AUTHORIZATION, t => hasSign(t) && /authorization/i.test(t)],
  [BEARER, t => /bearer/i.test(t)],
  [LOGIN_FLAG, hasLoginFlag],
  [ATTACHED_LOGIN_FLAG, hasLoginFlag],
  [PASSWORD_FLAG, t => t.includes('-') && (t.includes('p') || t.includes('a')) && HAS_PASS_FLAG_TOOL.test(t)],
  [INSIDE_A_TAG, t => t.includes('</')],
  [NAMED_IN_A_QUERY, t => t.includes('=') && (t.includes('?') || t.includes('&')) && t.includes('/')],
  [NAMED_BY_EQUALS, hasEquals],
  [QUOTED_NAME_BY_COLON, t => t.includes(':') && (t.includes('"') || t.includes("'"))],
  [NAMED_BY_COLON, hasColon],
  [NAMED_BY_FLAG, t => t.includes('-')],
  [PASSPHRASE_IN_WORDS, t => /passphrase/i.test(t) && HAS_SAYS.test(t)],
  [NAMED_IN_WORDS, t => SAID_NAME_HINT.test(t) && HAS_SAYS.test(t)],
  [NAMED_BEFORE_A_VALUE, t => t.length >= 10 && HAS_DIGIT.test(t) && HAS_SAID_VALUE.test(t)],
  [BESIDE_AN_OPEN_TAG, t => t.includes('<') && t.includes('>')],
  [KNOWN_TOKEN, t => t.length >= 6 && KNOWN_TOKEN_HINT.test(t)],
  [CLOUD_KEY, t => t.length >= 40 && HAS_DIGIT.test(t) && hasRunOf(t, 40)],
  [VAULT_TOKEN, t => t.length >= 12 && (t.includes('hvs.') || t.includes('hvb.') || t.includes('hvr.'))],
  [NAMED_ABOUT_BY_COLON, hasColon],
  [NAMED_THEN_WORDS, t => hasSign(t) && HAS_DIGIT.test(t) && HAS_SIGN_VALUE.test(t)],
  [NAMED_ABOUT_BY_EQUALS, t => t.includes('=') && HAS_ABOUT_IT.test(t)],
  [QUOTED_PASSWORD_FLAG, t => t.includes(SET_ASIDE)],
  [ATTACHED_PASSWORD_FLAG, t => t.includes('-p')],
  [KEY_BY_EQUALS, t => t.includes('=') && /key/i.test(t)],
  [LONG_RUN, t => t.length >= 32 && hasRunOf(t, 32)],
  [MIXED_RUN, t => t.length >= 20 && HAS_DIGIT.test(t) && hasRunOf(t, 20, false)],
])

type Stage = readonly [reads: 'all' | 'names', rules: readonly RegExp[]]
const STAGES: readonly Stage[] = [
  ['all', [PRIVATE_KEY, ORPHAN_KEY_END]],
  ['names', [ALL_AFTER_AN_OPEN_VALUE, ALL_AFTER_OPEN_WORDS, ALL_AFTER_A_PASSPHRASE]],
  ['all', [BARE_BASE64_LINE, PASSWORD_IN_ADDRESS, LOGIN_IN_ADDRESS, AUTHORIZATION_IN_QUOTES, AUTHORIZATION, BEARER, LOGIN_FLAG, ATTACHED_LOGIN_FLAG, PASSWORD_FLAG]],
  ['names', [INSIDE_A_TAG, NAMED_IN_A_QUERY, NAMED_BY_EQUALS, QUOTED_NAME_BY_COLON, NAMED_BY_COLON, NAMED_BY_FLAG, PASSPHRASE_IN_WORDS, NAMED_IN_WORDS, NAMED_BEFORE_A_VALUE, BESIDE_AN_OPEN_TAG]],
  ['all', [KNOWN_TOKEN, CLOUD_KEY]],
]
const STAGES_ONCE_THE_REST_IS_HIDDEN: readonly Stage[] = [
  ['all', [VAULT_TOKEN]],
  ['names', [NAMED_ABOUT_BY_COLON, NAMED_THEN_WORDS, NAMED_ABOUT_BY_EQUALS]],
]

type Layer = { stages: readonly Stage[]; run: RegExp; isGenerated: (run: string) => boolean; last: readonly Stage[]; hidesCalls?: boolean }
const BY_NAME: Layer = { stages: STAGES, run: LONG_RUN, isGenerated: looksGenerated, last: STAGES_ONCE_THE_REST_IS_HIDDEN }
const LABEL_ENDS = '[*_`\\u201d\\u2019]{0,4}'
const WIDE_NOTE = `${GAP}{0,3}\\uff08[^\\uff08\\uff09\\r\\n]{0,60}\\uff09`
const SAID_AND_HIDDEN = `\\s+\\[hidden\\](?:${GAP}{1,3}to\\b)?`
const SIGN_AFTER_A_NOTE = `(?:(?:${SAID_AND_HIDDEN})?${WIDE_NOTE}[*\`]{0,3}${GAP}{0,3}|${SAID_AND_HIDDEN}${GAP}{0,3}(?=[*\`]{0,3}[\\uff1a\\uff1d]))?[*\`]{0,3}[:=\\uff1a\\uff1d]{1,3}\\*{0,3}\\s*`
const STOP_ALONE = '[\\u3001\\u3002\\uff01\\uff0c\\uff1b\\uff1f\\uff1a\\uff1d.,;:=!?*]+(?:\\s|$)'
const SAID_AFTER_A_NOTE = new RegExp(`(${SAID_NAME}[*\`]{0,3}\\s+${SAYS}(?:${SIGN_AFTER_A_NOTE}|${WIDE_NOTE}\\s*))(?!\\[hidden\\]|${STOP_ALONE})${SHELL_VALUE}`, 'g')
const ANY_NOTE = `(?:[*_\`"'\\\\\\u201d\\u2019]{0,4})(?:${NOTE}|${WIDE_NOTE})`
const WIDE_FORMS = [
  [NOTE, ANY_NOTE],
  [EMPTY_OR_MARKED, `(?!${GAP}*\\[hidden\\])${EMPTY_OR_MARKED}`],
  [`${NOTE_BEFORE_EQUALS})?[*\`]{0,3}`, `${NOTE_BEFORE_EQUALS})?${LABEL_ENDS}`],
  [`(${NAMED}[*\`]{0,3}\\\\?["']`, `(${NAMED}(?:${ANY_NOTE})?[*\`]{0,3}\\\\?["']`],
] as const
const widen = (rule: RegExp): RegExp => new RegExp(WIDE_FORMS.reduce((held, [plain, wide]) => held.replaceAll(plain, wide), rule.source), rule.flags)
const inWideForm = (rule: RegExp): RegExp => {
  const widened = widen(rule)
  const guard = RULE_GUARDS.get(rule)
  if (guard) RULE_GUARDS.set(widened, guard)
  const kept = RULE_KEPT.get(rule)
  if (kept) RULE_KEPT.set(widened, widen(kept))
  const eq = EQUALS_SWAP.get(rule)
  if (eq) EQUALS_SWAP.set(widened, [widen(eq[0]), widen(eq[1]), eq[2]])
  const col = COLON_SWAP.get(rule)
  if (col) {
    const simple = widen(col[0])
    COLON_SWAP.set(widened, [simple, col[1] === col[0] ? simple : widen(col[1]), col[2]])
  }
  return widened
}
const allInWideForm = (stages: readonly Stage[]): readonly Stage[] => stages.map(([reads, rules]) => [reads, rules.map(inWideForm)])
const BY_WIDE_NAME: Layer = { ...BY_NAME, stages: allInWideForm(STAGES), last: [...allInWideForm(STAGES_ONCE_THE_REST_IS_HIDDEN), ['names', [SAID_AFTER_A_NOTE]]] }
const BY_WIDE_PLAIN: Layer = { ...BY_NAME, last: [...STAGES_ONCE_THE_REST_IS_HIDDEN, ['names', [SAID_AFTER_A_NOTE]]] }
const isWidened = (rule: RegExp): boolean => inWideForm(rule).source !== rule.source
const onlyWidened = (stages: readonly Stage[]): readonly Stage[] => allInWideForm(stages.map(([reads, rules]) => [reads, rules.filter(isWidened)]))
const BY_ADDED_FORMS: Layer = { ...BY_NAME, stages: onlyWidened(STAGES), last: [...onlyWidened(STAGES_ONCE_THE_REST_IS_HIDDEN), ['names', [SAID_AFTER_A_NOTE]]] }
const BY_SAID_NOTE: Layer = { ...BY_NAME, stages: [], last: [['names', [SAID_AFTER_A_NOTE]]] }
const BY_SHAPE: Layer = { stages: [['all', [QUOTED_PASSWORD_FLAG, ATTACHED_PASSWORD_FLAG, KEY_BY_EQUALS]]], run: MIXED_RUN, isGenerated: switchesOften, last: [], hidesCalls: true }
RULE_GUARDS.set(SAID_AFTER_A_NOTE, hasSaidAfterNote)

function withoutCodes(text: string): string {
  if (!/[\u001b\u009b\u009d]/.test(text)) return text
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
const QUOTED_VALUE = /^(?:[^\s"'`:]*:)?(?:\\?"[^"\n]*"|'[^'\n]*'|`{1,3}[^`\n]+`{1,3}|[\u201c-\u201e][^\u201c\u201d\n]*[\u201c\u201d]|\u2018[^\u2019\n]*\u2019)(?=[\s.,;:!?)\]}*\u2013\u2014\u2026]|$)/
const IN_A_WORD = /[^\p{P}|~<>+=$^`]/u
const NEVER_IN_A_VALUE = /[^\u0000-\u024f\u2000-\u206f]|^(?:not|no|never)$/i
const CLOSING_QUOTE = /^\\?["'][.,;:!?)\]}`*]*\s/
const RUNS_INTO_WORDS = /[.!?]["'`)]*\s+["'`(]*\p{L}/u

const SIMPLE_ASCII_VALUE = /^[\x21-\x7e]+$/
const NO_WORD = /^(?:not|no|never)$/i
const WORD_TOKEN = /[^\s\u2013\u2014\u2026]+/g

function hasTwoWords(rest: string): boolean {
  let count = 0
  WORD_TOKEN.lastIndex = 0
  for (let m = WORD_TOKEN.exec(rest); m !== null; m = WORD_TOKEN.exec(rest)) {
    if (IN_A_WORD.test(m[0]) && (count += 1) > 1) return true
  }
  return false
}

function holdsMoreThanAValue(covered: string): boolean {
  const said = covered.trim()
  if (SIMPLE_ASCII_VALUE.test(said) && !NO_WORD.test(said)) return false
  if (WHOLE_KEY.test(said) || PLAIN_COUNT.test(said)) return false
  if (CLOSING_QUOTE.test(said)) return true
  const rest = said.replace(LOGIN_SCHEME, '').replace(QUOTED_VALUE, 'x')
  return hasTwoWords(rest) || RUNS_INTO_WORDS.test(rest) || NEVER_IN_A_VALUE.test(rest)
}

type Span = { from: number; to: number; cutTag?: number }
type Part = { start: number; end: number; shownFrom: number; shownTo: number }
type Masked = { text: string; wordCuts: readonly number[]; secrets: readonly Span[] }
type Covered = 'plain' | 'value' | 'words'

const endNames = (name: string): readonly string[] => [name, name.split(' ')[0]!].filter(each => each === name || ONLY_A_TAG.test(`<${each}>`))

function secretsIn(text: string, saidTo: number): readonly Span[] {
  if (!text.includes('</')) return []
  const spans: Span[] = []
  const open: { names: readonly string[]; tag: number; from: number }[] = []
  for (const { 0: tag, 1: name, 2: end, index: at } of text.matchAll(TAG_OR_ITS_END)) {
    if (name !== undefined) open.push({ names: endNames(name), tag: at, from: at + tag.length })
    if (end === undefined) continue
    const closes = end.trimEnd()
    const its = open.findLastIndex(({ names }) => names.includes(closes))
    if (its === -1) continue
    const opened = open.splice(its, 1)[0]!
    spans.push({ from: opened.from, to: at, cutTag: at >= saidTo ? opened.tag : undefined })
  }
  return spans
}

function partBefore(parts: readonly Part[], at: number): Part | undefined {
  let low = 0
  let high = parts.length
  while (low < high) {
    const middle = (low + high) >> 1
    if (parts[middle]!.start < at) low = middle + 1
    else high = middle
  }
  return parts[low - 1]
}

function carried(parts: readonly Part[], { from, to, cutTag }: Span): readonly Span[] {
  if (cutTag !== undefined && (partBefore(parts, cutTag + 1)?.end ?? cutTag) > cutTag) return []
  return [{ from: moved(parts, from, 'from'), to: moved(parts, to, 'to'), cutTag: cutTag === undefined ? undefined : moved(parts, cutTag, 'from') }]
}

function moved(parts: readonly Part[], at: number, side: 'from' | 'to'): number {
  const part = partBefore(parts, at)
  if (part === undefined) return at
  if (at >= part.end) return at - part.end + part.shownTo
  return side === 'from' ? part.shownFrom : part.shownTo
}

function withSecretsHidden(held: Masked): Masked {
  const { text, wordCuts, secrets } = held
  if (secrets.length === 0) return held
  const spans: Span[] = []
  for (const { from, to } of [...secrets].sort((one, other) => one.from - other.from)) {
    const last = spans.at(-1)
    if (last !== undefined && from <= last.to) last.to = Math.max(last.to, to)
    else spans.push({ from, to })
  }
  const cuts = [...wordCuts]
  let shown = ''
  let next = 0
  const parts: Part[] = []
  for (const { from, to } of spans) {
    const inside = text.slice(from, to)
    if (!inside.replaceAll(HIDDEN, '').trim()) continue
    shown += text.slice(next, from)
    parts.push({ start: from, end: to, shownFrom: shown.length, shownTo: shown.length + HIDDEN.length })
    shown += HIDDEN
    next = to
    if (holdsMoreThanAValue(inside)) cuts.push(from)
  }
  return { text: shown + text.slice(next), wordCuts: cuts.map(cut => moved(parts, cut, 'from')).sort((one, other) => one - other), secrets: [] }
}

function hide(held: Masked, rule: RegExp, read: (covered: string) => Covered, from = 0, noBareColonText?: { text: string }): Masked {
  const guard = RULE_GUARDS.get(rule)
  const body = from === 0 ? held.text : held.text.slice(from)
  if (guard && !guard(body)) return held
  const eq = EQUALS_SWAP.get(rule)
  const col = eq ? undefined : COLON_SWAP.get(rule)
  let active = rule
  if (eq && !body.includes('?') && !body.includes('&')) {
    active = HAS_QUOTES_OR_SPANS.test(body) ? eq[0] : /[\[\](){}<>*`"'\\|%?+\u2018\u2019\u201c-\u201e\uff08\uff1a\uff1d]/.test(withoutHidden(body)) ? eq[1] : eq[2]
  } else if (col && !HAS_QUOTES_OR_SPANS.test(body) && !/[,}]/.test(body)) {
    if (HAS_ABOUT_IT.test(body)) active = col[0]
    else if (/[\[\](){}<>*`\\|%\u2018\u2019\u201c-\u201e\uff08\uff1a\uff1d]/.test(withoutHidden(body))) active = col[1]
    else if (!HAS_MAY_NAME_COLON.test(body)) return held
    else active = col[2]
  }
  const isBareCol = col !== undefined && active === col[2]
  if (noBareColonText && rule === NAMED_ABOUT_BY_COLON && isBareCol && noBareColonText.text === body) return held
  const keptRule = RULE_KEPT.get(rule)
  const hasCuts = held.wordCuts.length > 0
  const hasSecrets = held.secrets.length > 0
  const wordCuts: number[] = []
  const parts: Part[] = []
  let next = 0
  let grown = 0
  let cursor = 0
  let out = ''
  let didMatch = false
  const keepCutsBefore = (end: number): void => {
    for (; held.wordCuts[next]! < end; next += 1) wordCuts.push(held.wordCuts[next]! + grown)
  }
  active.lastIndex = 0
  for (let matched = active.exec(body); matched !== null; matched = active.global ? active.exec(body) : null) {
    didMatch = true
    const match = matched[0]
    const offset = matched.index
    const kept = matched[1] ?? ''
    const candidate = kept === '' ? match : match.slice(kept.length)
    if (keptRule) {
      keptRule.lastIndex = offset + kept.length
      if (keptRule.test(body)) continue
    }
    if (candidate === HIDDEN && !hasCuts && !hasSecrets) continue
    const covered = read(candidate)
    if (covered === 'plain') continue
    const start = from + offset + kept.length
    const end = from + offset + match.length
    if (hasCuts) {
      keepCutsBefore(start)
      const isOverACut = held.wordCuts[next]! < end
      while (held.wordCuts[next]! < end) next += 1
      if (covered === 'words' || isOverACut) wordCuts.push(start + grown)
    } else if (covered === 'words') wordCuts.push(start + grown)
    if (hasSecrets) parts.push({ start, end, shownFrom: start + grown, shownTo: start + grown + HIDDEN.length })
    out += body.slice(cursor, offset + kept.length) + HIDDEN
    cursor = offset + match.length
    grown += HIDDEN.length - candidate.length
  }
  if (!out) {
    if (!didMatch && noBareColonText && rule === NAMED_BY_COLON && isBareCol) noBareColonText.text = body
    return held
  }
  if (hasCuts) keepCutsBefore(Infinity)
  return { text: (from === 0 ? '' : held.text.slice(0, from)) + out + body.slice(cursor), wordCuts, secrets: hasSecrets ? held.secrets.flatMap(span => carried(parts, span)) : [] }
}

const FURTHEST_BEFORE_A_NAME = 1000

function whereNamesStart(text: string): number {
  const hit = text.search(MAY_NAME)
  if (hit === -1) return text.length
  const from = Math.max(0, hit - FURTHEST_BEFORE_A_NAME)
  return ANY_NAME.test(from === 0 ? text : text.slice(from)) ? from : text.length
}

const QUOTE_IN_COMMENT = /["'`\u2018\u201c]/

function scanCall(text: string, start: number): { end: number; hasQuote: boolean } {
  let depth = 1
  let hasQuote = false
  let i = start
  while (i < text.length && depth > 0) {
    const ch = text[i]!
    if (ch === '\\') {
      ESCAPED_QUOTE_AT.lastIndex = i
      const escaped = ESCAPED_QUOTE_AT.exec(text)
      if (escaped) {
        hasQuote = true
        i = ESCAPED_QUOTE_AT.lastIndex
        continue
      }
      if (text[i + 1] === '"') return { end: text.length, hasQuote: true }
      i += 2
      continue
    }
    if (ch === '/' && text[i + 1] === '*') {
      const closed = text.indexOf('*/', i + 2)
      if (closed !== -1) {
        if (QUOTE_IN_COMMENT.test(text.slice(i + 2, closed))) hasQuote = true
        i = closed + 2
        continue
      }
    }
    if (ch === '/' || ch === '#' || ch === '-') {
      LINE_COMMENT_AT.lastIndex = i
      if (LINE_COMMENT_AT.exec(text)) {
        const lineEnd = text.indexOf('\n', i)
        if (lineEnd !== -1) {
          if (QUOTE_IN_COMMENT.test(text.slice(i, lineEnd))) hasQuote = true
          i = lineEnd + 1
          continue
        }
        if (QUOTE_IN_COMMENT.test(text.slice(i))) return { end: text.length, hasQuote: true }
      }
    }
    if (ch === '"' || ch === "'" || ch === '`' || ch === '\u201c' || ch === '\u2018') {
      if (ch === "'") {
        APOSTROPHE_AT.lastIndex = i
        if (APOSTROPHE_AT.exec(text)) {
          i += 1
          continue
        }
      }
      CALL_STRING_AT.lastIndex = i
      if (CALL_STRING_AT.exec(text)) {
        hasQuote = true
        i = CALL_STRING_AT.lastIndex
        continue
      }
      return { end: text.length, hasQuote: true }
    }
    if (ch === '(') depth += 1
    else if (ch === ')') depth -= 1
    if (depth === 0) return { end: i, hasQuote }
    i += 1
  }
  return { end: text.length, hasQuote }
}

function hideNamedCalls(held: Masked, read: (covered: string) => Covered, from: number): Masked {
  const { text } = held
  if (from >= text.length || text.indexOf('(', from) === -1) return held
  NAMED_CALL_START.lastIndex = from
  const wordCuts: number[] = []
  const parts: Part[] = []
  let next = 0
  let grown = 0
  let cursor = 0
  let out = ''
  const keepCutsBefore = (end: number): void => {
    for (; held.wordCuts[next]! < end; next += 1) wordCuts.push(held.wordCuts[next]! + grown)
  }
  for (let match = NAMED_CALL_START.exec(text); match !== null; match = NAMED_CALL_START.exec(text)) {
    const start = match.index + match[0].length
    const { end, hasQuote } = scanCall(text, start)
    if (!hasQuote) {
      NAMED_CALL_START.lastIndex = Math.min(text.length, end + 1)
      continue
    }
    const covered = read(text.slice(start, end))
    if (covered === 'plain') {
      NAMED_CALL_START.lastIndex = Math.min(text.length, end + 1)
      continue
    }
    keepCutsBefore(start)
    const isOverACut = held.wordCuts[next]! < end
    while (held.wordCuts[next]! < end) next += 1
    if (covered === 'words' || isOverACut) wordCuts.push(start + grown)
    parts.push({ start, end, shownFrom: start + grown, shownTo: start + grown + HIDDEN.length })
    out += text.slice(cursor, start) + HIDDEN
    grown += HIDDEN.length - (end - start)
    cursor = end
    NAMED_CALL_START.lastIndex = Math.min(text.length, end + 1)
  }
  if (parts.length === 0) return held
  keepCutsBefore(Infinity)
  return { text: out + text.slice(cursor), wordCuts, secrets: held.secrets.flatMap(span => carried(parts, span)) }
}

function masked(read: Masked, layer: Layer, found = new Set<string>(), hunt: (shown: Masked) => Masked = shown => shown): Masked {
  const noted = (covered: string): Covered => {
    if (SIMPLE_ASCII_VALUE.test(covered)) {
      const first = covered.charCodeAt(0)
      const last = covered.charCodeAt(covered.length - 1)
      const stripped = first === 34 || first === 39 || first === 92 || last === 34 || last === 39 ? covered.replace(/^\\?["']|\\?["']$/g, '') : covered
      found.add(stripped)
      return NO_WORD.test(covered) ? 'words' : 'value'
    }
    found.add(covered.trim().replace(/^\\?["']|\\?["']$/g, ''))
    return holdsMoreThanAValue(covered) ? 'words' : 'value'
  }
  let searched: string | undefined
  let namesFrom = 0
  const noBareColonText = { text: '' }
  const applied = (stages: readonly Stage[], said: Masked): Masked =>
    stages.reduce((held, [reads, rules]) => {
      if (reads === 'names' && held.text !== searched) {
        searched = held.text
        namesFrom = whereNamesStart(searched)
      }
      const from = reads === 'names' ? namesFrom : 0
      return from < held.text.length ? rules.reduce((shown, rule) => hide(shown, rule, noted, from, noBareColonText), held) : held
    }, said)
  const staged = applied(layer.stages, read)
  const called = layer.hidesCalls ? hideNamedCalls(staged, noted, staged.text === searched ? namesFrom : whereNamesStart(staged.text)) : staged
  const shown = hide(called, layer.run, run => (layer.isGenerated(run) ? noted(run) : 'plain'))
  return withSecretsHidden(applied(layer.last, hunt(shown)))
}

function hideLiterals(held: Masked, sorted: readonly string[], read: (value: string) => Covered): Masked {
  const { text } = held
  const wordCuts: number[] = []
  const parts: Part[] = []
  let next = 0
  let grown = 0
  let cursor = 0
  let out = ''
  const keepCutsBefore = (end: number): void => {
    for (; held.wordCuts[next]! < end; next += 1) wordCuts.push(held.wordCuts[next]! + grown)
  }
  while (cursor < text.length) {
    let bestAt = text.length
    let bestLen = 0
    for (const value of sorted) {
      const at = text.indexOf(value, cursor)
      if (at !== -1 && (at < bestAt || (at === bestAt && value.length > bestLen))) {
        bestAt = at
        bestLen = value.length
      }
    }
    if (bestLen === 0) break
    const end = bestAt + bestLen
    const covered = read(text.slice(bestAt, end))
    if (covered === 'plain') {
      cursor = end
      continue
    }
    keepCutsBefore(bestAt)
    const isOverACut = held.wordCuts[next]! < end
    while (held.wordCuts[next]! < end) next += 1
    if (covered === 'words' || isOverACut) wordCuts.push(bestAt + grown)
    parts.push({ start: bestAt, end, shownFrom: bestAt + grown, shownTo: bestAt + grown + HIDDEN.length })
    out += text.slice(cursor, bestAt) + HIDDEN
    grown += HIDDEN.length - bestLen
    cursor = end
  }
  if (parts.length === 0) return held
  keepCutsBefore(Infinity)
  return { text: out + text.slice(cursor), wordCuts, secrets: held.secrets.length === 0 ? [] : held.secrets.flatMap(span => carried(parts, span)) }
}

function withoutFound(held: Masked, values: readonly string[], read: (value: string) => Covered, before = ''): Masked {
  const checked = new Set<string>()
  const unique = new Set<string>()
  for (const value of values) {
    if (value.length < SHORTEST_VALUE_HUNTED || checked.has(value)) continue
    checked.add(value)
    if (!value.includes(HIDDEN) && held.text.includes(value)) unique.add(value)
  }
  if (unique.size === 0) return held
  const hunted = [...unique].sort((one, other) => other.length - one.length)
  return before === '' ? hideLiterals(held, hunted, read) : hide(held, new RegExp(`${before}(?:${hunted.map(value => value.replace(/[\\^$.*+?()[\]{}|]/g, '\\$&')).join('|')})`, 'g'), read)
}

type Readings = { joined: Masked; spaced: Masked }

function layered({ joined, spaced }: Readings, layer: Layer): Readings {
  if (spaced.text === joined.text) {
    const both = masked(joined, layer)
    return { joined: both, spaced: both }
  }
  const found = new Set<string>()
  const divided = masked(spaced, layer, found)
  const words = [...found].flatMap(value => [value, ...value.split(/\s+/)])
  return { joined: masked(joined, layer, new Set(), shown => withoutFound(shown, words, () => (divided.wordCuts.length > 0 ? 'words' : 'value'))), spaced: divided }
}

const reworded = (readings: Readings, change: (said: string) => string): Readings => {
  const joinedText = change(readings.joined.text)
  const spacedText = readings.spaced.text === readings.joined.text ? joinedText : change(readings.spaced.text)
  const joined = joinedText === readings.joined.text ? readings.joined : { ...readings.joined, text: joinedText }
  const spaced = spacedText === readings.spaced.text ? readings.spaced : readings.spaced.text === readings.joined.text ? joined : { ...readings.spaced, text: spacedText }
  return joined === readings.joined && spaced === readings.spaced ? readings : { joined, spaced }
}

const AFTER_A_SIGN_OR_HIDDEN = '(?<=(?:[:=]|\\[hidden\\])[\\s"\'`*]{0,20})'

const sameMask = (one: Masked, other: Masked): boolean =>
  one.text === other.text && one.wordCuts.length === other.wordCuts.length && one.wordCuts.every((cut, at) => cut === other.wordCuts[at])
const canWideSignChange = (joined: string, spaced: string, origJoined: string, origSpaced: string): boolean => {
  const hits = (t: string): boolean =>
    /[\[\](){}<>*`\\|%\u2018\u2019\u201c-\u201e\uff08-]/.test(t) || HAS_ABOUT_IT.test(t) || HAS_SAYS.test(t) || HAS_MAY_NAME_COLON.test(t) || HAS_WIDE_THEN_WORDS.test(t)
  return origJoined.includes('\uff1d') || origSpaced.includes('\uff1d') || HAS_QUOTES_OR_SPANS.test(joined) || HAS_OPEN_VALUE_BODY.test(joined) || hits(joined) || (spaced !== joined && hits(spaced))
}

function afterWideSigns(original: Readings, first: Readings): Readings {
  const { joined, spaced } = reworded(original, withPlainSigns)
  const isDivided = spaced.text !== joined.text
  if (!canWideSignChange(joined.text, spaced.text, original.joined.text, original.spaced.text)) return first
  const needsWide = (t: string): boolean => HAS_ADDED_FORM.test(t) || HAS_HIDDEN_OPEN.test(t)
  const wideLayer = needsWide(joined.text) || (isDivided && needsWide(spaced.text)) ? BY_WIDE_NAME : BY_WIDE_PLAIN
  const found = new Set<string>()
  const read = (isDivided ? [joined, spaced] : [joined]).map(reading => masked(reading, wideLayer, found))
  const isMissingWords = read.some(({ wordCuts }) => wordCuts.length > 0)
  const signed = first.joined.text === original.joined.text && first.spaced.text === original.spaced.text ? { joined, spaced } : reworded(first, withPlainSigns)
  const values = [...found].flatMap(value => [value, ...value.split(/[:=]\s*/).slice(-1), value.replace(/^\S+\s+/, ''), ...(isDivided ? value.split(/\s+/) : [])])
  const huntedIn = (held: Masked): Masked => {
    const seen = new Set<string>()
    return withoutFound(held, values, value => (isMissingWords || seen.size === seen.add(value).size ? 'words' : 'value'), isDivided ? '' : AFTER_A_SIGN_OR_HIDDEN)
  }
  const hunted = { joined: huntedIn(signed.joined), spaced: huntedIn(signed.spaced) }
  if (sameMask(hunted.joined, read[0]!) && (!isDivided || sameMask(hunted.spaced, read[1]!))) return { joined: read[0]!, spaced: isDivided ? read[1]! : read[0]! }
  const afterLayer = needsWide(hunted.joined.text) || needsWide(hunted.spaced.text) ? BY_WIDE_NAME : BY_WIDE_PLAIN
  return isDivided || hunted.joined.text !== read[0]!.text ? layered(hunted, afterLayer) : { joined: hunted.joined, spaced: hunted.joined }
}

function withFirstSigns(text: string, first: string): string {
  const written = first.split('\n')
  const plain = withPlainSigns(first).split('\n')
  const shown = text.split('\n')
  if (shown.length === plain.length) return shown.map((line, at) => (line === plain[at] ? written[at]! : line)).join('\n')
  const restored = [...shown]
  let start = 0
  while (start < shown.length && shown[start] === plain[start]) {
    restored[start] = written[start]!
    start += 1
  }
  let end = shown.length
  let plainEnd = plain.length
  while (end > start && shown[end - 1] === plain[plainEnd - 1]) {
    restored[end - 1] = written[plainEnd - 1]!
    end -= 1
    plainEnd -= 1
  }
  const positions = new Map<string, number[]>()
  for (let at = plainEnd - 1; at >= start; at -= 1) {
    const list = positions.get(plain[at]!)
    if (list === undefined) positions.set(plain[at]!, [at])
    else list.push(at)
  }
  let at = start
  for (let index = start; index < end; index += 1) {
    const list = positions.get(shown[index]!)
    if (list === undefined) continue
    while (list.length > 0 && list.at(-1)! < at) list.pop()
    const match = list.pop()
    if (match === undefined) continue
    restored[index] = written[match]!
    at = match + 1
  }
  return restored.join('\n')
}

const uncodedIn = (text: string): string => {
  if (!HAS_SPECIAL.test(text)) return text
  const cleaned = /[\p{Cf}\u200c\u200d]/u.test(text) ? text.replace(UNSEEN, '').replace(JOINER_BESIDE_PLAIN_TEXT, '') : text
  return withoutCodes(cleaned.includes('\r') ? cleaned.replace(/\r\n/g, '\n').replace(/\r/g, ' ') : cleaned)
}
const joinedIn = (uncoded: string): string => {
  if (!HAS_CONTROL.test(uncoded)) return uncoded
  return withoutCodes(uncoded.replace(CONTROL_INSIDE_A_CODE, '')).replace(CONTROL, '')
}
const replaceSetAside = (said: string): string => (said.includes(SET_ASIDE) ? said.replaceAll(SET_ASIDE, '-') : said)

function hidden(text: string, addedEnds = ''): Masked {
  const full = addedEnds ? `${text}${addedEnds}` : text
  if (!HAS_SPECIAL.test(full) && !hasAnyCleanTrigger(full)) return { text: full, wordCuts: [], secrets: [] }
  const uncoded = uncodedIn(full)
  const plain = joinedIn(uncoded)
  const spacedText = HAS_CONTROL.test(uncoded) ? uncoded.replace(CONTROL, ' ') : uncoded
  const joinedMask: Masked = { text: plain, wordCuts: [], secrets: secretsIn(plain, plain.length - addedEnds.length) }
  const original = spacedText === plain ? { joined: joinedMask, spaced: joinedMask } : { joined: joinedMask, spaced: { text: spacedText, wordCuts: [], secrets: [] } }
  const first = layered(original, BY_NAME)
  const hasAdded = HAS_ADDED_FORM.test(first.joined.text) || (first.spaced !== first.joined && HAS_ADDED_FORM.test(first.spaced.text))
  const hasSaidNote = hasSaidAfterNote(first.joined.text) || (first.spaced !== first.joined && hasSaidAfterNote(first.spaced.text))
  const more = hasAdded ? layered(first, BY_ADDED_FORMS) : hasSaidNote ? layered(first, BY_SAID_NOTE) : first
  const named = WIDE_SIGN.test(plain) ? afterWideSigns(original, more) : more
  const shaped = layered(reworded(named, withQuotedFlagsAside), BY_SHAPE)
  const { joined } = reworded(shaped, replaceSetAside)
  if (joined.text === first.joined.text) return first.joined
  const firstPlain = withPlainSigns(first.joined.text)
  return joined.text === firstPlain ? first.joined : { ...joined, text: withFirstSigns(joined.text, first.joined.text) }
}

function hiddenWhenCut(text: string, whole: string, end: number): Masked {
  if (!text.includes('<')) return hidden(text)
  const names = new Set(Array.from(joinedIn(uncodedIn(text)).matchAll(OPEN_AT_THE_CUT), ([, name]) => [name!, name!.split(' ')[0]!]).reverse().flat())
  if (names.size === 0) return hidden(text)
  const rest = whole.slice(Math.max(0, end - LONGEST_CLOSING_TAG))
  const closedLater = new Set(Array.from(joinedIn(uncodedIn(rest)).matchAll(ANY_TAG_END), ([, name]) => name!.trimEnd()))
  return hidden(text, Array.from(names, name => (closedLater.has(name) ? `\n</${name}>` : '')).join(''))
}

export function redact(text: string): string {
  const head = boundedHead(text)
  return (text.length > SCAN_LIMIT ? hiddenWhenCut(head, text, head.length) : hidden(text)).text
}

export const mayHoldASecret = (name: string): boolean => MAY_HOLD_A_SECRET.test(name) || redact(name) !== name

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

const isOpenAtItsEnd = (part: string, answer: string, end: number): boolean =>
  (HAS_UNSAFE_OR_CTRL.test(part) || hasAnyCleanTrigger(part)) &&
  !hiddenWhenCut(`${markedAt(part, part.length - SCAN_LIMIT / 2)}x\n\n${MARKER}`, answer, end).text.includes(MARKER)

function isInsideAValue(answer: string, at: number): boolean {
  for (let end = at; end > SCAN_LIMIT; end -= SCAN_LIMIT) if (isOpenAtItsEnd(answer.slice(Math.max(0, end - 2 * SCAN_LIMIT), end), answer, end)) return true
  return false
}

const endingIn = (said: string, { text, wordCuts }: Masked): Read => ({ said, isMissingWords: wordCuts.some(at => at >= text.length - said.length) })
let lastClosingAnswer = ''
let lastClosingRead: Read | null = null

export function closingRead(answer: string): Read {
  if (lastClosingRead !== null && answer === lastClosingAnswer) return lastClosingRead
  const read = computeClosingRead(answer)
  lastClosingAnswer = answer
  lastClosingRead = read
  return read
}

function computeClosingRead(answer: string): Read {
  if (answer.length > LONGEST_READ) return UNREAD
  if (answer.length <= 2 * SCAN_LIMIT) {
    const all = hidden(answer)
    return endingIn(lastLines(all.text, SCAN_LIMIT), all)
  }
  const unmarked = answer.includes(MARK_CHARACTER) ? answer.replaceAll(MARK_CHARACTER, ' ') : answer
  const shownFrom = unmarked.indexOf('\n', unmarked.length - SCAN_LIMIT - 1) + 1
  if (shownFrom === 0 || isInsideAValue(unmarked, shownFrom)) return UNREAD
  const read = unmarked.slice(shownFrom - SCAN_LIMIT)
  const said = hidden(markedAt(read, SCAN_LIMIT)).text.split(MARKER)[1]
  const all = hidden(read)
  return said !== undefined && all.text.endsWith(said) ? endingIn(said, all) : UNREAD
}

export const closingPart = (answer: string): string => closingRead(answer).said
