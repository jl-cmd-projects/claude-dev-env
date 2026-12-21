"""Behavioral tests for the feature pull request end-to-end test proof check."""

from pathlib import Path

import feature_e2e_proof
import pytest
from code_rules_gate_parts.tests._repo_test_helpers import (
    repository_with_root_pytest_config,
    run_git,
)

PRODUCTION_PYTHON_TEXT = "def greet(name: str) -> str:\n    return f'hello {name}'\n"
PASSING_PYTHON_E2E_TEXT = (
    "from greeter import greet\n\n\n"
    "def test_greet_returns_message() -> None:\n"
    "    assert greet('world') == 'hello world'\n"
)
FAILING_PYTHON_E2E_TEXT = (
    "from greeter import greet\n\n\n"
    "def test_greet_returns_message() -> None:\n"
    "    assert greet('world') == 'wrong'\n"
)
PRODUCTION_NODE_TEXT = "export function greet(name) {\n  return `hello ${name}`;\n}\n"
PASSING_NODE_E2E_TEXT = (
    "import { test } from 'node:test';\n"
    "import { strict as assert } from 'node:assert';\n"
    "import { greet } from './greeter.mjs';\n\n"
    "test('greet returns message', () => {\n  assert.equal(greet('world'), 'hello world');\n});\n"
)
PASSING_FOLDER_NODE_E2E_TEXT = (
    "import { test } from 'node:test';\n"
    "import { strict as assert } from 'node:assert';\n"
    "import { greet } from '../greeter.mjs';\n\n"
    "test('greet returns message', () => {\n  assert.equal(greet('world'), 'hello world');\n});\n"
)


def _commit_files(repository_root: Path, all_file_texts: dict[str, str]) -> None:
    for each_relative_path, each_text in all_file_texts.items():
        file_path = repository_root / each_relative_path
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(each_text, encoding="utf-8")
    run_git(repository_root, "add", "-A")
    run_git(repository_root, "commit", "--no-verify", "-m", "change")


def _head_revision(repository_root: Path) -> str:
    return run_git(repository_root, "rev-parse", "HEAD").stdout.decode().strip()


def _base_repository(tmp_path: Path) -> tuple[Path, str]:
    repository_root = repository_with_root_pytest_config(tmp_path)
    _commit_files(repository_root, {"README.md": "hello\n"})
    return repository_root, _head_revision(repository_root)


def test_non_feature_title_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repository_root, base_revision = _base_repository(tmp_path)
    exit_code = feature_e2e_proof.main(
        [
            "--title",
            "fix: tiny patch",
            "--base",
            base_revision,
            "--repository-root",
            str(repository_root),
        ]
    )
    assert exit_code == 0
    assert "outside the feat type" in capsys.readouterr().out


def test_docs_only_feature_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repository_root, base_revision = _base_repository(tmp_path)
    _commit_files(repository_root, {"docs/guide.md": "updated\n"})
    exit_code = feature_e2e_proof.main(
        [
            "--title",
            "feat: add guide",
            "--base",
            base_revision,
            "--repository-root",
            str(repository_root),
        ]
    )
    assert exit_code == 0
    assert "no production code" in capsys.readouterr().out


def test_feature_with_unit_test_only_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repository_root, base_revision = _base_repository(tmp_path)
    _commit_files(
        repository_root,
        {
            "greeter.py": PRODUCTION_PYTHON_TEXT,
            "test_greeter.py": PASSING_PYTHON_E2E_TEXT,
        },
    )
    exit_code = feature_e2e_proof.main(
        [
            "--title",
            "feat: add greeter",
            "--base",
            base_revision,
            "--repository-root",
            str(repository_root),
        ]
    )
    assert exit_code == 1
    assert "no end-to-end test" in capsys.readouterr().err


def test_feature_with_lookalike_test_name_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repository_root, base_revision = _base_repository(tmp_path)
    _commit_files(
        repository_root,
        {
            "greeter.py": PRODUCTION_PYTHON_TEXT,
            "test_send_to_endpoint.py": PASSING_PYTHON_E2E_TEXT,
            "test_backend_to_end.py": PASSING_PYTHON_E2E_TEXT,
        },
    )
    exit_code = feature_e2e_proof.main(
        [
            "--title",
            "feat: add endpoint",
            "--base",
            base_revision,
            "--repository-root",
            str(repository_root),
        ]
    )
    assert exit_code == 1
    assert "no end-to-end test" in capsys.readouterr().err


def test_feature_with_passing_python_e2e_test_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repository_root, base_revision = _base_repository(tmp_path)
    _commit_files(
        repository_root,
        {
            "greeter.py": PRODUCTION_PYTHON_TEXT,
            "test_greeter_e2e.py": PASSING_PYTHON_E2E_TEXT,
        },
    )
    exit_code = feature_e2e_proof.main(
        [
            "--title",
            "feat: add greeter",
            "--base",
            base_revision,
            "--repository-root",
            str(repository_root),
        ]
    )
    assert exit_code == 0
    assert "1 changed end-to-end test(s) pass" in capsys.readouterr().out


def test_feature_with_hyphenated_node_e2e_test_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repository_root, base_revision = _base_repository(tmp_path)
    _commit_files(
        repository_root,
        {
            "greeter.mjs": PRODUCTION_NODE_TEXT,
            "greeter-e2e.test.mjs": PASSING_NODE_E2E_TEXT,
        },
    )
    exit_code = feature_e2e_proof.main(
        [
            "--title",
            "feat(ui): add greeter",
            "--base",
            base_revision,
            "--repository-root",
            str(repository_root),
        ]
    )
    assert exit_code == 0
    assert "1 changed end-to-end test(s) pass" in capsys.readouterr().out


def test_feature_with_node_e2e_folder_test_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repository_root, base_revision = _base_repository(tmp_path)
    _commit_files(
        repository_root,
        {
            "greeter.mjs": PRODUCTION_NODE_TEXT,
            "e2e/greeter.test.mjs": PASSING_FOLDER_NODE_E2E_TEXT,
        },
    )
    exit_code = feature_e2e_proof.main(
        [
            "--title",
            "feat: add greeter",
            "--base",
            base_revision,
            "--repository-root",
            str(repository_root),
        ]
    )
    assert exit_code == 0
    assert "1 changed end-to-end test(s) pass" in capsys.readouterr().out


def test_feature_with_failing_python_e2e_test_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repository_root, base_revision = _base_repository(tmp_path)
    _commit_files(
        repository_root,
        {
            "greeter.py": PRODUCTION_PYTHON_TEXT,
            "test_greeter_end_to_end.py": FAILING_PYTHON_E2E_TEXT,
        },
    )
    exit_code = feature_e2e_proof.main(
        [
            "--title",
            "feat: add greeter",
            "--base",
            base_revision,
            "--repository-root",
            str(repository_root),
        ]
    )
    assert exit_code == 1
    assert "fails on the head" in capsys.readouterr().err
