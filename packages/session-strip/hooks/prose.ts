const ADVERBS = 'again already always also currently even just never no not now only probably quite so soon still too very yet be been being'
const GLUE =
  'a an the this that these those it its they we you your and or but nor if then than when while where which who what because since until unless as at by for from in into of off on onto out over per through to under up via with within without after before between during here there everywhere today once twice both each every all any some none one two three four five six is was am has had does did I'
const SUBJECT_VERBS = 'are were have do can cannot could should would will must may might need needs'
const STATES =
  'weak strong short long wrong right correct incorrect valid invalid missing empty blank safe unsafe secure insecure visible invisible readable unreadable broken gone lost old new stale fresh ready present absent slow expire set unset reset optional different kept sent shown hidden written stored held given taken read known unknown due good bad fine ok okay done live dead active inactive available unavailable open closed unique plain clear'

const setOf = (...lists: string[]): ReadonlySet<string> => new Set(lists.join(' ').split(' '))
const adverbs = setOf(ADVERBS)
const joining = setOf(ADVERBS, GLUE, SUBJECT_VERBS)
const subjectVerbs = setOf(SUBJECT_VERBS)
const states = setOf(STATES)

const START_READ = 300
const LEAST_WORDS = 3
const PLAIN_WORD = /^[A-Z]?[a-z]+(?:['’-][a-z]+)*$/
const SCHEME = /^(?:basic|bearer|digest|token|negotiate|apikey|hmac|signature)$/i
const LIST_MARK = /^\s*(?:[-•*]|\d+\.)\s+/
const ENDS_A_PHRASE = /[,.;:!?)]$/

const bare = (word: string): string => word.replace(/^[(*_`]+|[)"*_`,.;:!?…]+$/g, '')
const wordsOf = (said: string): string[] => said.slice(0, START_READ).trim().split(/\s+/).filter(Boolean)
const isState = (word: string): boolean => states.has(word) || /^[a-z]{3,}(?:ed|ing)$/.test(word)

export function startsPlainly(said: string): boolean {
  const words = wordsOf(said)
  const at = words.findIndex(word => !adverbs.has(bare(word)))
  if (at === -1) return words.length > 0
  const [word, next] = [words[at]!, words[at + 1]]
  if (joining.has(bare(word))) return true
  return isState(bare(word)) && (next === undefined || ENDS_A_PHRASE.test(word) || joining.has(bare(next)))
}

function namesASubject(said: string): boolean {
  const words = wordsOf(said)
  const [first, second] = words
  if (words.length < LEAST_WORDS || !first || !second || SCHEME.test(first) || !PLAIN_WORD.test(first) || !PLAIN_WORD.test(bare(second))) return false
  if (subjectVerbs.has(second)) return true
  return !joining.has(second) && words.slice(2).some(word => joining.has(bare(word)))
}

export const readsAsProse = (said: string): boolean => startsPlainly(said) || namesASubject(said)

export const isProseParagraph = (said: string): boolean =>
  said
    .trimStart()
    .split(/\n[^\S\n]*\n/, 1)[0]!
    .split('\n')
    .every(line => {
      const words = wordsOf(line.replace(LIST_MARK, ''))
      return words.length >= LEAST_WORDS && words.some(word => joining.has(bare(word))) && words.every(word => PLAIN_WORD.test(bare(word)) || /^[A-Z#]?[A-Z]*\d{0,3}$/.test(bare(word)))
    })

export const holdsPlainWords = (said: string): boolean =>
  said
    .split(/\s+/)
    .map(word => bare(word).toLowerCase())
    .some(word => word.length > 1 && (joining.has(word) || isState(word)))

export const isJoiningWord = (word: string): boolean => joining.has(bare(word))
