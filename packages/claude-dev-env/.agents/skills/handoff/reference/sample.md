# Sample handoff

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

Reach the goal any way that works. Use the world as your oyster. Rebuild, replace or question anything on the branch.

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
