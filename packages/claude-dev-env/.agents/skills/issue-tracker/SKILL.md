---
name: issue-tracker
description: >-
  File, update, and close GitHub work as one epic with native sub-issues. Use
  when the user asks to file, track, update, or close a GitHub issue, or to open,
  update, or refresh an epic and its sub-issues.
argument-hint: "[issue action - file | update | close | refresh-epic | full handoff]"
---

# Issue tracker

**User wants an issue action done. Here is how those actions work.**

**dedup -> do the work -> markers only -> numbers + URLs**

Run every step the ask needs in one go (file, label, attach, refresh, and so on).

Prefer the **same warm** `pstack:poteto-agent` for follow-ups on the same issue or a related issue on the same epic. Spawn a new agent only for an unrelated work-stream or when the warm agent is gone.

## Voice

End with the issue number(s) and URL(s) the caller must keep, and nothing else.

## Gotchas

Append a bullet when an action fails in a new way.

- Use REST `.id` to attach a sub-issue - [operation-matrix](reference/operation-matrix.md).
- `gh` attach: `-F sub_issue_id=<n>` (typed int), never `-f`.
- Status goes in markers; comments are cross-links only.
- Dedup open **and** closed; closed twin -> reopen vs file new, never silent refile.
- Edit only between markers - free-form epic edits break the children checklist.
- Auto-close is PR-body-first: a related-only UI link does not close the issue on merge.

## The model

One **epic** issue owns a work-stream. Each unit of work is a native GitHub **sub-issue** under it. The epic checklist and every status block live inside marker pairs at top-level Markdown inside the `Full detail` fold (outside HTML tables). Skeletons and refresh steps: [reference/epic-and-sub-issue-model.md](reference/epic-and-sub-issue-model.md).

## Body format and quality floor

Follow [reference/body-sections.md](reference/body-sections.md) for the 390px dark-mode layout, 5-point quality floor, pre-publish self-check, and default-on kill-switch rule for risky new features (ship behind a kill-switch flag that starts on at merge and turns off right away if anything breaks). Agents have creative freedom above the floor and never ship sparser issues below it. Keep paths, code names, flags, hashes, and raw logs inside a closed `Machine details` fold, and preserve full GitHub pull request URLs in the body.

## A repository that ships its own issue rules

When the target repository's checkout has both `docs/references/issue-body.md` and `.claude/hooks/request_section_gate_body.py`, that repository owns the issue rules:

- Follow its `docs/references/issue-body.md` instead of `reference/body-sections.md`.
- Before an issue create or a full body edit, write the title and body to UTF-8 files and run its gate from the checkout root:

```bash
python -c "import sys; sys.path.insert(0, '.claude/hooks'); import request_section_gate_body as g; body = open(sys.argv[1], encoding='utf-8').read(); title = open(sys.argv[2], encoding='utf-8').read().strip(); reason = g.reason_for_issue_body(body) or g.reason_for_title(title, is_issue=True); print(reason or 'pass'); sys.exit(1 if reason else 0)" body.md title.txt
```

- Send the write only after it prints `pass`. Fix what it names, then run it again.
- Run `durable_post_lint.py` as well. The repository's gate decides the layout; the lint still checks the post itself.

## Labels

- Parent: `epic`.
- Sub-issue: `type: roadblock`, `type: task`, `type: bug`, or `type: enhancement`.

Create a missing label, then apply it. Label create is in the operation matrix.

## Markers

- Status (any issue): `<!-- issue-tracker:status -->` ... `<!-- /issue-tracker:status -->`
- Children checklist (epic only): `<!-- issue-tracker:children -->` ... `<!-- /issue-tracker:children -->`

Update path: read body -> replace only the text between the target pair -> write the full body back.

## Dedup

Search open and closed issues on the target repo before create. Open twin -> update in place. Closed twin -> ask reopen vs file new.

## Tools

Prefer GitHub MCP. Fall back to `gh` on the same REST endpoints. Full map and `.id` rule: [reference/operation-matrix.md](reference/operation-matrix.md).

Before issue creation, a full issue body edit, or an issue comment, write the
body to a UTF-8 file. Resolve the active managed root (`CLAUDE_CONFIG_DIR` when
set, `~/.claude` otherwise), then run
`<managed-root>/scripts/durable_post_lint.py`. Use `issue-create`, `issue-edit`,
or `issue-comment` as the action, and pass `--repository <owner>/<name>` for the
repository the issue goes to. Send the server write only after exit code `0`.

## Handoff input

Optional issue-candidate JSON from orchestrator or closeout. Full schema and consume path: [reference/handoff-schema.md](reference/handoff-schema.md).

## Close the sub-issue through the PR (required when a fix ships)

GitHub closes the sub-issue when someone **merges** a pull request into the **default branch** and that PR carries a closing keyword for the issue.

**Required on the PR that merges into the default branch:** put `Closes #N` in the PR body for each finished sub-issue. Use one keyword per issue: write `Closes #12` and `Closes #13` (a comma-separated list closes only the first number).

**Preferred on commits:** also put `Closes #N` in the first commit message when the fix starts. Commit alone is backup; the PR body is the contract.

**Stacked / intermediate PRs** that do not merge into the default branch: use a plain `#N` reference in the body so the issue links without a false close promise. Put `Closes #N` only on the PR that lands on the default branch.

**Not enough:** a Development "related" link with no closing keyword. **Not enough:** closing the PR without merging.

**A defect found while working the issue stays on the issue.** Keep the issue open and fix the defect through this issue's pull request. A close that routes the defect to another issue or epic leaves the work unfinished, and `hooks/blocking/issue_close_handoff_gate.py` denies it.

**Who owns `#N`:** the agent or session writing the PR must use the correct sub-issue number. Nothing in this package verifies the number matches the fix.

## Return shape

Reply with every affected issue number and URL - no narration after that payload.

## File index

| File | Purpose |
|------|---------|
| `SKILL.md` | Hub: how issue actions work, gotchas, model, markers, dedup, PR auto-close, return shape |
| `reference/body-sections.md` | 390px dark-mode issue layout, 5-point quality floor, kill-switch rule, blueprints, self-check, for a repository with no issue rules of its own |
| `reference/operation-matrix.md` | MCP + `gh` per action; sub-issue `.id` rule |
| `reference/epic-and-sub-issue-model.md` | Epic model, markers, body skeleton, checklist refresh |
| `reference/handoff-schema.md` | Issue-candidate JSON and consume flow |
