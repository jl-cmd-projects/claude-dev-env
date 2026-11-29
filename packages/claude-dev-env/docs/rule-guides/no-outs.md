Back to the [rules index](../../rules/index.md).

# No outs

## In brief

Every part of a change is tested, fixed, and built through its proper path before it ships. A rule binds with no exception clause. A pull request proves all of its change before it opens. A failure report names the test or error line and the run ID, and never labels the failure as chance.

**When this applies:** Always, in every project: each rule, skill, pull request body, proof section, review reply, and failure report you write.

## Rule

### Rules have no escape hatch

A rule you write or edit says what the agent does in every case its trigger covers. It holds none of these:

- An exception clause: "unless", "except when", "where practical", "when possible", "if time allows", "as needed", "skip when".
- An opt-out: a flag, a label, an environment variable, or a heading that turns the rule off.
- A soft verb that leaves the choice open: "try to", "consider", "should where you can".

When a case needs other steps, write that case as its own trigger with its own steps. The agent then follows one path for each case, and no path ends with the rule left undone.

### Pull requests prove all of their change before they open

A pull request body holds proof for every part of the change. It holds none of these:

- A "Not covered", "Untested", "Unproven", "Skipped", "Known gaps", "After merge", or "Post-merge" heading.
- A line that says a part is not covered, untested, skipped, or checked after the merge.
- A first run planned for after the merge, such as "the first nightly run confirms it".

When a part does not run on the branch yet, make it run there before you open the pull request:

- A scheduled or dispatch-only workflow gets a run of its script from the branch with the inputs the workflow passes, or a local run of the workflow file, such as `act`. A `pull_request` trigger starts only once the pull request exists, so it gives no run before the pull request opens.
- A platform you have not tried, such as Windows, gets a run on that platform: a CI job, a runner, or the user's machine through Remote Control.
- A step that needs a signed-in account or a device runs through the tool that reaches it.

A workflow file that the default branch does not have yet follows this rule too. Its first run happens on the branch before the pull request opens, and no "After merge" heading records that run.

When no tool reaches that part, leave the pull request unopened. Tell the user in three short sentences what you could not run and which tool would make it possible, as [proof-before-pull-request.md](proof-before-pull-request.md) describes.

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
| ## Not covered: Windows. | Windows run: `pytest -q` on runner `win-2`, 214 passed. |
| The first nightly run after merge confirms it. | `act schedule -W .github/workflows/nightly.yml` on the branch: job `build` succeeded. |
| CI was flaky; a rerun passed. | `test_durations.py::should_round_up` failed in run 4471 with `AssertionError: 90 != 120`. Run 4472 passed. The two runs differ in time zone: UTC against America/New_York. |

## Enforcement

`hooks/blocking/pull_request_proof.py` reads each new pull request body and each body edit. It reads the body with the vendored [markdown-it-py](https://pypi.org/project/markdown-it-py/) reader in `hooks/_vendor/`, so it sees what GitHub renders. It denies a body with a "Not covered", "Untested", "Unproven", "Skipped", "Known gaps", "After merge", or "Post-merge" heading at any level, as a `#` heading or as a line underlined with `=` or `-`, also inside a list item or a quote, also in bold, and also as an HTML `h1` to `h6` element, with the text of a `code` element inside it kept, with HTML entities decoded and a run of spaces or `&nbsp;` read as one space. A heading whose lines read as one starts with the word, so a `Known` line over a `gaps` line over `-----` counts. A heading in a fenced block, an indented code block or an HTML comment is quoted or hidden and passes, and so does text that only shows HTML, such as `&lt;h2&gt;`. It denies a body whose prose, outside inline code, fenced blocks, indented code blocks, HTML comments, HTML `pre` and `code` elements closed by their own end tag, and tag attributes, with emphasis marks dropped, the entities in raw HTML decoded, and the cells of one table row read as one line, says flake, flaky, flakiness, hiccup, or timing bump. It denies transient, intermittent, one-off, or spurious on a line that reports a failed run: a rerun, a failure, failures followed by was, were, is, are, seemed, or looked and then the chance word next or one word on, CI with a failure word later on the line or with hit, reported, threw, raised, showed, gave, got, encountered, saw, had, ran into, produced, returned, or logged and then an error within four words, past punctuation such as a colon, or a test, check, job, build, step, run, workflow, or pipeline followed by failed, fails, failing, broke, crashed, errored, or timed out. A line such as "Retries on transient network failures", "Adds a one-off migration job to CI", or "CI had a one-off migration to improve error reporting" describes code and passes. Its proof section checks still deny a proof line that says a part is not proven or holds a merge word. `hooks_constants/pull_request_proof_constants.py` holds `OUT_HEADING_WORDS_PATTERN`, `CHANCE_LABEL_PATTERN`, `CONTEXT_CHANCE_LABEL_PATTERN`, and `FAILURE_CONTEXT_PATTERN`.

Escape hatches in rules, and failure reports outside a pull request body, have no hook. The agent applies those parts.
