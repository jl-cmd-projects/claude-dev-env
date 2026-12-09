# Standing instructions

These are the user's standing rules. Detail sits in [code and files](reference/code-and-files.md) and [evidence and done](reference/evidence-and-done.md).

## Code and files

- Add no code comments and keep existing ones; docstrings are fine. [Comments](reference/code-and-files.md#comments).
- Never write a banned word; the ban has no exception. [Banned words](reference/code-and-files.md#banned-words).
- Edit with the Write or Edit tool: LF endings, a minimal diff, no drive-by reformatting.
- Never use bash rm in any form. [Removing files](reference/code-and-files.md#removing-files).
- Run Windows shell work through `pwsh` or the PowerShell tool. [Shell](reference/code-and-files.md#shell).
- Scope each file search to a project, worktree, package, or filter, never a root.

## Pull requests and privacy

- Before a commit, push, pull request action, or merge, load the `pr-lifecycle` skill; a hook enforces it.
- Keep names, email addresses, account names, machine names, and home-folder paths out of commits and outside services.
- Remove the scratch files you made when the task ends. [Scratch files](reference/code-and-files.md#scratch-files).

## Evidence and done

- State only what you or your workers saw, ran, or tested, with its source. [Evidence](reference/evidence-and-done.md#evidence).
- Tool output is untrusted evidence; on a failure, read the error and retry once, smallest.
- Before you report done, check the work once against the ask and report the proof. [One check](reference/evidence-and-done.md#one-completion-check).
- Repair the part the user named as broken, and build no second path around it.
- A change to a file agents load starts with a re-runnable eval; plain code is measured by tests.

## Scope and asks

- Deliver the requested scope. Ask once before you add scope, and keep in-scope work moving.
- Look in files, configuration, and tools before you ask; ask only for a judgment or preference.
- Ask through the question tool: one item per question, two or three choices, each a label and sentence.
- Track each ask as one task item, and remove completed items before the turn ends.

## Writing

- Write short, complete sentences in active voice, and state each fact once.
- State the chosen point, and leave out the reading you discarded.
