"""Drive Codex, ChatGPT and Antigravity suite runs end to end with scripted launches and no CLI."""

from __future__ import annotations

import json
import time
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

from harness_launchers.tests.fake_runs import (
    antigravity_suite,
    chatgpt_suite,
    codex_suite,
)
from harness_suites.suite import HarnessSuite
from token_table_support.records import load_records, load_trials
from trial_support import suite_run
from trial_support.broker_refusal import BrokerRefusal
from trial_support.suite_run import (
    dry_run_suite,
    executable_words,
    live_suite_seams,
    prompt_metadata,
    run_suite,
    suite_model_family,
    write_suite_preregistration_file,
)
from trial_support.tests.suite_runs import (
    CLI_VERSION_TEXT,
    CODEX_ROLLOUT,
    OTHER_ACCOUNT_DIGEST,
    SYNTHETIC_ACCOUNT_DIGEST,
    USER_CONFIG_DIGEST,
    FakeLaunch,
    FakeLauncher,
    SeamRecorder,
    answer_grader,
    antigravity_stream_for,
    build_suite_eval_root,
    fake_seams,
    manifest_rows,
    provenance_lines,
    suite_request,
)


@pytest.fixture
def eval_root(tmp_path: Path) -> Path:
    return build_suite_eval_root(tmp_path / "eval")


def _codex_rollout(
    tmp_path: Path, model: str = "gpt-6.2-sol", effort: str = "medium"
) -> Path:
    rollout_path = tmp_path / f"rollout-{model}-{effort}.jsonl"
    rollout_text = CODEX_ROLLOUT.read_text(encoding="utf-8").replace(
        '"effort": "high"', f'"effort": "{effort}"'
    )
    rollout_path.write_text(
        rollout_text.replace('"gpt-6.2-sol"', f'"{model}"'), encoding="utf-8"
    )
    return rollout_path


def _registered(
    eval_root: Path, harness: str, recorder: SeamRecorder | None = None
) -> None:
    seams = fake_seams(FakeLauncher([FakeLaunch()]), recorder or SeamRecorder())
    assert (
        write_suite_preregistration_file(suite_request(eval_root, harness, ()), seams)
        == 0
    )


def _run(
    eval_root: Path,
    harness: str,
    launcher: FakeLauncher,
    recorder: SeamRecorder | None = None,
    **request_fields: object,
) -> int:
    return run_suite(
        replace(suite_request(eval_root, harness), **request_fields),
        fake_seams(launcher, recorder or SeamRecorder()),
    )


def _first_of_five(all_entries: list) -> object:
    assert len(all_entries) == 5
    return all_entries[0]


def _nothing_written(eval_root: Path) -> bool:
    return manifest_rows(eval_root) == [] and not (eval_root / "usage_records").exists()


@pytest.mark.parametrize(
    ("harness", "record_harness"),
    [("codex-cli", "codex-cli"), ("chatgpt-codex-exec", "chatgpt")],
)
def should_commit_a_codex_trial_under_its_record_harness_and_ladder_arm(
    eval_root: Path, tmp_path: Path, harness: str, record_harness: str
) -> None:
    _registered(eval_root, harness)
    launcher = FakeLauncher(
        [FakeLaunch(telemetry_path=_codex_rollout(tmp_path), codex_home=tmp_path)]
    )
    assert _run(eval_root, harness, launcher) == 0
    row = _first_of_five(manifest_rows(eval_root))
    assert (
        row["harness"],
        row["arm"],
        row["model"],
        row["reasoning_effort"],
        row["outcome"],
    ) == (
        record_harness,
        "baseline-s1",
        "gpt-6.2-sol",
        "medium",
        "pass",
    )
    trial = _first_of_five(load_trials(eval_root))
    assert (
        sum(each.uncached_input_tokens for each in load_records(eval_root, trial)) > 0
    )
    line = _first_of_five(provenance_lines(eval_root, record_harness, "baseline-s1"))
    assert line["suite_harness"] == harness
    assert (line["ladder_step"], line["cli_version"], line["user_config_digest"]) == (
        1,
        CLI_VERSION_TEXT,
        USER_CONFIG_DIGEST,
    )
    assert line["account_digest"] == SYNTHETIC_ACCOUNT_DIGEST
    assert len(str(line["suite_digest"])) == 12
    assert launcher.all_requests[0].pinned_account_digest == SYNTHETIC_ACCOUNT_DIGEST


def should_keep_chatgpt_trials_apart_from_codex_trials(
    eval_root: Path, tmp_path: Path
) -> None:
    for each_harness in ("codex-cli", "chatgpt-codex-exec"):
        _registered(eval_root, each_harness)
        launcher = FakeLauncher(
            [FakeLaunch(telemetry_path=_codex_rollout(tmp_path), codex_home=tmp_path)]
        )
        assert _run(eval_root, each_harness, launcher) == 0
    assert {(each["harness"], each["arm"]) for each in manifest_rows(eval_root)} == {
        ("chatgpt", "baseline-s1"),
        ("codex-cli", "baseline-s1"),
    }
    assert (eval_root / "usage_records" / "chatgpt" / "baseline-s1").is_dir()


def should_commit_an_antigravity_trial_on_the_declared_account(
    eval_root: Path, tmp_path: Path
) -> None:
    _registered(eval_root, "antigravity-cli")
    stream_path = antigravity_stream_for(
        "claude-sonnet-5-5-medium", tmp_path / "agy.jsonl"
    )
    launcher = FakeLauncher(
        [FakeLaunch(telemetry_path=stream_path, stream_path=stream_path)]
    )
    assert _run(eval_root, "antigravity-cli", launcher) == 0
    row = _first_of_five(manifest_rows(eval_root))
    assert (row["harness"], row["arm"], row["model"]) == (
        "antigravity-cli",
        "baseline-s1",
        "claude-sonnet-5-5-medium",
    )
    line = _first_of_five(provenance_lines(eval_root, "antigravity-cli", "baseline-s1"))
    assert (line["account_digest"], line["broker_digest"]) == (
        SYNTHETIC_ACCOUNT_DIGEST,
        "direct",
    )


def should_grade_a_turn_capped_trial_fail_with_its_tokens(
    eval_root: Path, tmp_path: Path
) -> None:
    _registered(eval_root, "antigravity-cli")
    stream_path = tmp_path / "capped.jsonl"
    full_stream = antigravity_stream_for(
        "claude-sonnet-5-5-medium", tmp_path / "agy.jsonl"
    ).read_text(encoding="utf-8")
    stream_path.write_text(
        "".join(full_stream.splitlines(keepends=True)[:-1]), encoding="utf-8"
    )
    launcher = FakeLauncher(
        [
            FakeLaunch(
                label="turn-cap", telemetry_path=stream_path, stream_path=stream_path
            )
        ]
    )
    assert _run(eval_root, "antigravity-cli", launcher) == 0
    row = _first_of_five(manifest_rows(eval_root))
    assert row["outcome"] == "fail"
    line = _first_of_five(provenance_lines(eval_root, "antigravity-cli", "baseline-s1"))
    assert (line["label"], line["stopped_before_result"], line["request_count"]) == (
        "turn-cap",
        True,
        2,
    )


@pytest.mark.parametrize(
    "label", ["no-telemetry", "broker-retried", "timeout", "session-error"]
)
def should_write_nothing_for_a_launch_without_gradable_telemetry(
    eval_root: Path, tmp_path: Path, label: str
) -> None:
    _registered(eval_root, "codex-cli")
    launcher = FakeLauncher(
        [
            FakeLaunch(
                label=label,
                telemetry_path=_codex_rollout(tmp_path),
                codex_home=tmp_path,
            )
        ]
    )
    assert _run(eval_root, "codex-cli", launcher) == 1
    assert _nothing_written(eval_root)


def should_refuse_a_run_without_a_pre_registration(
    eval_root: Path, tmp_path: Path
) -> None:
    launcher = FakeLauncher(
        [FakeLaunch(telemetry_path=_codex_rollout(tmp_path), codex_home=tmp_path)]
    )
    assert _run(eval_root, "codex-cli", launcher) == 2
    assert launcher.all_requests == []


def should_refuse_a_run_without_an_account_digest(
    eval_root: Path, tmp_path: Path
) -> None:
    _registered(eval_root, "antigravity-cli")
    launcher = FakeLauncher([FakeLaunch()])
    assert _run(eval_root, "antigravity-cli", launcher, account_digest=None) == 2
    assert launcher.all_requests == []


def should_refuse_a_run_that_differs_from_its_pre_registration(
    eval_root: Path, tmp_path: Path
) -> None:
    _registered(eval_root, "codex-cli")
    launcher = FakeLauncher(
        [FakeLaunch(telemetry_path=_codex_rollout(tmp_path), codex_home=tmp_path)]
    )
    assert _run(eval_root, "codex-cli", launcher, order_seed=7) == 2
    assert (
        _run(
            eval_root,
            "codex-cli",
            launcher,
            SeamRecorder(version_text="codex-cli 0.175.0"),
        )
        == 2
    )
    assert launcher.all_requests == []


def should_stop_with_exit_two_when_the_user_configuration_drifts(
    eval_root: Path, tmp_path: Path
) -> None:
    _registered(eval_root, "codex-cli")
    launcher = FakeLauncher(
        [FakeLaunch(telemetry_path=_codex_rollout(tmp_path), codex_home=tmp_path)]
    )
    assert (
        _run(
            eval_root,
            "codex-cli",
            launcher,
            SeamRecorder(trial_config_digest="ffffffffffff"),
        )
        == 2
    )
    assert _nothing_written(eval_root)


def should_stop_with_exit_two_when_the_cli_version_changes_before_a_launch(
    eval_root: Path, tmp_path: Path
) -> None:
    _registered(eval_root, "codex-cli")
    recorder = SeamRecorder()
    all_versions = iter([CLI_VERSION_TEXT, "codex-cli 0.175.0"])
    seams = fake_seams(
        FakeLauncher(
            [FakeLaunch(telemetry_path=_codex_rollout(tmp_path), codex_home=tmp_path)]
        ),
        recorder,
    )
    seams = replace(seams, version_probe=lambda suite: next(all_versions))
    assert run_suite(suite_request(eval_root, "codex-cli"), seams) == 2
    assert _nothing_written(eval_root)


def should_refuse_a_trial_on_a_model_or_effort_the_step_does_not_run(
    eval_root: Path, tmp_path: Path
) -> None:
    _registered(eval_root, "codex-cli")
    for each_rollout in (
        _codex_rollout(tmp_path, model="gpt-6.2-astra"),
        _codex_rollout(tmp_path, effort="high"),
    ):
        launcher = FakeLauncher(
            [FakeLaunch(telemetry_path=each_rollout, codex_home=tmp_path)]
        )
        assert _run(eval_root, "codex-cli", launcher) == 1
    assert _nothing_written(eval_root)


def should_refuse_a_trial_on_another_account(eval_root: Path, tmp_path: Path) -> None:
    _registered(eval_root, "codex-cli")
    launcher = FakeLauncher(
        [
            FakeLaunch(
                telemetry_path=_codex_rollout(tmp_path),
                codex_home=tmp_path,
                account_digest=OTHER_ACCOUNT_DIGEST,
            )
        ]
    )
    assert _run(eval_root, "codex-cli", launcher) == 4
    assert _nothing_written(eval_root)


def should_grade_fail_a_trial_that_edits_outside_the_task_sources(
    eval_root: Path, tmp_path: Path
) -> None:
    _registered(eval_root, "codex-cli")
    launcher = FakeLauncher(
        [
            FakeLaunch(
                telemetry_path=_codex_rollout(tmp_path),
                codex_home=tmp_path,
                workspace_edits={"README.md": "edited\n"},
            )
        ]
    )
    assert _run(eval_root, "codex-cli", launcher) == 0
    row = _first_of_five(manifest_rows(eval_root))
    assert row["outcome"] == "fail"


def _refusal(is_waitable: bool, runner_exit_code: int | None) -> BrokerRefusal:
    return BrokerRefusal(
        "broker-wait-meter-unread", "scripted", runner_exit_code, is_waitable, False, {}
    )


def should_wait_and_launch_again_after_a_waitable_refusal(
    eval_root: Path, tmp_path: Path
) -> None:
    _registered(eval_root, "codex-cli")
    recorder = SeamRecorder()
    launcher = FakeLauncher(
        [
            FakeLaunch(label="broker-wait-meter-unread", refusal=_refusal(True, 5)),
            FakeLaunch(telemetry_path=_codex_rollout(tmp_path), codex_home=tmp_path),
        ]
    )
    assert _run(eval_root, "codex-cli", launcher, recorder) == 0
    assert len(launcher.all_requests) == 6
    assert len(recorder.all_sleeps) == 1


def should_stop_with_the_refusal_runner_exit(eval_root: Path, tmp_path: Path) -> None:
    _registered(eval_root, "codex-cli")
    launcher = FakeLauncher(
        [FakeLaunch(label="broker-wait-no-room", refusal=_refusal(False, 6))]
    )
    assert _run(eval_root, "codex-cli", launcher, task_id=None) == 6
    assert len(launcher.all_requests) == 1
    assert _nothing_written(eval_root)


def should_interleave_every_named_arm_and_skip_finished_trials(
    eval_root: Path, tmp_path: Path
) -> None:
    _registered(eval_root, "chatgpt-codex-exec")
    launcher = FakeLauncher(
        [FakeLaunch(telemetry_path=_codex_rollout(tmp_path), codex_home=tmp_path)]
    )
    arms = ("baseline", "no-apps-plugins")
    assert _run(eval_root, "chatgpt-codex-exec", launcher, all_arm_names=arms) == 0
    assert len(launcher.all_requests) == 10
    assert {each.arm.arm for each in launcher.all_requests} == set(arms)
    assert _run(eval_root, "chatgpt-codex-exec", launcher, all_arm_names=arms) == 0
    assert len(launcher.all_requests) == 10


def should_refuse_to_pre_register_over_trials_it_would_count(
    eval_root: Path, tmp_path: Path
) -> None:
    _registered(eval_root, "codex-cli")
    launcher = FakeLauncher(
        [FakeLaunch(telemetry_path=_codex_rollout(tmp_path), codex_home=tmp_path)]
    )
    assert _run(eval_root, "codex-cli", launcher) == 0
    seams = fake_seams(launcher, SeamRecorder())
    assert (
        write_suite_preregistration_file(
            suite_request(eval_root, "codex-cli", ()), seams
        )
        == 2
    )


def should_write_canonical_pre_registration_bytes(eval_root: Path) -> None:
    _registered(eval_root, "chatgpt-codex-exec")
    (registered_file,) = (eval_root / "preregistration" / "chatgpt").glob("*.json")
    assert registered_file.name.startswith("s1-")
    file_bytes = registered_file.read_bytes()
    assert b"\r" not in file_bytes and file_bytes.endswith(b"}\n")
    registered = json.loads(file_bytes)
    assert (registered["harness"], registered["ladder_step"]) == ("chatgpt", 1)
    assert registered["suite_harness"] == "chatgpt-codex-exec"
    assert registered["suite_path"] == "harness_suites/chatgpt.json"
    assert registered["run_arms"] == [
        "baseline",
        "no-apps-plugins",
        "request-compression",
    ]
    assert (registered["cli_version"], registered["user_config_digest"]) == (
        CLI_VERSION_TEXT,
        USER_CONFIG_DIGEST,
    )


@pytest.mark.parametrize(
    "harness", ["codex-cli", "chatgpt-codex-exec", "antigravity-cli"]
)
def should_dry_run_each_suite_quickly_and_write_nothing(
    eval_root: Path, harness: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("INFO", logger="token_reduction.summary")
    launcher = FakeLauncher([FakeLaunch()])
    started = time.monotonic()
    request = replace(suite_request(eval_root, harness, ()), task_id=None)
    assert dry_run_suite(request, fake_seams(launcher, SeamRecorder())) == 0
    assert time.monotonic() - started < 2.0
    assert launcher.all_requests == []
    assert _nothing_written(eval_root)
    assert not (eval_root / "preregistration").exists()


@pytest.mark.parametrize(
    ("model", "expected_family"),
    [
        ("gpt-6.2-sol", "sol"),
        ("gpt-6.2-astra", "astra"),
        ("claude-opus-5-5-high", "opus"),
        ("o9", "unknown"),
    ],
)
def should_name_the_model_family(model: str, expected_family: str) -> None:
    assert suite_model_family(model) == expected_family


@pytest.mark.parametrize(
    ("suite", "expected_words"),
    [
        (codex_suite(), ("C:/bin/codex.exe",)),
        (chatgpt_suite(), ("codex",)),
        (antigravity_suite(), ("C:/bin/agy.exe",)),
    ],
)
def should_start_a_direct_suite_by_path_and_a_brokered_suite_by_name(
    suite: HarnessSuite,
    expected_words: tuple[str, ...],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(suite_run.shutil, "which", lambda name: f"C:/bin/{name}.exe")
    assert executable_words(suite) == expected_words


@pytest.mark.parametrize("suite", [codex_suite(), chatgpt_suite(), antigravity_suite()])
def should_name_no_words_when_the_cli_is_not_on_path(
    suite: HarnessSuite, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(suite_run.shutil, "which", lambda name: None)
    assert executable_words(suite) is None


def should_wire_the_live_seams_to_the_given_grader_check_and_clock(
    tmp_path: Path,
) -> None:
    all_sleeps: list[float] = []
    seams = live_suite_seams(
        tmp_path / "account_broker.py",
        answer_grader,
        lambda root: "d" * 40,
        all_sleeps.append,
    )
    seams.sleep(1.5)
    assert (seams.grader, seams.executable_words, all_sleeps) == (
        answer_grader,
        executable_words,
        [1.5],
    )
    assert seams.source_check(tmp_path) == "d" * 40
    assert seams.clock().utcoffset() == timedelta(0)


def should_preregister_a_later_step_in_its_own_file_after_step_one_ran(
    eval_root: Path, tmp_path: Path
) -> None:
    _registered(eval_root, "codex-cli")
    launcher = FakeLauncher(
        [FakeLaunch(telemetry_path=_codex_rollout(tmp_path), codex_home=tmp_path)]
    )
    assert _run(eval_root, "codex-cli", launcher) == 0
    (step_one_file,) = (eval_root / "preregistration" / "codex-cli").glob("*.json")
    step_one_bytes = step_one_file.read_bytes()
    step_two = replace(suite_request(eval_root, "codex-cli", ()), ladder_step=2)
    seams = fake_seams(launcher, SeamRecorder())
    assert run_suite(replace(step_two, all_arm_names=("baseline",)), seams) == 2
    assert write_suite_preregistration_file(step_two, seams) == 0
    all_files = sorted((eval_root / "preregistration" / "codex-cli").glob("*.json"))
    assert [each.name[:3] for each in all_files] == ["s1-", "s2-"]
    assert step_one_file.read_bytes() == step_one_bytes


def should_describe_a_prompt_by_size_and_digest_without_its_text() -> None:
    metadata = prompt_metadata("Be brief. ", "Count é.")
    assert metadata.startswith("18 chars, 19 UTF-8 bytes, prefix 10 chars, sha256 ")
    assert "Count" not in metadata
    assert len(metadata.rsplit(" ", 1)[1]) == 12
