#!/usr/bin/env bash
set -euo pipefail
mod=packages/session-strip
mkdir -p "$mod/.claude-plugin" "$mod/hooks" "$mod/tests" hooks
cat > "$mod/.claude-plugin/plugin.json" <<'JSON'
{ "name": "session-strip", "version": "0.2.0", "description": "Shows the task list above the message box" }
JSON
cat > "$mod/hooks/hooks.json" <<'JSON'
{ "modules": ["./register.tsx"] }
JSON
cat > "$mod/hooks/register.tsx" <<'TSX'
import type { Register } from 'claude-code'
import { marks } from './marks'

export const register: Register = on => {
  on('ui.render', { component: 'AbovePrompt' }, async ($, e) => {
    const { Box, Button, Text } = $.ui.resolve(e)
    return (
      <Box gap={1}>
        <Button key="tasks" onPress={() => {}}>
          <Text color="blue">{marks.done} Read the notes</Text>
        </Button>
        <Box width={12} height={0.3} backgroundColor="blue" />
      </Box>
    )
  })
}
TSX
echo "export const marks = { done: '✓', open: '○' }" > "$mod/hooks/marks.ts"
cat > "$mod/tests/marks.test.ts" <<'TS'
import { expect, test } from 'bun:test'
import { marks } from '../hooks/marks'

test('a finished task has a check mark', () => expect(marks.done).toBe('✓'))
TS
cat > hooks/on_stop.py <<'PY'
import json
import sys

all_tasks = json.load(sys.stdin).get("tasks", [])
sys.exit(2 if any(each_task["status"] == "open" for each_task in all_tasks) else 0)
PY
echo '<header style="display:flex;width:900px"><h1>Pricing</h1><a href="/buy">Buy</a></header>' > pricing.html
