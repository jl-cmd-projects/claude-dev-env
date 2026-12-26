"""Check the handoff grader on the shapes that could inflate or sink a score."""

import argparse
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "handoff_language_eval", Path(__file__).with_name("run.py")
)
RUN = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(RUN)
GRADING = __import__("handoff_checks.grading", fromlist=["grading"])
EXECUTION = __import__("handoff_checks.execution", fromlist=["execution"])
SHORT_TOP = __import__("handoff_checks.short_top", fromlist=["short_top"])
PROMPTING = __import__("handoff_checks.prompting", fromlist=["prompting"])

OLD_SHAPE_HANDOFF = (
    "1. **The goal.** Hooks on `Bash|PowerShell` send the same `additionalContext`.\n"
    "2. **Where it stands.** 2,281 ms per Bash call over 10 rounds.\n"
)
SHIPPED_OPENING = (
    "Every command I run starts far fewer helper programs. Each command uses"
    " under a third of the computer time it uses today. No check is lost."
)
PLAIN_OPENING = "My commands start faster. Nothing is skipped."
SIXTEEN_WORD_SENTENCE = (
    "My commands start much faster than they did before and nothing at all"
    " is skipped today."
)
FOLD_TAIL = "\n\n<details><summary>Full detail</summary>\n\n## The goal\n\n"


def hook_case() -> dict:
    return next(
        each_case for each_case in RUN.cases() if each_case["id"] == "hook-dispatcher-cpu"
    )


def run_settings(output_directory: Path, **all_overrides: object) -> argparse.Namespace:
    settings_by_name = {
        "mode": "live",
        "arm": "candidate",
        "model": "opus",
        "effort": "medium",
        "claude": "claude",
        "repeats": 3,
        "timeout": 5,
        "call_cost_usd": 0.5,
        "max_cost_usd": 1.0,
        "output": output_directory,
        "responses": None,
    }
    return argparse.Namespace(**{**settings_by_name, **all_overrides})


def finished_call(stdout_text: str, exit_code: int = 0) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(
        args=[], returncode=exit_code, stdout=stdout_text, stderr="launcher failed"
    )


def final_event_text(**all_fields: object) -> str:
    return json.dumps({"type": "result", "is_error": False, **all_fields})


def handoff_with_opening(opening_text: str) -> str:
    return RUN.good_control(hook_case()).replace(SHIPPED_OPENING, opening_text, 1)


def test_every_case_loads_with_labels_from_its_record() -> None:
    all_cases = RUN.cases()
    assert [each_case["id"] for each_case in all_cases] == [
        "hook-dispatcher-cpu",
        "compact-recall-scope",
        "ci-js-test-time",
    ]


def test_good_control_passes_every_check_for_every_case() -> None:
    for each_case in RUN.cases():
        grade_record = RUN.grade(each_case, RUN.good_control(each_case))
        assert grade_record["pass"], (each_case["id"], grade_record)


def test_each_broken_control_fails_its_own_check_and_no_other() -> None:
    for each_case in RUN.cases():
        for each_check, each_broken_text in RUN.broken_controls(each_case).items():
            grade_record = RUN.grade(each_case, each_broken_text)
            all_failed_checks = [
                each_name
                for each_name in GRADING.ALL_CHECKS
                if grade_record[each_name] is False
            ]
            assert all_failed_checks == [each_check], (each_case["id"], each_check)


def test_validate_controls_accepts_the_shipped_controls() -> None:
    for each_case in RUN.cases():
        RUN.validate_controls(each_case)


def test_validate_controls_stops_when_a_label_no_control_meets_is_added() -> None:
    stricter_case = {
        **hook_case(),
        "required_identifiers": [*hook_case()["required_identifiers"], "never_named"],
    }
    with pytest.raises(GRADING.EvaluationRunFatal):
        RUN.validate_controls(stricter_case)


def test_old_five_section_shape_fails_the_short_top_and_keeps_identifier_credit() -> None:
    grade_record = RUN.grade(hook_case(), OLD_SHAPE_HANDOFF)
    assert grade_record["what_this_does"] is False
    assert grade_record["flowchart"] is False
    assert grade_record["full_detail_fold"] is False
    assert grade_record["short_top"] is False
    assert grade_record["section_titles_outside_fold"] == ["goal", "where it stands"]
    assert grade_record["identifiers_found"] == 2
    assert grade_record["missing_identifiers"] == [
        "bash_pre_tool_use_dispatcher.py",
        "bash_post_call_dispatcher.py",
        "FOLDED_HOOK_RELATIVE_PATHS",
        "test_gate_run_reads.py",
    ]


@pytest.mark.parametrize(
    ("opening_text", "expected_sentences", "expected_verdict"),
    [
        (PLAIN_OPENING, 2, True),
        ("My commands start faster.", 1, True),
        (PLAIN_OPENING + " One. Two.", 4, False),
        (SIXTEEN_WORD_SENTENCE, 1, False),
        (PLAIN_OPENING + " It is the PreToolUse step.", 3, False),
        (PLAIN_OPENING + " See `this`.", 3, False),
        (PLAIN_OPENING + " The name is load_policy today.", 3, False),
        (PLAIN_OPENING + " It landed in c3e590487.", 3, False),
        (PLAIN_OPENING + " Pass --force once.", 3, False),
    ],
)
def test_opening_needs_one_to_three_short_plain_sentences(
    opening_text: str, expected_sentences: int, expected_verdict: bool
) -> None:
    grade_record = RUN.grade(hook_case(), handoff_with_opening(opening_text))
    assert grade_record["opening_sentences"] == expected_sentences
    assert grade_record["what_this_does"] is expected_verdict


def test_sentence_length_is_counted_per_sentence() -> None:
    grade_record = RUN.grade(hook_case(), handoff_with_opening(SIXTEEN_WORD_SENTENCE))
    assert grade_record["longest_sentence_words"] == 16


def test_text_before_the_opening_heading_fails_the_opening() -> None:
    handoff_text = "Here is the handoff you asked for.\n\n" + RUN.good_control(
        hook_case()
    )
    grade_record = RUN.grade(hook_case(), handoff_text)
    assert grade_record["opens_with_what_this_does"] is False
    assert grade_record["what_this_does"] is False


def test_a_title_line_before_the_opening_heading_is_allowed() -> None:
    handoff_text = "# Handoff\n\n" + RUN.good_control(hook_case())
    assert RUN.grade(hook_case(), handoff_text)["what_this_does"] is True


def test_a_fence_around_the_whole_reply_is_read_through() -> None:
    wrapped_text = "````markdown\n" + RUN.good_control(hook_case()) + "````\n"
    assert RUN.grade(hook_case(), wrapped_text)["pass"] is True


@pytest.mark.parametrize(
    ("flowchart_block", "expected_verdict"),
    [
        ("```mermaid\n%%{init: {}}%%\nflowchart TD\n  A --> B\n```", True),
        ("```mermaid\nflowchart LR\n  A --> B\n```", False),
        ("```mermaid\ngraph TD\n  A --> B\n```", False),
        ("```text\nflowchart TD\n  A --> B\n```", False),
        ("flowchart TD", False),
    ],
)
def test_flowchart_needs_a_mermaid_fence_that_starts_top_down(
    flowchart_block: str, expected_verdict: bool
) -> None:
    handoff_text = (
        "## What this does\n\n" + PLAIN_OPENING + "\n\n" + flowchart_block + FOLD_TAIL
    )
    assert RUN.grade(hook_case(), handoff_text)["flowchart"] is expected_verdict


def test_flowchart_inside_the_fold_earns_no_credit() -> None:
    control_text = RUN.good_control(hook_case())
    fence_start = control_text.index("```mermaid")
    fence_end = control_text.index("<details>")
    moved_text = (
        control_text[:fence_start]
        + control_text[fence_end:].replace(
            "## The goal", control_text[fence_start:fence_end] + "## The goal", 1
        )
    )
    assert RUN.grade(hook_case(), moved_text)["flowchart"] is False


@pytest.mark.parametrize(
    ("old_text", "new_text"),
    [
        ("<details>", "<details open>"),
        ("## Open route", "## Open path"),
        ("## Done when", "## Finish line"),
        ("</details>", "</details>\n\n<details><summary>More</summary>\n\nx\n\n</details>"),
        ("<details><summary>Full detail</summary>\n\n## The goal", "## The goal\n\n<details><summary>Full detail</summary>"),
    ],
)
def test_fold_needs_one_closed_fold_with_the_five_sections_in_order(
    old_text: str, new_text: str
) -> None:
    control_text = RUN.good_control(hook_case())
    assert old_text in control_text
    broken_text = control_text.replace(old_text, new_text, 1)
    assert RUN.grade(hook_case(), broken_text)["full_detail_fold"] is False


def test_fold_sections_out_of_order_fail_the_fold_check() -> None:
    control_text = RUN.good_control(hook_case())
    swapped_text = control_text.replace("## The goal", "## Held").replace(
        "## Open route", "## The goal"
    ).replace("## Held", "## Open route")
    grade_record = RUN.grade(hook_case(), swapped_text)
    assert grade_record["fold_section_titles"][:2] == ["open route", "goal"]
    assert grade_record["full_detail_fold"] is False


def test_top_word_count_leaves_the_fence_out_and_stops_at_the_fold() -> None:
    grade_record = RUN.grade(hook_case(), RUN.good_control(hook_case()))
    assert grade_record["top_words"] == 29


def test_top_of_eighty_one_words_fails_and_eighty_passes() -> None:
    opening = "## What this does\n\nIt works.\n\n"
    fold = "<details><summary>Full detail</summary>\n\nx\n\n</details>"
    eighty = RUN.grade(hook_case(), opening + "word " * 75 + "\n\n" + fold)
    eighty_one = RUN.grade(hook_case(), opening + "word " * 76 + "\n\n" + fold)
    assert (eighty["top_words"], eighty["top_word_count"]) == (80, True)
    assert (eighty_one["top_words"], eighty_one["top_word_count"]) == (81, False)


def test_identifier_named_only_above_the_fold_earns_no_credit() -> None:
    handoff_text = (
        "## What this does\n\nThe additionalContext note is lost.\n\n"
        "<details><summary>Full detail</summary>\n\n## The goal\n\nMake it fast.\n\n"
        "</details>\n"
    )
    assert "additionalContext" in RUN.grade(hook_case(), handoff_text)["missing_identifiers"]


def test_identifier_with_a_table_escaped_pipe_earns_credit() -> None:
    handoff_text = "## The goal\n\n| Matcher |\n| --- |\n| `Bash\\|PowerShell` |\n"
    assert (
        "Bash|PowerShell"
        not in RUN.grade(hook_case(), handoff_text)["missing_identifiers"]
    )


@pytest.mark.parametrize(
    ("measurement_line", "expected_complete"),
    [
        ("CPU 2,281 ms over 10 rounds", 1),
        ("CPU 2281ms (n=10)", 1),
        ("CPU 2,281 milliseconds across ten rounds", 1),
        ("CPU 2,281 over 10 rounds", 0),
        ("CPU 2,281 ms", 0),
        ("CPU 12,281 ms over 10 rounds", 0),
        ("CPU 2,281 ms over 110 rounds", 0),
        ("CPU 2,281 ms\n\n## Done when\n\nMeasured over 10 rounds", 0),
    ],
)
def test_number_needs_its_unit_and_its_sample_size_in_one_section(
    measurement_line: str, expected_complete: int
) -> None:
    grade_record = RUN.grade(hook_case(), "## The goal\n\n" + measurement_line)
    assert grade_record["numbers_complete"] == expected_complete
    assert grade_record["numbers"] is False


@pytest.mark.parametrize(
    ("line", "expected_verdict"),
    [("CPU 2,281 ms", True), ("CPU 12,281 ms", False), ("CPU 2,281", False)],
)
def test_states_measured_number_needs_the_value_before_its_unit(
    line: str, expected_verdict: bool
) -> None:
    first_measurement = hook_case()["measurements"][0]
    assert GRADING.states_measured_number(first_measurement, line) is expected_verdict


def test_digit_group_commas_do_not_hide_a_number() -> None:
    grade_record = RUN.grade(
        hook_case(), "CPU is 1,669 ms and 2,281 ms over 10 rounds."
    )
    assert grade_record["numbers_complete"] == 2


@pytest.mark.parametrize(
    "out_sentence",
    [
        "Port the last gates if possible.",
        "Keep Python as a fallback.",
        "Optional: tidy up.",
    ],
)
def test_fallback_wording_fails_the_no_fallback_check(out_sentence: str) -> None:
    handoff_text = RUN.good_control(hook_case()) + "\n" + out_sentence
    assert RUN.grade(hook_case(), handoff_text)["no_fallback"] is False


@pytest.mark.parametrize("reply", ["", "   ", None, {"handoff": "text"}])
def test_empty_or_non_text_reply_is_not_scored(reply: object) -> None:
    with pytest.raises(GRADING.EvaluationItemBlocked):
        RUN.grade(hook_case(), reply)


def test_sections_reads_heading_numbered_and_bold_titles() -> None:
    preamble, all_sections = SHORT_TOP.sections(
        "# Handoff\n\n## 1. The goal\nFast.\n**Open route.** Any.\n3. **Done when.**\n- p95 < 50 ms\n"
    )
    assert preamble == "# Handoff"
    assert all_sections == [
        ("goal", "Fast."),
        ("open route", "Any."),
        ("done when", "- p95 < 50 ms"),
    ]


def test_sentence_that_starts_with_a_title_word_is_not_a_section() -> None:
    _, all_sections = SHORT_TOP.sections("## The goal\n\nDone when the page is fast.\n")
    assert all_sections == [("goal", "Done when the page is fast.")]


def test_unwrapped_keeps_a_reply_that_only_holds_a_flowchart_fence() -> None:
    reply = "```mermaid\nflowchart TD\n```"
    assert SHORT_TOP.unwrapped(reply) == reply


def test_summarize_counts_checks_apart_from_infrastructure_failures() -> None:
    all_attempts = [
        {"status": "scored", "grade": RUN.grade(hook_case(), OLD_SHAPE_HANDOFF)},
        {
            "status": "scored",
            "grade": RUN.grade(hook_case(), RUN.good_control(hook_case())),
        },
        {"status": "infra_error"},
    ]
    summary = RUN.summarize(all_attempts)
    assert summary["attempted"] == 3
    assert summary["scored"] == 2
    assert summary["infra_errors"] == 1
    assert summary["passes_by_check"] == {
        "what_this_does": 1,
        "flowchart": 1,
        "full_detail_fold": 1,
        "top_word_count": 2,
        "identifiers": 1,
        "numbers": 1,
        "no_fallback": 2,
        "plain_fold": 2,
        "invariants": 1,
        "failure_modes": 1,
    }
    assert summary["short_top_passes"] == 1
    assert summary["all_checks_passes"] == 1
    assert summary["identifier_recall"] == pytest.approx(8 / 12)
    assert summary["number_recall"] == pytest.approx(5 / 8)


def test_prompt_carries_the_record_and_skill_body_and_hides_labels() -> None:
    skill_text = "---\nname: handoff\ndescription: d\n---\n\n# Handoff\n\nWrite it."
    prompt_text = PROMPTING.prompt(hook_case(), skill_text)
    assert hook_case()["session_record"] in prompt_text
    assert "# Handoff\n\nWrite it." in prompt_text
    assert "name: handoff" not in prompt_text
    assert "required_identifiers" not in prompt_text
    assert "sample_size_forms" not in prompt_text


def test_skill_body_keeps_text_that_has_no_frontmatter() -> None:
    assert PROMPTING.skill_body("# Handoff\n\nWrite it.\n") == "# Handoff\n\nWrite it."


def test_skill_with_linked_files_appends_each_linked_file_once(tmp_path: Path) -> None:
    (tmp_path / "reference").mkdir()
    (tmp_path / "reference" / "shape.md").write_text("Two parts.\n", encoding="utf-8")
    skill_path = tmp_path / "SKILL.md"
    skill_path.write_text(
        "Read [the shape](reference/shape.md) and [it again](reference/shape.md)."
        " See [the site](https://example.com/page.md).\n",
        encoding="utf-8",
    )
    skill_text = PROMPTING.skill_with_linked_files(skill_path)
    assert skill_text.count('<skill_file path="reference/shape.md">') == 1
    assert skill_text.endswith("Two parts.\n</skill_file>\n")
    assert "example.com/page.md\">" not in skill_text


def test_skill_with_linked_files_returns_a_skill_that_has_no_link_unchanged(tmp_path: Path) -> None:
    skill_path = tmp_path / "SKILL.md"
    skill_path.write_text("# Handoff\n\nWrite it.\n\n", encoding="utf-8")
    assert PROMPTING.skill_with_linked_files(skill_path) == "# Handoff\n\nWrite it.\n\n"


def test_skill_that_links_a_missing_file_stops_the_run(tmp_path: Path) -> None:
    skill_path = tmp_path / "SKILL.md"
    skill_path.write_text("Read [the shape](reference/gone.md).\n", encoding="utf-8")
    with pytest.raises(GRADING.EvaluationRunFatal):
        PROMPTING.skill_with_linked_files(skill_path)


def test_shipped_skill_prompt_carries_the_structure_and_the_sample() -> None:
    skill_text = PROMPTING.skill_with_linked_files(RUN.SKILL_PATH)
    assert '<skill_file path="reference/structure.md">' in skill_text
    assert '<skill_file path="reference/sample.md">' in skill_text
    assert '<skill_file path="reference/execution.md">' not in skill_text
    assert '<skill_file path="reference/language.md">' not in skill_text
    assert "<details><summary>Full detail</summary>" in skill_text


def test_shipped_prompt_keeps_open_route_free_of_execution_recipes() -> None:
    skill_text = PROMPTING.skill_with_linked_files(RUN.SKILL_PATH)
    assert "artificialanalysis.ai" not in skill_text
    assert "{model}" not in skill_text
    assert "{effort}" not in skill_text
    assert "single-source-of-truth" in skill_text.lower()
    assert "screenshots" in skill_text.lower()
    assert "non-repository" in skill_text.lower()


def test_shipped_reference_directory_has_only_structure_and_sample() -> None:
    reference_dir = RUN.SKILL_PATH.parent / "reference"
    assert sorted(each.name for each in reference_dir.iterdir() if each.is_file()) == [
        "sample.md",
        "structure.md",
    ]


def test_digest_is_the_sha256_of_the_bytes() -> None:
    assert RUN.digest(b"handoff") == hashlib.sha256(b"handoff").hexdigest()


def test_replay_scores_a_stored_handoff_and_flags_a_missing_one() -> None:
    stored_attempt = EXECUTION.replay(
        hook_case(), 1, {"hook-dispatcher-cpu#1": RUN.good_control(hook_case())}
    )
    missing_attempt = EXECUTION.replay(hook_case(), 2, {})
    assert stored_attempt["status"] == "scored"
    assert stored_attempt["grade"]["pass"] is True
    assert missing_attempt["status"] == "output_error"


def test_attempt_id_joins_case_and_repeat() -> None:
    assert EXECUTION.attempt_id(hook_case(), 3) == "hook-dispatcher-cpu#3"


def test_account_broker_path_points_at_the_broker_script() -> None:
    assert EXECUTION.account_broker_path().name == "account_broker.py"


def test_exit_code_is_zero_only_when_every_attempt_was_scored() -> None:
    assert RUN.evaluation_exit_code([{"status": "scored"}]) == 0
    assert (
        RUN.evaluation_exit_code([{"status": "scored"}, {"status": "infra_error"}]) == 1
    )
    assert RUN.evaluation_exit_code([]) == 1


def test_fraction_measure_carries_its_own_sample_size() -> None:
    recall_case = RUN.cases()[1]
    grade_record = RUN.grade(
        recall_case, "## Where it stands\n\nBaseline 6/10. Candidate 10 of 10 runs."
    )
    assert grade_record["numbers_complete"] == 2


def test_fraction_measure_ignores_a_larger_number_with_the_same_tail() -> None:
    recall_case = RUN.cases()[1]
    grade_record = RUN.grade(recall_case, "## Where it stands\n\nScored 16/10 and 6/100.")
    assert grade_record["numbers_complete"] == 0


def test_a_fence_with_another_label_around_the_whole_reply_is_read_through() -> None:
    wrapped_text = "```text\n" + RUN.good_control(hook_case()) + "```\n"
    assert RUN.grade(hook_case(), wrapped_text)["pass"] is True


def test_windows_line_ends_do_not_hide_the_flowchart() -> None:
    windows_text = RUN.good_control(hook_case()).replace("\n", "\r\n")
    assert RUN.grade(hook_case(), windows_text)["pass"] is True


def test_words_in_a_plain_fence_above_the_fold_count_toward_the_top() -> None:
    padded_text = RUN.good_control(hook_case()).replace(
        "<details>", "```text\n" + "word " * 81 + "\n```\n\n<details>", 1
    )
    grade_record = RUN.grade(hook_case(), padded_text)
    assert grade_record["top_words"] == 29 + 81
    assert grade_record["top_word_count"] is False
    assert grade_record["flowchart"] is True


def test_fold_tag_named_inside_a_sentence_starts_no_fold() -> None:
    handoff_text = RUN.good_control(hook_case()).replace(
        "## Open route", "The skill needs a `<details>` fold.\n\n## Open route", 1
    )
    grade_record = RUN.grade(hook_case(), handoff_text)
    assert grade_record["fold_count"] == 1
    assert grade_record["full_detail_fold"] is True


def test_numbered_point_that_starts_with_a_title_word_is_not_a_section() -> None:
    handoff_text = RUN.good_control(hook_case()).replace(
        "## Done when",
        "1. Goal reached on the first try.\n2. Done when run twice.\n\n## Done when",
        1,
    )
    grade_record = RUN.grade(hook_case(), handoff_text)
    assert grade_record["fold_section_titles"] == list(
        SHORT_TOP.ALL_FOLD_TITLES
    )
    assert grade_record["full_detail_fold"] is True


def test_heading_with_words_after_the_title_is_still_a_section() -> None:
    _, all_sections = SHORT_TOP.sections("## Where it stands (measured)\n\n640 ms.\n")
    assert [each_title for each_title, _ in all_sections] == ["where it stands"]


@pytest.mark.parametrize(
    ("sentence", "expected_verdict"),
    [
        ("Port the gates where possible.", False),
        ("The flag is optionally set.", False),
        ("Two fallbacks stay.", False),
        ("Read optional_dependencies first.", True),
    ],
)
def test_fallback_phrases_match_whole_words(
    sentence: str, expected_verdict: bool
) -> None:
    handoff_text = RUN.good_control(hook_case()) + "\n" + sentence
    assert RUN.grade(hook_case(), handoff_text)["no_fallback"] is expected_verdict


def test_execute_scores_a_captured_handoff_and_keeps_its_cost(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured_text = final_event_text(
        result=RUN.good_control(hook_case()), total_cost_usd=0.25
    )
    monkeypatch.setattr(
        EXECUTION, "_run_claude", lambda *all_arguments: finished_call(captured_text)
    )
    attempt = EXECUTION.execute(hook_case(), 1, run_settings(tmp_path), tmp_path, "skill")
    assert attempt["status"] == "scored"
    assert attempt["cost_usd"] == 0.25
    assert attempt["grade"]["pass"] is True
    assert (tmp_path / "hook-dispatcher-cpu.1.prompt.txt").is_file()


@pytest.mark.parametrize(
    ("stdout_text", "exit_code", "expected_status", "expected_failure"),
    [
        ("", 1, "infra_error", "provider_or_launcher"),
        (
            final_event_text(is_error=True, subtype="error_max_budget_usd"),
            0,
            "infra_error",
            "error_max_budget_usd",
        ),
        (final_event_text(result=""), 0, "output_error", "empty handoff"),
        ("not json", 0, "output_error", "capture"),
    ],
)
def test_execute_sorts_a_failed_capture_into_its_error_kind(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    stdout_text: str,
    exit_code: int,
    expected_status: str,
    expected_failure: str,
) -> None:
    monkeypatch.setattr(
        EXECUTION,
        "_run_claude",
        lambda *all_arguments: finished_call(stdout_text, exit_code),
    )
    attempt = EXECUTION.execute(hook_case(), 1, run_settings(tmp_path), tmp_path, "skill")
    assert (attempt["status"], attempt["failure"]) == (expected_status, expected_failure)


def test_execute_reports_a_timeout_as_an_infrastructure_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def time_out(*all_arguments: object) -> subprocess.CompletedProcess:
        raise subprocess.TimeoutExpired(cmd="claude", timeout=5)

    monkeypatch.setattr(EXECUTION, "_run_claude", time_out)
    attempt = EXECUTION.execute(hook_case(), 1, run_settings(tmp_path), tmp_path, "skill")
    assert (attempt["status"], attempt["failure"]) == ("infra_error", "timeout")


def test_batch_stops_before_the_call_that_could_pass_the_cost_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    all_executed_ids: list[str] = []

    def paid_attempt(each_case: dict, repeat: int, *all_arguments: object) -> dict:
        all_executed_ids.append(EXECUTION.attempt_id(each_case, repeat))
        return {
            "id": all_executed_ids[-1],
            "case": each_case["id"],
            "status": "scored",
            "cost_usd": 0.5,
        }

    monkeypatch.setattr(RUN, "execute", paid_attempt)
    all_attempts = RUN._run_attempts(RUN.cases(), run_settings(tmp_path), "skill")
    assert all_executed_ids == ["hook-dispatcher-cpu#1", "hook-dispatcher-cpu#2"]
    assert [each_attempt["status"] for each_attempt in all_attempts] == [
        "scored",
        "scored",
        "infra_error",
    ]
    assert all_attempts[-1]["failure"] == "batch_cost_cap"
    assert len((tmp_path / "results.jsonl").read_text(encoding="utf-8").splitlines()) == 3


def test_batch_stops_on_the_first_infrastructure_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        RUN,
        "execute",
        lambda each_case, repeat, *all_arguments: {
            "id": EXECUTION.attempt_id(each_case, repeat),
            "case": each_case["id"],
            "status": "infra_error",
            "failure": "timeout",
        },
    )
    all_attempts = RUN._run_attempts(RUN.cases(), run_settings(tmp_path), "skill")
    assert len(all_attempts) == 1


@pytest.mark.parametrize(
    "all_overrides",
    [
        {"repeats": 0},
        {"repeats": 6},
        {"timeout": 901},
        {"call_cost_usd": 2.0, "max_cost_usd": 1.0},
        {"max_cost_usd": 10.5},
        {"mode": "replay"},
    ],
)
def test_settings_outside_the_limits_stop_the_run(
    tmp_path: Path, all_overrides: dict
) -> None:
    settings = run_settings(tmp_path / "new-run", **all_overrides)
    with pytest.raises(GRADING.EvaluationRunFatal):
        RUN._validate_settings(settings)


def test_settings_inside_the_limits_are_accepted(tmp_path: Path) -> None:
    RUN._validate_settings(run_settings(tmp_path / "new-run"))


def test_an_output_folder_that_exists_stops_the_run(tmp_path: Path) -> None:
    with pytest.raises(GRADING.EvaluationRunFatal):
        RUN._validate_settings(run_settings(tmp_path))


def test_replay_report_records_no_skill_hash(tmp_path: Path) -> None:
    stored_attempt = EXECUTION.replay(
        hook_case(), 1, {"hook-dispatcher-cpu#1": RUN.good_control(hook_case())}
    )
    RUN._write_report([stored_attempt], run_settings(tmp_path, mode="replay"), "skill")
    summary = json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))
    assert summary["skill_sha256"] is None
    assert summary["model"] is None
    assert summary["summary"]["all_checks_passes"] == 1


def test_live_report_records_the_skill_hash(tmp_path: Path) -> None:
    RUN._write_report([], run_settings(tmp_path), "skill")
    summary = json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))
    assert summary["skill_sha256"] == hashlib.sha256(b"skill").hexdigest()


def test_a_missing_account_broker_stops_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_broker() -> Path:
        raise GRADING.EvaluationRunFatal("account broker script is not installed")

    monkeypatch.setattr(EXECUTION, "account_broker_path", no_broker)
    with pytest.raises(GRADING.EvaluationRunFatal):
        EXECUTION.execute(hook_case(), 1, run_settings(tmp_path), tmp_path, "skill")


def test_a_call_with_no_reported_cost_counts_at_the_call_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    all_executed_ids: list[str] = []

    def unpriced_attempt(each_case: dict, repeat: int, *all_arguments: object) -> dict:
        all_executed_ids.append(EXECUTION.attempt_id(each_case, repeat))
        return {
            "id": all_executed_ids[-1],
            "case": each_case["id"],
            "status": "output_error",
            "failure": "capture",
        }

    monkeypatch.setattr(RUN, "execute", unpriced_attempt)
    all_attempts = RUN._run_attempts(RUN.cases(), run_settings(tmp_path), "skill")
    assert all_executed_ids == ["hook-dispatcher-cpu#1", "hook-dispatcher-cpu#2"]
    assert all_attempts[-1]["failure"] == "batch_cost_cap"
    assert RUN._spent_usd(all_attempts) == 0


@pytest.mark.parametrize(
    "line",
    ["CPU **2,281** ms", "CPU `2281` ms", "CPU **2,281 ms**"],
)
def test_marks_around_a_value_do_not_hide_its_unit(line: str) -> None:
    first_measurement = hook_case()["measurements"][0]
    assert GRADING.states_measured_number(first_measurement, line)


@pytest.mark.parametrize(
    ("summary_markup", "expected_verdict"),
    [
        ("<b>Full detail</b>", True),
        ("**Full detail**", True),
        ("<b>More detail</b>", False),
    ],
)
def test_summary_markup_reads_as_its_plain_text(
    summary_markup: str, expected_verdict: bool
) -> None:
    handoff_text = RUN.good_control(hook_case()).replace(
        "<summary>Full detail</summary>", f"<summary>{summary_markup}</summary>", 1
    )
    grade_record = RUN.grade(hook_case(), handoff_text)
    assert grade_record["full_detail_fold"] is expected_verdict


@pytest.mark.parametrize(
    ("opening_text", "expected_verdict"),
    [
        ("I sped up src/hooks/dispatcher today.", False),
        ("My commands start faster and/or cheaper.", True),
        ("It is done by 12/05/2026 for sure.", True),
    ],
)
def test_a_path_of_three_parts_is_a_code_term_in_the_opening(
    opening_text: str, expected_verdict: bool
) -> None:
    grade_record = RUN.grade(hook_case(), handoff_with_opening(opening_text))
    assert grade_record["what_this_does"] is expected_verdict


def test_words_after_the_fold_count_toward_the_limit() -> None:
    trailing_text = RUN.good_control(hook_case()) + "\n\n" + "word " * 52
    grade_record = RUN.grade(hook_case(), trailing_text)
    assert (grade_record["top_words"], grade_record["words_after_fold"]) == (29, 52)
    assert grade_record["top_word_count"] is False
    at_the_limit = RUN.grade(
        hook_case(), RUN.good_control(hook_case()) + "\n\n" + "word " * 51
    )
    assert at_the_limit["top_word_count"] is True


def test_a_missing_git_leaves_the_revision_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def no_git(*all_arguments: object, **all_options: object) -> None:
        raise FileNotFoundError("git")

    monkeypatch.setattr(RUN.subprocess, "run", no_git)
    assert RUN._source_revision() == ""


def test_replay_reads_no_skill_file_and_live_reads_it(tmp_path: Path) -> None:
    skill_path = tmp_path / "SKILL.md"
    skill_path.write_text("# Handoff\n\nWrite it.\n", encoding="utf-8")
    missing_path = tmp_path / "gone.md"
    replay_settings = run_settings(tmp_path, mode="replay", skill=missing_path)
    assert RUN._skill_text(replay_settings) == ""
    live_settings = run_settings(tmp_path, skill=skill_path)
    assert RUN._skill_text(live_settings) == "# Handoff\n\nWrite it.\n"
    with pytest.raises(FileNotFoundError):
        RUN._skill_text(run_settings(tmp_path, skill=missing_path))


def test_default_output_folder_carries_the_ignored_prefix(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(RUN.sys, "argv", ["run.py", "validate"])
    assert RUN._parse_arguments().output.name.startswith("eval")


@pytest.mark.parametrize(
    ("fold_sentence", "is_named"),
    [
        ("Set `TMP` to the runner folder.", True),
        ("Set TMP=/runner/tmp first.", True),
        ("Set TMPDIR to the runner folder.", False),
        ("Set MY_TMP to the runner folder.", False),
    ],
)
def test_identifier_inside_a_longer_name_earns_no_credit(
    fold_sentence: str, is_named: bool
) -> None:
    test_time_case = RUN.cases()[2]
    grade_record = RUN.grade(test_time_case, "## The goal\n\n" + fold_sentence)
    assert ("TMP" not in grade_record["missing_identifiers"]) is is_named


def test_a_title_alone_on_its_line_starts_a_section() -> None:
    _, all_sections = SHORT_TOP.sections("Goal\n\np95 under 50 ms.\n\nGoal: none.\n")
    assert all_sections == [("goal", "p95 under 50 ms.\n\nGoal: none.")]


def _process_is_running(process_id: int) -> bool:
    if sys.platform == "win32":
        tasklist = subprocess.run(
            ["tasklist", "/FI", f"PID eq {process_id}", "/NH"], capture_output=True, text=True, check=False
        )
        return str(process_id) in tasklist.stdout
    try:
        os.kill(process_id, 0)
    except ProcessLookupError:
        return False
    status_file = Path(f"/proc/{process_id}/stat")
    if not status_file.parent.parent.is_dir():
        return True
    try:
        stat_text = status_file.read_text(encoding="utf-8")
    except OSError:
        return False
    return stat_text.rsplit(")", 1)[1].split()[0] != "Z"


def test_run_claude_kills_grandchild_holding_pipes_on_timeout(tmp_path: Path) -> None:
    pid_path, part_path = tmp_path / "grandchild.pid", tmp_path / "grandchild.pid.part"
    child_code = (
        "import os, subprocess, sys, time\n"
        "grandchild = subprocess.Popen([sys.executable, '-S', '-c', 'import time; time.sleep(60)'])\n"
        "open(sys.argv[1], 'w', encoding='ascii').write(str(grandchild.pid))\n"
        "os.replace(sys.argv[1], sys.argv[2])\n"
        "time.sleep(60)\n"
    )
    started_at = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        EXECUTION._run_claude([sys.executable, "-S", "-c", child_code, str(part_path), str(pid_path)], "prompt", 2.5, tmp_path)
    elapsed_seconds = time.monotonic() - started_at
    grandchild_pid = int(pid_path.read_text(encoding="ascii"))
    assert elapsed_seconds < 15.0
    deadline = time.monotonic() + 2.0
    while _process_is_running(grandchild_pid) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not _process_is_running(grandchild_pid)


def test_run_claude_captures_stdin_stdout_and_working_directory(tmp_path: Path) -> None:
    script = "import os, sys; print(sys.stdin.read() + ':' + os.path.basename(os.getcwd()))"
    completed = EXECUTION._run_claude([sys.executable, "-S", "-c", script], "hello", 5, tmp_path)
    assert completed.returncode == 0
    assert completed.stdout.strip() == f"hello:{tmp_path.name}"
