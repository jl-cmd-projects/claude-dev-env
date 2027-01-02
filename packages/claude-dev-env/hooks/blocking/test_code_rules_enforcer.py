import pathlib
import tempfile

import pytest
from code_rules_enforcer import validate_content_for_full_gate


def test_full_gate_reports_boolean_name_violation() -> None:
    content = "def check() -> None:\n    enabled = True\n"

    issues = validate_content_for_full_gate(content, "src/checks.py")

    assert "Line 2: Boolean enabled - prefix with is_/has_/should_/can_/was_/did_" in issues


@pytest.fixture
def neutral_skills_root():
    with tempfile.TemporaryDirectory(prefix="workspace_skills_") as root_name:
        yield pathlib.Path(root_name)


def test_full_gate_skips_stderr_advisories_when_disabled(
    neutral_skills_root: pathlib.Path, capsys: pytest.CaptureFixture[str]
) -> None:
    helper_source = "def shared_step(value: int) -> int:\n    total = value + 1\n    total = total * 2\n    total = total - 3\n    enabled = True\n    return total if enabled else 0\n"
    (neutral_skills_root / "skills" / "alpha" / "scripts").mkdir(parents=True)
    (neutral_skills_root / "skills" / "beta" / "scripts").mkdir(parents=True)
    (neutral_skills_root / "skills" / "alpha" / "scripts" / "helper.py").write_text(helper_source, encoding="utf-8")
    target = str(neutral_skills_root / "skills" / "beta" / "scripts" / "runner.py")
    without = validate_content_for_full_gate(helper_source, target, include_advisories=False)
    err_without = capsys.readouterr().err
    with_adv = validate_content_for_full_gate(helper_source, target, include_advisories=True)
    err_with = capsys.readouterr().err
    assert err_without == "" and "[CODE_RULES advisory]" in err_with
    assert without == with_adv and any("Boolean enabled" in each for each in without)
