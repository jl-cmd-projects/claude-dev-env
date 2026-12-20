# Step 2: Audit mode (reviewing an existing prompt)

When the user supplies an existing prompt to harden, inspect it for every autonomy blocker and missing guardrail, fold all fixes directly into `CURRENT_PROMPT`, and run all three isolated subagent judge loops before returning. Mention the key blockers removed briefly in the plain-language summary at delivery.
