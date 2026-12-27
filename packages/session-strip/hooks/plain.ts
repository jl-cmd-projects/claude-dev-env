import { redact } from './redact.ts'
import { CURLY_APOSTROPHE, clip, closingSentences, sentences, sentencesWithCode, withoutOffers, wordCount } from './text.ts'

const FEWEST_WORDS = 4
const CLOSING_SENTENCES = 6
const OPENING_WORD = /^(?:(?:hey|hi|hello|ok|okay|sure|great|good|perfect|alright|right|now|next|first|then|so|and)\b[,.!:]?\s*)+/i
const INTENT = /^(?:let me|let's|i'll|i will|i'm going to|i am going to|i'm about to|i need to|(?:i'm|i am)(?= [a-z]+ing\b))\s+/i
const FILLER = /^(?:(?:now|also|first|next|then|just|quickly|go ahead and|start by|begin by|try to|instead|still|of course|(?!(?:apply|reply|rely|supply|multiply|comply)\b)[a-z]+ly)\s+)+/i
const HALT = /^stop\b/i
const PLANNED_PART = /\b(?:i'll|i will|let me|let's|(?:i'm|i am) [a-z]+ing)\b/i
const ASKS = /\?["')]*$/
const ENDS_OPEN = /[?:]$/
const TRAILING_MARK = /[\s.:;,…!\u2013\u2014-]+$/
const DOUBLED = new Set(['run', 'get', 'set', 'put', 'cut', 'stop', 'drop', 'plan', 'map', 'scan', 'strip', 'swap', 'trim', 'wrap', 'split', 'commit', 'submit', 'begin', 'ship', 'tag', 'log', 'grep', 'dig', 'debug', 'format', 'rerun', 'reset', 'skip', 'pin', 'grab', 'stub', 'step', 'spin', 'scrub', 'unwrap', 'flag'])
const VERBS = new Set([
  ...DOUBLED,
  ...'add adjust align analyze append apply ask assign attach audit automate benchmark bisect bring build bump cache call cancel capture center change check choose clean clear clone close collect combine compare compile complete configure confirm connect consolidate continue convert copy correct count cover create define delete deploy describe design detect determine diagnose diff disable dispatch document download draft draw dump duplicate edit enable ensure evaluate examine execute expand explain explore export expose extend extract fetch fill filter find finish fix flatten follow gather generate group guard handle hide identify implement import improve include increase initialize inline insert inspect install integrate introduce investigate invoke isolate join keep kill launch learn link lint list load locate lock look make mark measure merge migrate mock modify monitor move open optimize organize outline override package parse patch pause pick polish port post prepare print process profile propose prove publish pull push query read rebase rebuild record redesign redo reduce refactor release reload remove rename render reorder repair replace report reproduce research resize resolve restart restore restructure retry return reuse revert review revise rework rewrite save scaffold search see seed send shorten show shrink simplify solve sort spawn speed squash stage start stash store study summarize switch sync tackle take test tighten time trace translate trigger try tune turn undo uninstall update upgrade upload use validate verify view watch wire write'.split(' '),
])
const OBJECT = '(?:a|an|the|my|our|your|its|this|these|those|it|them|all|each|every|any)\\b'
const DETERMINER = new RegExp(`^${OBJECT}`, 'i')
const COMMAND = new RegExp(`^[a-z]+ ${OBJECT}`, 'i')
const JOINED_VERB = /\b((?:and )?then|and) ([a-z]+)\b/g
const JOINED_NAME = new RegExp(`\\b(?:(?:and )?then|and) ([a-z]+) (?!${OBJECT})`, 'g')
const NAMES_FIRST = /^an? [a-z]+ and [a-z]+$| and (?:image|label|link|list|map)$/
const PURPOSE = /\s(?:to|so|because|since|before|after|that)\s/

const capitalized = (said: string): string => said.charAt(0).toUpperCase() + said.slice(1)
const ended = (said: string): string => (/[.!?…]$/.test(said) ? said : `${said}.`)

function ongoing(verb: string): string {
  if (verb.endsWith('ie')) return `${verb.slice(0, -2)}ying`
  if (/[^eoy]e$/.test(verb)) return `${verb.slice(0, -1)}ing`
  return DOUBLED.has(verb) ? `${verb}${verb.at(-1)}ing` : `${verb}ing`
}

const UNDER_WAY = new Set([...VERBS].map(ongoing))
const BASE_OF_ONGOING = new Map([...VERBS].map(verb => [ongoing(verb), verb]))

export const isUnderWay = (said: string): boolean => UNDER_WAY.has(said.split(' ')[0]?.toLowerCase() ?? '')

function underWay(phrase: string): string {
  const [first = '', ...others] = phrase.split(' ')
  const verb = first.toLowerCase()
  if (UNDER_WAY.has(verb)) return capitalized(phrase)
  if (!VERBS.has(verb)) return ''
  const rest = others.join(' ')
  const purpose = PURPOSE.exec(` ${rest}`)?.index ?? rest.length
  const planned = rest.slice(0, purpose)
  const isList = NAMES_FIRST.test(planned) || VERBS.has(/^([a-z]+) and\b/.exec(planned)?.[1] ?? '')
  const unsure = isList ? undefined : [...planned.matchAll(JOINED_NAME)].find(([, next = '']) => VERBS.has(next))
  if (unsure) return capitalized(`${ongoing(verb)} ${planned.slice(0, unsure.index)}`.replace(TRAILING_MARK, ''))
  const joined = isList ? planned : planned.replace(JOINED_VERB, (whole, join: string, next: string) => (VERBS.has(next) ? `${join} ${ongoing(next)}` : whole))
  return capitalized(`${ongoing(verb)} ${joined}${rest.slice(purpose)}`.trim())
}

const THINGS = new Set('action api app balancer banner bar box bug button card column dialog endpoint error event field flag flow form function handler header icon image job key label letter line link list menu message method modal option page panel popup prompt query request row route screen section service setup state switch tab table test tool version view widget'.split(' '))
const NAMES_THINGS = new Set('cancel close copy delete download edit export filter import monitor open print record reset review save search share show sort submit upload view'.split(' '))
const ALSO_NAMES = new Set('cover duplicate kill load mock polish restart'.split(' '))

export function isNamedThing(title: string): boolean {
  const [verb = '', next = ''] = title.toLowerCase().split(/\s+/)
  return !DETERMINER.test(next) && (ALSO_NAMES.has(verb) || (NAMES_THINGS.has(verb) && THINGS.has(next)))
}

export const doing = (instruction: string): string => underWay(redact(instruction).replace(TRAILING_MARK, ''))

function intentIn(sentence: string): string {
  const body = sentence.replace(OPENING_WORD, '')
  if (ASKS.test(body)) return ''
  const isAnnounced = INTENT.test(body)
  const phrase = body.replace(INTENT, '').replace(FILLER, '').replace(TRAILING_MARK, '')
  if (isAnnounced) return HALT.test(phrase) ? '' : underWay(phrase)
  const isCommand = body !== sentence && COMMAND.test(phrase)
  return isUnderWay(phrase) || isCommand ? underWay(phrase) : ''
}

export function intention(said: string, limit: number): string {
  const stated = sentences(said).map(intentIn).findLast(Boolean)
  return stated ? clip(ended(stated), limit) : ''
}

const isStated = (sentence: string): boolean =>
  !intentIn(sentence) && !PLANNED_PART.test(sentence) && !ENDS_OPEN.test(sentence) && wordCount(sentence) >= FEWEST_WORDS

export const finding = (said: string, limit: number): string => clip(sentences(said).find(isStated) ?? '', limit)

export const closingQuestion = (answer: string, limit: number): string =>
  clip(closingSentences(answer).slice(-CLOSING_SENTENCES).map(withoutOffers).findLast(sentence => ASKS.test(sentence)) ?? '', limit)

const COMMAND_NAME = /^\s*\/(?:[\w.-]+:)*([\w.-]+)\s*/

export const isNamedAfterItsWork = (said: string): boolean => {
  const name = COMMAND_NAME.exec(said)?.[1]?.toLowerCase() ?? ''
  return VERBS.has(name) || /-mode$/.test(name)
}

export function requestWords(said: string, isCommand: boolean): string {
  const safe = redact(said)
  if (!isCommand) return safe
  const name = COMMAND_NAME.exec(safe)?.[1]?.toLowerCase() ?? ''
  const words = safe.replace(COMMAND_NAME, '').trim()
  const asked = words && VERBS.has(name) ? `${name} ${words}` : words
  if (!instruction(asked) && instruction(`also ${asked}`)) return `please ${asked}`
  if (asked !== words) return asked
  return wordCount(words) >= FEWEST_WORDS || instruction(words) ? words : `Run ${safe.trim()}`
}

const PLEASANTRY = /^(?:(?:please|also|just|let'?s(?! (?:see|go|wait|talk|try|not)\b)|can you|could you|would you|i want you to|i want to|i want|i need you to|i need to|i need|we need to|go ahead and|i'd like you to|i'd like to|help me),?\s+)+/i
const ASKED_FOR = /^(?:(?:also|just),?\s+)*(?:please|can you|could you|would you|go ahead and|help me|i(?:'d like| need| want) you to)\s/i
const ARTICLES = new Set(['a', 'an', 'the', 'my', 'our', 'your', 'its', 'this', 'these', 'those'])
const DROPPED = new Set([...ARTICLES, 'just', 'please'])
const CONNECTORS = new Set(['and', 'or', 'to', 'of', 'in', 'on', 'for', 'with', 'by', 'at', 'from', 'as', 'so', 'but', 'then', 'into', 'without', 'via', 'because', 'if', 'is', 'are', 'which', 'where', 'when', 'while', 'who', 'how'])

const PREPOSITIONS = new Set(['at', 'by', 'for', 'from', 'in', 'into', 'on', 'to', 'with'])

const FEWEST_KEPT = 2
const HALF_SAID = /^(?:all|any|both|every|never|no|none|not|nothing|\w+n't)$/i

const isJoining = (word = ''): boolean => CONNECTORS.has(word.toLowerCase()) || ARTICLES.has(word.toLowerCase())
const isHanging = (word = ''): boolean => isJoining(word) || SUBCLAUSE.has(word.toLowerCase()) || word.toLowerCase() === 'it'
const isHollow = (words: readonly string[]): boolean => words.every(word => VERBS.has(word.toLowerCase()) || isHanging(word) || isVague(word))

function cutToFit(words: readonly string[], most: number): string {
  if (words.length <= most) return words.join(' ').replace(TRAILING_MARK, '')
  const cut = words.slice(0, most)
  const joint = cut.findLastIndex(word => CONNECTORS.has(word.toLowerCase()))
  const whole = joint >= FEWEST_KEPT ? cut.slice(0, joint) : cut
  const from = whole.findIndex(word => /^from$/i.test(word))
  const isHalfMove = from !== -1 && words.slice(whole.length).some(word => /^to$/i.test(word))
  const kept = isHalfMove ? whole.slice(0, from) : whole
  while (kept.length > 1 && (isHanging(kept.at(-1)) || HALF_SAID.test(kept.at(-1) ?? ''))) kept.pop()
  return isHollow(kept) ? '' : kept.join(' ').replace(TRAILING_MARK, '')
}

const VERSION = /^v?\d+(?:\.\d+)+$/i
const COUNTED = /^[~≈<>]?\d[\d,]*(?:(?:\.\d+)?[km]|[-\u2013]\d+)?\+?$/i
const MEASURE = /^(?:sec(?:ond)?|min(?:ute)?|hour|day|week|month|year|time|ms|px|[kmg]b|pixel|point|percent|am|pm|cent|dollar|euro|pound)s?\W*$/i
const TENS = 'twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety'
const COUNT_NAMES = `two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|(?:${TENS})(?:-\\w+)?|dozens?|hundreds?|thousands?|millions?`
const COUNT_WORD = new RegExp(`^(?:${COUNT_NAMES})$`, 'i')
const ROUGHLY = /^(?:about|around|almost|nearly|roughly|approximately|exactly|over|only)$/i
const AMOUNT_LEFT = /^(?:all|remaining|other|last|next|first|top)$/i
const LINK = /^(?:and|or|to|&)$/i
const NEAR = 4
const YEAR = /^20(?:1[5-9]|[2-4]\d)$/
const WEB_ERROR = /^[45]\d\d (?:(?:and|or) [45]\d\d )?(?:error|page|response)s?\b/i
const NUMBERED = /^(?:iphone|ipad|ios|macos|android|angular|appendix|bug|build|case|chapter|column|day|episode|error|figure|invoice|issue|java|lesson|level|line|milestone|node|option|order|page|paragraph|part|phase|php|port|postgres|python|question|react|release|request|room|round|row|ruby|rule|section|slide|sprint|stage|status|step|table|task|ticket|unit|version|vue|week|windows)s?$/i
const PROPER_NAME = /^\p{Lu}[\p{L}\d]+$/u

const isVerb = (word = ''): boolean => VERBS.has(word.toLowerCase()) || isUnderWay(word)

const isNumber = (word = ''): boolean => COUNTED.test(word) || COUNT_WORD.test(word)

function countsMany(words: readonly string[]): boolean {
  const end = words.findIndex(isJoining)
  return words.slice(0, end === -1 ? NEAR : Math.min(end, NEAR)).some(word => /(?:[^su]s|people|children)\W*$/i.test(word))
}

function isNamed(words: readonly string[], index: number): boolean {
  const before = words[index - 1] ?? ''
  if (LINK.test(before) && isNumber(words[index - 2])) return isNamed(words, index - 2)
  return (NUMBERED.test(before) && !(index === 1 && /^order$/i.test(before))) || (index > 1 && PROPER_NAME.test(before) && !isVerb(before) && !DETERMINER.test(before) && !AMOUNT_LEFT.test(before))
}

function isValue(words: readonly string[], index: number): boolean {
  const [word = '', next = ''] = words.slice(index)
  const isSetting = /^(?:to|at|from)$/i.test(words[index - 1] ?? '') && (!isNumber(words[index - 2]) || /^from$/i.test(words[index - 3] ?? '')) && (next === '' || (isJoining(next) && !LINK.test(next)) || isNumber(words[index + 2]) && /^from$/i.test(words[index - 1] ?? '') && /^to$/i.test(next))
  return isSetting || MEASURE.test(next) || YEAR.test(word) || WEB_ERROR.test(words.slice(index, index + 4).join(' ')) || isNamed(words, index)
}

function isCount(words: readonly string[], index: number): boolean {
  const word = words[index] ?? ''
  const before = words[index - 1] ?? ''
  if (/^(?:1|one)$/i.test(word) && (DETERMINER.test(before) || isVerb(before)) && !isValue(words, index)) return index < words.length - 1 && !isJoining(words[index + 1])
  if (!isNumber(word) || isValue(words, index)) return false
  if (index === words.length - 1) return AMOUNT_LEFT.test(before) || (LINK.test(before) && isCount(words, index - 2))
  return COUNTED.test(word) || words[index + 1] === 'of' || countsMany(words.slice(index + 1))
}

function isAmount(words: readonly string[], index: number): boolean {
  const word = words[index] ?? ''
  const isAfter = isCount(words, index - 1)
  const isBefore = isCount(words, index + 1)
  return isCount(words, index) || (word === 'of' && isAfter) || (ROUGHLY.test(word) && isBefore) || (LINK.test(word) && isAfter && isBefore)
}

const uncounted = (words: readonly string[]): string[] => words.filter((_, index) => !isAmount(words, index))
const rawWords = (said: string): string[] => said.replace(PLEASANTRY, '').replace(TRAILING_MARK, '').split(/\s+/)
const isSmall = (word: string, index: number, all: readonly string[]): boolean => word === '' || (index < all.length - 1 && DROPPED.has(word.toLowerCase()))
const fewWordsOf = (said: string, most: number): string => capitalized(cutToFit(rawWords(said).filter((word, index, all) => !isSmall(word, index, all) && !isAmount(all, index)), most))
export const fewWords = (said: string, most: number): string => fewWordsOf(redact(said), most)

const BRAND = /^(?:i(?:Phone|Pad|OS|Cloud|Message)|macOS|GitHub|GitLab|YouTube|LinkedIn|PayPal|WhatsApp|TikTok|OpenAI|JavaScript|TypeScript|PowerPoint)s?(?![\w/\\-]|\.\w)/
const COMMAND_TOOL = /^(?:.*`.*|["'“(]*(?:aws|bash|brew|bun|cargo|chmod|curl|docker|docker-compose|eslint|gcloud|gh|git|gradle|grep|helm|jest|kubectl|mkdir|mvn|mypy|npm|npx|pip3?|pnpm|poetry|pytest|python3?|rm|rsync|ruff|sed|ssh|sudo|terraform|tsc|uv|vitest|yarn)["'”).,;:!]*)$/
const NAMED_FILE = /^["'“(]*(?:(?:[Bb]rew|[Cc]addy|[Dd]ocker|[Gg]em|[Jj]enkins|[Mm]ake|[Pp]ip|[Pp]roc|[Rr]ake|[Vv]agrant)file|README|CHANGELOG|LICENSE)["'”).,;:!]*$/
const RUNS = /^(?:run|rerun|execute|invoke|running|executing|invoking)$/i
const RUNNABLE = /^(?:audits?|benchmarks?|campaigns?|checks?|demos?|evals?|experiments?|jobs?|migrations?|models?|payroll|reports?|reviews?|scripts?|suites?|surveys?|tests)\W*$/i
const COUNT = new RegExp(`(?:[,;:(]|\\bout of|\\s[-\\u2013\\u2014]{1,2})\\s+~?(?:\\d[\\d,]*|${COUNT_NAMES})(?![\\p{L}\\p{N}])|(?<![\\p{L}\\p{N}])(?:\\d+|${COUNT_NAMES})\\s*(?:(?:out )?of|/)\\s*(?:(?:the|my|our|your|these|those)\\s+)?(?:\\d+|${COUNT_NAMES})(?![\\p{L}\\p{N}])`, 'iu')
const TECHNICAL_WORD = /[/\\_$={}<>()[\]]|[\p{L}\p{N}]\.[\p{L}\p{N}]|^\.\p{L}|^--?\w|\p{Ll}\p{Lu}/u

const ALL_BUT = /\b(?:all|any|every\w*)(?: \w+)? (?:but|except)\b/i
const SWEEPING = /\b(?:all|any|every\w*|each|clear|delete|deleting|drop|erase|purge|remove|removing|wipe)\b/i
const LIMITED = /\b(?:but|except|excluding|besides|unless|not|never|keep|only|other than|apart from)\b|n't\b/i
const CONDITION = /\b(?:if|when|unless|after|before|until)\b/i
const HARMLESS = new Set('add analyze audit build check create debug describe design diagnose document draft edit evaluate examine explain explore find fix gather identify improve inspect investigate learn list look optimize outline plan polish proofread read rebuild redesign refactor repair research review search show study summarize test tidy trace translate update validate verify view write rewrite'.split(' '))
const HARMLESS_UNDER_WAY = new Set([...HARMLESS].map(ongoing))
const SECRET = String.raw`\b(?:pass(?:word|code|phrase)|pin|pwd?|ssn|(?:recovery|seed) phrase|api ?key|(?:access|encryption|license|private|secret) key|secret|token|cred|credential|passkey|psk)s?\b`
const SECRETS = [
  new RegExp(String.raw`${SECRET}.*\b(?:to|as|is|with)\s+(?:\S*\d\S*|\S+\W*$)`, 'i'),
  new RegExp(String.raw`${SECRET} (?!(?:and|as|at|before|box|bug|change|check|email|error|expiry|field|flow|for|form|hint|in|input|is|length|limit|link|manager|of|on|or|page|policy|prompt|refresh|reset|rotation|rules?|screen|settings?|strength|tests?|to|validation|when|with|without)\b)\S`, 'i'),
  new RegExp(String.raw`^(?:chang(?:e|ing)|mak(?:e|ing)|reset(?:ting)?|rotat(?:e|ing)|set(?:ting)?|updat(?:e|ing)|us(?:e|ing))\b.*${SECRET}.*\b(?:to|as|is|it) \S`, 'i'),
  new RegExp(String.raw`^(?=.*${SECRET}).*\b(?:use|using|make it|making it|set it) \S`, 'i'),
  /\b(?:account|card|code|cvv)\b.*\b\d{3,}\b/i,
]
const RESIZING = /^(?:chang|cut|decreas|grow|increas|limit|lower|rais|reduc|resiz|shrink)/i
const HIDDEN_SECRET = new RegExp(String.raw`(${SECRET}):? \[hidden\]`, 'gi')
const NOT_CHOSEN_BY = /^(?:about|all|almost|and|another|around|first|last|latest|nearly|new|next|old|or|other|remaining|roughly|to|top)$/i
const TURNING = /\b(?:not|never|no|none|nobody|nothing|cannot|only|unless|until|without|except|excluding|besides|(?:other|apart|less|fewer|more) (?:than|from)|at most|up to|or (?:fewer|less|more)|(?:above|below|over|under) \d+|instead of|keep(?:ing)?\b.* from|zero|0|stop(?:ping)?|avoid(?:ing)?|prevent(?:ing)?)\b|n['\u2019]t\b|^block(?:ing)?\b/i
const AT_LEAST = /\b(?:up to|at least|at most|(?:more|less|fewer) than)\s+(?=~?\d)/gi
const TOOL_USE = /^(?:run|rerun|execute|invoke|running|with|via|using)$/i

function isToolCall(words: readonly string[], index: number): boolean {
  const [word = '', next = ''] = words.slice(index)
  if (/^(?:go|make|node)$/.test(word) && TOOL_USE.test(words[index - 1] ?? '')) return true
  return (/^go$/i.test(word) && /^(?:build|fmt|generate|mod|run|test|vet)\b/.test(next)) || (index === 0 && /^mak(?:e|ing) (?:all|build|check|clean|install|lint|test)$/i.test(words.join(' ')))
}

function isBareCommand([verb = '', next = '', ...others]: readonly string[]): boolean {
  return RUNS.test(verb) && next !== '' && !DETERMINER.test(next) && ![next, ...others].some(word => RUNNABLE.test(word))
}

function untechnical(safe: string, raw: string): string[] {
  const words = (safe.replace(AT_LEAST, '').split(COUNT)[0] ?? '').split(/\s+/).filter(Boolean)
  if (COUNT.test(raw) && words.length < FEWEST_KEPT && isVerb(words[0])) return []
  if (ALL_BUT.test(raw) || isBareCommand(words) || !words.some(word => /\p{L}/u.test(word))) return []
  const technicalAt = words.findIndex((word, index) => isToolCall(words, index) || COMMAND_TOOL.test(word) || NAMED_FILE.test(word) || (TECHNICAL_WORD.test(word) && !BRAND.test(word) && !VERSION.test(word)))
  if (SECRETS.some(rule => rule.test(unopened(raw).replace(HIDDEN_SECRET, '$1'))) || (technicalAt !== -1 && SWEEPING.test(raw))) return []
  if (technicalAt === -1) return COUNT.test(raw) && isHanging(words.at(-1)) ? [] : words
  const opening = words.slice(0, technicalAt).filter((_, index) => !isAmount(words, index))
  while (isHanging(opening.at(-1)) || HALF_SAID.test(opening.at(-1) ?? '')) opening.pop()
  return opening.length < FEWEST_KEPT || isHollow(opening) ? [] : opening
}

export function plainOnly(said: string): string {
  const safe = redact(said)
  const words = safe.split(/\s+/).filter(Boolean)
  const isPlain = untechnical(safe, said).join(' ') === words.join(' ') && uncounted(words).length === words.length
  return isPlain ? safe : ''
}

export function plainOrBigPicture(said: string): string {
  if (!said) return ''
  const safe = redact(said)
  const words = safe.split(/\s+/).filter(Boolean)
  if (untechnical(safe, said).join(' ') === words.join(' ') && uncounted(words).length === words.length) return safe
  const title = said.replace(PLACE_IN_PLAN, '')
  const safeTitle = title === said ? safe : redact(title)
  const short = fewWordsOf(untechnical(safeTitle, title).join(' '), Number.POSITIVE_INFINITY)
  return short && !isWider(safeTitle, title, short) ? short : ''
}

export const PLACE_IN_PLAN = /^\s*(?:(?:step|phase|part|stage|task)\s+\d+(?:\s*(?:of|\/)\s*\d+)?\s*(?:[:.)\u2013\u2014-]\s*|$)|\d+[.)]\s+)/i

function isTurned(safeSaid: string, safeShort: string, rawSaid: string): boolean {
  if (!TURNING.test(rawSaid)) return false
  const kept = (words: string): string[] => rawWords(words).filter((word, index, all) => !isSmall(word, index, all))
  const all = kept(safeSaid)
  const { length } = kept(safeShort)
  return length < all.length && !(/^fix(?:ing)?$/i.test(all[0] ?? '') && /^(?:not|\w+n['\u2019]t)$/i.test(all[length] ?? '') && !TURNING.test(safeShort))
}

const unopened = (said: string): string => said.trim().replace(PAST_NUDGE, '').replace(OPENING_WORD, '')

function dropsNeededCount(words: readonly string[], short: string, harmless: boolean): boolean {
  let kept: Set<string> | undefined
  return words.some((word, index) => {
    if (!isCount(words, index)) return false
    const before = words[index - 1] ?? ''
    if (index === 1 || DETERMINER.test(before) || isAmount(words, index - 1) || (harmless && NOT_CHOSEN_BY.test(before) && !RESIZING.test(words[0] ?? ''))) return false
    kept ??= new Set(short.toLowerCase().split(/\s+/))
    return !kept.has(word.toLowerCase()) && kept.has((words[index + 1] ?? '').toLowerCase())
  })
}

export function losesMeaning(whole: string, short: string): boolean {
  const opened = unopened(whole)
  const safeOpened = redact(opened)
  const openWords = rawWords(safeOpened)
  const verb = (openWords[0] ?? '').toLowerCase()
  const harmless = (HARMLESS.has(verb) || HARMLESS_UNDER_WAY.has(verb)) && !/\b(?:all|any|every\w*|each)\b/i.test(whole)
  if (dropsNeededCount(openWords, short, harmless)) return true
  const safeShort = redact(short)
  const count = (words: readonly string[]): number => words.filter((word, index, all) => /[\p{L}\p{N}]/u.test(word) && !word.includes('[hidden]') && !isSmall(word, index, all) && !isAmount(all, index)).length
  return count(rawWords(safeShort)) < count(openWords) && (!harmless || (TURNING.test(whole) && isTurned(opened === whole ? safeOpened : redact(whole), safeShort, whole)) || LIMITED.test(whole) || (CONDITION.test(whole) && !CONDITION.test(short)) || !/\s/.test(short))
}

const isWider = (safeSaid: string, rawSaid: string, safeShort: string): boolean => isTurned(safeSaid, safeShort, rawSaid) || (SWEEPING.test(rawSaid) && LIMITED.test(rawSaid) && !LIMITED.test(safeShort))

export function bigPicture(said: string, most: number): string {
  if (!said) return ''
  const title = said.replace(PLACE_IN_PLAN, '')
  const safe = redact(title)
  const short = fewWordsOf(untechnical(safe, title).join(' '), most)
  return short && !isWider(safe, title, short) ? short : ''
}

const REFERRING = String.raw`(?:(?:\d+|[a-z]|again|all|as|at|been|current|detail|doing|earlier|first|five|four|from|going|here|in|it|jobs?|later|last|left|list|more|my|next|of|off|on|once|ones?|other|our|parts?|phases?|plan|planned|please|previous|remaining|rest|same|second|started|steps?|stopped|tasks?|that|the|them|then|there|things?|third|this|three|time|to|today|tomorrow(?: morning)?|tonight|two|was|we|were|what|where|which|with|work|working|you|your)(?![\w'-]))`
const CLAUSE = String.raw`(?:(?!\b(?:then|and|also)\b)(?:[^,;:.!?\n]|[.:](?=\S)))+`
const READY = String.raw`(?:you(?: can|(?: are|'re) (?:able|done|free|ready))|ready|done|possible|(?:it|that|they|the \w+) (?:(?:are|is) \w+|fails?|finish(?:es)?|lands?|pass(?:es)?|works?))`
const LEFT_WORK = String.raw`(?:${REFERRING}(?: ${REFERRING})*|until ${CLAUSE}|(?:after|as soon as|if|once|when) ${READY})`
const CARRY_ON = `^(?:please )?(?:(?:continue|proceed|carry on|go on|keep (?:going|working|at it)|try|pick (?:(?:it|this|that) (?:back )?)?up|start|resume|retry|redo|complete|finish(?: up)?)(?: ${LEFT_WORK})?|copy that(?:, thanks)?)`
const NUDGE = new RegExp(`${CARRY_ON}[.!]*$`, 'i')
const PAST_NUDGE = new RegExp(String.raw`${CARRY_ON}(?:[.,;!]+\s+|\s+(?=(?:then|and|also)\b))(?:(?:then|and|also|now)\s+)*`, 'i')

const EMPTY_WORDS = new Set(
  'a an the it its this that these those and or to of in on for with how up is are be if into out about find finding found check checking checked make making made build building change changing setup set read reading look looking understand understanding get getting do doing start starting started work working works task tasks thing things stuff job code file files project feature features step steps test testing tests done sure new more some helper helpers'.split(' '),
)

export const isVague = (label: string): boolean => label.toLowerCase().split(/[^\p{L}\p{N}]+/u).every(word => word === '' || EMPTY_WORDS.has(word))

export const specificWords = (label: string): string[] => label.toLowerCase().split(/[^\p{L}\p{N}]+/u).filter(word => word && !isJoining(word)).map(word => word.replace(/(?<=\p{L}{2}[^s])s$/u, ''))

export const specific = (label: string): string => (isVague(label) ? '' : label)

const SMALL_TALK = /^(?:\S+ enough|clean work|close (?:call|but)|plan [b-z]|(?:keep|stop) \w+ing\W*$|(?:keep|take|try) (?:both|either)\b|(?:choose|pick|take|try|use|check) (?:option|number|(?:a|the) (?:first|second|third|last|other|next|better|same)(?: one| option| way| approach)?|another (?:one|option|way|approach))\W*$|follow (?:the|your) plan|verify first|take care|keep (?:the|your) (?:answers?|repl(?:y|ies)|summary|response) |stop (?:asking|doing|saying|talking|telling|what)|pause (?:for|here|now)|check in|drop (?:it|that|this)|get some (?:rest|sleep)|make it so|save your|use your|(?:follow|read) (?:my (?:last|previous|earlier|instructions|message|note)|the (?:last|previous|earlier) (?:message|note)|the message above)|(?:look|read) (?:at (?:it|that|this)$|what )|take (?:a )?(?:quick |closer )?look(?: at (?:it|that|this))?\W*$|(?:keep|call|ask|update) (?:me|us)|(?:check|get|report) back|see|call it|take it easy|take (?:a|your|some)(?: \w+)? ?(?:break|rest|moment|minute|second|time))\b/i
const SENTENCE_END = /(?<!\b(?:Mr|Mrs|Ms|Dr|St|vs))[;:.!?\u2013\u2014]+(?:\s|$)|\s-\s|\n/
const SUBCLAUSE = new Set('that which who if whether how why what when where while because so until'.split(' '))
const ALSO_NOUNS = new Set('center install sort audit benchmark build cache capture change check clean clear close commit complete copy debug deploy design diff dispatch document download draft draw export filter fix format guard import increase launch lint link list lock log map merge move open order overhaul override package patch pause pin plan post print process profile publish pull push query read record release reload report research return review run scan search seed send ship spawn speed split squash stage start stash step stop store study swap switch sync tag test time trigger turn update upgrade upload use view watch'.split(' '))
const HAPPENS = /^\S+ (?:\S+ ){0,2}?(?:(?:\S*[^\Wsu]s(?! (?:and|by|for|from|into|of|or|to|with)\b)|came|gave|got|hung|ran|took|went) \S|(?:conflict|error|failure)s? (?:again|at|in|on)\b)/i
const PRONOUN_OBJECT = /^\S+ (?:\S+ed )?(?:yourself|it|them|(?:this|that|these|those)(?= (?:and|at|by|for|in|last|later|now|on|once|over|then|to|up|when|with)\b|\W*$))(?!\S)/i
const STILL = /^(?:still|already)$/
const GOES_ON = /^(?:continue|keep|start|resume)$/
const HEDGES = new Set(['already', 'is', 'not', 'now', 'still'])
const FOUND_STATE = new Set('attached broken complete confirmed failing green red stuck blocked rejected ready merged pending slow missing done finished completed approved working passing offline down live late dead blank gone wrong small found fixed greyed successful'.split(' '))
const BRINGS_ABOUT = new Set(['get', 'keep', 'leave', 'make', 'turn'])
const PROVES = new Set(['make', 'check', 'ensure', 'confirm', 'verify', 'sure', 'see'])
const SPEAKERS = new Set(['i', 'you', 'we', 'he', 'she', 'they'])
const STATE_WORDS = new Set(
  "i you we he she they is are am was were isn't aren't wasn't weren't has have had does did doesn't don't didn't fails failed passes passed works worked breaks broke looks looked seems seemed went got will won't can cannot can't would should could".split(' '),
)
const CHAT_OBJECTS = new Set('above again ahead back below going fine good great here him her me now over please sense harder better faster shorter longer there us waiting well them'.split(' '))

export function isStatement(said: string): boolean {
  const words = said.replace(CURLY_APOSTROPHE, "'").toLowerCase().split(/[\s,]+/).filter(Boolean)
  const isDescribing = (word: string, index: number): boolean => SPEAKERS.has(word) && ARTICLES.has(words[1] ?? '') && !STATE_WORDS.has(words[index + 1] ?? word)
  if (PROVES.has(words[0] ?? '') && !STATE_WORDS.has(words[1] ?? '')) return false
  const clauseAt = words.findIndex((word, index) => SUBCLAUSE.has(word) || isDescribing(word, index) || (word === 'it' && PROVES.has(words[index - 1] ?? '')))
  return words.slice(0, clauseAt === -1 ? words.length : clauseAt).some((word, index) => STATE_WORDS.has(word) && !ARTICLES.has(words[index - 1] ?? ''))
}

function isReport(said: string): boolean {
  const [subject = '', ...words] = (said.toLowerCase().split(/[,;:.!?]\s/)[0] ?? '').replace(/\W+$/, '').split(/\s+/).filter(Boolean)
  const stateAt = words.findIndex((word, index) => FOUND_STATE.has(word) && (index === words.length - 1 || isJoining(words[index + 1]) || /ly$/.test(words[index + 1] ?? '') || CHAT_OBJECTS.has(words[index + 1] ?? '')))
  const before = words.slice(0, Math.max(0, stateAt))
  if (GOES_ON.test(subject)) return false
  const isSubject = (!said.includes(',') && before.every(word => HEDGES.has(word))) || (!before.some(isJoining) && (ALSO_NOUNS.has(subject) || (before.length > 0 && !BRINGS_ABOUT.has(subject))))
  return STILL.test(words[0] ?? '') || (stateAt !== -1 && isSubject)
}

export const isNews = (said: string): boolean => NUDGE.test(said) || isReport(said)

const FOR_ME = /^((?:build|compile|create|design|draft|draw|find|generate|make|prepare|write) )(?:me|us) (?=(?:a|an|some|the)\b)(?!an? (?:\w+ )?(?:admin|administrator|editor|member|moderator|owner|user)\b)/i

type Order = { asked: string; object: readonly string[]; isClear: boolean }

function orderIn(said: string): Order | null {
  const opening = redact(said).replace(CURLY_APOSTROPHE, "'").trim().replace(PAST_NUDGE, '').split(SENTENCE_END)[0] ?? ''
  const body = opening.replace(OPENING_WORD, '')
  const [head = '', ...others] = body.replace(PLEASANTRY, '').split(/,\s/)
  const asked = (isStatement(others.join(', ')) ? head : [head, ...others].join(', ')).replace(FOR_ME, '$1')
  const [verb = '', ...object] = asked.split(/\s+/).filter(Boolean)
  const isPolite = PLEASANTRY.test(body)
  const isTold = !ASKED_FOR.test(body) && ALSO_NOUNS.has(verb.toLowerCase()) && !DETERMINER.test(object[0] ?? '') && HAPPENS.test(asked)
  const isOrder = !isTold && !PRONOUN_OBJECT.test(asked) && VERBS.has(verb.toLowerCase()) && !SMALL_TALK.test(asked) && !isNews(asked) && !isStatement(asked)
  const isVerb = !ALSO_NOUNS.has(verb.toLowerCase()) || isPolite || DETERMINER.test(object[0] ?? '') || /^search for /i.test(asked)
  return isOrder ? { asked, object, isClear: isVerb && (body === opening || isPolite || COMMAND.test(asked)) } : null
}

const instructionOf = (order: Order | null): string =>
  order?.isClear && order.object[0] !== 'again' && !isVague(order.object.filter(word => !CHAT_OBJECTS.has(word.toLowerCase())).join(' ')) ? order.asked : ''
export const instruction = (said: string): string => instructionOf(orderIn(said))

function startsWorkOf(order: Order | null): boolean {
  if (instructionOf(order)) return true
  const { asked, object } = order ?? { asked: '', object: [] }
  const [next = '', ...others] = object.map(word => word.toLowerCase().replace(/\W+$/, ''))
  const thing = PREPOSITIONS.has(next) ? (others[0] ?? '') : next
  const isNounPair = object.length === 1 && ALSO_NOUNS.has(asked.split(/\s/)[0]?.toLowerCase() ?? '') && !/[^s]s$/.test(next)
  return thing !== '' && !isNounPair && !CONNECTORS.has(thing) && !CHAT_OBJECTS.has(thing)
}

export const isNudge = (said: string): boolean => NUDGE.test(said.trim())

const SAME_WORK = new Set('a all and another any approach best both change changes closer code commit deeper different done else first fix fixes further idea implementation into it last look main merge more my next on one option our out plan please push second something start started step steps that the them these thing things this those to try two up way why work your'.split(' '))

function isSameWork(said: string): boolean {
  const [verb = '', ...object] = said.toLowerCase().split(/[^\p{L}\p{N}]+/u).filter(Boolean)
  return /^(?:continue|resume)$/.test(verb) || object.every(word => SAME_WORK.has(word) || /^\d+$/.test(word))
}

export const isLong = (said: string): boolean => wordCount(said) >= FEWEST_WORDS

export const isFollowUp = (said: string): boolean => isNudge(said) || (!isLong(said) && (!startsWorkOf(orderIn(said)) || isSameWork(said)))

const COURTESY = /^(?:cheers|go|good (?:afternoon|evening|morning)|great|hello|hey|hi|many thanks|ok|okay|perfect|sure|thank you|thanks|yep|yes)(?:[ ,]+(?:a lot|again|all|claude|everyone|good|great|in advance|ok|perfect|please|so much|sure|team|thank you|thanks|there|very much|yes))*[.!, ]*$/i

export const isGoAhead = (said: string): boolean => isNudge(said) || COURTESY.test(said.trim())

export function isUnclearAsk(said: string, wanted: string): boolean {
  const others = sentencesWithCode(said).filter(sentence => !isGoAhead(sentence))
  return !isPlainOrder(wanted) || others.length > 1 || (others.length === 1 && !others[0]!.startsWith(wanted.replace(/\u2026$/, '')))
}

const POLITE = /^(?:please|(?:can|could) you|i(?:'d like| want| need) you to|let's|go ahead and|now)\s+/i
const ASKS_WHETHER = /^(?:please\s+)?(?:can|could) you\b/i
const DEFINITE = /^(?:the|this|these|those|my|our)$/i
const POINTS_AT = /^(?:a|all|an|another|each|every|my|our|the|these|this|those)$/i
const OFTEN_ASKED = new Set('add build change clean create delete fix improve make move rebuild redesign refactor remove rename replace rewrite update write'.split(' '))
const HOLDS_VALUES = new Set('change connect log reset set sign'.split(' '))
const ONE_WORD_VALUE = /\b(?:as|is|to|with)\s+\S+$/i
const HAPPENED = /\s(?:\w+[^\Ws]s|\w+ed)\s(?:a|an|her|his|its?|my|our|the|their|them|this)\b/i
const BREAKS_OFF = /[,;:()[\]"\u201c\u201d\u2013\u2014\u2026?]|\s-+\s|\.{2}/
const HOLDS_BACK = /\b(?:after|before|called|first|if|just|later|named|never|next|not|once|only|or|someday|then|till|tomorrow|unless|until|wait|when|two|three|four|five|six|seven|eight|nine|ten|without|worth|\w+n't)\b/i
const TALKS = new Set('ask be call cut explain get give keep let remember say show skip talk tell use'.split(' '))
const ABOUT_SECRETS = new RegExp(String.raw`${SECRET}|\b(?:codes?|keys?|pass|phrases?|login|security|social security)\b`, 'i')
const SECRET_PART = /\b(?:login|password) (?:bug|button|field|form|page|policy|reset|rules|screen)\b/i
const NOT_A_VALUE = /\b(?:as|to|with)\b.*\d|\d.*\bas\b/i

function isPlainOrder(goal: string): boolean {
  const said = goal.replace(CURLY_APOSTROPHE, "'").trim()
  const isQuestion = ASKS_WHETHER.test(said)
  let order = said.replace(isQuestion ? /[?.!\s]+$/ : /[.!\s]+$/, '')
  while (POLITE.test(order)) order = order.replace(POLITE, '')
  const words = order.split(/\s+/)
  const [verb = '', object = ''] = words
  const isKnown = VERBS.has(verb.toLowerCase()) && !TALKS.has(verb.toLowerCase()) && !HOLDS_VALUES.has(verb.toLowerCase()) && POINTS_AT.test(object) && (!isQuestion || (OFTEN_ASKED.has(verb.toLowerCase()) && DEFINITE.test(object)))
  const isWhole = !BREAKS_OFF.test(order) && !HOLDS_BACK.test(order) && !HAPPENED.test(order)
  const isSafe = !ONE_WORD_VALUE.test(order) && (!ABOUT_SECRETS.test(order) || (SECRET_PART.test(order) && !NOT_A_VALUE.test(order)))
  const isJoinSound = words.every((word, index) => {
    const after = (words[index + 1] ?? '').toLowerCase()
    const then = (words[index + 2] ?? '').toLowerCase()
    return !/^and$/i.test(word) || (index > 1 && VERBS.has((words[index - 1] ?? '').toLowerCase()) ? false : VERBS.has(after)) || then === '' || PREPOSITIONS.has(then)
  })
  const isCountSound = words.every((word, index) => !/\d/.test(word) || YEAR.test(word) || (DEFINITE.test(words[index - 1] ?? '') && index + 1 < words.length && !PREPOSITIONS.has(words[index + 1]!.toLowerCase())))
  return isKnown && isWhole && isSafe && isJoinSound && isCountSound
}

export function wantedSentence(said: string, limit: number): string {
  const all = sentencesWithCode(said)
  const questionAt = all.findIndex(sentence => isLong(sentence) && ASKS.test(sentence))
  const own = questionAt === -1 ? all : all.slice(0, questionAt + 1)
  const longAt = own.findIndex(sentence => isLong(sentence) && !isNudge(sentence))
  const opening = longAt === -1 ? own : own.slice(0, longAt)
  const orders = new Map<string, Order | null>()
  const orderOf = (sentence: string): Order | null => (orders.has(sentence) ? orders.get(sentence)! : orders.set(sentence, orderIn(sentence)).get(sentence)!)
  const isNewWork = (sentence: string): boolean => !isNudge(sentence) && startsWorkOf(orderOf(sentence)) && (isLong(sentence) || !isSameWork(sentence))
  const wanted = own.find(sentence => isLong(sentence) && instructionOf(orderOf(sentence))) ?? opening.find(sentence => isNewWork(sentence) && instructionOf(orderOf(sentence))) ?? opening.find(isNewWork) ?? own.find(sentence => isLong(sentence) && !isNudge(sentence)) ?? own.find(isLong) ?? own[0]
  return clip(wanted ?? '', limit)
}

export function shortRequest(said: string, most: number): string {
  const asked = instruction(said)
  if (!asked) return ''
  const safe = redact(asked)
  const words = uncounted(untechnical(safe, asked))
  const whole = words.join(' ')
  return [cutToFit(words, most), whole].find(short => short && !isWider(safe, asked, short) && !losesMeaning(said, short)) ?? ''
}

function phraseWords(said: string): string[] {
  const words = said.replace(PLACE_IN_PLAN, '').toLowerCase().split(/[^\p{L}\p{N}]+/u).filter(Boolean)
  const kept = words.filter(word => !ARTICLES.has(word))
  return (kept.length > 0 ? kept : words).map(word => BASE_OF_ONGOING.get(word) ?? word)
}

export function samePhrase(left: string, right: string): boolean {
  const a = phraseWords(left)
  const b = phraseWords(right)
  return a.length > 0 && a.length === b.length && a.every((word, index) => word === b[index])
}
