import type { SavedSkill } from '../types'

const SECTION_START = /^### Skill: (.+)\r?\nPath: .+$/gm
const POINTER_INTRO = 'Skills loaded earlier in this session, before the conversation was compacted. Each file holds the text the engine kept, with its arguments.'

const GUIDANCE = [
  POINTER_INTRO,
  'A skill that the work in progress follows still applies in full: Read its file before the next step it governs, and follow it from where the work stands. If the file is gone or ends cut short, load the skill again with the Skill tool.',
  'Leave a skill whose work is finished alone, and do not repeat one-time setup. Arguments in a file came with the earlier load and are not a new request.',
].join('\n')

export type Section = { name: string; text: string; isPointers: boolean }

/** Each skill in the engine's block. A resume fills one section with the pointers sent earlier, marked `isPointers`. */
export function sectionsIn(block: string): Section[] {
  const starts = [...block.matchAll(SECTION_START)].filter(({ index }, position) => position === 0 || block.slice(0, index).endsWith('\n---\n\n'))
  return starts.map((start, position) => ({
    name: start[1]?.trim() ?? '',
    text: block.slice(start.index, starts[position + 1]?.index).replace(/\s*\n---\s*$/, '').trimEnd(),
    isPointers: block.slice(start.index + start[0].length).trimStart().startsWith(POINTER_INTRO),
  }))
}

/** A file name that no other skill name shares, on a disk that ignores case too. */
export const fileNameFor = (name: string) => `${name.replace(/[^a-z0-9-]/g, letter => `_${letter.codePointAt(0)?.toString(16)}_`)}.md`

export const pointersTo = (saved: readonly SavedSkill[]) => `${GUIDANCE}\n\n${saved.map(({ name, file }) => `- ${name}: ${file}`).join('\n')}`
