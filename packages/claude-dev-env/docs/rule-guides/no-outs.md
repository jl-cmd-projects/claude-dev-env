Back to the [rules index](../../rules/index.md).

# No outs

## In brief

Every part of a change is tested, fixed, and built through its proper path before it ships. A rule binds with no exception clause. A failure report names the test or error line and the run ID, and never labels the failure as chance.

**When this applies:** Always, in every project: each rule, skill, pull request body, review reply, and failure report you write.

## Rule

### Rules have no escape hatch

A rule you write or edit says what the agent does in every case its trigger covers. It holds none of these:

- An exception clause: "unless", "except when", "where practical", "when possible", "if time allows", "as needed", "skip when".
- An opt-out: a flag, a label, an environment variable, or a heading that turns the rule off.
- A soft verb that leaves the choice open: "try to", "consider", "should where you can".

When a case needs other steps, write that case as its own trigger with its own steps. The agent then follows one path for each case, and no path ends with the rule left undone.

### Failures carry their evidence

A report about a failed check, test, job, or run names:

1. The exact failing test name, or the exact error line from the log.
2. The run ID or a link to the run.

It never labels the failure as chance: no "flake", "flaky", "flakiness", "random hiccup", "hiccup", "timing bump", "transient", "intermittent", "one-off", or "spurious". A test that fails on one run and passes on the next has a cause. Compare the failing log with a passing log, name the difference you found, and fix it, or report what you compared and what is still unknown.

Words inside backticks or a fenced block are quoted output, such as a pytest marker named `flaky`, and do not count.

## Examples

| Out | No out |
|---|---|
| Run the tests unless the change is small. | Run the tests on every change. |
| CI was flaky; a rerun passed. | `test_durations.py::should_round_up` failed in run 4471 with `AssertionError: 90 != 120`. Run 4472 passed. The two runs differ in time zone: UTC against America/New_York. |

## Enforcement

No hook checks this rule. The agent applies it.
