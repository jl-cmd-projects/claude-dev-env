"""Tests for blocking/cleanup_push_command_gate.py."""

from __future__ import annotations

import base64
import os
import subprocess
import sys
from pathlib import Path

import pytest

_HOOKS_DIR = str(Path(__file__).resolve().parent.parent)
if _HOOKS_DIR not in sys.path:
    sys.path.insert(0, _HOOKS_DIR)
_GIT_HOOKS_DIR = str(Path(__file__).resolve().parent.parent / "git-hooks")
if _GIT_HOOKS_DIR not in sys.path:
    sys.path.insert(0, _GIT_HOOKS_DIR)

from blocking import cleanup_push_command_gate
from git_hooks_constants import cleanup_push_gate_constants
from hooks_constants import cleanup_push_command_gate_constants


def test_fast_path_skips_non_push_commands(tmp_path: Path) -> None:
    assert cleanup_push_command_gate.find_push_check_requests("git status", tmp_path) == []
    assert cleanup_push_command_gate.find_push_check_requests('echo "git push"', tmp_path) == []
    assert (
        cleanup_push_command_gate.find_push_check_requests('git commit -m "fix git push"', tmp_path)
        == []
    )
    assert (
        cleanup_push_command_gate.find_push_check_requests("gh workflow run other.yml", tmp_path)
        == []
    )


def test_dry_run_and_delete_pushes_are_skipped(tmp_path: Path) -> None:
    assert (
        cleanup_push_command_gate.find_push_check_requests(
            "git push --dry-run origin feat/x", tmp_path
        )
        == []
    )
    assert (
        cleanup_push_command_gate.find_push_check_requests("git push -n origin feat/x", tmp_path)
        == []
    )
    assert (
        cleanup_push_command_gate.find_push_check_requests("git push -fn origin feat/x", tmp_path)
        == []
    )
    assert (
        cleanup_push_command_gate.find_push_check_requests("git push --delete origin old", tmp_path)
        == []
    )
    assert (
        cleanup_push_command_gate.find_push_check_requests("git push origin :old", tmp_path) == []
    )


def test_push_command_variants_are_extracted(tmp_path: Path) -> None:
    assert (
        len(
            cleanup_push_command_gate.find_push_check_requests(
                "git push --no-verify origin feat/x", tmp_path
            )
        )
        == 1
    )
    assert (
        len(
            cleanup_push_command_gate.find_push_check_requests(
                "git push --no-verify -- -n", tmp_path
            )
        )
        == 1
    )
    for each_glued_option in ("-on", "-od", "-o=dry", "-onote"):
        assert (
            len(
                cleanup_push_command_gate.find_push_check_requests(
                    f"git push --no-verify {each_glued_option} origin feat/x", tmp_path
                )
            )
            == 1
        )
    force_lease = cleanup_push_command_gate.find_push_check_requests(
        "git push --force-with-lease origin feat/x", tmp_path
    )
    assert len(force_lease) == 1
    assert force_lease[0].remote_name == "origin"
    assert force_lease[0].commit_ref == "feat/x"
    for each_repo_flag in ("--repo=origin feat/big", "--repo origin feat/big"):
        parsed_repo = cleanup_push_command_gate.find_push_check_requests(
            f"git push --no-verify {each_repo_flag}", tmp_path
        )
        assert len(parsed_repo) == 1
        assert parsed_repo[0].remote_name == "origin"
        assert parsed_repo[0].commit_ref == "feat/big"
    all_flag = cleanup_push_command_gate.find_push_check_requests(
        "git push --no-verify --all origin", tmp_path
    )
    assert len(all_flag) == 1
    assert all_flag[0].all_branches is True
    git_dir_flag = cleanup_push_command_gate.find_push_check_requests(
        "git --git-dir=/other/.git push --no-verify origin feat/x", tmp_path
    )
    assert len(git_dir_flag) == 1
    assert git_dir_flag[0].git_dir != ""
    encoded = base64.b64encode("git push --no-verify origin feat/x".encode("utf-16le")).decode(
        "ascii"
    )
    for each_encoded_cmd in (
        f"pwsh -EncodedCommand {encoded}",
        f"pwsh -ec {encoded}",
        f'pwsh "-ec" {encoded}',
    ):
        assert (
            len(cleanup_push_command_gate.find_push_check_requests(each_encoded_cmd, tmp_path)) == 1
        ), each_encoded_cmd
    subshell = cleanup_push_command_gate.find_push_check_requests(
        "(cd /tmp/clean) && git push --no-verify origin feat/x", tmp_path
    )
    assert len(subshell) == 1
    assert subshell[0].repo_dir == tmp_path
    chained = cleanup_push_command_gate.find_push_check_requests(
        "git push --dry-run && git push origin feat/x", tmp_path
    )
    assert len(chained) == 1
    workflow = cleanup_push_command_gate.find_push_check_requests(
        "gh workflow run push-as-app.yml", tmp_path
    )
    assert len(workflow) == 1
    wrapped_workflow = cleanup_push_command_gate.find_push_check_requests(
        "python .github/ci/job_listener_credentials.py run --app-id 5349794 --permission actions=write -- gh workflow run push-as-app.yml -f branch=feat/x",
        tmp_path,
    )
    assert len(wrapped_workflow) == 1
    assert (
        cleanup_push_command_gate.find_push_check_requests(
            "echo script.py -- git push origin feat/x", tmp_path
        )
        == []
    )
    child_cd = cleanup_push_command_gate.find_push_check_requests(
        'python -c "pass" x.py -- cd /does-not-exist && git push --no-verify origin feat/x',
        tmp_path,
    )
    assert len(child_cd) == 1
    assert child_cd[0].repo_dir == tmp_path
    if os.name == "nt":
        assert cleanup_push_command_gate._resolve_directory(tmp_path, "/c/dev/repo") == Path(
            "C:/dev/repo"
        )
        quoted_ref = cleanup_push_command_gate.find_push_check_requests(
            'gh workflow run push-as-app.yml --ref="feat/big"', tmp_path
        )
        assert len(quoted_ref) == 1
        assert quoted_ref[0].commit_ref == "feat/big"
        assert quoted_ref[0].local_ref == "refs/heads/feat/big"
        quoted_repo = cleanup_push_command_gate.find_push_check_requests(
            'git push --no-verify --repo="upstream" +"feat/big"', tmp_path
        )
        assert len(quoted_repo) == 1
        assert quoted_repo[0].remote_name == "upstream"
        assert quoted_repo[0].commit_ref == "feat/big"
        assert quoted_repo[0].local_ref == "refs/heads/feat/big"
        glued_work_tree = cleanup_push_command_gate.find_push_check_requests(
            'git --git-dir="/c/other/.git" --work-tree="/c/my work" push --no-verify origin feat/x',
            tmp_path,
        )
        assert len(glued_work_tree) == 1
        assert glued_work_tree[0].work_tree == str(Path("C:/my work"))
        glued_dash_c = cleanup_push_command_gate.find_push_check_requests(
            r'git -C"C:\dev\my repo" push --no-verify origin feat/x', tmp_path
        )
        assert len(glued_dash_c) == 1
        assert glued_dash_c[0].repo_dir == Path(r"C:\dev\my repo")
        for each_raw_command, each_expected_repo in (
            (
                'echo "it\'s ok" && git -C"C:\\a (1)" push origin feat/x',
                Path(r"C:\a (1)"),
            ),
            (
                'echo "a\\"b" && git push origin feat/x',
                tmp_path,
            ),
            (
                "echo don't && echo isn't && git push origin feat/x",
                tmp_path,
            ),
            (
                'echo "`"it\'s`"" && git push origin feat/x',
                tmp_path,
            ),
            (
                'echo \'don\'\\\'\'t\' && git push origin feat/x',
                tmp_path,
            ),
            (
                "echo $'it\\'s' && git push origin feat/x",
                tmp_path,
            ),
            (
                'echo "foo\\\\" && git push origin "feat/x"',
                tmp_path,
            ),
            (
                'echo $\'foo\\\\\' && git push origin \'feat/x\'',
                tmp_path,
            ),
            (
                'echo "foo``" && git push origin "feat/x"',
                tmp_path,
            ),
            (
                'echo "`echo hi`" && git push origin "feat/x"',
                tmp_path,
            ),
            (
                'x="`date`" && git push origin "feat/x"',
                tmp_path,
            ),
            (
                'echo "\\`" && git push origin "feat/x"',
                tmp_path,
            ),
            (
                "echo \\\\'foo' && git push && echo 'bar'",
                tmp_path,
            ),
            (
                'echo \\\\"foo" && git push && echo "bar"',
                tmp_path,
            ),
            (
                "echo a'b' && git push && echo 'c'",
                tmp_path,
            ),
            (
                "echo \\$'foo\\' && git push && echo 'bar'",
                tmp_path,
            ),
            (
                'cd "C:\\foo\\" ; git push origin "feat/x"',
                Path("C:/foo"),
            ),
            (
                'git -C"C:\\dev\\my  repo" push origin feat/x',
                Path(r"C:\dev\my  repo"),
            ),
            (
                'git -C"C:\\a;b" push origin feat/x',
                Path(r"C:\a;b"),
            ),
            (
                'git -C"C:\\a&b" push origin feat/x',
                Path(r"C:\a&b"),
            ),
            (
                'git -C"C:\\Users\\O\'Brien (1)\\repo" push origin feat/x',
                Path(r"C:\Users\O'Brien (1)\repo"),
            ),
        ):
            parsed = cleanup_push_command_gate.find_push_check_requests(each_raw_command, tmp_path)
            assert len(parsed) == 1, f"failed to extract push from {each_raw_command!r}"
            assert parsed[0].repo_dir == each_expected_repo, f"wrong repo for {each_raw_command!r}: {parsed[0].repo_dir}"
        quoted_refspec = cleanup_push_command_gate.find_push_check_requests(
            'git push origin "feat/x":"refs/heads/feat/y"', tmp_path
        )
        assert len(quoted_refspec) == 1
        assert quoted_refspec[0].local_ref == "feat/x"
        assert quoted_refspec[0].remote_ref == "refs/heads/feat/y"
        ansi_c_multi = cleanup_push_command_gate.find_push_check_requests(
            'echo $\'a\\\'b\' && git -C"C:\\my repo" push origin feat/x && echo \'c\'', tmp_path
        )
        assert len(ansi_c_multi) == 1
        assert ansi_c_multi[0].repo_dir == Path(r"C:\my repo")
        glued_multi = cleanup_push_command_gate.find_push_check_requests(
            "echo a'b' && git push origin feat/x && echo 'c' && git push origin feat/y", tmp_path
        )
        assert [each_req.commit_ref for each_req in glued_multi] == ["feat/x", "feat/y"]
        glued_cd = cleanup_push_command_gate.find_push_check_requests(
            "echo a'b' && cd /c/big && echo 'c' && git push origin feat/x", tmp_path
        )
        assert len(glued_cd) == 1
        assert glued_cd[0].repo_dir == Path("C:/big")
        escaped_backtick_cd = cleanup_push_command_gate.find_push_check_requests(
            'echo "\\`" && cd /c/big && echo "c" && git push origin feat/x', tmp_path
        )
        assert len(escaped_backtick_cd) == 1
        assert escaped_backtick_cd[0].repo_dir == Path("C:/big")
        glued_space_multi = cleanup_push_command_gate.find_push_check_requests(
            "echo a'b c' && git push origin feat/x && echo 'd' && git push origin feat/y", tmp_path
        )
        assert [each_req.commit_ref for each_req in glued_space_multi] == ["feat/x", "feat/y"]
        glued_paren_bypass = cleanup_push_command_gate.find_push_check_requests(
            'echo a\'b(c)\' && git -C"C:\\my repo" push origin feat/x && echo \'d\' && echo $\'e\\\'f\'',
            tmp_path,
        )
        assert len(glued_paren_bypass) == 1
        assert glued_paren_bypass[0].repo_dir == Path(r"C:\my repo")
        glued_space_cd = cleanup_push_command_gate.find_push_check_requests(
            "echo a'b c' && cd /c/big && echo 'd' && git push origin feat/x", tmp_path
        )
        assert len(glued_space_cd) == 1
        assert glued_space_cd[0].repo_dir == Path("C:/big")


def test_hook_fails_closed_when_gate_script_is_missing(tmp_path: Path) -> None:
    request = cleanup_push_command_gate.PushCheckRequest(repo_dir=tmp_path)
    reason = cleanup_push_command_gate.check_push_request(
        request, gate_script=tmp_path / "missing.py"
    )
    assert reason is not None
    assert "missing" in reason


def test_hook_fails_closed_on_subprocess_timeout_and_aligns_timeout_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert (
        cleanup_push_command_gate_constants.SUBPROCESS_TIMEOUT_SECONDS
        > cleanup_push_gate_constants.GIT_TIMEOUT_SECONDS
    )
    gate_script = tmp_path / "cleanup_push_gate.py"
    gate_script.write_text("", encoding="utf-8")
    all_captured_timeouts: list[object] = []

    def _timeout_run(command: list[str], **all_kwargs: object) -> subprocess.CompletedProcess[str]:
        all_captured_timeouts.append(all_kwargs.get("timeout"))
        raise subprocess.TimeoutExpired(
            command, cleanup_push_command_gate_constants.SUBPROCESS_TIMEOUT_SECONDS
        )

    monkeypatch.setattr(cleanup_push_command_gate.subprocess, "run", _timeout_run)
    reason = cleanup_push_command_gate.check_push_request(
        cleanup_push_command_gate.PushCheckRequest(repo_dir=tmp_path), gate_script=gate_script
    )
    assert reason is not None
    assert "timed out" in reason
    assert all_captured_timeouts == [
        cleanup_push_command_gate_constants.SUBPROCESS_TIMEOUT_SECONDS
    ]
