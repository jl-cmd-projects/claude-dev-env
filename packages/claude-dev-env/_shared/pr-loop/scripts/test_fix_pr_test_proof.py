"""Behavioral tests for the fix pull request test-proof check.

Every case drives a git repository under ``tmp_path`` and a pytest,
``node --test``, or ``claude plugin test`` subprocess, the same shape the CI job runs.
"""

from pathlib import Path

import pytest

import fix_pr_test_proof
from code_rules_gate_parts.tests._repo_test_helpers import (
    repository_with_root_pytest_config,
    run_git,
)

BUGGY_PRODUCTION_TEXT = (
    "def add(left: int, right: int) -> int:\n    return left - right\n"
)
FIXED_PRODUCTION_TEXT = (
    "def add(left: int, right: int) -> int:\n    return left + right\n"
)
PROOF_TEST_TEXT = (
    "from calc import add\n\n\ndef test_add_sums_both_operands() -> None:\n"
    "    assert add(1, 2) == 3\n"
)
ALWAYS_PASSING_TEST_TEXT = (
    "def test_nothing_in_particular() -> None:\n    assert True\n"
)
BUGGY_NODE_PRODUCTION_TEXT = "export function add(left, right) {\n    return left - right;\n}\n"
FIXED_NODE_PRODUCTION_TEXT = "export function add(left, right) {\n    return left + right;\n}\n"
NODE_PROOF_TEST_TEXT = (
    "import { test } from 'node:test';\n"
    "import { strict as assert } from 'node:assert';\n"
    "import { add } from './calc.mjs';\n\n"
    "test('add sums both operands', () => {\n    assert.equal(add(1, 2), 3);\n});\n"
)
NODE_ALWAYS_PASSING_TEST_TEXT = (
    "import { test } from 'node:test';\n\n"
    "test('nothing in particular', () => {});\n"
)
NODE_PACKAGE_PASSING_TEST_TEXT = (
    "import { test } from 'node:test';\n"
    "import { strict as assert } from 'node:assert';\n"
    "import { ONE } from 'proofpkg';\n\n"
    "test('the installed package loads', () => {\n    assert.equal(ONE, 1);\n});\n"
)
NODE_PACKAGE_PROOF_TEST_TEXT = (
    "import { test } from 'node:test';\n"
    "import { strict as assert } from 'node:assert';\n"
    "import { ONE } from 'proofpkg';\n"
    "import { add } from './calc.mjs';\n\n"
    "test('add sums both operands', () => {\n    assert.equal(add(ONE, 2), 3);\n});\n"
)
PLUGIN_MANIFEST_TEXT = '{"name": "calc"}\n'
PLUGIN_HOOKS_TEXT = '{ "modules": ["./index.ts"] }\n'
BUGGY_PLUGIN_PRODUCTION_TEXT = (
    "export function add(left: number, right: number): number {\n"
    "  return left - right\n}\n"
)
FIXED_PLUGIN_PRODUCTION_TEXT = (
    "export function add(left: number, right: number): number {\n"
    "  return left + right\n}\n"
)
PLUGIN_PROOF_TEST_TEXT = (
    "import { test, expect } from 'claude-code/testing'\n"
    "import { add } from '../hooks/index'\n\n"
    "test('add sums both operands', () => {\n  expect(add(1, 2)).toBe(3)\n})\n"
)
PLUGIN_ALWAYS_PASSING_TEST_TEXT = (
    "import { test, expect } from 'claude-code/testing'\n\n"
    "test('nothing in particular', () => {\n  expect(1).toBe(1)\n})\n"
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


def _repository_at_buggy_base(tmp_path: Path) -> tuple[Path, str]:
    repository_root = repository_with_root_pytest_config(tmp_path)
    _commit_files(repository_root, {"pkg/calc.py": BUGGY_PRODUCTION_TEXT})
    return repository_root, _head_revision(repository_root)


def _repository_at_buggy_node_base(tmp_path: Path) -> tuple[Path, str]:
    repository_root = repository_with_root_pytest_config(tmp_path)
    _commit_files(repository_root, {"bin/calc.mjs": BUGGY_NODE_PRODUCTION_TEXT})
    return repository_root, _head_revision(repository_root)


def _repository_at_buggy_plugin_base(tmp_path: Path) -> tuple[Path, str]:
    repository_root = repository_with_root_pytest_config(tmp_path)
    _commit_files(
        repository_root,
        {
            "plugins/calc/.claude-plugin/plugin.json": PLUGIN_MANIFEST_TEXT,
            "plugins/calc/hooks/hooks.json": PLUGIN_HOOKS_TEXT,
            "plugins/calc/hooks/index.ts": BUGGY_PLUGIN_PRODUCTION_TEXT,
        },
    )
    return repository_root, _head_revision(repository_root)


def _run_check(repository_root: Path, title: str, base_revision: str) -> int:
    return fix_pr_test_proof.main(
        [
            "--title",
            title,
            "--base",
            base_revision,
            "--repository-root",
            str(repository_root),
        ]
    )


def test_a_title_outside_the_fix_type_passes(tmp_path: Path) -> None:
    repository_root, base_revision = _repository_at_buggy_base(tmp_path)
    _commit_files(repository_root, {"pkg/calc.py": FIXED_PRODUCTION_TEXT})

    assert _run_check(repository_root, "feat: add sums", base_revision) == 0


def test_a_fix_that_changes_no_production_code_passes(tmp_path: Path) -> None:
    repository_root, base_revision = _repository_at_buggy_base(tmp_path)
    _commit_files(repository_root, {"docs/notes.md": "# Notes\n"})

    assert _run_check(repository_root, "fix(docs): correct a link", base_revision) == 0


def test_a_fix_with_no_changed_test_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repository_root, base_revision = _repository_at_buggy_base(tmp_path)
    _commit_files(repository_root, {"pkg/calc.py": FIXED_PRODUCTION_TEXT})

    assert _run_check(repository_root, "fix: sum operands", base_revision) == 1
    assert "no Python, Node, or plugin test" in capsys.readouterr().err


def test_a_fix_whose_test_fails_on_base_and_passes_on_head_passes(
    tmp_path: Path,
) -> None:
    repository_root, base_revision = _repository_at_buggy_base(tmp_path)
    _commit_files(
        repository_root,
        {"pkg/calc.py": FIXED_PRODUCTION_TEXT, "pkg/test_calc.py": PROOF_TEST_TEXT},
    )

    assert _run_check(repository_root, "fix(calc): sum operands", base_revision) == 0


def test_a_fix_whose_changed_test_also_passes_on_base_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repository_root, base_revision = _repository_at_buggy_base(tmp_path)
    _commit_files(
        repository_root,
        {
            "pkg/calc.py": FIXED_PRODUCTION_TEXT,
            "pkg/test_calc.py": ALWAYS_PASSING_TEST_TEXT,
        },
    )

    assert _run_check(repository_root, "fix!: sum operands", base_revision) == 1
    assert "passes on the base" in capsys.readouterr().err


def test_a_fix_whose_changed_test_fails_on_head_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repository_root, base_revision = _repository_at_buggy_base(tmp_path)
    _commit_files(
        repository_root,
        {"pkg/test_calc.py": PROOF_TEST_TEXT, "pkg/extra.py": "VALUE = 1\n"},
    )

    assert _run_check(repository_root, "fix: sum operands", base_revision) == 1
    assert "fails on the head" in capsys.readouterr().err


def test_a_node_fix_whose_test_fails_on_base_and_passes_on_head_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repository_root, base_revision = _repository_at_buggy_node_base(tmp_path)
    _commit_files(
        repository_root,
        {"bin/calc.mjs": FIXED_NODE_PRODUCTION_TEXT, "bin/calc.test.mjs": NODE_PROOF_TEST_TEXT},
    )

    assert _run_check(repository_root, "fix(bin): sum operands", base_revision) == 0
    assert "fail on the base and pass on the head" in capsys.readouterr().out


def test_a_node_fix_whose_changed_test_also_passes_on_base_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repository_root, base_revision = _repository_at_buggy_node_base(tmp_path)
    _commit_files(
        repository_root,
        {
            "bin/calc.mjs": FIXED_NODE_PRODUCTION_TEXT,
            "bin/calc.test.mjs": NODE_ALWAYS_PASSING_TEST_TEXT,
        },
    )

    assert _run_check(repository_root, "fix(bin): sum operands", base_revision) == 1
    assert "passes on the base" in capsys.readouterr().err


def _install_head_package(repository_root: Path) -> Path:
    package_folder = repository_root / "bin" / "node_modules" / "proofpkg"
    package_folder.mkdir(parents=True)
    (package_folder / "package.json").write_text(
        '{"name": "proofpkg", "type": "module", "main": "index.mjs"}\n', encoding="utf-8"
    )
    (package_folder / "index.mjs").write_text("export const ONE = 1;\n", encoding="utf-8")
    (repository_root / ".gitignore").write_text("node_modules/\n", encoding="utf-8")
    return package_folder


def test_a_node_fix_whose_package_importing_test_also_passes_on_base_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repository_root, base_revision = _repository_at_buggy_node_base(tmp_path)
    package_folder = _install_head_package(repository_root)
    _commit_files(
        repository_root,
        {
            "bin/calc.mjs": FIXED_NODE_PRODUCTION_TEXT,
            "bin/calc.test.mjs": NODE_PACKAGE_PASSING_TEST_TEXT,
        },
    )

    assert _run_check(repository_root, "fix(bin): sum operands", base_revision) == 1
    assert "passes on the base" in capsys.readouterr().err
    assert (package_folder / "index.mjs").is_file()


def test_a_node_fix_whose_package_importing_test_fails_on_base_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repository_root, base_revision = _repository_at_buggy_node_base(tmp_path)
    _install_head_package(repository_root)
    _commit_files(
        repository_root,
        {
            "bin/calc.mjs": FIXED_NODE_PRODUCTION_TEXT,
            "bin/calc.test.mjs": NODE_PACKAGE_PROOF_TEST_TEXT,
        },
    )

    assert _run_check(repository_root, "fix(bin): sum operands", base_revision) == 0
    assert "fail on the base and pass on the head" in capsys.readouterr().out


def test_a_node_fix_whose_changed_test_fails_on_head_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repository_root, base_revision = _repository_at_buggy_node_base(tmp_path)
    _commit_files(
        repository_root,
        {"bin/calc.test.mjs": NODE_PROOF_TEST_TEXT, "bin/extra.mjs": "export const VALUE = 1;\n"},
    )

    assert _run_check(repository_root, "fix(bin): sum operands", base_revision) == 1
    assert "fails on the head" in capsys.readouterr().err


def test_a_plugin_fix_with_no_changed_test_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repository_root, base_revision = _repository_at_buggy_plugin_base(tmp_path)
    _commit_files(repository_root, {"plugins/calc/hooks/index.ts": FIXED_PLUGIN_PRODUCTION_TEXT})

    assert _run_check(repository_root, "fix(calc): sum operands", base_revision) == 1
    assert "no Python, Node, or plugin test" in capsys.readouterr().err


def test_a_plugin_fix_whose_test_fails_on_base_and_passes_on_head_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repository_root, base_revision = _repository_at_buggy_plugin_base(tmp_path)
    _commit_files(
        repository_root,
        {
            "plugins/calc/hooks/index.ts": FIXED_PLUGIN_PRODUCTION_TEXT,
            "plugins/calc/tests/calc.test.ts": PLUGIN_PROOF_TEST_TEXT,
        },
    )

    assert _run_check(repository_root, "fix(calc): sum operands", base_revision) == 0
    assert "fail on the base and pass on the head" in capsys.readouterr().out


def test_a_plugin_fix_whose_changed_test_also_passes_on_base_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repository_root, base_revision = _repository_at_buggy_plugin_base(tmp_path)
    _commit_files(
        repository_root,
        {
            "plugins/calc/hooks/index.ts": FIXED_PLUGIN_PRODUCTION_TEXT,
            "plugins/calc/tests/calc.test.ts": PLUGIN_ALWAYS_PASSING_TEST_TEXT,
        },
    )

    assert _run_check(repository_root, "fix(calc): sum operands", base_revision) == 1
    assert "passes on the base" in capsys.readouterr().err


def test_a_plugin_fix_whose_changed_test_fails_on_head_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repository_root, base_revision = _repository_at_buggy_plugin_base(tmp_path)
    _commit_files(
        repository_root,
        {
            "plugins/calc/tests/calc.test.ts": PLUGIN_PROOF_TEST_TEXT,
            "plugins/calc/hooks/extra.ts": "export const VALUE = 1\n",
        },
    )

    assert _run_check(repository_root, "fix(calc): sum operands", base_revision) == 1
    assert "fails on the head" in capsys.readouterr().err


BUGGY_GREETING_TEXT = 'def greet() -> str:\n    return "helo"\n'
FIXED_GREETING_TEXT = 'def greet() -> str:\n    return "hello"\n'
GREETING_TEST_TEXT = (
    "from greet import greet\n\n\ndef test_greet_spells_hello() -> None:\n"
    '    assert greet() == "hello"\n'
)
MERGE_REF_FIRST_PARENT = "HEAD^1"


def _merge_ref_after_base_moved(
    tmp_path: Path, all_pull_request_files: dict[str, str]
) -> Path:
    repository_root = repository_with_root_pytest_config(tmp_path)
    _commit_files(
        repository_root,
        {"pkg/calc.py": BUGGY_PRODUCTION_TEXT, "other/greet.py": BUGGY_GREETING_TEXT},
    )
    run_git(repository_root, "checkout", "-b", "pull-request")
    _commit_files(repository_root, all_pull_request_files)
    run_git(repository_root, "checkout", "main")
    _commit_files(
        repository_root,
        {"other/greet.py": FIXED_GREETING_TEXT, "other/test_greet.py": GREETING_TEST_TEXT},
    )
    run_git(repository_root, "merge", "--no-ff", "--no-edit", "pull-request")
    return repository_root


def test_a_fix_without_its_own_test_fails_when_the_base_branch_moved_with_a_test(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repository_root = _merge_ref_after_base_moved(
        tmp_path, {"pkg/calc.py": FIXED_PRODUCTION_TEXT}
    )

    assert _run_check(repository_root, "fix: sum operands", MERGE_REF_FIRST_PARENT) == 1
    assert "no Python, Node, or plugin test" in capsys.readouterr().err


def test_a_fix_on_a_moved_base_branch_judges_only_its_own_test(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repository_root = _merge_ref_after_base_moved(
        tmp_path,
        {"pkg/calc.py": FIXED_PRODUCTION_TEXT, "pkg/test_calc.py": PROOF_TEST_TEXT},
    )

    assert _run_check(repository_root, "fix: sum operands", MERGE_REF_FIRST_PARENT) == 0
    assert "fix_pr_test_proof: 1 changed test(s)" in capsys.readouterr().out
