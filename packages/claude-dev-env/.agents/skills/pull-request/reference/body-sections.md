# Pull request body sections

Write the entire pull request body for a human who has never seen the code, assuming it will be reviewed on a **portrait phone (`390px` wide) in GitHub Dark Mode**. A five-year-old should glance at it on a phone and know three things in five seconds: what it is for, why we need it, and why we cannot live without it.

## Phone-first and dark-mode rules

Every section, table, and diagram must stay high-contrast in Dark Mode (`#0d1117`) and Light Mode (`#ffffff`) and readable without horizontal scrolling or zooming on a `390px` phone:

- **Zero gray or microscopic text.** Never use `<blockquote>` for callouts (GitHub Dark Mode dims blockquotes to muted gray). Use a bordered single-cell `<table width="100%">` notice box with a `<kbd>` label so text stays full foreground white. Avoid `<sub>` for captions; keep labels at normal body text size.
- **2-column tables, max.** Use `<table width="100%">` with pixel column hints summing to `1000` (such as `500 + 500` for a 2x2 KPI grid, or `340 + 660` for 2-column detail tables) so every table locks flush edge-to-edge on desktop and never overflows horizontally on a `390px` phone.
- **Vertical Mermaid diagrams with top toolbar clearance.** GitHub overlays a floating zoom/pan/expand toolbar in the top-right corner of every Mermaid diagram, and scales wide horizontal diagrams down into tiny text on a phone.
  - Use vertical `flowchart TD` (natural width `<= 340px`, `fontSize: "15px"`) for flows, rollout stacks, and multi-step rollbacks.
  - Add an invisible top spacer node (`SP(( ))` or `SP[" "]` styled `fill:none,stroke:none` linked with `SP ~~~ FirstNode`) so GitHub's top-right controls sit in empty breathing room and overlap zero nodes.
  - Use saturated mid-tone fills with pure `#ffffff` text (`#1d4ed8` blue, `#6d28d9` purple, `#dc2626` red, `#15803d` green, `#334155` slate), never pale light-only pastel stickers.
- **Portrait transparent `xychart-beta` charts (when numbers compare cleanly).** Place the chart title in bold Markdown above the fence, set `xyChart: {width: 360, height: 260}` with vertical bars and open top-right headroom (`0 -->` above the tallest bar), set `"backgroundColor": "transparent"`, and omit `"theme"` so GitHub switches axis text cleanly between Dark and Light mode. Use strictly positive overlaid bar layers so no left-edge color stub renders.

## Zero machine noise in human sections

Noise is anything written for a machine and not a person: file paths, folder paths, function names, class names, flags, commit hashes, environment variables, package names, protocol names, internal test names, and raw command output.

Keep every one of those out of every human section, table, and diagram. Put supporting commands, commit hashes, threshold math, and raw case readings inside `<details><summary>Machine details</summary>` at the bottom of the proof section, structured with the same 2-column phone-first dark-mode cards and copy-ready fenced code blocks so even `Machine details` reads cleanly on a phone. Keep an agent feature's eval command under the `## Eval` heading (inside `<details><summary>Eval command</summary>`).

## Quality floor

The five rules below are a strict minimum. Agents have creative freedom above this bar (extra diagrams, hero KPI grids, or transparent bar charts when they clarify the change) and never ship sparser descriptions below it:

1. **Reader-first opening.** `## What this does` opens with 2 to 3 short plain-language bullets (6 to 12 words each, max 15) followed by a vertical `flowchart TD` with an invisible top spacer.
2. **Phone-first visual cards.** Every detail section uses flush 2-column `<table width="100%">` cards with pixel width hints summing to `1000` (`500 + 500`, `340 + 660`, `400 + 600`, `320 + 680`, `300 + 700`), `<kbd>` status or spec pills, zero `<blockquote>` callouts, and zero `<sub>` captions.
3. **Proof and explicit scope.** Measurable outcomes appear in a 2-column scorecard (with a portrait transparent `xychart-beta` when numbers compare cleanly), and out-of-scope conditions live in a bordered `## Not covered` notice box.
4. **Risk and revert runbook.** `## Risk` carries a tier banner and three concrete rows (`Impact now`, `What could go wrong`, `How you spot it`). `## How to revert` gives exact step order, surviving state cleanup, and the kill-switch rule below.
5. **Zero machine noise outside Machine details.** Every file path, code name, flag, commit hash, and raw log lives inside `<details><summary>Machine details</summary>` (or `<details><summary>Eval command</summary>` under `## Eval`).

## Default-on kill-switch rule

Every new feature that could break existing behavior ships behind a kill-switch flag that starts **on** at merge and turns **off** right away if anything breaks. Under `## How to revert`, list turning the kill-switch off as `STEP 1` for instant mitigation, followed by reverting the pull request as `STEP 2`. Name the flag only inside `Machine details`, and describe the switch in plain words in the human runbook.

## Sections

The order follows the Claude Code team's [code review article](https://claude.dev/blog/solving-code-review-at-anthropic/), whose template "asks how the change was tested and how to undo it". Keep every existing heading as it is.

| Section | Shape and limits |
|---|---|
| `## What this does` | Two or three short bullets (6 to 12 words each, max 15, one bold phrase each): what it is for, why we need it, and what changes for the reader. A visible change swaps the third bullet for one before and after image line. Zero jargon. Follow with a vertical dual-mode Mermaid `flowchart TD` (`width <= 340px`, invisible top spacer clearing GitHub's top-right toolbar). |
| `## What changed` | Open the detail area with a 2x2 hero KPI grid (`500 + 500`, oversized value + `<kbd>` status pill + full-size caption) when headline metrics exist. Under `## What changed`, add a compact vertical `flowchart TD` rollout stack for multi-PR series and a flush 2-column table (`340 + 660`) pairing `<kbd>` spec chips with plain descriptions. |
| `## Existing work` | When a workflow changes shape, open with a vertical `flowchart TD` showing `Before` (dashed slate) over `Now` (saturated cards) with an invisible top spacer. Follow with a flush 2-column table (`340 + 660`) using `<kbd>Replaced</kbd>`, `<kbd>Reused</kbd>`, and `<kbd>New</kbd>` pills, or name where you searched when nothing existed. |
| `## Proof in practice` | When measured numbers compare cleanly, lead with a bold headline + portrait transparent `xychart-beta` (`360 x 260`, zero white background, zero toolbar overlap). Follow with a flush 2-column scorecard (`400 + 600`) stating each claim, before and after observations, how it was measured, and a `<kbd>` outcome pill, plus a closed `<details><summary>Machine details</summary>` drawer formatted with 2-column tables and fenced code blocks. Put out-of-scope caveats under `## Not covered`. |
| `## Not covered` | Optional. A bordered single-cell `<table width="100%">` box (`<kbd><b>NOT COVERED</b></kbd>`) naming out-of-scope conditions or follow-up steps left outside this PR, in full foreground text. |
| `## Eval` | Only for a `feat` title that changes a file agents read or load. A 2x2 verdict grid (`500 + 500`) with `<kbd>` status pills, integrated full-width `Cases` and `Grader` rows, and the verbatim command in backticks inside a closed `<details><summary>Eval command</summary>` fenced code block under this heading. |
| `## Risk` | A flush 2-column card (`320 + 680`) headed by a `colspan="2"` `<kbd><b>LOW RISK</b></kbd>` (or matching tier) banner with rows for `Impact now`, `What could go wrong`, and `How you spot it`. |
| `## How to revert` | For a multi-step rollback, add a compact vertical `flowchart TD` rollback strip (`width <= 260px`, top spacer clearing toolbar). Follow with a flush 2-column runbook table (`300 + 700`) headed by `<kbd><b>CLEAN REVERT</b></kbd>` or `<kbd><b>CLEANUP NEEDED</b></kbd>` showing exact step order (with turning off the default-on kill-switch as Step 1 for any new feature that could break existing behavior), what data or state survives a plain revert, and how to clean it up. |

An optional `## Why now` section goes after What this does (one short line or link). An optional `## Before and after` section goes next, and any change a person can see needs it: a generated icon or theme asset, a screen, a window, a chart, or a report layout. It holds a table with the old result in the left column and the new result in the right, one row per case, built from the same input on both sides. Upload each image with `python3 ~/.claude/scripts/gh_artifact_upload.py <file> <owner/repo>`, so it opens on GitHub from any machine, and give it plain alt text. Leave the section out when nothing visible changes.

A repository's own sections, such as a request record or a session link, follow these.

## Default blueprint

````markdown
## What this does

- Short bullet naming **what this adds** in everyday words.
- Short bullet naming **why we need it** and what went wrong before.
- Short bullet naming **what changes for the reader** (or one before/after image line when visible).

```mermaid
%%{init: {"themeVariables": {"fontSize": "15px"}, "flowchart": {"nodeSpacing": 18, "rankSpacing": 24, "padding": 8, "diagramPadding": 6}}}%%
flowchart TD
  SP(( )) ~~~ A("Input or trigger<br/>Plain context")
  A --> B{"Decision?"}
  B -- Yes --> C("Flag or action<br/>Clear outcome")
  B -- No --> D("Pass cleanly<br/>No change")
  style SP fill:none,stroke:none,color:transparent
  classDef step fill:#1d4ed8,stroke:#60a5fa,color:#ffffff
  classDef ask fill:#6d28d9,stroke:#a78bfa,color:#ffffff
  classDef warn fill:#dc2626,stroke:#f87171,color:#ffffff
  classDef done fill:#15803d,stroke:#4ade80,color:#ffffff
  class A step
  class B ask
  class C warn
  class D done
```

## What changed

<table width="100%">
<thead>
<tr>
<th width="340">Change</th>
<th width="660">What it does</th>
</tr>
</thead>
<tbody>
<tr>
<td width="340"><b>Feature area</b><br><kbd>Key spec</kbd></td>
<td width="660"><b>Plain headline.</b> One short sentence in everyday words with zero file paths or code names.</td>
</tr>
</tbody>
</table>

## Risk

<table width="100%">
<thead>
<tr>
<th colspan="2" width="1000"><kbd><b>LOW RISK</b></kbd>&nbsp;&nbsp;Short blast-radius summary</th>
</tr>
</thead>
<tbody>
<tr>
<td width="320"><b>Impact now</b></td>
<td width="680">What changes immediately upon merge.</td>
</tr>
<tr>
<td width="320"><b>What could go wrong</b></td>
<td width="680">The concrete failure mode in plain words.</td>
</tr>
<tr>
<td width="320"><b>How you spot it</b></td>
<td width="680">What the user or maintainer sees if it breaks.</td>
</tr>
</tbody>
</table>

## How to revert

<table width="100%">
<thead>
<tr>
<th colspan="2" width="1000"><kbd><b>CLEAN REVERT</b></kbd>&nbsp;&nbsp;Undo summary</th>
</tr>
</thead>
<tbody>
<tr>
<td width="300"><kbd>STEP 1</kbd><br>Required</td>
<td width="700"><b>Revert this pull request.</b> Exact undo step.</td>
</tr>
<tr>
<td width="300"><kbd>CLEANUP</kbd><br>Stored state</td>
<td width="700"><b>None, nothing stored</b> (or exact cleanup needed for surviving data).</td>
</tr>
</tbody>
</table>
````

## Pre-publish self-check

Run this check on the final body before publishing:

- Renders cleanly at `390px` in Dark Mode and Light Mode with zero horizontal table scroll, zero `<blockquote>` callouts, and zero `<sub>` captions.
- Every table has at most 2 columns with pixel widths summing to `1000`.
- Every Mermaid `flowchart TD` has an invisible top spacer (`SP(( )) ~~~ FirstNode`), saturated fills, and `#ffffff` text; every `xychart-beta` is `360 x 260` with `"backgroundColor": "transparent"` and no `"theme"` override.
- Zero file paths, code names, flags, commit hashes, or raw logs appear outside `Machine details` (or `Eval command`).
- Any new feature that could break existing behavior ships behind a default-on kill-switch flag documented as Step 1 under `## How to revert`.
- All prose is free of banned words, em dashes, and contrast framing.

`pull_request.py template` writes the four core headings (`What this does`, `What changed`, `Risk`, `How to revert`) in order into a new body, and appends each missing heading to the end of a body that already has some. `durable_post_lint.py` reports a create body missing What this does, Risk, or How to revert.
