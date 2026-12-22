import type { SavedSkill } from '../types'

const SECTION_START = /^### Skill: (.+)\r?\nPath: .+$/gm
const POINTER_INTRO = 'Skills loaded earlier in this session, before the conversation was compacted. Each file holds the full text that was loaded, with its arguments.'

const GUIDANCE = [
  POINTER_INTRO,
  'A skill that the work in progress follows still applies in full: Read its file before the next step it governs, and follow it from where the work stands. If the file is gone, load the skill again with the Skill tool.',
  'Leave a skill whose work is finished alone, and do not repeat one-time setup. Arguments in a file came with the earlier load and are not a new request.',
].join('\n')

export type Section = { name: string; text: string }

/** Each skill in the engine's block with its full text, leaving out one that a resume filled with earlier pointers. */
export function sectionsIn(block: string): Section[] {
  const starts = [...block.matchAll(SECTION_START)]
  return starts
    .map((start, position) => ({
      name: start[1]?.trim() ?? '',
      text: block.slice(start.index, starts[position + 1]?.index).replace(/\s*\n---\s*$/, '').trimEnd(),
    }))
    .filter(section => !section.text.includes(POINTER_INTRO))
}

/** A file name that no other skill name shares, on a disk that ignores case too. */
export const fileNameFor = (name: string) => `${name.replace(/[^a-z0-9-]/g, letter => `_${letter.codePointAt(0)?.toString(16)}_`)}.md`

export const pointersTo = (saved: readonly SavedSkill[]) => `${GUIDANCE}\n\n${saved.map(({ name, file }) => `- ${name}: ${file}`).join('\n')}`
