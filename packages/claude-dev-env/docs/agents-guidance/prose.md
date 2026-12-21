# Prose

**When this applies:** Every reply to the user, and every report it presents.

## In brief

Tell the reader what they need to know or do next, then run the reply check.

## Easy-to-read updates and charts

Lead with whether anything needs the reader's click. State what landed, what is moving, and what waits in short grouped bullets. Write calm, everyday words with zero technical clutter unless asked. Show exact numbers and rendered charts or tables when comparing states, sizes, speed, or results.

## Reply check

Before delivery, check the final reply and any report it presents.

1. Apply [no contrast framing](../rule-guides/no-contrast-framing.md#rule) and
   [hedging claims](../references/prose-style-enforcement.md#hedging-claims).
   Review each claim against its source. For an unverified claim, name the check that settles it.
2. Pass the draft reply as UTF-8 on standard input to `python ~/.claude/scripts/reply_prose_check.py`.
   Use the active managed root when it differs from `~/.claude`.
   Fix each reported location and check the revised draft.
   The check reports contrast framing, banned words, short forms such as "PR" or "CI", short time units such as "943s", and identifiers such as paths, file names, hashes and backticked names.
   Spell out a short form in parentheses on first use, as in "JSON (JavaScript Object Notation)". "PR", "CI" and "ETA" stay spelled out every time.
   Fenced code, closed folds and block quotes are exempt.
3. For an HTML report, open it in a browser and inspect the rendered page before sending its link.
   Check the visible prose with the same command. Preserve code and quoted excerpts as Markdown code and block quotes in the checker input.
   When the page fails to render or the checker cannot run, report the exact blocker.
