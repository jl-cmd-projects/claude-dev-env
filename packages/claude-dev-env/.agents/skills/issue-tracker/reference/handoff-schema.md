# Handoff schema

An orchestrator or the closeout skill hands the tracker one **issue-candidate** JSON record per obstacle. The tracker consumes each record through the full path and returns the issue number and URL.

## The record

```json
{
  "kind": "roadblock | task | bug | enhancement",
  "title": "<short imperative title>",
  "epic": "<work-stream label the sub-issue belongs under>",
  "summary": "<one sentence a reader with zero session context acts on>",
  "evidence": "<verbatim line captured this session: error text, command, or log line>",
  "where": "<file, hook, gate, or tool the evidence names, relative to the repo root>",
  "impact": "<what the obstacle cost: work blocked, count of times hit, workaround forced>",
  "proposed_fix": "<the specific change: name the failure mode and the condition>",
  "blocking": true
}
```

## Field meanings

| Field | Meaning |
|-------|---------|
| `kind` | The sub-issue's `type:` label stem: `roadblock`, `task`, `bug`, or `enhancement`. |
| `title` | The sub-issue title. Short and imperative. |
| `epic` | The work-stream the sub-issue belongs under. The tracker finds or creates the matching epic. |
| `summary` | Plain-language opener for the human `## What is happening` bullets in [body-sections.md](body-sections.md). |
| `evidence` | Verbatim line captured this session, placed in a fenced code block inside `<details><summary>Machine details</summary>`. |
| `where` | Repo-relative file, hook, gate, or tool path (no volatile temp path), placed inside `<details><summary>Machine details</summary>`. |
| `impact` | Plain-language cost placed in the 2-column `Scope and acceptance` card under `Full detail`. |
| `proposed_fix` | Plain-language solution placed in `Scope and acceptance`. When proposing a risky new feature, include a default-on kill-switch flag that turns off right away if anything breaks. |
| `blocking` | `true` routes the sub-issue to `type: roadblock`, overriding `kind`. `false` keeps the `kind` label. |

`kind` maps to the `type:` label. `blocking: true` takes precedence and routes the sub-issue to `type: roadblock`.

## Filled example

```json
{
  "kind": "bug",
  "title": "Inline-collection gate fires in exempt test files",
  "epic": "hook exemptions for test files",
  "summary": "The inline-collection check blocks a valid list literal in a test file, where test files are exempt from the magic-value gate.",
  "evidence": "BLOCKED: [MAGIC_VALUE] Inline list literal [200, 404, 500] in a function body -- extract to a named constant in config/.",
  "where": "packages/claude-dev-env/hooks/blocking/code_rules_enforcer.py",
  "impact": "Hit 3 times in one session on three test files; each forced a workaround move to a module constant.",
  "proposed_fix": "Extend the magic-value test-file exemption to cover the inline-collection check, so list and set literals in test bodies pass.",
  "blocking": false
}
```

## Consume flow

For each record, in order:

1. **Dedup**: search open and closed issues on the target repository for a twin.
2. **Find or create the epic**: match the `epic` label; open a parent with the `epic` label when none matches.
3. **Create the sub-issue**: build the body following [body-sections.md](body-sections.md). Place `summary`, `impact`, and `proposed_fix` in the plain-language human sections, keep `<!-- issue-tracker:status -->` at top-level Markdown inside `Full detail`, and place `evidence` and `where` inside the closed `Machine details` fold.
4. **Labels**: apply the `type:` label from `kind`, or `type: roadblock` when `blocking` is `true`. Create the label when the repository lacks it.
5. **Attach the native sub-issue**: read the child's REST database `.id` and attach it under the epic.
6. **Refresh the epic checklist**: add the child's `- [ ] owner/repo#<N>` line and update the epic status.

The return is the sub-issue number and URL (and the epic number and URL when the epic was created this call).
