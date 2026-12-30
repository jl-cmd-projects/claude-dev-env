# Combined cleanup of a stack

A stack is two or more pull requests planned as one piece of work, based on `main` or on each other. Cleaning each branch alone misses what only shows when they sit together: the same helper written twice, code that a later branch leaves unused, two names for one thing.

Finish these steps before the first pull request of the stack opens. Build every branch first. A branch that needs another branch's code sits on top of it and waits for that one to merge.

1. Clean each branch as usual with `/cleanup`, and commit.
2. Combine them: `git switch -c <combined branch> origin/main`, then `git merge --no-ff <branch>` for each branch, lowest first. When two branches conflict, merge the lower one into the later one, which then waits for it, and combine again under a new branch name.
3. Run `/cleanup` on the combined branch with the whole stack as the target. Commit each fix so it touches one branch's code, run the checks there, and write the cleanup record with `python3 ~/.claude/hooks/git-hooks/cleanup_push_gate.py write-record`, whose `--help` lists the flags. Push nothing from this branch.
4. Put each fix on the branch it belongs to with `git cherry-pick`. When two branches add the same code, keep it in the lower one and merge that one into the later one, which then waits for it. Rerun the checks of each branch you changed.
5. Prove nothing stayed behind. Merge the branches again onto the same `main` commit, on a second scratch branch. `git diff <combined branch> <second branch>` prints nothing. When a check refuses to open a pull request for want of a recorded combined cleanup, its message gives the command that does this step and records it.
6. Open every branch that waits for none, together. A waiting branch opens once the one below it merges and `origin/main` is merged into it. Each body gives its place on one line of the Request summary: `Slice <k> of <n> of <plan link>: <scope>`.

Never open a pull request from a combined branch. Review fixes on a cleaned branch need no second combined cleanup. A stack that gains a branch, or a branch that brings back lines the cleanup removed, goes through steps 2 to 5 again.
