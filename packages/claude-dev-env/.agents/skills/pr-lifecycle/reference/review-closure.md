# What closes a finding

| The thread | Closed by |
|---|---|
| A review comment on code | A push that replaced the code it points at |
| A review comment on code | A reply from the account driving the pull request |
| A review comment on code | Resolution, where the comment carries no red circle |
| A red-circle finding | A reply from the driving account, or a push that replaced the code |
| A thread the driving account opened | Itself |
| A blocking `Claude Approvals` row | A push, which moves the head the check reports on |
| A top-level comment on the pull request | A later top-level comment from the driving account |
| A bot notice: a review-skipped note, a pointer to an updated summary, a Graphite verdict mirror, a Qodo change summary, a Qodo in-progress placeholder, a Qodo review that found no issues, or a restack note posted when the automatic restack after a base merge failed | Itself. A restack note closes itself once the pull request's base is the repository's default branch. While the base is another branch, a later top-level comment from the driving account closes it |

A review bot rewrites its summary comment on each pass. Its edit leaves an answered summary closed, because each new finding it has arrives as a review thread or a new comment. An edit from a person reopens the comment.

A red circle marks a finding a review states as blocking, so resolution in silence leaves it open. The reply says what changed or why the finding stands, and the reviewer reads it beside the diff.

The driving account is the one that opened the pull request. Where the agent comments under a second login, `--driver-login <login>` names it, repeatably.

A repository whose review bots post notices this package does not know passes each one's marker text with `--notice-marker <text>`, repeatably. A bot comment carrying that text closes itself, like the built-in notices above.

A repository that merges through a merge queue also runs the `Review closure` check on `merge_group` and lists it as a required check, so a finding posted while an entry waits fails the queue build.
