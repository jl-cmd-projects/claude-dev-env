const HIDDEN = '[hidden]'
const ANSI = /(?:\u001b\[|\u009b)[0-?]*[ -/]*[@-~]|(?:\u001b\]|\u009d)[^\u0007\u001b\u009c]*(?:\u0007|\u001b\\|\u009c)/g
const CONTROL_INSIDE_A_CODE = /[\u0000-\u0006\u0008\u000e-\u001a\u001c-\u001f\u007f-\u009a\u009e\u009f]+/g
const CONTROL = /[\u0000-\u0008\u000e-\u001f\u007f-\u009f]+/g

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
const NAMED_BY_EQUALS = new RegExp(`((?<![\\w.-])[\\w.-]{0,80}?${SECRET_NAME}[\\w.-]{0,80}[^\\S\\r\\n]{0,200}=[^\\S\\r\\n]{0,200})(?:${QUOTED}|[^\\s"';&]+(?:${QUOTED})?)`, 'gi')
const NAMED_BY_COLON = new RegExp(`((?<![\\w.-])[\\w.-]{0,80}?${SECRET_NAME}[\\w.-]{0,80}[*\`]{0,3}\\\\?["']?[^\\S\\r\\n]{0,200}:[*\`]{0,3}[^\\S\\r\\n]{0,200})(?:${QUOTED}|[^\\r\\n"',}]+)`, 'gi')
const NAMED_BY_FLAG = new RegExp(`((?<![\\w-])--?[\\w-]{0,80}?${SECRET_NAME}[\\w-]{0,80}\\s+)(?:${QUOTED}|\\S+)`, 'gi')
const NAMED_IN_WORDS = /\b((?:password|passphrase|passcode|pin|secret|token|api key)[*`]{0,3}\s+(?:is|was|to)\s+)\S+/gi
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

function withoutCodes(text: string): string {
  const stripped = text.replace(ANSI, '')
  return stripped === text ? text : withoutCodes(stripped)
}

const plainOf = (text: string): string => withoutCodes(withoutCodes(text).replace(CONTROL_INSIDE_A_CODE, '')).replace(CONTROL, '')

export function redact(text: string): string {
  return plainOf(boundedHead(text))
    .replace(PRIVATE_KEY, HIDDEN)
    .replace(ORPHAN_KEY_END, HIDDEN)
    .replace(BARE_BASE64_LINE, HIDDEN)
    .replace(PASSWORD_IN_ADDRESS, `$1${HIDDEN}@`)
    .replace(LOGIN_IN_ADDRESS, `$1${HIDDEN}@`)
    .replace(AUTHORIZATION, `$1${HIDDEN}`)
    .replace(BEARER, `$1${HIDDEN}`)
    .replace(LOGIN_FLAG, `$1${HIDDEN}`)
    .replace(ATTACHED_LOGIN_FLAG, `$1${HIDDEN}`)
    .replace(PASSWORD_FLAG, `$1${HIDDEN}`)
    .replace(NAMED_BY_EQUALS, `$1${HIDDEN}`)
    .replace(NAMED_BY_COLON, `$1${HIDDEN}`)
    .replace(NAMED_BY_FLAG, `$1${HIDDEN}`)
    .replace(NAMED_IN_WORDS, `$1${HIDDEN}`)
    .replace(NAMED_BEFORE_A_VALUE, `$1${HIDDEN}`)
    .replace(KNOWN_TOKEN, HIDDEN)
    .replace(CLOUD_KEY, HIDDEN)
    .replace(LONG_RUN, run => (looksGenerated(run) ? HIDDEN : run))
}
