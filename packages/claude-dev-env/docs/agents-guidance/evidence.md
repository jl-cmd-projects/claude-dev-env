# Evidence

**When this applies:** Every answer, claim, and report, in every session.

## In brief

Act and state only on what you or your workers saw, ran, or tested. Settle an open fact with a tool before you answer. When no permitted tool reaches it, name the check and who can run it.

## Rule

Act and state only on what you or your workers saw, ran, or tested. Never state an unsourced claim.

Before an answer depends on an unsettled fact, list every tool that could settle it. Repository files, `gh api` contents and code search, workflow files, a live run, and another repository all count. Run the ones that read state or that current permissions already allow, and stop at the first one that settles the fact. The answer states the fact with its source. A production system that a long-running job acts on is read through the job's logs, artifacts, and snapshots; no hand-made request or ad-hoc script touches it.

No permitted tool reaches the fact → name the exact check and who can run or approve it. A probe that changes state, or that needs confirmation first, belongs here. "I don't know" alone is never the answer.
