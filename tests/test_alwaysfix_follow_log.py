from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import ExitStack
from importlib import import_module
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1] / "packages" / "claude-dev-env"
FOLLOW_LOG = PACKAGE / ".agents" / "skills" / "alwaysfix" / "scripts" / "follow-log.sh"


def _bash_path() -> Path:
    if sys.platform != "win32":
        return Path("/bin/bash")
    git_path = shutil.which("git")
    assert git_path, "Git for Windows is required"
    for each_parent in Path(git_path).resolve().parents:
        bash = each_parent / "usr" / "bin" / "bash.exe"
        if bash.is_file():
            return bash
    raise AssertionError(f"Git Bash missing near {git_path}")


def _start_shell(directory: Path) -> subprocess.Popen[bytes]:
    bash = _bash_path()
    search_path = os.pathsep.join((str(bash.parent), os.environ["PATH"]))
    return subprocess.Popen(
        [bash, "--norc", "--noprofile", "-s", "--", FOLLOW_LOG.as_posix()],
        cwd=directory,
        env=dict(os.environ, PATH=search_path, BASH_ENV=""),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=sys.platform != "win32",
    )


def _guard_pipeline(shell: subprocess.Popen[bytes], cleanup: ExitStack) -> None:
    if sys.platform != "win32":
        cleanup.callback(os.killpg, shell.pid, signal.SIGKILL)
        return
    jobs = import_module(
        "packages.claude-dev-env.scripts.automatic_advisory.windows_job"
    )
    job = jobs._create_kill_on_close_job()
    if job is None:
        raise AssertionError("Cannot create a dedicated job for the test")
    cleanup.callback(jobs._close_handle, job)
    if not jobs._assign_process(job, shell.pid):
        raise AssertionError("Cannot isolate the test shell")


def _expect_new_log_line(
    log: Path, shell: subprocess.Popen[bytes], reader: ThreadPoolExecutor
) -> None:
    assert shell.stdout is not None
    first_line = reader.submit(shell.stdout.readline)
    with log.open("ab", buffering=0) as stream:
        for i in range(40):
            stream.write(b"noise\nkeep new\n")
            if wait([first_line], timeout=0.25).done:
                break
    assert first_line.result(timeout=0) == b"keep new\n"


def test_follow_log_filters_new_lines_and_closes_after_git_bash_stops(
    tmp_path: Path,
) -> None:
    log = tmp_path / "-run log"
    log.write_bytes(b"keep old\n")
    with (
        _start_shell(tmp_path) as shell,
        ThreadPoolExecutor(max_workers=1) as reader,
        ExitStack() as cleanup,
    ):
        _guard_pipeline(shell, cleanup)
        assert shell.stdin is not None
        shell.stdin.write(b'bash "$1" "-run log" | grep --line-buffered "^keep "\n')
        shell.stdin.flush()
        _expect_new_log_line(log, shell, reader)
        if sys.platform == "win32":
            shell.kill()
            shell.wait(timeout=5)
            assert shell.stdout is not None
            remaining = reader.submit(shell.stdout.read).result(timeout=6)
            assert set(remaining.splitlines()) <= {b"keep new"}
