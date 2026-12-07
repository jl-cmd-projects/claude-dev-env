| harness | arm | ladder step | model | reasoning effort | tasks | trials | requests per trial (mean) | first request input (mean) | uncached input per trial (mean) | cache write per trial (mean) | cache read per trial (mean) | cumulative input per trial (mean) | cumulative input per trial (range) | input reduction vs step baseline | output per trial (mean) | task success | accounts | graders |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| claude-code | baseline | - | claude-fable-5-2 | high | 7 | 35 | 6.6 | 65,322 | 13 | 48,331 | 460,966 | 509,311 | 354,026 to 758,254 | - | 440 (partial) | 35/35 | 0d6e4079e367 (34), dc814dd1fe68 (1) | unrecorded (35) |
| claude-code | baseline-s1 | 1 | claude-sonnet-5-5 | medium | 7 | 35 | 9.8 | 65,715 | 20 | 38,180 | 658,723 | 696,923 | 552,158 to 874,982 | - | 429 (partial) | 35/35 | 0d6e4079e367 (35) | 965dbd267294 (35) |
| claude-code | batched-turns-s1 | 1 | claude-sonnet-5-5 | medium | 7 | 35 | 4.3 | 9,973 | 10 | 7,899 | 48,479 | 56,387 | 38,665 to 114,643 | 12.36x | 241 (partial) | 35/35 | 0d6e4079e367 (35) | 965dbd267294 (35) |
| claude-code | lean-prefix-s1 | 1 | claude-sonnet-5-5 | medium | 7 | 35 | 5.3 | 9,924 | 11 | 5,621 | 56,648 | 62,280 | 43,341 to 111,988 | 11.19x | 281 (partial) | 35/35 | 0d6e4079e367 (35) | 965dbd267294 (35) |
| claude-code | no-mcp-servers-s1 | 1 | claude-sonnet-5-5 | medium | 7 | 35 | 10.1 | 54,003 | 20 | 27,927 | 573,365 | 601,312 | 517,480 to 779,527 | 1.16x | 450 (partial) | 34/35 | 0d6e4079e367 (35) | 965dbd267294 (35) |
| claude-code | output-hygiene-s1 | 1 | claude-sonnet-5-5 | medium | 7 | 35 | 5.4 | 9,957 | 11 | 5,273 | 57,265 | 62,549 | 43,517 to 113,174 | 11.14x | 225 (partial) | 35/35 | 0d6e4079e367 (35) | 965dbd267294 (35) |
| claude-code | reduced-tool-schema-s1 | 1 | claude-sonnet-5-5 | medium | 7 | 35 | 6.5 | 189,839 | 13 | 16,325 | 1,237,754 | 1,254,092 | 955,759 to 1,551,003 | 0.56x | 267 (partial) | 35/35 | 0d6e4079e367 (35) | 965dbd267294 (35) |
| claude-code | reduced-tools-no-mcp-s1 | 1 | claude-sonnet-5-5 | medium | 7 | 35 | 6.5 | 12,209 | 13 | 8,394 | 86,247 | 94,654 | 68,707 to 130,823 | 7.36x | 233 (partial) | 35/35 | 0d6e4079e367 (35) | 965dbd267294 (35) |
| claude-code | tool-output-compaction-s1 | 1 | claude-sonnet-5-5 | medium | 7 | 35 | 6.0 | 9,963 | 12 | 4,597 | 62,466 | 67,075 | 42,200 to 106,467 | 10.39x | 273 (partial) | 35/35 | 0d6e4079e367 (35) | 965dbd267294 (35) |
| claude-code-cloud | observed-post-clear | - | claude-fable-5-2 | high | 1 | 1 | 15.0 | 104,152 | 32 | 178,542 | 2,180,508 | 2,359,082 | 2,359,082 to 2,359,082 | - | 831 (partial) | ungraded | unrecorded (1) | unrecorded (1) |
| claude-code-cloud | observed-pre-clear | - | claude-haiku-5-5 | unset | 1 | 1 | 16.0 | 97,772 | 32 | 126,589 | 1,708,670 | 1,835,291 | 1,835,291 to 1,835,291 | - | 106 (partial) | ungraded | unrecorded (1) | unrecorded (1) |

Reduction factor per harness against the 100x target: the summed per-task mean cumulative input of the baseline arm of the arm's model step, divided by the arm's. The verdict is the compare_arms.py verdict for that pair; insufficient-data covers a pair whose model or reasoning effort differs. The headline is the zero-configuration arm `shipped_arms.json` names. The best measured arm is picked after the run, so its factor can overstate what a cold session gets.

| harness | line | arm | ladder step | model | reasoning effort | input reduction vs step baseline | verdict | 100x target met | output per trial (mean) | step baseline output per trial (mean) |
| --- | --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| claude-code | headline (zero configuration) | cold-unattended-s1 | - | - | - | not run | - | no | - | - |
| claude-code | best measured arm (selected after the run) | batched-turns-s1 | 1 | claude-sonnet-5-5 | medium | 12.36x | ship-eligible | no | 241 (partial) | 429 (partial) |

Records digest: `1a67b508a2687b136af81c2b99785cdbf38f86f99aaaf2272a98996fd5e6dac8`
