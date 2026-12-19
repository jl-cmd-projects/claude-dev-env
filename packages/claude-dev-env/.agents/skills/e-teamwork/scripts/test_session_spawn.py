"""Drive session_spawn.py check against one defect at a time in a built call."""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

_SCRIPT_PATH = Path(__file__).resolve().parent / "session_spawn.py"
_PARTS = {
    "background": "Goal: speed CI 10x. Parent: the Sentinel session. Shared folder `.teamwork/` holds no code. Stop at 90% usage.",
    "deepstack": "SCOPE (role): build one track.\nEXAMPLES (illustration only): a warm pool.\nZOOM-IN BLOCKER: none.",
    "state": "main at abc1234, verified by the parent.",
    "team": "Own branch ci10x/warm-pool. First proof: one warm run.",
    "limits": '"Do not touch the deploy workflow."',
    "done": "The warm run is measured and logged.",
}
_Mutation = Callable[[dict[str, object]], None]


def _built_call(tmp_path: Path, role: str) -> dict[str, object]:
    all_part_arguments: list[str] = []
    for each_name, each_text in _PARTS.items():
        part_path = tmp_path / f"{each_name}.txt"
        part_path.write_text(each_text, encoding="utf-8")
        all_part_arguments += [f"--{each_name}-file", str(part_path)]
    completed = subprocess.run(
        [
            sys.executable,
            str(_SCRIPT_PATH),
            "build",
            "--role",
            role,
            "--title",
            "CI 10x: warm pool proof",
            "--handle",
            "warm-pool",
            "--goal",
            "Prove a warm pool halves CI time.",
            "--model",
            "claude-opus-5-5",
            "--effort",
            "high",
            "--worker-md",
            str(tmp_path / "poteto-mode" / "worker.md"),
            "--cwd",
            str(tmp_path),
            *all_part_arguments,
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(completed.stdout)


def _set(key: str, value: object) -> _Mutation:
    return lambda call: call.__setitem__(key, value)


def _edit_prompt(edit: Callable[[list[str]], list[str]]) -> _Mutation:
    return lambda call: call.__setitem__(
        "prompt", "\n".join(edit(str(call["prompt"]).splitlines()))
    )


def _drop_lines_starting(prefix: str) -> _Mutation:
    return _edit_prompt(
        lambda all_lines: [each for each in all_lines if not each.startswith(prefix)]
    )


@pytest.mark.parametrize(
    ("role", "mutation", "expected_line"),
    [
        (
            "worker",
            _set("name", "Warm_Pool"),
            "name: 'Warm_Pool' must be 1 to 24 characters of [a-z0-9-]",
        ),
        (
            "worker",
            _set("name", "a" * 25),
            f"name: {'a' * 25!r} must be 1 to 24 characters of [a-z0-9-]",
        ),
        ("worker", _set("title", "t" * 60), "title: 60 characters; the limit is 59"),
        (
            "worker",
            _set("background", "b" * 79),
            "background: 79 characters; the minimum is 80",
        ),
        (
            "worker",
            _edit_prompt(lambda all_lines: ["Hello.", *all_lines[1:]]),
            "prompt: the first line must be `Read <absolute path>/worker.md before anything else.`",
        ),
        (
            "worker",
            _edit_prompt(
                lambda all_lines: [
                    "Read poteto/worker.md before anything else.",
                    *all_lines[1:],
                ]
            ),
            "prompt: the first line must be `Read <absolute path>/worker.md before anything else.`",
        ),
        ("worker", _drop_lines_starting("Goal: "), "prompt: no `Goal:` line"),
        (
            "worker",
            _drop_lines_starting("SCOPE (role):"),
            "prompt: no `SCOPE (role):` line",
        ),
        (
            "worker",
            _drop_lines_starting("EXAMPLES (illustration only):"),
            "prompt: no `EXAMPLES (illustration only):` line",
        ),
        (
            "worker",
            _drop_lines_starting("ZOOM-IN BLOCKER:"),
            "prompt: no `ZOOM-IN BLOCKER:` line",
        ),
        (
            "worker",
            _drop_lines_starting("Hard limits"),
            "prompt: no hard-limits part (`Hard limits, quoted word for word from the user:`)",
        ),
        (
            "worker",
            _drop_lines_starting("Done for the first turn"),
            "prompt: no done-for-first-turn part (`Done for the first turn:`)",
        ),
        (
            "worker",
            _set("use_worktree", False),
            "use_worktree: must be true for the worker role",
        ),
        (
            "orchestrator",
            _set("use_worktree", True),
            "use_worktree: must be false for the orchestrator role",
        ),
        ("orchestrator", _set("context", "fork"), "context: must be 'fresh'"),
        (
            "orchestrator",
            _set("cwd", "C:/elsewhere"),
            "keys: missing [], unexpected ['cwd']",
        ),
    ],
)
def test_check_names_each_defect(
    tmp_path: Path, role: str, mutation: _Mutation, expected_line: str
) -> None:
    call = _built_call(tmp_path, role)
    mutation(call)
    call_path = tmp_path / "call.json"
    call_path.write_text(json.dumps(call), encoding="utf-8")
    completed = subprocess.run(
        [sys.executable, str(_SCRIPT_PATH), "check", "--role", role, str(call_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 1
    assert completed.stderr.splitlines() == [expected_line]
