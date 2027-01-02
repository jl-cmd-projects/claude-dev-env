"""Behavior tests for the code_rules_shared code-rules check module."""

from __future__ import annotations

import ast
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

_BLOCKING_DIRECTORY = str(Path(__file__).resolve().parent)
_HOOKS_DIRECTORY = str(Path(__file__).resolve().parent.parent)
if _BLOCKING_DIRECTORY not in sys.path:
    sys.path.insert(0, _BLOCKING_DIRECTORY)
if _HOOKS_DIRECTORY not in sys.path:
    sys.path.insert(0, _HOOKS_DIRECTORY)

from code_rules_enforcer import (  # noqa: E402
    prior_and_post_edit_content,
)
from code_rules_shared import (  # noqa: E402
    changed_line_numbers,
    docstring_line_numbers,
    parse_python_source,
    python_parse_scope,
    walk_python_tree,
)

code_rules_enforcer = SimpleNamespace(
    changed_line_numbers=changed_line_numbers,
    docstring_line_numbers=docstring_line_numbers,
    prior_and_post_edit_content=prior_and_post_edit_content,
)


def test_docstring_line_numbers_spans_a_multi_line_function_docstring() -> None:
    source = (
        "def describe():\n"
        '    """First row.\n'
        "\n"
        "    Third row.\n"
        '    """\n'
        "    return 1\n"
    )
    assert code_rules_enforcer.docstring_line_numbers(source) == {2, 3, 4, 5}


def test_docstring_line_numbers_excludes_real_code_lines() -> None:
    source = "def compute():\n    counter = 41\n    return counter\n"
    assert code_rules_enforcer.docstring_line_numbers(source) == set()


def test_docstring_line_numbers_returns_empty_set_on_syntax_error() -> None:
    assert code_rules_enforcer.docstring_line_numbers("def broken(:\n") == set()


def test_readable_prior_yields_consistent_prior_and_reconstruction(tmp_path) -> None:
    """When the prior reads cleanly, the helper returns the same prior content it
    reconstructed the post-edit view from, so the two never diverge across two
    independent reads."""
    source_file = tmp_path / "module.py"
    original = "alpha = 1\nbeta = 2\n"
    source_file.write_text(original, encoding="utf-8")
    prior_content, post_edit_content = code_rules_enforcer.prior_and_post_edit_content(
        str(source_file),
        old_string="beta = 2\n",
        new_string="beta = 3\n",
    )
    assert prior_content == original
    assert post_edit_content == "alpha = 1\nbeta = 3\n"
    changed = code_rules_enforcer.changed_line_numbers(prior_content, post_edit_content)
    assert changed == {2}


def test_python_parse_scope_parses_once_matches_ast_walk_and_caches_syntax_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = "def compute(value: int) -> int:\n    return value + 1\n"
    invalid_source = "def broken(:\n"
    parse_calls = 0
    original_parse = ast.parse

    def counting_parse(text: str, *args: object, **kwargs: object) -> ast.Module:
        nonlocal parse_calls
        parse_calls += 1
        return original_parse(text, *args, **kwargs)

    monkeypatch.setattr(ast, "parse", counting_parse)
    with python_parse_scope(source, invalid_source):
        first_tree = parse_python_source(source)
        second_tree = parse_python_source(source)
        first_walk = walk_python_tree(first_tree)
        second_walk = walk_python_tree(second_tree)
        with pytest.raises(SyntaxError):
            parse_python_source(invalid_source)
        with pytest.raises(SyntaxError):
            parse_python_source(invalid_source)

    assert first_tree is second_tree
    assert first_walk is second_walk
    assert list(first_walk) == list(ast.walk(first_tree))
    assert parse_calls == 2
    assert parse_python_source(source) is not first_tree
