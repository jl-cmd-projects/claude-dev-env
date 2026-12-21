"""Tests for the unattended adapter: the instruction source, the opt-in, the detector, and the launch profile."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

import pytest

SCRIPTS_DIRECTORY = Path(__file__).resolve().parent
if str(SCRIPTS_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIRECTORY))

from unattended_adapter import (
    OptIn,
    adapter_batching_paragraph,
    empty_mcp_config_text,
    has_print_flag,
    instruction_source_path,
    is_adapter_active,
    is_ci_job,
    is_unattended_session,
    launch_profile_arguments,
    load_instruction_source,
    opt_in_file_path,
    profile_settings,
    read_opt_in,
)

RECORDED_BATCHING_PARAGRAPH = (
    "Plan every search and read first, issue them together as parallel tool calls in one response, "
    "do not re-run a search to double-check, answer once the evidence supports it."
)

PRINT_RUN_ARGUMENTS = [
    "claude.exe",
    "-p",
    "--settings",
    "probe.json",
    "--max-turns",
    "1",
    "--model",
    "claude-haiku-4-5",
    "Reply ok.",
]
TERMINAL_ARGUMENTS = ["claude.exe", "--settings", "probe.json"]
DESKTOP_ARGUMENTS = [
    "claude.exe",
    "--output-format",
    "stream-json",
    "--verbose",
    "--input-format",
    "stream-json",
    "--setting-sources=user,project,local",
    "--permission-mode=bypassPermissions",
    "--resume=session",
]

INHERITED_PRINT_ENVIRONMENT = {
    "CLAUDE_CODE_SESSION_ATTENDED": "1",
    "CLAUDE_CODE_ENTRYPOINT": "claude-desktop",
    "CLAUDE_CODE_CHILD_SESSION": "1",
    "CLAUDE_PID": "42764",
}
COLD_PRINT_ENVIRONMENT = {
    "CLAUDE_CODE_SESSION_ATTENDED": "0",
    "CLAUDE_CODE_ENTRYPOINT": "sdk-cli",
    "CLAUDE_CODE_CHILD_SESSION": "1",
    "CLAUDE_PID": "42516",
}
INTERACTIVE_TERMINAL_ENVIRONMENT = {
    "CLAUDE_CODE_SESSION_ATTENDED": "1",
    "CLAUDE_CODE_ENTRYPOINT": "cli",
    "CLAUDE_CODE_CHILD_SESSION": "1",
    "CLAUDE_PID": "25800",
}
INTERACTIVE_DESKTOP_ENVIRONMENT = {
    "CLAUDE_CODE_SESSION_ATTENDED": "1",
    "CLAUDE_CODE_ENTRYPOINT": "claude-desktop",
    "CLAUDE_CODE_CHILD_SESSION": "1",
    "CLAUDE_PID": "32232",
}

SECURITY_REVIEW_ARGUMENTS = [
    "claude",
    "-p",
    "--model",
    "claude-opus-5-5",
    "--effort",
    "low",
    "--restricted",
    "--tools",
    "Read,Glob,Grep,Bash,Task,LS",
    "--permission-mode",
    "dontAsk",
    "--mcp-config",
    '{"mcpServers":{}}',
    "--strict-mcp-config",
    "--output-format",
    "json",
    "--json-schema",
    "schema.json",
    "Review the diff.",
]
TRIAL_ARGUMENTS = [
    "claude",
    "-p",
    "--model",
    "claude-sonnet-5-5",
    "--effort",
    "medium",
    "--max-turns",
    "60",
    "--allowedTools",
    "Bash",
    "--permission-mode",
    "acceptEdits",
    "--output-format",
    "stream-json",
    "--verbose",
    "Fix the bug.",
]


def _arguments_reader(
    all_arguments: Sequence[str] | None,
) -> Callable[[int], list[str] | None]:
    def read(process_identifier: int) -> list[str] | None:
        return None if all_arguments is None else list(all_arguments)

    return read


def _write_opt_in(directory: Path, all_fields: Mapping[str, object]) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    opt_in_path = directory / "unattended-adapter.json"
    opt_in_path.write_text(json.dumps(all_fields), encoding="utf-8")
    return opt_in_path


def test_instruction_source_holds_the_batching_paragraph_of_the_measured_arm() -> None:
    source = load_instruction_source()

    assert source.batching_paragraph == RECORDED_BATCHING_PARAGRAPH
    assert source.all_skipped_part_ids == (
        "open_tasks_stop_gate",
        "user_claude_md",
        "user_rules",
        "session_start_notes",
    )
    assert source.all_pruned_built_in_tools == (
        "Read",
        "Edit",
        "Write",
        "Glob",
        "Grep",
        "Bash",
    )


@pytest.mark.parametrize(
    ("environment", "process_arguments", "expected"),
    [
        (INHERITED_PRINT_ENVIRONMENT, PRINT_RUN_ARGUMENTS, True),
        (COLD_PRINT_ENVIRONMENT, PRINT_RUN_ARGUMENTS, True),
        (INTERACTIVE_TERMINAL_ENVIRONMENT, TERMINAL_ARGUMENTS, False),
        (INTERACTIVE_DESKTOP_ENVIRONMENT, DESKTOP_ARGUMENTS, False),
        (COLD_PRINT_ENVIRONMENT, None, True),
        (INHERITED_PRINT_ENVIRONMENT, None, False),
        ({}, None, False),
    ],
    ids=[
        "print-run-from-attended-desktop",
        "print-run-cold",
        "interactive-terminal",
        "interactive-desktop",
        "cold-with-unreadable-process",
        "inherited-with-unreadable-process",
        "no-signals",
    ],
)
def test_detector_reads_each_recorded_session_kind(
    environment: Mapping[str, str],
    process_arguments: Sequence[str] | None,
    expected: bool,
) -> None:
    assert (
        is_unattended_session(environment, _arguments_reader(process_arguments))
        is expected
    )


@pytest.mark.parametrize(
    ("all_arguments", "expected"),
    [
        (["claude", "-p", "hello"], True),
        (["claude", "--print", "hello"], True),
        (["claude", "hello"], False),
        (["claude", "--", "-p"], False),
        (["-p"], False),
        ([], False),
    ],
)
def test_print_flag_counts_only_before_the_end_of_options(
    all_arguments: list[str], expected: bool
) -> None:
    assert has_print_flag(all_arguments) is expected


def test_opt_in_file_path_prefers_the_named_file_then_the_configured_root_then_home(
    tmp_path: Path,
) -> None:
    home_directory = tmp_path / "home"
    configured_root = tmp_path / "configured"
    explicit_file = tmp_path / "elsewhere" / "opt-in.json"

    assert (
        opt_in_file_path({}, home_directory)
        == home_directory / ".claude" / "unattended-adapter.json"
    )
    assert opt_in_file_path(
        {"CLAUDE_CONFIG_DIR": str(configured_root)}, home_directory
    ) == (configured_root / "unattended-adapter.json")
    assert (
        opt_in_file_path(
            {
                "CLAUDE_CONFIG_DIR": str(configured_root),
                "CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE": str(explicit_file),
            },
            home_directory,
        )
        == explicit_file
    )


@pytest.mark.parametrize(
    ("file_text", "expected"),
    [
        (None, OptIn(False, False, False, False)),
        ("not json", OptIn(False, False, False, False)),
        ('["enabled"]', OptIn(False, False, False, False)),
        ('{"enabled": "yes"}', OptIn(False, False, False, False)),
        ('{"enabled": true}', OptIn(True, False, False, False)),
        (
            '{"enabled": true, "prune_tools_and_mcp": true, "exempt_ci_jobs": true, "send_batching_paragraph": true}',
            OptIn(True, True, True, True),
        ),
    ],
    ids=[
        "missing",
        "unreadable",
        "not-an-object",
        "not-a-boolean",
        "enabled-only",
        "every-switch",
    ],
)
def test_opt_in_turns_on_only_for_a_literal_true(
    tmp_path: Path, file_text: str | None, expected: OptIn
) -> None:
    opt_in_path = tmp_path / "unattended-adapter.json"
    if file_text is not None:
        opt_in_path.write_text(file_text, encoding="utf-8")

    assert read_opt_in(opt_in_path) == expected


def test_adapter_stays_off_in_a_print_run_without_the_opt_in(tmp_path: Path) -> None:
    environment = {
        **COLD_PRINT_ENVIRONMENT,
        "CLAUDE_CONFIG_DIR": str(tmp_path / "fresh-install"),
    }

    assert (
        is_adapter_active(environment, tmp_path, _arguments_reader(PRINT_RUN_ARGUMENTS))
        is False
    )


def test_adapter_turns_on_in_a_print_run_with_the_opt_in(tmp_path: Path) -> None:
    _write_opt_in(tmp_path / "test-home", {"enabled": True})
    environment = {
        **INHERITED_PRINT_ENVIRONMENT,
        "CLAUDE_CONFIG_DIR": str(tmp_path / "test-home"),
    }

    assert (
        is_adapter_active(environment, tmp_path, _arguments_reader(PRINT_RUN_ARGUMENTS))
        is True
    )


def test_adapter_stays_off_in_an_interactive_session_with_the_opt_in(
    tmp_path: Path,
) -> None:
    _write_opt_in(tmp_path / "test-home", {"enabled": True})
    environment = {
        **INTERACTIVE_DESKTOP_ENVIRONMENT,
        "CLAUDE_CONFIG_DIR": str(tmp_path / "test-home"),
    }

    assert (
        is_adapter_active(environment, tmp_path, _arguments_reader(DESKTOP_ARGUMENTS))
        is False
    )


@pytest.mark.parametrize(("exempt_ci_jobs", "expected"), [(False, True), (True, False)])
def test_ci_exemption_leaves_a_github_actions_job_alone_only_when_switched_on(
    tmp_path: Path, exempt_ci_jobs: bool, expected: bool
) -> None:
    _write_opt_in(
        tmp_path / "test-home", {"enabled": True, "exempt_ci_jobs": exempt_ci_jobs}
    )
    environment = {
        **COLD_PRINT_ENVIRONMENT,
        "CLAUDE_CONFIG_DIR": str(tmp_path / "test-home"),
        "GITHUB_ACTIONS": "true",
    }

    assert (
        is_adapter_active(environment, tmp_path, _arguments_reader(PRINT_RUN_ARGUMENTS))
        is expected
    )


def _profile_for(
    all_argv: Sequence[str], opt_in: OptIn, environment: Mapping[str, str] | None = None
) -> list[str]:
    return launch_profile_arguments(
        all_argv, opt_in, environment or {}, Path("profile.json"), Path("mcp.json")
    )


@pytest.mark.parametrize(
    "opt_in",
    [OptIn(True, False, False, False), OptIn(True, True, False, False)],
    ids=["profile-on", "pruning-on"],
)
def test_security_review_argv_passes_the_broker_byte_identical(opt_in: OptIn) -> None:
    assert _profile_for(SECURITY_REVIEW_ARGUMENTS, opt_in) == SECURITY_REVIEW_ARGUMENTS


def test_profile_without_the_opt_in_adds_the_settings_file_and_prunes_nothing() -> None:
    assert _profile_for(TRIAL_ARGUMENTS, OptIn(False, True, False, False)) == [
        "claude",
        "--settings",
        "profile.json",
        *TRIAL_ARGUMENTS[1:],
    ]


def test_profile_adds_the_settings_file_to_a_print_trial() -> None:
    assert _profile_for(TRIAL_ARGUMENTS, OptIn(True, False, False, False)) == [
        "claude",
        "--settings",
        "profile.json",
        *TRIAL_ARGUMENTS[1:],
    ]


def test_pruning_adds_the_six_built_in_tools_beside_a_child_permission_list() -> None:
    assert _profile_for(TRIAL_ARGUMENTS, OptIn(True, True, False, False)) == [
        "claude",
        "--tools",
        "Read,Edit,Write,Glob,Grep,Bash",
        "--mcp-config",
        "mcp.json",
        "--strict-mcp-config",
        "--settings",
        "profile.json",
        *TRIAL_ARGUMENTS[1:],
    ]


@pytest.mark.parametrize("tools_words", [["--tools", "Read"], ["--tools=Read"]], ids=["separate-value", "joined-value"])
def test_pruning_adds_no_tools_flag_beside_the_child_tools_flag(tools_words: list[str]) -> None:
    all_argv = ["claude", "-p", *tools_words, "hello"]

    assert _profile_for(all_argv, OptIn(True, True, False, False)) == [
        "claude",
        "--mcp-config",
        "mcp.json",
        "--strict-mcp-config",
        "--settings",
        "profile.json",
        *all_argv[1:],
    ]


ADVISOR_REVIEW_ARGUMENTS = [
    "claude",
    "-p",
    "Review the docs.",
    "--advisor",
    "opus",
    "--plugin-dir",
    "wrapper",
    "--setting-sources",
    "project",
    "--strict-mcp-config",
    "--allowedTools",
    "Read,Glob,Grep,Skill,Agent,SendMessage,Write,Edit",
    "--permission-mode",
    "dontAsk",
    "--output-format",
    "stream-json",
    "--verbose",
]


def test_pruning_keeps_every_tool_the_advisor_review_command_allows() -> None:
    assert _profile_for(ADVISOR_REVIEW_ARGUMENTS, OptIn(True, True, False, False)) == [
        "claude",
        "--tools",
        "Read,Edit,Write,Glob,Grep,Bash,Skill,Agent,SendMessage",
        "--settings",
        "profile.json",
        *ADVISOR_REVIEW_ARGUMENTS[1:],
    ]


@pytest.mark.parametrize(
    "permission_words",
    [
        ["--allowedTools", "Bash(git:*)", "Bash", "mcp__drive__search"],
        ["--allowed-tools=Bash(git:*),Read"],
        ["--disallowedTools", "Skill", "Agent"],
    ],
    ids=["pattern-and-mcp-names", "joined-value", "disallowed-list"],
)
def test_pruning_adds_only_the_six_tools_for_these_permission_lists(permission_words: list[str]) -> None:
    all_argv = ["claude", "-p", "hello", *permission_words, "--permission-mode", "dontAsk"]

    assert _profile_for(all_argv, OptIn(True, True, False, False))[:3] == [
        "claude",
        "--tools",
        "Read,Edit,Write,Glob,Grep,Bash",
    ]


@pytest.mark.parametrize(
    "allowed_words",
    [
        ["Bash(git diff:*)"],
        ["Bash(git diff:*),Read"],
        ["Bash(git log:*)", "Bash(git diff:*)", "Read"],
        ["Bash(git"],
        ["Bash(git", "diff:*)"],
    ],
    ids=["spaced-pattern", "spaced-pattern-then-read", "two-spaced-patterns", "unclosed-pattern", "pattern-split-across-words"],
)
def test_pruning_reads_a_spaced_pattern_as_its_tool_name_only(allowed_words: list[str]) -> None:
    all_argv = ["claude", "-p", "hello", "--allowedTools", *allowed_words, "--verbose"]

    assert _profile_for(all_argv, OptIn(True, True, False, False))[:3] == [
        "claude",
        "--tools",
        "Read,Edit,Write,Glob,Grep,Bash",
    ]


def test_pruning_reads_space_separated_values_of_one_allowed_tools_flag() -> None:
    all_argv = ["claude", "-p", "hello", "--allowedTools", "Skill", "Agent SendMessage", "--verbose"]

    assert _profile_for(all_argv, OptIn(True, True, False, False))[:3] == [
        "claude",
        "--tools",
        "Read,Edit,Write,Glob,Grep,Bash,Skill,Agent,SendMessage",
    ]


@pytest.mark.parametrize(
    "permission_words",
    [
        ["--permission-mode", "bypassPermissions"],
        ["--permission-mode=bypassPermissions"],
        ["--permission-mode", "auto"],
        ["--permission-mode=auto"],
        ["--dangerously-skip-permissions"],
        ["--permission-mode", "dontAsk", "--permission-mode", "auto"],
    ],
    ids=["bypass", "bypass-joined", "auto", "auto-joined", "skip-permissions", "last-mode-wins"],
)
def test_pruning_adds_no_tools_flag_to_a_child_that_asks_for_every_tool(permission_words: list[str]) -> None:
    all_argv = ["claude", "-p", "--output-format", "json", *permission_words, "hello"]

    assert _profile_for(all_argv, OptIn(True, True, False, False)) == [
        "claude",
        "--mcp-config",
        "mcp.json",
        "--strict-mcp-config",
        "--settings",
        "profile.json",
        *all_argv[1:],
    ]


@pytest.mark.parametrize(
    "permission_words",
    [
        ["--permission-mode", "bypassPermissions"],
        ["--dangerously-skip-permissions"],
    ],
    ids=["bypass", "skip-permissions"],
)
def test_pruning_keeps_the_union_rule_for_a_child_that_asks_for_every_tool_and_allows_tools(
    permission_words: list[str],
) -> None:
    all_argv = ["claude", "-p", "hello", *permission_words, "--allowedTools", "Bash"]

    assert _profile_for(all_argv, OptIn(True, True, False, False))[:3] == [
        "claude",
        "--tools",
        "Read,Edit,Write,Glob,Grep,Bash",
    ]


@pytest.mark.parametrize("permission_mode", ["default", "acceptEdits", "dontAsk", "plan"])
def test_pruning_adds_the_six_tools_to_a_child_in_a_mode_that_asks_before_tools(permission_mode: str) -> None:
    all_argv = ["claude", "-p", "--permission-mode", permission_mode, "hello"]

    assert _profile_for(all_argv, OptIn(True, True, False, False))[:3] == [
        "claude",
        "--tools",
        "Read,Edit,Write,Glob,Grep,Bash",
    ]


def test_pruning_adds_the_six_built_in_tools_to_a_child_with_no_tool_flag() -> None:
    all_argv = ["claude", "-p", "hello"]

    assert _profile_for(all_argv, OptIn(True, True, False, False)) == [
        "claude",
        "--tools",
        "Read,Edit,Write,Glob,Grep,Bash",
        "--mcp-config",
        "mcp.json",
        "--strict-mcp-config",
        "--settings",
        "profile.json",
        "-p",
        "hello",
    ]


@pytest.mark.parametrize(
    "all_argv",
    [
        ["claude", "hello"],
        ["codex", "exec", "-p", "hello"],
        ["claude", "-p", "--settings", "mine.json", "hello"],
        ["claude", "-p", "--settings=mine.json", "hello"],
        ["claude", "-p", "--bare", "hello"],
        ["claude", "--", "-p"],
        [],
    ],
    ids=[
        "interactive",
        "codex",
        "own-settings",
        "own-settings-equals",
        "bare",
        "print-after-separator",
        "empty",
    ],
)
def test_profile_leaves_every_other_command_byte_identical(all_argv: list[str]) -> None:
    assert _profile_for(all_argv, OptIn(True, True, False, False)) == all_argv


def test_profile_skips_a_github_actions_job_when_the_exemption_is_on() -> None:
    assert (
        _profile_for(
            TRIAL_ARGUMENTS, OptIn(True, True, True, False), {"GITHUB_ACTIONS": "true"}
        )
        == TRIAL_ARGUMENTS
    )
    assert (
        _profile_for(
            TRIAL_ARGUMENTS, OptIn(True, False, False, False), {"GITHUB_ACTIONS": "true"}
        )
        != TRIAL_ARGUMENTS
    )


def test_profile_settings_exclude_the_user_claude_md_and_rules_as_written_and_as_linked(
    tmp_path: Path,
) -> None:
    live_home = tmp_path / "live"
    (live_home / "rules").mkdir(parents=True)
    (live_home / "CLAUDE.md").write_text("@../AGENTS.md\n", encoding="utf-8")
    account_home = tmp_path / "account"
    account_home.mkdir()
    opt_in_path = tmp_path / "live" / "unattended-adapter.json"
    try:
        (account_home / "rules").symlink_to(
            live_home / "rules", target_is_directory=True
        )
    except OSError:
        pytest.skip("this host cannot create a directory link")

    settings = profile_settings(account_home, opt_in_path, OptIn(True, False, False, False))

    as_written = account_home.as_posix()
    as_linked = (live_home / "rules").resolve().as_posix()
    assert settings["claudeMdExcludes"] == [
        f"{as_written}/CLAUDE.md",
        f"{as_written}/rules/**",
        f"{as_linked}/**",
    ]
    assert settings["env"] == {
        "CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE": str(opt_in_path)
    }


@pytest.mark.parametrize(
    ("all_fields", "expected"),
    [({"enabled": True}, None), ({"enabled": True, "send_batching_paragraph": True}, RECORDED_BATCHING_PARAGRAPH)],
    ids=["switch-off", "switch-on"],
)
def test_batching_paragraph_has_its_own_switch_off_by_default(
    tmp_path: Path, all_fields: dict[str, object], expected: str | None
) -> None:
    opt_in_path = _write_opt_in(tmp_path, all_fields)

    assert adapter_batching_paragraph({"CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE": str(opt_in_path)}, tmp_path) == expected


@pytest.mark.parametrize(
    ("environment", "expected"),
    [({"GITHUB_ACTIONS": "true"}, True), ({"GITHUB_ACTIONS": "false"}, False), ({}, False)],
)
def test_ci_job_reads_the_github_actions_variable(environment: dict[str, str], expected: bool) -> None:
    assert is_ci_job(environment) is expected


def test_empty_mcp_config_text_lists_no_servers() -> None:
    assert json.loads(empty_mcp_config_text()) == {"mcpServers": {}}


def test_instruction_source_path_names_the_json_file_beside_the_scripts_directory() -> None:
    source_path = instruction_source_path()

    assert source_path == SCRIPTS_DIRECTORY.parent / "unattended.json"
    assert source_path.is_file()
