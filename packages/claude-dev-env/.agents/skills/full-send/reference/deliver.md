# Step 5: Deliver `FINAL_PROMPT`

Enter ONLY after all three isolated judge loops return verified zero-edit `10/10` results. Verify `FINAL_PROMPT` has zero dangling references or leaked judge notes/scores. Output strictly in this order:

1. Status headline + stacked round counts (from the completed judge rounds, plus brief disclosure only if zero delegation tools existed or a runnable check could not execute):
   Completeness & Quality: N round(s)
   Efficiency & Tightness: M round(s)
   Final Combined Check: K round(s)
2. At-a-Glance Review (plain language, one short line per bullet, no jargon):
   Goal & Deliverable
   Out of Scope
   Key Safeguards
   Done Criteria
3. Copy-ready code block: One short lead line saying the Copy button grabs the full prompt cleanly, followed by `FINAL_PROMPT` inside a single outer fenced code block hard-wrapped at 60 characters per line.
