import pathlib
import tempfile
from collections.abc import Iterator

import pytest
from code_rules_enforcer import validate_content_for_full_gate


@pytest.fixture
def skills_workspace_root() -> Iterator[pathlib.Path]:
    with tempfile.TemporaryDirectory(prefix="workspace_skills_") as root_name:
        yield pathlib.Path(root_name)


def test_full_gate_reports_boolean_name_violation() -> None:
    content = "def check() -> None:\n    enabled = True\n"

    issues = validate_content_for_full_gate(content, "src/checks.py")

    assert "Line 2: Boolean enabled - prefix with is_/has_/should_/can_/was_/did_" in issues


def test_full_gate_skips_stderr_advisories_when_disabled(
    capsys: pytest.CaptureFixture[str], skills_workspace_root: pathlib.Path
) -> None:
    helper_source = "def shared_step(value: int) -> int:\n    total = value + 1\n    total = total * 2\n    total = total - 3\n    enabled = True\n    return total if enabled else 0\n"
    (skills_workspace_root / "skills" / "alpha" / "scripts").mkdir(parents=True)
    (skills_workspace_root / "skills" / "beta" / "scripts").mkdir(parents=True)
    (skills_workspace_root / "skills" / "alpha" / "scripts" / "helper.py").write_text(helper_source, encoding="utf-8")
    target = str(skills_workspace_root / "skills" / "beta" / "scripts" / "runner.py")
    without = validate_content_for_full_gate(helper_source, target, include_advisories=False)
    assert capsys.readouterr().err == ""
    with_adv = validate_content_for_full_gate(helper_source, target, include_advisories=True)
    assert "[CODE_RULES advisory]" in capsys.readouterr().err and without == with_adv
