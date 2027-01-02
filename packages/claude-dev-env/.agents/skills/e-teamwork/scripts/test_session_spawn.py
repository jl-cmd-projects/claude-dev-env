"""Drive session_spawn.py check against one defect at a time in a built call."""

from __future__ import annotations

import json
import os
import re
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


def _built_call(
    tmp_path: Path,
    role: str,
    all_extra_parts: dict[str, str] | None = None,
    is_worker_md_passed: bool = True,
) -> dict[str, object]:
    all_part_arguments: list[str] = []
    for each_name, each_text in {**_PARTS, **(all_extra_parts or {})}.items():
        part_path = tmp_path / f"{each_name}.txt"
        part_path.write_text(each_text, encoding="utf-8")
        all_part_arguments += [f"--{each_name}-file", str(part_path)]
    if is_worker_md_passed:
        worker_md_path = tmp_path / "poteto-mode" / "worker.md"
        worker_md_path.parent.mkdir(exist_ok=True)
        worker_md_path.write_text("rules", encoding="utf-8")
        all_part_arguments += ["--worker-md", str(worker_md_path)]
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
            "--cwd",
            str(tmp_path),
            *all_part_arguments,
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(completed.stdout)


def _run_script(
    tmp_path: Path, command: str, call: dict[str, object], *all_options: str
) -> subprocess.CompletedProcess[str]:
    call_path = tmp_path / "call.json"
    call_path.write_text(json.dumps(call), encoding="utf-8")
    return subprocess.run(
        [sys.executable, str(_SCRIPT_PATH), command, *all_options, str(call_path)],
        capture_output=True,
        text=True,
        check=False,
    )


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


def _relative_teamwork_reads() -> _Mutation:
    return _edit_prompt(
        lambda all_lines: [
            re.sub(r"^(\d+\. `).*[\\/](\.teamwork)[\\/](.+`)$", r"\1\2/\3", each)
            for each in all_lines
        ]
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
            "prompt: the first line must be `Read <absolute path>/worker.md before anything else.` or the `Goal:` line",
        ),
        (
            "worker",
            _edit_prompt(
                lambda all_lines: [
                    "Read poteto/worker.md before anything else.",
                    *all_lines[1:],
                ]
            ),
            "prompt: the first line must be `Read <absolute path>/worker.md before anything else.` or the `Goal:` line",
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
            _drop_lines_starting("- **Hot paths:**"),
            "prompt: missing current Working principles block from _shared/prompt-principles/principles.md",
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
        (
            "worker",
            _relative_teamwork_reads(),
            (
                "prompt: read paths must be absolute (pass an absolute --cwd):"
                " ['.teamwork/request.md', '.teamwork/ENV_QUIRKS.md', '.teamwork/progress.md']"
            ),
        ),
        (
            "worker",
            _edit_prompt(
                lambda all_lines: [
                    "Read C:/nowhere/poteto-mode/worker.md before anything else.",
                    *all_lines[1:],
                ]
            ),
            "prompt: worker.md 'C:/nowhere/poteto-mode/worker.md' is not an existing file",
        ),
        ("worker", _set("wake_when_done", 1), "wake_when_done: must be bool, got int"),
        ("worker", _set("model", 123), "model: must be str, got int"),
        (
            "worker",
            _drop_lines_starting("Never call a question tool"),
            (
                "prompt: no no-question line in the hard-limits part (`Never call a question"
                " tool such as `AskUserQuestion`, and never call a title rename tool such as"
                " `mcp__ccd_session_mgmt__set_session_title`; make any choice you can undo,"
                " then report what you chose.`)"
            ),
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
    completed = _run_script(tmp_path, "check", call, "--role", role)
    assert completed.returncode == 1
    assert completed.stderr.splitlines() == [expected_line]


def test_check_reports_every_defect_in_one_run(tmp_path: Path) -> None:
    call = _built_call(tmp_path, "worker")
    call.update(title="", effort="extreme", name="BAD NAME")
    completed = _run_script(tmp_path, "check", call, "--role", "worker")
    assert completed.returncode == 1
    assert completed.stderr.splitlines() == [
        "title: must not be empty",
        "effort: 'extreme' must be one of low, medium, high, xhigh, max",
        "name: 'BAD NAME' must be 1 to 24 characters of [a-z0-9-]",
    ]


def test_build_without_worker_md_starts_the_brief_at_the_goal(tmp_path: Path) -> None:
    call = _built_call(tmp_path, "orchestrator", is_worker_md_passed=False)
    assert str(call["prompt"]).startswith("Goal: Prove a warm pool halves CI time.\n")
    completed = _run_script(tmp_path, "check", call, "--role", "orchestrator")
    assert completed.returncode == 0


def test_brief_prints_the_worker_line_first_when_the_prompt_starts_with_it(
    tmp_path: Path,
) -> None:
    call = _built_call(tmp_path, "worker")
    worker_line, rest_of_prompt = str(call["prompt"]).split("\n\n", 1)
    completed = _run_script(tmp_path, "brief", call)
    assert completed.returncode == 0
    assert completed.stdout == (
        f"{worker_line}\n\n{_PARTS['background']}\n\n{rest_of_prompt}\n"
    )


def test_brief_prints_the_background_first_when_the_prompt_has_no_worker_line(
    tmp_path: Path,
) -> None:
    call = _built_call(tmp_path, "worker", is_worker_md_passed=False)
    completed = _run_script(tmp_path, "brief", call)
    assert completed.returncode == 0
    assert completed.stdout == f"{_PARTS['background']}\n\n{call['prompt']}\n"


def test_build_numbers_extra_reads_without_gaps_for_blank_lines(
    tmp_path: Path,
) -> None:
    call = _built_call(tmp_path, "worker", {"reads": "C:/a.md\n\nC:/b.md\n"})
    all_lines = str(call["prompt"]).splitlines()
    assert "5. `C:/a.md`" in all_lines
    assert "6. `C:/b.md`" in all_lines


def _build_arguments(tmp_path: Path, all_extra_parts: dict[str, str]) -> list[str]:
    all_part_arguments: list[str] = []
    for each_name, each_text in {**_PARTS, **all_extra_parts}.items():
        part_path = tmp_path / f"{each_name}.txt"
        part_path.write_text(each_text, encoding="utf-8")
        all_part_arguments += [f"--{each_name}-file", str(part_path)]
    return [
        "build",
        "--role",
        "orchestrator",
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
        "--cwd",
        str(tmp_path),
        *all_part_arguments,
    ]


def _run_in_locale_code_page(
    all_arguments: list[str],
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, str(_SCRIPT_PATH), *all_arguments],
        capture_output=True,
        check=False,
        env={**os.environ, "PYTHONUTF8": "0", "PYTHONIOENCODING": "cp1252"},
    )


def test_a_call_with_an_em_dash_round_trips_through_build_out_check_and_brief(
    tmp_path: Path,
) -> None:
    limits_text = '"Do not touch the deploy workflow \u2014 ever."'
    call_path = tmp_path / "call.json"
    built = _run_in_locale_code_page(
        [*_build_arguments(tmp_path, {"limits": limits_text}), "--out", str(call_path)]
    )
    assert built.returncode == 0
    assert "\u2014".encode("utf-8") in call_path.read_bytes()
    checked = _run_in_locale_code_page(
        ["check", "--role", "orchestrator", str(call_path)]
    )
    assert checked.returncode == 0
    briefed = _run_in_locale_code_page(["brief", str(call_path)])
    assert briefed.returncode == 0
    assert limits_text in briefed.stdout.decode("utf-8")


def test_a_relative_reads_line_resolves_under_cwd(tmp_path: Path) -> None:
    built = subprocess.run(
        [
            sys.executable,
            str(_SCRIPT_PATH),
            *_build_arguments(tmp_path, {"reads": ".teamwork/notes.md"}),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert built.returncode == 0
    assert f"`{tmp_path / '.teamwork' / 'notes.md'}`" in json.loads(built.stdout)["prompt"]
