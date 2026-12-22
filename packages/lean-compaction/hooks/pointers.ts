const SECTION_START = /^### Skill: (.+)\r?\nPath: .+$/gm
const BASE_DIRECTORY = /^Base directory for this skill: (.+?)\r?$/m
const ARGUMENTS_MARK = '\n\nARGUMENTS: '

const GUIDANCE = [
  'These skills were loaded earlier in this session, before the conversation was compacted. Their text is left out here to save room.',
  'A skill that the work in progress follows still applies in full: Read its file before the next step it governs, and follow it from where the work stands. If the file is gone, load the skill again with the Skill tool.',
  'Leave a skill whose work is finished alone, and do not repeat one-time setup. Arguments shown below came with the earlier load and are not a new request.',
].join('\n')

/** Saves one skill's text where the agent can read it, and answers the path, or undefined when it cannot. */
export type Save = (fileName: string, text: string) => Promise<string | undefined>

/**
 * Swap each skill's full text for its name and the file that holds it.
 *
 * A skill with a folder on disk points at its own SKILL.md. One without is saved first, and
 * keeps its full text when the save fails. Text that holds no skill comes back as given.
 */
export async function withPointers(text: string, save: Save): Promise<string> {
  const starts = [...text.matchAll(SECTION_START)]
  const pointers: string[] = []
  const kept: string[] = []
  for (const [position, start] of starts.entries()) {
    const section = text.slice(start.index, starts[position + 1]?.index).replace(/\s*\n---\s*$/, '').trimEnd()
    const name = start[1]?.trim() ?? ''
    const folder = section.match(BASE_DIRECTORY)?.[1]
    const file = folder ? `${folder}/SKILL.md` : await save(`${name.replace(/[^\w-]+/g, '-')}.md`, section)
    if (!file) {
      kept.push(section)
      continue
    }
    const argumentsAt = section.lastIndexOf(ARGUMENTS_MARK)
    const given = argumentsAt < 0 ? '' : `\n  Arguments then: ${section.slice(argumentsAt + ARGUMENTS_MARK.length)}`
    pointers.push(`- ${name}: ${file.replaceAll('\\', '/')}${given}`)
  }
  if (pointers.length === 0) return text
  const lean = [`${GUIDANCE}\n\n${pointers.join('\n')}`, ...kept].join('\n\n---\n\n')
  return lean.length < text.length ? lean : text
}
