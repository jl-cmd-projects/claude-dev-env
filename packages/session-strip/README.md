# session-strip

A strip above the message box in Claude Code. It shows up to three moves toward your goal and always says where the agent stands: it needs you, is working, waits on running work it names (by its description, never its command, and not at all if the description looks like it holds a secret), has work left, stopped early, or is done. Green shows only when every step is finished, nothing still runs, and a small model reads the closing message as finished. That reading also checks off the step the agent ended on. An Archive button then appears in the desktop app. A question from the agent stays on screen until you answer it. While it works, one plain line under the status says what it is doing now, taken from the current step or from your request, with no file names, commands or counts. Below it, up to three moves show the whole job in a few plain words each: the one under way is marked `▶`, finished ones `✓` and later ones `○`. Your goal follows after `⚑`. On a wide screen each move has a bar with one piece for each of its steps.

Press a move to open its steps, each marked the same way, and press it again or `✕ Close` to shut it. A long list opens around the current step, and `Earlier` or `Later` brings back the rest. A move with no step yet says `Nothing yet`.

Beside each step is one dot for each thing done in it: `⌕` read or searched, `✎` changed a file, `▷` ran something, `⑂` used a helper, and `✕` failed or was refused. Press a dot to read what it was on a line under the step, and press it again to hide it. Six or more alike in a row stack into one tile, such as `⌕…`; press it to see every one, and `Fold` stacks them again. A step with many dots shows the newest first, and `Earlier` brings back older ones.

Press a step title to open its detail under the step: the whole title, what was learned if the step found something, and its parts, each with its own mark. A part is one kind of work in one place, such as the reads in one folder; each command is a part of its own. Press a part to list its actions, and press one to read it. A second press closes each.

Passwords, keys and tokens in steps, questions, the closing message and the Archive answer become `[hidden]` before they are shown, saved or sent to the small model. When words around a secret had to be hidden from the small model too, the strip never shows green; it says it could not tell. A background task whose description looks secret shows as its type, such as "a command".

The secret checks know only common signs, such as the word "password" or a token prefix, so a secret with nothing marking it as one ("Deploy to staging with Zq7canary") still shows on the strip, is saved with the session and reaches the small model.

## Install

```
claude plugin marketplace add jl-cmd-projects/claude-dev-env
claude plugin install session-strip@claude-dev-env
```

A session that is already open picks it up after `/reload-plugins`.

## Test

```
claude plugin validate packages/session-strip
claude plugin test packages/session-strip
cd packages/session-strip
npm install
npm test
```
