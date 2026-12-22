const LONGEST = 100
const KEPT_WHOLE = /\b(?:never|must|mandatory|only|solely|not|unless|skip|before)\b|n['’]t\b/i

/** Cuts each one-line skill description to its opening words. A description that sets a rule, a quoted one and a file path stay whole. */
export const shortenListing = (listing: string) =>
  listing.replace(/^(- \S+: )([^"\s].*)$/gm, (line: string, head: string, text: string) =>
    text.length <= LONGEST || KEPT_WHOLE.test(text) || /[\\/][^\\/]+\.md$/.test(text) ? line : `${head}${text.slice(0, LONGEST).replace(/\s+\S*$/, '')}…`)

/** Drops each `In Plain Words` section, which says again what the rule above it says. One that touches a code fence stays. */
export const dropRestatements = (instructions: string) =>
  instructions.replace(/^## In Plain Words\r?\n(?:(?!^\s*(?:```|~~~))[^])*?(?=^#|^Contents of |^Auto-memory is shown below|^<\/system-reminder>|(?![^]))/gm, '')
