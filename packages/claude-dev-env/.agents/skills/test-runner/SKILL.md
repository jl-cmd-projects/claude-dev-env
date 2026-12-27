---
name: test-runner
description: Run pytest or Playwright with local Django and frontend preflight.
disable-model-invocation: true
---

```text
python "${CLAUDE_SKILL_DIR}/scripts/run_tests.py" -- python -m pytest <pytest-arguments>
python "${CLAUDE_SKILL_DIR}/scripts/run_tests.py" -- npx playwright test <playwright-arguments>
```

Use `--project <path>` before `--` to select a different checkout. Preserve exit status. Playwright may rebuild frontend assets and collect static files. Ensure Django uses `--test-db` and no other worktree serves the same URL.
