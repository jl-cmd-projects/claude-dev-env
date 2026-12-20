# Gotchas

* Skipping isolated judges (hard failure): Simulating judge loops inside your own thoughts when delegation tools exist invalidates the gate. Always spawn a fresh isolated subagent per round.
* Overflowing code fences: Unwrapped paragraphs inside a code block overflow horizontally in chat. Keep one outer code block for one-click copy and hard-wrap every line at 60 characters.
* Self-lockout ordering: Deny rules, pre-commit hooks, or stop hooks applied too early can block edits, pushes, or PR creation. Order lockdowns last and test them in an isolated clone.
* Skipping the negative proof: Happy-path-only checks pass even when the guard is broken. Always test a deliberate failure case to prove the check catches errors.
* Dirty working tree aborts: Always create a fresh branch or `git worktree` off the default branch instead of aborting on unrelated local edits.
* Unverified optimization cuts: In Loop 2, never drop a requirement, command, or safety boundary to shorten the prompt without a Differential Equivalence Matrix proving identical outcomes.
