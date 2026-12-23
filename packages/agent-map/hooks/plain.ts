import { clip, closingSentences, wordCount } from './text'

const FEWEST_WORDS = 4
const CLOSING_SENTENCES = 6
const ASKS = /\?["')]*$/
const TRAILING_MARK = /[\s.:;,…!]+$/
const DOUBLED = new Set(['run', 'get', 'set', 'put', 'cut', 'stop', 'drop', 'plan', 'map', 'scan', 'strip', 'swap', 'trim', 'wrap', 'split', 'commit', 'submit', 'begin', 'ship', 'tag', 'log', 'grep', 'dig'])
const VERBS = new Set([
  ...DOUBLED,
  ...'add apply ask audit build bump call capture change check clean clear clone close collect compare compile confirm connect convert copy count create debug delete deploy describe diagnose diff disable document download draft draw edit enable examine execute explain explore extract fetch fill find finish fix follow format gather generate handle identify implement import improve inspect install investigate launch learn list load locate look make mark measure merge migrate monitor move open organize parse pick prepare print profile prove publish pull push query read rebuild record refactor release reload remove rename render replace report reproduce rerun research reset resolve restore review revise rewrite save search see send show simplify sort start store study summarize switch sync take test time trace translate try tune turn update upgrade upload use validate verify view watch write'.split(' '),
])
const JOINED_VERB = /\b(and|then) ([a-z]+)\b/g
const PURPOSE = /\s(?:to|so|because|since|before|after|that)\s/

const capitalized = (said: string): string => said.charAt(0).toUpperCase() + said.slice(1)

function ongoing(verb: string): string {
  if (verb.endsWith('ie')) return `${verb.slice(0, -2)}ying`
  if (/[^eoy]e$/.test(verb)) return `${verb.slice(0, -1)}ing`
  return DOUBLED.has(verb) ? `${verb}${verb.at(-1)}ing` : `${verb}ing`
}

export function doing(instruction: string): string {
  const [first = '', ...others] = instruction.replace(TRAILING_MARK, '').split(' ')
  const verb = first.toLowerCase()
  if (!VERBS.has(verb)) return ''
  const rest = others.join(' ')
  const purpose = PURPOSE.exec(` ${rest}`)?.index ?? rest.length
  const joined = rest.slice(0, purpose).replace(JOINED_VERB, (whole, join: string, next: string) => (VERBS.has(next) ? `${join} ${ongoing(next)}` : whole))
  return capitalized(`${ongoing(verb)} ${joined}${rest.slice(purpose)}`.trim())
}

export const closingQuestion = (answer: string, limit: number): string =>
  clip(closingSentences(answer).slice(-CLOSING_SENTENCES).findLast(sentence => ASKS.test(sentence)) ?? '', limit)

const PLEASANTRY = /^(?:(?:please|can you|could you|would you|i want you to|i want to|i want|i need you to|i need to|i need|i'd like you to|i'd like to|help me)\s+)+/i
const ARTICLES = new Set(['a', 'an', 'the', 'my', 'our', 'your', 'its', 'this', 'these', 'those', 'just', 'please'])
const CONNECTORS = new Set(['and', 'or', 'to', 'of', 'in', 'on', 'for', 'with', 'by', 'at', 'from', 'as', 'so', 'but', 'then', 'into', 'without', 'because', 'if', 'is', 'are', 'which'])

const FEWEST_KEPT = 2

export function fewWords(said: string, most: number): string {
  const words = said.replace(PLEASANTRY, '').replace(TRAILING_MARK, '').split(/\s+/).filter((word, index, all) => word && (index === all.length - 1 || !ARTICLES.has(word.toLowerCase())))
  const cut = words.slice(0, most)
  const joint = words.length > most ? cut.findLastIndex(word => CONNECTORS.has(word.toLowerCase())) : -1
  const kept = joint >= FEWEST_KEPT ? cut.slice(0, joint) : cut
  while (words.length > most && kept.length > 1 && CONNECTORS.has((kept.at(-1) ?? '').toLowerCase())) kept.pop()
  return capitalized(kept.join(' ').replace(TRAILING_MARK, ''))
}

const TECHNICAL_WORD = /[/\\_$={}<>()[\]]|\w\.\w|^--?\w|[a-z][A-Z]/

export function bigPicture(said: string, most: number): string {
  const words = said.split(/\s+/).filter(Boolean)
  const technicalAt = words.findIndex(word => TECHNICAL_WORD.test(word))
  if (technicalAt === -1) return fewWords(said, most)
  const opening = words.slice(0, technicalAt)
  while (CONNECTORS.has((opening.at(-1) ?? '').toLowerCase()) || ARTICLES.has((opening.at(-1) ?? '').toLowerCase())) opening.pop()
  return opening.length < FEWEST_KEPT ? '' : fewWords(opening.join(' '), most)
}

export function openingWords(said: string, most: number): string {
  const words = said.split(/\s+/).filter(Boolean)
  return words.length > most ? `${words.slice(0, most).join(' ').replace(TRAILING_MARK, '')}…` : said
}

export const isFollowUp = (said: string): boolean => wordCount(said) < FEWEST_WORDS
