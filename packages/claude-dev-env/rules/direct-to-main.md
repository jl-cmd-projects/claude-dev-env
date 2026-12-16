---
paths:
  - "**/skills/pr-lifecycle/**"
---

# Direct to main

**When:** Planning, committing, or opening a pull request for work in more than one piece.

Build large work as small slices. Each slice is its own pull request based on `main`, and it merges before the next slice starts from the updated `main`. A shared helper lands first as its own slice. Later slices import it and never copy it, and no slice removes it. Every slice shows its change working with a functional proof: a test, a command and its output, or a screenshot. A slice that nothing calls yet is allowed when the next slice calls it, and it still shows that code working. Stack pull requests only when every direct-to-main path is proven unworkable, and name each path tried and why it failed in that pull request.

**Enforcement:** `blocking/pull_request_size.py` refuses a pull request over 400 lines, or off `main`, until its body holds `Over 400 lines because <reason>` or `Base is not main because <reason>`.

**Full text:** [guide](../docs/rule-guides/direct-to-main.md). Read it before you stack a pull request.
