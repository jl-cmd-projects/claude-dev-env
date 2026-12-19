"""Behavior of the short form and identifier detector.

Planted cases come from status page data, page text and replies written on
Dec 18 that broke the reader's language rules. Property cases build random
sentences and check each promise across many of them.
"""

from __future__ import annotations

import random
import subprocess
import sys
from pathlib import Path

import pytest
from short_forms import find_short_forms

PROPERTY_CASE_COUNT = 400
LONG_INPUT_SECONDS_LIMIT = 5
SCRIPTS_DIRECTORY = Path(__file__).resolve().parents[1]
LONG_INPUT_RUNNER = (
    "import sys; from short_forms import find_short_forms; "
    "find_short_forms(sys.stdin.read())"
)

ALL_CLEAN_WORDS = (
    "the",
    "build",
    "checks",
    "finished",
    "page",
    "shows",
    "every",
    "task",
    "after",
    "merge",
    "timing",
    "suite",
    "split",
    "runs",
    "faster",
    "today",
    "and",
    "with",
)

EXPANSION_BY_SHORT_FORM = {
    "PR": "pull request",
    "PRs": "pull requests",
    "CI": "cloud checks",
    "ETA": "expected finish",
    "API": "programming interface",
    "SLA": "service agreement",
    "QA": "testing",
    "943s": "943 seconds",
    "5m": "5 minutes",
    "2h": "2 hours",
    "#12646": "pull request 12646",
    "status_core": "status core",
    "page.html": "the page",
}


def _messages(text: str) -> list[str]:
    return [each_hit[2] for each_hit in find_short_forms(text)]


def _random_sentence(generator: random.Random) -> tuple[str, list[str]]:
    all_words = [
        generator.choice(ALL_CLEAN_WORDS) for _ in range(generator.randint(3, 12))
    ]
    all_planted = generator.sample(
        sorted(EXPANSION_BY_SHORT_FORM), generator.randint(1, 3)
    )
    for each_short_form in all_planted:
        all_words.insert(generator.randint(0, len(all_words)), each_short_form)
    return " ".join(all_words) + ".", all_planted


def _spelled_out(sentence: str) -> str:
    return (
        " ".join(
            EXPANSION_BY_SHORT_FORM.get(each_word.rstrip("."), each_word.rstrip("."))
            for each_word in sentence.split()
        )
        + "."
    )


@pytest.mark.parametrize(
    ("planted", "expected"),
    (
        pytest.param(
            "PR 01a: fresh timings for the biggest suite (#12646)",
            ["short-form: PR", "identifier: number-sign"],
            id="status-task-title",
        ),
        pytest.param(
            "Lane runs: main 943s; PR 03 940s and 902s",
            ["time-unit: 943s", "short-form: PR", "time-unit: 940s", "time-unit: 902s"],
            id="status-task-lane-runs",
        ),
        pytest.param(
            "#12646 fresh timings", ["identifier: number-sign"], id="link-label"
        ),
        pytest.param(
            "2h 10m left",
            ["time-unit: 2h", "time-unit: 10m"],
            id="page-time-left",
        ),
        pytest.param("Due every 5m", ["time-unit: 5m"], id="page-heartbeat"),
        pytest.param(
            "tasks[3].estimate_seconds must be a number",
            ["identifier: snake-case-name"],
            id="invalid-data-panel",
        ),
        pytest.param(
            "Rename the CI suite, then share the ETA.",
            ["short-form: CI", "short-form: ETA"],
            id="thread-reply",
        ),
        pytest.param(
            "Load `status_core.js` from page.html.",
            ["identifier: code-span", "identifier: file-name"],
            id="pull-request-body-file-names",
        ),
        pytest.param(
            "Risk is low with <code>fast-check</code> added.",
            ["identifier: code-span"],
            id="pull-request-body-html-code",
        ),
        pytest.param(
            "Run it from /mnt/project-files/agent-status first.",
            ["identifier: path"],
            id="handoff-path",
        ),
        pytest.param("Commit 249cb6a landed.", ["identifier: hash"], id="commit-hash"),
    ),
)
def test_planted_violation_reports(planted: str, expected: list[str]) -> None:
    assert _messages(planted) == expected


@pytest.mark.parametrize(
    "fixed",
    (
        "Fresh timings for the biggest test suite: pull request 12646.",
        "Lane runs: main took 943 seconds, and the refresh took 940 seconds.",
        "2 hours 10 minutes left. Due every 5 minutes.",
        "Task 4 has an estimate of zero.",
        "Pull request 12646: fresh timings",
        "At 10:01 PM, Jon approved the change.",
        "Use Node.js on 12/18/2026 and/or later.",
        "Closes #12646",
        "See [pull request 12646](https://github.com/o/r/pull/12646).",
    ),
)
def test_spelled_out_text_passes(fixed: str) -> None:
    assert find_short_forms(fixed) == []


def test_spelled_out_short_form_passes_after_its_definition() -> None:
    assert _messages("The JSON file.\nJSON (JavaScript Object Notation) is plain.") == [
        "short-form: JSON"
    ]
    assert (
        find_short_forms("JavaScript Object Notation (JSON) files. One JSON file.")
        == []
    )


def test_never_list_fails_even_when_spelled_out() -> None:
    assert _messages("A pull request (PR) opened. The PR passed.") == [
        "short-form: PR",
        "short-form: PR",
    ]


def test_fold_summary_stays_checked_and_closed_body_is_exempt() -> None:
    document_text = (
        "<details><summary>CI detail</summary>\n\nPR 01a took 943s.\n</details>\n"
        "<details open>\n\nPR open\n</details>\n"
    )
    assert find_short_forms(document_text) == [
        (1, 19, "short-form: CI"),
        (7, 1, "short-form: PR"),
    ]


def test_each_planted_short_form_reports() -> None:
    generator = random.Random(20261218)
    for _ in range(PROPERTY_CASE_COUNT):
        sentence, all_planted = _random_sentence(generator)
        assert len(find_short_forms(sentence)) == len(all_planted), sentence


def test_spelling_out_every_planted_short_form_passes() -> None:
    generator = random.Random(20261219)
    for _ in range(PROPERTY_CASE_COUNT):
        sentence, _all_planted = _random_sentence(generator)
        fixed = _spelled_out(sentence)
        assert find_short_forms(fixed) == [], fixed


def test_code_blocks_closed_folds_and_quotes_stay_exempt() -> None:
    generator = random.Random(20261220)
    for _ in range(PROPERTY_CASE_COUNT):
        sentence, _all_planted = _random_sentence(generator)
        for each_wrapped in (
            f"```text\n{sentence}\n```\n",
            f"<details><summary>Detail</summary>\n\n{sentence}\n</details>\n",
            f"> {sentence}\n",
        ):
            assert find_short_forms(each_wrapped) == [], each_wrapped


@pytest.mark.parametrize(
    ("draft", "expected"),
    (
        pytest.param(
            "Wrap it in `<details>` to fold it.\n\nThe PR took 943s.",
            ["identifier: code-span", "short-form: PR", "time-unit: 943s"],
            id="fold-tag-inside-code-span",
        ),
        pytest.param(
            "<details>\nThe PR took 943s.",
            ["short-form: PR", "time-unit: 943s"],
            id="fold-that-never-closes",
        ),
        pytest.param(
            "Latency stayed < 5 minutes and peaked > 9s, PR fine.",
            ["time-unit: 9s", "short-form: PR"],
            id="comparison-signs",
        ),
        pytest.param(
            "~~~\nPR\n```\nPR still fenced\n~~~\nPR out",
            ["short-form: PR"],
            id="fence-closes-on-its-own-marker",
        ),
        pytest.param(
            "The SLA (we discussed this already) holds. SLA again.",
            ["short-form: SLA", "short-form: SLA"],
            id="parentheses-that-do-not-spell-it-out",
        ),
        pytest.param(
            '<details class="openness">\nPR\n</details>', [], id="open-inside-a-value"
        ),
        pytest.param("took 943 s", ["time-unit: 943 s"], id="spaced-unit"),
        pytest.param(
            "Run on EC2 and S3.",
            ["short-form: EC2", "short-form: S3"],
            id="short-form-ending-in-a-digit",
        ),
        pytest.param(
            "I fixed #12 earlier.", ["identifier: number-sign"], id="past-tense-fix"
        ),
        pytest.param(
            "In the 1990s it cost $5m for the 3d model.", [], id="decade-money-3d"
        ),
        pytest.param(
            "Use read/write/execute for the #1 cause.", [], id="word-list-and-rank"
        ),
        pytest.param("- Fixes #12, #13", [], id="closing-keyword-line"),
        pytest.param(
            "Service level agreement (SLA) first. The SLA holds.",
            [],
            id="initials-match",
        ),
        pytest.param(
            "<details>\n<details>\nA\n</details>\nThe PR took 943s.",
            ["short-form: PR", "time-unit: 943s"],
            id="nested-fold-that-never-closes",
        ),
        pytest.param("The run took 1200s.", ["time-unit: 1200s"], id="round-duration"),
        pytest.param("In the late 1980s it was slow.", [], id="decade-after-late"),
        pytest.param(
            "- Run this:\n\n    ```bash\n    git push PR\n    ```\n\nDone.",
            [],
            id="fence-indented-in-a-list",
        ),
        pytest.param(
            "Elastic Compute Cloud (EC2) runs. EC2 again.", [], id="digit-repeats-a-letter"
        ),
        pytest.param(
            "Simple stuff (S3) here. S3 again.",
            ["short-form: S3", "short-form: S3"],
            id="one-word-does-not-spell-it-out",
        ),
        pytest.param(
            "Command-line interface (CLI) runs. The CLI works.",
            [],
            id="hyphenated-expansion",
        ),
        pytest.param(
            "Hypertext Markup Language (HTML) loads. HTML again.",
            [],
            id="letter-from-inside-a-word",
        ),
        pytest.param(
            "The suite dropped from the 1800s baseline to 900s.",
            ["time-unit: 1800s", "time-unit: 900s"],
            id="decade-shape-before-a-duration-noun",
        ),
        pytest.param("Closes #123.", [], id="closing-keyword-with-a-full-stop"),
    ),
)
def test_review_round_one_cases(draft: str, expected: list[str]) -> None:
    assert _messages(draft) == expected


@pytest.mark.parametrize(
    "draft",
    (
        pytest.param("<details>x</details>\n" * 9523, id="many-folds"),
        pytest.param("word " * 40000, id="long-run-of-words"),
        pytest.param("a" * 200000, id="one-long-word"),
        pytest.param("a." * 100000, id="dotted-run"),
        pytest.param("PR\n" * 66000, id="many-lines-with-hits"),
        pytest.param(
            "A9" * 2000 + " (" + " ".join(["b" * 2000] * 10) + ")",
            id="long-short-form-before-long-words",
        ),
    ),
)
def test_long_input_stays_fast(draft: str) -> None:
    try:
        subprocess.run(
            [sys.executable, "-c", LONG_INPUT_RUNNER],
            input=draft.encode(),
            cwd=SCRIPTS_DIRECTORY,
            check=True,
            timeout=LONG_INPUT_SECONDS_LIMIT,
        )
    except subprocess.TimeoutExpired:
        pytest.fail(f"took over {LONG_INPUT_SECONDS_LIMIT} seconds")


def test_same_text_gets_the_same_answer_twice() -> None:
    generator = random.Random(20261221)
    for _ in range(PROPERTY_CASE_COUNT):
        sentence, _all_planted = _random_sentence(generator)
        assert find_short_forms(sentence) == find_short_forms(sentence)
