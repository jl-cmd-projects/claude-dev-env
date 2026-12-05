from hooks_constants import verify_before_acting_constants as constants


def test_mutating_tool_and_mcp_names_are_classified() -> None:
    assert {"Write", "Edit"} <= constants.ALL_ALWAYS_MUTATING_TOOL_NAMES
    assert {"Bash", "PowerShell"} == constants.ALL_SHELL_TOOL_NAMES
    assert constants.MCP_ACTION_WORD_SPLIT_PATTERN.split("create_pull_request") == [
        "create",
        "pull",
        "request",
    ]
    assert "create" in constants.ALL_MCP_MUTATING_VERBS


def test_advisory_tools_are_scanned_as_mutating_calls() -> None:
    assert {"Agent", "Task"} == constants.ALL_ADVISORY_TOOL_NAMES
    assert constants.ALL_ADVISORY_TOOL_NAMES <= constants.ALL_ALWAYS_MUTATING_TOOL_NAMES


def test_hedge_pattern_matches_a_hedged_claim_only() -> None:
    assert constants.HEDGE_PATTERN.search("Perhaps the command writes a file.")
    assert constants.HEDGE_PATTERN.search("I might be mistaken.")
    assert constants.HEDGE_PATTERN.search("I checked the command output.") is None


def test_messages_carry_the_tool_name_and_no_thinking_text() -> None:
    for each_template in (constants.BLOCK_REASON_TEMPLATE, constants.ADVISORY_CONTEXT_TEMPLATE):
        assert "{tool_name}" in each_template
        assert each_template.count("{") == 1
        assert "hedge" not in each_template
    assert not hasattr(constants, "MAXIMUM_QUOTE_LENGTH")


def test_claim_sweep_runs_less_often_than_markers_expire() -> None:
    assert constants.CLAIM_SWEEP_INTERVAL_SECONDS < constants.CLAIM_MARKER_MAXIMUM_AGE_SECONDS
    assert constants.CLAIM_SWEEP_STAMP_NAME.startswith(".")
