---
name: repairing-hook-boundaries
description: >-
  Repair Claude and Codex hook failures at their first failing boundary. Use when a hook fails, blocks, times out, or emits invalid output, including a registration, launcher, import path, payload, or exit status fault.
disable-model-invocation: true
---

# Repairing hook boundaries

## Principle

Find the first failing boundary and repair only that boundary. Treat source
registration, installed configuration, launcher and import path, payload,
output envelope, and exit status as separate boundaries.

## Gotchas

- A correct source entry does not prove the installed configuration matches it.
- A valid launcher can receive an invalid payload or emit an invalid envelope.
- State exact source, installed, and repository-root paths for each claim.
- Get explicit approval before changing live configuration.
- Run `/privacy-hygiene` before durable output.
- Reuse project validators. Do not copy their commands or implementation here.

## When this applies

Use this skill for Claude or Codex hook failures involving registered events,
settings, launchers, imports, paths, payloads, output envelopes, or exit status.

For installer-only work, say: `Installer work with no hook-boundary failure belongs outside this skill.`

## Process

1. When the session exposes a task tool, register the tasks in `reference/task-seeds.md`.
2. Record expected and observed behavior. Record exact source, installed, and repository-root paths.
3. Check each boundary in order and identify the first mismatch.
4. Repair only that boundary. Leave unrelated hooks and user settings unchanged.
5. Recheck the boundary and its direct consumer with existing project validators.
6. Get explicit approval before a live configuration change.
7. Run `/privacy-hygiene` before a durable report or publication.

## Sub-skills

| Skill | Use | Produces |
| --- | --- | --- |
| `/privacy-hygiene` | Durable-output privacy review | Privacy result |

## Files

- `SKILL.md`. Boundary model and repair process.
- `reference/task-seeds.md`. Ordered tasks for one repair.

```text
repairing-hook-boundaries/
├── SKILL.md
└── reference/
    └── task-seeds.md
```
