# Sample handoff

Fill in the receiving `{app}` and adapt the location and tools to the destination. Replace `{model}` and `{effort}` separately for every row with the exact selections from the receiving environment. No fields remain in a delivered handoff.

````markdown
## What this does

The weekly report export writes every row. Today it stops after the first page.

```mermaid
%%{init: {"themeVariables": {"fontSize": "13px"}, "flowchart": {"wrappingWidth": 260, "padding": 6, "nodeSpacing": 24, "rankSpacing": 22, "diagramPadding": 4}}}%%
flowchart TD
  A[Export stops after page one] --> B[Find where later pages are dropped]
  B --> C{All 118 rows in the file?}
  C -- no --> B
  C -- yes --> D[Open the pull request]
  classDef step fill:#dbeafe,color:#1e3a8a
  classDef ask fill:#ede9fe,color:#4c1d95
  classDef done fill:#dcfce7,color:#14532d
  class A,B step
  class C ask
  class D done
```

<details><summary>Full detail</summary>

## The goal

Discipline: batch data export, paginated reads.

`report.py --export --week <n>` writes one CSV row per active record. Invariant: the column order of `week-<n>.csv` holds.

## Open route

I can replace the implementation. Resume in `{app}` on the local desktop. The lead needs a shell and GitHub access, the test worker needs the fixture sandbox and the reviewer needs the combined diff. Check worker slots and inherited effort at launch. Verify settings at dispatch. Time each row from its start.

| Owner and start | Model | Effort | First proof | Finish |
| --- | --- | --- | --- | --- |
| Lead at resume | {model} | {effort} | 2 min, reproduce truncation | 5 min, isolate page boundary |
| Test worker at resume, tests only | {model} | {effort} | 3 min, failing fixture | 10 min, order and count assertions |
| Lead after diagnosis, reader only | {model} | {effort} | 4 min, next page read | 15 min, both cases pass with worker tests |
| Fresh reviewer on combined diff | {model} | {effort} | 4 min, boundary check | 15 min, findings returned to lead |
| Lead after resolving findings | {model} | {effort} | 2 min, verify head | 5 min, open PR and check CI status |

Recheck pending CI every 5 minutes until green. On a missed target, investigate within 2 minutes and revise the estimate.

Within 5 minutes of resume, check [Models](https://artificialanalysis.ai/leaderboards/models) for Engineering, Frontier Code, context and derived USD/task per Intelligence Index point. Check [Coding Agents](https://artificialanalysis.ai/agents/coding-agents) for solve rate, minutes and USD/task at matching effort and harness. Record version and UTC date. Leave missing data unknown and test on the CSV fixtures.

One pagination PR from `fix/export-pagination` to `main`, aiming for 100 changed lines including tests. Keep formatting changes out. Revert the PR to restore the old reader. Verify the open PR and green checks at the pushed head.

## Where it stands

`python report.py --export --week 42` writes 50 of 118 rows, measured on one run at commit `abc1234`. It prints `Exported 50 rows, 0 errors` and exits 0. Failure mode of the measurement: a single sample, n=1.

## What I built and tried

- Branch `fix/export-pagination`, base `main`, head `abc1234`, pushed, no pull request.
- Failure mode: silent truncation at the first page boundary. The reader stops after one page of 50 rows.
- `PAGE_SIZE` raised from 50 to 500: 118 of 118 rows for week 42, and `test_export_large_week` fails at 501 rows.

## Done when

- `test_export_all_pages` passes on a 501-row fixture.
- The pull request is open against `main` with green CI.

</details>
````
