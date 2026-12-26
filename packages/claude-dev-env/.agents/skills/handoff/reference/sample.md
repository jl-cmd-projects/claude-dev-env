# Sample handoffs

Use the repository shape for code and repository tasks, and the non-repository shape for work outside a repository.

## Repository handoff sample

````markdown
## What this does

Every invoice upload shows the uploaded receipt cleanly and saves without losing attachments. Today large receipts fail silently while showing a saved badge.

```mermaid
%%{init: {"themeVariables": {"fontSize": "13px"}, "flowchart": {"wrappingWidth": 260, "padding": 6, "nodeSpacing": 24, "rankSpacing": 22, "diagramPadding": 4}}}%%
flowchart TD
  A[Large receipts fail silently on upload] --> B[Fix upload handling across all receipt forms]
  B --> C{Live browser flows and checks pass?}
  C -- no --> B
  C -- yes --> D[Merge pull request to main]
  classDef step fill:#dbeafe,color:#1e3a8a
  classDef ask fill:#ede9fe,color:#4c1d95
  classDef done fill:#dcfce7,color:#14532d
  class A,B step
  class C ask
  class D done
```

<details><summary>Full detail</summary>

## The goal

Fix the whole class of silent receipt upload failures across the accounting web app so every receipt upload screen saves valid files reliably and shows clear error messages when an upload fails.

Hard boundaries:
- Keep existing receipt file naming and storage paths unchanged.
- Keep scope bounded to receipt upload and preview flows; leave ledger posting and payroll screens untouched.
- Leave one single source of truth for receipt upload handling with zero duplicate or conflicting handlers, docs, or rules.

## Open route

The next session owns how to design, build, verify, and land the fix from `origin/main` while honoring every hard boundary.

## Where it stands

- Repository `example/books-web` on `origin/main` at `8a1d302`, 0 open pull requests.
- Local reproduction on `/expenses/new` (1 run with a 6 MB PDF): clicking Upload returns HTTP 413 and still displays the green "Saved" badge.
- Two sibling screens (Vendor Bills, Reimbursements) reuse the same upload widget with separate click handlers.

## What I built and tried

- Pushed branch `fix/receipt-upload-errors` from `main` at `8a1d302` with no code changes yet; only the failing reproduction is confirmed.

## Done when

- Receipt uploads save valid files and display clear error feedback across Expenses, Vendor Bills, Reimbursements, and unseen file sizes or types.
- One shared upload path owns the behavior with zero duplicate or conflicting handlers or docs left in the repository.
- Proven in practice through passing automated checks and live browser walkthroughs with screenshots of every affected upload screen and error state.
- Pull request is merged into `main` with all checks green.

</details>
````

## Non-repository handoff sample

````markdown
## What this does

Our team gets one clear moving-company choice for next month's office move. Budget limits and weekend scheduling stay protected.

```mermaid
%%{init: {"themeVariables": {"fontSize": "13px"}, "flowchart": {"wrappingWidth": 260, "padding": 6, "nodeSpacing": 24, "rankSpacing": 22, "diagramPadding": 4}}}%%
flowchart TD
  A[Two of three mover bids collected] --> B[Finish mover comparison]
  B --> C{Choice fits budget and weekend window?}
  C -- no --> B
  C -- yes --> D[Deliver moving recommendation]
  classDef step fill:#dbeafe,color:#1e3a8a
  classDef ask fill:#ede9fe,color:#4c1d95
  classDef done fill:#dcfce7,color:#14532d
  class A,B step
  class C ask
  class D done
```

<details><summary>Full detail</summary>

## The goal

Compare commercial movers across packing, insurance, and weekend scheduling so the team picks one reliable mover for next month's office relocation.

Hard boundaries:
- Total moving spend stays under $8,500 including insurance.
- Moving happens on a Saturday or Sunday with zero weekday office downtime.
- Keep scope bounded to selecting the moving vendor; leave furniture purchasing and lease negotiations out.

## Open route

The next session owns how to gather the remaining bid, compare the three options, and write the final recommendation while keeping every hard boundary intact.

## Where it stands

- Inventoried 42 workstations and 6 server racks for the move.
- Written bids collected from Metro Movers ($7,400, Saturday slot open) and Swift Haul ($8,200, insurance certificate pending).
- Peak Commercial bid is still pending. Notes and quotes sit in `/tmp/office-move-bids.md`.

## What I built and tried

- Built the initial two-mover comparison draft in `/tmp/office-move-bids.md`; no final recommendation is written yet.

## Done when

- All three movers are compared side by side on total insured cost, weekend availability, and server-rack handling.
- One clear recommendation with booking risks and confirmation steps is delivered within the $8,500 budget and zero-weekday-downtime boundary.

</details>
````
