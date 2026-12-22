from hooks_constants.open_tasks_stop_gate_constants import REWORKED_REPLY_INSTRUCTION


def test_reworked_reply_instruction_should_leave_the_read_reply_and_set_a_rule_for_the_next() -> None:
    assert "leave it as it is" in REWORKED_REPLY_INSTRUCTION
    assert REWORKED_REPLY_INSTRUCTION.endswith("apply this rule in your next reply.")
