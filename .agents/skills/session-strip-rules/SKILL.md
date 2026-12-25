---
name: session-strip-rules
description: "Model-check the session-strip plugin's state rules: a pending question is never hidden, nothing is shown twice, done is never claimed with unfinished steps, one current step. Use before and after any change to packages/session-strip/hooks/strip.ts, hooks/register.tsx or types/index.d.ts, or when the strip shows the wrong headline, question or step."
---

# Session strip state rules

The strip tells the person what the agent is doing and whether it needs them. A wrong strip makes them walk away from a question or from unfinished work.

## Run

Run this from the repo root when a change touches the plugin's `strip.ts`, `register.tsx` or `types/index.d.ts`, or to test a bug report about the strip.

```sh
node --experimental-strip-types .claude/skills/session-strip-rules/scripts/check.mjs
```

It needs Node 22.6 or later, Java 8 or later, and `tla2tools.jar` from tlaplus release v1.7.4 at `~/tools/tla2tools-1.7.4.jar` or `TLA2TOOLS_JAR`. It runs in under 30 seconds. `--strip <path>` checks another copy of `strip.ts`. `--overlap` lets two `AskUserQuestion` calls be open at once.

TLC checks each rule on `model/SessionStrip.tla`. The script walks every state that `strip.ts` reaches with the same events, checks each rule on `view()` and on `movesOf` for a record built from the state, and compares the two state graphs (`ModelMatchesCode`). Exit 0 means all rules hold and the graphs match. Exit 1 means a broken rule or a differing graph. Exit 2 means the check did not run.

## Rules and known findings

Each rule, its plain sentence, and the one finding under `--overlap` are in [reference/rules.md](reference/rules.md). A default run breaks no rule.

## Read a result and update the model

Which side is wrong, and which part of the model matches which function, is in [reference/results.md](reference/results.md). Never weaken a rule, narrow the events or lower a bound to get a pass.

## Scope

Bounds, assumptions and what is not checked are in [reference/scope.md](reference/scope.md).

## Sync commit

The commit that `git log -1 -- packages/session-strip/hooks/strip.ts` prints.

The model was confirmed against `strip.ts`, `register.tsx` and `types/index.d.ts` at that commit. When `git log -- packages/session-strip` shows a later change to them, check again. Record a later commit here only after `ModelMatchesCode: yes` at that commit and a read of `register.tsx` against the assumptions.
