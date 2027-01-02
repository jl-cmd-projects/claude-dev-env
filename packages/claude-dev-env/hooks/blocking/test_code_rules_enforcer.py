import pathlib
import tempfile
from collections.abc import Iterator

import pytest
from code_rules_enforcer import validate_content_for_full_gate


@pytest.fixture
def neutral_skills_root() -> Iterator[pathlib.Path]:
    with tempfile.TemporaryDirectory(prefix="workspace_skills_") as root_name:
        yield pathlib.Path(root_name)


def test_full_gate_reports_boolean_name_violation() -> None:
    content = "def check() -> None:\n    enabled = True\n"

    issues = validate_content_for_full_gate(content, "src/checks.py")

    assert "Line 2: Boolean enabled - prefix with is_/has_/should_/can_/was_/did_" in issues


def test_full_gate_skips_stderr_advisories_when_disabled(
    neutral_skills_root: pathlib.Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source_dir = neutral_skills_root / "skills" / "alpha" / "scripts"
    target_dir = neutral_skills_root / "skills" / "beta" / "scripts"
    source_dir.mkdir(parents=True)
    target_dir.mkdir(parents=True)
    helper_source = (
        "def shared_step(value: int) -> int:\n"
        "    total = value + 1\n"
        "    total = total * 2\n"
        "    total = total - 3\n"
        "    enabled = True\n"
        "    return total if enabled else 0\n"
    )
    (source_dir / "helper.py").write_text(helper_source, encoding="utf-8")
    target_path = str(target_dir / "runner.py")

    issues_without_advisories = validate_content_for_full_gate(
        helper_source, target_path, include_advisories=False
    )
    captured_without = capsys.readouterr()

    issues_with_advisories = validate_content_for_full_gate(
        helper_source, target_path, include_advisories=True
    )
    captured_with = capsys.readouterr()

    assert captured_without.err == ""
    assert "[CODE_RULES advisory]" in captured_with.err
    assert issues_without_advisories == issues_with_advisories
    assert any("Boolean enabled" in each for each in issues_without_advisories)
