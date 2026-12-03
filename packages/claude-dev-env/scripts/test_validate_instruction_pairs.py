import subprocess
from pathlib import Path

from validate_instruction_pairs import (
    GATE_FAILED_EXIT_CODE,
    GATE_PASSED_EXIT_CODE,
    all_instruction_findings,
    run_gate,
    validate_repository,
)
from followup_ledger import all_recorded_findings, head_commit
from hooks_constants.followup_ledger_constants import SEVERITY_SMELL


def read_workflow(workflow_filename: str) -> str:
    workflow_path = (
        Path(__file__).resolve().parents[3]
        / ".github"
        / "workflows"
        / workflow_filename
    )
    return workflow_path.read_text(encoding="utf-8")


def initialize_repository(repository_root: Path) -> None:
    subprocess.run(["git", "init", "--quiet"], cwd=repository_root, check=True)
    subprocess.run(
        ["git", "config", "user.email", "tests@example.com"],
        cwd=repository_root,
        check=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Instruction tests"],
        cwd=repository_root,
        check=True,
    )


def stage_instruction_files(repository_root: Path) -> None:
    subprocess.run(["git", "add", "AGENTS.md", "CLAUDE.md"], cwd=repository_root, check=True)


def test_exact_import_passes(tmp_path: Path) -> None:
    initialize_repository(tmp_path)
    (tmp_path / "AGENTS.md").write_bytes(b"# Canonical guidance\n")
    (tmp_path / "CLAUDE.md").write_bytes(b"@AGENTS.md\n")
    stage_instruction_files(tmp_path)

    assert validate_repository(tmp_path) == []


def test_claude_context_fails_exact_import_check(tmp_path: Path) -> None:
    initialize_repository(tmp_path)
    (tmp_path / "AGENTS.md").write_bytes(b"# Canonical guidance\n")
    (tmp_path / "CLAUDE.md").write_bytes(b"@AGENTS.md\n\nExtra context\n")
    stage_instruction_files(tmp_path)

    all_errors = validate_repository(tmp_path)

    assert any("exactly import" in each_error for each_error in all_errors)


def test_nearest_ancestor_import_passes(tmp_path: Path) -> None:
    initialize_repository(tmp_path)
    nested_directory = tmp_path / ".claude"
    nested_directory.mkdir()
    (tmp_path / "AGENTS.md").write_bytes(b"# Canonical guidance\n")
    (nested_directory / "CLAUDE.md").write_bytes(b"@../AGENTS.md\n")
    subprocess.run(["git", "add", "AGENTS.md", ".claude/CLAUDE.md"], cwd=tmp_path, check=True)

    assert validate_repository(tmp_path) == []


def test_crlf_import_fails_line_ending_check(tmp_path: Path) -> None:
    initialize_repository(tmp_path)
    (tmp_path / "AGENTS.md").write_bytes(b"# Canonical guidance\n")
    (tmp_path / "CLAUDE.md").write_bytes(b"@AGENTS.md\r\n")
    stage_instruction_files(tmp_path)

    all_errors = validate_repository(tmp_path)

    assert any("exactly import" in each_error for each_error in all_errors)


def test_executable_import_fails_git_mode_check(tmp_path: Path) -> None:
    initialize_repository(tmp_path)
    (tmp_path / "AGENTS.md").write_bytes(b"# Canonical guidance\n")
    (tmp_path / "CLAUDE.md").write_bytes(b"@AGENTS.md\n")
    stage_instruction_files(tmp_path)
    subprocess.run(
        ["git", "update-index", "--chmod=+x", "CLAUDE.md"],
        cwd=tmp_path,
        check=True,
    )

    all_errors = validate_repository(tmp_path)

    assert any("Git mode 100644" in each_error for each_error in all_errors)


def test_untracked_import_fails_tracking_check(tmp_path: Path) -> None:
    initialize_repository(tmp_path)
    (tmp_path / "AGENTS.md").write_bytes(b"# Canonical guidance\n")
    (tmp_path / "CLAUDE.md").write_bytes(b"@AGENTS.md\n")

    all_errors = validate_repository(tmp_path)

    assert any("Git mode 100644" in each_error for each_error in all_errors)


def test_pull_request_trigger_is_unconditional() -> None:
    workflow_text = read_workflow("validate-instruction-pairs.yml")

    assert "  pull_request:\n  push:\n" in workflow_text
    assert "\n  pull_request_target:\n" not in workflow_text


def test_instruction_pairs_status_context_stays_exact() -> None:
    workflow_text = read_workflow("validate-instruction-pairs.yml")
    reusable_workflow_text = read_workflow("instruction-pairs-reusable.yml")
    caller_job_body = workflow_text.split("  instruction-pairs:\n", 1)[1]
    caller_job_before_uses = caller_job_body.split("uses:", 1)[0]

    assert (
        "  instruction-pairs:\n"
        "    uses: ./.github/workflows/instruction-pairs-reusable.yml\n"
        "    with:\n"
        in workflow_text
    )
    assert "      validator-ref: ${{ github.event.pull_request.base.sha || github.sha }}\n" in workflow_text
    assert (
        "      checkout-ref: ${{ github.event.pull_request.head.sha || github.sha }}\n"
        in workflow_text
    )
    assert "if:" not in caller_job_before_uses
    assert "  instruction-pairs:\n    name: instruction-pairs\n" in reusable_workflow_text


def test_pull_request_reads_the_fork_tree_with_the_base_validator() -> None:
    caller = read_workflow("validate-instruction-pairs.yml")
    reusable = read_workflow("instruction-pairs-reusable.yml")
    checked_tree, validator = reusable.split(
        "      - name: Load shared instruction validator", 1
    )

    assert (
        "checkout-repository: ${{ github.event.pull_request.head.repo.full_name || github.repository }}"
        in caller
    )
    assert "repository: ${{ inputs.checkout-repository }}" in checked_tree
    assert "ref: ${{ inputs.checkout-ref }}" in checked_tree
    assert "persist-credentials: false" in checked_tree
    assert "repository: ${{ github.repository }}" in validator
    assert "ref: ${{ inputs.validator-ref }}" in validator


def test_release_please_short_circuit_exists_in_workflow() -> None:
    workflow_text = read_workflow("validate-instruction-pairs.yml")
    reusable_workflow_text = read_workflow("instruction-pairs-reusable.yml")

    assert "skip-validation:" in reusable_workflow_text
    assert "type: boolean" in reusable_workflow_text
    assert "default: false" in reusable_workflow_text
    assert "if: ${{ inputs.skip-validation }}" in reusable_workflow_text
    assert "if: ${{ !inputs.skip-validation }}" in reusable_workflow_text
    assert (
        "Skipping instruction-pairs tree validation for a release-please pull request."
        in reusable_workflow_text
    )
    assert "ref: ${{ inputs.checkout-ref }}" in reusable_workflow_text
    assert "release-please--" in workflow_text
    assert "chore(.*): release " in workflow_text
    assert "autorelease: pending" in workflow_text
    assert "skip-validation:" in workflow_text


def write_valid_pair(repository_root: Path) -> None:
    (repository_root / "AGENTS.md").write_bytes(b"# Canonical guidance\n")
    (repository_root / "CLAUDE.md").write_bytes(b"@AGENTS.md\n")
    subprocess.run(
        ["git", "add", "AGENTS.md", "CLAUDE.md"], cwd=repository_root, check=True
    )


def make_import_text_wrong(repository_root: Path) -> None:
    (repository_root / "CLAUDE.md").write_bytes(b"@AGENTS.md\n\nExtra guidance.\n")


def make_git_mode_executable(repository_root: Path) -> None:
    subprocess.run(
        ["git", "update-index", "--chmod=+x", "CLAUDE.md"],
        cwd=repository_root,
        check=True,
    )


def test_a_wrong_import_text_is_a_breaking_finding(tmp_path: Path) -> None:
    initialize_repository(tmp_path)
    write_valid_pair(tmp_path)
    make_import_text_wrong(tmp_path)

    all_breaking = [
        each_finding
        for each_finding in all_instruction_findings(tmp_path)
        if each_finding.severity == "breaking"
    ]

    assert [each_finding.rule_id for each_finding in all_breaking] == [
        "instruction-import-text"
    ]


def test_a_wrong_git_mode_is_a_smell_finding(tmp_path: Path) -> None:
    initialize_repository(tmp_path)
    write_valid_pair(tmp_path)
    make_git_mode_executable(tmp_path)

    all_smells = [
        each_finding
        for each_finding in all_instruction_findings(tmp_path)
        if each_finding.severity == "smell"
    ]

    assert [each_finding.rule_id for each_finding in all_smells] == [
        "instruction-git-mode"
    ]


def test_run_gate_fails_on_a_breaking_finding(tmp_path: Path) -> None:
    initialize_repository(tmp_path)
    write_valid_pair(tmp_path)
    make_import_text_wrong(tmp_path)

    assert run_gate(tmp_path) == GATE_FAILED_EXIT_CODE


def test_run_gate_passes_a_smell_and_records_it(tmp_path: Path) -> None:
    initialize_repository(tmp_path)
    write_valid_pair(tmp_path)
    make_git_mode_executable(tmp_path)

    exit_code = run_gate(tmp_path)

    assert exit_code == GATE_PASSED_EXIT_CODE
    assert [
        each_finding.rule_id for each_finding in all_recorded_findings(tmp_path)
    ] == ["instruction-git-mode"]


def test_a_recorded_smell_carries_its_severity_and_the_checked_out_revision(
    tmp_path: Path,
) -> None:
    initialize_repository(tmp_path)
    write_valid_pair(tmp_path)
    make_git_mode_executable(tmp_path)
    subprocess.run(
        ["git", "commit", "--quiet", "-m", "instruction pair"],
        cwd=tmp_path,
        check=True,
    )

    run_gate(tmp_path)

    recorded_finding = all_recorded_findings(tmp_path)[0]
    assert recorded_finding.severity == SEVERITY_SMELL
    assert recorded_finding.check_id == "instruction-git-mode"
    assert recorded_finding.origin_commit == head_commit(tmp_path)
    assert recorded_finding.origin_commit


def test_run_gate_records_a_smell_it_finds_beside_a_breaking_finding(
    tmp_path: Path,
) -> None:
    initialize_repository(tmp_path)
    write_valid_pair(tmp_path)
    make_import_text_wrong(tmp_path)
    make_git_mode_executable(tmp_path)

    exit_code = run_gate(tmp_path)

    assert exit_code == GATE_FAILED_EXIT_CODE
    assert [
        each_finding.rule_id for each_finding in all_recorded_findings(tmp_path)
    ] == ["instruction-git-mode"]


def test_run_gate_passes_a_valid_tree_and_records_nothing(tmp_path: Path) -> None:
    initialize_repository(tmp_path)
    write_valid_pair(tmp_path)

    exit_code = run_gate(tmp_path)

    assert exit_code == GATE_PASSED_EXIT_CODE
    assert all_recorded_findings(tmp_path) == ()


def read_sparse_checkout_paths() -> list[str]:
    workflow_text = read_workflow("instruction-pairs-reusable.yml")
    block_start = workflow_text.index("sparse-checkout: |")
    block_end = workflow_text.index("sparse-checkout-cone-mode", block_start)
    return [
        each_line.strip()
        for each_line in workflow_text[block_start:block_end].splitlines()
        if each_line.strip().startswith("packages/")
    ]


def test_sparse_checkout_carries_every_module_the_validator_imports() -> None:
    package_root = Path(__file__).resolve().parents[1]
    all_checked_out_paths = set(read_sparse_checkout_paths())

    all_required_paths = {
        "packages/claude-dev-env/scripts/validate_instruction_pairs.py",
        "packages/claude-dev-env/scripts/subprocess_window_access.py",
        "packages/claude-dev-env/scripts/dev_env_scripts_constants/__init__.py",
        "packages/claude-dev-env/scripts/dev_env_scripts_constants/followup_constants.py",
        "packages/claude-dev-env/hooks/followup_ledger.py",
        "packages/claude-dev-env/hooks/hooks_constants/__init__.py",
        "packages/claude-dev-env/hooks/hooks_constants/followup_ledger_constants.py",
    }

    assert all_required_paths <= all_checked_out_paths
    for each_path in all_checked_out_paths:
        assert (package_root.parents[1] / each_path).is_file()
