import { redact } from './redact.ts'
import { clip, closingSentences, sentences, wordCount } from './text.ts'

const FEWEST_WORDS = 4
const CLOSING_SENTENCES = 6
const OPENING_WORD = /^(?:(?:ok|okay|sure|great|good|perfect|alright|right|now|next|first|then|so|and)\b[,.!:]?\s*)+/i
const INTENT = /^(?:let me|let's|i'll|i will|i'm going to|i am going to|i'm about to|i need to|(?:i'm|i am)(?= [a-z]+ing\b))\s+/i
const FILLER = /^(?:(?:now|also|first|next|then|just|quickly|go ahead and|start by|begin by|try to|instead|still|of course|(?!(?:apply|reply|rely|supply|multiply|comply)\b)[a-z]+ly)\s+)+/i
const HALT = /^stop\b/i
const PLANNED_PART = /\b(?:i'll|i will|let me|let's|(?:i'm|i am) [a-z]+ing)\b/i
const ASKS = /\?["')]*$/
const ENDS_OPEN = /[?:]$/
const TRAILING_MARK = /[\s.:;,…!]+$/
const DOUBLED = new Set(['run', 'get', 'set', 'put', 'cut', 'stop', 'drop', 'plan', 'map', 'scan', 'strip', 'swap', 'trim', 'wrap', 'split', 'commit', 'submit', 'begin', 'ship', 'tag', 'log', 'grep', 'dig', 'debug', 'format', 'rerun', 'reset', 'skip', 'pin', 'grab', 'stub', 'step', 'spin', 'scrub', 'unwrap', 'flag'])
const VERBS = new Set([
  ...DOUBLED,
  ...'add adjust align analyze append apply ask assign attach audit automate benchmark bisect bring build bump cache call cancel capture change check clean clear clone close collect combine compare compile complete configure confirm connect consolidate continue convert copy correct count cover create define delete deploy describe detect determine diagnose diff disable dispatch document download draft draw dump duplicate edit enable ensure evaluate examine execute expand explain explore expose extend extract fetch fill filter find finish fix flatten follow gather generate group guard handle identify implement import improve include initialize inline insert inspect install integrate introduce investigate invoke isolate join keep kill launch learn link lint list load locate lock look make mark measure merge migrate mock modify monitor move open optimize organize outline override package parse patch pause pick polish port post prepare print process profile propose prove publish pull push query read rebase rebuild record redo reduce refactor release reload remove rename render reorder repair replace report reproduce research resolve restart restore restructure retry return reuse revert review revise rework rewrite save scaffold search see seed send shorten show simplify solve sort spawn squash stage start stash store study summarize switch sync tackle take test tighten time trace translate trigger try tune turn undo uninstall update upgrade upload use validate verify view watch wire write'.split(' '),
])
const OBJECT = '(?:a|an|the|my|our|your|its|this|these|those|it|them|all|each|every|any)\\b'
const COMMAND = new RegExp(`^[a-z]+ ${OBJECT}`, 'i')
const JOINED_VERB = /\b((?:and )?then|and) ([a-z]+)\b/g
const JOINED_NAME = new RegExp(`\\b(?:(?:and )?then|and) ([a-z]+) (?!${OBJECT})`, 'g')
const PURPOSE = /\s(?:to|so|because|since|before|after|that)\s/

const capitalized = (said: string): string => said.charAt(0).toUpperCase() + said.slice(1)
const ended = (said: string): string => (/[.!?…]$/.test(said) ? said : `${said}.`)

function ongoing(verb: string): string {
  if (verb.endsWith('ie')) return `${verb.slice(0, -2)}ying`
  if (/[^eoy]e$/.test(verb)) return `${verb.slice(0, -1)}ing`
  return DOUBLED.has(verb) ? `${verb}${verb.at(-1)}ing` : `${verb}ing`
}

const UNDER_WAY = new Set([...VERBS].map(ongoing))

function underWay(phrase: string): string {
  const [first = '', ...others] = phrase.split(' ')
  const verb = first.toLowerCase()
  if (UNDER_WAY.has(verb)) return capitalized(phrase)
  if (!VERBS.has(verb)) return ''
  const rest = others.join(' ')
  const purpose = PURPOSE.exec(` ${rest}`)?.index ?? rest.length
  const planned = rest.slice(0, purpose)
  const unsure = [...planned.matchAll(JOINED_NAME)].find(([, next = '']) => VERBS.has(next))
  if (unsure) return capitalized(`${ongoing(verb)} ${planned.slice(0, unsure.index)}`.replace(TRAILING_MARK, ''))
  const joined = planned.replace(JOINED_VERB, (whole, join: string, next: string) => (VERBS.has(next) ? `${join} ${ongoing(next)}` : whole))
  return capitalized(`${ongoing(verb)} ${joined}${rest.slice(purpose)}`.trim())
}

export const doing = (instruction: string): string => underWay(redact(instruction).replace(TRAILING_MARK, ''))

function intentIn(sentence: string): string {
  const body = sentence.replace(OPENING_WORD, '')
  if (ASKS.test(body)) return ''
  const isAnnounced = INTENT.test(body)
  const phrase = body.replace(INTENT, '').replace(FILLER, '').replace(TRAILING_MARK, '')
  if (isAnnounced) return HALT.test(phrase) ? '' : underWay(phrase)
  const isUnderWay = UNDER_WAY.has(phrase.split(' ')[0]?.toLowerCase() ?? '')
  const isCommand = body !== sentence && COMMAND.test(phrase)
  return isUnderWay || isCommand ? underWay(phrase) : ''
}

export function intention(said: string, limit: number): string {
  const stated = sentences(said).map(intentIn).findLast(Boolean)
  return stated ? clip(ended(stated), limit) : ''
}

const isStated = (sentence: string): boolean =>
  !intentIn(sentence) && !PLANNED_PART.test(sentence) && !ENDS_OPEN.test(sentence) && wordCount(sentence) >= FEWEST_WORDS

export const finding = (said: string, limit: number): string => clip(sentences(said).find(isStated) ?? '', limit)

export function firstSentence(said: string, limit: number): string {
  const all = sentences(said)
  return clip(all.find(sentence => wordCount(sentence) >= FEWEST_WORDS) ?? all[0] ?? '', limit)
}

export const closingQuestion = (answer: string, limit: number): string =>
  clip(closingSentences(answer).slice(-CLOSING_SENTENCES).findLast(sentence => ASKS.test(sentence)) ?? '', limit)

const COMMAND_NAME = /^\s*\/[\w:.-]+\s*/

export function requestWords(said: string, isCommand: boolean): string {
  const safe = redact(said)
  if (!isCommand) return safe
  const words = safe.replace(COMMAND_NAME, '').trim()
  return wordCount(words) >= FEWEST_WORDS ? words : `Run ${safe.trim()}`
}

const PLEASANTRY = /^(?:(?:please|can you|could you|would you|i want you to|i want to|i want|i need you to|i need to|i need|i'd like you to|i'd like to|help me)\s+)+/i
const ARTICLES = new Set(['a', 'an', 'the', 'my', 'our', 'your', 'its', 'this', 'these', 'those', 'just', 'please'])
const CONNECTORS = new Set(['and', 'or', 'to', 'of', 'in', 'on', 'for', 'with', 'by', 'at', 'from', 'as', 'so', 'but', 'then', 'into', 'without', 'because', 'if', 'is', 'are', 'which'])

const FEWEST_KEPT = 2

export function fewWords(said: string, most: number): string {
  const words = redact(said).replace(PLEASANTRY, '').replace(TRAILING_MARK, '').split(/\s+/).filter((word, index, all) => word && (index === all.length - 1 || !ARTICLES.has(word.toLowerCase())))
  const cut = words.slice(0, most)
  const joint = words.length > most ? cut.findLastIndex(word => CONNECTORS.has(word.toLowerCase())) : -1
  const kept = joint >= FEWEST_KEPT ? cut.slice(0, joint) : cut
  while (words.length > most && kept.length > 1 && CONNECTORS.has((kept.at(-1) ?? '').toLowerCase())) kept.pop()
  return capitalized(kept.join(' ').replace(TRAILING_MARK, ''))
}

const TECHNICAL_WORD = /[/\\_$={}<>()[\]]|\w\.\w|^--?\w|[a-z][A-Z]/

export function bigPicture(said: string, most: number): string {
  const words = redact(said).split(/\s+/).filter(Boolean)
  const technicalAt = words.findIndex(word => TECHNICAL_WORD.test(word))
  if (technicalAt === -1) return fewWords(said, most)
  const opening = words.slice(0, technicalAt)
  while (CONNECTORS.has((opening.at(-1) ?? '').toLowerCase()) || ARTICLES.has((opening.at(-1) ?? '').toLowerCase())) opening.pop()
  return opening.length < FEWEST_KEPT ? '' : fewWords(opening.join(' '), most)
}

export function openingWords(said: string, most: number): string {
  const safe = redact(said)
  const words = safe.split(/\s+/).filter(Boolean)
  return words.length > most ? `${words.slice(0, most).join(' ').replace(TRAILING_MARK, '')}…` : safe
}

export const isFollowUp = (said: string): boolean => wordCount(said) < FEWEST_WORDS

const EMPTY_WORDS = new Set(
  'a an the it its this that these those and or to of in on for with how up is are be if into out about find finding found check checking checked make making made build building change changing setup set read reading look looking understand understanding get getting do doing start starting started work working works task tasks thing things stuff job code file files project feature features step steps test testing tests done sure new more some helper helpers'.split(' '),
)

export const isVague = (label: string): boolean => label.toLowerCase().split(/[^\p{L}\p{N}]+/u).every(word => word === '' || EMPTY_WORDS.has(word))

export const specific = (label: string): string => (isVague(label) ? '' : label)
