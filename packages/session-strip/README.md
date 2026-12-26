# session-strip

A strip above the message box in Claude Code. It shows the work of the session you are in as up to three plain moves toward your goal, and always says where the agent stands: it needs you (a question, or a permission box and the action it is for), is stuck on something that failed twice, is working, waits on running work it names (by its description, never its command, and not at all if the description looks like it holds a secret), has work left, stopped early, or is done. Press `✋ I need you` to read the whole question, and press `⚠️ Stuck on:` to open the failing action. Green shows only when every step is finished, nothing still runs, and a small model reads the closing message as finished. That reading also checks off the last step of a desktop plan, which the app has the agent leave open. A task or todo is checked off only by the agent. Tasks made before the strip loaded, or by a helper, join the session, and a plan and tasks are tracked together. An Archive button then appears in the desktop app. Across halted, waiting, and stuck states, a contextual bottom button lets you act in one click: `Continue` resumes work when work is left, stopped early, or could not be judged; `Check status` refreshes delegated sessions (or asks for a status update on running background work) while waiting; and `Try another way` stops a stuck turn and asks for a different approach. If you stop the agent while a plan has open steps, its steps show as not running. From the next turn on, its open steps leave the moves, and it never shows green while they are open. They come back when the agent next updates that plan. A question from the agent stays on screen until you answer it. A reply that only asks something back, such as "how big is it?", leaves it there. Any other reply clears it, and so does an answer you pick in a question dialog. While it works, one plain line under the status says what it is doing now, taken from the current step or from your request, with no file names, commands or counts. Below it, up to three moves show the whole job in a few plain words each: the one under way is marked `▶`, finished ones `✓` and later ones `○`. Your goal follows after `⚑`. On a wide screen each move has a bar with one piece for each of its steps. In a short window the moves make way for the status and question.

Press a move to open its steps under the moves, each marked the same way, and press it again or `✕ Close` to shut it. A long move opens around the current step, and `Earlier` or `Later` brings back the rest. A move with no step yet says `Nothing yet`. An opened move takes only the rows left free, so in a short window it shows fewer steps, or nothing when no row is free.

Beside each step is one dot for each thing done in it: `⌕` read or searched, `✎` changed a file, `▷` ran something, `⑂` used a helper, and `✕` failed or was refused. Press a dot to read what it was on a line under the step, and press it again to hide it. Six or more alike in a row stack into one tile, such as `⌕…`; press it to see every one, and `Fold` stacks them again. A step with many dots shows the newest first, and `Earlier` brings back older ones. In a short window the dots give way before the steps do: first only the newest row of them shows, then none.

Press a step title to open its detail under the step: the whole title, what was learned if the step found something, and its parts, each with its own mark. A part is one kind of work in one place, such as the reads in one folder; each command is a part of its own. Press a part to list its actions, and press one to read it. A second press closes each. The detail, and a stack you open, use only the rows left under the steps: there `Earlier` pages back through what does not fit, and in a window with no row left they stay shut.

The words for an action never carry a file name, a command or a count; where its own words do, it reads as `Reading`, `Making changes`, `Running checks` or `Helpers at work`, and a finding that carries one is left out.

While a turn runs, the small model is also asked for plain words about the work, at most 60 times a chat. It gets your request, the step names, what the recent actions were and what the agent last said it was doing and found.

Passwords, keys and tokens in steps, questions, the closing message and the Archive answer become `[hidden]` before they are shown, saved or sent to the small model. When words around a secret had to be hidden from the small model too, the strip never shows green; it says it could not tell. A background task whose description looks secret shows as its type, such as "a command".

Work you hand to another Claude Code session counts as running too. The strip waits on a session it started, by title, and on a session it sent work to. The wait ends when that session writes back, is archived or interrupted, or a status check says it is over. A message to a session that wrote first, or a report you ask for, is not waited on. An answer that never comes keeps the line up until the next status check.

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

Each new behaviour adds its events to the random run (`hooks/property.test.tsx`) and its presses to the chaos run (`e2e/chaos.e2e.mjs`).
