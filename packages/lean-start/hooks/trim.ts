const LONGEST = 100
const KEPT_WHOLE = /\b(?:always|never|must|requires?|mandatory|only|solely|not|cannot|avoid|except|unless|skip|before|after|instead|rather than)\b|n['’]t\b/i

/** Cuts the first line of each long skill description to its opening words. A line with a limit word, a quoted one and a file path stay whole. */
export const shortenListing = (listing: string) =>
  listing.replace(/^(- \S+: )([^"\s].*)$/gm, (line: string, head: string, text: string) =>
    text.length <= LONGEST || KEPT_WHOLE.test(text) || /[\\/][^\\/]+\.md$/.test(text) ? line : `${head}${text.slice(0, LONGEST).replace(/\s+\S*$/, '')}…`)

const FILE_START = /^(?:Contents of |Auto-memory is shown below|<\/system-reminder>)/

/** Splits the instructions at each heading outside a code fence and at each new file. */
const sectionsOf = (instructions: string) => {
  const sections = ['']
  let isFenced = false
  for (const line of instructions.split(/(?<=\n)/)) {
    if (FILE_START.test(line)) isFenced = false
    if (FILE_START.test(line) || (!isFenced && line.startsWith('#'))) sections.push('')
    if (/^[ \t]*(?:```|~~~)/.test(line)) isFenced = !isFenced
    sections[sections.length - 1] += line
  }
  return sections
}

/** Drops each `In Plain Words` section, which says again what the rule above it says. One with a link or a code fence stays. */
export const dropRestatements = (instructions: string) =>
  sectionsOf(instructions).filter(section => !/^## In Plain Words\r?\n/.test(section) || /\]\(|\]\[|https?:\/\/|```|~~~/.test(section)).join('')
