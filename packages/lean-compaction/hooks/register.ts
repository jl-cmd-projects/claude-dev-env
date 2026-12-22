import { atom, read, update } from 'claude-code'
import type { Register } from 'claude-code'

import type { SavedSkill } from '../types'
import type { Section } from './pointers'
import { fileNameFor, pointersTo, sectionsIn } from './pointers'

const saved = atom({ plugin: 'lean-compaction', key: 'saved' } as const, [] as readonly SavedSkill[])

/**
 * Saves each skill the engine resends after a compaction, and sends its file name in place of its text.
 *
 * The engine drops the skills it resent once a session is resumed, so the list is kept with the
 * conversation and rides on the skill listing whenever a compaction resends no skill itself.
 */
export const register: Register = on => {
  let owesPointers = false

  on('session.compact', ($, e, next) => {
    if (!e.agentId) owesPointers = true
    return next(e)
  })

  on('prompt.attachment', { type: 'invoked_skills' }, async ($, e, next) => {
    const sections = sectionsIn(e.text)
    const names = new Set(sections.map(({ name }) => name))
    if (e.agentId || sections.length === 0 || names.size < sections.length) return next(e)
    const folder = (await $.session.info()).scratchpadDir?.replaceAll('\\', '/')
    const added: SavedSkill[] = []
    const whole: Section[] = []
    for (const section of sections.filter(({ isPointers }) => !isPointers)) {
      const file = `${folder}/earlier-skills/${fileNameFor(section.name)}`
      const isSaved = folder !== undefined && (await $.fs.write(file, section.text).then(() => true, () => false))
      if (isSaved) added.push({ name: section.name, file })
      else whole.push(section)
    }
    const isNamed = (skills: readonly { name: string }[], name: string) => skills.some(skill => skill.name === name)
    const all = await update($, saved, earlier => [...earlier.filter(({ name }) => !isNamed(added, name)), ...added], { lasts: 'transcript' })
    const listed = all.filter(({ name }) => !isNamed(whole, name))
    owesPointers = false
    if (listed.length === 0) return next(e)
    return next({ ...e, text: [pointersTo(listed), ...whole.map(({ text }) => text)].join('\n\n---\n\n') })
  })

  on('prompt.attachment', { type: 'skill_listing' }, async ($, e, next) => {
    if (e.agentId || !owesPointers) return next(e)
    owesPointers = false
    const earlier = await read($, saved)
    return earlier.length === 0 ? next(e) : next({ ...e, text: `${e.text}\n\n${pointersTo(earlier)}` })
  })
}
