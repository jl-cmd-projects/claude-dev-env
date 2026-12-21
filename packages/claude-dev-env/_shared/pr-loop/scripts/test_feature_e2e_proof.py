"""Behavioral tests for the feature pull request end-to-end test proof check."""

from pathlib import Path

import feature_e2e_proof
import pytest
from code_rules_gate_parts.tests._repo_test_helpers import (
    repository_with_root_pytest_config,
    run_git,
)

PY_GREET = "def greet(name: str) -> str:\n    return f'hello {name}'\n"
PY_PASS = (
    "from greeter import greet\n\n\n"
    "def test_greet_returns_message() -> None:\n    assert greet('world') == 'hello world'\n"
)
PY_FAIL = PY_PASS.replace("'hello world'", "'wrong'")
JS_GREET = "export function greet(name) {\n  return `hello ${name}`;\n}\n"
JS_PASS_FLAT = (
    "import { test } from 'node:test';\nimport { strict as assert } from 'node:assert';\n"
    "import { greet } from './greeter.mjs';\n\n"
    "test('greet', () => { assert.equal(greet('world'), 'hello world'); });\n"
)
JS_PASS_NESTED = JS_PASS_FLAT.replace("./greeter.mjs", "../greeter.mjs")
NO_E2E = "no end-to-end test"
ONE_PASS = "1 changed end-to-end test(s) pass"
CONFTEST = "import pytest\n"


def _commit_files(repository_root: Path, all_file_texts: dict[str, str]) -> None:
    for relative_path, text in all_file_texts.items():
        file_path = repository_root / relative_path
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(text, encoding="utf-8")
    run_git(repository_root, "add", "-A")
    run_git(repository_root, "commit", "--no-verify", "-m", "change")


def _run_check(tmp_path: Path, title: str, all_files: dict[str, str]) -> int:
    repository_root = repository_with_root_pytest_config(tmp_path)
    _commit_files(repository_root, {"README.md": "hello\n"})
    base_revision = run_git(repository_root, "rev-parse", "HEAD").stdout.decode().strip()
    if all_files:
        _commit_files(repository_root, all_files)
    return feature_e2e_proof.main(
        ["--title", title, "--base", base_revision, "--repository-root", str(repository_root)]
    )


ALL_CASES = [
    ("fix: tiny patch", {}, 0, "out", ("outside the feat type",)),
    ("feat: add guide", {"docs/guide.md": "updated\n"}, 1, "err", (NO_E2E,)),
    ("feat: add greeter", {"greeter.py": PY_GREET, "test_greeter.py": PY_PASS}, 1, "err", (NO_E2E,)),
    (
        "feat: add endpoint",
        {"greeter.py": PY_GREET, "test_send_to_endpoint.py": PY_PASS, "test_backend_to_end.py": PY_PASS},
        1,
        "err",
        (NO_E2E,),
    ),
    ("feat: add fixture", {"e2e/conftest.py": CONFTEST}, 1, "err", (NO_E2E,)),
    ("feat: add greeter", {"greeter.py": PY_GREET, "test_greeter_e2e.py": PY_PASS}, 0, "out", (ONE_PASS,)),
    (
        "feat: add greeter",
        {"greeter.py": PY_GREET, "e2e/conftest.py": CONFTEST, "e2e/test_greeter.py": PY_PASS},
        0,
        "out",
        (ONE_PASS,),
    ),
    ("feat(ui): add greeter", {"greeter.mjs": JS_GREET, "greeter-e2e.test.mjs": JS_PASS_FLAT}, 0, "out", (ONE_PASS,)),
    ("feat: add greeter", {"greeter.mjs": JS_GREET, "e2e/greeter.test.mjs": JS_PASS_NESTED}, 0, "out", (ONE_PASS,)),
    ("feat: add drawer", {"greeter.mjs": JS_GREET, "end-to-end/drawer.test.mjs": JS_PASS_NESTED}, 0, "out", (ONE_PASS,)),
    (
        "feat: multi package",
        {
            "pkg_a/pytest.ini": "[pytest]\n",
            "pkg_a/greeter.py": PY_GREET,
            "pkg_a/test_a_e2e.py": PY_PASS,
            "pkg_b/pytest.ini": "[pytest]\n",
            "pkg_b/greeter.py": PY_GREET.replace("hello", "hi"),
            "pkg_b/test_b_e2e.py": PY_PASS.replace("hello", "hi"),
        },
        0,
        "out",
        ("2 changed end-to-end test(s) pass",),
    ),
    (
        "feat: add greeter",
        {"greeter.py": PY_GREET, "test_greeter_end_to_end.py": PY_FAIL},
        1,
        "err",
        ("fails on the head", "test_greet_returns_message"),
    ),
]


@pytest.mark.parametrize(
    ("title", "all_files", "expected_code", "expected_stream", "all_expected_texts"), ALL_CASES
)
def test_feature_e2e_proof_behavior(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    title: str,
    all_files: dict[str, str],
    expected_code: int,
    expected_stream: str,
    all_expected_texts: tuple[str, ...],
) -> None:
    exit_code = _run_check(tmp_path, title, all_files)
    captured = capsys.readouterr()
    stream_text = captured.out if expected_stream == "out" else captured.err
    assert exit_code == expected_code
    for expected_text in all_expected_texts:
        assert expected_text in stream_text
