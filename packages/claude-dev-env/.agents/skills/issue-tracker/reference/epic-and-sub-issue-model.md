# Epic and sub-issue model

One **epic** issue holds a whole work-stream. Each unit of work under it is a native GitHub **sub-issue**. The epic carries the `epic` label; each sub-issue carries a `type:` label. The epic body mirrors its children as a checklist, and every issue (epic and sub-issue alike) carries a status section. Both sections live between marker comments at top-level Markdown inside `<details><summary>Full detail</summary>` (outside any HTML table) so a body edit can replace one section and leave the rest untouched.

Follow [body-sections.md](body-sections.md) for the full 390px dark-mode layout, 5-point quality floor, default-on kill-switch rule for risky new features, and pre-publish self-check.

## The two marker pairs

- `<!-- issue-tracker:status -->` ... `<!-- /issue-tracker:status -->` on every issue. Holds the current status line.
- `<!-- issue-tracker:children -->` ... `<!-- /issue-tracker:children -->` on the epic only. Holds the checklist of sub-issues.

An edit reads the whole body, swaps only the text between one marker pair, and writes the whole body back. Text outside the markers stays byte-for-byte the same. Keep both marker pairs at top-level Markdown inside `Full detail`, never inside an HTML `<table>`, and keep full GitHub pull request URLs (`https://github.com/<owner>/<repo>/pull/<N>`) intact in the body.

## Epic body skeleton

```markdown
## What this epic delivers

- Short bullet naming **the work-stream goal** in everyday words.
- Short bullet naming **why this group of changes belongs together**.
- Short bullet naming **what changes once all child issues close**.

<details>
<summary>Full detail</summary>

<!-- issue-tracker:status -->
Status: in progress - 1 of 3 children closed.
<!-- /issue-tracker:status -->

<!-- issue-tracker:children -->
- [x] owner/repo#12 - parser rejects an empty path
- [ ] owner/repo#13 - attach reads the display number
- [ ] owner/repo#14 - label create skips an existing label
<!-- /issue-tracker:children -->

### Linked pull requests

- https://github.com/owner/repo/pull/123

</details>
```

Add a vertical `flowchart TD` with an invisible top spacer (`SP(( )) ~~~ FirstNode`) under the opening bullets as shown in [body-sections.md](body-sections.md).

## Sub-issue body skeleton

```markdown
## What is happening

- Short bullet naming **what is broken or needed** in everyday words.
- Short bullet naming **why it matters now** and who or what it slows down.
- Short bullet naming **what done looks like** for the reader.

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
<td width="660"><b>Plain solution summary.</b> Risky new features ship behind a default-on kill-switch flag.</td>
</tr>
</tbody>
</table>

### Linked pull requests

- https://github.com/owner/repo/pull/123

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
</tbody>
</table>

```text
Verbatim error line, command, or log captured in the session.
```

</details>
```

## Refresh the epic checklist

After you create a sub-issue or close one, refresh the epic's `children` section so it matches the children:

1. Read the epic body.
2. Add a `- [ ] owner/repo#<N> - <title>` line for a newly created sub-issue, or flip a line to `- [x]` for a closed one.
3. Update the epic's status line to name the closed count against the total.
4. Write the whole body back with the issue-update op, replacing only the two marker sections you touched.

A created or closed sub-issue always triggers this refresh, so the epic checklist stays in step with the sub-issues at every step.
