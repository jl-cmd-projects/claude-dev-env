---
name: clean-handoff
description: Write an information-only handoff that opens with an interview and leaves out specifics that would steer the next session. Use when the user types /clean-handoff, or asks for a high-level, neutral or untainted handoff.
---

# Clean handoff

I'm moving this work to a new session, and I want it to start fresh. Write what is known in the first person, as if I wrote it, and leave every choice open until the new session has interviewed me. `/handoff` writes a brief that the next session can finish from alone. This one hands over information.

**Anything specific spreads.** One example, liked detail or named style in a handoff turns up in everything made after it. State what was learned at the level of the whole problem, and keep the specifics out.

## Steps

1. **Pause and sync** as steps 1 and 2 of [the handoff skill](../handoff/SKILL.md) describe.
2. **Draft** in [the clean shape](reference/shape.md). The handoff skill's own specification does not apply here.
3. **Reread as the new session.** Cut or restate each line that would steer a choice.
4. **Build and send** as steps 4 and 5 of the handoff skill describe. `handoff_packet.py build` injects the standing `## Working principles` block from `~/.claude/_shared/prompt-principles/principles.md` (which applies after the interview confirms scope and settles no design choice) and copies the full text of each named file that exists only on this machine. Run `python3 ~/.claude/hooks/blocking/handoff_packet.py check <handoff>` yourself and send once it exits 0. When a local file holds specifics, store it where the next session can open it and give that location.
