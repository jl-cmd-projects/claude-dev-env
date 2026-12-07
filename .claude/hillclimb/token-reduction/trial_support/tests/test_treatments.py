"""Check the treatment dimensions: validation, argv per committed arm, config file and arm digest."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from trial_support.config.constants import ALL_KNOWN_BUILT_IN_TOOLS, EVAL_ROOT
from trial_support.definitions import Arm, Task, TrialRunFatal, load_arms, select_arm
from trial_support.launcher import (
    arm_launch_request,
    claude_words,
    launch_argv,
    session_launcher,
)
from trial_support.treatments import (
    TreatmentRefused,
    arm_digest,
    parse_built_in_tools,
    parse_mcp_servers,
    treatment_words,
    write_empty_mcp_config,
)

BASE_ARM = {
    "harness": "claude-code",
    "arm": "baseline",
    "model": "claude-fable-5-2",
    "reasoning_effort": "high",
    "extra_cli_arguments": [],
    "prompt_prefix": "",
    "setting_sources": None,
    "max_turns": 60,
}
SIX_TOOLS = ["Read", "Edit", "Write", "Glob", "Grep", "Bash"]
TASK = Task("task-1", "answer", "Find the budget.", {})
RUN_DIRECTORY = Path("<run-directory>")
BASELINE_CLAUDE_WORDS = [
    "/opt/bin/claude", "-p", "--model", "claude-fable-5-2", "--effort", "high", "--max-turns", "60",
    "--output-format", "stream-json", "--verbose", "--allowedTools", "Bash", "--permission-mode", "acceptEdits",
]
TOOLS_WORDS = ["--tools", "Read,Edit,Write,Glob,Grep,Bash"]


def _no_mcp_words(arm_name: str) -> list[str]:
    return ["--mcp-config", str(RUN_DIRECTORY / f"{arm_name}+task-1+t1.mcp-config.json"), "--strict-mcp-config"]


def _load(tmp_path: Path, *all_arms: dict[str, object]) -> list[Arm]:
    arms_path = tmp_path / "arms.json"
    arms_path.write_text(json.dumps({"arms": list(all_arms)}))
    return load_arms(arms_path)


def _committed_arm(arm_name: str) -> Arm:
    return select_arm(load_arms(EVAL_ROOT / "arms.json"), arm_name)


def _direct_argv(arm: Arm) -> list[str]:
    request = arm_launch_request(arm, TASK, "t1", Path("<workspace>"), RUN_DIRECTORY, 1800)
    return launch_argv(request, True, "/opt/bin/claude")


def test_known_tool_names_are_the_documented_constant_list() -> None:
    assert len(ALL_KNOWN_BUILT_IN_TOOLS) == 39
    assert set(SIX_TOOLS) | {"PowerShell", "Task", "Skill", "ToolSearch", "WebFetch", "WebSearch"} <= ALL_KNOWN_BUILT_IN_TOOLS
    assert "TodoWrite" not in ALL_KNOWN_BUILT_IN_TOOLS


def test_missing_and_null_treatments_resolve_to_the_harness_default(tmp_path: Path) -> None:
    explicit = {**BASE_ARM, "arm": "explicit", "built_in_tools": None, "mcp_servers": "default"}
    implicit, stated = _load(tmp_path, BASE_ARM, explicit)
    assert (implicit.built_in_tools, implicit.mcp_servers) == (None, "default")
    assert (stated.built_in_tools, stated.mcp_servers) == (None, "default")


@pytest.mark.parametrize(
    ("treatment", "expected_text"),
    [
        ({"built_in_tools": ["Read", "bash"]}, r"unknown tools \['bash'\]"),
        ({"built_in_tools": ["Read", "mcp__drive__search"]}, "unknown tools"),
        ({"built_in_tools": ["Agent"]}, "unknown tools"),
        ({"built_in_tools": ["TodoWrite"]}, "unknown tools"),
        ({"built_in_tools": []}, "nonempty list"),
        ({"built_in_tools": "Read,Bash"}, "nonempty list"),
        ({"built_in_tools": ["Read", 1]}, "nonempty list"),
        ({"built_in_tools": ["Read", "Read"]}, "twice"),
        ({"mcp_servers": None}, "mcp_servers must be one of"),
        ({"mcp_servers": "None"}, "mcp_servers must be one of"),
        ({"mcp_servers": ""}, "mcp_servers must be one of"),
        ({"mcp_servers": ["none"]}, "mcp_servers must be one of"),
        ({"mcp_servers": {"mcpServers": {}}}, "mcp_servers must be one of"),
        ({"mcp_server": "none"}, "plus optional"),
    ],
)
def test_malformed_treatments_are_refused(tmp_path: Path, treatment: dict[str, object], expected_text: str) -> None:
    with pytest.raises(TrialRunFatal, match=expected_text):
        _load(tmp_path, BASE_ARM, {**BASE_ARM, "arm": "treated", **treatment})


def test_committed_treatment_arms_change_one_or_two_factors_from_baseline() -> None:
    baseline = _committed_arm("baseline")
    all_expected = {
        "reduced-tool-schema": (tuple(SIX_TOOLS), "default"),
        "no-mcp-servers": (None, "none"),
        "reduced-tools-no-mcp": (tuple(SIX_TOOLS), "none"),
    }
    for each_name, each_treatment in all_expected.items():
        each_arm = _committed_arm(each_name)
        assert (each_arm.built_in_tools, each_arm.mcp_servers) == each_treatment
        assert each_arm.__dict__ | {"arm": "baseline", "built_in_tools": None, "mcp_servers": "default"} == baseline.__dict__


def test_baseline_argv_is_byte_identical_to_the_recorded_one() -> None:
    assert _direct_argv(_committed_arm("baseline")) == BASELINE_CLAUDE_WORDS


@pytest.mark.parametrize(
    ("arm_name", "all_treatment_words"),
    [
        ("reduced-tool-schema", TOOLS_WORDS),
        ("no-mcp-servers", _no_mcp_words("no-mcp-servers")),
        ("reduced-tools-no-mcp", TOOLS_WORDS + _no_mcp_words("reduced-tools-no-mcp")),
    ],
)
def test_treatment_arm_argv_appends_only_its_treatment_words(arm_name: str, all_treatment_words: list[str]) -> None:
    assert _direct_argv(_committed_arm(arm_name)) == BASELINE_CLAUDE_WORDS + all_treatment_words


def test_extra_words_follow_the_treatment_words(tmp_path: Path) -> None:
    treated = {**BASE_ARM, "arm": "treated", "built_in_tools": ["Bash"], "extra_cli_arguments": ["--add-dir", "notes"]}
    _, arm = _load(tmp_path, BASE_ARM, treated)
    assert claude_words(arm_launch_request(arm, TASK, "t2", tmp_path, tmp_path, 60))[-4:] == ["--tools", "Bash", "--add-dir", "notes"]


def test_launcher_writes_the_empty_mcp_config_before_the_session_starts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    all_seen_configs: list[bytes] = []

    def record_call(all_words: list[str], working_directory: Path, capture_file: object, timeout_seconds: int, input_bytes: bytes) -> int:
        all_seen_configs.append(Path(all_words[all_words.index("--mcp-config") + 1]).read_bytes())
        return 0

    monkeypatch.setenv("CLAUDE_CODE_DISABLE_AUTO_MEMORY", "unset-by-test")
    launcher = session_launcher(is_direct=False)
    monkeypatch.setattr(sys.modules["session_eval_support.session"], "run_until_timeout", record_call)
    request = arm_launch_request(_committed_arm("no-mcp-servers"), TASK, "t1", tmp_path, tmp_path, 60)
    assert launcher(request).exit_code == 0
    assert all_seen_configs == [b'{"mcpServers": {}}\n']
    assert request.mcp_config_path == tmp_path / "no-mcp-servers+task-1+t1.mcp-config.json"


def test_default_arm_writes_no_mcp_config(tmp_path: Path) -> None:
    request = arm_launch_request(_committed_arm("reduced-tool-schema"), TASK, "t1", tmp_path, tmp_path, 60)
    assert request.mcp_config_path is None and list(tmp_path.iterdir()) == []


def test_arm_digest_is_stable_and_covers_every_resolved_field(tmp_path: Path) -> None:
    assert arm_digest(_committed_arm("baseline")) == "53ab9be6d6aa"
    implicit, explicit = _load(tmp_path, BASE_ARM, {**BASE_ARM, "arm": "twin", "built_in_tools": None, "mcp_servers": "default"})
    assert arm_digest(implicit) == arm_digest(Arm("claude-code", "baseline", "claude-fable-5-2", "high", (), "", None, 60))
    assert arm_digest(implicit) == "53ab9be6d6aa" and arm_digest(explicit) != arm_digest(implicit)
    all_digests = {arm_digest(each_arm) for each_arm in load_arms(EVAL_ROOT / "arms.json")}
    assert len(all_digests) == 20 and all(len(each) == 12 and int(each, 16) >= 0 for each in all_digests)


def test_parsers_read_one_arm_object_directly() -> None:
    assert parse_built_in_tools({}) is None and parse_built_in_tools({"built_in_tools": ["Grep", "Bash"]}) == ("Grep", "Bash")
    assert parse_mcp_servers({}) == "default" and parse_mcp_servers({"mcp_servers": "none"}) == "none"
    with pytest.raises(TreatmentRefused, match="unknown tools"):
        parse_built_in_tools({"built_in_tools": ["Grepp"]})
    with pytest.raises(TreatmentRefused, match="mcp_servers"):
        parse_mcp_servers({"mcp_servers": "off"})


def test_treatment_words_and_config_file(tmp_path: Path) -> None:
    config_path = tmp_path / "a-t1.mcp-config.json"
    assert treatment_words(None, None) == []
    assert treatment_words(("Read",), config_path) == ["--tools", "Read", "--mcp-config", str(config_path), "--strict-mcp-config"]
    write_empty_mcp_config(None)
    assert list(tmp_path.iterdir()) == []
    write_empty_mcp_config(config_path)
    assert config_path.read_bytes() == b'{"mcpServers": {}}\n' and json.loads(config_path.read_bytes()) == {"mcpServers": {}}
