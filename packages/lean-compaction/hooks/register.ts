import { atom, read, update } from 'claude-code'
import type { Register } from 'claude-code'

import type { SavedSkill } from '../types'
import { fileNameFor, pointersTo, sectionsIn } from './pointers'

const saved = atom({ plugin: 'lean-compaction', key: 'saved' } as const, [] as readonly SavedSkill[])

/**
 * Saves each skill the engine resends after a compaction, and sends its file name in place of its text.
 *
 * The engine drops the skills it resent once a session is resumed, so the list is kept with the
 * conversation and joins the summary of every compaction, whether or not the engine resends a skill.
 */
export const register: Register = on => {
  on('session.append', { door: 'compaction' }, async ($, e, next) => {
    const { type, content } = e.message
    const isCommandOutput = content.some(part => part.type === 'text' && String(part.text).startsWith('<local-command-stdout>'))
    const earlier = await read($, saved)
    if (e.agentId || type !== 'user' || isCommandOutput || earlier.length === 0) return next(e)
    return next({ ...e, message: { ...e.message, content: [...content, { type: 'text', text: pointersTo(earlier) }] } })
  })

  on('prompt.attachment', { type: 'invoked_skills' }, async ($, e, next) => {
    const sections = sectionsIn(e.text)
    const names = new Set(sections.map(({ name }) => name))
    if (e.agentId || sections.length === 0 || names.size < sections.length) return next(e)
    const folder = (await $.session.info()).scratchpadDir?.replaceAll('\\', '/')
    const added: SavedSkill[] = []
    for (const section of sections.filter(({ isPointers }) => !isPointers)) {
      const file = `${folder}/earlier-skills/${fileNameFor(section.name)}`
      const isSaved = folder !== undefined && (await $.fs.write(file, section.text).then(() => true, () => false))
      if (isSaved) added.push({ name: section.name, file })
    }
    const isNamed = (skills: readonly { name: string }[], name: string) => skills.some(skill => skill.name === name)
    const whole = sections.filter(({ name, isPointers }) => !isPointers && !isNamed(added, name))
    const all = await update($, saved, earlier => [...earlier.filter(({ name }) => !isNamed(added, name)), ...added], { lasts: 'transcript' })
    const listed = all.filter(({ name }) => !isNamed(whole, name))
    if (listed.length === 0) return next(e)
    return next({ ...e, text: [pointersTo(listed), ...whole.map(({ text }) => text)].join('\n\n---\n\n') })
  })
}
