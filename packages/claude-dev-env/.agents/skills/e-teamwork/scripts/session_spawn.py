#!/usr/bin/env python3
"""Build and check the session-start call for an e-teamwork Orchestrator or Worker.

The Sentinel builds the Orchestrator's call. The Orchestrator builds each
Worker's call. Each passes the printed JSON to the host's session-start tool
unchanged::

    python session_spawn.py build --role worker --title "CI 10x: warm pool proof" \\
        --handle warm-pool --goal "Prove a warm session pool halves CI time." \\
        --model claude-opus-5-6 --effort high --worker-md C:/.../poteto-mode/worker.md \\
        --cwd C:/dev/repo --background-file bg.txt --deepstack-file ds.txt \\
        --state-file state.txt --team-file track.txt --limits-file limits.txt \\
        --done-file done.txt

    python session_spawn.py check --role worker call.json
    python session_spawn.py brief call.json

``--worker-md`` is optional. Without it the brief starts with the ``Goal:``
line. ``build`` runs ``check`` on its own output. It prints nothing but the
defects when one is found. ``check`` prints one line per defect and exits 1.
When no defect is found, it prints ``ok: <source>`` and exits 0. Defects and
the ok line go to stderr, so stdout holds only the JSON.

``build --out call.json`` writes the JSON to that path as UTF-8 whatever the
locale. ``build`` and ``brief`` write UTF-8 bytes to stdout. On the fallback
path, ``brief`` prints the brief for a background subagent. The brief holds the
``worker.md`` line when the ``prompt`` starts with one, then the ``background``
text, then the rest of the ``prompt``. A blank line follows each part.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path, PurePosixPath, PureWindowsPath

_PRINCIPLES_DIR = next(
    (
        str(each_root / "_shared" / "prompt-principles")
        for each_root in (
            *(Path(os.environ[each_key]) for each_key in ("CLAUDE_DEV_ENV_ROOT", "CLAUDE_CONFIG_DIR") if os.environ.get(each_key)),
            *Path(__file__).resolve().parents,
            Path.home() / ".claude",
        )
        if (each_root / "_shared" / "prompt-principles" / "prompt_principles.py").is_file()
    ),
    str(Path.home() / ".claude" / "_shared" / "prompt-principles"),
)
if _PRINCIPLES_DIR not in sys.path:
    sys.path.insert(0, _PRINCIPLES_DIR)

from prompt_principles import has_principles, load_principles

from session_spawn_constants.config.constants import (
    ALL_CALL_KEYS,
    ALL_CARRY_LINES_BY_ROLE,
    ALL_DEEPSTACK_LABELS,
    ALL_DONE_TAIL_LINES,
    ALL_EFFORTS,
    ALL_FIELD_TYPE_BY_KEY,
    ALL_FIXED_FIELDS,
    ALL_ROLES,
    ALL_TEAM_HEADING_BY_ROLE,
    ALL_TEAM_WORKFLOW_RELATIVE_PATH,
    ALL_TEAMWORK_READS,
    ALL_USE_WORKTREE_BY_ROLE,
    BRIEF_SEPARATOR,
    CARRY_HEADING,
    DEFECT_BACKGROUND,
    DEFECT_DEEPSTACK,
    DEFECT_DONE,
    DEFECT_EFFORT,
    DEFECT_EMPTY,
    DEFECT_EXIT_CODE,
    DEFECT_FIXED_FIELD,
    DEFECT_GOAL,
    DEFECT_HANDLE,
    DEFECT_KEYS,
    DEFECT_LIMITS,
    DEFECT_NO_QUESTION,
    DEFECT_RELATIVE_READS,
    DEFECT_TITLE,
    DEFECT_TYPE,
    DEFECT_WORKER_LINE,
    DEFECT_WORKER_MISSING,
    DEFECT_WORKING_PRINCIPLES,
    DEFECT_WORKTREE,
    DONE_HEADING,
    GOAL_LABEL,
    HANDLE_PATTERN,
    JSON_INDENT,
    LIMITS_HEADING,
    LINE_SEPARATOR,
    MAXIMUM_TITLE_CHARACTERS,
    MINIMUM_BACKGROUND_CHARACTERS,
    NO_QUESTION_LINE,
    PASS_EXIT_CODE,
    PASS_LINE_TEMPLATE,
    PROGRESS_FILENAME,
    READ_LINE_PATTERN,
    READS_HEADING,
    STATE_HEADING,
    STDIN_MARKER,
    TEAMWORK_FOLDER,
    TEXT_ENCODING,
    WORKER_RULES_LINE_PATTERN,
    WORKER_RULES_LINE_TEMPLATE,
)


def _read_part(path: str) -> str:
    return Path(path).read_text(encoding=TEXT_ENCODING).strip()


def _is_absolute(path: str) -> bool:
    return PureWindowsPath(path).is_absolute() or PurePosixPath(path).is_absolute()


def _absolute_read(read_path: str, working_directory: str) -> str:
    if _is_absolute(read_path):
        return read_path
    return str(Path(working_directory) / read_path)


def _write_text(text: str, out_path: str | None) -> None:
    payload = (text + "\n").encode(TEXT_ENCODING)
    if out_path:
        Path(out_path).write_bytes(payload)
        return
    sys.stdout.flush()
    sys.stdout.buffer.write(payload)
    sys.stdout.buffer.flush()


def _assemble_brief(arguments: argparse.Namespace) -> str:
    teamwork_folder = Path(arguments.cwd) / TEAMWORK_FOLDER
    progress_path = teamwork_folder / PROGRESS_FILENAME
    team_workflow_path = (
        Path(__file__).resolve().parent.parent.joinpath(*ALL_TEAM_WORKFLOW_RELATIVE_PATH)
    )
    all_reads = [str(team_workflow_path)]
    all_reads.extend(
        str(teamwork_folder / each_name) for each_name in ALL_TEAMWORK_READS
    )
    if arguments.reads_file:
        all_reads.extend(
            _absolute_read(each_line.strip(), arguments.cwd)
            for each_line in _read_part(arguments.reads_file).splitlines()
            if each_line.strip()
        )
    numbered_reads = LINE_SEPARATOR.join(
        f"{each_index}. `{each_read}`"
        for each_index, each_read in enumerate(all_reads, start=1)
    )
    carry_lines = LINE_SEPARATOR.join(
        each_line.format(
            script=Path(__file__).resolve().as_posix(), progress=progress_path
        )
        for each_line in ALL_CARRY_LINES_BY_ROLE[arguments.role]
    )
    done_lines = LINE_SEPARATOR.join([_read_part(arguments.done_file), *ALL_DONE_TAIL_LINES])
    all_worker_rules_lines = (
        [WORKER_RULES_LINE_TEMPLATE.format(path=arguments.worker_md)]
        if arguments.worker_md
        else []
    )
    all_parts = [
        *all_worker_rules_lines,
        GOAL_LABEL + arguments.goal.strip(),
        _read_part(arguments.deepstack_file),
        f"{READS_HEADING}\n{numbered_reads}",
        f"{STATE_HEADING}\n{_read_part(arguments.state_file)}",
        f"{ALL_TEAM_HEADING_BY_ROLE[arguments.role]}\n{_read_part(arguments.team_file)}",
        f"{CARRY_HEADING}\n{carry_lines}",
        f"{LIMITS_HEADING}\n{NO_QUESTION_LINE}\n{_read_part(arguments.limits_file)}",
        f"{DONE_HEADING}\n{done_lines}",
        load_principles(),
    ]
    return BRIEF_SEPARATOR.join(all_parts)


def build_call(arguments: argparse.Namespace) -> dict[str, object]:
    """Return the session-start arguments for one seat, in the tool's field order.

    Args:
        arguments: The parsed ``build`` command line.

    Returns:
        The session-start call as a dict, ready for JSON output.
    """
    return {
        "initiation": "user_asked",
        "title": arguments.title,
        "name": arguments.handle,
        "context": "fresh",
        "model": arguments.model,
        "effort": arguments.effort,
        "use_worktree": ALL_USE_WORKTREE_BY_ROLE[arguments.role],
        "wake_when_done": True,
        "background": _read_part(arguments.background_file),
        "prompt": _assemble_brief(arguments),
    }


def _relative_reads(all_lines: list[str]) -> list[str]:
    if READS_HEADING not in all_lines:
        return []
    all_relative_paths: list[str] = []
    for each_line in all_lines[all_lines.index(READS_HEADING) + 1 :]:
        read_match = re.fullmatch(READ_LINE_PATTERN, each_line)
        if read_match is None:
            break
        if not _is_absolute(read_match.group("path")):
            all_relative_paths.append(read_match.group("path"))
    return all_relative_paths


def _prompt_defects(prompt: str) -> list[str]:
    all_lines = prompt.splitlines()
    all_defects: list[str] = []
    first_line = all_lines[0] if all_lines else ""
    first_line_match = re.fullmatch(WORKER_RULES_LINE_PATTERN, first_line)
    if first_line_match is None:
        if not first_line.startswith(GOAL_LABEL):
            all_defects.append(DEFECT_WORKER_LINE)
    elif not _is_absolute(first_line_match.group("path")):
        all_defects.append(DEFECT_WORKER_LINE)
    elif not Path(first_line_match.group("path")).is_file():
        all_defects.append(
            DEFECT_WORKER_MISSING.format(path=first_line_match.group("path"))
        )
    all_relative_reads = _relative_reads(all_lines)
    if all_relative_reads:
        all_defects.append(DEFECT_RELATIVE_READS.format(paths=all_relative_reads))
    if not any(
        each_line.startswith(GOAL_LABEL) and each_line[len(GOAL_LABEL) :].strip()
        for each_line in all_lines
    ):
        all_defects.append(DEFECT_GOAL)
    for each_label in ALL_DEEPSTACK_LABELS:
        if not any(each_line.startswith(each_label) for each_line in all_lines):
            all_defects.append(DEFECT_DEEPSTACK.format(label=each_label))
    if LIMITS_HEADING not in all_lines:
        all_defects.append(DEFECT_LIMITS)
    if NO_QUESTION_LINE not in all_lines:
        all_defects.append(DEFECT_NO_QUESTION)
    if DONE_HEADING not in all_lines:
        all_defects.append(DEFECT_DONE)
    if not has_principles(prompt):
        all_defects.append(DEFECT_WORKING_PRINCIPLES)
    return all_defects


def check_call(all_call_fields: dict[str, object], role: str) -> list[str]:
    """Return one line per defect in a session-start call for the given role.

    A field that is missing, has the wrong type, or is empty skips only its own
    later checks, so one run lists every defect.

    Args:
        all_call_fields: The session-start call, keyed by field name.
        role: The seat the call is for, ``orchestrator`` or ``worker``.

    Returns:
        One defect line per problem found; empty when the call is sound.
    """
    all_defects: list[str] = []
    missing_keys = sorted(set(ALL_CALL_KEYS) - set(all_call_fields))
    unexpected_keys = sorted(set(all_call_fields) - set(ALL_CALL_KEYS))
    if missing_keys or unexpected_keys:
        all_defects.append(
            DEFECT_KEYS.format(missing=missing_keys, unexpected=unexpected_keys)
        )
    all_usable_keys: set[str] = set()
    for each_key, each_type in ALL_FIELD_TYPE_BY_KEY.items():
        if each_key not in all_call_fields:
            continue
        each_field = all_call_fields[each_key]
        if type(each_field) is not each_type:
            all_defects.append(
                DEFECT_TYPE.format(
                    key=each_key,
                    expected=each_type.__name__,
                    found_type=type(each_field).__name__,
                )
            )
        elif isinstance(each_field, str) and not each_field.strip():
            all_defects.append(DEFECT_EMPTY.format(key=each_key))
        else:
            all_usable_keys.add(each_key)
    for each_key, each_expected in ALL_FIXED_FIELDS:
        if each_key in all_usable_keys and all_call_fields[each_key] != each_expected:
            all_defects.append(
                DEFECT_FIXED_FIELD.format(key=each_key, expected=each_expected)
            )
    if "effort" in all_usable_keys and all_call_fields["effort"] not in ALL_EFFORTS:
        all_defects.append(DEFECT_EFFORT.format(value=all_call_fields["effort"]))
    handle = str(all_call_fields.get("name"))
    if "name" in all_usable_keys and re.fullmatch(HANDLE_PATTERN, handle) is None:
        all_defects.append(DEFECT_HANDLE.format(value=handle))
    title_length = len(str(all_call_fields.get("title")))
    if "title" in all_usable_keys and title_length > MAXIMUM_TITLE_CHARACTERS:
        all_defects.append(DEFECT_TITLE.format(length=title_length))
    background_length = len(str(all_call_fields.get("background")).strip())
    if (
        "background" in all_usable_keys
        and background_length < MINIMUM_BACKGROUND_CHARACTERS
    ):
        all_defects.append(DEFECT_BACKGROUND.format(length=background_length))
    expected_worktree = ALL_USE_WORKTREE_BY_ROLE[role]
    if "use_worktree" in all_usable_keys and all_call_fields["use_worktree"] is not expected_worktree:
        all_defects.append(
            DEFECT_WORKTREE.format(expected=str(expected_worktree).lower(), role=role)
        )
    if "prompt" in all_usable_keys:
        all_defects.extend(_prompt_defects(str(all_call_fields["prompt"])))
    return all_defects


def _report(all_defects: list[str], source: str) -> int:
    if all_defects:
        for each_defect in all_defects:
            print(each_defect, file=sys.stderr)
        return DEFECT_EXIT_CODE
    print(PASS_LINE_TEMPLATE.format(source=source), file=sys.stderr)
    return PASS_EXIT_CODE


def _run_build(arguments: argparse.Namespace) -> int:
    call = build_call(arguments)
    exit_code = _report(check_call(call, arguments.role), "built call")
    if exit_code != PASS_EXIT_CODE:
        return exit_code
    _write_text(
        json.dumps(call, indent=JSON_INDENT, ensure_ascii=False), arguments.out
    )
    return PASS_EXIT_CODE


def _load_call(call_json: str) -> dict[str, object]:
    if call_json == STDIN_MARKER:
        raw_text = sys.stdin.buffer.read().decode(TEXT_ENCODING)
    else:
        raw_text = Path(call_json).read_text(encoding=TEXT_ENCODING)
    loaded_call: dict[str, object] = json.loads(raw_text)
    return loaded_call


def _run_check(arguments: argparse.Namespace) -> int:
    return _report(
        check_call(_load_call(arguments.call_json), arguments.role),
        arguments.call_json,
    )


def _run_brief(arguments: argparse.Namespace) -> int:
    call = _load_call(arguments.call_json)
    background = str(call["background"])
    first_part, *all_later_parts = str(call["prompt"]).split(BRIEF_SEPARATOR, 1)
    if re.fullmatch(WORKER_RULES_LINE_PATTERN, first_part) is None:
        all_brief_parts = [background, str(call["prompt"])]
    else:
        all_brief_parts = [first_part, background, *all_later_parts]
    _write_text(BRIEF_SEPARATOR.join(all_brief_parts), None)
    return PASS_EXIT_CODE


def _parse_arguments(all_argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    all_subparsers = parser.add_subparsers(dest="command", required=True)
    build_parser = all_subparsers.add_parser(
        "build", help="Print the session-start JSON for one seat."
    )
    build_parser.add_argument("--role", choices=ALL_ROLES, required=True)
    build_parser.add_argument("--title", required=True)
    build_parser.add_argument("--handle", required=True)
    build_parser.add_argument("--goal", required=True)
    build_parser.add_argument("--model", required=True)
    build_parser.add_argument("--effort", choices=ALL_EFFORTS, required=True)
    build_parser.add_argument(
        "--worker-md",
        help="Absolute path of poteto-mode worker.md; leave out without the pstack plugin.",
    )
    build_parser.add_argument(
        "--cwd", required=True, help="Absolute working directory that holds .teamwork/."
    )
    for each_part in ("background", "deepstack", "state", "team", "limits", "done"):
        build_parser.add_argument(f"--{each_part}-file", required=True)
    build_parser.add_argument(
        "--reads-file",
        help="Extra files to read, one per line, after the fixed list; a relative line resolves under --cwd.",
    )
    build_parser.add_argument(
        "--out", help="Write the JSON to this path as UTF-8 instead of printing it."
    )
    check_parser = all_subparsers.add_parser(
        "check", help="List each defect in a session-start JSON."
    )
    check_parser.add_argument("--role", choices=ALL_ROLES, required=True)
    check_parser.add_argument("call_json", help="Path to the JSON, or - for stdin.")
    brief_parser = all_subparsers.add_parser(
        "brief",
        help="Print a background subagent's brief: worker.md line, background, prompt.",
    )
    brief_parser.add_argument("call_json", help="Path to the JSON, or - for stdin.")
    return parser.parse_args(all_argv)


_COMMAND_BY_NAME = {"build": _run_build, "check": _run_check, "brief": _run_brief}


def main(all_argv: list[str]) -> int:
    """Run the build, check, or brief command and return its exit code."""
    arguments = _parse_arguments(all_argv)
    return _COMMAND_BY_NAME[arguments.command](arguments)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
