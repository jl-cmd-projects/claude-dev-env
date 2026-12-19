"""Specifications for the plain language step of the PR checks workflow.

The step runs the plain language checker on the pull request title and body.
A banned word fails the step. Other findings stay warnings until the
repository turns on full enforcement. A release bot's pull request keeps the
warning level for banned words, since its body lists merged commit subjects
nobody may edit.
"""

import json
import os
import subprocess
from pathlib import Path

import yaml

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_PATH = REPOSITORY_ROOT / ".github" / "workflows" / "pr-check.yml"
RELEASE_HEAD_REF = "release-please--branches--main--components--claude-dev-env"


def run_plain_language_step(
    tmp_path: Path, title: str, body: str, head_ref: str = "feature-branch"
) -> subprocess.CompletedProcess:
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    plain_language_step = next(
        each_step
        for each_step in workflow["jobs"]["validate"]["steps"]
        if each_step.get("name", "").startswith("Check the pull request title")
    )
    event_path = tmp_path / "event.json"
    event_path.write_text(
        json.dumps({"pull_request": {"title": title, "body": body}}), encoding="utf-8"
    )
    step_environment = {
        **plain_language_step["env"],
        "PATH": os.environ["PATH"],
        "GITHUB_EVENT_PATH": str(event_path),
        "PLAIN_LANGUAGE_ENFORCE": "",
        "HEAD_REF": head_ref,
    }
    return subprocess.run(
        ["bash", "-e", "-c", plain_language_step["run"]],
        cwd=REPOSITORY_ROOT,
        env=step_environment,
        capture_output=True,
        text=True,
    )


def test_should_pass_a_clean_title_and_body(tmp_path: Path) -> None:
    completed_step = run_plain_language_step(
        tmp_path, "ci: check the body", "This change checks the body."
    )

    assert completed_step.returncode == 0, completed_step.stdout
    assert "pass the plain language check" in completed_step.stdout


def test_should_fail_on_a_banned_word_in_the_body(tmp_path: Path) -> None:
    completed_step = run_plain_language_step(
        tmp_path, "ci: check the body", "This is the real cause."
    )

    assert completed_step.returncode == 1
    assert (
        "::error title=Plain language::Body line 1:13: banned-word: real"
        in completed_step.stdout
    )


def test_should_fail_on_a_banned_word_in_the_title(tmp_path: Path) -> None:
    completed_step = run_plain_language_step(
        tmp_path, "ci: actually check the body", "This change checks the body."
    )

    assert completed_step.returncode == 1
    assert "::error title=Plain language::Title line" in completed_step.stdout


def test_should_only_warn_on_other_findings(tmp_path: Path) -> None:
    completed_step = run_plain_language_step(
        tmp_path, "ci: check the body", "It is a tool, not a toy."
    )

    assert completed_step.returncode == 0
    assert "::warning title=Plain language::Body line" in completed_step.stdout


def test_should_only_warn_on_a_banned_word_in_a_release_pull_request(
    tmp_path: Path,
) -> None:
    completed_step = run_plain_language_step(
        tmp_path,
        "chore(main): release claude-dev-env 1.2.3",
        "* use the real path",
        head_ref=RELEASE_HEAD_REF,
    )

    assert completed_step.returncode == 0
    assert "::warning title=Plain language::Body line" in completed_step.stdout
