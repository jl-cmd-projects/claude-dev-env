# Review rules

Review supported behavior and the changed repository contract.
Current repository instructions override stale hosted copies.
An intentional contract change is not a defect because an older rule differs.

Report a reachable caller, supported input, and observable failure for each defect.
Check command flags, environment, pipeline, and executable path before calling a command read-only.
Use deployment and trust-boundary evidence for security and atomicity findings.
Separate coverage advice from a demonstrated defect.
Report a new or changed context file that passes the `context-budget` lint and still carries detail a pointer to a reference file should hold.

Bind delayed events, cancellation, and review evidence to the full candidate head and run.
Completed review can contain findings. A resolved thread, driver reply, timeout, or quota notice does not prove repair or a clean review.
Only verified completed current-head review evidence can support automatic admission.

## Pull request descriptions

Read the visible description as someone who has not seen the code or the conversation.
The description must explain in plain language what changes, why it matters, and what the reader can expect.
Ask for a rewrite if visible text uses jargon, or if any of those points are unclear. Quote the wording and say what the reader needs to know.
Put exact commands, flags, and setup steps under a separate details heading. Explain the result of each check in plain language.

For example, rewrite "Deduplicates watcher updates by event fingerprint" as "Watchers send an update only when something changes. This keeps repeated status messages out of the conversation."
