# session-strip

A strip above the message box in Claude Code. It draws the route of the session you are in under one line that always says where the agent stands: it needs you, is working, waits on running work it names (by its description, never its command, and not at all if the description looks like it holds a secret), has work left, stopped early, or is done. Green shows only when every step is finished, nothing still runs, and a small model reads the closing message as finished. That reading also checks off the step the agent ended on. An Archive button then appears in the desktop app. A question from the agent stays on screen until you answer it.

## The route

Under that line are up to three moves. Each move has a bar with one segment per step, green for a finished step, and a flag marks the goal when the work names one. Press a move to see its steps and a bead for each kind of action. Press a step to see what was learned and its parts, and press a bead to see the actions in plain words. A red bead failed. Six or more actions of one kind stack into one tile. The terminal and other surfaces without pictures draw the same route in characters.

Every move, step, part and action carries a mark: ○ planned, ▶ under way, ◔ waiting on work still running, ? needs you, ✕ failed, ■ stopped, ✓ done. Green means done, blue under way, amber waiting or needs you, red failed and grey planned or stopped. A move takes the needs you, failed or waiting mark of any of its steps. The current step's name also shows under the headline.

The strip keeps each action's plain label and whether it failed. It never keeps command lines, output or failure text. A small model names the moves from your prompt, the step titles and the action labels, after secrets are hidden, up to 60 times a session.

Passwords, keys and tokens in steps, action labels, questions, the closing message and the Archive answer become `[hidden]` before they are shown, saved or sent to the small model. When words around a secret had to be hidden from the small model too, the strip never shows green; it says it could not tell. A background task whose description looks secret shows as its type, such as "a command".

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
node --test e2e/*.e2e.mjs
```
