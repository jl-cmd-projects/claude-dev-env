# Combined cleanup of a stack

A stack is two or more pull requests planned as one piece of work, based on `main` or on each other. Cleaning each branch alone misses what only shows when they sit together: the same helper written twice, code that a later branch leaves unused, two names for one thing.

Finish these steps before the first pull request of the stack opens. Build every branch first, one that waits for another to merge included.

1. Clean each branch as usual with `/cleanup`, and commit.
2. Combine them: `git switch -c <combined branch> origin/main`, then `git merge --no-ff <branch>` for each branch, lowest first. Settle a conflict on the later branch by merging the lower one into it, then combine again.
3. Run `/cleanup` on the combined branch with the whole stack as the target. Commit each fix so it touches one branch's code, run the checks there, and write the cleanup record with `python3 ~/.claude/hooks/git-hooks/cleanup_push_gate.py write-record`.
4. Put each fix on the branch it belongs to with `git cherry-pick`. When two branches add the same code, keep it in the lower one. Rerun the checks of each branch you changed.
5. Prove nothing stayed behind. Merge the branches again onto the same `main` commit, on a second scratch branch. `git diff <combined branch> <second branch>` prints nothing. When a check refuses to open a pull request for want of a recorded combined cleanup, its message gives the command that does this step and records it.
6. Open the pull requests. Each body gives its place on one line of the Request summary: `Slice <k> of <n> of <plan link>: <scope>`.

Never push a combined branch or open a pull request from it. Review fixes on a cleaned branch need no second combined cleanup. A stack that gains a branch, or a branch cut again with new lines, goes through steps 2 to 5 again.
