const NAMES = ['password', 'Password', 'passphrase', 'API key', 'token', 'staging secret', 'DB_PASSWORD', 'client secret', 'passcode', 'pin', 'auth token', 'credentials', 'password for staging', 'PIN code']
const STARTS = ['The ', '', 'My ', 'Set ', 'All merged. The ', '- ', 'say "x" and the ', '\u4f7f\u7528 ']
const MARKS = [['', ''], ['', ''], ['**', '**'], ['`', '`'], ['"', '"'], ["'", "'"], ['\u201c', '\u201d'], ['__', '__'], ['*', '*'], ['**`', '`**']]
const VERBS = ['', '', '', ' is', ' was', ' to', ' is now', ' is still', ' is set to', ' changed to', ' to use', ' to use is', ' is:', ' is\uff1a']
const NOTES = ['', '', '(main)', '\uff08main\uff09', '(a b)', '\uff08a b\uff09', '\uff08VALUE\uff09', '(VALUE)', '\uff08main', '\uff08\uff09', '[main]', '\uff08a\uff1ab\uff09']
const SIGNS = ['', '', ':', '\uff1a', '=', '\uff1d', '**:', '**\uff1a', ':**', '\uff1a**', '::', '=>', '\uff1d\uff1d', '\u662f']
const GAPS = ['', '', ' ', ' ', '  ', '\n', '\u3000']
const LEADS = ['', '', '', '', '!', '?', '.', ',', ';', '$', '@', '-', '/', '\uff01', '\u3002', '#', '(', '...']
const WORDS = ['swordfish', 'swordfish9', 'hunter2x', 'Zq7swordfish', 'swordfish-hunter2x']
const WRAPS = [['', ''], ['', ''], ['', ''], ['"', '"'], ["'", "'"], ['`', '`'], ['**', '**'], ['\u201c', '\u201d'], ['\uff08', '\uff09'], ['my ', ''], ['', ' horse'], ['"', '']]
const TAILS = ['', '', ' and it works', '.', '\u3002', ', then stop', '\nAll merged.', ' (old)', '\uff08old\uff09', '\uff0c\u7136\u540e', '; token: x', '\nnext: y']

function numbers(seed) {
  let state = seed
  return count => {
    state = (state + 0x6d2b79f5) | 0
    let mixed = Math.imul(state ^ (state >>> 15), 1 | state)
    mixed = (mixed + Math.imul(mixed ^ (mixed >>> 7), 61 | mixed)) ^ mixed
    return ((mixed ^ (mixed >>> 14)) >>> 0) % count
  }
}

export const SEED = 1

export function sentences(seed, count) {
  const next = numbers(seed)
  const one = list => list[next(list.length)]
  return Array.from({ length: count }, () => {
    const [opens, closes] = one(MARKS)
    const [before, after] = one(WRAPS)
    const word = one(WORDS)
    const label = next(2) ? `${opens}${one(NAMES)}${closes}${one(VERBS)}${one(GAPS)}${one(NOTES)}` : `${opens}${one(NAMES)}${one(GAPS)}${one(NOTES)}${closes}${one(VERBS)}`
    return `${one(STARTS)}${label}${one(GAPS)}${one(SIGNS)}${one(GAPS)}${before}${one(LEADS)}${word}${after}${one(TAILS)}`.replaceAll('VALUE', word)
  })
}

export const shownParts = said => (said.match(/swordfish|hunter2x/g) ?? []).length
