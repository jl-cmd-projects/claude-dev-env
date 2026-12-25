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

export function clip(text: string, limit: number): string {
  const points = [...text.replace(/\s+/g, ' ').trim()]
  return points.length > limit ? `${points.slice(0, limit - 1).join('').trimEnd()}…` : points.join('')
}

export const safeLine = (said: string, limit: number): string => clip(unspoken(redact(said)), limit)

export const wordCount = (text: string): number => text.split(/\s+/).filter(Boolean).length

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
