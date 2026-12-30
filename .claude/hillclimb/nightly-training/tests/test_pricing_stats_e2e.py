"""Unit and CLI end-to-end tests for nightly training models, pricing, and paired statistics."""

from __future__ import annotations

import json
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

NIGHTLY_ROOT = Path(__file__).resolve().parent.parent
if str(NIGHTLY_ROOT) not in sys.path:
    sys.path.insert(0, str(NIGHTLY_ROOT))

from models import (
    HiddenTestBundle,
    ReactionHypothesis,
    SetupConfig,
    TaskSpec,
    TrialOutcome,
)
from paired_stats import (
    evaluate_holdout_target,
    evaluate_pair,
    exact_mcnemar_two_sided_p,
)
from pricing import price_tokens, summarize_token_reduction_dollars

REPO_ROOT = NIGHTLY_ROOT.parent.parent.parent


def _make_outcome(
    task_id: str,
    setup_name: str,
    setup_digest: str,
    model: str,
    passed: bool,
    cost_usd: Decimal,
    *,
    requests: int = 4,
    duration_seconds: float = 1.0,
    account_name: str | None = None,
) -> TrialOutcome:
    return TrialOutcome(
        task_id,
        setup_name,
        setup_digest,
        model,
        passed,
        cost_usd,
        100,
        0,
        0,
        100,
        requests,
        duration_seconds,
        "success",
        None,
        account_name,
    )


def test_models_validate_literal_fields_and_roundtrip() -> None:
    base_spec = {
        "task_id": "pr-1",
        "pr_number": 1,
        "merged_at": "2026-12-01T00:00:00Z",
        "split": "train",
        "base_commit": "a" * 40,
        "prompt": "fix",
        "test_runner": "pytest",
        "production_paths": ["a.py"],
    }
    parsed_spec = TaskSpec.from_dict(base_spec)
    assert TaskSpec.from_dict(parsed_spec.to_dict()) == parsed_spec
    with pytest.raises(ValueError, match="split"):
        TaskSpec.from_dict({**base_spec, "split": "invalid"})
    with pytest.raises(ValueError, match="test_runner"):
        TaskSpec.from_dict({**base_spec, "test_runner": "cargo"})

    valid_bundle = {
        "task_id": "pr-1",
        "fix_commit": "b" * 40,
        "split": "train",
        "test_files": ["test_a.py"],
        "test_commands": [["pytest"]],
        "test_patch_sha256": "0",
        "gold_patch_sha256": "0",
        "verified_fail_at_base": True,
        "verified_pass_at_gold": True,
    }
    parsed_bundle = HiddenTestBundle.from_dict(valid_bundle)
    assert HiddenTestBundle.from_dict(parsed_bundle.to_dict()) == parsed_bundle
    with pytest.raises(ValueError, match="split"):
        HiddenTestBundle.from_dict({**valid_bundle, "split": "bogus"})

    base_setup = {
        "name": "base",
        "model": "opus",
        "reasoning_effort": "high",
        "built_in_tools": None,
        "mcp_servers": "none",
        "enabled_hooks": [],
        "enabled_rules": [],
        "enabled_skills": [],
        "enabled_plugins": [],
    }
    cfg_a = SetupConfig.from_dict(base_setup)
    cfg_b = SetupConfig.from_dict({**base_setup, "name": "renamed"})
    assert cfg_a.config_digest == cfg_b.config_digest
    assert SetupConfig.from_dict(cfg_a.to_dict()) == cfg_a
    with pytest.raises(ValueError, match="reasoning_effort"):
        SetupConfig.from_dict({**base_setup, "reasoning_effort": "turbo"})
    with pytest.raises(ValueError, match="mcp_servers"):
        SetupConfig.from_dict({**base_setup, "mcp_servers": "all"})

    outcome = _make_outcome(
        "pr-1", "base", cfg_a.config_digest, "opus", True, Decimal("0.25")
    )
    assert TrialOutcome.from_dict(outcome.to_dict()) == outcome

    reaction = ReactionHypothesis.from_dict(
        {
            "reaction_id": "r1",
            "created_at": "2026-12-01T00:00:00Z",
            "note": "drop rule",
            "reasoning_effort": "medium",
        }
    )
    assert ReactionHypothesis.from_dict(reaction.to_dict()) == reaction
    with pytest.raises(ValueError, match="reasoning_effort"):
        ReactionHypothesis.from_dict(
            {
                "reaction_id": "r1",
                "created_at": "2026-12-01T00:00:00Z",
                "note": "bad effort",
                "reasoning_effort": "ultra",
            }
        )


def test_pricing_reflects_cache_discount_and_reprices_committed_records() -> None:
    high_write = price_tokens("claude-sonnet-5-5", 100, 10_000, 40_000, 200)
    low_write = price_tokens("claude-sonnet-5-5", 100, 2_000, 60_000, 200)
    assert low_write.total_usd < high_write.total_usd

    with pytest.raises(ValueError, match="non-negative"):
        price_tokens("claude-sonnet-5-5", -1, 0, 0, 0)
    with pytest.raises(KeyError, match="Unknown model"):
        price_tokens("unknown-model-x", 10, 0, 0, 0)

    rows = summarize_token_reduction_dollars(
        REPO_ROOT / ".claude" / "hillclimb" / "token-reduction"
    )
    by_key = {(each_row["harness"], each_row["arm"]): each_row for each_row in rows}
    assert ("claude-code", "batched-turns-s1") in by_key
    assert ("claude-code", "tool-output-compaction-s1") in by_key
    assert Decimal(
        str(by_key[("claude-code", "tool-output-compaction-s1")]["total_usd"])
    ) < Decimal(str(by_key[("claude-code", "batched-turns-s1")]["total_usd"]))


def test_pricing_aliases_and_5_6_models() -> None:
    for each_model in (
        "opus",
        "sonnet",
        "haiku",
        "fable",
        "claude-opus-5-6",
        "claude-sonnet-5-6",
        "claude-haiku-5-6",
    ):
        assert price_tokens(each_model, 1000, 1000, 1000, 1000).total_usd > Decimal(0)


def test_evaluator_paired_verdicts_and_holdout_target() -> None:
    assert abs(exact_mcnemar_two_sided_p(10, 0) - (2 / 1024)) < 1e-9
    base = [
        _make_outcome(
            f"t-{i}", "base", "b1", "claude-opus-5-5", i < 16, Decimal("1.00")
        )
        for i in range(20)
    ]
    cand_4x = [
        _make_outcome(
            f"t-{i}", "cand", "c1", "claude-sonnet-5-5", i < 16, Decimal("0.25")
        )
        for i in range(20)
    ]
    verdict = evaluate_pair(base, cand_4x, min_pairs=20)
    assert verdict.verdict == "keep"
    assert verdict.gain_ratio == Decimal(4)

    holdout_pass = evaluate_holdout_target(
        base, cand_4x, target_gain_ratio=Decimal("4.0")
    )
    assert holdout_pass["goal_met"] is True
    assert holdout_pass["cost_target_met"] is True

    cand_worse = [
        _make_outcome(
            f"t-{i}", "cand-bad", "c2", "claude-haiku-5-5", i < 10, Decimal("0.10")
        )
        for i in range(20)
    ]
    assert evaluate_pair(base, cand_worse, min_pairs=20).verdict == "revert"
    assert (
        evaluate_holdout_target(base, cand_worse, target_gain_ratio=Decimal("4.0"))[
            "goal_met"
        ]
        is False
    )


def test_max_pass_rate_drop_defaults_to_zero() -> None:
    base = [
        _make_outcome(f"t-{i}", "base", "b1", "opus", i < 16, Decimal("1.00"))
        for i in range(20)
    ]
    cand = [
        _make_outcome(f"t-{i}", "cand", "c1", "sonnet", i < 15, Decimal("0.10"))
        for i in range(20)
    ]
    verdict = evaluate_pair(base, cand, min_pairs=20)
    assert verdict.verdict == "revert"
    assert verdict.pass_rate_delta < 0


def test_paired_stats_avoids_repeating_decimal_truncation() -> None:
    single_base = [_make_outcome("t-0", "base", "b1", "opus", True, Decimal("3.00"))]
    single_cand = [_make_outcome("t-0", "cand", "c1", "sonnet", True, Decimal("0.75"))]
    single_verdict = evaluate_pair(
        single_base, single_cand, min_pairs=1, min_gain_ratio=Decimal("4.0")
    )
    assert single_verdict.gain_ratio == Decimal("4")
    assert single_verdict.verdict == "keep"

    triple_base = [
        _make_outcome(
            f"t-{each_index}",
            "base",
            "b1",
            "opus",
            True,
            Decimal("0.34") if each_index == 0 else Decimal("0.33"),
        )
        for each_index in range(3)
    ]
    triple_cand = [
        _make_outcome(
            f"t-{each_index}",
            "cand",
            "c1",
            "sonnet",
            True,
            Decimal("0.09") if each_index == 0 else Decimal("0.08"),
        )
        for each_index in range(3)
    ]
    holdout = evaluate_holdout_target(
        triple_base, triple_cand, target_gain_ratio=Decimal("4.0")
    )
    assert holdout["cost_target_met"] is True
    assert holdout["goal_met"] is True


def test_cli_reprice_token_reduction_e2e() -> None:
    token_reduction_dir = REPO_ROOT / ".claude" / "hillclimb" / "token-reduction"
    proc = subprocess.run(
        [
            sys.executable,
            str(NIGHTLY_ROOT / "pricing.py"),
            "--reprice-token-reduction",
            str(token_reduction_dir),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    rows = json.loads(proc.stdout)
    by_key = {(each_row["harness"], each_row["arm"]): each_row for each_row in rows}
    assert ("claude-code", "batched-turns-s1") in by_key
    assert ("claude-code", "tool-output-compaction-s1") in by_key
    assert Decimal(
        str(by_key[("claude-code", "tool-output-compaction-s1")]["total_usd"])
    ) < Decimal(str(by_key[("claude-code", "batched-turns-s1")]["total_usd"]))
