"""Specifications for the plain language step of the PR checks workflow.

The step runs the plain language checker on the pull request title and body.
A banned word, or any other finding, fails the step. Setting the
PLAIN_LANGUAGE_ENFORCE repository variable to false turns findings back into
warnings. A checker that stops without printing findings fails the step.
"""

import importlib.util
import json
import os
import subprocess
from pathlib import Path

import yaml

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
BANNED_WORDS_PATH = (
    REPOSITORY_ROOT
    / "packages"
    / "claude-dev-env"
    / "scripts"
    / "dev_env_scripts_constants"
    / "banned_prose_word_constants.py"
)


def load_banned_prose_words() -> tuple[str, ...]:
    module_spec = importlib.util.spec_from_file_location(
        "banned_prose_word_constants", BANNED_WORDS_PATH
    )
    banned_words_module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(banned_words_module)
    return tuple(banned_words_module.ALL_BANNED_PROSE_WORDS)


ALL_BANNED_PROSE_WORDS = load_banned_prose_words()
BODY_BANNED_WORD = ALL_BANNED_PROSE_WORDS[0]
TITLE_BANNED_WORD = ALL_BANNED_PROSE_WORDS[4]
WORKFLOW_PATH = REPOSITORY_ROOT / ".github" / "workflows" / "pr-check.yml"
CHECKER_RELATIVE_PATH = Path("packages/claude-dev-env/scripts/reply_prose_check.py")


def run_plain_language_step(
    tmp_path: Path,
    title: str,
    body: str,
    enforce_setting: str = "",
    working_directory: Path = REPOSITORY_ROOT,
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
        "PLAIN_LANGUAGE_ENFORCE": enforce_setting,
    }
    return subprocess.run(
        ["bash", "-e", "-c", plain_language_step["run"]],
        cwd=working_directory,
        env=step_environment,
        capture_output=True,
        text=True,
        check=False,
    )


def test_should_pass_a_clean_title_and_body(tmp_path: Path) -> None:
    completed_step = run_plain_language_step(
        tmp_path, "ci: check the body", "This change checks the body."
    )

    assert completed_step.returncode == 0, completed_step.stdout
    assert "pass the plain language check" in completed_step.stdout


def test_should_fail_on_a_banned_word_in_the_body(tmp_path: Path) -> None:
    completed_step = run_plain_language_step(
        tmp_path, "ci: check the body", f"This is the {BODY_BANNED_WORD} cause."
    )

    assert completed_step.returncode == 1
    assert (
        f"::error title=Plain language::Body line 1:13: banned-word: {BODY_BANNED_WORD}"
        in completed_step.stdout
    )


def test_should_fail_on_a_banned_word_in_the_title(tmp_path: Path) -> None:
    completed_step = run_plain_language_step(
        tmp_path,
        f"ci: {TITLE_BANNED_WORD} check the body",
        "This change checks the body.",
    )

    assert completed_step.returncode == 1
    assert "::error title=Plain language::Title line" in completed_step.stdout


def test_should_fail_on_a_contrast_finding(tmp_path: Path) -> None:
    completed_step = run_plain_language_step(
        tmp_path, "ci: check the body", "It is a tool, not a toy."
    )

    assert completed_step.returncode == 1
    assert "::error title=Plain language::Body line" in completed_step.stdout


def test_should_only_warn_when_the_setting_is_false(tmp_path: Path) -> None:
    completed_step = run_plain_language_step(
        tmp_path,
        "ci: check the body",
        f"This is the {BODY_BANNED_WORD} cause.",
        enforce_setting="False ",
    )

    assert completed_step.returncode == 0
    assert "::warning title=Plain language::Body line" in completed_step.stdout


def test_should_fail_when_the_checker_stops_without_findings(tmp_path: Path) -> None:
    checker_path = tmp_path / "checkout" / CHECKER_RELATIVE_PATH
    checker_path.parent.mkdir(parents=True)
    checker_path.write_text("raise SystemExit(1)\n", encoding="utf-8")

    completed_step = run_plain_language_step(
        tmp_path,
        "ci: check the body",
        "This change checks the body.",
        working_directory=tmp_path / "checkout",
    )

    assert completed_step.returncode == 1
    assert "with no findings" in completed_step.stdout
