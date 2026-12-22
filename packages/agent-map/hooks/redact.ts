const HIDDEN = '[hidden]'
export const HIDDEN_REPORT = 'Not kept: this may hold a secret.'

const SCAN_LIMIT = 8000
const LONGEST_PLAIN_RUN = 20

const PRIVATE_KEY = /-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)/g
const LOGIN_IN_ADDRESS = /(\b[a-z][a-z0-9+.-]*:\/\/)[^\s/@]+@/gi
const AUTHORIZATION = /(authorization\\?["']?\s*[:=]\s*\\?["']?)[^\r\n"'\\]+/gi
const BEARER = /\b(bearer\s+)[A-Za-z0-9._~+/=-]{8,}/gi
const LOGIN_FLAG = /(\s(?:-u|--user)[\s=]+)\S+/g
const SECRET_NAME = '(?:password|passwd|passphrase|pwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key|auth[_-]?key|credential|cookie)'
const QUOTED = `\\\\"[^"\\n]*"|"[^"\\n]*"|'[^'\\n]*'`
const NAMED_BY_EQUALS = new RegExp(`([\\w.-]*${SECRET_NAME}[\\w.-]*\\s*=\\s*)(?:${QUOTED}|[^\\s"';&]+)`, 'gi')
const NAMED_BY_COLON = new RegExp(`([\\w.-]*${SECRET_NAME}[\\w.-]*\\\\?["']?\\s*:\\s*)(?:${QUOTED}|[^\\r\\n"',}]+)`, 'gi')
const NAMED_BY_FLAG = new RegExp(`(--?[\\w-]*${SECRET_NAME}[\\w-]*\\s+)(?:${QUOTED}|\\S+)`, 'gi')
const NAMED_IN_WORDS = /\b((?:password|passphrase|passcode|pin|secret|token|api key)\s+(?:is|was|to)\s+)\S+/gi
const KNOWN_TOKEN =
  /\b(?:sk-[\w-]{8,}|[sr]k_(?:live|test)_\w+|whsec_\w+|gh[pousr]_\w{16,}|github_pat_\w{16,}|glpat-[\w-]{12,}|xox[a-z]-[\w-]{8,}|xapp-[\w-]{8,}|A(?:KIA|SIA)[A-Z0-9]{12,}|AIza[\w-]{20,}|ya29\.[\w-]+|npm_\w{20,}|eyJ[\w-]{8,}(?:\.[\w-]+){1,2})/g
const CLOUD_KEY = /(?<![\w/+=.-])(?!\/)(?=[A-Za-z/+]*\d)(?=[a-z\d/+]*[A-Z])[A-Za-z0-9/+]{40}(?![\w/+=.-])/g
const LONG_RUN = /[A-Za-z0-9_+=-]{32,}/g
const IDENTIFIER = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i
const SECRET_FILE =
  /(?:^|[\s/"'=\\])(?:\.env(?:\.[\w-]+)?|\.netrc|\.npmrc|\.pgpass|id_(?:rsa|dsa|ecdsa|ed25519)|[\w.-]*credentials?[\w.-]*|[\w.-]*secrets?[\w.-]*|[\w.-]*\.(?:pem|key|p12|pfx|keystore))(?=$|[\s"'|;&)<>\\/])/i
const SECRET_COMMAND = /\b(?:printenv|gh auth token|security find-|op read|vault (?:read|kv)|gcloud auth print|aws configure get)\b|(?:^|[;&|]\s*)env\s*(?:$|[;&|])/i

function looksGenerated(run: string): boolean {
  if (IDENTIFIER.test(run)) return true
  const isMixed = /[A-Za-z]/.test(run) && /\d/.test(run)
  return isMixed && run.split(/[-_]/).some(part => part.length >= LONGEST_PLAIN_RUN && /\d/.test(part))
}

export function redact(text: string): string {
  const scanned = text.length > SCAN_LIMIT ? text.slice(0, SCAN_LIMIT).replace(/\S*$/, '') : text
  return scanned
    .replace(PRIVATE_KEY, HIDDEN)
    .replace(LOGIN_IN_ADDRESS, `$1${HIDDEN}@`)
    .replace(AUTHORIZATION, `$1${HIDDEN}`)
    .replace(BEARER, `$1${HIDDEN}`)
    .replace(LOGIN_FLAG, `$1${HIDDEN}`)
    .replace(NAMED_BY_EQUALS, `$1${HIDDEN}`)
    .replace(NAMED_BY_COLON, `$1${HIDDEN}`)
    .replace(NAMED_BY_FLAG, `$1${HIDDEN}`)
    .replace(NAMED_IN_WORDS, `$1${HIDDEN}`)
    .replace(KNOWN_TOKEN, HIDDEN)
    .replace(CLOUD_KEY, HIDDEN)
    .replace(LONG_RUN, run => (looksGenerated(run) ? HIDDEN : run))
}

export const redactEnd = (text: string): string => redact(text.length > SCAN_LIMIT ? text.slice(-SCAN_LIMIT).replace(/^\S*/, '') : text)

export const readsSecrets = (request: string): boolean => SECRET_FILE.test(request) || SECRET_COMMAND.test(request)
