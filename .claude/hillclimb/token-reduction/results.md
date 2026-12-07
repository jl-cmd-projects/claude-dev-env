| harness | arm | ladder step | model | reasoning effort | tasks | trials | requests per trial (mean) | first request input (mean) | uncached input per trial (mean) | cache write per trial (mean) | cache read per trial (mean) | cumulative input per trial (mean) | cumulative input per trial (range) | output per trial (mean) | task success | accounts | graders |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| claude-code | baseline | - | claude-fable-5-2 | high | 7 | 35 | 6.6 | 65,322 | 13 | 48,331 | 460,966 | 509,311 | 354,026 to 758,254 | 440 (partial) | 35/35 | 0d6e4079e367 (34), dc814dd1fe68 (1) | unrecorded (35) |
| claude-code | baseline-s1 | 1 | claude-sonnet-5-5 | medium | 7 | 35 | 9.8 | 65,715 | 20 | 38,180 | 658,723 | 696,923 | 552,158 to 874,982 | 429 (partial) | 35/35 | 0d6e4079e367 (35) | 965dbd267294 (35) |
| claude-code | no-mcp-servers-s1 | 1 | claude-sonnet-5-5 | medium | 7 | 35 | 10.1 | 54,003 | 20 | 27,927 | 573,365 | 601,312 | 517,480 to 779,527 | 450 (partial) | 34/35 | 0d6e4079e367 (35) | 965dbd267294 (35) |
| claude-code | reduced-tool-schema-s1 | 1 | claude-sonnet-5-5 | medium | 7 | 35 | 6.5 | 189,839 | 13 | 16,325 | 1,237,754 | 1,254,092 | 955,759 to 1,551,003 | 267 (partial) | 35/35 | 0d6e4079e367 (35) | 965dbd267294 (35) |
| claude-code | reduced-tools-no-mcp-s1 | 1 | claude-sonnet-5-5 | medium | 7 | 35 | 6.5 | 12,209 | 13 | 8,394 | 86,247 | 94,654 | 68,707 to 130,823 | 233 (partial) | 35/35 | 0d6e4079e367 (35) | 965dbd267294 (35) |
| claude-code-cloud | observed-post-clear | - | claude-fable-5-2 | high | 1 | 1 | 15.0 | 104,152 | 32 | 178,542 | 2,180,508 | 2,359,082 | 2,359,082 to 2,359,082 | 831 (partial) | ungraded | unrecorded (1) | unrecorded (1) |
| claude-code-cloud | observed-pre-clear | - | claude-haiku-5-5 | unset | 1 | 1 | 16.0 | 97,772 | 32 | 126,589 | 1,708,670 | 1,835,291 | 1,835,291 to 1,835,291 | 106 (partial) | ungraded | unrecorded (1) | unrecorded (1) |

Records digest: `ebac0519835e9b7a2e676cb1d1b0bd344abc4d564bdf64e4c2fb0487bd906f35`
