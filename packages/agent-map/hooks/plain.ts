import { clip, closingSentences, wordCount } from './text'

const FEWEST_WORDS = 4
const CLOSING_SENTENCES = 6
const ASKS = /\?["')]*$/
const TRAILING_MARK = /[\s.:;,…!]+$/

export const closingQuestion = (answer: string, limit: number): string =>
  clip(closingSentences(answer).slice(-CLOSING_SENTENCES).findLast(sentence => ASKS.test(sentence)) ?? '', limit)

export function openingWords(said: string, most: number): string {
  const words = said.split(/\s+/).filter(Boolean)
  return words.length > most ? `${words.slice(0, most).join(' ').replace(TRAILING_MARK, '')}…` : said
}

export const isFollowUp = (said: string): boolean => wordCount(said) < FEWEST_WORDS
