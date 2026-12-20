# Step 3: Shared judge loop engine (Loops 1-3)

Each loop tracks `ROUND_COUNT`, `HIGH_WATER_MARK`, `NO_PROGRESS_COUNT`, and `BEST_PROMPT` (`SCORE` in Loops 1-2, `COMBINED_SCORE` in Loop 3). Every round runs in a brand-new isolated subagent whenever delegation tools exist.

After each accepted round: `ROUND_COUNT` goes up by 1. When the round's score is above `HIGH_WATER_MARK`, set `HIGH_WATER_MARK` to that score, save the round's `REPAIRED_PROMPT` as `BEST_PROMPT`, and reset `NO_PROGRESS_COUNT = 0`. Otherwise add 1 to `NO_PROGRESS_COUNT`. An accepted round's `REPAIRED_PROMPT` becomes the next round's `CURRENT_PROMPT`. A loop's output is the prompt of its exit round; `BEST_PROMPT` is the fallback record of the highest-scoring prompt so far.

1. Validate: Require every output field, integer score(s) `1-10`, non-empty `EQUIVALENCE_PROOF` (Loops 2-3), and `COMBINED_SCORE == min(COVERAGE_SCORE, EFFICIENCY_SCORE)` (Loop 3). Reject malformed outputs (e.g., `10/10` with non-`None` gaps, or `< 10` with `UNCHANGED`) and retry with a fresh subagent without incrementing `ROUND_COUNT`.
2. Verify runnable checks (Loops 2-3): Run any executable checks flagged by a judge before accepting edits. If a check fails, reject `REPAIRED_PROMPT` and keep pre-edit `CURRENT_PROMPT`. If a check cannot run here, require a concrete Differential Equivalence Matrix and disclose it on delivery.
3. Omitted requirement recovery (Loops 2-3): If a judge spots a dropped requirement from `ORIGINAL_ASK` or `SCOPE_TRANSCRIPT`, restore it, append it to `FROZEN_OUTCOME_CONTRACT`, reset `HIGH_WATER_MARK = 0` and `NO_PROGRESS_COUNT = 0`, and launch a new fresh judge subagent.
4. Zero-edit 10/10 exit: Exit only when gaps are `None` AND `REPAIRED_PROMPT` is `UNCHANGED`. If a judge returns `10/10` with edits, cap effective score at `9` and continue.
5. Plateau recovery (never pause): If `NO_PROGRESS_COUNT >= 3`, synthesize all remaining gaps into `CURRENT_PROMPT`, reset `NO_PROGRESS_COUNT = 0`, and launch the next fresh judge subagent automatically.
