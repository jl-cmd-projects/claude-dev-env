# Arm comparisons

## claude-code: baseline-s1 versus no-mcp-servers-s1

Ladder step 1. Model `claude-sonnet-5-5`, reasoning effort `medium`. Unit: one trial, blocked by task. Outcome: cumulative input tokens per trial (uncached, cache write and cache read). Pooled figures sum the per-task means.

| task | baseline trials | treatment trials | baseline mean | treatment mean | baseline min | baseline max | baseline range | difference | reduction factor | exceeds baseline range | complete separation | Mann-Whitney p (treatment lower) | baseline passes | treatment passes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| count-limit-failures | 5 | 5 | 700,668 | 582,488 | 614,715 | 763,441 | 148,726 | 118,181 | 1.20x | no | no | 1/126 (0.0079) | 5/5 | 5/5 |
| find-most-failed-merchant | 5 | 5 | 626,584 | 590,405 | 554,574 | 767,276 | 212,702 | 36,179 | 1.06x | no | no | 1/2 (0.5000) | 5/5 | 5/5 |
| fix-chargeback-parsing | 5 | 5 | 626,170 | 546,944 | 552,158 | 659,598 | 107,440 | 79,226 | 1.14x | no | no | 1/126 (0.0079) | 5/5 | 5/5 |
| fix-rounding-default | 5 | 5 | 795,730 | 657,070 | 712,172 | 874,982 | 162,810 | 138,660 | 1.21x | no | no | 1/63 (0.0159) | 5/5 | 5/5 |
| fix-window-off-by-one | 5 | 5 | 683,762 | 596,144 | 633,616 | 797,133 | 163,517 | 87,619 | 1.15x | no | no | 1/36 (0.0278) | 5/5 | 5/5 |
| resolve-retry-budget | 5 | 5 | 715,836 | 610,234 | 568,306 | 811,564 | 243,258 | 105,603 | 1.17x | no | no | 19/252 (0.0754) | 5/5 | 4/5 |
| trace-file-writer | 5 | 5 | 729,709 | 625,897 | 633,114 | 812,957 | 179,843 | 103,812 | 1.17x | no | no | 1/63 (0.0159) | 5/5 | 5/5 |
| all tasks | 35 | 35 | 4,878,460 | 4,209,181 | - | - | - | 669,279 | 1.16x | 0 of 7 | 0 of 7 | - | 35/35 | 34/35 |

- Baseline passes enough trials to test non-inferiority: yes (pooled passes 35 of 35, minimum 4/5; weakest task count-limit-failures 5 of 5, minimum 3/5)
- Pooled difference exceeds the range of the baseline run totals: yes (difference 669,279, run totals from 4,741,933 to 5,129,045, range 387,112)
- Tasks whose difference exceeds their own baseline range, reported only: 0 of 7
- Non-inferior task success: yes (pooled passes 34 against 35, largest task loss 1, allowed loss 1)
- At least 5 trials per arm in every task: yes
- Arms hold the same trial count in every task: yes
- Arms agree on output_tokens_final: yes
- Both arms ran on one model and reasoning effort: yes (baseline claude-sonnet-5-5 medium; treatment claude-sonnet-5-5 medium)
- Both arms ran on one recorded account_digest: yes (baseline 0d6e4079e367 (35); treatment 0d6e4079e367 (35))
- Each arm ran one arm definition: yes
- Both arms ran on one recorded grader_digest: yes (baseline 965dbd267294 (35); treatment 965dbd267294 (35))

Records digest: `af324334b8f2ee993b0efa064fbb847709a6d36584a7e6386def49572480f6a9`

Verdict: **ship-eligible**
Ladder failure: no

## claude-code: baseline-s1 versus reduced-tool-schema-s1

Ladder step 1. Model `claude-sonnet-5-5`, reasoning effort `medium`. Unit: one trial, blocked by task. Outcome: cumulative input tokens per trial (uncached, cache write and cache read). Pooled figures sum the per-task means.

| task | baseline trials | treatment trials | baseline mean | treatment mean | baseline min | baseline max | baseline range | difference | reduction factor | exceeds baseline range | complete separation | Mann-Whitney p (treatment lower) | baseline passes | treatment passes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| count-limit-failures | 5 | 5 | 700,668 | 1,185,131 | 614,715 | 763,441 | 148,726 | -484,462 | 0.59x | no | no | 1 (1.0000) | 5/5 | 5/5 |
| find-most-failed-merchant | 5 | 5 | 626,584 | 1,187,743 | 554,574 | 767,276 | 212,702 | -561,159 | 0.53x | no | no | 1 (1.0000) | 5/5 | 5/5 |
| fix-chargeback-parsing | 5 | 5 | 626,170 | 1,154,802 | 552,158 | 659,598 | 107,440 | -528,631 | 0.54x | no | no | 1 (1.0000) | 5/5 | 5/5 |
| fix-rounding-default | 5 | 5 | 795,730 | 1,316,217 | 712,172 | 874,982 | 162,810 | -520,488 | 0.60x | no | no | 1 (1.0000) | 5/5 | 5/5 |
| fix-window-off-by-one | 5 | 5 | 683,762 | 1,196,760 | 633,616 | 797,133 | 163,517 | -512,997 | 0.57x | no | no | 1 (1.0000) | 5/5 | 5/5 |
| resolve-retry-budget | 5 | 5 | 715,836 | 1,464,619 | 568,306 | 811,564 | 243,258 | -748,782 | 0.49x | no | no | 1 (1.0000) | 5/5 | 5/5 |
| trace-file-writer | 5 | 5 | 729,709 | 1,273,371 | 633,114 | 812,957 | 179,843 | -543,663 | 0.57x | no | no | 1 (1.0000) | 5/5 | 5/5 |
| all tasks | 35 | 35 | 4,878,460 | 8,778,643 | - | - | - | -3,900,183 | 0.56x | 0 of 7 | 0 of 7 | - | 35/35 | 35/35 |

- Baseline passes enough trials to test non-inferiority: yes (pooled passes 35 of 35, minimum 4/5; weakest task count-limit-failures 5 of 5, minimum 3/5)
- Pooled difference exceeds the range of the baseline run totals: no (difference -3,900,183, run totals from 4,741,933 to 5,129,045, range 387,112)
- Tasks whose difference exceeds their own baseline range, reported only: 0 of 7
- Non-inferior task success: yes (pooled passes 35 against 35, largest task loss 0, allowed loss 1)
- At least 5 trials per arm in every task: yes
- Arms hold the same trial count in every task: yes
- Arms agree on output_tokens_final: yes
- Both arms ran on one model and reasoning effort: yes (baseline claude-sonnet-5-5 medium; treatment claude-sonnet-5-5 medium)
- Both arms ran on one recorded account_digest: yes (baseline 0d6e4079e367 (35); treatment 0d6e4079e367 (35))
- Each arm ran one arm definition: yes
- Both arms ran on one recorded grader_digest: yes (baseline 965dbd267294 (35); treatment 965dbd267294 (35))

Records digest: `b1effb9177ba0dd8821891c176c292d7d8d46e60c27be2a91011a84524f9a46e`

Verdict: **no-effect**
Ladder failure: no

## claude-code: baseline-s1 versus reduced-tools-no-mcp-s1

Ladder step 1. Model `claude-sonnet-5-5`, reasoning effort `medium`. Unit: one trial, blocked by task. Outcome: cumulative input tokens per trial (uncached, cache write and cache read). Pooled figures sum the per-task means.

| task | baseline trials | treatment trials | baseline mean | treatment mean | baseline min | baseline max | baseline range | difference | reduction factor | exceeds baseline range | complete separation | Mann-Whitney p (treatment lower) | baseline passes | treatment passes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| count-limit-failures | 5 | 5 | 700,668 | 92,009 | 614,715 | 763,441 | 148,726 | 608,660 | 7.62x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| find-most-failed-merchant | 5 | 5 | 626,584 | 86,377 | 554,574 | 767,276 | 212,702 | 540,207 | 7.25x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| fix-chargeback-parsing | 5 | 5 | 626,170 | 85,603 | 552,158 | 659,598 | 107,440 | 540,568 | 7.31x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| fix-rounding-default | 5 | 5 | 795,730 | 114,764 | 712,172 | 874,982 | 162,810 | 680,965 | 6.93x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| fix-window-off-by-one | 5 | 5 | 683,762 | 93,593 | 633,616 | 797,133 | 163,517 | 590,170 | 7.31x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| resolve-retry-budget | 5 | 5 | 715,836 | 95,790 | 568,306 | 811,564 | 243,258 | 620,046 | 7.47x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| trace-file-writer | 5 | 5 | 729,709 | 94,441 | 633,114 | 812,957 | 179,843 | 635,268 | 7.73x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| all tasks | 35 | 35 | 4,878,460 | 662,577 | - | - | - | 4,215,883 | 7.36x | 7 of 7 | 7 of 7 | - | 35/35 | 35/35 |

- Baseline passes enough trials to test non-inferiority: yes (pooled passes 35 of 35, minimum 4/5; weakest task count-limit-failures 5 of 5, minimum 3/5)
- Pooled difference exceeds the range of the baseline run totals: yes (difference 4,215,883, run totals from 4,741,933 to 5,129,045, range 387,112)
- Tasks whose difference exceeds their own baseline range, reported only: 7 of 7
- Non-inferior task success: yes (pooled passes 35 against 35, largest task loss 0, allowed loss 1)
- At least 5 trials per arm in every task: yes
- Arms hold the same trial count in every task: yes
- Arms agree on output_tokens_final: yes
- Both arms ran on one model and reasoning effort: yes (baseline claude-sonnet-5-5 medium; treatment claude-sonnet-5-5 medium)
- Both arms ran on one recorded account_digest: yes (baseline 0d6e4079e367 (35); treatment 0d6e4079e367 (35))
- Each arm ran one arm definition: yes
- Both arms ran on one recorded grader_digest: yes (baseline 965dbd267294 (35); treatment 965dbd267294 (35))

Records digest: `87a8da1f159ce72d3fe81eff2c1eaa8bda166a79169890d1eddcbc44fad81c6e`

Verdict: **ship-eligible**
Ladder failure: no

## Ladder summary

| harness | ladder step | model | reasoning effort | baseline | treatment | verdict | ladder failure |
| --- | ---: | --- | --- | --- | --- | --- | --- |
| claude-code | 1 | claude-sonnet-5-5 | medium | baseline-s1 | no-mcp-servers-s1 | ship-eligible | no |
| claude-code | 1 | claude-sonnet-5-5 | medium | baseline-s1 | reduced-tool-schema-s1 | no-effect | no |
| claude-code | 1 | claude-sonnet-5-5 | medium | baseline-s1 | reduced-tools-no-mcp-s1 | ship-eligible | no |

- claude-code step 1: undecided (not compared yet: batched-turns-s1, lean-prefix-s1, output-hygiene-s1, tool-output-compaction-s1)
