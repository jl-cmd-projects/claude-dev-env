"""Drive the model ladder: step arms in arms.json, ladder.json, --ladder-step, and the ladder in the pre-registration."""

from __future__ import annotations

import dataclasses
import json
import logging
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest

import run_trials
from trial_support.config.constants import EVAL_ROOT
from trial_support.definitions import TrialRunFatal, load_arms
from trial_support.dry_run import dry_run_arms
from trial_support.ladder import load_ladder, require_one_step
from trial_support.preflight import held_run_lock
from trial_support.preregistration import (
    PreregistrationTerms,
    write_preregistration,
)
from trial_support.provenance import grader_digest
from trial_support.run_inputs import read_arms
from trial_support.tests.scripted_streams import (
    ScriptedLauncher,
    account_digest_of,
    agreeing_stream,
    answer_grader,
    assistant_event,
    build_eval_root,
)
from trial_support.treatments import arm_digest

SEED = 20261205
PINNED_ACCOUNT = "pinned-account"
PINNED_DIGEST = account_digest_of(PINNED_ACCOUNT)
STEP_ONE = ["baseline-s1", "no-mcp-servers-s1"]
ALL_ARM_NAMES = (
    "baseline",
    "reduced-tool-schema",
    "no-mcp-servers",
    "reduced-tools-no-mcp",
)
STEP_ONE_DIGESTS = {
    "baseline-s1": "53621c8fb9e3",
    "reduced-tool-schema-s1": "191aa774a880",
    "no-mcp-servers-s1": "8672f6a61493",
    "reduced-tools-no-mcp-s1": "a3a85bf4bbc3",
}
M3_DIGESTS = {
    "lean-prefix-s1": "7ffeb78a1a62",
    "batched-turns-s1": "2dcba61ddc6b",
    "tool-output-compaction-s1": "9d040ccf9ac0",
    "output-hygiene-s1": "57e40c40d6fb",
}
M3_REFERENCE_ARM = "lean-prefix-s1"
COLD_UNATTENDED_ARM = "cold-unattended-s1"
ALL_STEP_MODELS = {
    1: ("claude-sonnet-5-5", "medium"),
    2: ("claude-opus-5-5", "medium"),
    3: ("claude-fable-5-2", "high"),
}

def _registered_files(root: Path) -> list[Path]:
    return sorted((root / "preregistration" / "claude-code").glob("*.json"))


def _registered_file(root: Path) -> Path:
    (only_file,) = _registered_files(root)
    return only_file



def _arms_document(root: Path) -> dict[str, Any]:
    return json.loads((root / "arms.json").read_bytes())


def _write_arms(root: Path, all_arms: list[dict[str, Any]]) -> None:
    (root / "arms.json").write_bytes(json.dumps({"arms": all_arms}).encode("utf-8"))


def _ladder_document(root: Path) -> dict[str, Any]:
    return json.loads((root / "ladder.json").read_bytes())


def _write_ladder(root: Path, ladder_document: dict[str, Any]) -> None:
    (root / "ladder.json").write_bytes(json.dumps(ladder_document).encode("utf-8"))


@pytest.fixture
def eval_root(tmp_path: Path) -> Path:
    root = tmp_path / "eval"
    root.mkdir()
    build_eval_root(root, task_count=2)
    shutil.copyfile(EVAL_ROOT / "arms.json", root / "arms.json")
    shutil.copyfile(EVAL_ROOT / "ladder.json", root / "ladder.json")
    return root


def _run(
    root: Path,
    launcher: ScriptedLauncher,
    all_arm_names: list[str],
    ladder_step: int | None,
    is_superseding: bool = False,
) -> int:
    run_directory = root.parent / f"{root.name}-run"
    run_directory.mkdir(exist_ok=True)
    return run_trials.run_arms(
        eval_root=root,
        all_arm_names=all_arm_names,
        trial_count=1,
        task_id=None,
        is_direct=False,
        launcher_factory=lambda is_direct: launcher,
        grader=answer_grader,
        version_probe=lambda: "2.5.0 (Claude Code)",
        run_directory=run_directory,
        order_seed=SEED,
        lock_directory=run_directory,
        account_digest=PINNED_DIGEST,
        ladder_step=ladder_step,
        is_superseding=is_superseding,
    )


def _launcher(model: str) -> ScriptedLauncher:
    return ScriptedLauncher(
        [
            agreeing_stream(
                [
                    assistant_event("msg_a", model, (10, 100, 0, 5)),
                    assistant_event("msg_b", model, (3, 0, 100, 7)),
                ]
            )
        ],
        broker_account=PINNED_ACCOUNT,
    )


def test_the_committed_arms_hold_every_step_of_the_committed_ladder() -> None:
    all_arms = load_arms(EVAL_ROOT / "arms.json")
    ladder_document = load_ladder(EVAL_ROOT)
    assert ladder_document is not None
    assert ladder_document["baseline_too_weak"] == {
        "pooled_pass_fraction_minimum": "4/5",
        "task_pass_fraction_minimum": "3/5",
    }
    for each_step, (each_model, each_effort) in ALL_STEP_MODELS.items():
        step_arms = [each for each in all_arms if each.ladder_step == each_step]
        all_m3_names = [*M3_DIGESTS, COLD_UNATTENDED_ARM] if each_step == 1 else []
        assert sorted(each.arm for each in step_arms) == sorted(
            [f"{each}-s{each_step}" for each in ALL_ARM_NAMES] + all_m3_names
        )
        assert {(each.model, each.reasoning_effort) for each in step_arms} == {
            (each_model, each_effort)
        }
        assert (
            require_one_step(step_arms, each_step)
            == f"step {each_step}, model {each_model}, effort {each_effort}"
        )
    legacy_arms = [each for each in all_arms if each.ladder_step is None]
    assert sorted(each.arm for each in legacy_arms) == sorted(ALL_ARM_NAMES)
    assert {each.model for each in legacy_arms} == {"claude-fable-5-2"}


def test_a_step_arm_differs_from_its_legacy_arm_only_in_name_model_effort_and_step() -> (
    None
):
    all_arms = {each.arm: each for each in load_arms(EVAL_ROOT / "arms.json")}
    for each_name in ALL_ARM_NAMES:
        legacy = all_arms[each_name]
        for each_step, (each_model, each_effort) in ALL_STEP_MODELS.items():
            step_arm = all_arms[f"{each_name}-s{each_step}"]
            assert step_arm == type(legacy)(
                **{
                    **legacy.__dict__,
                    "arm": step_arm.arm,
                    "model": each_model,
                    "reasoning_effort": each_effort,
                    "ladder_step": each_step,
                }
            )


@pytest.mark.parametrize(
    ("arm_name", "ladder_step"),
    [
        ("baseline-s2", 1),
        ("baseline-s1", None),
        ("baseline", 1),
        ("baseline-s0", 0),
        ("baseline-x", True),
    ],
)
def test_an_arm_whose_name_suffix_and_ladder_step_disagree_is_refused(
    eval_root: Path, arm_name: str, ladder_step: object
) -> None:
    all_arms = _arms_document(eval_root)["arms"]
    edited = {**all_arms[4], "arm": arm_name}
    if ladder_step is None:
        edited.pop("ladder_step")
    else:
        edited["ladder_step"] = ladder_step
    _write_arms(eval_root, [all_arms[0], edited])
    with pytest.raises(TrialRunFatal):
        load_arms(eval_root / "arms.json")


def test_two_arms_of_one_step_must_share_a_model(eval_root: Path) -> None:
    all_arms = _arms_document(eval_root)["arms"]
    _write_arms(eval_root, [all_arms[4], {**all_arms[5], "model": "claude-opus-5-5"}])
    with pytest.raises(TrialRunFatal, match="ladder step 1 must share one model"):
        load_arms(eval_root / "arms.json")


def test_arms_of_different_steps_may_differ_in_model(eval_root: Path) -> None:
    assert len(load_arms(eval_root / "arms.json")) == 21


@pytest.mark.parametrize(
    ("all_arm_names", "ladder_step", "expected_text"),
    [
        (["baseline-s1", "no-mcp-servers-s2"], 1, "arms span steps"),
        (["baseline-s1", "baseline"], 1, "arms span steps"),
        (STEP_ONE, None, "named arms are ladder step 1"),
        (STEP_ONE, 2, "named arms are ladder step 1"),
        (["baseline", "no-mcp-servers"], 1, "named arms are ladder step None"),
    ],
)
def test_a_run_whose_arms_are_not_the_named_step_is_refused_and_launches_nothing(
    eval_root: Path,
    caplog: pytest.LogCaptureFixture,
    all_arm_names: list[str],
    ladder_step: int | None,
    expected_text: str,
) -> None:
    launcher = _launcher("claude-sonnet-5-5")
    with caplog.at_level(logging.ERROR, logger="run_trials.summary"):
        assert _run(eval_root, launcher, all_arm_names, ladder_step) == 2
    assert launcher.all_requests == []
    assert expected_text in caplog.text
    assert (eval_root / "trials.jsonl").read_bytes() == b""


def test_a_step_arm_whose_model_differs_from_the_ladder_is_refused(
    eval_root: Path, caplog: pytest.LogCaptureFixture
) -> None:
    ladder_document = _ladder_document(eval_root)
    ladder_document["steps"]["claude-code"][0]["model"] = (
        "claude-sonnet-9-9"
    )
    _write_ladder(eval_root, ladder_document)
    launcher = _launcher("claude-sonnet-5-5")
    with caplog.at_level(logging.ERROR, logger="run_trials.summary"):
        assert _run(eval_root, launcher, STEP_ONE, 1) == 2
    assert launcher.all_requests == []
    assert "claude-sonnet-9-9" in caplog.text


def test_a_step_run_without_a_ladder_file_is_refused(eval_root: Path) -> None:
    (eval_root / "ladder.json").unlink()
    launcher = _launcher("claude-sonnet-5-5")
    assert _run(eval_root, launcher, STEP_ONE, 1) == 2
    assert launcher.all_requests == []


@pytest.mark.parametrize(
    "damage",
    [
        lambda doc: doc.pop("baseline_too_weak"),
        lambda doc: doc["baseline_too_weak"].update(
            {"pooled_pass_fraction_minimum": "5/4"}
        ),
        lambda doc: doc["baseline_too_weak"].update(
            {"task_pass_fraction_minimum": True}
        ),
        lambda doc: doc["steps"]["claude-code"].reverse(),
        lambda doc: doc["steps"]["claude-code"][0].pop(
            "reasoning_effort"
        ),
        lambda doc: doc.update({"step_up_verdicts": []}),
        lambda doc: doc.update({"extra": 1}),
    ],
)
def test_a_malformed_ladder_is_refused(eval_root: Path, damage: Any) -> None:
    ladder_document = _ladder_document(eval_root)
    damage(ladder_document)
    _write_ladder(eval_root, ladder_document)
    with pytest.raises(TrialRunFatal):
        load_ladder(eval_root)


def test_a_step_run_launches_the_step_model_and_keeps_its_records_apart(
    eval_root: Path,
) -> None:
    launcher = _launcher("claude-sonnet-5-5")
    assert _run(eval_root, launcher, STEP_ONE, 1) == 0
    assert {(each.model, each.reasoning_effort) for each in launcher.all_requests} == {("claude-sonnet-5-5", "medium")}
    all_rows = [
        json.loads(each)
        for each in (eval_root / "trials.jsonl")
        .read_bytes()
        .decode("utf-8")
        .splitlines()
    ]
    assert {each["arm"] for each in all_rows} == set(STEP_ONE)
    assert {(each["model"], each["reasoning_effort"]) for each in all_rows} == {
        ("claude-sonnet-5-5", "medium")
    }
    assert (eval_root / "usage_records/claude-code/baseline-s1").is_dir()
    assert not (eval_root / "usage_records/claude-code/baseline").exists()


def test_the_preregistration_names_the_ladder_and_the_step_arms_it_compares(
    eval_root: Path,
) -> None:
    write_preregistration(
        eval_root,
        read_arms(eval_root, STEP_ONE),
        PreregistrationTerms(1, SEED, PINNED_DIGEST),
    )
    registered = json.loads(_registered_file(eval_root).read_bytes())
    assert registered["ladder"] == _ladder_document(eval_root)
    assert _registered_file(eval_root).name.startswith("s1-")
    assert registered["arm_digests"] == {
        each.arm: arm_digest(each) for each in read_arms(eval_root, STEP_ONE)
    }
    launcher = _launcher("claude-sonnet-5-5")
    assert _run(eval_root, launcher, STEP_ONE, 1) == 0


def test_a_ladder_changed_after_the_preregistration_is_refused(
    eval_root: Path, caplog: pytest.LogCaptureFixture
) -> None:
    write_preregistration(
        eval_root,
        read_arms(eval_root, STEP_ONE),
        PreregistrationTerms(1, SEED, PINNED_DIGEST),
    )
    ladder_document = _ladder_document(eval_root)
    ladder_document["baseline_too_weak"]["pooled_pass_fraction_minimum"] = "3/5"
    _write_ladder(eval_root, ladder_document)
    launcher = _launcher("claude-sonnet-5-5")
    with caplog.at_level(logging.ERROR, logger="run_trials.summary"):
        assert _run(eval_root, launcher, STEP_ONE, 1) == 2
    assert launcher.all_requests == []
    assert "ladder pre-registered" in caplog.text


def test_a_dry_run_names_the_step_model_and_effort(
    eval_root: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger="run_trials.summary"):
        assert (
            dry_run_arms(
                eval_root,
                STEP_ONE,
                1,
                None,
                False,
                lambda: "/opt/bin/claude",
                SEED,
                PINNED_DIGEST,
                ladder_step=1,
            )
            == 0
        )
    assert "ladder: step 1, model claude-sonnet-5-5, effort medium" in caplog.messages
    assert (
        dry_run_arms(
            eval_root,
            STEP_ONE,
            1,
            None,
            False,
            lambda: "/opt/bin/claude",
            SEED,
            PINNED_DIGEST,
        )
        == 2
    )


def test_command_line_passes_the_ladder_step(
    monkeypatch: pytest.MonkeyPatch, eval_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_trials.py",
            "--arm",
            "baseline-s2",
            "--trials",
            "1",
            "--ladder-step",
            "2",
            "--dry-run",
        ],
    )
    monkeypatch.setattr(run_trials, "resolve_claude", lambda: "/opt/bin/claude")
    monkeypatch.setattr(run_trials.summary_logger, "handlers", [])
    assert run_trials.main(eval_root=eval_root, checkout=lambda root: "c" * 40) == 0
    assert "ladder: step 2, model claude-opus-5-5, effort medium" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("field_name", "field_text"),
    [("model", "claude-opus-5-5"), ("reasoning_effort", "high")],
)
def test_loading_arms_refuses_a_step_arm_that_differs_from_the_ladder_plan(
    eval_root: Path, field_name: str, field_text: str
) -> None:
    all_arms = _arms_document(eval_root)["arms"]
    _write_arms(
        eval_root,
        [{**each, field_name: field_text} if each.get("ladder_step") == 1 else each for each in all_arms],
    )
    with pytest.raises(TrialRunFatal, match="ladder.json"):
        load_arms(eval_root / "arms.json")
    launcher = _launcher("claude-sonnet-5-5")
    assert _run(eval_root, launcher, STEP_ONE, 1) == 2
    assert launcher.all_requests == []


def test_loading_arms_refuses_step_arms_without_a_ladder_file(eval_root: Path) -> None:
    (eval_root / "ladder.json").unlink()
    with pytest.raises(TrialRunFatal, match="ladder.json"):
        load_arms(eval_root / "arms.json")


def test_loading_arms_refuses_a_step_the_ladder_does_not_list(eval_root: Path) -> None:
    ladder_document = _ladder_document(eval_root)
    ladder_document["steps"]["claude-code"] = ladder_document["steps"]["claude-code"][:2]
    _write_ladder(eval_root, ladder_document)
    with pytest.raises(TrialRunFatal, match="step 3"):
        load_arms(eval_root / "arms.json")


def test_step_one_arm_digests_equal_the_digests_main_gives_the_step_one_records() -> None:
    all_arms = {each.arm: each for each in load_arms(EVAL_ROOT / "arms.json")}
    assert {each_name: arm_digest(all_arms[each_name]) for each_name in STEP_ONE_DIGESTS} == STEP_ONE_DIGESTS


ALL_STEP_ONE_ARMS = [f"{each}-s1" for each in ALL_ARM_NAMES]
STEP_ONE_GRADER_DIGEST = "965dbd267294"


def test_step_one_records_without_the_new_provenance_keys_survive_a_pinned_interleaved_resume(eval_root: Path) -> None:
    assert grader_digest() == STEP_ONE_GRADER_DIGEST
    assert _run(eval_root, _launcher("claude-sonnet-5-5"), ALL_STEP_ONE_ARMS, 1) == 0
    all_arms = {each.arm: each for each in load_arms(eval_root / "arms.json")}
    for each_arm_name in ALL_STEP_ONE_ARMS:
        log_path = eval_root / f"run_logs/claude-code/{each_arm_name}.jsonl"
        all_lines = [json.loads(each) for each in log_path.read_bytes().decode("utf-8").splitlines()]
        for each_line in all_lines:
            each_line.pop("runner_digest")
            each_line.pop("source_commit", None)
            assert each_line["grader_digest"] == STEP_ONE_GRADER_DIGEST
            assert each_line["account_digest"] == PINNED_DIGEST
            assert each_line["arm_digest"] == STEP_ONE_DIGESTS[each_arm_name] == arm_digest(all_arms[each_arm_name])
        log_path.write_bytes("".join(json.dumps(each, ensure_ascii=True) + chr(10) for each in all_lines).encode("utf-8"))
    before = {
        each.relative_to(eval_root).as_posix(): each.read_bytes()
        for each in sorted(eval_root.rglob("*"))
        if each.is_file() and each.relative_to(eval_root).parts[0] in {"trials.jsonl", "usage_records", "run_logs"}
    }
    resumed = _launcher("claude-sonnet-5-5")
    assert _run(eval_root, resumed, ALL_STEP_ONE_ARMS, 1) == 0
    assert resumed.all_requests == []
    superseding = _launcher("claude-sonnet-5-5")
    assert _run(eval_root, superseding, ALL_STEP_ONE_ARMS, 1, is_superseding=True) == 2
    assert superseding.all_requests == []
    after = {each_name: (eval_root / each_name).read_bytes() for each_name in before}
    assert after == before


STEP_TWO = ["baseline-s2", "no-mcp-servers-s2"]


def test_the_writer_writes_a_later_step_beside_a_step_one_file_that_governs_trials(eval_root: Path) -> None:
    write_preregistration(eval_root, read_arms(eval_root, STEP_ONE), PreregistrationTerms(1, SEED, PINNED_DIGEST))
    step_one_file = _registered_file(eval_root)
    step_one_bytes = step_one_file.read_bytes()
    assert _run(eval_root, _launcher("claude-sonnet-5-5"), STEP_ONE, 1) == 0
    write_preregistration(
        eval_root,
        read_arms(eval_root, STEP_TWO),
        PreregistrationTerms(1, SEED, PINNED_DIGEST),
        None,
        "2.5.0 (Claude Code)",
    )
    (step_two_file,) = [each for each in _registered_files(eval_root) if each != step_one_file]
    assert step_two_file.name.startswith("s2-")
    assert set(json.loads(step_two_file.read_bytes())["arm_digests"]) == set(STEP_TWO)
    assert step_one_file.read_bytes() == step_one_bytes
    with pytest.raises(TrialRunFatal, match="already holds"):
        write_preregistration(
            eval_root,
            read_arms(eval_root, STEP_ONE),
            PreregistrationTerms(1, SEED, PINNED_DIGEST),
            None,
            "2.5.0 (Claude Code)",
        )


def test_command_line_writer_locks_every_arm_it_registers(
    eval_root: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    lock_directory = tmp_path / "ladder-locks"
    lock_directory.mkdir()
    monkeypatch.setattr(run_trials.tempfile, "gettempdir", lambda: str(lock_directory))
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_trials.py", "--arm", "baseline-s1", "--arm", "no-mcp-servers-s1", "--interleave",
            "--ladder-step", "1", "--trials", "1", "--account-digest", PINNED_DIGEST, "--write-preregistration",
        ],
    )
    monkeypatch.setattr(run_trials.summary_logger, "handlers", [])
    (step_one_arm,) = read_arms(eval_root, ["no-mcp-servers-s1"])
    with held_run_lock(lock_directory, step_one_arm):
        assert run_trials.main(eval_root=eval_root, checkout=lambda root: "f" * 40) == 2
    assert not _registered_files(eval_root)


def test_m3_arm_digests_equal_the_digests_their_preregistration_commit_gives() -> None:
    all_arms = {each.arm: each for each in load_arms(EVAL_ROOT / "arms.json")}
    assert {each_name: arm_digest(all_arms[each_name]) for each_name in M3_DIGESTS} == M3_DIGESTS


def test_each_m3_treatment_names_the_lean_prefix_arm_as_its_reference() -> None:
    all_arms = {each.arm: each for each in load_arms(EVAL_ROOT / "arms.json")}
    assert {each_name: all_arms[each_name].reference_arm for each_name in M3_DIGESTS} == {
        "lean-prefix-s1": None,
        "batched-turns-s1": M3_REFERENCE_ARM,
        "tool-output-compaction-s1": M3_REFERENCE_ARM,
        "output-hygiene-s1": M3_REFERENCE_ARM,
    }


def test_the_reference_arm_stays_out_of_the_arm_digest() -> None:
    all_arms = {each.arm: each for each in load_arms(EVAL_ROOT / "arms.json")}
    treated_arm = all_arms["batched-turns-s1"]
    assert arm_digest(treated_arm) == arm_digest(dataclasses.replace(treated_arm, reference_arm="baseline-s1"))


@pytest.mark.parametrize(
    ("reference_name", "refusal"),
    [
        ("missing-arm-s1", "must name another arm of its harness and ladder step"),
        ("batched-turns-s1", "must name another arm of its harness and ladder step"),
        ("baseline-s2", "must name another arm of its harness and ladder step"),
        ("", "reference_arm must match"),
        (7, "reference_arm must match"),
    ],
)
def test_a_reference_arm_outside_the_arms_step_is_refused(
    eval_root: Path, reference_name: object, refusal: str
) -> None:
    all_entries = {each["arm"]: each for each in _arms_document(eval_root)["arms"]}
    _write_arms(
        eval_root,
        [
            all_entries["baseline-s1"],
            all_entries["baseline-s2"],
            {**all_entries["batched-turns-s1"], "reference_arm": reference_name},
        ],
    )
    with pytest.raises(TrialRunFatal, match=refusal):
        load_arms(eval_root / "arms.json")


def test_cold_unattended_arm_launches_with_every_field_of_the_step_one_baseline() -> None:
    all_arms_by_name = {each_arm["arm"]: dict(each_arm) for each_arm in _arms_document(EVAL_ROOT)["arms"]}
    cold_arm = all_arms_by_name[COLD_UNATTENDED_ARM]
    baseline_arm = all_arms_by_name["baseline-s1"]

    assert {**cold_arm, "arm": "baseline-s1"} == baseline_arm
    assert "reference_arm" not in cold_arm
