import { redact, redactEnd } from './redact'

const FENCED = /```[\s\S]*?(?:```|$)/g
const MARKUP = /<([a-z][\w-]*)\b[^>]*>[\s\S]*?<\/\1>/gi
const DECORATION = /[*`#>|]+/g
const CURLY_APOSTROPHE = /\u2019/g
const LIST_MARK = /^\s*(?:[-•]|\d+\.)\s+/
const EMPTY_LINE = /^(?:exit code \d+|error:?|traceback .*|<\/?\w+>)$/i
const BLAME_LINE = /^(?:\w*(?:error|exception)\b|(?:fatal|failed|error)\b)/i

export function clip(text: string, limit: number): string {
  const points = [...text.replace(/\s+/g, ' ').trim()]
  return points.length > limit ? `${points.slice(0, limit - 1).join('').trimEnd()}…` : points.join('')
}

export const safeLine = (said: unknown, limit: number): string => (typeof said === 'string' ? clip(redact(said), limit) : '')

export function safeLines(said: string, count: number, limit: number): string {
  const lines = redact(said).split('\n').filter(line => line.trim())
  const kept = lines.slice(0, count).map(line => {
    const points = [...line.trimEnd()]
    return points.length > limit ? `${points.slice(0, limit - 1).join('')}…` : points.join('')
  })
  return lines.length > count ? [...kept, `+${lines.length - count} more lines`].join('\n') : kept.join('\n')
}

export const wordCount = (text: string): number => text.split(/\s+/).filter(Boolean).length

const undecorated = (said: string): string => said.replace(FENCED, '\n').replace(MARKUP, '\n').replace(DECORATION, '')

const sentencesOf = (masked: string): string[] =>
  masked
    .replace(CURLY_APOSTROPHE, "'")
    .split(/\n+|(?<=[.!?])\s+/)
    .map(sentence => sentence.replace(LIST_MARK, '').trim())
    .filter(Boolean)

export const sentences = (said: string): string[] => sentencesOf(redact(undecorated(said)))
export const closingSentences = (said: string): string[] => sentencesOf(redactEnd(undecorated(said)))

export function failureReason(said: string, limit: number): string {
  const lines = redactEnd(said).split('\n').map(line => line.trim()).filter(line => line && !EMPTY_LINE.test(line))
  return clip(lines.findLast(line => BLAME_LINE.test(line)) ?? lines[0] ?? '', limit)
}
