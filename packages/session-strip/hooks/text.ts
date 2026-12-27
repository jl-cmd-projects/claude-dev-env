import { LONGEST_READ, boundedHead, closingPart, redact } from './redact.ts'

const FENCED = /```[\s\S]*?(?:```|$)/g
const MARKUP = /<([a-z][\w-]*)\b[^>]*>[\s\S]*?<\/\1>/gi
const DECORATION = /[*`#>|]+/g
const DECORATION_BUT_CODE = /[*#>|]+/g
export const CURLY_APOSTROPHE = /\u2019/g
const LIST_MARK = /^\s*(?:[-•]|\d+\.)\s+/
const SPEAKER = /^\s{0,8}(?:(?:me|you|worker)\s{0,8}:\s{0,8})+/i

export function unspoken(said: string): string {
  const named = said.replace(SPEAKER, '')
  return named === said ? said : named.charAt(0).toUpperCase() + named.slice(1)
}

const ASCII_CLEAN_CLIP = /^[\x20-\x7e]*$/
const DOUBLE_SPACE = '  '

export function clip(text: string, limit: number): string {
  if (limit >= 0 && text.length <= limit && !text.startsWith(' ') && !text.endsWith(' ') && !text.includes(DOUBLE_SPACE) && ASCII_CLEAN_CLIP.test(text)) return text
  const points = [...text.replace(/\s+/g, ' ').trim()]
  return points.length > limit ? `${points.slice(0, limit - 1).join('').trimEnd()}…` : points.join('')
}

export const ASKS = /[?？](?=$|[^A-Za-z0-9=&\/#%-])/
const SENTENCE_BREAK = /(?<=[.!?。！？])(?<!\b(?:e\.g|i\.e|vs|etc)\.)\s+/i
const MORE = '(?:any|some)thing (?:else|more)'
const HELP = '(?:help|assist)(?: you)?(?: with)?'
const OFFERS = [
  `(?:is there )?${MORE}(?: (?:that )?(?:i can (?:${HELP}|do(?: for you| to help)?)|you(?:['\u2019]d| would) like(?: me to (?:do|look at|check|${HELP}))?|you (?:want|need)(?: ${HELP})?))?`,
  `(?:would you like|do you (?:need|want)|need|want)(?: me to)?(?: (?:do|${HELP}))? ${MORE}`,
  `can i (?:do|${HELP}) ${MORE}(?: for you)?`,
  `(?:what|how) (?:else )?can i (?:do(?: for you)?|${HELP})`,
]
const OFFER = new RegExp(`^(?:(?:so|and|now|well|ok|okay|great)[, ]+)?(?:${OFFERS.join('|')})(?: today| next| for now| right now)?(?:,? or (?:are we|is that) (?:done|all|it|everything))?\\?+$`, 'i')

export const withoutOffers = (line: string): string => line.split(SENTENCE_BREAK).filter(sentence => !(ASKS.test(sentence) && OFFER.test(sentence))).join(' ')

export const safeLine = (said: string, limit: number): string => clip(unspoken(redact(said)), limit)

const WIDE = /[\u1100-\u115f\u2e80-\ua4cf\uac00-\ud7a3\uf900-\ufaff\ufe30-\ufe6f\uff00-\uff60\u{1f300}-\u{1faff}]/gu
const ASCII_ONLY = /^[\x00-\x7f]*$/

export const cellsOf = (said: string): number => (ASCII_ONLY.test(said) ? said.length : said.length + (said.match(WIDE) ?? []).length)

export function clipCells(said: string, cells: number): string {
  if (cellsOf(said) <= cells) return said
  if (ASCII_ONLY.test(said)) return `${said.slice(0, Math.max(0, cells - 1)).trimEnd()}…`
  let used = 0
  let end = 0
  for (const ch of said) {
    WIDE.lastIndex = 0
    const width = ch.length + (WIDE.test(ch) ? 1 : 0)
    if (used + width >= cells) break
    used += width
    end += ch.length
  }
  return `${said.slice(0, end).trimEnd()}…`
}

export const wordCount = (text: string): number => text.split(/\s+/).filter(Boolean).length

const FEWEST_WORDS = 6

export function clipQuestion(text: string, limit: number): string {
  const whole = text.replace(/\s+/g, ' ').trim()
  if ([...whole].length <= limit) return whole
  const said = whole.split(SENTENCE_BREAK)
  const asked = said.findLastIndex(sentence => ASKS.test(sentence))
  let from = Math.max(0, said.findIndex(sentence => ASKS.test(sentence)))
  while (from > 0 && wordCount(said.slice(from, asked + 1).join(' ')) < FEWEST_WORDS) from -= 1
  const points = [...(asked < 0 ? whole : said.slice(from, asked + 1).join(' '))]
  if (points.length <= limit) return points.join('')
  const room = limit - 2
  const tail = Math.ceil(room * 0.6)
  const start = points.slice(0, room - tail).join('').replace(/\s+\S*$/, '')
  const end = points.slice(-tail).join('').replace(/^\S*\s+/, '')
  return `${start}… ${end}`
}

const undecorated = (said: string, decoration = DECORATION): string => said.replace(FENCED, '\n').replace(MARKUP, '\n').replace(decoration, '')

const sentencesOf = (masked: string): string[] =>
  masked
    .replace(CURLY_APOSTROPHE, "'")
    .split(/\n+|(?<=[.!?])(?<!\b(?:Mr|Mrs|Ms|Dr|St|vs)\.)\s+/)
    .map(sentence => unspoken(sentence.replace(LIST_MARK, '').trim()))
    .filter(Boolean)

const spoken = (said: string, decoration = DECORATION): string[] => sentencesOf(redact(undecorated(said, decoration)))

function inBoth(one: string[], other: string[]): string[] {
  const safe = new Set(other)
  return one.filter(sentence => safe.has(sentence))
}

export const sentences = (said: string): string[] => inBoth(spoken(boundedHead(said)), spoken(redact(said)))
export const sentencesWithCode = (said: string): string[] => inBoth(spoken(boundedHead(said), DECORATION_BUT_CODE), spoken(redact(said), DECORATION_BUT_CODE))
export const closingSentences = (said: string): string[] => inBoth(spoken(closingPart(said)), sentencesOf(closingPart(undecorated(said.slice(-LONGEST_READ)))))
