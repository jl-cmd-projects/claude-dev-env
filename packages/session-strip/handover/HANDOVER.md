# Session strip handover: steps 05b to 07b

All five branches are on GitHub at the heads below. They were pushed for this handover without a passing review, at the user's request. None has a pull request. 05a merged as #3259.

Each branch builds on the one above it.

| Step | Branch | Head | Version |
|---|---|---|---|
| 05b | claude/exciting-wright-oec1j0--now-line | f9229ccf7d892b4542f87b05ff5e26ab6028d414 | 0.7.23 |
| 05c | claude/exciting-wright-oec1j0--moves-row | 05b606c85799326f2ce88df5c07e5674629af51f | 0.8.18 |
| 06 | claude/exciting-wright-oec1j0--press-for-steps | 0c687124f3541a5cfaa26ebd43108b63b785eb0f | 0.10.11 |
| 07a | claude/exciting-wright-oec1j0--colored-dots | 30d6b272df645e246e551fcc6c78f189266c4a63 | 0.11.4 |
| 07b | claude/exciting-wright-oec1j0--stacks-detail | a4a5058e9987f5652538ba45638bba275cbe03eb | 0.12.4 |

## Proven

- 05b at f9229ccf: validate, 1136 kit tests, the npm suite, state rules, policy and lint exit 0. The full live run fails 1 test. The desktop pictures were stopped before a result.
- 05c: 1136 kit tests, the npm suite and 55 live row tests pass.
- 06: 1139 kit tests, the npm suite and 64 live row tests pass.
- 07a: 1141 kit tests, the npm suite and 74 live row tests pass. The full checks with desktop pictures passed on the earlier 98a97b8f. The picture opened for review showed no opened move.
- 07b: 1153 kit tests, the npm suite and 81 live row tests pass, run on the merge before it was committed.

## Left

1. 05b: `e2e/states.e2e.mjs`, "a running turn reads working", expects "Rebuilding checkout go". The new rule needs a word such as "the" after the verb, so the row reads "Working on your request". Settle which is right, then fix the test or the rule and take 0.7.24.
2. 05b: no review has passed. The last review, of b045b301, had 6 blocking findings. Commits bfd54c46 to f9229ccf are meant to fix all six and have had no review.
3. 05b cleanup pass: not finished, so start it again on the final commit. The draft was measured only on an earlier commit and is not on GitHub. None of the five heads has a cleanup record.
4. 05c to 07b hold 05b as of b045b301. Merge 05b down once it is final, then take 0.8.19, 0.10.12, 0.11.5 and 0.12.5.
5. Each of 05c to 07b still needs full checks with desktop pictures, a review of its final commit, a cleanup pass, a push, a pull request and a merge. The last review of 05c, of 5e9b55ce, had 3 blocking findings. Commit 226725e3 is meant to fix the first two, a failed check shown as finished and an old step shown as current, and that review's record scripts now give the expected rows for them. The third is unconfirmed: the goal can drop a limit from the next sentence, as in "Delete all the test users. Don't touch the admin account." The rule for unclear requests should give no goal there, so check it live.
6. Do not merge this handover branch. It holds only this note.
7. 06 keeps the long step list. Removing it is still open for the user.

## Known leftovers

- 05c: a play mark can stay on an old step when a new request adds none. Work before a plan adds a bar piece. A deploy after tests stays in Check. A helper's change stays at Understand. The bar blurs at 40 steps. A long plan in a short window hides the moves.
- 07b: at 46 columns a long step title shows "2 more" under the opened move.
