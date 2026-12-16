from hooks_constants.open_tasks_stop_gate_constants import REWORKED_REPLY_INSTRUCTION


def test_reworked_reply_instruction_should_ask_for_the_corrected_lines_and_no_second_copy() -> None:
    assert "do not send it again" in REWORKED_REPLY_INSTRUCTION
    assert REWORKED_REPLY_INSTRUCTION.endswith("only the corrected lines and end the turn.")
