from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image
from PIL.PngImagePlugin import PngInfo
from pr_verification.config.witness_constants import (
    BROKEN_EXIT_CODE,
    ERROR_EXIT_CODE,
    QUESTION_EXIT_CODE,
    SAFE_EXIT_CODE,
    UTF8_ENCODING,
)
from pr_verification.witness import worktree as worktree_module
from pr_verification.witness.cli import main as cli_main
from pr_verification.witness.corpus import load_recorded_inputs
from pr_verification.witness.engine import (
    _filter_covered_gaps,
    _matches_path_prefix,
    run_change_witness,
)
from pr_verification.witness.inputs import (
    _input_dedupe_key,
    _samples_for_parameter,
    generate_inputs_for_target,
)
from pr_verification.witness.judge import (
    classify_request_intent,
    format_observation,
    render_verdict,
)
from pr_verification.witness.models import (
    BehaviorChange,
    CallableTarget,
    ChangeKind,
    ExecutionObservation,
    InputOrigin,
    ParameterSpec,
    RequestIntent,
    VerdictKind,
    WitnessInput,
)
from pr_verification.witness.runner import (
    _parse_worker_reply,
    _sanitized_environment,
    classify_observation_pair,
)
from pr_verification.witness.targets import discover_changed_targets
from pr_verification.witness.visual import compare_visual_files
from pr_verification.witness.worktree import (
    ChangedFile,
    open_worktree_pair,
    safe_join_in_root,
)


def _git(repository_path: Path, *all_args: str) -> str:
    completed = subprocess.run(
        ["git", *all_args],
        cwd=repository_path,
        capture_output=True,
        text=True,
        encoding=UTF8_ENCODING,
        check=True,
    )
    return completed.stdout.strip()


def _init_temp_repo(tmp_path: Path, all_base_files: dict[str, str | bytes]) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "witness@example.com")
    _git(repo, "config", "user.name", "Witness Test")
    for each_rel, each_body in all_base_files.items():
        target = repo / each_rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(each_body, bytes):
            target.write_bytes(each_body)
        else:
            target.write_text(each_body, encoding=UTF8_ENCODING)
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "base")
    _git(repo, "tag", "base_ref")
    return repo


def _commit_head_files(repo: Path, all_head_files: dict[str, str | bytes]) -> None:
    for each_rel, each_body in all_head_files.items():
        target = repo / each_rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(each_body, bytes):
            target.write_bytes(each_body)
        else:
            target.write_text(each_body, encoding=UTF8_ENCODING)
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "head")


def _png_bytes(width: int, height: int, rgba: tuple[int, int, int, int]) -> bytes:
    buffer = BytesIO()
    Image.new("RGBA", (width, height), rgba).save(buffer, format="PNG")
    return buffer.getvalue()


def test_pure_refactor_verdicts_safe(tmp_path: Path) -> None:
    repo = _init_temp_repo(
        tmp_path,
        {
            "math_ops.py": (
                "def clamp_score(score: int, low: int, high: int) -> int:\n"
                "    if score < low:\n"
                "        return low\n"
                "    if score > high:\n"
                "        return high\n"
                "    return score\n"
            ),
        },
    )
    _commit_head_files(
        repo,
        {
            "math_ops.py": (
                "def clamp_score(score: int, low: int, high: int) -> int:\n"
                "    return low if score < low else (high if score > high else score)\n"
            ),
        },
    )
    report = run_change_witness(repo, "base_ref", "HEAD", "Refactor clamp_score for clarity")
    assert report.verdict.kind == VerdictKind.SAFE
    assert report.executed_input_count >= 1
    assert report.all_behavior_changes == ()


def test_subtle_clamp_refactor_bug_on_inverted_bounds_is_caught(tmp_path: Path) -> None:
    repo = _init_temp_repo(
        tmp_path,
        {
            "math_ops.py": (
                "def clamp_score(score: int, low: int, high: int) -> int:\n"
                "    if score < low:\n"
                "        return low\n"
                "    if score > high:\n"
                "        return high\n"
                "    return score\n"
            ),
        },
    )
    _commit_head_files(
        repo,
        {
            "math_ops.py": (
                "def clamp_score(score: int, low: int, high: int) -> int:\n"
                "    bounded = low if score < low else score\n"
                "    return high if bounded > high else bounded\n"
            ),
        },
    )
    report = run_change_witness(repo, "base_ref", "HEAD", "Refactor clamp_score for clarity")
    assert report.verdict.kind == VerdictKind.BROKEN
    assert report.verdict.failing_input is not None


def test_refactor_with_planted_off_by_one_is_broken(tmp_path: Path) -> None:
    repo = _init_temp_repo(
        tmp_path,
        {
            "math_ops.py": (
                "def clamp_positive(limit: int) -> int:\n"
                "    return max(0, limit)\n"
            ),
        },
    )
    _commit_head_files(
        repo,
        {
            "math_ops.py": (
                "def clamp_positive(limit: int) -> int:\n"
                "    return limit if limit > 1 else 0\n"
            ),
        },
    )
    report = run_change_witness(repo, "base_ref", "HEAD", "Refactor clamp_positive")
    assert report.verdict.kind == VerdictKind.BROKEN
    assert report.verdict.failing_input is not None
    assert report.verdict.failing_input.all_positional_arguments == (1,)
    assert report.verdict.before_summary == "1"
    assert report.verdict.after_summary == "0"


def test_new_crash_is_broken_with_failing_input(tmp_path: Path) -> None:
    repo = _init_temp_repo(
        tmp_path,
        {
            "divide.py": (
                "def safe_ratio(numerator: int, denominator: int) -> float:\n"
                "    if denominator == 0:\n"
                "        return 0.0\n"
                "    return numerator / denominator\n"
            ),
        },
    )
    _commit_head_files(
        repo,
        {
            "divide.py": (
                "def safe_ratio(numerator: int, denominator: int) -> float:\n"
                "    return numerator / denominator\n"
            ),
        },
    )
    report = run_change_witness(repo, "base_ref", "HEAD", "Update safe_ratio")
    assert report.verdict.kind == VerdictKind.BROKEN
    assert report.verdict.failing_input is not None
    assert "ZeroDivisionError" in (report.verdict.after_summary or "")


def test_explicit_bugfix_that_resolves_crash_verdicts_safe(tmp_path: Path) -> None:
    repo = _init_temp_repo(
        tmp_path,
        {
            "divide.py": (
                "def safe_ratio(numerator: int, denominator: int) -> float:\n"
                "    return numerator / denominator\n"
            ),
        },
    )
    _commit_head_files(
        repo,
        {
            "divide.py": (
                "def safe_ratio(numerator: int, denominator: int) -> float:\n"
                "    if denominator == 0:\n"
                "        return 0.0\n"
                "    return numerator / denominator\n"
            ),
        },
    )
    report = run_change_witness(
        repo,
        "base_ref",
        "HEAD",
        "Fix ZeroDivisionError crash in safe_ratio when denominator is 0",
    )
    assert report.verdict.kind == VerdictKind.SAFE
    assert any(
        each_change.change_kind == ChangeKind.FIX_CRASH
        for each_change in report.verdict.all_matched_changes
    )


def test_vague_request_with_behavior_change_asks_one_question(tmp_path: Path) -> None:
    repo = _init_temp_repo(
        tmp_path,
        {
            "pricing.py": (
                "def discount_price(price: int) -> int:\n"
                "    return price - 1 if price > 0 else 0\n"
            ),
        },
    )
    _commit_head_files(
        repo,
        {
            "pricing.py": (
                "def discount_price(price: int) -> int:\n"
                "    return price - 2 if price > 1 else 0\n"
            ),
        },
    )
    report = run_change_witness(repo, "base_ref", "HEAD", "Improve pricing")
    assert report.verdict.kind == VerdictKind.QUESTION
    assert report.verdict.question is not None
    assert report.verdict.before_summary is not None
    assert report.verdict.after_summary is not None


def test_recorded_corpus_and_base_tests_catch_hidden_bug(tmp_path: Path) -> None:
    repo = _init_temp_repo(
        tmp_path,
        {
            "parser.py": (
                "def normalize_tag(text: str) -> str:\n"
                "    return text.strip().lower()\n"
            ),
            "test_parser.py": (
                "from parser import normalize_tag\n"
                "def test_special_tag():\n"
                "    assert normalize_tag('  Theme_V2  ') == 'theme_v2'\n"
            ),
            ".pr-witness/corpus/parser.jsonl": (
                '{"symbol": "normalize_tag", "args": ["  MAGIC_42  "], "kwargs": {}}\n'
            ),
        },
    )
    _commit_head_files(
        repo,
        {
            "parser.py": (
                "def normalize_tag(text: str) -> str:\n"
                "    if '42' in text:\n"
                "        return 'corrupted'\n"
                "    return text.strip().lower()\n"
            ),
        },
    )
    report = run_change_witness(repo, "base_ref", "HEAD", "Refactor normalize_tag")
    assert report.verdict.kind == VerdictKind.BROKEN
    assert report.verdict.failing_input is not None
    assert report.verdict.failing_input.all_positional_arguments == ("  MAGIC_42  ",)
    extracted = load_recorded_inputs(
        repo, (CallableTarget("parser.py", "parser", "normalize_tag", (), "modified"),)
    )
    assert any(
        each_in.origin == InputOrigin.TEST_EXTRACTED
        and each_in.all_positional_arguments == ("  Theme_V2  ",)
        for each_in in extracted
    )


def test_visual_theme_change_produces_question_with_side_by_side_image(
    tmp_path: Path,
) -> None:
    repo = _init_temp_repo(
        tmp_path,
        {
            "theme/preview.png": _png_bytes(16, 16, (10, 20, 30, 255)),
        },
    )
    _commit_head_files(
        repo,
        {
            "theme/preview.png": _png_bytes(16, 16, (200, 40, 40, 255)),
        },
    )
    artifacts = tmp_path / "artifacts"
    report = run_change_witness(
        repo,
        "base_ref",
        "HEAD",
        "Update theme preview",
        artifact_directory=artifacts,
    )
    assert report.verdict.kind == VerdictKind.QUESTION
    assert len(report.all_visual_changes) == 1
    visual = report.all_visual_changes[0]
    assert visual.changed_pixel_ratio == 1.0
    assert visual.max_channel_delta >= 190
    assert visual.comparison_image_path is not None
    assert Path(visual.comparison_image_path).is_file()


def test_corrupt_head_image_is_broken(tmp_path: Path) -> None:
    repo = _init_temp_repo(
        tmp_path,
        {"theme/preview.png": _png_bytes(8, 8, (10, 20, 30, 255))},
    )
    _commit_head_files(repo, {"theme/preview.png": b"not-a-valid-png"})
    report = run_change_witness(repo, "base_ref", "HEAD", "Update theme preview")
    assert report.verdict.kind == VerdictKind.BROKEN


def test_identical_import_error_on_both_sides_is_unobservable_question(
    tmp_path: Path,
) -> None:
    repo = _init_temp_repo(
        tmp_path,
        {
            "broken_dep.py": (
                "import nonexistent_pkg_xyz\n"
                "def compute(count: int) -> int:\n"
                "    return count + 1\n"
            ),
        },
    )
    _commit_head_files(
        repo,
        {
            "broken_dep.py": (
                "import nonexistent_pkg_xyz\n"
                "def compute(count: int) -> int:\n"
                "    return count + 99\n"
            ),
        },
    )
    report = run_change_witness(repo, "base_ref", "HEAD", "Refactor compute")
    assert report.verdict.kind == VerdictKind.QUESTION
    assert "broken_dep.py::compute" in report.all_unobservable_targets


def test_mixed_function_and_class_edit_flags_unobservable_module_body(
    tmp_path: Path,
) -> None:
    repo = _init_temp_repo(
        tmp_path,
        {
            "mixed.py": (
                "class Box:\n"
                "    def size(self) -> int:\n"
                "        return 1\n\n"
                "def identity(count: int) -> int:\n"
                "    return count\n"
            ),
        },
    )
    _commit_head_files(
        repo,
        {
            "mixed.py": (
                "class Box:\n"
                "    def size(self) -> int:\n"
                "        return 999\n\n"
                "def identity(count: int) -> int:\n"
                "    return count + 0\n"
            ),
        },
    )
    report = run_change_witness(repo, "base_ref", "HEAD", "Refactor identity")
    assert report.verdict.kind == VerdictKind.QUESTION
    assert "mixed.py::<module-body>" in report.all_unobservable_targets


def test_keyword_only_and_default_value_bugs_are_caught(tmp_path: Path) -> None:
    repo = _init_temp_repo(
        tmp_path,
        {
            "defaults.py": (
                "def scale(count: int, *, factor: int = 2) -> int:\n"
                "    return count * factor\n"
            ),
        },
    )
    _commit_head_files(
        repo,
        {
            "defaults.py": (
                "def scale(count: int, *, factor: int = 3) -> int:\n"
                "    return count * factor\n"
            ),
        },
    )
    report = run_change_witness(repo, "base_ref", "HEAD", "Refactor scale")
    assert report.verdict.kind == VerdictKind.BROKEN


def test_diff_past_240_chars_and_in_place_mutation_are_caught(tmp_path: Path) -> None:
    repo = _init_temp_repo(
        tmp_path,
        {
            "long_out.py": (
                "def big_text(count: int) -> str:\n"
                "    return ('a' * 300) + str(count)\n\n"
                "def mutate_list(all_entries: list) -> None:\n"
                "    all_entries.append(1)\n"
            ),
        },
    )
    _commit_head_files(
        repo,
        {
            "long_out.py": (
                "def big_text(count: int) -> str:\n"
                "    return ('a' * 300) + str(count + 1)\n\n"
                "def mutate_list(all_entries: list) -> None:\n"
                "    all_entries.append(2)\n"
            ),
        },
    )
    report = run_change_witness(repo, "base_ref", "HEAD", "Refactor long_out")
    assert report.verdict.kind == VerdictKind.BROKEN
    all_targets = {each_change.target_label for each_change in report.all_behavior_changes}
    assert "long_out.py::big_text" in all_targets
    assert "long_out.py::mutate_list" in all_targets


def test_validate_word_does_not_approve_unrelated_crash(tmp_path: Path) -> None:
    repo = _init_temp_repo(
        tmp_path,
        {
            "cfg.py": (
                "def parse_config(limit: int) -> float:\n"
                "    return 10.0 / limit if limit else 0.0\n"
            ),
        },
    )
    _commit_head_files(
        repo,
        {
            "cfg.py": (
                "def parse_config(limit: int) -> float:\n"
                "    return 10.0 / limit\n"
            ),
        },
    )
    report = run_change_witness(repo, "base_ref", "HEAD", "Validate config in parse_config")
    assert report.verdict.kind == VerdictKind.BROKEN


def test_added_and_deleted_functions_never_wrongly_pass_as_safe(tmp_path: Path) -> None:
    repo = _init_temp_repo(
        tmp_path,
        {"ops.py": "def old_helper(count: int) -> int:\n    return count\n"},
    )
    _commit_head_files(
        repo,
        {"ops.py": "def new_helper(count: int) -> int:\n    return count + 1\n"},
    )
    report = run_change_witness(
        repo, "base_ref", "HEAD", "Fix AttributeError in new_helper"
    )
    assert report.verdict.kind == VerdictKind.QUESTION
    assert any("added" in each_gap for each_gap in report.all_unobservable_targets)


def test_unobservable_file_never_wrongly_passes_as_safe(tmp_path: Path) -> None:
    repo = _init_temp_repo(
        tmp_path,
        {"config/settings.yaml": "timeout: 5\n"},
    )
    _commit_head_files(
        repo,
        {"config/settings.yaml": "timeout: 500\n"},
    )
    report = run_change_witness(repo, "base_ref", "HEAD", "Adjust settings")
    assert report.verdict.kind == VerdictKind.QUESTION
    assert "config/settings.yaml" in report.all_unobservable_targets


def test_syntax_error_in_head_is_broken(tmp_path: Path) -> None:
    repo = _init_temp_repo(
        tmp_path,
        {"helper.py": "def double(count: int) -> int:\n    return count * 2\n"},
    )
    _commit_head_files(
        repo,
        {"helper.py": "def double(count: int) -> int:\n    return count *\n"},
    )
    report = run_change_witness(repo, "base_ref", "HEAD", "Refactor double")
    assert report.verdict.kind == VerdictKind.BROKEN


def test_custom_probe_detects_cli_drift_and_failed_probe_stays_unobservable(
    tmp_path: Path,
) -> None:
    probe_config = json.dumps(
        {
            "probes": [
                {
                    "name": "cli-check",
                    "command": [sys.executable, "tool.py"],
                    "path_prefixes": ["tool.py"],
                }
            ]
        }
    )
    repo = _init_temp_repo(
        tmp_path,
        {
            ".pr-witness.json": probe_config,
            "tool.py": "print('status=ok')\n",
        },
    )
    _commit_head_files(repo, {"tool.py": "print('status=changed')\n"})
    report = run_change_witness(repo, "base_ref", "HEAD", "Refactor tool script")
    assert report.verdict.kind == VerdictKind.BROKEN
    assert report.verdict.before_summary == "exit=0 stdout='status=ok\\n'"
    assert report.verdict.after_summary == "exit=0 stdout='status=changed\\n'"


def test_cli_exit_codes_and_json_output(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = _init_temp_repo(
        tmp_path,
        {"calc.py": "def add_one(count: int) -> int:\n    return count + 1\n"},
    )
    _commit_head_files(
        repo,
        {"calc.py": "def add_one(count: int) -> int:\n    return 1 + count\n"},
    )
    exit_code = cli_main(
        [
            "--repo",
            str(repo),
            "--base",
            "base_ref",
            "--head",
            "HEAD",
            "--request",
            "Refactor add_one",
            "--json",
        ]
    )
    assert exit_code == SAFE_EXIT_CODE
    captured = capsys.readouterr()
    parsed = json.loads(captured.out)
    assert parsed["verdict"]["kind"] == "safe"

    _commit_head_files(
        repo,
        {"calc.py": "def add_one(count: int) -> int:\n    return count + 2\n"},
    )
    broken_exit = cli_main(
        [
            "--repo",
            str(repo),
            "--base",
            "base_ref",
            "--head",
            "HEAD",
            "--request",
            "Refactor add_one",
        ]
    )
    assert broken_exit == BROKEN_EXIT_CODE

    question_exit = cli_main(
        [
            "--repo",
            str(repo),
            "--base",
            "base_ref",
            "--head",
            "HEAD",
            "--request",
            "Tweak calc",
        ]
    )
    assert question_exit == QUESTION_EXIT_CODE


def test_planted_bug_benchmark_catches_all_bugs_with_zero_wrong_passes(
    tmp_path: Path,
) -> None:
    all_planted_bugs = [
        (
            "off_by_one",
            "def is_adult(age: int) -> bool:\n    return age >= 18\n",
            "def is_adult(age: int) -> bool:\n    return age > 18\n",
            "Refactor is_adult",
            '{"symbol": "is_adult", "args": [18], "kwargs": {}}\n',
        ),
        (
            "swapped_sign",
            "def net_delta(left: int, right: int) -> int:\n    return left - right\n",
            "def net_delta(left: int, right: int) -> int:\n    return right - left\n",
            "Refactor net_delta",
            "",
        ),
        (
            "dropped_empty_guard",
            "def first_char(text: str) -> str:\n    return text[0] if text else ''\n",
            "def first_char(text: str) -> str:\n    return text[0]\n",
            "Clean up first_char",
            "",
        ),
        (
            "zero_division_regression",
            "def avg_pair(total: int, count: int) -> float:\n    return total / count if count else 0.0\n",
            "def avg_pair(total: int, count: int) -> float:\n    return total / count\n",
            "Simplify avg_pair",
            "",
        ),
        (
            "wrong_default_branch",
            "def label_sign(num: int) -> str:\n    return 'neg' if num < 0 else 'nonneg'\n",
            "def label_sign(num: int) -> str:\n    return 'neg' if num <= 0 else 'nonneg'\n",
            "Refactor label_sign",
            "",
        ),
        (
            "dropped_strip",
            "def clean_name(name: str) -> str:\n    return name.strip()\n",
            "def clean_name(name: str) -> str:\n    return name\n",
            "Refactor clean_name",
            "",
        ),
        (
            "missing_key_crash",
            "def read_limit(config: dict) -> int:\n    return int(config.get('limit', 0))\n",
            "def read_limit(config: dict) -> int:\n    return int(config['limit'])\n",
            "Update read_limit",
            "",
        ),
        (
            "boolean_inversion",
            "def allow_run(enabled: bool) -> bool:\n    return bool(enabled)\n",
            "def allow_run(enabled: bool) -> bool:\n    return not bool(enabled)\n",
            "Improve allow_run",
            "",
        ),
        (
            "syntax_break",
            "def square(num: int) -> int:\n    return num * num\n",
            "def square(num: int) -> int:\n    return num *\n",
            "Refactor square",
            "",
        ),
        (
            "list_mutation_drop",
            "def count_items(all_entries: list) -> int:\n    return len(all_entries)\n",
            "def count_items(all_entries: list) -> int:\n    return len(all_entries) + 1\n",
            "Adjust count_items",
            "",
        ),
    ]
    caught_count = 0
    wrong_pass_count = 0
    for each_name, each_old, each_new, each_request, each_corpus in all_planted_bugs:
        case_dir = tmp_path / each_name
        case_dir.mkdir()
        all_base_files: dict[str, str | bytes] = {"mod.py": each_old}
        if each_corpus:
            all_base_files[".pr-witness/corpus/case.jsonl"] = each_corpus
        repo = _init_temp_repo(case_dir, all_base_files)
        _commit_head_files(repo, {"mod.py": each_new})
        report = run_change_witness(repo, "base_ref", "HEAD", each_request)
        if report.verdict.kind == VerdictKind.SAFE:
            wrong_pass_count += 1
        else:
            caught_count += 1

    assert wrong_pass_count == 0
    assert caught_count == len(all_planted_bugs)


def test_signature_regression_removing_default_is_caught(tmp_path: Path) -> None:
    repo = _init_temp_repo(
        tmp_path,
        {
            "sig.py": (
                "def scale(count: int, factor: int = 2) -> int:\n"
                "    return count * factor\n"
            ),
        },
    )
    _commit_head_files(
        repo,
        {
            "sig.py": (
                "def scale(count: int, factor: int) -> int:\n"
                "    return count * factor\n"
            ),
        },
    )
    report = run_change_witness(repo, "base_ref", "HEAD", "Refactor scale")
    assert report.verdict.kind == VerdictKind.BROKEN


def test_escaped_probe_image_path_fails_closed_as_broken(tmp_path: Path) -> None:
    probe_config = json.dumps(
        {
            "probes": [
                {
                    "name": "escape-check",
                    "command": [sys.executable, "-c", "print('ok')"],
                    "output_images": ["../outside.png"],
                    "path_prefixes": ["app.py"],
                }
            ]
        }
    )
    repo = _init_temp_repo(
        tmp_path,
        {
            ".pr-witness.json": probe_config,
            "app.py": "def ping(count: int) -> int:\n    return count\n",
        },
    )
    _commit_head_files(
        repo,
        {"app.py": "def ping(count: int) -> int:\n    return count + 0\n"},
    )
    report = run_change_witness(repo, "base_ref", "HEAD", "Refactor ping")
    assert report.verdict.kind == VerdictKind.BROKEN


def test_inverted_requested_exception_routes_to_question_not_safe(tmp_path: Path) -> None:
    repo = _init_temp_repo(
        tmp_path,
        {"age.py": "def parse_age(age: int) -> int:\n    return age\n"},
    )
    _commit_head_files(
        repo,
        {
            "age.py": (
                "def parse_age(age: int) -> int:\n"
                "    if age > 0:\n"
                "        raise ValueError('bad')\n"
                "    return age\n"
            ),
        },
    )
    report = run_change_witness(
        repo,
        "base_ref",
        "HEAD",
        "Reject negative age with ValueError in parse_age",
    )
    assert report.verdict.kind == VerdictKind.QUESTION


def test_parameterized_container_type_hints_receive_containers(tmp_path: Path) -> None:
    repo = _init_temp_repo(
        tmp_path,
        {
            "agg.py": (
                "def sum_positive(all_nums: list[int]) -> int:\n"
                "    return sum(each_num for each_num in all_nums if each_num > 0)\n"
            ),
        },
    )
    _commit_head_files(
        repo,
        {
            "agg.py": (
                "def sum_positive(all_nums: list[int]) -> int:\n"
                "    return sum(all_nums)\n"
            ),
        },
    )
    report = run_change_witness(repo, "base_ref", "HEAD", "Refactor sum_positive")
    assert report.verdict.kind == VerdictKind.BROKEN


def test_failing_probe_on_both_sides_does_not_clear_unobservable_gap(
    tmp_path: Path,
) -> None:
    probe_config = json.dumps(
        {
            "probes": [
                {
                    "name": "broken-probe",
                    "command": [sys.executable, "-c", "import sys; sys.exit(2)"],
                    "path_prefixes": ["config/"],
                }
            ]
        }
    )
    repo = _init_temp_repo(
        tmp_path,
        {
            ".pr-witness.json": probe_config,
            "config/app.yaml": "timeout: 5\n",
        },
    )
    _commit_head_files(repo, {"config/app.yaml": "timeout: 10\n"})
    report = run_change_witness(repo, "base_ref", "HEAD", "Refactor config")
    assert report.verdict.kind == VerdictKind.QUESTION
    assert "probe::broken-probe" in report.all_unobservable_targets


def _dummy_input(label: str = "main.py::parse") -> WitnessInput:
    return WitnessInput(
        target_label=label,
        origin=InputOrigin.GENERATED,
        all_positional_arguments=(0,),
        all_keyword_arguments=(),
        source_note="unit",
    )


def test_timeout_to_crash_classifies_as_exception_changed_not_fix() -> None:
    before = ExecutionObservation(
        did_succeed=False, did_load=True, did_timeout=True, exception_type="TimeoutError"
    )
    after = ExecutionObservation(
        did_succeed=False, did_load=True, did_timeout=False, exception_type="ZeroDivisionError"
    )
    assert classify_observation_pair(before, after) == ChangeKind.EXCEPTION_CHANGED
    verdict = render_verdict(
        "Fix TimeoutError in parse",
        1,
        (BehaviorChange("main.py::parse", ChangeKind.EXCEPTION_CHANGED, _dummy_input(), before, after),),
        (),
        (),
        (),
    )
    assert verdict.kind == VerdictKind.QUESTION


def test_cross_module_fix_crash_does_not_match_request() -> None:
    before = ExecutionObservation(did_succeed=False, did_load=True, exception_type="ValueError")
    after = ExecutionObservation(did_succeed=True, did_load=True, return_repr="1")
    change = BehaviorChange("other/helper.py::parse", ChangeKind.FIX_CRASH, _dummy_input("other/helper.py::parse"), before, after)
    verdict = render_verdict("Fix ValueError in main.py::parse", 1, (change,), (), (), ())
    assert verdict.kind == VerdictKind.QUESTION


def test_negated_raise_intent_stays_broken_and_negated_refactor_is_bugfix() -> None:
    assert classify_request_intent("Fix ZeroDivisionError in foo (not a refactor)") == RequestIntent.BUGFIX
    assert classify_request_intent("Fix ZeroDivisionError in foo (doesn't refactor)") == RequestIntent.BUGFIX
    before = ExecutionObservation(did_succeed=True, did_load=True, return_repr="0")
    after = ExecutionObservation(did_succeed=False, did_load=True, exception_type="ValueError")
    change = BehaviorChange("foo.py::foo", ChangeKind.REGRESSION_CRASH, _dummy_input("foo.py::foo"), before, after)
    verdict = render_verdict("Fix foo so it does not raise ValueError", 1, (change,), (), (), ())
    assert verdict.kind == VerdictKind.BROKEN
    contraction_verdict = render_verdict("Fix foo so it doesn't raise ValueError", 1, (change,), (), (), ())
    assert contraction_verdict.kind == VerdictKind.BROKEN
    piano_verdict = render_verdict("Fix foo: for piano raise ValueError", 1, (change,), (), (), ())
    assert piano_verdict.kind == VerdictKind.QUESTION


def test_bugfix_with_zero_observed_changes_asks_question() -> None:
    verdict = render_verdict("Fix crash in divide", 12, (), (), (), ())
    assert verdict.kind == VerdictKind.QUESTION


def test_targets_catch_broken_test_file_non_utf8_and_redefined_function(
    tmp_path: Path,
) -> None:
    base_root = tmp_path / "base"
    head_root = tmp_path / "head"
    base_root.mkdir()
    head_root.mkdir()
    (base_root / "dup.py").write_text("def foo():\n    return 1\nX = foo()\ndef foo():\n    return 2\n", encoding=UTF8_ENCODING)
    (head_root / "dup.py").write_text("def foo():\n    return 9\nX = foo()\ndef foo():\n    return 2\n", encoding=UTF8_ENCODING)
    (head_root / "test_broken.py").write_text("def bad(:\n", encoding=UTF8_ENCODING)
    (head_root / "bad_bytes.py").write_bytes(b"def f(): return '\xff'\n")
    discovery = discover_changed_targets(
        base_root,
        head_root,
        (
            ChangedFile("dup.py", "M"),
            ChangedFile("test_broken.py", "A"),
            ChangedFile("bad_bytes.py", "A"),
        ),
    )
    all_error_paths = {each_path for each_path, _err in discovery.all_syntax_errors}
    assert "test_broken.py" in all_error_paths
    assert "bad_bytes.py" in all_error_paths
    assert "dup.py::foo (redefined)" in discovery.all_unobservable_files


def test_failing_runs_with_different_stdout_detect_change() -> None:
    before = ExecutionObservation(
        did_succeed=False, did_load=True, exception_type="ValueError", stdout_text="a", stdout_digest="d1"
    )
    after = ExecutionObservation(
        did_succeed=False, did_load=True, exception_type="ValueError", stdout_text="b", stdout_digest="d2"
    )
    assert classify_observation_pair(before, after) == ChangeKind.EXCEPTION_CHANGED


def test_probe_prefix_respects_path_segment_boundary() -> None:
    assert _matches_path_prefix("src/app/main.yaml", "src/app")
    assert not _matches_path_prefix("src/app_other.yaml", "src/app")
    all_gaps = ("src/app/main.yaml", "src/app_other.yaml", "src/app/mod.py::func (signature changed)")
    assert _filter_covered_gaps(all_gaps, ("src/app",)) == (
        "src/app_other.yaml",
        "src/app/mod.py::func (signature changed)",
    )


def test_safe_join_in_root_rejects_drive_and_root_relative_paths(tmp_path: Path) -> None:
    resolved_root = tmp_path.resolve()
    assert safe_join_in_root(resolved_root, "nested/file.png") is not None
    assert safe_join_in_root(resolved_root, "../escape.png") is None
    assert safe_join_in_root(resolved_root, "/root.png") is None
    if sys.platform == "win32":
        assert safe_join_in_root(resolved_root, r"\root.png") is None
        assert safe_join_in_root(resolved_root, "C:relative.png") is None


def test_visual_ignores_metadata_only_diff_and_avoids_artifact_collisions(
    tmp_path: Path,
) -> None:
    base_root = tmp_path / "base"
    head_root = tmp_path / "head"
    artifacts = tmp_path / "artifacts"
    for each_rel in ("meta.png", "a/b_c.png", "a_b/c.png"):
        (base_root / each_rel).parent.mkdir(parents=True, exist_ok=True)
        (head_root / each_rel).parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGBA", (8, 8), (10, 20, 30, 255)).save(base_root / each_rel)
    info = PngInfo()
    info.add_text("author", "test")
    Image.new("RGBA", (8, 8), (10, 20, 30, 255)).save(head_root / "meta.png", pnginfo=info)
    Image.new("RGBA", (8, 8), (200, 20, 30, 255)).save(head_root / "a/b_c.png")
    Image.new("RGBA", (8, 8), (20, 200, 30, 255)).save(head_root / "a_b/c.png")
    summary = compare_visual_files(
        base_root, head_root, ("meta.png", "a/b_c.png", "a_b/c.png"), artifacts
    )
    assert summary.all_corrupt_head_images == ()
    all_paths = [each_change.relative_path for each_change in summary.all_changes]
    assert all_paths == ["a/b_c.png", "a_b/c.png"]
    all_compare_paths = [each_change.comparison_image_path for each_change in summary.all_changes]
    assert len(set(all_compare_paths)) == 2
    assert all(each_path is not None and not each_path.endswith(".png.png") for each_path in all_compare_paths)


def test_inputs_respect_max_generated_word_matching_and_keyword_dedupe() -> None:
    target = CallableTarget(
        module_path="m.py",
        module_name="m",
        symbol_name="f",
        all_parameters=(ParameterSpec("x", "int", True, "0", "positional_or_keyword"),),
        change_status="modified",
        has_signature_change=True,
        all_base_parameters=(ParameterSpec("x", "int", False, None, "positional_or_keyword"),),
    )
    assert generate_inputs_for_target(target, max_generated=0) == ()
    assert len(generate_inputs_for_target(target, max_generated=2)) <= 2
    assert all(isinstance(each_val, str) for each_val in _samples_for_parameter(ParameterSpec("message", "", False, None, "positional_or_keyword")))
    assert None not in _samples_for_parameter(ParameterSpec("s", "NonEmptyStr", False, None, "positional_or_keyword"))
    assert _input_dedupe_key((), (("b", 2), ("a", 1))) == _input_dedupe_key((), (("a", 1), ("b", 2)))


def test_recorded_inputs_handle_symbol_collision_and_import_module_check(
    tmp_path: Path,
) -> None:
    corpus_dir = tmp_path / ".pr-witness" / "corpus"
    corpus_dir.mkdir(parents=True)
    (corpus_dir / "c.jsonl").write_text('{"symbol": "parse", "args": ["x"]}\n', encoding=UTF8_ENCODING)
    (tmp_path / "test_unrelated.py").write_text(
        "from unrelated_pkg import parse\ndef test_u():\n    parse('unrelated')\n",
        encoding=UTF8_ENCODING,
    )
    (tmp_path / "test_pkg_a.py").write_text(
        "from pkg_a import parse\ndef test_a():\n    parse('from_a')\n",
        encoding=UTF8_ENCODING,
    )
    targets = (
        CallableTarget("pkg_a.py", "pkg_a", "parse", (), "modified"),
        CallableTarget("pkg_b.py", "pkg_b", "parse", (), "modified"),
    )
    all_inputs = load_recorded_inputs(tmp_path, targets)
    all_recorded_targets = {
        each_in.target_label for each_in in all_inputs if each_in.origin == InputOrigin.RECORDED
    }
    assert all_recorded_targets == {"pkg_a.py::parse", "pkg_b.py::parse"}
    all_test_args = {
        (each_in.target_label, each_in.all_positional_arguments)
        for each_in in all_inputs
        if each_in.origin == InputOrigin.TEST_EXTRACTED
    }
    assert all_test_args == {("pkg_a.py::parse", ("from_a",))}


def test_sanitized_environment_strips_secrets_and_pins_hash_seed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "secret-token-value")
    monkeypatch.setenv("PYTHONSTARTUP", "evil.py")
    env = _sanitized_environment()
    assert "GITHUB_TOKEN" not in env
    assert "PYTHONSTARTUP" not in env
    assert env["PYTHONHASHSEED"] == "0"
    assert env["PYTHONDONTWRITEBYTECODE"] == "1"


def test_worker_handles_noisy_stdout_and_rejects_bad_json() -> None:
    sentinel = "__WITNESS_REPLY_TEST__:"
    noisy_ok = subprocess.CompletedProcess(
        args=[], returncode=0, stdout=f'fd1-noise\n{sentinel}[{{"did_succeed": true}}]\n', stderr=""
    )
    parsed = _parse_worker_reply(noisy_ok, (_dummy_input(),), sentinel)
    assert parsed is not None and len(parsed) == 1 and parsed[0].did_succeed
    bad_shape = subprocess.CompletedProcess(
        args=[], returncode=0, stdout=f"{sentinel}[1]\n", stderr=""
    )
    rejected = _parse_worker_reply(bad_shape, (_dummy_input(),), sentinel)
    assert rejected is not None and not rejected[0].did_succeed and rejected[0].exception_type == "SubprocessError"


def test_format_observation_includes_stdout_when_returning_none() -> None:
    obs = ExecutionObservation(did_succeed=True, did_load=True, return_repr="None", stdout_text="hi")
    assert "stdout='hi'" in format_observation(obs)


def test_cli_exits_error_code_on_missing_revision(tmp_path: Path) -> None:
    repo = _init_temp_repo(tmp_path, {"a.py": "def f():\n    return 1\n"})
    exit_code = cli_main(["--repo", str(repo), "--base", "does-not-exist", "--head", "HEAD"])
    assert exit_code == ERROR_EXIT_CODE


def test_open_worktree_pair_adds_worktrees_sequentially(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lock = threading.Lock()
    active_calls = 0
    max_active_calls = 0
    all_recorded_targets: list[tuple[str, str]] = []

    def fake_run_git(_repo: Path, all_arguments: tuple[str, ...]) -> str:
        nonlocal active_calls, max_active_calls
        assert all_arguments[:3] == ("worktree", "add", "--detach")
        with lock:
            active_calls += 1
            max_active_calls = max(max_active_calls, active_calls)
            all_recorded_targets.append((Path(all_arguments[3]).name, all_arguments[4]))
        time.sleep(0.02)
        with lock:
            active_calls -= 1
        return ""

    scratch_dir = tmp_path / "scratch"
    scratch_dir.mkdir()
    monkeypatch.setattr(worktree_module, "_run_git", fake_run_git)
    monkeypatch.setattr(worktree_module, "_cleanup_worktrees", lambda *_args: None)
    monkeypatch.setattr(worktree_module.tempfile, "mkdtemp", lambda prefix="": str(scratch_dir))
    with open_worktree_pair(tmp_path, "base-sha", "head-sha") as pair:
        assert pair.base_path.name == "base"
        assert pair.head_path.name == "head"
    assert max_active_calls == 1
    assert all_recorded_targets == [("base", "base-sha"), ("head", "head-sha")]

