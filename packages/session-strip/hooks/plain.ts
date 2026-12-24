import { CLOSING_READ, boundedHead, closingPart, redact } from './redact.ts'
import { clip, wordCount } from './text.ts'

const FEWEST_WORDS = 4
const CLOSING_SENTENCES = 6
const OPENING_WORD = /^(?:(?:ok|okay|sure|great|good|perfect|alright|right|now|next|first|then|so|and)\b[,.!:]?\s*)+/i
const INTENT = /^(?:let me|let's|i'll|i will|i'm going to|i am going to|i'm about to|i need to)\s+/i
const FILLER = /^(?:(?:now|also|first|next|then|just|quickly|go ahead and|start by|begin by|try to)\s+)+/i
const UNDER_WAY = /^(?:i'm|i am)\s+(?=[a-z]+ing\b)/i
const ADDRESSED_TO_PERSON = /^(?:know|wait|be|have|stop|do so)\b/i
const PLANNED_PART = /\b(?:i'll|i will|i'm going to|let me|let's)\b/i
const ASKS = /\?["')]*$/
const ENDS_OPEN = /[?:]$/
const TRAILING_MARK = /[\s.:;,…!]+$/
const DOUBLED = new Set(['run', 'get', 'set', 'put', 'cut', 'stop', 'drop', 'plan', 'map', 'scan', 'strip', 'swap', 'trim', 'wrap', 'split', 'commit', 'submit', 'begin', 'ship', 'tag', 'log', 'grep', 'dig'])
const VERBS = new Set([
  ...DOUBLED,
  ...'add apply ask audit build bump call capture change check clean clear clone close collect compare compile confirm connect convert copy count create debug delete deploy describe diagnose diff disable document download draft draw edit enable examine execute explain explore extract fetch fill find finish fix follow format gather generate handle identify implement import improve inspect install investigate launch learn list load locate look make mark measure merge migrate monitor move open organize parse pick prepare print profile prove publish pull push query read rebuild record refactor release reload remove rename render replace report reproduce rerun research reset resolve restore review revise rewrite save search see send show simplify sort start store study summarize switch sync take test time trace translate try tune turn update upgrade upload use validate verify view watch write'.split(' '),
])
const JOINED_VERB = /\b(and|then) ([a-z]+)\b/g
const PURPOSE = /\s(?:to|so|because|since|before|after|that)\s/
const FENCED = /```[\s\S]*?(?:```|$)/g
const MARKUP = /<([a-z][\w-]*)\b[^>]*>[\s\S]*?<\/\1>/gi
const DECORATION = /[*`#>|]+/g
const LIST_MARK = /^\s*(?:[-•]|\d+\.)\s+/
const SPEAKER = /^\s{0,8}(?:(?:me|you|worker)\s{0,8}:\s{0,8})+/i

const undecorated = (said: string): string => said.replace(FENCED, '\n').replace(MARKUP, '\n').replace(DECORATION, '')

function unspoken(said: string): string {
  const named = said.replace(SPEAKER, '')
  return named === said ? said : named.charAt(0).toUpperCase() + named.slice(1)
}

const split = (masked: string): string[] =>
  masked
    .replace(/\u2019/g, "'")
    .split(/\n+|(?<=[.!?])\s+/)
    .map(sentence => unspoken(sentence.replace(LIST_MARK, '').trim()))
    .filter(Boolean)

const hiddenSentences = (said: string): string[] => split(redact(undecorated(said)))

function inBoth(one: string[], other: string[]): string[] {
  const safe = new Set(other)
  return one.filter(sentence => safe.has(sentence))
}

const readSentences = (said: string): string[] => inBoth(hiddenSentences(boundedHead(said)), hiddenSentences(redact(said)))
const lastSentences = (said: string): string[] => inBoth(hiddenSentences(closingPart(said)), split(closingPart(undecorated(said.slice(-CLOSING_READ)))))

const capitalized = (said: string): string => said.charAt(0).toUpperCase() + said.slice(1)
const ended = (said: string): string => (/[.!?…]$/.test(said) ? said : `${said}.`)

function ongoing(verb: string): string {
  if (verb.endsWith('ie')) return `${verb.slice(0, -2)}ying`
  if (/[^eoy]e$/.test(verb)) return `${verb.slice(0, -1)}ing`
  return DOUBLED.has(verb) ? `${verb}${verb.at(-1)}ing` : `${verb}ing`
}

function underWay(phrase: string, isVerbCertain: boolean): string {
  const [first = '', ...others] = phrase.split(' ')
  const verb = first.toLowerCase()
  if (/^[a-z]+ing$/.test(verb) && !VERBS.has(verb)) return isVerbCertain ? capitalized(phrase) : ''
  if (!/^[a-z]+$/.test(verb) || !(isVerbCertain || VERBS.has(verb))) return ''
  const rest = others.join(' ')
  const purpose = PURPOSE.exec(` ${rest}`)?.index ?? rest.length
  const joined = rest.slice(0, purpose).replace(JOINED_VERB, (whole, join: string, next: string) => (VERBS.has(next) ? `${join} ${ongoing(next)}` : whole))
  return capitalized(`${ongoing(verb)} ${joined}${rest.slice(purpose)}`.trim())
}

export const doing = (instruction: string): string => underWay(instruction.replace(TRAILING_MARK, ''), false)

function intentIn(sentence: string): string {
  const body = sentence.replace(OPENING_WORD, '')
  if (ASKS.test(body)) return ''
  if (UNDER_WAY.test(body)) return capitalized(body.replace(UNDER_WAY, '').replace(TRAILING_MARK, ''))
  const isAnnounced = INTENT.test(body)
  const phrase = body.replace(INTENT, '').replace(FILLER, '').replace(TRAILING_MARK, '')
  if (isAnnounced) return ADDRESSED_TO_PERSON.test(phrase) ? '' : underWay(phrase, true)
  const verb = phrase.split(' ')[0]?.toLowerCase() ?? ''
  const isUnderWay = [...VERBS].some(each => ongoing(each) === verb)
  if (isUnderWay) return capitalized(phrase)
  return body === sentence ? '' : doing(phrase)
}

export function intention(said: string, limit: number): string {
  const stated = readSentences(said).map(intentIn).findLast(Boolean)
  return stated ? clip(ended(stated), limit) : ''
}

const isStated = (sentence: string): boolean =>
  !intentIn(sentence) && !PLANNED_PART.test(sentence) && !ENDS_OPEN.test(sentence) && wordCount(sentence) >= FEWEST_WORDS

export const finding = (said: string, limit: number): string => clip(readSentences(said).find(isStated) ?? '', limit)

export function firstSentence(said: string, limit: number): string {
  const all = readSentences(said)
  return clip(all.find(sentence => wordCount(sentence) >= FEWEST_WORDS) ?? all[0] ?? '', limit)
}

export const closingQuestion = (answer: string, limit: number): string =>
  clip(lastSentences(answer).slice(-CLOSING_SENTENCES).findLast(sentence => ASKS.test(sentence)) ?? '', limit)

const COMMAND_NAME = /^\s*\/[\w:.-]+\s*/

export function requestWords(said: string, isCommand: boolean): string {
  if (!isCommand) return said
  const words = said.replace(COMMAND_NAME, '').trim()
  return wordCount(words) >= FEWEST_WORDS ? words : `Run ${said.trim()}`
}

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

const EMPTY_WORDS = new Set(
  'a an the it its this that these those and or to of in on for with how up is are be if into out about find finding found check checking checked make making made build building change changing setup set read reading look looking understand understanding get getting do doing start starting started work working works task tasks thing things stuff job code file files project feature features step steps test testing tests done sure new more some helper helpers'.split(' '),
)

export const isVague = (label: string): boolean => label.toLowerCase().split(/[^\p{L}\p{N}]+/u).every(word => word === '' || EMPTY_WORDS.has(word))

export const specific = (label: string): string => (isVague(label) ? '' : label)
