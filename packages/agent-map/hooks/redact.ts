const HIDDEN = '[hidden]'

const SCAN_LIMIT = 8000

const AUTHORIZATION = /(authorization\\?["']?\s*[:=]\s*\\?["']?)[^\r\n"'\\]+/gi
const BEARER = /\b(bearer\s+)[A-Za-z0-9._~+/=-]{8,}/gi
const SECRET_NAME = '(?:password|passwd|passphrase|(?<!by|com|sur)pass(?![a-z])|pwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key|auth[_-]?key|credential|cookie)'
const QUOTED = `\\\\"[^"\\n]*"|"[^"\\n]*"|'[^'\\n]*'`
const GAP = '[^\\S\\r\\n]{0,200}'
const NAMED = `(?<![\\w.-])[\\w.-]{0,80}?${SECRET_NAME}[\\w.-]{0,80}`
const NAMED_BY_EQUALS = new RegExp(`(${NAMED}${GAP}=${GAP})(?:${QUOTED}|[^\\s"';&]+(?:${QUOTED})?)`, 'gi')
const NAMED_BY_COLON = new RegExp(`(${NAMED}[*\`]{0,3}\\\\?["']?${GAP}:[*\`]{0,3}${GAP})(?:${QUOTED}|[^\\s"',}][^\\r\\n"',}]*)`, 'gi')
const KNOWN_TOKEN =
  /\b(?:sk-[\w-]{8,}|[sr]k_(?:live|test)_\w+|whsec_\w+|gh[pousr]_\w{16,}|github_pat_\w{16,}|glpat-[\w-]{12,}|xox[a-z]-[\w-]{8,}|xapp-[\w-]{8,}|A(?:KIA|SIA)[A-Z0-9]{12,}|AIza[\w-]{20,}|ya29\.[\w-]+|npm_\w{20,}|eyJ[\w-]{8,}(?:\.[\w-]+){1,2})/g

export const boundedHead = (text: string): string => (text.length > SCAN_LIMIT ? text.slice(0, SCAN_LIMIT).replace(/(?<!\S)\S*$/, '') : text)

export const boundedTail = (text: string): string => {
  if (text.length <= SCAN_LIMIT) return text
  const tail = text.slice(-SCAN_LIMIT - 1)
  const firstBreak = tail.indexOf('\n')
  return firstBreak === -1 ? '' : tail.slice(firstBreak + 1)
}

export function redact(text: string): string {
  return boundedHead(text)
    .replace(AUTHORIZATION, `$1${HIDDEN}`)
    .replace(BEARER, `$1${HIDDEN}`)
    .replace(NAMED_BY_EQUALS, `$1${HIDDEN}`)
    .replace(NAMED_BY_COLON, `$1${HIDDEN}`)
    .replace(KNOWN_TOKEN, HIDDEN)
}
