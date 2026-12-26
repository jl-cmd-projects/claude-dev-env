---
name: efficient-review
description: Use /efficient-review to review the current branch using the installed runtime plan.
---

Run `python -m tools.efficient_review plan` here. On Claude pass the review task on stdin to the printed command. Else apply [criteria](reference/criteria.md) directly. Verify findings against code. Re-verify each repaired head before push. Follow the repository’s review cap. Outside preset repositories, count pre-PR reviews toward four rounds. Only security findings extend the cap.
