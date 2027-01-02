"""Specifications for the body the open-pr-as-app workflow sends to GitHub."""

import os
import subprocess
from pathlib import Path

import pytest
import yaml

WORKFLOW_PATH = Path(__file__).resolve().parents[1] / "workflows" / "open-pr-as-app.yml"
MARKER = '<!-- claude-projects-attribution: {"github_login":"someone"} -->'


def sent_body(tmp_path: Path, body: str) -> str:
    fake_gh = tmp_path / "gh"
    fake_gh.write_text("#!/bin/bash\necho https://github.com/owner/name/pull/1\n", encoding="utf-8")
    fake_gh.chmod(0o755)
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    open_step = next(
        each_step
        for each_step in workflow["jobs"]["open"]["steps"]
        if each_step["name"] == "Open the pull request"
    )
    subprocess.run(
        ["bash", "-e", "-c", open_step["run"]],
        env={
            "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
            "GH_REPO": "owner/name",
            "GITHUB_OUTPUT": str(tmp_path / "output"),
            "RUNNER_TEMP": str(tmp_path),
            "PR_HEAD": "feat/one",
            "PR_BASE": "main",
            "PR_TITLE": "feat: one thing",
            "PR_BODY": body,
            "PR_DRAFT": "false",
        },
        check=True,
    )
    return (tmp_path / "pr-body.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("opening", [f"{MARKER}\n", f"\n{MARKER}\n\n"])
def test_should_drop_the_line_that_names_the_personal_login(tmp_path: Path, opening: str) -> None:
    body = f"_Requested by **Pat**_\n\n$(words) here.\n\n{MARKER}"

    assert sent_body(tmp_path, opening + body) == body


def test_should_send_any_other_body_unchanged(tmp_path: Path) -> None:
    body = "\nSome `words` here.\n"

    assert sent_body(tmp_path, body) == body
