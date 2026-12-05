from pathlib import Path

import pytest
from proof_eval_support import spend
from proof_eval_support.config.constants import RUN_BUDGET_USD, SPEND_CAP_USD


def test_spend_ledger_counts_running_sessions_against_the_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        spend, "total_spend_usd", lambda: SPEND_CAP_USD - 2.5 * RUN_BUDGET_USD
    )
    ledger = spend.SpendLedger()

    assert [ledger.hold(), ledger.hold(), ledger.hold()] == [True, True, False]
    ledger.release()
    assert ledger.hold() is True


def test_total_spend_usd_adds_scored_rows_and_error_rows(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "baseline").mkdir()
    (tmp_path / "baseline" / "results.jsonl").write_text(
        '{"meta": {"cost_usd": 0.25}}\n', encoding="utf-8"
    )
    (tmp_path / "baseline" / "errors.jsonl").write_text(
        '{"detail": {"detail": "x", "cost_usd": 0.5}, "meta": {}}\n', encoding="utf-8"
    )
    monkeypatch.setattr(spend, "FLOW_ROOT", tmp_path)

    assert spend.total_spend_usd() == 0.75


def test_total_spend_usd_leaves_out_a_regraded_copy_of_a_paid_row(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "baseline").mkdir()
    (tmp_path / "baseline" / "results.jsonl").write_text(
        '{"meta": {"cost_usd": 0.25, "regraded_from": "superseded-baseline-3"}}\n',
        encoding="utf-8",
    )
    (tmp_path / "superseded-baseline-3").mkdir()
    (tmp_path / "superseded-baseline-3" / "results.jsonl").write_text(
        '{"meta": {"cost_usd": 0.25}}\n', encoding="utf-8"
    )
    monkeypatch.setattr(spend, "FLOW_ROOT", tmp_path)

    assert spend.total_spend_usd() == 0.25
