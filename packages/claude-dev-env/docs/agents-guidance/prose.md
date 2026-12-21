# Prose

**When this applies:** Every reply, doc, commit message, pull request body, and comment a person reads.

## In brief

Plain, positive, present, task-only, specific. No em dashes, AI vocab, filler, or puffery.

## Prose

Positive. Present. What to do, what it does, what was done, what's left. Task-only. Outcomes. No filler, failed attempts, or process talk.

## Reply check

Before delivery, check the final reply and any report it presents.

1. Apply [plain language](../rule-guides/asd-ste100-language.md#writing-policy),
   [no contrast framing](../rule-guides/no-contrast-framing.md#rule), and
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

## Voice

Opinions. Varied rhythm. "I" when it fits. Specific. A little mess beats sterile polish.

## Cut

- Puffery. Vague "experts say". Promotional adjectives. Chatbot closers. Sycophancy. Hedging piles. Generic bright-future endings.
- AI vocab: additionally, crucial, delve, enduring, enhance, fostering, garner, interplay, intricate, landscape, pivotal, showcase, tapestry, testament, underscore, vibrant.
- `Serves as` / `stands as` / `boasts` / `features` → is / has.
- `Not just X, but Y` → say the point.
- Forced threes. Synonym cycling. False `from X to Y` ranges.
- Em dashes: never. Periods or commas only. No parentheses or dash substitutes for the same job.
- Colons: lists/examples only. A colon is never a mid-sentence crutch.
- Bold sparingly. No inline-header lists that restate the line. Sentence-case headings. No decorative emoji. Straight quotes.

## Filler

`In order to` → To. `Due to the fact that` → Because. `It is important to note that` → delete.

## Jargon

Swap abstract metaphor nouns for concrete words (substrate→base, wedge→add, vector→way, gold-plating→more than needed, …).

## Plain speech

Name the mechanism or the number. Leave feeling out. One idea per sentence. Active voice. Strong verbs over adverbs. utilize/leverage→use, facilitate→help, numerous→many.

## Easy-to-read updates and charts

Lead with whether anything needs the reader's click. State what landed, what is moving, and what waits in short grouped bullets. Write calm, everyday words with zero technical clutter unless asked. Show exact numbers and rendered charts or tables when comparing states, sizes, speed, or results.
