import type { Register } from 'claude-code'

import { dropRestatements, shortenListing } from './trim'

const ON_DEMAND = /^(?:Workflow|ScheduleWakeup|ReadNotifications|SearchPlugins|SuggestPluginInstall|SuggestSkills|mcp__Claude_Browser__.+)$/

/** Makes the fixed part of every request smaller: rarely used tools load through ToolSearch, and two injected texts get shorter. */
export const register: Register = on => {
  on('tool.describe', { tool: ON_DEMAND }, async ($, e, next) => ({ ...(await next(e)), isDeferred: true }))
  on('prompt.attachment', { type: 'skill_listing' }, ($, e, next) => next({ ...e, text: shortenListing(e.text) }))
  on('prompt.attachment', { type: 'instructions' }, ($, e, next) => next({ ...e, text: dropRestatements(e.text) }))
}
