# Code and files

## Comments

Do not add code comments. Preserve existing comments. Docstrings remain allowed. When a change touches code that an existing comment describes or is attached to, remove that comment in the same change. Leave comments tied to untouched code unchanged. Production code and tests follow one rule. A changed directive, TODO, FIXME, HACK, XXX, or type-ignore comment is removed.

## Banned words

Never write the word that means not imaginary, its adverb that ends in -ly, or its compound with world. Swapping in a word that means in fact (the adjective or its -ly adverb), authentic, or factually right is the same move, and each of those is banned with it. The ban covers every file, docstring, test name, message, and reply, and it has no exception.

## Removing files

Keep destructive literals out of command strings, including data. Use literal absolute targets, and never target a bare temporary root. Use `git rm` for tracked files. Copy this line into every subagent prompt:

> Never use bash rm in any form. Delete scratch or probe files with the PowerShell tool (`Remove-Item -Recurse -Force -Confirm:$false <absolute path>`), or leave them in the OS temp folder; remove worktrees only with `git worktree remove --force`.

## Shell

On Windows, run shell work through `pwsh`: `pwsh -NoProfile -File '<script>.ps1' <args>` for a script, and `pwsh -NoProfile -Command "..."` or the PowerShell tool for inline work. A direct interpreter call such as `python script.py` is fine as written. Keep `$(...)`, unescaped backticks, and process substitution out of Bash commands; split the call, or use a flag form such as `git -C "<path>"`.

## Scratch files

Prefer memory to scratch files and debug dumps. Track the ones you make and remove them when the task ends. Leave files the user asked for in place. Files under the OS temp folder need no removal.
