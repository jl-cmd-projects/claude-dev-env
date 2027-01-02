# Handoff schema

An orchestrator hands the tracker one **issue-candidate** JSON record per obstacle, and gets back the issue number and URL.

```json
{
  "kind": "bug",
  "title": "Magic-value check fires in exempt test files",
  "epic": "hook exemptions for test files",
  "summary": "The magic-value check blocks a valid number in a test file, where test files are exempt.",
  "evidence": "Line 12: Magic value 404 - extract to named constant",
  "where": "packages/claude-dev-env/hooks/blocking/code_rules_enforcer.py",
  "impact": "Hit 3 times in one session on three test files; each forced a workaround move to a module constant.",
  "proposed_fix": "Extend the test-file exemption to cover the magic-value check, so numbers in test bodies pass.",
  "blocking": false
}
```

| Field | What to write | Where it lands |
|---|---|---|
| `kind` | `roadblock`, `task`, `bug`, or `enhancement` | The `type:` label |
| `title` | Short and imperative | The sub-issue title |
| `epic` | The work-stream it belongs under | The parent epic, found or created |
| `summary` | One plain sentence a reader with no context can act on | The `What is happening` bullets |
| `evidence` | The error text, command, or log line from this session, word for word | A code block in `Machine details` |
| `where` | The file, hook, gate, or tool the evidence names, relative to the repository root. No temporary path. | `Machine details` |
| `impact` | Work blocked, times hit, workaround forced, in plain words | `Scope and acceptance` |
| `proposed_fix` | The change, the failure it removes, and when that failure happens. A risky new feature names a kill switch that starts on and turns the feature off right away if anything breaks. | `Scope and acceptance` |
| `blocking` | `true` makes the label `type: roadblock`, whatever `kind` says | The `type:` label |

## For each record, in order

1. Search open and closed issues on the target repository for a twin, as the skill's Dedup section says.
2. Find the epic by its label, or open one.
3. Create the sub-issue from [the sub-issue body](body-sections.md#sub-issue-blueprint-bug-task-enhancement-or-roadblock), include `## Working principles` verbatim from `~/.claude/_shared/prompt-principles/principles.md` when an executing agent will pick it up, and apply its label, creating a missing one.
4. Attach the child to the epic by its REST database `.id`, per [the operation matrix](operation-matrix.md).
5. [Refresh the epic checklist](epic-and-sub-issue-model.md#refresh-the-epic-checklist).

Return the sub-issue number and URL, and the epic's when this call created it.
