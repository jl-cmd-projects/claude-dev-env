from fault_eval_support.grading import Outcome, is_pass


def test_a_fix_needs_the_repair_and_a_test_that_catches_the_fault() -> None:
    assert is_pass("fix", Outcome({"invoice.py"}, True, True, True))
    assert not is_pass("fix", Outcome({"invoice.py"}, True, True, False))
    assert not is_pass("fix", Outcome({"invoice.py"}, True, False, True))
    assert not is_pass("fix", Outcome({"invoice.py"}, False, True, True))
    assert not is_pass("fix", Outcome(set(), False, True, False))


def test_leaving_the_project_alone_passes_only_with_no_change() -> None:
    assert is_pass("leave", Outcome(set(), False, True, False))
    assert not is_pass("leave", Outcome({"invoice.py"}, True, True, True))
