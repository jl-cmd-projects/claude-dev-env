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
const PLAIN_PHRASE = `${AFTER_A_WEAK_NAME}${PLAIN_WORDS}(?!${FOUR_EQUAL_GROUPS}|${ONLY_EQUAL_GROUPS})`
const QUOTED_NAME_BY_COLON = new RegExp(`(${NAMED}[*\`]{0,3}\\\\?["']${COLON})(?:${IN_TICKS_OR_CURLY_QUOTES}|${QUOTED}|[^\\r\\n"',}]|[,}](?=\\w))+`, 'g')
const namedByColon = (name: string, kept: string): RegExp => new RegExp(`(${name}${BRACKETS}[*\`]{0,3}${COLON})(?!${kept})(?:${IN_TICKS_OR_CURLY_QUOTES}${TO_THE_NEXT_KEY}*|(?:${QUOTED})(?=${SAME_LINE}(?:[,}\\]]|\\r?\\n|$))|${TO_THE_NEXT_KEY}+)`, 'g')
const NAMED_BY_COLON = namedByColon(NAMED, `${AFTER_A_WEAK_OR_KEY_LIKE_NAME}${PLAIN_WORDS}`)
const NAMED_ABOUT_BY_COLON = namedByColon(NAMED_ABOUT, PLAIN_PHRASE)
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
  STRINGS_AND_STRAYS.reduce((text, parts) => {
    const lastStray = [...text.matchAll(parts)].filter(({ groups }) => groups?.stray).at(-1)?.index ?? -1
    return text.replace(parts, (part: string, _stray: string | undefined, at: number) => (at <= lastStray && !AFTER_A_CLOSING_QUOTE.test(text.slice(at + part.length)) ? part : part.replace(FLAG_AT_THE_END, SET_ASIDE)))
  }, line)
const withQuotedFlagsAside = (said: string): string => (said.includes('-p') ? said.replace(PLAINLY_QUOTED_FLAG, `$1${SET_ASIDE}`).replace(/[^\n]+/g, asideInALine) : said)
const FROM_A_NAME = new RegExp(`(?:${ANY_NAME.source}|${BARE_KEY}|${LOGIN_FLAG_NAME}\\b|${ATTACHED_LOGIN_FLAG_NAME})[^\\n]*(?:\\n${GAP}*[\\uff1a\\uff1d][^\\n]*)?`, 'g')
const WIDE_SIGN = /[\uff1a\uff1d]/
const withPlainSigns = (said: string): string => (WIDE_SIGN.test(said) ? said.replace(FROM_A_NAME, words => words.replace(/\uff1a/g, ':').replace(/\uff1d/g, '=')) : said)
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
const inWideForm = (rule: RegExp): RegExp => new RegExp(WIDE_FORMS.reduce((source, [plain, wide]) => source.replaceAll(plain, wide), rule.source), rule.flags)
const allInWideForm = (stages: readonly Stage[]): readonly Stage[] => stages.map(([reads, rules]) => [reads, rules.map(inWideForm)])
const BY_WIDE_NAME: Layer = { ...BY_NAME, stages: allInWideForm(STAGES), last: [...allInWideForm(STAGES_ONCE_THE_REST_IS_HIDDEN), ['names', [SAID_AFTER_A_NOTE]]] }
const isWidened = (rule: RegExp): boolean => inWideForm(rule).source !== rule.source
const onlyWidened = (stages: readonly Stage[]): readonly Stage[] => allInWideForm(stages.map(([reads, rules]) => [reads, rules.filter(isWidened)]))
const BY_ADDED_FORMS: Layer = { ...BY_NAME, stages: onlyWidened(STAGES), last: [...onlyWidened(STAGES_ONCE_THE_REST_IS_HIDDEN), ['names', [SAID_AFTER_A_NOTE]]] }
const BY_SHAPE: Layer = { stages: [['all', [QUOTED_PASSWORD_FLAG, ATTACHED_PASSWORD_FLAG, KEY_BY_EQUALS]]], run: MIXED_RUN, isGenerated: switchesOften, last: [], hidesCalls: true }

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
const QUOTED_VALUE = /^(?:[^\s"'`:]*:)?(?:\\?"[^"\n]*"|'[^'\n]*'|`{1,3}[^`\n]+`{1,3}|[\u201c-\u201e][^\u201c\u201d\n]*[\u201c\u201d]|\u2018[^\u2019\n]*\u2019)(?=[\s.,;:!?)\]}*\u2013\u2014\u2026]|$)/
const BETWEEN_WORDS = /[\s\u2013\u2014\u2026]+/
const IN_A_WORD = /[^\p{P}|~<>+=$^`]/u
const NEVER_IN_A_VALUE = /[^\u0000-\u024f\u2000-\u206f]|^(?:not|no|never)$/i
const CLOSING_QUOTE = /^\\?["'][.,;:!?)\]}`*]*\s/
const RUNS_INTO_WORDS = /[.!?]["'`)]*\s+["'`(]*\p{L}/u

function holdsMoreThanAValue(covered: string): boolean {
  const said = covered.trim()
  if (WHOLE_KEY.test(said) || PLAIN_COUNT.test(said)) return false
  if (CLOSING_QUOTE.test(said)) return true
  const rest = said.replace(LOGIN_SCHEME, '').replace(QUOTED_VALUE, 'x')
  return RUNS_INTO_WORDS.test(rest) || NEVER_IN_A_VALUE.test(rest) || rest.split(BETWEEN_WORDS).filter(word => IN_A_WORD.test(word)).length > 1
}

type Span = { from: number; to: number; cutTag?: number }
type Part = { start: number; end: number; shownFrom: number; shownTo: number }
type Masked = { text: string; wordCuts: readonly number[]; secrets: readonly Span[] }
type Covered = 'plain' | 'value' | 'words'

const endNames = (name: string): readonly string[] => [name, name.split(' ')[0]!].filter(each => each === name || ONLY_A_TAG.test(`<${each}>`))

function secretsIn(text: string, saidTo: number): readonly Span[] {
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

function withSecretsHidden({ text, wordCuts, secrets }: Masked): Masked {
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

function hide(held: Masked, rule: RegExp, read: (covered: string) => Covered, from = 0): Masked {
  const wordCuts: number[] = []
  const parts: Part[] = []
  let next = 0
  let grown = 0
  const keepCutsBefore = (end: number): void => {
    for (; held.wordCuts[next]! < end; next += 1) wordCuts.push(held.wordCuts[next]! + grown)
  }
  const text = held.text.slice(from).replace(rule, (match: string, ...groups: unknown[]) => {
    const kept = typeof groups[0] === 'string' ? groups[0] : ''
    const covered = read(match.slice(kept.length))
    if (covered === 'plain') return match
    const end = from + (groups.at(-2) as number) + match.length
    const start = end - match.length + kept.length
    keepCutsBefore(start)
    const isOverACut = held.wordCuts[next]! < end
    while (held.wordCuts[next]! < end) next += 1
    if (covered === 'words' || isOverACut) wordCuts.push(start + grown)
    parts.push({ start, end, shownFrom: start + grown, shownTo: start + grown + HIDDEN.length })
    grown += HIDDEN.length - (end - start)
    return `${kept}${HIDDEN}`
  })
  keepCutsBefore(Infinity)
  return { text: held.text.slice(0, from) + text, wordCuts, secrets: held.secrets.flatMap(span => carried(parts, span)) }
}

const FURTHEST_BEFORE_A_NAME = 1000
const MAY_NAME = /p(?:ass|swd|wd?|in)|secret|token|cred|cookie|key|otp|auth|jwt|bearer|[m2t]fa/i

function whereNamesStart(text: string): number {
  const from = Math.max(0, text.search(MAY_NAME) - FURTHEST_BEFORE_A_NAME)
  return ANY_NAME.test(text.slice(from)) ? from : text.length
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
    found.add(covered.trim().replace(/^\\?["']|\\?["']$/g, ''))
    return holdsMoreThanAValue(covered) ? 'words' : 'value'
  }
  let searched: string | undefined
  let namesFrom = 0
  const applied = (stages: readonly Stage[], said: Masked): Masked =>
    stages.reduce((held, [reads, rules]) => {
      if (reads === 'names' && held.text !== searched) {
        searched = held.text
        namesFrom = whereNamesStart(searched)
      }
      const from = reads === 'names' ? namesFrom : 0
      return from < held.text.length ? rules.reduce((shown, rule) => hide(shown, rule, noted, from), held) : held
    }, said)
  const staged = applied(layer.stages, read)
  const called = layer.hidesCalls ? hideNamedCalls(staged, noted, whereNamesStart(staged.text)) : staged
  const shown = hide(called, layer.run, run => (layer.isGenerated(run) ? noted(run) : 'plain'))
  return withSecretsHidden(applied(layer.last, hunt(shown)))
}

function withoutFound(held: Masked, values: readonly string[], read: (value: string) => Covered, before = ''): Masked {
  const hunted = values.filter(value => value.length >= SHORTEST_VALUE_HUNTED && !value.includes(HIDDEN)).sort((one, other) => other.length - one.length)
  return hunted.length === 0 ? held : hide(held, new RegExp(`${before}(?:${hunted.map(value => value.replace(/[\\^$.*+?()[\]{}|]/g, '\\$&')).join('|')})`, 'g'), read)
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

const reworded = ({ joined, spaced }: Readings, change: (said: string) => string): Readings => ({ joined: { ...joined, text: change(joined.text) }, spaced: { ...spaced, text: change(spaced.text) } })

const AFTER_A_SIGN_OR_HIDDEN = '(?<=(?:[:=]|\\[hidden\\])[\\s"\'`*]{0,20})'

function afterWideSigns(original: Readings, first: Readings): Readings {
  const { joined, spaced } = reworded(original, withPlainSigns)
  const isDivided = spaced.text !== joined.text
  const found = new Set<string>()
  const read = (isDivided ? [joined, spaced] : [joined]).map(reading => masked(reading, BY_WIDE_NAME, found))
  const isMissingWords = read.some(({ wordCuts }) => wordCuts.length > 0)
  const signed = reworded(first, withPlainSigns)
  const values = [...found].flatMap(value => [value, ...value.split(/[:=]\s*/).slice(-1), value.replace(/^\S+\s+/, ''), ...(isDivided ? value.split(/\s+/) : [])])
  const huntedIn = (held: Masked): Masked => {
    const seen = new Set<string>()
    return withoutFound(held, values, value => (isMissingWords || seen.size === seen.add(value).size ? 'words' : 'value'), isDivided ? '' : AFTER_A_SIGN_OR_HIDDEN)
  }
  const hunted = { joined: huntedIn(signed.joined), spaced: huntedIn(signed.spaced) }
  return isDivided || hunted.joined.text !== read[0]!.text ? layered(hunted, BY_WIDE_NAME) : { joined: hunted.joined, spaced: hunted.joined }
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

const uncodedIn = (text: string): string => withoutCodes(text.replace(UNSEEN, '').replace(JOINER_BESIDE_PLAIN_TEXT, '').replace(/\r\n/g, '\n').replace(/\r/g, ' '))
const joinedIn = (uncoded: string): string => withoutCodes(uncoded.replace(CONTROL_INSIDE_A_CODE, '')).replace(CONTROL, '')

function hidden(text: string, addedEnds = ''): Masked {
  const uncoded = uncodedIn(`${text}${addedEnds}`)
  const plain = joinedIn(uncoded)
  const original = { joined: { text: plain, wordCuts: [], secrets: secretsIn(plain, plain.length - addedEnds.length) }, spaced: { text: uncoded.replace(CONTROL, ' '), wordCuts: [], secrets: [] } }
  const first = layered(original, BY_NAME)
  const more = layered(first, BY_ADDED_FORMS)
  const named = WIDE_SIGN.test(plain) ? afterWideSigns(original, more) : more
  const shaped = layered(reworded(named, withQuotedFlagsAside), BY_SHAPE)
  const { joined } = reworded(shaped, said => said.replaceAll(SET_ASIDE, '-'))
  return joined.text === withPlainSigns(first.joined.text) ? first.joined : { ...joined, text: withFirstSigns(joined.text, first.joined.text) }
}

function hiddenWhenCut(text: string, whole: string, end: number): Masked {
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
