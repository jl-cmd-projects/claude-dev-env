# Issue body sections

Write every GitHub issue for a human who has never seen the code, assuming it will be read on a **portrait phone (`390px` wide) in GitHub Dark Mode**. A reader should glance at the opening on a phone and know three things in five seconds: what is broken or needed, why it matters now, and what done looks like.

## Phone-first and dark-mode rules

Every section, table, and diagram must stay high-contrast in Dark Mode (`#0d1117`) and Light Mode (`#ffffff`) and readable without horizontal scrolling or zooming on a `390px` phone:

- **Zero gray or microscopic text.** Never use `<blockquote>` for callouts (GitHub Dark Mode dims blockquotes to muted gray). Use a bordered single-cell `<table width="100%">` notice box with a `<kbd>` label so text stays full foreground white. Avoid `<sub>` for captions; keep labels at normal body text size.
- **2-column tables, max.** Use `<table width="100%">` with pixel column hints summing to `1000` (`500 + 500` for a 2x2 headline metric grid, `340 + 660` for detail cards, `400 + 600` for evidence or acceptance scorecards, `320 + 680` for scope and risk cards, `300 + 700` for rollout or rollback steps) so every table locks flush edge-to-edge on desktop and never overflows horizontally on a `390px` phone.
- **Vertical Mermaid diagrams with top toolbar clearance.** GitHub overlays a floating zoom/pan/expand toolbar in the top-right corner of every Mermaid diagram, and scales wide horizontal diagrams down into tiny text on a phone.
  - Use vertical `flowchart TD` (natural width `<= 340px`, `fontSize: "15px"`) for problem flows, epic roadmaps, and rollout steps.
  - Add an invisible top spacer node (`SP(( ))` or `SP[" "]` styled `fill:none,stroke:none` linked with `SP ~~~ FirstNode`) so GitHub's top-right controls sit in empty breathing room and overlap zero nodes.
  - Use saturated mid-tone fills with pure `#ffffff` text (`#1d4ed8` blue, `#6d28d9` purple, `#dc2626` red, `#15803d` green, `#334155` slate).
- **Portrait transparent `xychart-beta` charts (when numbers compare cleanly).** Place the chart title in bold Markdown above the fence, set `xyChart: {width: 360, height: 260}` with vertical bars and open top-right headroom (`0 -->` above the tallest bar), set `"backgroundColor": "transparent"`, and omit `"theme"` so GitHub switches axis text cleanly between Dark and Light mode.

## Zero machine noise in human sections

Noise is anything written for a machine: file paths, folder paths, function names, class names, flags, commit hashes, environment variables, package names, internal test names, and raw command output.

Keep every one of those out of every human section, table, and diagram. Put verbatim error lines, repo-relative file paths, reproduction commands, flag names, and raw logs inside a closed `<details><summary>Machine details</summary>` fold formatted with 2-column phone-first cards and fenced code blocks.

## Tracker markers and linked pull requests

- Keep `<!-- issue-tracker:status -->` ... `<!-- /issue-tracker:status -->` and (on epics) `<!-- issue-tracker:children -->` ... `<!-- /issue-tracker:children -->` at **top-level Markdown inside the `<details><summary>Full detail</summary>` fold** (outside any HTML `<table>`) so automated status and checklist updates keep working.
- Keep **full GitHub pull request URLs** (`https://github.com/<owner>/<repo>/pull/<N>`) inside the issue body whenever a pull request links to the issue, so visual tracker tools still discover linked pull requests.

## Quality floor

The five rules below are a strict minimum. Agents have creative freedom above this bar (extra diagrams, hero metric grids, or transparent bar charts when they clarify the work) and never ship sparser issues below it:

1. **Reader-first opening.** Open with 2 to 3 short plain-language bullets (6 to 12 words each, max 15, one bold phrase each) followed by a vertical `flowchart TD` with an invisible top spacer.
2. **Phone-first visual cards.** Every detail section uses flush 2-column `<table width="100%">` cards with pixel width hints summing to `1000`, `<kbd>` status or type pills, zero `<blockquote>` callouts, and zero `<sub>` captions.
3. **Clear acceptance and scope.** State observable acceptance criteria in a 2-column card and call out out-of-scope items in a bordered single-cell notice box when needed.
4. **Default-on kill-switch plan for risky new features.** Whenever an issue proposes a new feature that could break existing behavior, require shipping it behind a kill-switch flag that starts **on** at merge and turns **off** right away if anything breaks. Describe the switch in plain words in the human plan and put the flag name inside `Machine details`.
5. **Markers, links, and clean machine fold.** Keep tracker markers at top-level Markdown inside `Full detail`, preserve full GitHub pull request URLs, and keep all file paths, code names, flags, commit hashes, and raw logs inside `Machine details`.

## Sub-issue blueprint (bug, task, enhancement, or roadblock)

````markdown
## What is happening

- Short bullet naming **what is broken or needed** in everyday words.
- Short bullet naming **why it matters now** and who or what it slows down.
- Short bullet naming **what done looks like** for the reader.

```mermaid
%%{init: {"themeVariables": {"fontSize": "15px"}, "flowchart": {"nodeSpacing": 18, "rankSpacing": 24, "padding": 8, "diagramPadding": 6}}}%%
flowchart TD
  SP(( )) ~~~ A("Trigger or user action<br/>Plain context")
  A --> B{"Current behavior"}
  B -- Fails --> C("Blocked outcome<br/>Manual workaround")
  B -- Fixed --> D("Expected outcome<br/>Works cleanly")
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

<details>
<summary>Full detail</summary>

<!-- issue-tracker:status -->
Status: open.
<!-- /issue-tracker:status -->

### Scope and acceptance

<table width="100%">
<thead>
<tr>
<th width="340">Area</th>
<th width="660">Expected result</th>
</tr>
</thead>
<tbody>
<tr>
<td width="340"><b>Impact</b><br><kbd>Why now</kbd></td>
<td width="660"><b>Plain impact summary.</b> How often it hits and what it blocks.</td>
</tr>
<tr>
<td width="340"><b>Proposed change</b><br><kbd>Fix or feature</kbd></td>
<td width="660"><b>Plain solution summary.</b> For a risky new feature, include a default-on kill-switch that turns off right away if anything breaks.</td>
</tr>
<tr>
<td width="340"><b>Done when</b><br><kbd>Acceptance</kbd></td>
<td width="660"><b>Observable proof.</b> What passes once the fix merges.</td>
</tr>
</tbody>
</table>

### Linked pull requests

- https://github.com/owner/repo/pull/123 (add once opened)

</details>

<details>
<summary>Machine details</summary>

<table width="100%">
<thead>
<tr>
<th width="340">Item</th>
<th width="660">Value</th>
</tr>
</thead>
<tbody>
<tr>
<td width="340"><b>Where</b></td>
<td width="660"><code>path/to/file.py</code></td>
</tr>
<tr>
<td width="340"><b>Kill-switch flag</b></td>
<td width="660"><code>FEATURE_FLAG_NAME</code> (starts on at merge; set off to disable; omit when not a risky new feature)</td>
</tr>
</tbody>
</table>

```text
Verbatim error line, command, or log captured in the session.
```

</details>
````

## Epic blueprint

````markdown
## What this epic delivers

- Short bullet naming **the work-stream goal** in everyday words.
- Short bullet naming **why this group of changes belongs together**.
- Short bullet naming **what changes once all child issues close**.

```mermaid
%%{init: {"themeVariables": {"fontSize": "15px"}, "flowchart": {"nodeSpacing": 18, "rankSpacing": 24, "padding": 8, "diagramPadding": 6}}}%%
flowchart TD
  SP(( )) ~~~ A("Step 1<br/>First child outcome")
  A --> B("Step 2<br/>Second child outcome")
  B --> C("Goal reached<br/>Work-stream complete")
  style SP fill:none,stroke:none,color:transparent
  classDef step fill:#1d4ed8,stroke:#60a5fa,color:#ffffff
  classDef done fill:#15803d,stroke:#4ade80,color:#ffffff
  class A step
  class B step
  class C done
```

<details>
<summary>Full detail</summary>

<!-- issue-tracker:status -->
Status: in progress - 1 of 3 children closed.
<!-- /issue-tracker:status -->

<!-- issue-tracker:children -->
- [x] owner/repo#12 - first child summary
- [ ] owner/repo#13 - second child summary
- [ ] owner/repo#14 - third child summary
<!-- /issue-tracker:children -->

### Linked pull requests

- https://github.com/owner/repo/pull/123

</details>
````

## Pre-publish self-check

Run this check on the final issue body before creating or editing:

- Renders cleanly at `390px` in Dark Mode and Light Mode with zero horizontal table scroll, zero `<blockquote>` callouts, and zero `<sub>` captions.
- Every table has at most 2 columns with pixel widths summing to `1000`.
- Every Mermaid `flowchart TD` has an invisible top spacer (`SP(( )) ~~~ FirstNode`), saturated fills, and `#ffffff` text.
- Zero file paths, code names, flags, commit hashes, or raw logs appear outside `Machine details`.
- `<!-- issue-tracker:status -->` and `<!-- issue-tracker:children -->` sit at top-level Markdown inside `Full detail` (outside HTML tables).
- Full GitHub pull request URLs remain intact in the body.
- Risky new features specify a default-on kill-switch flag that turns off right away if anything breaks.
- All prose is free of banned words, em dashes, and contrast framing.
