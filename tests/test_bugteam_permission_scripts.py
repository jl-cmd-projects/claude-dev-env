"""Behavior checks for bugteam grant/revoke permission scripts."""

import json
import os
import subprocess
import sys
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parent.parent
_SHARED_PR_LOOP_SCRIPTS = (
    REPOSITORY_ROOT
    / "packages"
    / "claude-dev-env"
    / "_shared"
    / "pr-loop"
    / "scripts"
)
GRANT_SCRIPT = _SHARED_PR_LOOP_SCRIPTS / "grant_project_claude_permissions.py"
REVOKE_SCRIPT = _SHARED_PR_LOOP_SCRIPTS / "revoke_project_claude_permissions.py"


def run_script(
    script_path: Path,
    *,
    working_directory: Path,
    home_directory: Path,
) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment["HOME"] = str(home_directory)
    environment["USERPROFILE"] = str(home_directory)
    return subprocess.run(
        [sys.executable, str(script_path)],
        cwd=str(working_directory),
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )


def test_grant_exits_when_not_project_root(tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    (fake_home / ".claude").mkdir(parents=True)
    (fake_home / ".claude" / "settings.json").write_text("{}", encoding="utf-8")
    not_a_repo = tmp_path / "not_a_project"
    not_a_repo.mkdir()
    completed = run_script(
        GRANT_SCRIPT,
        working_directory=not_a_repo,
        home_directory=fake_home,
    )
    assert completed.returncode != 0
    assert "not a project root" in completed.stderr


def test_grant_then_revoke_round_trip(tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    (fake_home / ".claude").mkdir(parents=True)
    settings_path = fake_home / ".claude" / "settings.json"
    settings_path.write_text("{}", encoding="utf-8")
    project = tmp_path / "myrepo"
    (project / ".git").mkdir(parents=True)
    first_grant = run_script(
        GRANT_SCRIPT,
        working_directory=project,
        home_directory=fake_home,
    )
    assert first_grant.returncode == 0, first_grant.stderr
    second_grant = run_script(
        GRANT_SCRIPT,
        working_directory=project,
        home_directory=fake_home,
    )
    assert second_grant.returncode == 0, second_grant.stderr
    assert "No changes needed" in second_grant.stdout
    revoke = run_script(
        REVOKE_SCRIPT,
        working_directory=project,
        home_directory=fake_home,
    )
    assert revoke.returncode == 0, revoke.stderr
    second_revoke = run_script(
        REVOKE_SCRIPT,
        working_directory=project,
        home_directory=fake_home,
    )
    assert second_revoke.returncode == 0, second_revoke.stderr
    assert "No changes to revoke" in second_revoke.stdout
    payload = json.loads(settings_path.read_text(encoding="utf-8"))
    assert "permissions" not in payload
    assert "autoMode" not in payload
