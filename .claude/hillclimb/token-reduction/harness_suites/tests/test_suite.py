"""Check the committed harness suites and the rules the suite loader holds them to."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import TypedDict

import pytest

from comparison_support.config.constants import MINIMUM_TRIALS_PER_TASK_PER_ARM
from harness_extractors.config.constants import ANTIGRAVITY_HARNESS, CODEX_HARNESS
from harness_suites.config.constants import (
    ALL_SUITE_PATHS_BY_HARNESS,
    ANTIGRAVITY_SUITE_PATH,
    CODEX_SUITE_PATH,
    TASKS_PATH,
)
from harness_suites.suite import SuiteRunFatal, load_suite, parse_suite
from trial_support.definitions import load_tasks

ARMS_PATH = TASKS_PATH.parent / "arms.json"


class _ArmDocument(TypedDict):
    arm: str
    hypothesis: str
    extra_cli_arguments: list[str]
    prompt_prefix: str


class _SuiteDocument(TypedDict):
    harness: str
    model: str
    reasoning_effort: str
    account_route: str
    max_turns: int
    timeout_seconds: int
    trials_per_task_per_arm: int
    task_ids: list[str]
    parity_caveats: list[str]
    arms: list[_ArmDocument]


def _codex_document() -> _SuiteDocument:
    document: _SuiteDocument = json.loads(CODEX_SUITE_PATH.read_text(encoding="utf-8"))
    return document


def _antigravity_document() -> _SuiteDocument:
    document: _SuiteDocument = json.loads(ANTIGRAVITY_SUITE_PATH.read_text(encoding="utf-8"))
    return document


@pytest.mark.parametrize("harness", [CODEX_HARNESS, ANTIGRAVITY_HARNESS])
def should_load_each_committed_suite_with_the_pre_registered_floor(
    harness: str,
) -> None:
    suite = load_suite(ALL_SUITE_PATHS_BY_HARNESS[harness])
    assert suite.harness == harness
    assert len(suite.task_ids) >= 5
    assert suite.trials_per_task_per_arm >= MINIMUM_TRIALS_PER_TASK_PER_ARM
    assert suite.arm_named("baseline").extra_cli_arguments == ()
    assert len(suite.arms) >= 2
    assert suite.harness == CODEX_HARNESS or suite.model.endswith(suite.reasoning_effort)


def should_run_every_ledgerflow_task_in_both_suites() -> None:
    all_task_ids = {each_task.task_id for each_task in load_tasks(TASKS_PATH)}
    assert set(load_suite(CODEX_SUITE_PATH).task_ids) == all_task_ids
    assert set(load_suite(ANTIGRAVITY_SUITE_PATH).task_ids) == all_task_ids


def should_fix_the_named_models_per_harness() -> None:
    assert load_suite(CODEX_SUITE_PATH).model == "gpt-6.2-sol"
    assert load_suite(ANTIGRAVITY_SUITE_PATH).model == "claude-sonnet-5-5-medium"
    assert load_suite(ANTIGRAVITY_SUITE_PATH).reasoning_effort == "medium"
    assert load_suite(CODEX_SUITE_PATH).reasoning_effort == "high"


def should_give_one_hypothesis_one_prompt_prefix_across_harnesses() -> None:
    codex_arm = load_suite(CODEX_SUITE_PATH).arm_named("request-compression")
    antigravity_arm = load_suite(ANTIGRAVITY_SUITE_PATH).arm_named(
        "request-compression"
    )
    assert codex_arm.prompt_prefix == antigravity_arm.prompt_prefix
    assert codex_arm.prompt_prefix.endswith("\n\n")


def should_leave_the_claude_code_arm_file_without_suite_harnesses() -> None:
    all_arm_harnesses = {
        each_arm["harness"]
        for each_arm in json.loads(ARMS_PATH.read_text(encoding="utf-8"))["arms"]
    }
    assert all_arm_harnesses == {"claude-code"}


def should_name_user_config_gating_for_the_arm_that_drops_config() -> None:
    assert load_suite(CODEX_SUITE_PATH).arm_named("no-user-config").hypothesis == "user-config-gating"


def should_refuse_an_unknown_key() -> None:
    document = {**_codex_document(), "extra": 1}
    with pytest.raises(SuiteRunFatal, match="exactly the keys"):
        parse_suite(document, "codex.json")


def should_refuse_fewer_than_five_tasks() -> None:
    document = _codex_document()
    document["task_ids"] = ["count-limit-failures", "trace-file-writer"]
    with pytest.raises(SuiteRunFatal, match="at least 5 distinct tasks"):
        parse_suite(document, "codex.json")


def should_refuse_a_task_missing_from_the_tasks_file() -> None:
    document = _codex_document()
    document["task_ids"] = [*document["task_ids"][:6], "invented-task"]
    with pytest.raises(SuiteRunFatal, match="invented-task"):
        parse_suite(document, "codex.json")


def should_refuse_fewer_than_five_trials_per_task_per_arm() -> None:
    document = _codex_document()
    document["trials_per_task_per_arm"] = 4
    with pytest.raises(SuiteRunFatal, match="trials_per_task_per_arm"):
        parse_suite(document, "codex.json")


def should_refuse_a_suite_without_a_treatment_arm() -> None:
    document = _codex_document()
    document["arms"] = document["arms"][:1]
    with pytest.raises(SuiteRunFatal, match="at least one treatment"):
        parse_suite(document, "codex.json")


def should_refuse_a_baseline_with_extra_words() -> None:
    document = _codex_document()
    document["arms"][0]["extra_cli_arguments"] = ["--ignore-rules"]
    with pytest.raises(SuiteRunFatal, match="harness defaults"):
        parse_suite(document, "codex.json")


def should_refuse_two_arms_that_differ_only_in_letter_case() -> None:
    document = _codex_document()
    renamed = copy.deepcopy(document["arms"][1])
    renamed["arm"] = "No-User-Config"
    document["arms"].append(renamed)
    with pytest.raises(SuiteRunFatal, match="letter case"):
        parse_suite(document, "codex.json")


@pytest.mark.parametrize(
    "reserved_word",
    ["--model", "-m", "--sandbox=read-only", "-c", "--json", "-mgpt-5.5", "-sread-only", "-cmodel_reasoning_effort=low", "--enable"],
)
def should_refuse_a_codex_flag_the_launcher_sets(reserved_word: str) -> None:
    document = _codex_document()
    document["arms"][1]["extra_cli_arguments"] = [reserved_word]
    with pytest.raises(SuiteRunFatal, match="launcher sets"):
        parse_suite(document, "codex.json")


@pytest.mark.parametrize(
    "reserved_word",
    ["--model", "--effort", "--print", "--output-format=json", "--settings", "-model", "-effort=low"],
)
def should_refuse_an_antigravity_flag_the_launcher_sets(reserved_word: str) -> None:
    document = _antigravity_document()
    document["arms"][1]["extra_cli_arguments"] = [reserved_word]
    with pytest.raises(SuiteRunFatal, match="launcher sets"):
        parse_suite(document, "antigravity.json")


def should_accept_an_antigravity_flag_value_that_spells_a_reserved_name() -> None:
    document = _antigravity_document()
    document["arms"][1]["extra_cli_arguments"] = ["--add-dir", "settings", "--log-file", "p"]
    assert parse_suite(document, "antigravity.json").arms[1].extra_cli_arguments[1] == "settings"


def should_accept_a_treatment_flag_the_launcher_leaves_alone() -> None:
    document = _codex_document()
    document["arms"][1]["extra_cli_arguments"] = ["--ignore-user-config", "--disable=apps"]
    assert parse_suite(document, "codex.json").arms[1].extra_cli_arguments == ("--ignore-user-config", "--disable=apps")


def should_refuse_an_antigravity_model_whose_name_names_another_effort() -> None:
    document = _antigravity_document()
    document["model"] = "claude-sonnet-5-5-low"
    with pytest.raises(SuiteRunFatal, match="must end with -medium"):
        parse_suite(document, "antigravity.json")


def should_refuse_an_effort_the_harness_does_not_offer() -> None:
    document = _codex_document()
    document["reasoning_effort"] = "extreme"
    with pytest.raises(SuiteRunFatal, match="offers"):
        parse_suite(document, "codex.json")


def should_refuse_the_broker_route_for_antigravity() -> None:
    document = _antigravity_document()
    document["account_route"] = "broker"
    with pytest.raises(SuiteRunFatal, match="account_route"):
        parse_suite(document, "antigravity.json")


def should_refuse_a_treatment_that_names_no_hypothesis() -> None:
    document = _codex_document()
    document["arms"][1]["hypothesis"] = "baseline"
    with pytest.raises(SuiteRunFatal, match="hypothesis it tests"):
        parse_suite(document, "codex.json")


def should_refuse_a_file_with_a_repeated_key(tmp_path: Path) -> None:
    suite_path = tmp_path / "codex.json"
    suite_path.write_text(
        '{"harness": "codex-cli", "harness": "codex-cli"}', encoding="utf-8"
    )
    with pytest.raises(SuiteRunFatal, match="strict JSON"):
        load_suite(suite_path)


def should_name_a_missing_arm() -> None:
    with pytest.raises(SuiteRunFatal, match="no arm named"):
        load_suite(CODEX_SUITE_PATH).arm_named("absent")
