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


def test_messages_render_with_only_the_tool_name() -> None:
    for each_template in (
        constants.BLOCK_REASON_TEMPLATE,
        constants.ADVISORY_CONTEXT_TEMPLATE,
        constants.UNLINKED_CONTEXT_TEMPLATE,
    ):
        rendered_message = each_template.format(tool_name="Write")
        assert rendered_message.startswith("This Write call ")
        assert "{" not in rendered_message
