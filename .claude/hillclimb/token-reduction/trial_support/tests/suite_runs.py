"""Build a temporary eval root for suite runs and fake the launches, version probe and user configuration of one CLI."""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from harness_launchers.launch import HarnessLaunchRequest, TrialLaunch
from harness_suites.config.constants import EVAL_ROOT, SUITE_DIRECTORY
from harness_suites.suite import HarnessSuite
from trial_support.broker_refusal import BrokerRefusal
from trial_support.suite_run import SuiteRequest, SuiteSeams

HARNESS_FIXTURES = EVAL_ROOT / "harness_extractors" / "tests" / "fixtures"
CODEX_ROLLOUT = HARNESS_FIXTURES / "codex_rollout.jsonl"
CODEX_EXEC_STREAM = (
    EVAL_ROOT / "harness_launchers" / "tests" / "fixtures" / "codex_exec_stream.jsonl"
)
ANTIGRAVITY_STREAM = HARNESS_FIXTURES / "antigravity_stream.jsonl"
SYNTHETIC_ACCOUNT_DIGEST = hashlib.sha256(b"synthetic-account").hexdigest()[:12]
OTHER_ACCOUNT_DIGEST = hashlib.sha256(b"other-account").hexdigest()[:12]
CLI_VERSION_TEXT = "codex-cli 0.174.0"
USER_CONFIG_DIGEST = "0a1b2c3d4e5f"
ALL_SUITE_FILE_NAMES = ("codex.json", "chatgpt.json", "antigravity.json")


def build_suite_eval_root(root: Path) -> Path:
    """Write the committed tasks and suite files, a two-file fixture and an empty manifest under ``root``."""
    root.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(EVAL_ROOT / "tasks.json", root / "tasks.json")
    (root / "harness_suites").mkdir()
    for each_name in ALL_SUITE_FILE_NAMES:
        shutil.copyfile(
            SUITE_DIRECTORY / each_name, root / "harness_suites" / each_name
        )
    (root / "fixture" / "ledgerflow").mkdir(parents=True)
    (root / "fixture" / "ledgerflow" / "retry.py").write_text(
        "BUDGET = 6\n", encoding="utf-8"
    )
    (root / "fixture" / "README.md").write_text("Fixture project.\n", encoding="utf-8")
    (root / "trials.jsonl").write_text("", encoding="utf-8")
    return root


def antigravity_stream_for(model: str, destination: Path) -> Path:
    """Copy the Antigravity stream fixture with its init model replaced."""
    destination.write_text(
        ANTIGRAVITY_STREAM.read_text(encoding="utf-8").replace(
            "claude-sonnet-5-5-low", model
        ),
        encoding="utf-8",
    )
    return destination


@dataclass
class FakeLaunch:
    label: str = "ok"
    telemetry_path: Path | None = None
    stream_path: Path | None = None
    final_message: str = "ANSWER: 6"
    account_digest: str | None = SYNTHETIC_ACCOUNT_DIGEST
    refusal: BrokerRefusal | None = None
    codex_home: Path | None = None
    workspace_edits: dict[str, str] = field(default_factory=dict)


@dataclass
class FakeLauncher:
    """Return one scripted ``TrialLaunch`` per call, in order, and record each request."""

    all_launches: list[FakeLaunch]
    all_requests: list[HarnessLaunchRequest] = field(default_factory=list)

    def __call__(self, request: HarnessLaunchRequest) -> TrialLaunch:
        self.all_requests.append(request)
        script = self.all_launches[
            min(len(self.all_requests), len(self.all_launches)) - 1
        ]
        for each_relative, each_text in script.workspace_edits.items():
            (request.workspace / each_relative).write_text(each_text, encoding="utf-8")
        return TrialLaunch(
            label=script.label,
            detail="scripted",
            exit_code=0 if script.label == "ok" else None,
            wall_seconds=1.0,
            turn_count=3,
            stream_path=script.stream_path or CODEX_EXEC_STREAM,
            stderr_path=request.run_directory / "stderr.txt",
            telemetry_path=script.telemetry_path,
            final_message=script.final_message,
            account_digest=script.account_digest,
            refusal=script.refusal,
            codex_home=script.codex_home,
        )


def answer_grader(
    task: dict[str, object],
    final_message_text: str,
    workspace_path: Path,
    *all_clean_room_inputs: object,
) -> str:
    """Pass when the final line names the first accepted answer."""
    accepted = task.get("accepted_answers")
    return (
        "pass"
        if isinstance(accepted, list)
        and final_message_text.endswith(f"ANSWER: {accepted[0]}")
        else "fail"
    )


@dataclass
class SeamRecorder:
    all_sleeps: list[float] = field(default_factory=list)
    version_text: str | None = CLI_VERSION_TEXT
    trial_config_digest: str = USER_CONFIG_DIGEST
    pinned_config_digest: str | None = USER_CONFIG_DIGEST


def fake_seams(launcher: FakeLauncher, recorder: SeamRecorder) -> SuiteSeams:
    """Return suite seams that launch through ``launcher`` and read version and configuration from ``recorder``."""

    def version_probe(suite: HarnessSuite) -> str | None:
        return recorder.version_text

    def user_config_reader(suite: HarnessSuite):
        return lambda launch: recorder.trial_config_digest

    return SuiteSeams(
        launcher_factory=lambda suite: launcher,
        grader=answer_grader,
        version_probe=version_probe,
        user_config_reader=user_config_reader,
        pinned_user_config=lambda suite, account_digest: recorder.pinned_config_digest,
        executable_words=lambda suite: (suite.cli,),
        source_check=lambda eval_root: "c" * 40,
        sleep=recorder.all_sleeps.append,
        clock=lambda: datetime(2026, 12, 6, tzinfo=timezone.utc),
    )


def suite_request(
    root: Path,
    harness: str,
    all_arm_names: tuple[str, ...] = ("baseline",),
    task_id: str | None = "resolve-retry-budget",
    account_digest: str | None = SYNTHETIC_ACCOUNT_DIGEST,
) -> SuiteRequest:
    run_directory = root.parent / f"{root.name}-run"
    run_directory.mkdir(exist_ok=True)
    return SuiteRequest(
        root,
        harness,
        1,
        all_arm_names,
        task_id,
        20261205,
        account_digest,
        run_directory,
        run_directory,
    )


def manifest_rows(root: Path) -> list[dict[str, object]]:
    return [
        json.loads(each_line)
        for each_line in (root / "trials.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]


def provenance_lines(root: Path, harness: str, arm: str) -> list[dict[str, object]]:
    log_path = root / "run_logs" / harness / f"{arm}.jsonl"
    if not log_path.is_file():
        return []
    return [
        json.loads(each_line)
        for each_line in log_path.read_text(encoding="utf-8").splitlines()
    ]
