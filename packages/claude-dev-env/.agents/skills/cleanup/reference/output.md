# Cleanup Output

Report every item below:

- Resolved target, scope, classification, and mode chosen (`full-mode` with both lanes vs `targeted-mode` naming `speed-focused` or `cleanup-focused`)
- Draft-to-ready status and whether prior approvals survived (PR targets in `full-mode`)
- Shared-helper check on `origin/main`, consolidation performed (files and modules collapsed, production vs tests), reusable-helper line estimate, and PR-size split check (or why none applied)
- Baseline lines vs final lines (split into production and tests), final deletion percentage, and Pass 2 trim before/after lines when Pass 2 ran (report surgical bug fixes separately from bulk code cuts)
- Before/after runtime measurement (interleaved A/B pairs, separate profiler, and startup/import floor in `full-mode`; interleaved A/B timing with named limiter/floor in `targeted-mode` `speed-focused`; targeted timing when executable in `targeted-mode` `cleanup-focused`), slowest step named, structural swap tried, and byte-for-byte parity plus in-memory mutation proofs when Pass 2 ran
- Each finding collected under Fix findings, with its pushed fix commit and test, the file and line that disprove it, or the link to the follow-up pull request that fixes it under the review round cap. If a fix could not be pushed, give the refusal or error
- Kept-block justification (naming remaining files and their AST/algorithm floor) whenever a `full-mode` target stops below 90% deletion and 90% speedup
- Verification commands and results
