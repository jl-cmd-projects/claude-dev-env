import { redact } from './redact.ts'
import { clip } from './text.ts'

const HELPERS = 'Helpers'
const COMMAND_LINE = 'Command line'
const CODE = 'Code'
const PLACE_LIMIT = 24
const PLACE_BY_TOOL: Record<string, string> = { WebFetch: 'Web', WebSearch: 'Web', Skill: 'Guides', Agent: HELPERS, Task: HELPERS, Workflow: HELPERS }
const PLACES_BY_PATH: readonly (readonly [RegExp, string])[] = [
  [/(?:^|[/\\_.-])(?:tests?|specs?|__tests__)(?=[/\\_.-]|$)/i, 'Tests'],
  [/\.github[/\\]workflows/i, 'Automatic checks'],
  [/\.(?:md|mdx|txt|rst|pdf|docx?)$/i, 'Documents'],
  [/\.(?:json|ya?ml|toml|ini|cfg|conf|lock|env)$/i, 'Settings'],
]
const PLACES_BY_COMMAND: readonly (readonly [RegExp, string])[] = [
  [/\b(?:pytest|jest|vitest|playwright|unittest|(?:npm|pnpm|yarn|bun|cargo|go|make|deno) (?:run )?test|plugin test)\b/i, 'Tests'],
  [/(?:^|[;&|]\s*)gh\s/, 'GitHub'],
  [/(?:^|[;&|]\s*)git\s/, 'Version history'],
  [/(?:^|[;&|]\s*)(?:curl|wget)\s/, 'Web'],
]
const CONNECTED_SERVER = /^mcp__(?:plugin_)?(.*?)__/

function placeOfPath(path: string): string {
  const known = PLACES_BY_PATH.find(([shape]) => shape.test(path))
  if (known) return known[1]
  const folder = redact(path).split(/[\\/]/).filter(Boolean).at(-2)
  return folder ? `${folder} folder` : CODE
}

export function placeFor(tool: string, path: string, command: string): string {
  if (tool === 'Bash') return PLACES_BY_COMMAND.find(([shape]) => shape.test(command))?.[1] ?? COMMAND_LINE
  if (path) return clip(redact(placeOfPath(path)), PLACE_LIMIT)
  const server = CONNECTED_SERVER.exec(redact(tool))?.[1]?.replace(/_+/g, ' ')
  return PLACE_BY_TOOL[tool] ?? clip(redact(server || CODE), PLACE_LIMIT)
}
