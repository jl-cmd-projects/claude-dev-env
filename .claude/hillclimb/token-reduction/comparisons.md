# Arm comparisons

## claude-code: baseline-s1 versus batched-turns-s1

Ladder step 1. Model `claude-sonnet-5-5`, reasoning effort `medium`. Unit: one trial, blocked by task. Outcome: cumulative input tokens per trial (uncached, cache write and cache read). Pooled figures sum the per-task means.

| task | baseline trials | treatment trials | baseline mean | treatment mean | baseline min | baseline max | baseline range | difference | reduction factor | exceeds baseline range | complete separation | Mann-Whitney p (treatment lower) | baseline passes | treatment passes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| count-limit-failures | 5 | 5 | 700,668 | 46,741 | 614,715 | 763,441 | 148,726 | 653,927 | 14.99x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| find-most-failed-merchant | 5 | 5 | 626,584 | 49,565 | 554,574 | 767,276 | 212,702 | 577,019 | 12.64x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| fix-chargeback-parsing | 5 | 5 | 626,170 | 54,679 | 552,158 | 659,598 | 107,440 | 571,491 | 11.45x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| fix-rounding-default | 5 | 5 | 795,730 | 74,415 | 712,172 | 874,982 | 162,810 | 721,314 | 10.69x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| fix-window-off-by-one | 5 | 5 | 683,762 | 62,697 | 633,616 | 797,133 | 163,517 | 621,066 | 10.91x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| resolve-retry-budget | 5 | 5 | 715,836 | 52,632 | 568,306 | 811,564 | 243,258 | 663,205 | 13.60x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| trace-file-writer | 5 | 5 | 729,709 | 53,983 | 633,114 | 812,957 | 179,843 | 675,726 | 13.52x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| all tasks | 35 | 35 | 4,878,460 | 394,711 | - | - | - | 4,483,749 | 12.36x | 7 of 7 | 7 of 7 | - | 35/35 | 35/35 |

- Baseline passes enough trials to test non-inferiority: yes (pooled passes 35 of 35, minimum 4/5; weakest task count-limit-failures 5 of 5, minimum 3/5)
- Pooled difference exceeds the range of the baseline run totals: yes (difference 4,483,749, run totals from 4,741,933 to 5,129,045, range 387,112)
- Tasks whose difference exceeds their own baseline range, reported only: 7 of 7
- Non-inferior task success: yes (pooled passes 35 against 35, largest task loss 0, allowed loss 1)
- At least 5 trials per arm in every task: yes
- Arms hold the same trial count in every task: yes
- Arms agree on output_tokens_final: yes
- Both arms ran on one model and reasoning effort: yes (baseline claude-sonnet-5-5 medium; treatment claude-sonnet-5-5 medium)
- Both arms ran on one recorded account_digest: yes (baseline 0d6e4079e367 (35); treatment 0d6e4079e367 (35))
- Each arm ran one arm definition: yes
- Both arms ran on one recorded grader_digest: yes (baseline 965dbd267294 (35); treatment 965dbd267294 (35))

Records digest: `d14a8826b164be9757780c54aafd9cb31b544978e75635a338a7d36018bbef2c`

Verdict: **ship-eligible**
Ladder failure: no

## claude-code: baseline-s1 versus cold-unattended-s1

Ladder step 1. Model `claude-sonnet-5-5`, reasoning effort `medium`. Unit: one trial, blocked by task. Outcome: cumulative input tokens per trial (uncached, cache write and cache read). Pooled figures sum the per-task means.

| task | baseline trials | treatment trials | baseline mean | treatment mean | baseline min | baseline max | baseline range | difference | reduction factor | exceeds baseline range | complete separation | Mann-Whitney p (treatment lower) | baseline passes | treatment passes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| count-limit-failures | 5 | 5 | 700,668 | 62,282 | 614,715 | 763,441 | 148,726 | 638,386 | 11.25x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| find-most-failed-merchant | 5 | 5 | 626,584 | 54,944 | 554,574 | 767,276 | 212,702 | 571,640 | 11.40x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| fix-chargeback-parsing | 5 | 5 | 626,170 | 51,863 | 552,158 | 659,598 | 107,440 | 574,307 | 12.07x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| fix-rounding-default | 5 | 5 | 795,730 | 70,935 | 712,172 | 874,982 | 162,810 | 724,794 | 11.22x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| fix-window-off-by-one | 5 | 5 | 683,762 | 57,525 | 633,616 | 797,133 | 163,517 | 626,237 | 11.89x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| resolve-retry-budget | 5 | 5 | 715,836 | 62,891 | 568,306 | 811,564 | 243,258 | 652,946 | 11.38x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| trace-file-writer | 5 | 5 | 729,709 | 71,603 | 633,114 | 812,957 | 179,843 | 658,106 | 10.19x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| all tasks | 35 | 35 | 4,878,460 | 432,044 | - | - | - | 4,446,416 | 11.29x | 7 of 7 | 7 of 7 | - | 35/35 | 35/35 |

- Baseline passes enough trials to test non-inferiority: yes (pooled passes 35 of 35, minimum 4/5; weakest task count-limit-failures 5 of 5, minimum 3/5)
- Pooled difference exceeds the range of the baseline run totals: yes (difference 4,446,416, run totals from 4,741,933 to 5,129,045, range 387,112)
- Tasks whose difference exceeds their own baseline range, reported only: 7 of 7
- Non-inferior task success: yes (pooled passes 35 against 35, largest task loss 0, allowed loss 1)
- At least 5 trials per arm in every task: yes
- Arms hold the same trial count in every task: yes
- Arms agree on output_tokens_final: yes
- Both arms ran on one model and reasoning effort: yes (baseline claude-sonnet-5-5 medium; treatment claude-sonnet-5-5 medium)
- Both arms ran on one recorded account_digest: yes (baseline 0d6e4079e367 (35); treatment 0d6e4079e367 (35))
- Each arm ran one arm definition: yes
- Both arms ran on one recorded grader_digest: yes (baseline 965dbd267294 (35); treatment 965dbd267294 (35))

Records digest: `b26a33751428b0c6e5c3318c5089d64d9417d6cb797c9199362e25958894da82`

Verdict: **ship-eligible**
Ladder failure: no

## claude-code: baseline-s1 versus lean-prefix-s1

Ladder step 1. Model `claude-sonnet-5-5`, reasoning effort `medium`. Unit: one trial, blocked by task. Outcome: cumulative input tokens per trial (uncached, cache write and cache read). Pooled figures sum the per-task means.

| task | baseline trials | treatment trials | baseline mean | treatment mean | baseline min | baseline max | baseline range | difference | reduction factor | exceeds baseline range | complete separation | Mann-Whitney p (treatment lower) | baseline passes | treatment passes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| count-limit-failures | 5 | 5 | 700,668 | 62,234 | 614,715 | 763,441 | 148,726 | 638,435 | 11.26x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| find-most-failed-merchant | 5 | 5 | 626,584 | 51,149 | 554,574 | 767,276 | 212,702 | 575,435 | 12.25x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| fix-chargeback-parsing | 5 | 5 | 626,170 | 56,683 | 552,158 | 659,598 | 107,440 | 569,488 | 11.05x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| fix-rounding-default | 5 | 5 | 795,730 | 79,129 | 712,172 | 874,982 | 162,810 | 716,600 | 10.06x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| fix-window-off-by-one | 5 | 5 | 683,762 | 63,304 | 633,616 | 797,133 | 163,517 | 620,459 | 10.80x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| resolve-retry-budget | 5 | 5 | 715,836 | 65,377 | 568,306 | 811,564 | 243,258 | 650,459 | 10.95x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| trace-file-writer | 5 | 5 | 729,709 | 58,083 | 633,114 | 812,957 | 179,843 | 671,626 | 12.56x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| all tasks | 35 | 35 | 4,878,460 | 435,958 | - | - | - | 4,442,502 | 11.19x | 7 of 7 | 7 of 7 | - | 35/35 | 35/35 |

- Baseline passes enough trials to test non-inferiority: yes (pooled passes 35 of 35, minimum 4/5; weakest task count-limit-failures 5 of 5, minimum 3/5)
- Pooled difference exceeds the range of the baseline run totals: yes (difference 4,442,502, run totals from 4,741,933 to 5,129,045, range 387,112)
- Tasks whose difference exceeds their own baseline range, reported only: 7 of 7
- Non-inferior task success: yes (pooled passes 35 against 35, largest task loss 0, allowed loss 1)
- At least 5 trials per arm in every task: yes
- Arms hold the same trial count in every task: yes
- Arms agree on output_tokens_final: yes
- Both arms ran on one model and reasoning effort: yes (baseline claude-sonnet-5-5 medium; treatment claude-sonnet-5-5 medium)
- Both arms ran on one recorded account_digest: yes (baseline 0d6e4079e367 (35); treatment 0d6e4079e367 (35))
- Each arm ran one arm definition: yes
- Both arms ran on one recorded grader_digest: yes (baseline 965dbd267294 (35); treatment 965dbd267294 (35))

Records digest: `9ba605edaa10133065f547741adbc744c63cc696095e518d35d50089d9a04356`

Verdict: **ship-eligible**
Ladder failure: no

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

## claude-code: baseline-s1 versus output-hygiene-s1

Ladder step 1. Model `claude-sonnet-5-5`, reasoning effort `medium`. Unit: one trial, blocked by task. Outcome: cumulative input tokens per trial (uncached, cache write and cache read). Pooled figures sum the per-task means.

| task | baseline trials | treatment trials | baseline mean | treatment mean | baseline min | baseline max | baseline range | difference | reduction factor | exceeds baseline range | complete separation | Mann-Whitney p (treatment lower) | baseline passes | treatment passes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| count-limit-failures | 5 | 5 | 700,668 | 55,270 | 614,715 | 763,441 | 148,726 | 645,399 | 12.68x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| find-most-failed-merchant | 5 | 5 | 626,584 | 62,741 | 554,574 | 767,276 | 212,702 | 563,843 | 9.99x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| fix-chargeback-parsing | 5 | 5 | 626,170 | 50,696 | 552,158 | 659,598 | 107,440 | 575,474 | 12.35x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| fix-rounding-default | 5 | 5 | 795,730 | 76,970 | 712,172 | 874,982 | 162,810 | 718,760 | 10.34x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| fix-window-off-by-one | 5 | 5 | 683,762 | 64,710 | 633,616 | 797,133 | 163,517 | 619,053 | 10.57x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| resolve-retry-budget | 5 | 5 | 715,836 | 68,953 | 568,306 | 811,564 | 243,258 | 646,884 | 10.38x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| trace-file-writer | 5 | 5 | 729,709 | 58,504 | 633,114 | 812,957 | 179,843 | 671,205 | 12.47x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| all tasks | 35 | 35 | 4,878,460 | 437,843 | - | - | - | 4,440,617 | 11.14x | 7 of 7 | 7 of 7 | - | 35/35 | 35/35 |

- Baseline passes enough trials to test non-inferiority: yes (pooled passes 35 of 35, minimum 4/5; weakest task count-limit-failures 5 of 5, minimum 3/5)
- Pooled difference exceeds the range of the baseline run totals: yes (difference 4,440,617, run totals from 4,741,933 to 5,129,045, range 387,112)
- Tasks whose difference exceeds their own baseline range, reported only: 7 of 7
- Non-inferior task success: yes (pooled passes 35 against 35, largest task loss 0, allowed loss 1)
- At least 5 trials per arm in every task: yes
- Arms hold the same trial count in every task: yes
- Arms agree on output_tokens_final: yes
- Both arms ran on one model and reasoning effort: yes (baseline claude-sonnet-5-5 medium; treatment claude-sonnet-5-5 medium)
- Both arms ran on one recorded account_digest: yes (baseline 0d6e4079e367 (35); treatment 0d6e4079e367 (35))
- Each arm ran one arm definition: yes
- Both arms ran on one recorded grader_digest: yes (baseline 965dbd267294 (35); treatment 965dbd267294 (35))

Records digest: `64f5a1a53ea5b6080f3bd13b5d870adf572ffa56e12474f577bca0045bd2c77c`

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

## claude-code: baseline-s1 versus tool-output-compaction-s1

Ladder step 1. Model `claude-sonnet-5-5`, reasoning effort `medium`. Unit: one trial, blocked by task. Outcome: cumulative input tokens per trial (uncached, cache write and cache read). Pooled figures sum the per-task means.

| task | baseline trials | treatment trials | baseline mean | treatment mean | baseline min | baseline max | baseline range | difference | reduction factor | exceeds baseline range | complete separation | Mann-Whitney p (treatment lower) | baseline passes | treatment passes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| count-limit-failures | 5 | 5 | 700,668 | 71,012 | 614,715 | 763,441 | 148,726 | 629,656 | 9.87x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| find-most-failed-merchant | 5 | 5 | 626,584 | 62,394 | 554,574 | 767,276 | 212,702 | 564,190 | 10.04x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| fix-chargeback-parsing | 5 | 5 | 626,170 | 48,144 | 552,158 | 659,598 | 107,440 | 578,026 | 13.01x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| fix-rounding-default | 5 | 5 | 795,730 | 82,783 | 712,172 | 874,982 | 162,810 | 712,947 | 9.61x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| fix-window-off-by-one | 5 | 5 | 683,762 | 61,938 | 633,616 | 797,133 | 163,517 | 621,824 | 11.04x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| resolve-retry-budget | 5 | 5 | 715,836 | 76,650 | 568,306 | 811,564 | 243,258 | 639,187 | 9.34x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| trace-file-writer | 5 | 5 | 729,709 | 66,606 | 633,114 | 812,957 | 179,843 | 663,103 | 10.96x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| all tasks | 35 | 35 | 4,878,460 | 469,527 | - | - | - | 4,408,933 | 10.39x | 7 of 7 | 7 of 7 | - | 35/35 | 35/35 |

- Baseline passes enough trials to test non-inferiority: yes (pooled passes 35 of 35, minimum 4/5; weakest task count-limit-failures 5 of 5, minimum 3/5)
- Pooled difference exceeds the range of the baseline run totals: yes (difference 4,408,933, run totals from 4,741,933 to 5,129,045, range 387,112)
- Tasks whose difference exceeds their own baseline range, reported only: 7 of 7
- Non-inferior task success: yes (pooled passes 35 against 35, largest task loss 0, allowed loss 1)
- At least 5 trials per arm in every task: yes
- Arms hold the same trial count in every task: yes
- Arms agree on output_tokens_final: yes
- Both arms ran on one model and reasoning effort: yes (baseline claude-sonnet-5-5 medium; treatment claude-sonnet-5-5 medium)
- Both arms ran on one recorded account_digest: yes (baseline 0d6e4079e367 (35); treatment 0d6e4079e367 (35))
- Each arm ran one arm definition: yes
- Both arms ran on one recorded grader_digest: yes (baseline 965dbd267294 (35); treatment 965dbd267294 (35))

Records digest: `ef42db6e2fc9b76c75a5f49cca324ba129a4c3c2df6bc13ead99bc815f27d7b2`

Verdict: **ship-eligible**
Ladder failure: no

## claude-code: lean-prefix-s1 versus batched-turns-s1

Ladder step 1. Model `claude-sonnet-5-5`, reasoning effort `medium`. Unit: one trial, blocked by task. Outcome: cumulative input tokens per trial (uncached, cache write and cache read). Pooled figures sum the per-task means.

Reference pair: `batched-turns-s1` names `lean-prefix-s1` as its pre-registered reference arm, so `lean-prefix-s1` takes the baseline role and the noise floor is the range of `lean-prefix-s1`'s own run totals.

| task | baseline trials | treatment trials | baseline mean | treatment mean | baseline min | baseline max | baseline range | difference | reduction factor | exceeds baseline range | complete separation | Mann-Whitney p (treatment lower) | baseline passes | treatment passes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| count-limit-failures | 5 | 5 | 62,234 | 46,741 | 53,370 | 64,957 | 11,587 | 15,493 | 1.33x | yes | no | 1/63 (0.0159) | 5/5 | 5/5 |
| find-most-failed-merchant | 5 | 5 | 51,149 | 49,565 | 43,341 | 57,251 | 13,910 | 1,584 | 1.03x | no | no | 29/84 (0.3452) | 5/5 | 5/5 |
| fix-chargeback-parsing | 5 | 5 | 56,683 | 54,679 | 55,757 | 57,305 | 1,548 | 2,003 | 1.04x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| fix-rounding-default | 5 | 5 | 79,129 | 74,415 | 48,858 | 111,988 | 63,130 | 4,714 | 1.06x | no | no | 53/126 (0.4206) | 5/5 | 5/5 |
| fix-window-off-by-one | 5 | 5 | 63,304 | 62,697 | 53,613 | 71,162 | 17,549 | 607 | 1.01x | no | no | 23/84 (0.2738) | 5/5 | 5/5 |
| resolve-retry-budget | 5 | 5 | 65,377 | 52,632 | 47,604 | 76,186 | 28,582 | 12,745 | 1.24x | no | no | 1/21 (0.0476) | 5/5 | 5/5 |
| trace-file-writer | 5 | 5 | 58,083 | 53,983 | 57,904 | 58,427 | 523 | 4,100 | 1.08x | yes | no | 29/84 (0.3452) | 5/5 | 5/5 |
| all tasks | 35 | 35 | 435,958 | 394,711 | - | - | - | 41,247 | 1.10x | 3 of 7 | 1 of 7 | - | 35/35 | 35/35 |

- Baseline passes enough trials to test non-inferiority: yes (pooled passes 35 of 35, minimum 4/5; weakest task count-limit-failures 5 of 5, minimum 3/5)
- Pooled difference exceeds the range of the baseline run totals: no (difference 41,247, run totals from 408,344 to 467,375, range 59,031)
- Tasks whose difference exceeds their own baseline range, reported only: 3 of 7
- Non-inferior task success: yes (pooled passes 35 against 35, largest task loss 0, allowed loss 1)
- At least 5 trials per arm in every task: yes
- Arms hold the same trial count in every task: yes
- Arms agree on output_tokens_final: yes
- Both arms ran on one model and reasoning effort: yes (baseline claude-sonnet-5-5 medium; treatment claude-sonnet-5-5 medium)
- Both arms ran on one recorded account_digest: yes (baseline 0d6e4079e367 (35); treatment 0d6e4079e367 (35))
- Each arm ran one arm definition: yes
- Both arms ran on one recorded grader_digest: yes (baseline 965dbd267294 (35); treatment 965dbd267294 (35))

Records digest: `1569c050f356f30b067ef0cd6e1915a609648c5d63ac93aa6a913051ef5562dd`

Verdict: **no-effect**

## claude-code: lean-prefix-s1 versus output-hygiene-s1

Ladder step 1. Model `claude-sonnet-5-5`, reasoning effort `medium`. Unit: one trial, blocked by task. Outcome: cumulative input tokens per trial (uncached, cache write and cache read). Pooled figures sum the per-task means.

Reference pair: `output-hygiene-s1` names `lean-prefix-s1` as its pre-registered reference arm, so `lean-prefix-s1` takes the baseline role and the noise floor is the range of `lean-prefix-s1`'s own run totals.

| task | baseline trials | treatment trials | baseline mean | treatment mean | baseline min | baseline max | baseline range | difference | reduction factor | exceeds baseline range | complete separation | Mann-Whitney p (treatment lower) | baseline passes | treatment passes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| count-limit-failures | 5 | 5 | 62,234 | 55,270 | 53,370 | 64,957 | 11,587 | 6,964 | 1.13x | no | no | 1/63 (0.0159) | 5/5 | 5/5 |
| find-most-failed-merchant | 5 | 5 | 51,149 | 62,741 | 43,341 | 57,251 | 13,910 | -11,592 | 0.82x | no | no | 62/63 (0.9841) | 5/5 | 5/5 |
| fix-chargeback-parsing | 5 | 5 | 56,683 | 50,696 | 55,757 | 57,305 | 1,548 | 5,986 | 1.12x | yes | no | 1/126 (0.0079) | 5/5 | 5/5 |
| fix-rounding-default | 5 | 5 | 79,129 | 76,970 | 48,858 | 111,988 | 63,130 | 2,159 | 1.03x | no | no | 73/126 (0.5794) | 5/5 | 5/5 |
| fix-window-off-by-one | 5 | 5 | 63,304 | 64,710 | 53,613 | 71,162 | 17,549 | -1,406 | 0.98x | no | no | 1/2 (0.5000) | 5/5 | 5/5 |
| resolve-retry-budget | 5 | 5 | 65,377 | 68,953 | 47,604 | 76,186 | 28,582 | -3,576 | 0.95x | no | no | 1/2 (0.5000) | 5/5 | 5/5 |
| trace-file-writer | 5 | 5 | 58,083 | 58,504 | 57,904 | 58,427 | 523 | -421 | 0.99x | no | no | 62/63 (0.9841) | 5/5 | 5/5 |
| all tasks | 35 | 35 | 435,958 | 437,843 | - | - | - | -1,885 | 1.00x | 1 of 7 | 0 of 7 | - | 35/35 | 35/35 |

- Baseline passes enough trials to test non-inferiority: yes (pooled passes 35 of 35, minimum 4/5; weakest task count-limit-failures 5 of 5, minimum 3/5)
- Pooled difference exceeds the range of the baseline run totals: no (difference -1,885, run totals from 408,344 to 467,375, range 59,031)
- Tasks whose difference exceeds their own baseline range, reported only: 1 of 7
- Non-inferior task success: yes (pooled passes 35 against 35, largest task loss 0, allowed loss 1)
- At least 5 trials per arm in every task: yes
- Arms hold the same trial count in every task: yes
- Arms agree on output_tokens_final: yes
- Both arms ran on one model and reasoning effort: yes (baseline claude-sonnet-5-5 medium; treatment claude-sonnet-5-5 medium)
- Both arms ran on one recorded account_digest: yes (baseline 0d6e4079e367 (35); treatment 0d6e4079e367 (35))
- Each arm ran one arm definition: yes
- Both arms ran on one recorded grader_digest: yes (baseline 965dbd267294 (35); treatment 965dbd267294 (35))

Records digest: `77b2b7222406742811afbc881072c62e47ae17dfc0aac549b42c8f42dd110d69`

Verdict: **no-effect**

## claude-code: lean-prefix-s1 versus tool-output-compaction-s1

Ladder step 1. Model `claude-sonnet-5-5`, reasoning effort `medium`. Unit: one trial, blocked by task. Outcome: cumulative input tokens per trial (uncached, cache write and cache read). Pooled figures sum the per-task means.

Reference pair: `tool-output-compaction-s1` names `lean-prefix-s1` as its pre-registered reference arm, so `lean-prefix-s1` takes the baseline role and the noise floor is the range of `lean-prefix-s1`'s own run totals.

| task | baseline trials | treatment trials | baseline mean | treatment mean | baseline min | baseline max | baseline range | difference | reduction factor | exceeds baseline range | complete separation | Mann-Whitney p (treatment lower) | baseline passes | treatment passes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| count-limit-failures | 5 | 5 | 62,234 | 71,012 | 53,370 | 64,957 | 11,587 | -8,779 | 0.88x | no | no | 71/84 (0.8452) | 5/5 | 5/5 |
| find-most-failed-merchant | 5 | 5 | 51,149 | 62,394 | 43,341 | 57,251 | 13,910 | -11,245 | 0.82x | no | no | 62/63 (0.9841) | 5/5 | 5/5 |
| fix-chargeback-parsing | 5 | 5 | 56,683 | 48,144 | 55,757 | 57,305 | 1,548 | 8,538 | 1.18x | yes | no | 1/63 (0.0159) | 5/5 | 5/5 |
| fix-rounding-default | 5 | 5 | 79,129 | 82,783 | 48,858 | 111,988 | 63,130 | -3,653 | 0.96x | no | no | 55/84 (0.6548) | 5/5 | 5/5 |
| fix-window-off-by-one | 5 | 5 | 63,304 | 61,938 | 53,613 | 71,162 | 17,549 | 1,365 | 1.02x | no | no | 1/2 (0.5000) | 5/5 | 5/5 |
| resolve-retry-budget | 5 | 5 | 65,377 | 76,650 | 47,604 | 76,186 | 28,582 | -11,273 | 0.85x | no | no | 199/252 (0.7897) | 5/5 | 5/5 |
| trace-file-writer | 5 | 5 | 58,083 | 66,606 | 57,904 | 58,427 | 523 | -8,523 | 0.87x | no | no | 20/21 (0.9524) | 5/5 | 5/5 |
| all tasks | 35 | 35 | 435,958 | 469,527 | - | - | - | -33,569 | 0.93x | 1 of 7 | 0 of 7 | - | 35/35 | 35/35 |

- Baseline passes enough trials to test non-inferiority: yes (pooled passes 35 of 35, minimum 4/5; weakest task count-limit-failures 5 of 5, minimum 3/5)
- Pooled difference exceeds the range of the baseline run totals: no (difference -33,569, run totals from 408,344 to 467,375, range 59,031)
- Tasks whose difference exceeds their own baseline range, reported only: 1 of 7
- Non-inferior task success: yes (pooled passes 35 against 35, largest task loss 0, allowed loss 1)
- At least 5 trials per arm in every task: yes
- Arms hold the same trial count in every task: yes
- Arms agree on output_tokens_final: yes
- Both arms ran on one model and reasoning effort: yes (baseline claude-sonnet-5-5 medium; treatment claude-sonnet-5-5 medium)
- Both arms ran on one recorded account_digest: yes (baseline 0d6e4079e367 (35); treatment 0d6e4079e367 (35))
- Each arm ran one arm definition: yes
- Both arms ran on one recorded grader_digest: yes (baseline 965dbd267294 (35); treatment 965dbd267294 (35))

Records digest: `2a65fa87f5da18b54ff13611be6528b401b5615efdd0d445f123f5fbb2809b97`

Verdict: **no-effect**

## claude-web: baseline-s1 versus all-off-s1

Ladder step 1. Model `claude-sonnet-5-5`, reasoning effort `medium`. Unit: one trial, blocked by task. Outcome: cumulative input tokens per trial (uncached, cache write and cache read). Pooled figures sum the per-task means.

| task | baseline trials | treatment trials | baseline mean | treatment mean | baseline min | baseline max | baseline range | difference | reduction factor | exceeds baseline range | complete separation | Mann-Whitney p (treatment lower) | baseline passes | treatment passes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| count-limit-failures | 5 | 5 | 598,026 | 506,155 | 587,070 | 608,986 | 21,916 | 91,871 | 1.18x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| find-most-failed-merchant | 5 | 5 | 719,334 | 503,238 | 590,528 | 757,500 | 166,972 | 216,096 | 1.43x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| resolve-retry-budget | 5 | 5 | 611,584 | 490,012 | 596,498 | 632,771 | 36,273 | 121,572 | 1.25x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| sum-settled-cents | 5 | 5 | 749,670 | 526,274 | 736,494 | 758,468 | 21,974 | 223,396 | 1.42x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| trace-file-writer | 5 | 5 | 695,531 | 526,853 | 589,809 | 762,037 | 172,228 | 168,678 | 1.32x | no | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| all tasks | 25 | 25 | 3,374,146 | 2,552,532 | - | - | - | 821,614 | 1.32x | 4 of 5 | 5 of 5 | - | 25/25 | 25/25 |

- Baseline passes enough trials to test non-inferiority: yes (pooled passes 25 of 25, minimum 4/5; weakest task count-limit-failures 5 of 5, minimum 3/5)
- Pooled difference exceeds the range of the baseline run totals: yes (difference 821,614, run totals from 3,130,641 to 3,518,787, range 388,146)
- Tasks whose difference exceeds their own baseline range, reported only: 4 of 5
- Non-inferior task success: yes (pooled passes 25 against 25, largest task loss 0, allowed loss 1)
- At least 5 trials per arm in every task: yes
- Arms hold the same trial count in every task: yes
- Arms agree on output_tokens_final: yes
- Both arms ran on one model and reasoning effort: yes (baseline claude-sonnet-5-5 medium; treatment claude-sonnet-5-5 medium)
- Both arms ran on one recorded account_digest: yes (baseline 0d6e4079e367 (25); treatment 0d6e4079e367 (25))
- Each arm ran one arm definition: yes
- Both arms ran on one recorded grader_digest: yes (baseline 965dbd267294 (25); treatment 965dbd267294 (25))

Records digest: `3154dcd8064c77b3b28fd60bec8e567c39869bcd5fe3c6904b47ebcf8e830159`

Verdict: **ship-eligible**
Ladder failure: no

## codex-cli: baseline-s1 versus no-user-config-s1

Ladder step 1. Model `gpt-6.2-sol`, reasoning effort `medium`. Unit: one trial, blocked by task. Outcome: cumulative input tokens per trial (uncached, cache write and cache read). Pooled figures sum the per-task means.

| task | baseline trials | treatment trials | baseline mean | treatment mean | baseline min | baseline max | baseline range | difference | reduction factor | exceeds baseline range | complete separation | Mann-Whitney p (treatment lower) | baseline passes | treatment passes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| count-limit-failures | 5 | 5 | 331,104 | 287,163 | 277,908 | 376,869 | 98,961 | 43,941 | 1.15x | no | no | 13/84 (0.1548) | 5/5 | 5/5 |
| find-most-failed-merchant | 5 | 5 | 353,389 | 346,298 | 284,979 | 397,845 | 112,866 | 7,092 | 1.02x | no | no | 23/84 (0.2738) | 5/5 | 5/5 |
| fix-chargeback-parsing | 5 | 5 | 989,672 | 877,942 | 846,455 | 1,149,572 | 303,117 | 111,730 | 1.13x | no | no | 1/21 (0.0476) | 5/5 | 5/5 |
| fix-rounding-default | 5 | 5 | 1,083,015 | 998,766 | 893,980 | 1,268,662 | 374,682 | 84,249 | 1.08x | no | no | 53/252 (0.2103) | 5/5 | 5/5 |
| fix-window-off-by-one | 5 | 5 | 954,659 | 747,372 | 858,560 | 1,032,977 | 174,417 | 207,287 | 1.28x | yes | no | 1/21 (0.0476) | 5/5 | 5/5 |
| resolve-retry-budget | 5 | 5 | 416,476 | 413,149 | 357,542 | 504,565 | 147,023 | 3,327 | 1.01x | no | no | 53/126 (0.4206) | 5/5 | 5/5 |
| trace-file-writer | 5 | 5 | 363,255 | 367,793 | 322,327 | 401,345 | 79,018 | -4,538 | 0.99x | no | no | 53/126 (0.4206) | 5/5 | 5/5 |
| all tasks | 35 | 35 | 4,491,570 | 4,038,484 | - | - | - | 453,087 | 1.11x | 1 of 7 | 0 of 7 | - | 35/35 | 35/35 |

- Baseline passes enough trials to test non-inferiority: yes (pooled passes 35 of 35, minimum 4/5; weakest task count-limit-failures 5 of 5, minimum 3/5)
- Pooled difference exceeds the range of the baseline run totals: no (difference 453,087, run totals from 3,966,903 to 4,913,187, range 946,284)
- Tasks whose difference exceeds their own baseline range, reported only: 1 of 7
- Non-inferior task success: yes (pooled passes 35 against 35, largest task loss 0, allowed loss 1)
- At least 5 trials per arm in every task: yes
- Arms hold the same trial count in every task: yes
- Arms agree on output_tokens_final: yes
- Both arms ran on one model and reasoning effort: yes (baseline gpt-6.2-sol medium; treatment gpt-6.2-sol medium)
- Both arms ran on one recorded account_digest: yes (baseline 366421974a7f (35); treatment 366421974a7f (35))
- Each arm ran one arm definition: yes
- Both arms ran on one recorded grader_digest: yes (baseline 965dbd267294 (35); treatment 965dbd267294 (35))

Records digest: `87fe36aa4934c3a3bc5425a1c7d7548f0356b0db9edcb8d1e7e17ebfe42ea1a8`

Verdict: **no-effect**
Ladder failure: no

## codex-cli: baseline-s1 versus request-compression-s1

Ladder step 1. Model `gpt-6.2-sol`, reasoning effort `medium`. Unit: one trial, blocked by task. Outcome: cumulative input tokens per trial (uncached, cache write and cache read). Pooled figures sum the per-task means.

| task | baseline trials | treatment trials | baseline mean | treatment mean | baseline min | baseline max | baseline range | difference | reduction factor | exceeds baseline range | complete separation | Mann-Whitney p (treatment lower) | baseline passes | treatment passes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| count-limit-failures | 5 | 5 | 331,104 | 124,953 | 277,908 | 376,869 | 98,961 | 206,152 | 2.65x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| find-most-failed-merchant | 5 | 5 | 353,389 | 211,663 | 284,979 | 397,845 | 112,866 | 141,727 | 1.67x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| fix-chargeback-parsing | 5 | 5 | 989,672 | 270,353 | 846,455 | 1,149,572 | 303,117 | 719,319 | 3.66x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| fix-rounding-default | 5 | 5 | 1,083,015 | 298,560 | 893,980 | 1,268,662 | 374,682 | 784,455 | 3.63x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| fix-window-off-by-one | 5 | 5 | 954,659 | 220,757 | 858,560 | 1,032,977 | 174,417 | 733,902 | 4.32x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| resolve-retry-budget | 5 | 5 | 416,476 | 245,338 | 357,542 | 504,565 | 147,023 | 171,138 | 1.70x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| trace-file-writer | 5 | 5 | 363,255 | 171,907 | 322,327 | 401,345 | 79,018 | 191,348 | 2.11x | yes | yes | 1/252 (0.0040) | 5/5 | 5/5 |
| all tasks | 35 | 35 | 4,491,570 | 1,543,531 | - | - | - | 2,948,039 | 2.91x | 7 of 7 | 7 of 7 | - | 35/35 | 35/35 |

- Baseline passes enough trials to test non-inferiority: yes (pooled passes 35 of 35, minimum 4/5; weakest task count-limit-failures 5 of 5, minimum 3/5)
- Pooled difference exceeds the range of the baseline run totals: yes (difference 2,948,039, run totals from 3,966,903 to 4,913,187, range 946,284)
- Tasks whose difference exceeds their own baseline range, reported only: 7 of 7
- Non-inferior task success: yes (pooled passes 35 against 35, largest task loss 0, allowed loss 1)
- At least 5 trials per arm in every task: yes
- Arms hold the same trial count in every task: yes
- Arms agree on output_tokens_final: yes
- Both arms ran on one model and reasoning effort: yes (baseline gpt-6.2-sol medium; treatment gpt-6.2-sol medium)
- Both arms ran on one recorded account_digest: yes (baseline 366421974a7f (35); treatment 366421974a7f (35))
- Each arm ran one arm definition: yes
- Both arms ran on one recorded grader_digest: yes (baseline 965dbd267294 (35); treatment 965dbd267294 (35))

Records digest: `28811dbe605100d735037e0c04b710596b64377ec4a85e449298a37a1f4eb3b8`

Verdict: **ship-eligible**
Ladder failure: no

## Ladder summary

| harness | ladder step | model | reasoning effort | baseline | treatment | verdict | ladder failure |
| --- | ---: | --- | --- | --- | --- | --- | --- |
| claude-code | 1 | claude-sonnet-5-5 | medium | baseline-s1 | batched-turns-s1 | ship-eligible | no |
| claude-code | 1 | claude-sonnet-5-5 | medium | baseline-s1 | cold-unattended-s1 | ship-eligible | no |
| claude-code | 1 | claude-sonnet-5-5 | medium | baseline-s1 | lean-prefix-s1 | ship-eligible | no |
| claude-code | 1 | claude-sonnet-5-5 | medium | baseline-s1 | no-mcp-servers-s1 | ship-eligible | no |
| claude-code | 1 | claude-sonnet-5-5 | medium | baseline-s1 | output-hygiene-s1 | ship-eligible | no |
| claude-code | 1 | claude-sonnet-5-5 | medium | baseline-s1 | reduced-tool-schema-s1 | no-effect | no |
| claude-code | 1 | claude-sonnet-5-5 | medium | baseline-s1 | reduced-tools-no-mcp-s1 | ship-eligible | no |
| claude-code | 1 | claude-sonnet-5-5 | medium | baseline-s1 | tool-output-compaction-s1 | ship-eligible | no |
| claude-code | 1 | claude-sonnet-5-5 | medium | lean-prefix-s1 | batched-turns-s1 | no-effect | - |
| claude-code | 1 | claude-sonnet-5-5 | medium | lean-prefix-s1 | output-hygiene-s1 | no-effect | - |
| claude-code | 1 | claude-sonnet-5-5 | medium | lean-prefix-s1 | tool-output-compaction-s1 | no-effect | - |
| claude-web | 1 | claude-sonnet-5-5 | medium | baseline-s1 | all-off-s1 | ship-eligible | no |
| codex-cli | 1 | gpt-6.2-sol | medium | baseline-s1 | no-user-config-s1 | no-effect | no |
| codex-cli | 1 | gpt-6.2-sol | medium | baseline-s1 | request-compression-s1 | ship-eligible | no |

- claude-code step 1: passed
- claude-web step 1: passed
- codex-cli step 1: passed
