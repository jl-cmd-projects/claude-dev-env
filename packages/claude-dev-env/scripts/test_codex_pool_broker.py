"""Checks of ``codex_pool_broker.main`` run in this process, for orderings a separate-process run cannot pin down."""

from __future__ import annotations

import json
import time
from collections.abc import Sequence
from functools import partial
from pathlib import Path

import codex_pool_broker
import codex_pool_ledger as pool_ledger
import codex_pool_policy as policy
import pytest
from account_broker_support import Account, Meters, Product, Reading

HOUR_SECONDS = 3600
WAIT_EXIT_CODE = 3


def _seed_running_reservation(ledger: pool_ledger.FileLedger, now: int) -> None:
    def add_reservation(all_ledger: dict[str, object]) -> None:
        all_ledger["reservations"]["res-running"] = {
            "reservation_id": "res-running",
            "job_id": "review-pr-0",
            "workload": "review",
            "account": "team-mel",
            "canonical_account": "team-mel",
            "funding": "included",
            "estimate": None,
            "started_at": now,
            "heartbeat_at": now,
            "expires_at": now + HOUR_SECONDS,
        }

    pool_ledger.update_ledger(ledger, add_reservation)


def test_should_read_meters_again_when_a_release_lands_between_the_meter_read_and_the_reservation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CODEX_POOL_STATE_DIR", str(tmp_path / "pool-state"))
    now = int(time.time())
    reset_at = policy.moment(now + 4 * HOUR_SECONDS)
    account = Account(Product.CODEX, "team-mel", tmp_path / "team-mel")
    ledger = pool_ledger.default_ledger()
    _seed_running_reservation(ledger, now)
    all_weekly_readings = iter([60.0, 0.0])
    all_weekly_used: list[float] = []

    def read_with_a_release_landing(
        all_accounts: Sequence[Account], read_at: int
    ) -> list[policy.PoolAccount]:
        weekly_left = next(all_weekly_readings)
        if not all_weekly_used:
            release_in = partial(
                codex_pool_broker._release_in,
                reservation_id="res-running",
                outcome_name="failed",
                detail=None,
                reading=None,
                now=read_at,
            )
            pool_ledger.update_ledger(ledger, release_in)
        all_weekly_used.append(weekly_left)
        meters = Meters(100.0, reset_at, weekly_left, reset_at, "team")
        reading = Reading(account, meters, None, policy.moment(read_at))
        return [policy.PoolAccount(account, "team-mel", reading, meters, None)]

    monkeypatch.setattr(policy, "pool_roster", lambda eligible_text: [account])
    monkeypatch.setattr(policy, "read_pool_accounts", read_with_a_release_landing)

    exit_code = codex_pool_broker.main(
        [
            "select",
            "--product",
            "codex",
            "--job-id",
            "review-pr-1",
            "--workload",
            "review",
        ]
    )
    decision = json.loads(capsys.readouterr().out)["decision"]

    assert (exit_code, decision["action"], decision["wait_cause"]) == (
        WAIT_EXIT_CODE,
        "wait",
        "no_room",
    )
    assert all_weekly_used == [60.0, 0.0]
    assert ledger.load()[0]["reservations"] == {}
