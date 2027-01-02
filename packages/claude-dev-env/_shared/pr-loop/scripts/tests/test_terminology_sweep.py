"""Behavioral tests for the commit-time terminology sweep."""

import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest


def _load_sweep_module() -> ModuleType:
    module_path = Path(__file__).parent.parent / "terminology_sweep.py"
    module_directory = str(module_path.parent)
    should_remove_module_directory = module_directory not in sys.path
    if should_remove_module_directory:
        sys.path.insert(0, module_directory)
    spec = importlib.util.spec_from_file_location("terminology_sweep", module_path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    finally:
        if should_remove_module_directory:
            sys.path.remove(module_directory)
    return module


sweep_module = _load_sweep_module()
sweep_diff = sweep_module.sweep_diff
staged_terminology_findings = sweep_module.staged_terminology_findings
strict_staged_terminology_findings = sweep_module.strict_staged_terminology_findings
strict_base_terminology_findings = sweep_module.strict_base_terminology_findings
main = sweep_module.main
parse_added_lines = sweep_module._parse_added_lines


_hermetic_git_environment = sweep_module.repository_environment


def _init_git_repository(repository_path: Path) -> None:
    for each_command in (
        ["git", "init"],
        ["git", "config", "user.email", "test@example.com"],
        ["git", "config", "user.name", "Test"],
    ):
        subprocess.run(
            each_command,
            cwd=repository_path,
            check=True,
            capture_output=True,
            env=_hermetic_git_environment(),
        )


def _run_repository_git(repository_path: Path, all_arguments: list[str]) -> str:
    completed = subprocess.run(
        all_arguments,
        cwd=repository_path,
        check=True,
        capture_output=True,
        text=True,
        env=_hermetic_git_environment(),
    )
    return completed.stdout.strip()


def _write_repository_text(
    repository_path: Path, relative_path: str, text: str
) -> None:
    (repository_path / relative_path).write_text(text, encoding="utf-8")


def _commit_all(repository_path: Path, message: str) -> None:
    _run_repository_git(repository_path, ["git", "add", "-A"])
    _run_repository_git(repository_path, ["git", "commit", "-m", message])


def _head_revision(repository_path: Path) -> str:
    return _run_repository_git(repository_path, ["git", "rev-parse", "HEAD"])


def _committed_near_miss_repository(repository_path: Path) -> str:
    _init_git_repository(repository_path)
    _write_repository_text(repository_path, "quota.py", "baseline = 1\n")
    _write_repository_text(repository_path, "README.md", "Baseline quota text.\n")
    _commit_all(repository_path, "base")
    comparison_revision = _head_revision(repository_path)
    _write_repository_text(
        repository_path,
        "quota.py",
        "baseline = 1\npremium_request_interactions = 5\n",
    )
    _commit_all(repository_path, "identifier")
    _write_repository_text(
        repository_path,
        "README.md",
        "The premium-request-budget field gates the run.\n",
    )
    _commit_all(repository_path, "documentation")
    return comparison_revision


CODE_AND_PROSE_DIFF = (
    "diff --git a/api/quota.py b/api/quota.py\n"
    "--- a/api/quota.py\n"
    "+++ b/api/quota.py\n"
    "@@ -0,0 +1,2 @@\n"
    "+def read_quota(account):\n"
    '+    return account["premium_request_interactions"]\n'
    "diff --git a/docs/README.md b/docs/README.md\n"
    "--- a/docs/README.md\n"
    "+++ b/docs/README.md\n"
    "@@ -0,0 +1,1 @@\n"
    "+The premium-request-budget field gates the run.\n"
)


def test_flags_prose_near_miss_of_code_identifier() -> None:
    findings = sweep_diff(CODE_AND_PROSE_DIFF)
    assert len(findings) == 1
    assert "docs/README.md:1" in findings[0]
    assert "premium-request" in findings[0]
    assert "premium_request_interactions" in findings[0]


def test_does_not_flag_exact_hyphen_variant() -> None:
    diff = (
        "diff --git a/api/quota.py b/api/quota.py\n"
        "--- a/api/quota.py\n"
        "+++ b/api/quota.py\n"
        "@@ -0,0 +1,1 @@\n"
        "+premium_interactions = 5\n"
        "diff --git a/docs/README.md b/docs/README.md\n"
        "--- a/docs/README.md\n"
        "+++ b/docs/README.md\n"
        "@@ -0,0 +1,1 @@\n"
        "+The premium-interactions budget gates the run.\n"
    )
    assert sweep_diff(diff) == []


def _code_and_prose_collision_diff(code_identifier: str, prose_compound: str) -> str:
    return (
        "diff --git a/api/quota.py b/api/quota.py\n"
        "--- a/api/quota.py\n"
        "+++ b/api/quota.py\n"
        "@@ -0,0 +1,1 @@\n"
        f"+{code_identifier} = 5\n"
        "diff --git a/docs/README.md b/docs/README.md\n"
        "--- a/docs/README.md\n"
        "+++ b/docs/README.md\n"
        "@@ -0,0 +1,1 @@\n"
        f"+This is a {prose_compound} cache.\n"
    )


def test_does_not_flag_english_compound_tail_read_only() -> None:
    diff = _code_and_prose_collision_diff("read_config", "read-only")
    assert sweep_diff(diff) == []


def test_does_not_flag_english_compound_tail_data_driven() -> None:
    diff = _code_and_prose_collision_diff("data_source", "data-driven")
    assert sweep_diff(diff) == []


def test_does_not_flag_english_compound_tail_type_safe() -> None:
    diff = _code_and_prose_collision_diff("type_check", "type-safe")
    assert sweep_diff(diff) == []


def test_does_not_flag_english_compound_tail_test_driven() -> None:
    diff = _code_and_prose_collision_diff("test_case", "test-driven")
    assert sweep_diff(diff) == []


def test_does_not_flag_english_compound_tail_high_quality() -> None:
    diff = _code_and_prose_collision_diff("high_level", "high-quality")
    assert sweep_diff(diff) == []


def test_does_not_flag_unrelated_hyphenated_prose() -> None:
    diff = (
        "diff --git a/api/quota.py b/api/quota.py\n"
        "--- a/api/quota.py\n"
        "+++ b/api/quota.py\n"
        "@@ -0,0 +1,1 @@\n"
        "+premium_interactions = 5\n"
        "diff --git a/docs/README.md b/docs/README.md\n"
        "--- a/docs/README.md\n"
        "+++ b/docs/README.md\n"
        "@@ -0,0 +1,1 @@\n"
        "+A well-known open-source project.\n"
    )
    assert sweep_diff(diff) == []


def test_does_not_flag_plural_prose_of_singular_identifier() -> None:
    diff = (
        "diff --git a/api/quota.py b/api/quota.py\n"
        "--- a/api/quota.py\n"
        "+++ b/api/quota.py\n"
        "@@ -0,0 +1,1 @@\n"
        "+test_file = 5\n"
        "diff --git a/docs/README.md b/docs/README.md\n"
        "--- a/docs/README.md\n"
        "+++ b/docs/README.md\n"
        "@@ -0,0 +1,1 @@\n"
        "+We scan the test files for coverage.\n"
    )
    assert sweep_diff(diff) == []


def test_does_not_flag_plural_prose_of_singular_identifier_audit_prompt() -> None:
    diff = (
        "diff --git a/api/quota.py b/api/quota.py\n"
        "--- a/api/quota.py\n"
        "+++ b/api/quota.py\n"
        "@@ -0,0 +1,1 @@\n"
        "+audit_prompt = 5\n"
        "diff --git a/docs/README.md b/docs/README.md\n"
        "--- a/docs/README.md\n"
        "+++ b/docs/README.md\n"
        "@@ -0,0 +1,1 @@\n"
        "+The audit prompts drive each round.\n"
    )
    assert sweep_diff(diff) == []


def test_does_not_flag_singular_prose_of_plural_identifier() -> None:
    diff = (
        "diff --git a/api/quota.py b/api/quota.py\n"
        "--- a/api/quota.py\n"
        "+++ b/api/quota.py\n"
        "@@ -0,0 +1,1 @@\n"
        "+audit_prompts = 5\n"
        "diff --git a/docs/README.md b/docs/README.md\n"
        "--- a/docs/README.md\n"
        "+++ b/docs/README.md\n"
        "@@ -0,0 +1,1 @@\n"
        "+The audit prompt drives each round.\n"
    )
    assert sweep_diff(diff) == []


def test_does_not_flag_y_to_ies_plural_variant() -> None:
    diff = (
        "diff --git a/api/quota.py b/api/quota.py\n"
        "--- a/api/quota.py\n"
        "+++ b/api/quota.py\n"
        "@@ -0,0 +1,1 @@\n"
        "+retry_policy = 5\n"
        "diff --git a/docs/README.md b/docs/README.md\n"
        "--- a/docs/README.md\n"
        "+++ b/docs/README.md\n"
        "@@ -0,0 +1,1 @@\n"
        "+The retry policies bound each attempt.\n"
    )
    assert sweep_diff(diff) == []


def test_still_flags_non_plural_divergent_tail() -> None:
    diff = (
        "diff --git a/api/quota.py b/api/quota.py\n"
        "--- a/api/quota.py\n"
        "+++ b/api/quota.py\n"
        "@@ -0,0 +1,1 @@\n"
        "+premium_request_interactions = 5\n"
        "diff --git a/docs/README.md b/docs/README.md\n"
        "--- a/docs/README.md\n"
        "+++ b/docs/README.md\n"
        "@@ -0,0 +1,1 @@\n"
        "+The premium request budget gates the run.\n"
    )
    findings = sweep_diff(diff)
    assert len(findings) == 1
    assert "premium request" in findings[0]


def test_flags_near_miss_inside_code_comment() -> None:
    diff = (
        "diff --git a/api/quota.py b/api/quota.py\n"
        "--- a/api/quota.py\n"
        "+++ b/api/quota.py\n"
        "@@ -0,0 +1,2 @@\n"
        "+premium_request_interactions = 5\n"
        "+# the premium-request-budget path resets the counter\n"
    )
    findings = sweep_diff(diff)
    assert len(findings) == 1
    assert "premium-request" in findings[0]


def test_no_findings_when_no_multiword_identifier_introduced() -> None:
    diff = (
        "diff --git a/docs/README.md b/docs/README.md\n"
        "--- a/docs/README.md\n"
        "+++ b/docs/README.md\n"
        "@@ -0,0 +1,1 @@\n"
        "+The premium-request budget gates the run.\n"
    )
    assert sweep_diff(diff) == []


def test_main_exits_one_when_findings(tmp_path: Path) -> None:
    diff_file = tmp_path / "change.diff"
    diff_file.write_text(CODE_AND_PROSE_DIFF, encoding="utf-8")
    exit_code = main(["--diff-file", str(diff_file)])
    assert exit_code == 1


def test_main_exits_zero_when_clean(tmp_path: Path) -> None:
    diff_file = tmp_path / "clean.diff"
    diff_file.write_text(
        "diff --git a/docs/README.md b/docs/README.md\n"
        "--- a/docs/README.md\n"
        "+++ b/docs/README.md\n"
        "@@ -0,0 +1,1 @@\n"
        "+Nothing to see here.\n",
        encoding="utf-8",
    )
    exit_code = main(["--diff-file", str(diff_file)])
    assert exit_code == 0


def test_staged_terminology_findings_flags_staged_prose(tmp_path: Path) -> None:
    _init_git_repository(tmp_path)
    (tmp_path / "quota.py").write_text(
        "premium_request_interactions = 5\n", encoding="utf-8"
    )
    (tmp_path / "README.md").write_text(
        "The premium-request-budget field gates the run.\n", encoding="utf-8"
    )
    subprocess.run(
        ["git", "add", "-A"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        env=_hermetic_git_environment(),
    )
    findings = staged_terminology_findings(tmp_path)
    with pytest.raises(RuntimeError, match="git grep"):
        strict_staged_terminology_findings(tmp_path)
    assert any("premium-request" in each_finding for each_finding in findings)


def test_a_staged_diff_with_no_near_miss_looks_up_no_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sweep_module, "_strict_base_tree_names", None)
    _init_git_repository(tmp_path)
    _write_repository_text(tmp_path, "quota.py", "premium_request = 5\n")
    _run_repository_git(tmp_path, ["git", "add", "-A"])
    assert strict_staged_terminology_findings(tmp_path) == []


def test_staged_terminology_findings_empty_when_clean(tmp_path: Path) -> None:
    _init_git_repository(tmp_path)
    (tmp_path / "README.md").write_text("Nothing notable here.\n", encoding="utf-8")
    subprocess.run(
        ["git", "add", "-A"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        env=_hermetic_git_environment(),
    )
    assert staged_terminology_findings(tmp_path) == []


def test_strict_base_terminology_findings_reports_committed_near_miss(
    tmp_path: Path,
) -> None:
    comparison_revision = _committed_near_miss_repository(tmp_path)
    all_findings = strict_base_terminology_findings(tmp_path, comparison_revision)
    assert len(all_findings) == 1
    assert "README.md:1" in all_findings[0]
    assert "premium-request-budget" in all_findings[0]


def test_strict_base_terminology_findings_respects_scoped_paths(
    tmp_path: Path,
) -> None:
    comparison_revision = _committed_near_miss_repository(tmp_path)
    assert (
        strict_base_terminology_findings(
            tmp_path, comparison_revision, all_paths=["quota.py"]
        )
        == []
    )
    assert (
        strict_base_terminology_findings(tmp_path, comparison_revision, all_paths=[])
        == []
    )
    all_findings = strict_base_terminology_findings(
        tmp_path, comparison_revision, all_paths=["quota.py", "README.md"]
    )
    assert len(all_findings) == 1
    assert "premium-request-budget" in all_findings[0]


def test_parse_added_lines_counts_pre_increment_content_as_added_line() -> None:
    diff_with_pre_increment = (
        "diff --git a/app.mjs b/app.mjs\n"
        "--- a/app.mjs\n"
        "+++ b/app.mjs\n"
        "@@ -0,0 +1,3 @@\n"
        "+++counter;\n"
        "+let first_total = read_first_value();\n"
        "+let second_total = read_second_value();\n"
    )

    all_added_lines = parse_added_lines(diff_with_pre_increment)

    assert [
        (each_line_number, each_text)
        for _, each_line_number, each_text in all_added_lines
    ] == [
        (1, "++counter;"),
        (2, "let first_total = read_first_value();"),
        (3, "let second_total = read_second_value();"),
    ]


def test_does_not_flag_window_containing_a_stopword() -> None:
    diff = (
        "diff --git a/api/quota.py b/api/quota.py\n"
        "--- a/api/quota.py\n"
        "+++ b/api/quota.py\n"
        "@@ -0,0 +1,1 @@\n"
        "+to_path = destination\n"
        "diff --git a/docs/README.md b/docs/README.md\n"
        "--- a/docs/README.md\n"
        "+++ b/docs/README.md\n"
        "@@ -0,0 +1,1 @@\n"
        "+Writes the report to a fresh location.\n"
    )
    assert sweep_diff(diff) == []


def test_does_not_flag_tail_word_that_is_identifier_vocabulary() -> None:
    diff = (
        "diff --git a/api/layout.py b/api/layout.py\n"
        "--- a/api/layout.py\n"
        "+++ b/api/layout.py\n"
        "@@ -0,0 +1,1 @@\n"
        "+target_width_ratio = box_height\n"
        "diff --git a/docs/README.md b/docs/README.md\n"
        "--- a/docs/README.md\n"
        "+++ b/docs/README.md\n"
        "@@ -0,0 +1,1 @@\n"
        "+Scale the art until it covers the target width box.\n"
    )
    assert sweep_diff(diff) == []


def test_staged_skips_identifier_already_in_base_tree(tmp_path: Path) -> None:
    _init_git_repository(tmp_path)
    (tmp_path / "api.py").write_text("box_height = 4\n", encoding="utf-8")
    subprocess.run(
        ["git", "add", "."],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        env=_hermetic_git_environment(),
    )
    subprocess.run(
        ["git", "commit", "-m", "base"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        env=_hermetic_git_environment(),
    )
    all_api_lines = ("box_height = 4", "box_frame_total = box_height")
    (tmp_path / "api.py").write_text(chr(10).join(all_api_lines), encoding="utf-8")
    (tmp_path / "README.md").write_text(
        "The box is read from the capture.", encoding="utf-8"
    )
    subprocess.run(
        ["git", "add", "."],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        env=_hermetic_git_environment(),
    )
    assert staged_terminology_findings(tmp_path) == []


def test_does_not_flag_escape_sequence_letter_as_prose() -> None:
    diff = (
        "diff --git a/api/quota.py b/api/quota.py\n"
        "--- a/api/quota.py\n"
        "+++ b/api/quota.py\n"
        "@@ -0,0 +1,2 @@\n"
        "+box_frame_total = 5\n"
        '+content = "box_height = 4\\nbox_frame_total = 5\\n"\n'
    )
    assert sweep_diff(diff) == []


def test_skips_string_literal_fragments_in_test_files() -> None:
    diff = (
        "diff --git a/api/quota.py b/api/quota.py\n"
        "--- a/api/quota.py\n"
        "+++ b/api/quota.py\n"
        "@@ -0,0 +1,1 @@\n"
        "+premium_request_interactions = 5\n"
        "diff --git a/tests/test_quota.py b/tests/test_quota.py\n"
        "--- a/tests/test_quota.py\n"
        "+++ b/tests/test_quota.py\n"
        "@@ -0,0 +1,2 @@\n"
        '+fixture_text = "the premium-request-budget gates the run"\n'
        "+# the premium-request-budget path resets the counter\n"
    )
    findings = sweep_diff(diff)
    assert len(findings) == 1
    assert "test_quota.py:2" in findings[0]


def test_repository_environment_strips_every_git_variable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GIT_DIR", "hostile-git-dir")
    monkeypatch.setenv("PRESERVED_SETTING", "kept")

    scrubbed_environment = sweep_module.repository_environment()

    assert "GIT_DIR" not in scrubbed_environment
    assert scrubbed_environment["PRESERVED_SETTING"] == "kept"


def test_skips_markdown_inline_code_spans() -> None:
    diff = (
        "diff --git a/api/quota.py b/api/quota.py\n"
        "--- a/api/quota.py\n"
        "+++ b/api/quota.py\n"
        "@@ -0,0 +1,1 @@\n"
        "+scale_expression_reference = 1\n"
        "diff --git a/docs/guide.md b/docs/guide.md\n"
        "--- a/docs/guide.md\n"
        "+++ b/docs/guide.md\n"
        "@@ -0,0 +1,1 @@\n"
        "+Its `scale_expression.py` evaluates the layer's `scale` prop here.\n"
    )
    assert sweep_diff(diff) == []


def test_skips_identifier_shaped_string_literals() -> None:
    diff = (
        "diff --git a/api/quota.py b/api/quota.py\n"
        "--- a/api/quota.py\n"
        "+++ b/api/quota.py\n"
        "@@ -0,0 +1,2 @@\n"
        "+icon_entry = 1\n"
        '+MASTER_UID = "HOMESCREEN_APPICONS_APP_ICON_IMAGE"\n'
    )
    assert sweep_diff(diff) == []


def test_skips_string_literal_fragments_in_dot_test_named_files() -> None:
    diff = (
        "diff --git a/api/quota.py b/api/quota.py\n"
        "--- a/api/quota.py\n"
        "+++ b/api/quota.py\n"
        "@@ -0,0 +1,1 @@\n"
        "+premium_request_interactions = 5\n"
        "diff --git a/api/quota.test.mjs b/api/quota.test.mjs\n"
        "--- a/api/quota.test.mjs\n"
        "+++ b/api/quota.test.mjs\n"
        "@@ -0,0 +1,1 @@\n"
        '+const fixture_line = "the premium-request-budget gates the run"\n'
    )
    assert sweep_diff(diff) == []


def test_skips_string_literal_fragments_in_tests_directory_files() -> None:
    diff = (
        "diff --git a/api/quota.py b/api/quota.py\n"
        "--- a/api/quota.py\n"
        "+++ b/api/quota.py\n"
        "@@ -0,0 +1,1 @@\n"
        "+premium_request_interactions = 5\n"
        "diff --git a/tests/fixtures.py b/tests/fixtures.py\n"
        "--- a/tests/fixtures.py\n"
        "+++ b/tests/fixtures.py\n"
        "@@ -0,0 +1,1 @@\n"
        '+sample_line = "the premium-request-budget gates the run"\n'
    )
    assert sweep_diff(diff) == []


def test_does_not_flag_first_word_only_three_token_coincidence() -> None:
    diff = (
        "diff --git a/api/store.py b/api/store.py\n"
        "--- a/api/store.py\n"
        "+++ b/api/store.py\n"
        "@@ -0,0 +1,1 @@\n"
        "+report_run_stage = collect()\n"
        "diff --git a/docs/README.md b/docs/README.md\n"
        "--- a/docs/README.md\n"
        "+++ b/docs/README.md\n"
        "@@ -0,0 +1,1 @@\n"
        "+The report claude view ships the config.\n"
    )
    assert sweep_diff(diff) == []


def test_flags_three_token_near_miss_sharing_two_leading_tokens() -> None:
    diff = (
        "diff --git a/api/store.py b/api/store.py\n"
        "--- a/api/store.py\n"
        "+++ b/api/store.py\n"
        "@@ -0,0 +1,1 @@\n"
        "+premium_request_interactions = 5\n"
        "diff --git a/docs/README.md b/docs/README.md\n"
        "--- a/docs/README.md\n"
        "+++ b/docs/README.md\n"
        "@@ -0,0 +1,1 @@\n"
        "+The premium-request-budget field gates the run.\n"
    )
    findings = sweep_diff(diff)
    assert len(findings) == 1
    assert "premium-request-budget" in findings[0]
    assert "premium_request_interactions" in findings[0]


def test_does_not_flag_shared_prefix_with_multiple_divergent_tail_tokens() -> None:
    diff = (
        "diff --git a/api/store.py b/api/store.py\n"
        "--- a/api/store.py\n"
        "+++ b/api/store.py\n"
        "@@ -0,0 +1,1 @@\n"
        "+plugin_config_cache_key = build()\n"
        "diff --git a/docs/README.md b/docs/README.md\n"
        "--- a/docs/README.md\n"
        "+++ b/docs/README.md\n"
        "@@ -0,0 +1,1 @@\n"
        "+The plugin config table row loads first.\n"
    )
    assert sweep_diff(diff) == []


def test_does_not_flag_two_token_identifier_first_word_coincidence() -> None:
    diff = (
        "diff --git a/api/store.py b/api/store.py\n"
        "--- a/api/store.py\n"
        "+++ b/api/store.py\n"
        "@@ -0,0 +1,1 @@\n"
        "+read_count = 0\n"
        "diff --git a/docs/README.md b/docs/README.md\n"
        "--- a/docs/README.md\n"
        "+++ b/docs/README.md\n"
        "@@ -0,0 +1,1 @@\n"
        "+We read back the value from disk.\n"
    )
    assert sweep_diff(diff) == []


def test_does_not_flag_window_crossing_a_sentence_boundary() -> None:
    diff = (
        "diff --git a/api/quota.py b/api/quota.py\n"
        "--- a/api/quota.py\n"
        "+++ a/api/quota.py\n"
        "@@ -0,0 +1,1 @@\n"
        "+pull_request_owner = 5\n"
        "diff --git a/README.md b/README.md\n"
        "--- a/README.md\n"
        "+++ b/README.md\n"
        "@@ -0,0 +1,1 @@\n"
        "+Merge the pull request. Trigger warnings surface elsewhere.\n"
    )
    assert sweep_diff(diff) == []


def test_does_not_flag_window_crossing_a_markdown_link_target() -> None:
    diff = (
        "diff --git a/api/quota.py b/api/quota.py\n"
        "--- a/api/quota.py\n"
        "+++ a/api/quota.py\n"
        "@@ -0,0 +1,1 @@\n"
        "+pull_request_owner = 5\n"
        "diff --git a/README.md b/README.md\n"
        "--- a/README.md\n"
        "+++ b/README.md\n"
        "@@ -0,0 +1,1 @@\n"
        "+See the pull request [`link`](docs/README.md) explains it.\n"
    )
    assert sweep_diff(diff) == []


def test_does_not_flag_identifier_bound_only_in_a_test_module() -> None:
    diff = (
        "diff --git a/tests/test_config.py b/tests/test_config.py\n"
        "--- a/tests/test_config.py\n"
        "+++ b/tests/test_config.py\n"
        "@@ -0,0 +1,1 @@\n"
        "+office_pc_json = load_fixture()\n"
        "diff --git a/README.md b/README.md\n"
        "--- a/README.md\n"
        "+++ b/README.md\n"
        "@@ -0,0 +1,1 @@\n"
        "+The office pc export runs first.\n"
    )
    assert sweep_diff(diff) == []


def test_still_flags_identifier_bound_in_a_production_module() -> None:
    diff = (
        "diff --git a/api/config.py b/api/config.py\n"
        "--- a/api/config.py\n"
        "+++ b/api/config.py\n"
        "@@ -0,0 +1,1 @@\n"
        "+office_pc_json = load_config()\n"
        "diff --git a/README.md b/README.md\n"
        "--- a/README.md\n"
        "+++ b/README.md\n"
        "@@ -0,0 +1,1 @@\n"
        "+The office pc export runs first.\n"
    )
    findings = sweep_diff(diff)
    assert len(findings) == 1
    assert "office pc export" in findings[0]


def test_does_not_flag_window_whose_leading_tokens_are_a_known_identifier() -> None:
    diff = (
        "diff --git a/api/store.py b/api/store.py\n"
        "--- a/api/store.py\n"
        "+++ b/api/store.py\n"
        "@@ -0,0 +1,2 @@\n"
        "+cde_lint_path = Path(value)\n"
        '+HELP_TEXT = "cde_lint standard output"\n'
    )
    assert sweep_diff(diff) == []


def test_still_flags_window_whose_leading_tokens_name_nothing_known() -> None:
    diff = (
        "diff --git a/api/quota.py b/api/quota.py\n"
        "--- a/api/quota.py\n"
        "+++ b/api/quota.py\n"
        "@@ -0,0 +1,1 @@\n"
        "+premium_request_interactions = 5\n"
        "diff --git a/docs/README.md b/docs/README.md\n"
        "--- a/docs/README.md\n"
        "+++ b/docs/README.md\n"
        "@@ -0,0 +1,1 @@\n"
        "+The premium request budget gates the run.\n"
    )
    findings = sweep_diff(diff)
    assert len(findings) == 1
    assert "premium request budget" in findings[0]


def test_does_not_flag_window_whose_leading_tokens_are_an_added_files_stem() -> None:
    diff = (
        "diff --git a/scripts/cde_lint.py b/scripts/cde_lint.py\n"
        "--- a/scripts/cde_lint.py\n"
        "+++ b/scripts/cde_lint.py\n"
        "@@ -0,0 +1,1 @@\n"
        "+VERSION = 1\n"
        "diff --git a/scripts/cde_lint_partition.py b/scripts/cde_lint_partition.py\n"
        "--- a/scripts/cde_lint_partition.py\n"
        "+++ b/scripts/cde_lint_partition.py\n"
        "@@ -0,0 +1,1 @@\n"
        "+cde_lint_owner = 5\n"
        "diff --git a/docs/README.md b/docs/README.md\n"
        "--- a/docs/README.md\n"
        "+++ b/docs/README.md\n"
        "@@ -0,0 +1,1 @@\n"
        "+Run cde_lint standard checks first.\n"
    )
    assert sweep_diff(diff) == []


def test_flags_near_miss_when_second_leading_token_is_plural_variant() -> None:
    diff = (
        "diff --git a/api/store.py b/api/store.py\n"
        "--- a/api/store.py\n"
        "+++ b/api/store.py\n"
        "@@ -0,0 +1,1 @@\n"
        "+retry_policy_window = 5\n"
        "diff --git a/docs/README.md b/docs/README.md\n"
        "--- a/docs/README.md\n"
        "+++ b/docs/README.md\n"
        "@@ -0,0 +1,1 @@\n"
        "+The retry policies limit gates the run.\n"
    )
    findings = sweep_diff(diff)
    assert len(findings) == 1
    assert "retry policies limit" in findings[0]


def test_a_swept_code_file_outside_the_test_modules_reads_as_swept() -> None:
    assert sweep_module._is_swept_non_test_code_file("api/store.py") is True


def test_a_test_module_does_not_read_as_a_swept_code_file() -> None:
    assert sweep_module._is_swept_non_test_code_file("api/test_store.py") is False
    assert sweep_module._is_swept_non_test_code_file("api/tests/store.py") is False


def test_a_markdown_document_does_not_read_as_a_swept_code_file() -> None:
    assert sweep_module._is_swept_non_test_code_file("docs/README.md") is False


def test_strict_base_terminology_findings_queries_only_matched_names_in_one_batch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _init_git_repository(tmp_path)
    _write_repository_text(
        tmp_path,
        "quota.py",
        "alpha_beta_gamma = 1\ndelta_epsilon_zeta = 2\n",
    )
    _run_repository_git(tmp_path, ["git", "add", "-A"])
    _run_repository_git(tmp_path, ["git", "commit", "-m", "base"])
    base_revision = _run_repository_git(tmp_path, ["git", "rev-parse", "HEAD"]).strip()

    all_added_code_lines = [
        "alpha_beta_gamma = 10",
        "delta_epsilon_zeta = 20",
        "omega_sigma_theta = 3",
        *(f"unrelated_helper_{each_index} = {each_index}" for each_index in range(20)),
    ]
    _write_repository_text(tmp_path, "quota.py", "\n".join(all_added_code_lines) + "\n")
    _write_repository_text(
        tmp_path,
        "README.md",
        (
            "The alpha-beta-limit gates the first phase.\n"
            "The delta-epsilon-window gates the second phase.\n"
            "The omega-sigma-budget gates the third phase.\n"
        ),
    )
    _run_repository_git(tmp_path, ["git", "add", "-A"])
    _run_repository_git(tmp_path, ["git", "commit", "-m", "feature"])

    all_queried_batches: list[frozenset[str]] = []
    original_lookup = sweep_module._strict_base_tree_names

    def recording_lookup(
        repository_root: Path, all_names: frozenset[str], tree_revision: str
    ) -> frozenset[str]:
        all_queried_batches.append(all_names)
        return original_lookup(repository_root, all_names, tree_revision)

    monkeypatch.setattr(sweep_module, "_strict_base_tree_names", recording_lookup)
    all_findings = strict_base_terminology_findings(tmp_path, base_revision)

    assert len(all_findings) == 1
    assert "omega-sigma-budget" in all_findings[0]
    assert all_queried_batches == [
        frozenset({"alpha_beta_gamma", "delta_epsilon_zeta", "omega_sigma_theta"})
    ]
