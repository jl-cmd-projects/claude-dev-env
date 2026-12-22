from hooks_constants import pr_lifecycle_skill_gate_constants as constants


def test_gate_denies_before_a_tool_call_in_both_shells() -> None:
    assert constants.HOOK_EVENT_NAME == "PreToolUse"
    assert constants.DENY_DECISION == "deny"
    assert constants.SHELL_TOOL_NAMES == {"Bash", "PowerShell"}


def test_gate_name_should_read_as_a_noun_phrase_in_the_fault_reason() -> None:
    assert constants.GATE_NAME == "pull request lifecycle"
