"""Drive the pre-registration: the writer, and the runner's refusal when the run's inputs differ from it."""

from __future__ import annotations

import hashlib
import json
import logging
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

import run_trials
from trial_support import preregistration, provenance, trial
from trial_support.config.constants import EVAL_ROOT
from trial_support.definitions import TrialRunFatal
from trial_support.dry_run import dry_run_arms
from trial_support.fixture_tree import fixture_tree_hash
from trial_support.meter_preflight import BrokerExit, MeterPreflight
from trial_support.preflight import held_run_lock
from trial_support.preregistration import (
    PreregistrationTerms,
    decision_digest,
    decision_rule_paths,
    preregistration_bytes,
    write_preregistration,
)
from trial_support.provenance import grader_digest, import_closure, runner_digest
from trial_support.run_inputs import read_arms
from trial_support.tests.scripted_streams import (
    ScriptedLaunch,
    ScriptedLauncher,
    SequencedLauncher,
    account_digest_of,
    agreeing_stream,
    answer_grader,
    build_eval_root,
    copy_arms_outside_the_ladder,
    two_request_events,
)
from trial_support.treatments import arm_digest

SEED = 20261205
PINNED_ACCOUNT = "pinned-account"
PINNED_DIGEST = account_digest_of(PINNED_ACCOUNT)
PAIR = ["baseline", "no-mcp-servers"]
CONFIG_DIGEST = "0a1b2c3d4e5f"
OTHER_CONFIG_DIGEST = "5f4e3d2c1b0a"
TERMS = PreregistrationTerms(2, SEED, PINNED_DIGEST)

def _registered_files(root: Path) -> list[Path]:
    return sorted((root / "preregistration" / "claude-code").glob("*.json"))


def _registered_file(root: Path) -> Path:
    (only_file,) = _registered_files(root)
    return only_file



@pytest.fixture
def eval_root(tmp_path: Path) -> Path:
    root = tmp_path / "eval"
    root.mkdir()
    build_eval_root(root, task_count=2)
    copy_arms_outside_the_ladder(EVAL_ROOT / "arms.json", root)
    return root


@pytest.fixture
def registered_root(eval_root: Path) -> Path:
    write_preregistration(eval_root, read_arms(eval_root, PAIR), TERMS)
    return eval_root


def _run(
    root: Path,
    launcher: ScriptedLauncher,
    all_arm_names: list[str] = PAIR,
    trial_count: int = 2,
    order_seed: int = SEED,
    account_digest: str | None = PINNED_DIGEST,
    claude_version: str = "2.5.0 (Claude Code)",
) -> int:
    run_directory = root.parent / f"{root.name}-run"
    run_directory.mkdir(exist_ok=True)
    return run_trials.run_arms(
        eval_root=root,
        all_arm_names=all_arm_names,
        trial_count=trial_count,
        task_id=None,
        is_direct=False,
        launcher_factory=lambda is_direct: launcher,
        grader=answer_grader,
        version_probe=lambda: claude_version,
        run_directory=run_directory,
        order_seed=order_seed,
        lock_directory=run_directory,
        account_digest=account_digest,
    )


def _launcher() -> ScriptedLauncher:
    return ScriptedLauncher(
        [agreeing_stream(two_request_events())], broker_account=PINNED_ACCOUNT
    )


def _registered(root: Path) -> dict[str, Any]:
    return json.loads(_registered_file(root).read_bytes())


def _rewrite(root: Path, all_fields: dict[str, object]) -> None:
    _registered_file(root).write_bytes(
        json.dumps(all_fields).encode("utf-8") + b"\n"
    )


def test_writer_records_every_frozen_input_as_canonical_line_feed_json(
    registered_root: Path,
) -> None:
    file_bytes = _registered_file(registered_root).read_bytes()
    assert b"\r" not in file_bytes and file_bytes.endswith(b"}\n")
    all_fields = json.loads(file_bytes)
    all_arms = read_arms(registered_root, PAIR)
    assert all_fields == {
        "account_digest": PINNED_DIGEST,
        "arm_digests": {each.arm: arm_digest(each) for each in all_arms},
        "claude_version": None,
        "user_config_digest": None,
        "decision_digest": decision_digest(),
        "decision_rule_paths": decision_rule_paths(),
        "fixture_sha256": fixture_tree_hash(registered_root / "fixture"),
        "grader_digest": grader_digest(),
        "harness": "claude-code",
        "ladder": None,
        "runner_digest": runner_digest(),
        "order_seed": SEED,
        "prior_trial_counts": {},
        "run_arms": sorted(PAIR),
        "tasks_sha256": hashlib.sha256(
            (registered_root / "tasks.json").read_bytes()
        ).hexdigest(),
        "trials_per_task": 2,
        "written_from_commit": None,
    }
    assert file_bytes == (
        json.dumps(all_fields, indent=2, sort_keys=True, ensure_ascii=True) + "\n"
    ).encode("utf-8")


def test_writer_is_deterministic(registered_root: Path) -> None:
    first = _registered_file(registered_root).read_bytes()
    write_preregistration(registered_root, read_arms(registered_root, PAIR), TERMS)
    assert _registered_file(registered_root).read_bytes() == first


def test_writer_refuses_an_unpinned_account(eval_root: Path) -> None:
    with pytest.raises(TrialRunFatal, match="account"):
        write_preregistration(
            eval_root, read_arms(eval_root, PAIR), PreregistrationTerms(2, SEED, None)
        )
    assert not _registered_files(eval_root)


def test_decision_rule_paths_follow_the_decision_rule_imports() -> None:
    all_paths = decision_rule_paths()
    for each_expected in (
        "comparison_support/decision.py",
        "comparison_support/config/constants.py",
        "comparison_support/arm_samples.py",
        "comparison_support/mann_whitney.py",
    ):
        assert each_expected in all_paths
    assert all_paths == sorted(all_paths)


@pytest.mark.parametrize(
    ("relative_path", "old_text", "new_text"),
    [
        ("comparison_support/config/constants.py", b"ALLOWED_PASS_LOSS = 1", b"ALLOWED_PASS_LOSS = 2"),
        ("comparison_support/mann_whitney.py", b"def ", b"def  "),
    ],
)
def test_decision_digest_changes_with_any_file_of_the_decision_rule(
    tmp_path: Path, relative_path: str, old_text: bytes, new_text: bytes
) -> None:
    code_root = tmp_path / "code"
    for each_folder in ("comparison_support", "token_table_support"):
        shutil.copytree(EVAL_ROOT / each_folder, code_root / each_folder, ignore=shutil.ignore_patterns("__pycache__"))
    assert decision_digest(code_root) == decision_digest()
    changed_path = code_root / relative_path
    changed_path.write_bytes(changed_path.read_bytes().replace(old_text, new_text, 1))
    assert decision_digest(code_root) != decision_digest()


def test_a_run_naming_other_arms_than_the_preregistration_is_refused(
    registered_root: Path, caplog: pytest.LogCaptureFixture
) -> None:
    launcher = _launcher()
    with caplog.at_level(logging.ERROR, logger="run_trials.summary"):
        assert _run(registered_root, launcher, ["baseline"]) == 2
    assert launcher.all_requests == []
    assert "are pre-registered with other arms" in caplog.text


def test_writer_refuses_arms_that_already_hold_trials_it_would_count(registered_root: Path) -> None:
    assert _run(registered_root, _launcher()) == 0
    before = _registered_file(registered_root).read_bytes()
    with pytest.raises(TrialRunFatal, match="already holds 4 trials"):
        write_preregistration(registered_root, read_arms(registered_root, PAIR), TERMS)
    assert _registered_file(registered_root).read_bytes() == before


def test_writer_records_the_commit_it_ran_from(eval_root: Path) -> None:
    write_preregistration(eval_root, read_arms(eval_root, PAIR), TERMS, "d" * 40)
    assert _registered(eval_root)["written_from_commit"] == "d" * 40


def test_a_preregistered_run_refuses_a_second_claude_version(registered_root: Path, caplog: pytest.LogCaptureFixture) -> None:
    assert _run(registered_root, _launcher()) == 0
    with caplog.at_level(logging.ERROR, logger="run_trials.summary"):
        assert _run(registered_root, _launcher(), claude_version="2.6.0 (Claude Code)") == 2
    assert "2.5.0 (Claude Code)" in caplog.text and "2.6.0 (Claude Code)" in caplog.text


def test_a_run_matching_the_preregistration_proceeds(registered_root: Path) -> None:
    launcher = _launcher()
    assert _run(registered_root, launcher) == 0
    assert len(launcher.all_requests) == 8


@pytest.mark.parametrize(
    ("field_name", "registered_value"),
    [
        ("grader_digest", "000000000000"),
        ("decision_digest", "000000000000"),
        ("runner_digest", "000000000000"),
        ("tasks_sha256", "0" * 64),
        ("fixture_sha256", "0" * 64),
        ("order_seed", SEED + 1),
        ("trials_per_task", 5),
        ("account_digest", "000000000000"),
        ("harness", "codex"),
    ],
)
def test_a_run_differing_from_the_preregistration_is_refused_and_changes_nothing(
    registered_root: Path,
    caplog: pytest.LogCaptureFixture,
    field_name: str,
    registered_value: object,
) -> None:
    _rewrite(
        registered_root, {**_registered(registered_root), field_name: registered_value}
    )
    launcher = _launcher()
    with caplog.at_level(logging.ERROR, logger="run_trials.summary"):
        assert _run(registered_root, launcher) == 2
    assert launcher.all_requests == []
    assert (registered_root / "trials.jsonl").read_bytes() == b""
    assert field_name in caplog.text


def test_a_changed_arm_is_refused(
    registered_root: Path, caplog: pytest.LogCaptureFixture
) -> None:
    all_fields = _registered(registered_root)
    _rewrite(
        registered_root,
        {
            **all_fields,
            "arm_digests": {
                **all_fields["arm_digests"],
                "no-mcp-servers": "000000000000",
            },
        },
    )
    launcher = _launcher()
    with caplog.at_level(logging.ERROR, logger="run_trials.summary"):
        assert _run(registered_root, launcher) == 2
    assert launcher.all_requests == []
    assert "no-mcp-servers" in caplog.text


def test_an_arm_the_preregistration_does_not_list_is_refused(
    registered_root: Path, caplog: pytest.LogCaptureFixture
) -> None:
    launcher = _launcher()
    with caplog.at_level(logging.ERROR, logger="run_trials.summary"):
        assert _run(registered_root, launcher, ["baseline", "reduced-tool-schema"]) == 2
    assert launcher.all_requests == []
    assert "reduced-tool-schema" in caplog.text


@pytest.mark.parametrize(
    "run_overrides",
    [{"trial_count": 3}, {"order_seed": SEED + 1}, {"account_digest": None}],
)
def test_run_terms_differing_from_the_preregistration_are_refused(
    registered_root: Path, run_overrides: dict[str, Any]
) -> None:
    launcher = _launcher()
    assert _run(registered_root, launcher, **run_overrides) == 2
    assert launcher.all_requests == []


def test_a_dry_run_reports_a_mismatch_with_exit_2(registered_root: Path) -> None:
    _rewrite(registered_root, {**_registered(registered_root), "order_seed": SEED + 1})
    assert (
        dry_run_arms(
            registered_root,
            PAIR,
            2,
            None,
            False,
            lambda: "/opt/bin/claude",
            SEED,
            PINNED_DIGEST,
        )
        == 2
    )


def test_a_dry_run_names_a_matching_and_a_missing_preregistration(
    eval_root: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger="run_trials.summary"):
        assert (
            dry_run_arms(
                eval_root,
                PAIR,
                2,
                None,
                False,
                lambda: "/opt/bin/claude",
                SEED,
                PINNED_DIGEST,
                is_superseding=True,
            )
            == 0
        )
    assert "pre-registration: preregistration/claude-code/" in caplog.text
    assert "is missing; a live --supersede-stale run refuses" in caplog.text
    caplog.clear()
    write_preregistration(eval_root, read_arms(eval_root, PAIR), TERMS)
    with caplog.at_level(logging.INFO, logger="run_trials.summary"):
        assert (
            dry_run_arms(
                eval_root,
                PAIR,
                2,
                None,
                False,
                lambda: "/opt/bin/claude",
                SEED,
                PINNED_DIGEST,
            )
            == 0
        )
    assert f"pre-registration: {_registered_file(eval_root).relative_to(eval_root).as_posix()} matches" in caplog.text


def test_command_line_writes_the_preregistration_from_a_clean_checkout(
    eval_root: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(run_trials.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_trials.py",
            "--arm",
            "baseline",
            "--arm",
            "no-mcp-servers",
            "--interleave",
            "--trials",
            "2",
            "--account-digest",
            PINNED_DIGEST,
            "--write-preregistration",
        ],
    )
    monkeypatch.setattr(run_trials.summary_logger, "handlers", [])
    monkeypatch.setattr(run_trials.summary_logger, "propagate", True)
    assert (
        run_trials.main(
            eval_root=eval_root,
            checkout=lambda root: "b" * 40,
            config_probe=lambda account_digest, is_direct: CONFIG_DIGEST,
        )
        == 0
    )
    assert _registered(eval_root)["arm_digests"].keys() == {
        "baseline",
        "no-mcp-servers",
    }
    assert _registered(eval_root)["user_config_digest"] == CONFIG_DIGEST


def test_command_line_writer_refuses_a_dirty_checkout(
    eval_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(root: Path) -> str:
        raise TrialRunFatal("the checkout differs from HEAD in arms.json")

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_trials.py",
            "--arm",
            "baseline",
            "--trials",
            "2",
            "--account-digest",
            PINNED_DIGEST,
            "--write-preregistration",
        ],
    )
    monkeypatch.setattr(run_trials.summary_logger, "handlers", [])
    monkeypatch.setattr(run_trials.summary_logger, "propagate", True)
    assert run_trials.main(eval_root=eval_root, checkout=refuse) == 2
    assert not _registered_files(eval_root)


@pytest.mark.parametrize(
    "all_words",
    [
        ["--write-preregistration"],
        ["--write-preregistration", "--account-digest", PINNED_DIGEST, "--dry-run"],
        [
            "--write-preregistration",
            "--account-digest",
            PINNED_DIGEST,
            "--task-id",
            "task-1",
        ],
        [
            "--write-preregistration",
            "--account-digest",
            PINNED_DIGEST,
            "--supersede-stale",
        ],
    ],
)
def test_command_line_refuses_an_unusable_writer(
    monkeypatch: pytest.MonkeyPatch, all_words: list[str]
) -> None:
    monkeypatch.setattr(
        sys, "argv", ["run_trials.py", "--arm", "baseline", "--trials", "2", *all_words]
    )
    with pytest.raises(SystemExit) as stopped:
        run_trials.main()
    assert stopped.value.code == 2


def _recollect(root: Path, launcher: ScriptedLauncher, claude_version: str) -> int:
    run_directory = root.parent / f"{root.name}-recollect"
    run_directory.mkdir(exist_ok=True)
    return run_trials.run_arms(
        eval_root=root,
        all_arm_names=["baseline"],
        trial_count=2,
        task_id="task-1",
        is_direct=False,
        launcher_factory=lambda is_direct: launcher,
        grader=answer_grader,
        version_probe=lambda: claude_version,
        run_directory=run_directory,
        order_seed=SEED,
        lock_directory=run_directory,
        recollect_trial_id="t1",
        account_digest=PINNED_DIGEST,
    )


def _pinned_run(root: Path, launcher: ScriptedLauncher, all_config_answers: list[str]) -> int:
    run_directory = root.parent / f"{root.name}-pinned-run"
    run_directory.mkdir(exist_ok=True)
    all_answers = iter(all_config_answers)
    return run_trials.run_arms(
        eval_root=root,
        all_arm_names=PAIR,
        trial_count=2,
        task_id=None,
        is_direct=False,
        launcher_factory=lambda is_direct: launcher,
        grader=answer_grader,
        version_probe=lambda: "2.5.0 (Claude Code)",
        run_directory=run_directory,
        order_seed=SEED,
        lock_directory=run_directory,
        account_digest=PINNED_DIGEST,
        config_probe=lambda account_digest, is_direct: next(all_answers, all_config_answers[-1]),
    )


def _pinned_root(eval_root: Path) -> Path:
    write_preregistration(
        eval_root,
        read_arms(eval_root, PAIR),
        PreregistrationTerms(2, SEED, PINNED_DIGEST, run_user_config_digest=CONFIG_DIGEST),
        None,
        "2.5.0 (Claude Code)",
    )
    return eval_root


def test_a_pinned_run_records_the_user_configuration_digest(eval_root: Path) -> None:
    assert _pinned_run(_pinned_root(eval_root), _launcher(), [CONFIG_DIGEST]) == 0
    all_lines = [
        json.loads(each_line)
        for each_line in (eval_root / "run_logs/claude-code/baseline.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert {each_line["user_config_digest"] for each_line in all_lines} == {CONFIG_DIGEST}
    assert {each_line["claude_version"] for each_line in all_lines} == {"2.5.0 (Claude Code)"}


def test_a_run_whose_user_configuration_differs_from_the_preregistration_is_refused(
    eval_root: Path, caplog: pytest.LogCaptureFixture
) -> None:
    launcher = _launcher()
    with caplog.at_level(logging.ERROR, logger="run_trials.summary"):
        assert _pinned_run(_pinned_root(eval_root), launcher, [OTHER_CONFIG_DIGEST]) == 2
    assert launcher.all_requests == []
    assert "user_config_digest" in caplog.text


def test_a_run_whose_claude_version_differs_from_the_preregistration_is_refused(eval_root: Path) -> None:
    _pinned_root(eval_root)
    launcher = _launcher()
    assert _run(eval_root, launcher, claude_version="2.6.0 (Claude Code)") == 2
    assert launcher.all_requests == []


def test_a_user_configuration_change_during_the_run_stops_it_with_exit_two(eval_root: Path) -> None:
    launcher = _launcher()
    assert _pinned_run(_pinned_root(eval_root), launcher, [CONFIG_DIGEST, CONFIG_DIGEST, CONFIG_DIGEST, OTHER_CONFIG_DIGEST]) == 2
    assert 0 < len(launcher.all_requests) < 8


def test_a_resume_after_a_user_configuration_change_is_refused_and_writes_nothing(eval_root: Path) -> None:
    pinned_root = _pinned_root(eval_root)
    first_launcher = _launcher()
    assert _pinned_run(pinned_root, first_launcher, [CONFIG_DIGEST, CONFIG_DIGEST, CONFIG_DIGEST, OTHER_CONFIG_DIGEST]) == 2
    manifest_before = (pinned_root / "trials.jsonl").read_bytes()
    all_logs_before = {
        each_path.name: each_path.read_bytes() for each_path in (pinned_root / "run_logs" / "claude-code").glob("*.jsonl")
    }
    resume_launcher = _launcher()
    assert _pinned_run(pinned_root, resume_launcher, [OTHER_CONFIG_DIGEST]) == 2
    assert resume_launcher.all_requests == []
    assert (pinned_root / "trials.jsonl").read_bytes() == manifest_before
    assert {
        each_path.name: each_path.read_bytes() for each_path in (pinned_root / "run_logs" / "claude-code").glob("*.jsonl")
    } == all_logs_before


def _config_run(
    root: Path,
    launcher: ScriptedLauncher,
    all_arm_names: list[str],
    trial_count: int,
    config_digest: str,
    is_superseding: bool = False,
) -> int:
    run_directory = root.parent / f"{root.name}-config-run"
    run_directory.mkdir(exist_ok=True)
    return run_trials.run_arms(
        eval_root=root,
        all_arm_names=all_arm_names,
        trial_count=trial_count,
        task_id=None,
        is_direct=False,
        launcher_factory=lambda is_direct: launcher,
        grader=answer_grader,
        version_probe=lambda: "2.5.0 (Claude Code)",
        run_directory=run_directory,
        order_seed=SEED,
        lock_directory=run_directory,
        account_digest=PINNED_DIGEST,
        is_superseding=is_superseding,
        config_probe=lambda account_digest, is_direct: config_digest,
    )


def _baseline_config_digests(root: Path) -> list[object]:
    log_path = root / "run_logs/claude-code/baseline.jsonl"
    return [json.loads(each).get("user_config_digest") for each in log_path.read_bytes().decode("utf-8").splitlines()]


def test_a_baseline_trial_of_another_user_configuration_is_refused_by_the_pinned_pair(
    eval_root: Path, caplog: pytest.LogCaptureFixture
) -> None:
    assert _config_run(eval_root, _launcher(), ["baseline"], 1, OTHER_CONFIG_DIGEST) == 0
    _pinned_root(eval_root)
    assert _registered(eval_root)["prior_trial_counts"] == {}
    launcher = _launcher()
    with caplog.at_level(logging.ERROR, logger="run_trials.summary"):
        assert _config_run(eval_root, launcher, PAIR, 2, CONFIG_DIGEST) == 2
    assert launcher.all_requests == []
    assert f"user_config_digest {OTHER_CONFIG_DIGEST}, current {CONFIG_DIGEST}" in caplog.text
    assert set(_baseline_config_digests(eval_root)) == {OTHER_CONFIG_DIGEST}


def test_a_baseline_trial_without_a_user_configuration_digest_is_refused_by_the_pinned_pair(
    eval_root: Path, caplog: pytest.LogCaptureFixture
) -> None:
    assert _run(eval_root, _launcher(), ["baseline"], 1) == 0
    assert _baseline_config_digests(eval_root) == [None, None]
    _pinned_root(eval_root)
    launcher = _launcher()
    with caplog.at_level(logging.ERROR, logger="run_trials.summary"):
        assert _config_run(eval_root, launcher, PAIR, 2, CONFIG_DIGEST) == 2
    assert launcher.all_requests == []
    assert "no user_config_digest" in caplog.text


def test_supersede_collects_again_the_baseline_trials_of_another_user_configuration(eval_root: Path) -> None:
    assert _config_run(eval_root, _launcher(), ["baseline"], 1, OTHER_CONFIG_DIGEST) == 0
    _pinned_root(eval_root)
    launcher = _launcher()
    assert _config_run(eval_root, launcher, PAIR, 2, CONFIG_DIGEST, is_superseding=True) == 0
    assert len(launcher.all_requests) == 8
    assert _baseline_config_digests(eval_root) == [CONFIG_DIGEST] * 4


def test_a_run_whose_account_configuration_cannot_be_read_is_refused(eval_root: Path) -> None:
    launcher = _launcher()
    run_directory = eval_root.parent / "unread-run"
    run_directory.mkdir()
    exit_code = run_trials.run_arms(
        eval_root=_pinned_root(eval_root),
        all_arm_names=PAIR,
        trial_count=2,
        task_id=None,
        is_direct=False,
        launcher_factory=lambda is_direct: launcher,
        grader=answer_grader,
        version_probe=lambda: "2.5.0 (Claude Code)",
        run_directory=run_directory,
        order_seed=SEED,
        lock_directory=run_directory,
        account_digest=PINNED_DIGEST,
        config_probe=lambda account_digest, is_direct: None,
    )
    assert exit_code == 2
    assert launcher.all_requests == []


def test_a_run_whose_adapter_file_is_missing_is_refused_with_its_path(
    eval_root: Path, caplog: pytest.LogCaptureFixture
) -> None:
    def missing_adapter_probe(account_digest: str | None, is_direct: bool) -> str:
        raise TrialRunFatal("the unattended adapter files ['_shared/unattended-adapter/unattended.json'] are missing")

    launcher = _launcher()
    run_directory = eval_root.parent / "missing-adapter-run"
    run_directory.mkdir()
    with caplog.at_level(logging.ERROR, logger="run_trials.summary"):
        exit_code = run_trials.run_arms(
            eval_root=_pinned_root(eval_root),
            all_arm_names=PAIR,
            trial_count=2,
            task_id=None,
            is_direct=False,
            launcher_factory=lambda is_direct: launcher,
            grader=answer_grader,
            version_probe=lambda: "2.5.0 (Claude Code)",
            run_directory=run_directory,
            order_seed=SEED,
            lock_directory=run_directory,
            account_digest=PINNED_DIGEST,
            config_probe=missing_adapter_probe,
        )
    assert exit_code == 2
    assert launcher.all_requests == []
    assert "_shared/unattended-adapter/unattended.json" in caplog.text


def test_a_recollect_of_one_preregistered_arm_proceeds(registered_root: Path) -> None:
    assert _run(registered_root, _launcher()) == 0
    launcher = _launcher()
    assert _recollect(registered_root, launcher, "2.5.0 (Claude Code)") == 0
    assert [each.stream_path.name for each in launcher.all_requests] == ["baseline+task-1+t1.stream.jsonl"]


def test_a_recollect_of_an_arm_two_comparisons_list_matches_both_files(registered_root: Path) -> None:
    assert _run(registered_root, _launcher()) == 0
    write_preregistration(
        registered_root, read_arms(registered_root, ["baseline", "reduced-tool-schema"]), TERMS, None, "2.5.0 (Claude Code)"
    )
    launcher = _launcher()
    assert _recollect(registered_root, launcher, "2.5.0 (Claude Code)") == 0
    assert [each.stream_path.name for each in launcher.all_requests] == ["baseline+task-1+t1.stream.jsonl"]


def test_a_recollect_of_an_arm_with_its_own_file_also_matches_every_other_file_that_lists_it(
    registered_root: Path,
) -> None:
    assert _run(registered_root, _launcher()) == 0
    pair_file = _registered_file(registered_root)
    write_preregistration(registered_root, read_arms(registered_root, ["baseline"]), TERMS, None, "2.5.0 (Claude Code)")
    all_pair_fields = json.loads(pair_file.read_bytes())
    pair_file.write_bytes(preregistration_bytes({**all_pair_fields, "order_seed": SEED + 1}))
    launcher = _launcher()
    assert _recollect(registered_root, launcher, "2.5.0 (Claude Code)") == 2
    assert launcher.all_requests == []


def test_a_comparison_that_shares_an_arm_must_share_its_terms(registered_root: Path) -> None:
    assert _run(registered_root, _launcher()) == 0
    other_arms = read_arms(registered_root, ["baseline", "reduced-tool-schema"])
    with pytest.raises(TrialRunFatal, match="trials_per_task 2 there, 3 here"):
        write_preregistration(registered_root, other_arms, PreregistrationTerms(3, SEED, PINNED_DIGEST), None, "2.5.0 (Claude Code)")
    assert len(_registered_files(registered_root)) == 1


def test_a_comparison_that_shares_an_arm_must_share_its_decision_digest(
    registered_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert _run(registered_root, _launcher()) == 0
    monkeypatch.setattr(preregistration, "decision_digest", lambda: "d" * 12)
    other_arms = read_arms(registered_root, ["baseline", "reduced-tool-schema"])
    with pytest.raises(TrialRunFatal, match="decision_digest"):
        write_preregistration(registered_root, other_arms, TERMS, None, "2.5.0 (Claude Code)")
    assert len(_registered_files(registered_root)) == 1


def test_a_file_with_prior_trials_can_be_written_again_before_its_first_run(registered_root: Path) -> None:
    assert _run(registered_root, _launcher()) == 0
    other_arms = read_arms(registered_root, ["baseline", "reduced-tool-schema"])
    first_file = write_preregistration(registered_root, other_arms, TERMS, None, "2.5.0 (Claude Code)")
    assert write_preregistration(registered_root, other_arms, TERMS, "e" * 40, "2.5.0 (Claude Code)") == first_file
    assert json.loads(first_file.read_bytes())["written_from_commit"] == "e" * 40


def test_a_recollect_on_a_second_claude_version_is_refused_before_it_removes_anything(registered_root: Path) -> None:
    assert _run(registered_root, _launcher()) == 0
    before = (registered_root / "trials.jsonl").read_bytes(), (registered_root / "run_logs/claude-code/baseline.jsonl").read_bytes()
    launcher = _launcher()
    assert _recollect(registered_root, launcher, "2.6.0 (Claude Code)") == 2
    assert launcher.all_requests == []
    after = (registered_root / "trials.jsonl").read_bytes(), (registered_root / "run_logs/claude-code/baseline.jsonl").read_bytes()
    assert after == before


def test_writer_writes_another_comparison_beside_a_preregistration_that_governs_trials(registered_root: Path) -> None:
    assert _run(registered_root, _launcher()) == 0
    governing_file = _registered_file(registered_root)
    before = governing_file.read_bytes()
    other_arms = read_arms(registered_root, ["reduced-tool-schema", "reduced-tools-no-mcp"])
    other_file = write_preregistration(registered_root, other_arms, TERMS)
    assert other_file != governing_file
    assert _registered_files(registered_root) == sorted([governing_file, other_file])
    assert governing_file.read_bytes() == before


def test_command_line_writer_waits_for_no_runner_and_refuses_while_an_arm_lock_is_held(
    eval_root: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    lock_directory = tmp_path / "locks"
    lock_directory.mkdir()
    monkeypatch.setattr(run_trials.tempfile, "gettempdir", lambda: str(lock_directory))
    monkeypatch.setattr(
        sys,
        "argv",
        ["run_trials.py", "--arm", "baseline", "--trials", "2", "--account-digest", PINNED_DIGEST, "--write-preregistration"],
    )
    monkeypatch.setattr(run_trials.summary_logger, "handlers", [])
    (baseline_arm,) = read_arms(eval_root, ["baseline"])
    with held_run_lock(lock_directory, baseline_arm):
        assert run_trials.main(eval_root=eval_root, checkout=lambda root: "e" * 40) == 2
    assert not _registered_files(eval_root)


def test_the_runner_digest_covers_launch_measurement_schedule_and_commit_code() -> None:
    all_paths = {each.relative_to(EVAL_ROOT).as_posix() for each in import_closure(EVAL_ROOT, [EVAL_ROOT / "run_trials.py"])}
    assert {
        "run_trials.py",
        "extract_usage.py",
        "trial_support/launcher.py",
        "trial_support/treatments.py",
        "trial_support/order.py",
        "trial_support/reconcile.py",
        "trial_support/trial.py",
    } <= all_paths


def test_a_preregistered_run_without_a_claude_version_is_refused(registered_root: Path) -> None:
    launcher = _launcher()
    run_directory = registered_root.parent / "unknown-version-run"
    run_directory.mkdir()
    exit_code = run_trials.run_arms(
        eval_root=registered_root,
        all_arm_names=PAIR,
        trial_count=2,
        task_id=None,
        is_direct=False,
        launcher_factory=lambda is_direct: launcher,
        grader=answer_grader,
        version_probe=lambda: None,
        run_directory=run_directory,
        order_seed=SEED,
        lock_directory=run_directory,
        account_digest=PINNED_DIGEST,
    )
    assert exit_code == 2
    assert launcher.all_requests == []


def test_supersede_collects_again_the_trials_of_another_claude_version(registered_root: Path) -> None:
    assert _run(registered_root, _launcher()) == 0
    launcher = _launcher()
    run_directory = registered_root.parent / "new-version-run"
    run_directory.mkdir()
    exit_code = run_trials.run_arms(
        eval_root=registered_root,
        all_arm_names=PAIR,
        trial_count=2,
        task_id=None,
        is_direct=False,
        launcher_factory=lambda is_direct: launcher,
        grader=answer_grader,
        version_probe=lambda: "2.6.0 (Claude Code)",
        run_directory=run_directory,
        order_seed=SEED,
        lock_directory=run_directory,
        account_digest=PINNED_DIGEST,
        is_superseding=True,
    )
    assert exit_code == 0
    assert len(launcher.all_requests) == 8
    all_versions = {
        json.loads(each)["claude_version"]
        for each in (registered_root / "run_logs/claude-code/baseline.jsonl").read_bytes().decode("utf-8").splitlines()
    }
    assert all_versions == {"2.6.0 (Claude Code)"}


def test_command_line_writer_locks_the_arms_it_names(
    registered_root: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    lock_directory = tmp_path / "governed-locks"
    lock_directory.mkdir()
    monkeypatch.setattr(run_trials.tempfile, "gettempdir", lambda: str(lock_directory))
    monkeypatch.setattr(
        sys,
        "argv",
        ["run_trials.py", "--arm", "reduced-tool-schema", "--trials", "2", "--account-digest", PINNED_DIGEST, "--write-preregistration"],
    )
    monkeypatch.setattr(run_trials.summary_logger, "handlers", [])
    all_before = _registered_files(registered_root)
    (named_arm,) = read_arms(registered_root, ["reduced-tool-schema"])
    with held_run_lock(lock_directory, named_arm):
        assert run_trials.main(eval_root=registered_root, checkout=lambda root: "f" * 40) == 2
    assert _registered_files(registered_root) == all_before


def test_runner_digest_covers_the_session_and_launch_modules_beside_the_eval_root(tmp_path: Path) -> None:
    hillclimb_copy = tmp_path / "hillclimb"
    for each_relative in (
        "token-reduction/trial_support",
        "token-reduction/token_table_support",
        "token-reduction/grade_support",
        "features-start-with-an-eval/session_eval_support",
        "rules-index/rules_eval_support",
    ):
        shutil.copytree(
            EVAL_ROOT.parent / each_relative, hillclimb_copy / each_relative, ignore=shutil.ignore_patterns("__pycache__")
        )
    code_root = hillclimb_copy / "token-reduction"
    for each_name in ("run_trials.py", "extract_usage.py"):
        shutil.copyfile(EVAL_ROOT / each_name, code_root / each_name)
    assert runner_digest(code_root) == runner_digest()
    session_path = hillclimb_copy / "features-start-with-an-eval/session_eval_support/session.py"
    session_path.write_bytes(session_path.read_bytes() + b"VALUE = 1" + bytes([10]))
    assert runner_digest(code_root) != runner_digest()


def test_a_preregistered_run_refuses_a_stale_record_without_supersede(
    registered_root: Path, caplog: pytest.LogCaptureFixture
) -> None:
    assert _run(registered_root, _launcher()) == 0
    log_path = registered_root / "run_logs/claude-code/baseline.jsonl"
    all_lines = [json.loads(each) for each in log_path.read_bytes().decode("utf-8").splitlines()]
    all_lines[0]["grader_digest"] = "000000000000"
    log_path.write_bytes("".join(json.dumps(each) + chr(10) for each in all_lines).encode("utf-8"))
    launcher = _launcher()
    with caplog.at_level(logging.ERROR, logger="run_trials.summary"):
        assert _run(registered_root, launcher) == 2
    assert launcher.all_requests == []
    assert "--supersede-stale collects them again" in caplog.text


def test_a_dry_run_refuses_a_stale_record_the_live_run_refuses(registered_root: Path) -> None:
    assert _run(registered_root, _launcher()) == 0
    log_path = registered_root / "run_logs/claude-code/baseline.jsonl"
    all_lines = [json.loads(each) for each in log_path.read_bytes().decode("utf-8").splitlines()]
    all_lines[0].pop("grader_digest")
    log_path.write_bytes("".join(json.dumps(each) + chr(10) for each in all_lines).encode("utf-8"))
    assert dry_run_arms(registered_root, PAIR, 2, None, False, lambda: "/opt/bin/claude", SEED, PINNED_DIGEST) == 2
    assert (
        dry_run_arms(
            registered_root, PAIR, 2, None, False, lambda: "/opt/bin/claude", SEED, PINNED_DIGEST, is_superseding=True
        )
        == 0
    )


def test_a_claude_version_change_during_the_run_stops_it_and_keeps_what_was_written(
    registered_root: Path, caplog: pytest.LogCaptureFixture
) -> None:
    all_answers = iter(["2.5.0 (Claude Code)"] * 4 + ["2.6.0 (Claude Code)"])
    launcher = _launcher()
    run_directory = registered_root.parent / "changing-version-run"
    run_directory.mkdir()
    with caplog.at_level(logging.INFO, logger="run_trials.summary"):
        exit_code = run_trials.run_arms(
            eval_root=registered_root,
            all_arm_names=PAIR,
            trial_count=2,
            task_id=None,
            is_direct=False,
            launcher_factory=lambda is_direct: launcher,
            grader=answer_grader,
            version_probe=lambda: next(all_answers),
            run_directory=run_directory,
            order_seed=SEED,
            lock_directory=run_directory,
            account_digest=PINNED_DIGEST,
        )
    assert exit_code == 2
    assert len(launcher.all_requests) == 2
    assert len((registered_root / "trials.jsonl").read_bytes().decode("utf-8").splitlines()) == 2
    assert "trials: 2 written, 0 skipped, 0 failed" in caplog.messages
    assert any(each.startswith("stopped at ") and "launch-inputs-changed" in each for each in caplog.messages)


def test_a_relaunch_after_a_broker_wait_checks_the_claude_version_again(registered_root: Path) -> None:
    all_versions = ["2.5.0 (Claude Code)"]
    unread_report: dict[str, object] = {
        "events": [{"type": "pick"}],
        "final_decision": {
            "action": "wait",
            "wait_cause": "meter_unread",
            "meter_unread_details": [
                {"account": PINNED_ACCOUNT, "unread_reason": "HTTP Error 429", "http_status": 429, "retry_at": None, "signed_out": False}
            ],
            "retry_at": None,
        },
    }
    served_report: dict[str, object] = {"events": [{"type": "attempt", "account": PINNED_ACCOUNT, "status": "served", "exit_code": 0}]}
    launcher = SequencedLauncher(
        [
            ScriptedLaunch(3, "", unread_report),
            ScriptedLaunch(0, agreeing_stream(two_request_events()), served_report),
        ]
    )

    def served_broker(all_argv: list[str]) -> BrokerExit:
        Path(all_argv[all_argv.index("--report") + 1]).write_text(json.dumps(served_report), encoding="utf-8")
        return BrokerExit(0, "")

    def update_during_the_wait(seconds: float) -> None:
        all_versions.append("2.6.0 (Claude Code)")

    run_directory = registered_root.parent / "wait-run"
    run_directory.mkdir()
    exit_code = run_trials.run_arms(
        eval_root=registered_root,
        all_arm_names=PAIR,
        trial_count=2,
        task_id=None,
        is_direct=False,
        launcher_factory=lambda is_direct: launcher,
        grader=answer_grader,
        version_probe=lambda: all_versions[-1],
        run_directory=run_directory,
        order_seed=SEED,
        lock_directory=run_directory,
        account_digest=PINNED_DIGEST,
        meter_preflight=MeterPreflight(
            served_broker, update_during_the_wait, lambda: datetime(2026, 12, 6, tzinfo=timezone.utc)
        ),
    )
    assert exit_code == 2
    assert len(launcher.all_requests) == 1
    assert (registered_root / "trials.jsonl").read_bytes() == b""


def test_runner_code_changed_on_disk_during_the_run_stops_it(registered_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    all_digests = iter(["a" * 12, "a" * 12, "b" * 12])
    monkeypatch.setattr(run_trials, "runner_digest", lambda: next(all_digests, "b" * 12))
    launcher = _launcher()
    assert _run(registered_root, launcher) == 2
    assert len(launcher.all_requests) <= 1


def test_a_recollect_takes_the_runner_digest_before_its_meter_wait(registered_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert _run(registered_root, _launcher()) == 0
    all_digests = iter(["a" * 12])
    monkeypatch.setattr(run_trials, "runner_digest", lambda: next(all_digests, "b" * 12))
    launcher = _launcher()
    assert _recollect(registered_root, launcher, "2.5.0 (Claude Code)") == 2
    assert launcher.all_requests == []


def test_each_trial_records_the_run_start_grader_digest(registered_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run_start_digest = grader_digest()

    def later_digest(code_root: Path = EVAL_ROOT) -> str:
        return "f" * 12

    monkeypatch.setattr(provenance, "grader_digest", later_digest)
    assert _run(registered_root, _launcher()) == 0
    all_lines = [
        json.loads(each)
        for each in (registered_root / "run_logs/claude-code/baseline.jsonl").read_bytes().decode("utf-8").splitlines()
    ]
    assert {each["grader_digest"] for each in all_lines} == {run_start_digest}


def test_grader_code_changed_during_a_session_stops_the_run_and_writes_nothing(
    registered_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(trial, "grader_digest", lambda: "e" * 12)
    launcher = _launcher()
    assert _run(registered_root, launcher) == 9
    assert len(launcher.all_requests) == 1
    assert (registered_root / "trials.jsonl").read_bytes() == b""


def test_a_grader_file_that_does_not_parse_is_refused_with_exit_2(
    registered_root: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken_digest() -> str:
        raise SyntaxError("invalid syntax", ("grade.py", 1, 1, "def broken(:"))

    monkeypatch.setattr(run_trials, "grader_digest", broken_digest)
    launcher = _launcher()
    with caplog.at_level(logging.ERROR, logger="run_trials.summary"):
        assert _run(registered_root, launcher) == 2
    assert launcher.all_requests == []
    assert "grade.py does not parse" in caplog.text


def test_an_unparsable_runner_file_is_named_in_the_syntax_error(tmp_path: Path) -> None:
    code_root = tmp_path / "code"
    code_root.mkdir()
    (code_root / "run_trials.py").write_bytes(b"import broken_module" + bytes([10]))
    (code_root / "broken_module.py").write_bytes(b"def broken(:" + bytes([10]))
    with pytest.raises(SyntaxError) as raised:
        import_closure(code_root, [code_root / "run_trials.py"])
    assert raised.value.filename == str(code_root / "broken_module.py")


def test_writer_refuses_a_comparison_written_after_its_treatment_trials_and_counts_only_the_current_claude_version(
    registered_root: Path,
) -> None:
    assert _run(registered_root, _launcher()) == 0
    _registered_file(registered_root).unlink()
    with pytest.raises(TrialRunFatal, match="arm no-mcp-servers already holds 4 trials"):
        write_preregistration(registered_root, read_arms(registered_root, PAIR), TERMS, None, "2.5.0 (Claude Code)")
    assert _registered_files(registered_root) == []
    write_preregistration(registered_root, read_arms(registered_root, PAIR), TERMS, None, "2.6.0 (Claude Code)")
    assert _registered(registered_root)["prior_trial_counts"] == {}


def test_a_comparison_may_name_a_treatment_arm_another_file_of_its_step_lists(registered_root: Path) -> None:
    assert _run(registered_root, _launcher()) == 0
    later_file = write_preregistration(
        registered_root,
        read_arms(registered_root, ["baseline", "no-mcp-servers", "reduced-tool-schema"]),
        TERMS,
        None,
        "2.5.0 (Claude Code)",
    )
    assert json.loads(later_file.read_bytes())["prior_trial_counts"] == {"baseline": 4, "no-mcp-servers": 4}


def test_a_new_comparison_may_name_an_arm_an_earlier_comparison_collected(registered_root: Path) -> None:
    assert _run(registered_root, _launcher()) == 0
    earlier_file = _registered_file(registered_root)
    later_file = write_preregistration(
        registered_root, read_arms(registered_root, ["baseline", "reduced-tool-schema"]), TERMS, None, "2.5.0 (Claude Code)"
    )
    assert later_file != earlier_file
    registered = json.loads(later_file.read_bytes())
    assert registered["prior_trial_counts"] == {"baseline": 4}
    assert registered["run_arms"] == ["baseline", "reduced-tool-schema"]


def test_a_run_checks_its_preregistration_against_the_runner_digest_its_trials_record(
    registered_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run_trials, "runner_digest", lambda: "b" * 64)
    launcher = _launcher()
    assert _run(registered_root, launcher) == 2
    assert launcher.all_requests == []
    assert (registered_root / "trials.jsonl").read_bytes() == b""


def test_a_runner_file_that_stops_parsing_mid_run_stops_it_with_the_summary(
    registered_root: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    run_start_digest = runner_digest()
    all_calls: list[int] = []

    def digest_until_a_broken_save() -> str:
        all_calls.append(len(all_calls))
        if len(all_calls) >= 4:
            raise SyntaxError("invalid syntax", ("trial_support/order.py", 1, 1, "def broken(:"))
        return run_start_digest

    monkeypatch.setattr(run_trials, "runner_digest", digest_until_a_broken_save)
    launcher = _launcher()
    with caplog.at_level(logging.INFO, logger="run_trials.summary"):
        assert _run(registered_root, launcher) == 2
    assert len(launcher.all_requests) == 1
    assert any(each.startswith("trials: 1 written") for each in caplog.messages)
    assert any(each.startswith("stopped at ") and "order.py does not parse" in each for each in caplog.messages)
