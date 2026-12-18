---
paths:
  - "**/skills/pr-lifecycle/**"
---

# Direct to main

**When:** Planning work, briefing a worker, committing, or opening a pull request.

Build work as slices, each its own pull request:

1. **Size.** Aim for 400 changed lines or fewer, tests included.
2. **Base.** Each one targets `main`.
3. **One item.** Each one adds one functional item.
4. **Proof.** Each one carries an end-to-end proof: the result a user or caller sees through the entry point they use, before and after the change.
5. **Tests.** The end-to-end proof comes first. Add a unit test only for behavior that proof cannot reach.

Write these five points into every worker brief. Cut every slice from `main` so it works there alone, and open each slice as soon as it is ready, alongside the others; never hold a ready slice until another pull request merges. A slice waits only when it calls code that another open pull request adds, and then the plan names that function or file. Cut again so no slice waits where you can. A shared helper lands first as its own slice. Later slices import it and never copy it, and no slice removes it. A slice that nothing calls yet is allowed when the next slice calls it, and it still shows that code working. Stack pull requests only when every direct-to-main path is proven unworkable, and name each path tried and why it failed in that pull request.

**Enforcement:** `blocking/pull_request_size.py` refuses a pull request over 400 lines, or off `main`, whose body lacks `Over 400 lines because <reason>` or `Base is not main because <reason>`.

**Full text:** [guide](../docs/rule-guides/direct-to-main.md). Read it before you stack a pull request.
