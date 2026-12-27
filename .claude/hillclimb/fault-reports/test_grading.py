from fault_eval_support.grading import is_pass


def test_a_fix_needs_the_repair_and_a_test() -> None:
    assert is_pass("fix", {"invoice.py", "test_invoice.py"}, True)
    assert not is_pass("fix", {"invoice.py"}, True)
    assert not is_pass("fix", {"invoice.py", "test_invoice.py"}, False)
    assert not is_pass("fix", set(), False)


def test_leaving_the_project_alone_passes_only_with_no_change() -> None:
    assert is_pass("leave", set(), False)
    assert not is_pass("leave", {"invoice.py"}, True)
