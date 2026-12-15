"""End-to-end checks of the broker's pooled Codex selection, driven as separate processes.

Each test lays out a Codex profiles root with four account homes, a saved
roster, and a stand-in ``codex`` executable on ``PATH`` that answers the
``account/rateLimits/read`` call from a meter file in each home. It then runs
``account_broker.py pool ...`` in new Python processes, the way a workload
would, and reads what the next process sees. The run reaches
``codex_pool_broker``, ``codex_pool_ledger``, ``codex_account_choice``,
``account_broker_support`` and ``codex_account_meters`` through the broker's
own entry point.

::

    team-mel, team-jon  team plan homes
    personal            a directory link to the codex-3 home (one account)
    editor              plus plan home
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path

import pytest

BROKER_SCRIPT = Path(__file__).resolve().parent / "account_broker.py"
LIVE_HOME = Path.home()
ALL_LIVE_ACCOUNT_FOLDER_NAMES = (
    ".claude",
    ".codex",
    ".codex-profiles",
    ".claude-profiles",
)
ALL_ROSTER_NAMES = ("team-mel", "team-jon", "personal", "editor")
ALL_HOME_FOLDER_NAMES = ("team-mel", "team-jon", "codex-3", "editor")
ALL_CODEX_FILE_NAMES = ("codex", "codex.exe", "codex.cmd", "codex.bat")
ALL_CLEARED_VARIABLES = (
    "CODEX_ACCOUNT_PROFILES",
    "CODEX_WEEKLY_FLOOR_DISABLED",
    "CLAUDE_CODE_REMOTE",
)
METER_FILE_NAME = "standin-meter.json"
READ_LOG_FILE_NAME = "standin-reads.log"
JSON_ENCODING = "utf-8-sig"
PROCESS_TIMEOUT_SECONDS = 240
SIMULTANEOUS_JOB_COUNT = 20
HOUR_SECONDS = 3600
WAIT_EXIT_CODE = 3
NO_USABLE_ACCOUNT_EXIT_CODE = 4

STANDIN_CODEX_SOURCE = """
import json
import os
import sys
from pathlib import Path

home = Path(os.environ["CODEX_HOME"])
with open(home / "standin-reads.log", "a", encoding="utf-8") as read_log:
    read_log.write("read\\n")
meter_path = home / "standin-meter.json"
for each_line in sys.stdin:
    message = json.loads(each_line)
    if message.get("id") == 1:
        print(json.dumps({"id": 1, "result": {}}), flush=True)
    if message.get("id") != 2:
        continue
    if not meter_path.is_file():
        print(json.dumps({"id": 2, "error": {"message": "stand-in meter missing"}}), flush=True)
        break
    meter = json.loads(meter_path.read_text(encoding="utf-8-sig"))
    if "error" in meter:
        print(json.dumps({"id": 2, "error": {"message": meter["error"]}}), flush=True)
        break
    limits = {
        "primary": {"usedPercent": meter["session_used"], "windowDurationMins": 300, "resetsAt": meter["session_reset"]},
        "secondary": {"usedPercent": meter["weekly_used"], "windowDurationMins": 10080, "resetsAt": meter["weekly_reset"]},
        "planType": meter["plan"],
    }
    if meter.get("credit_balance"):
        limits["credits"] = {"hasCredits": True, "unlimited": False, "balance": str(meter["credit_balance"])}
    print(json.dumps({"id": 2, "result": {"rateLimits": limits}}), flush=True)
    break
"""


def _read_json(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding=JSON_ENCODING))


class PoolWorld:
    """A per-test profiles root, broker state, pool state directory and stand-in Codex."""

    def __init__(self, root: Path, now: int) -> None:
        self.root = root
        self.now = now
        self.home = root / "home"
        self.profiles_root = self.home / ".codex-profiles"
        self.pool_state = root / "pool-state"
        self.bin_directory = root / "standin-bin"
        self.readings_directory = root / "published-readings"
        self.roster_path = self.profiles_root / "account-launchers.json"
        self.broker_state_path = self.home / ".claude" / "account-broker" / "state.json"

    def home_of(self, folder_name: str) -> Path:
        return self.profiles_root / folder_name

    def set_meter(
        self,
        folder_name: str,
        *,
        weekly_left: float,
        session_left: float = 100.0,
        plan: str = "team",
        credit_balance: float = 0.0,
        session_reset_hours: float = 4.0,
        weekly_reset_hours: float | None = 72.0,
    ) -> None:
        meter = {
            "session_used": 100.0 - session_left,
            "weekly_used": 100.0 - weekly_left,
            "session_reset": self.now + int(session_reset_hours * HOUR_SECONDS),
            "weekly_reset": None
            if weekly_reset_hours is None
            else self.now + int(weekly_reset_hours * HOUR_SECONDS),
            "plan": plan,
            "credit_balance": credit_balance,
        }
        (self.home_of(folder_name) / METER_FILE_NAME).write_text(
            json.dumps(meter), encoding="utf-8"
        )

    def break_meter(
        self, folder_name: str, message: str = "stand-in usage endpoint timed out"
    ) -> None:
        (self.home_of(folder_name) / METER_FILE_NAME).write_text(
            json.dumps({"error": message}), encoding="utf-8"
        )

    def read_count(self, folder_name: str) -> int:
        read_log = self.home_of(folder_name) / READ_LOG_FILE_NAME
        if not read_log.is_file():
            return 0
        return len(read_log.read_text(encoding="utf-8").splitlines())

    def search_path(self) -> str:
        all_path_folders = [
            each_folder
            for each_folder in os.environ.get("PATH", "").split(os.pathsep)
            if each_folder
            and not any(
                (Path(each_folder) / each_name).is_file()
                for each_name in ALL_CODEX_FILE_NAMES
            )
        ]
        return os.pathsep.join([str(self.bin_directory), *all_path_folders])

    def environment(self, **all_overrides: str) -> dict[str, str]:
        environment = {
            each_name: each_value
            for each_name, each_value in os.environ.items()
            if each_name not in ALL_CLEARED_VARIABLES
        }
        environment.update(
            {
                "HOME": str(self.home),
                "USERPROFILE": str(self.home),
                "CLAUDE_CONFIG_DIR": str(self.home / ".claude"),
                "CODEX_HOME": str(self.root / "unused-codex-home"),
                "CODEX_PROFILES_ROOT": str(self.profiles_root),
                "CODEX_POOL_STATE_DIR": str(self.pool_state),
                "CLAUDE_USAGE_READINGS_DIR": str(self.readings_directory),
                "PYTHONDONTWRITEBYTECODE": "1",
                "PATH": self.search_path(),
            }
        )
        environment.update(all_overrides)
        return environment

    def command(self, *arguments: str) -> list[str]:
        return [sys.executable, str(BROKER_SCRIPT), "pool", *arguments]

    def run(
        self, *arguments: str, **all_overrides: str
    ) -> tuple[int, dict[str, object]]:
        completed = subprocess.run(
            self.command(*arguments),
            env=self.environment(**all_overrides),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=PROCESS_TIMEOUT_SECONDS,
            check=False,
        )
        try:
            payload = json.loads(completed.stdout)
        except json.JSONDecodeError:
            pytest.fail(
                f"pool {arguments[0]} exited {completed.returncode} with no JSON: {completed.stdout!r} {completed.stderr!r}"
            )
        return completed.returncode, payload

    def select(
        self, job_id: str, *extra: str, workload: str = "review", **all_overrides: str
    ) -> tuple[int, dict[str, object]]:
        return self.run(
            "select",
            "--product",
            "codex",
            "--job-id",
            job_id,
            "--workload",
            workload,
            *extra,
            **all_overrides,
        )

    def release(self, reservation_id: str, outcome: str) -> dict[str, object]:
        exit_code, payload = self.run(
            "release",
            "--product",
            "codex",
            "--reservation-id",
            reservation_id,
            "--outcome",
            outcome,
        )
        assert exit_code == 0, payload
        return payload

    def status(self) -> dict[str, object]:
        exit_code, payload = self.run("status", "--product", "codex")
        assert exit_code == 0, payload
        return payload

    def selection_records(self) -> list[dict[str, object]]:
        records_path = self.pool_state / "codex-pool-selections.jsonl"
        return [
            json.loads(each_line)
            for each_line in records_path.read_text(encoding=JSON_ENCODING).splitlines()
        ]

    def ledger(self) -> dict[str, object]:
        return _read_json(self.pool_state / "codex-reservations.json")

    def saved_spent_marks(self) -> object:
        return _read_json(self.broker_state_path)["spent"]

    def age_cached_meters(self, seconds: int) -> None:
        state = _read_json(self.broker_state_path)
        for each_entry in state["meters"].values():
            each_entry["read_at"] -= seconds
            each_entry["measured_at"] -= seconds
        self.broker_state_path.write_text(json.dumps(state), encoding="utf-8")


def _refuse_live_path(candidate: Path) -> None:
    for each_folder_name in ALL_LIVE_ACCOUNT_FOLDER_NAMES:
        live_folder = (LIVE_HOME / each_folder_name).resolve()
        if candidate.resolve().is_relative_to(live_folder):
            pytest.fail(f"test path {candidate} sits inside the live {live_folder}")


def _write_standin_codex(bin_directory: Path) -> None:
    bin_directory.mkdir(parents=True)
    script_path = bin_directory / "standin_codex.py"
    script_path.write_text(STANDIN_CODEX_SOURCE, encoding="utf-8")
    if sys.platform == "win32":
        (bin_directory / "codex.cmd").write_text(
            f'@"{sys.executable}" "{script_path}" %*\r\n', encoding="utf-8"
        )
        return
    launcher = bin_directory / "codex"
    launcher.write_text(
        f'#!/bin/sh\nexec "{sys.executable}" "{script_path}" "$@"\n', encoding="utf-8"
    )
    launcher.chmod(0o755)


@pytest.fixture
def world(tmp_path: Path, create_directory_link: Callable[..., None]) -> PoolWorld:
    pool_world = PoolWorld(tmp_path / "pool-world", int(time.time()))
    _refuse_live_path(pool_world.root)
    for each_folder_name in ALL_HOME_FOLDER_NAMES:
        pool_world.home_of(each_folder_name).mkdir(parents=True)
    create_directory_link(
        from_link=pool_world.home_of("personal"),
        to_target=pool_world.home_of("codex-3"),
    )
    pool_world.roster_path.write_text(
        json.dumps(list(ALL_ROSTER_NAMES), indent=2) + "\n", encoding="utf-8"
    )
    pool_world.readings_directory.mkdir(parents=True)
    _write_standin_codex(pool_world.bin_directory)
    found_codex = shutil.which("codex", path=pool_world.search_path())
    if found_codex is None or Path(found_codex).parent != pool_world.bin_directory:
        pytest.fail(
            f"the stand-in codex is not the first codex on the test PATH: {found_codex}"
        )
    pool_world.set_meter("team-mel", weekly_left=60.0)
    pool_world.set_meter("team-jon", weekly_left=50.0)
    pool_world.set_meter("codex-3", weekly_left=40.0, plan="pro")
    pool_world.set_meter("editor", weekly_left=30.0, plan="plus")
    return pool_world


def _decision(payload: dict[str, object]) -> dict[str, object]:
    decision = payload["decision"]
    assert isinstance(decision, dict)
    return decision


def test_should_run_on_another_subscription_after_personal_reports_exhaustion_and_keep_the_mark_with_its_cause(
    world: PoolWorld,
) -> None:
    world.set_meter("codex-3", weekly_left=90.0, plan="pro")
    reset_at = world.now + 5 * HOUR_SECONDS

    first_exit, first = world.select("review-pr-1")
    first_decision = _decision(first)
    world.release(str(first_decision["reservation_id"]), f"exhausted:{reset_at}")
    second_exit, second = world.select("review-pr-1", "--exclude", "personal:exhausted")
    third_exit, third = world.select("review-pr-2")
    status = world.status()

    assert (
        first_exit,
        first_decision["account"],
        first_decision["canonical_account"],
    ) == (0, "personal", "codex-3")
    assert first_decision["funding"] == "included"
    assert second_exit == 0 and _decision(second)["canonical_account"] == "team-mel"
    assert third_exit == 0 and _decision(third)["canonical_account"] == "team-jon"
    assert status["spent"] == {"codex-3": {"until": reset_at, "cause": "exhausted"}}


def test_should_run_on_personal_or_editor_when_both_team_accounts_are_exhausted(
    world: PoolWorld,
) -> None:
    world.set_meter("team-mel", weekly_left=0.0)
    world.set_meter("team-jon", weekly_left=0.0)

    exit_code, payload = world.select("repair-pr-3", workload="repair")

    assert exit_code == 0
    assert _decision(payload)["canonical_account"] == "codex-3"
    assert _decision(payload)["funding"] == "included"


def test_should_run_on_editor_when_personal_and_both_team_accounts_are_exhausted(
    world: PoolWorld,
) -> None:
    world.set_meter("team-mel", weekly_left=0.0)
    world.set_meter("team-jon", weekly_left=0.0)
    world.set_meter("codex-3", weekly_left=0.0, plan="pro")

    exit_code, payload = world.select("security-pr-4", workload="security_review")

    assert exit_code == 0
    assert (_decision(payload)["account"], _decision(payload)["funding"]) == (
        "editor",
        "included",
    )


def test_should_prefer_included_room_over_a_pro_account_holding_credits(
    world: PoolWorld,
) -> None:
    world.set_meter("codex-3", weekly_left=0.0, plan="pro", credit_balance=25.0)
    world.set_meter("team-mel", weekly_left=0.0)
    world.set_meter("team-jon", weekly_left=15.0)
    world.set_meter("editor", weekly_left=0.0, plan="plus")

    exit_code, payload = world.select("review-pr-5")

    assert exit_code == 0
    assert (_decision(payload)["account"], _decision(payload)["funding"]) == (
        "team-jon",
        "included",
    )


def test_should_spend_credits_only_when_every_subscription_is_exhausted(
    world: PoolWorld,
) -> None:
    world.set_meter("team-mel", weekly_left=0.0)
    world.set_meter("team-jon", weekly_left=0.0)
    world.set_meter("codex-3", weekly_left=0.0, plan="pro", credit_balance=25.0)
    world.set_meter("editor", weekly_left=0.0, plan="plus")

    exit_code, payload = world.select("convert-cell-6", workload="convert_image")

    assert exit_code == 0
    assert (_decision(payload)["canonical_account"], _decision(payload)["funding"]) == (
        "codex-3",
        "credits",
    )


def test_should_not_rank_a_pro_account_ahead_of_a_team_account_with_more_room(
    world: PoolWorld,
) -> None:
    world.set_meter("team-mel", weekly_left=20.0)
    world.set_meter("team-jon", weekly_left=70.0)
    world.set_meter("codex-3", weekly_left=25.0, plan="pro")
    world.set_meter("editor", weekly_left=10.0, plan="plus")

    exit_code, payload = world.select("review-pr-7")

    assert exit_code == 0
    assert _decision(payload)["canonical_account"] == "team-jon"


def test_should_wait_with_the_earliest_reset_when_all_capacity_is_exhausted(
    world: PoolWorld,
) -> None:
    world.set_meter("team-mel", weekly_left=0.0, weekly_reset_hours=30.0)
    world.set_meter("team-jon", weekly_left=0.0, weekly_reset_hours=9.0)
    world.set_meter("codex-3", weekly_left=0.0, plan="pro", weekly_reset_hours=50.0)
    world.set_meter("editor", weekly_left=0.0, plan="plus", weekly_reset_hours=20.0)

    exit_code, payload = world.select("review-pr-8")
    decision = _decision(payload)

    assert exit_code == WAIT_EXIT_CODE
    assert (decision["action"], decision["wait_cause"], decision["reservation_id"]) == (
        "wait",
        "no_room",
        None,
    )
    assert decision["resets_at"] == world.now + 9 * HOUR_SECONDS
    assert decision["retry_at"] == world.now + 9 * HOUR_SECONDS


def test_should_never_assign_the_same_capacity_twice_to_twenty_simultaneous_jobs(
    world: PoolWorld,
) -> None:
    all_rooms = {"team-mel": 45.0, "team-jon": 35.0, "codex-3": 25.0, "editor": 15.0}
    world.set_meter("team-mel", weekly_left=all_rooms["team-mel"])
    world.set_meter("team-jon", weekly_left=all_rooms["team-jon"])
    world.set_meter("codex-3", weekly_left=all_rooms["codex-3"], plan="pro")
    world.set_meter("editor", weekly_left=all_rooms["editor"], plan="plus")
    world.status()

    all_processes = [
        subprocess.Popen(
            world.command(
                "select",
                "--product",
                "codex",
                "--job-id",
                f"job-{each_index}",
                "--workload",
                "review",
                "--estimate",
                "10",
            ),
            env=world.environment(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        for each_index in range(SIMULTANEOUS_JOB_COUNT)
    ]
    all_outputs = [
        each_process.communicate(timeout=PROCESS_TIMEOUT_SECONDS)
        for each_process in all_processes
    ]
    all_exit_codes = [each_process.returncode for each_process in all_processes]
    all_decisions = [
        _decision(json.loads(each_stdout)) for each_stdout, _ in all_outputs
    ]
    all_runs = [
        each_decision
        for each_decision in all_decisions
        if each_decision["action"] == "run"
    ]
    jobs_per_account = Counter(
        str(each_decision["canonical_account"]) for each_decision in all_runs
    )
    all_ledger_reservations = world.ledger()["reservations"]

    assert sorted(all_exit_codes) == [0] * 10 + [WAIT_EXIT_CODE] * 10
    assert dict(jobs_per_account) == {
        "team-mel": 4,
        "team-jon": 3,
        "codex-3": 2,
        "editor": 1,
    }
    assert len({each_decision["reservation_id"] for each_decision in all_runs}) == 10
    assert set(all_ledger_reservations) == {
        each_decision["reservation_id"] for each_decision in all_runs
    }
    for each_account, each_room in all_rooms.items():
        reserved = sum(
            each_reservation["estimate"]
            for each_reservation in all_ledger_reservations.values()
            if each_reservation["canonical_account"] == each_account
        )
        assert reserved <= each_room


def test_should_give_each_account_one_job_until_its_cost_samples_exist(
    world: PoolWorld,
) -> None:
    all_decisions = [
        _decision(world.select(f"review-pr-{each_index}")[1]) for each_index in range(5)
    ]

    assert [
        each_decision["canonical_account"] for each_decision in all_decisions[:4]
    ] == [
        "team-mel",
        "team-jon",
        "codex-3",
        "editor",
    ]
    assert (all_decisions[4]["action"], all_decisions[4]["wait_cause"]) == (
        "wait",
        "reserved",
    )


def test_should_leave_the_roster_and_spent_marks_unchanged_when_two_jobs_exclude_different_accounts(
    world: PoolWorld,
) -> None:
    world.status()
    roster_before = world.roster_path.read_bytes()
    spent_before = world.saved_spent_marks()

    first_exit, first = world.select(
        "convert-cell-1", "--exclude", "team-mel:usage_limit", workload="convert_image"
    )
    second_exit, second = world.select(
        "convert-cell-2",
        "--exclude",
        "team-jon:missing_tool",
        "--eligible",
        "team-jon,editor",
        workload="convert_image",
        CODEX_ACCOUNT_PROFILES="team-jon,editor",
    )

    assert first_exit == 0 and _decision(first)["canonical_account"] == "team-jon"
    assert second_exit == 0 and _decision(second)["canonical_account"] == "editor"
    assert world.roster_path.read_bytes() == roster_before
    assert world.saved_spent_marks() == spent_before
    assert world.status()["spent"] == {}


def test_should_drop_one_jobs_exclusion_before_the_next_jobs_selection(
    world: PoolWorld,
) -> None:
    excluded_exit, excluded = world.select(
        "convert-cell-1", "--exclude", "team-mel:missing_tool", workload="convert_image"
    )
    next_exit, next_job = world.select("convert-cell-2", workload="convert_image")

    assert excluded_exit == 0 and _decision(excluded)["canonical_account"] == "team-jon"
    assert next_exit == 0 and _decision(next_job)["canonical_account"] == "team-mel"


def test_should_leave_out_a_stale_or_missing_meter_and_wait_when_no_meter_is_readable(
    world: PoolWorld,
) -> None:
    world.set_meter("team-mel", weekly_left=95.0)
    world.status()
    world.age_cached_meters(2 * HOUR_SECONDS)
    world.break_meter("team-mel")
    (world.home_of("editor") / METER_FILE_NAME).unlink()

    partial_exit, partial = world.select("review-pr-9")
    world.release(str(_decision(partial)["reservation_id"]), "failed")
    world.break_meter("team-jon")
    world.break_meter("codex-3")
    world.age_cached_meters(2 * HOUR_SECONDS)
    unread_exit, unread = world.select("review-pr-10")

    assert partial_exit == 0 and _decision(partial)["canonical_account"] == "team-jon"
    assert unread_exit == WAIT_EXIT_CODE
    assert (_decision(unread)["action"], _decision(unread)["wait_cause"]) == (
        "wait",
        "meter_unread",
    )


def test_should_keep_auth_throttle_and_capability_outcomes_apart_from_quota(
    world: PoolWorld,
) -> None:
    retry_at = world.now + HOUR_SECONDS
    image_exit, image = world.select(
        "convert-cell-1", "--require-tool", "image_gen", workload="convert_image"
    )
    world.release(
        str(_decision(image)["reservation_id"]), "missing_capability:image_gen"
    )
    auth_exit, auth = world.select("review-pr-11")
    world.release(str(_decision(auth)["reservation_id"]), "auth_expired")
    throttle_exit, throttle = world.select("review-pr-12")
    world.release(str(_decision(throttle)["reservation_id"]), f"throttled:{retry_at}")

    image_again_exit, image_again = world.select(
        "convert-cell-2", "--require-tool", "image_gen", workload="convert_image"
    )
    review_exit, review = world.select("review-pr-13")
    status = world.status()

    assert (image_exit, auth_exit, throttle_exit) == (0, 0, 0)
    assert _decision(image)["canonical_account"] == "team-mel"
    assert _decision(auth)["canonical_account"] == "team-mel"
    assert _decision(throttle)["canonical_account"] == "team-jon"
    assert (
        image_again_exit == 0
        and _decision(image_again)["canonical_account"] == "codex-3"
    )
    assert review_exit == 0 and _decision(review)["canonical_account"] == "editor"
    assert status["spent"] == {}
    assert status["capabilities"] == {"team-mel": {"image_gen": "missing"}}
    all_entries = {
        each_entry["canonical_account"]: each_entry for each_entry in status["accounts"]
    }
    assert all_entries["team-mel"]["signed_out"] is True
    assert all_entries["team-jon"]["retry_at"] == retry_at


def test_should_report_no_usable_account_when_every_eligible_account_lacks_the_tool(
    world: PoolWorld,
) -> None:
    first = _decision(
        world.select(
            "convert-cell-1", "--eligible", "editor", "--require-tool", "image_gen"
        )[1]
    )
    world.release(str(first["reservation_id"]), "missing_capability:image_gen")

    exit_code, payload = world.select(
        "convert-cell-2", "--eligible", "editor", "--require-tool", "image_gen"
    )

    assert exit_code == NO_USABLE_ACCOUNT_EXIT_CODE
    assert (_decision(payload)["action"], _decision(payload)["wait_cause"]) == (
        "wait",
        "no_usable_account",
    )


def test_should_refuse_an_empty_eligible_list_instead_of_running_on_the_default_home(
    world: PoolWorld,
) -> None:
    refusal = subprocess.run(
        world.command(
            "select",
            "--product",
            "codex",
            "--job-id",
            "review-pr-15",
            "--workload",
            "review",
            "--eligible",
            " , ",
        ),
        env=world.environment(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=PROCESS_TIMEOUT_SECONDS,
        check=False,
    )

    assert (refusal.returncode, refusal.stdout) == (2, "")
    assert "--eligible names no account" in refusal.stderr
    ledger_path = world.pool_state / "codex-reservations.json"
    assert not ledger_path.exists() or world.ledger().get("reservations", {}) == {}


def test_should_extend_a_reservation_on_heartbeat_and_free_its_capacity_on_release(
    world: PoolWorld,
) -> None:
    held = _decision(world.select("review-pr-14", "--eligible", "team-mel")[1])
    held_expiry = world.ledger()["reservations"][held["reservation_id"]]["expires_at"]
    time.sleep(1.1)
    heartbeat_exit, heartbeat = world.run(
        "heartbeat",
        "--product",
        "codex",
        "--reservation-id",
        str(held["reservation_id"]),
    )
    blocked_exit, blocked = world.select("review-pr-15", "--eligible", "team-mel")
    world.release(str(held["reservation_id"]), "completed")
    freed_exit, freed = world.select("review-pr-15", "--eligible", "team-mel")

    assert heartbeat_exit == 0 and heartbeat["reservation_id"] == held["reservation_id"]
    assert int(heartbeat["expires_at"]) > held_expiry
    assert (
        blocked_exit == WAIT_EXIT_CODE
        and _decision(blocked)["wait_cause"] == "reserved"
    )
    assert freed_exit == 0 and _decision(freed)["canonical_account"] == "team-mel"


def test_should_recover_an_expired_reservation_whose_owner_process_has_ended(
    world: PoolWorld,
) -> None:
    ended = subprocess.run(
        [sys.executable, "-c", "import os; print(os.getpid())"],
        capture_output=True,
        text=True,
        check=True,
    )
    world.pool_state.mkdir(parents=True)
    abandoned = {
        "reservation_id": "res-abandoned",
        "owner": {"host": platform.node(), "pid": int(ended.stdout)},
        "job_id": "review-pr-crashed",
        "workload": "review",
        "canonical_account": "team-mel",
        "estimate": None,
        "started_at": world.now - 2 * HOUR_SECONDS,
        "heartbeat_at": world.now - 2 * HOUR_SECONDS,
        "expires_at": world.now - HOUR_SECONDS,
    }
    (world.pool_state / "codex-reservations.json").write_text(
        json.dumps({"reservations": {"res-abandoned": abandoned}, "accounts": {}}),
        encoding="utf-8",
    )

    exit_code, payload = world.select("review-pr-16", "--eligible", "team-mel")

    assert exit_code == 0 and _decision(payload)["canonical_account"] == "team-mel"
    assert "res-abandoned" not in world.ledger()["reservations"]


def test_should_record_each_selection_and_release_without_homes(
    world: PoolWorld,
) -> None:
    observed = _decision(world.select("review-pr-17", "--observe")[1])
    held = _decision(world.select("review-pr-18")[1])
    world.release(str(held["reservation_id"]), "completed")

    all_records = world.selection_records()

    assert observed["reservation_id"] is None and observed["action"] == "run"
    assert world.ledger()["reservations"] == {}
    assert [
        (
            each_record.get("job_id"),
            each_record.get("observe"),
            each_record.get("outcome"),
        )
        for each_record in all_records
    ] == [
        ("review-pr-17", True, None),
        ("review-pr-18", False, None),
        ("review-pr-18", None, "completed"),
    ]
    assert (
        all_records[1]["canonical_account"] == "team-mel"
        and all_records[1]["funding"] == "included"
    )
    assert {
        each_entry["canonical_account"] for each_entry in all_records[1]["accounts"]
    } == set(ALL_HOME_FOLDER_NAMES)
    assert (
        all_records[2]["workload"] == "review"
        and all_records[2]["canonical_account"] == "team-mel"
    )
    assert ".codex-profiles" not in json.dumps(all_records)


def test_should_refresh_the_account_meter_on_release_and_keep_a_cost_sample(
    world: PoolWorld,
) -> None:
    held = _decision(world.select("review-pr-19", "--eligible", "team-mel")[1])
    reads_before_release = world.read_count("team-mel")
    world.set_meter("team-mel", weekly_left=52.0)
    world.release(str(held["reservation_id"]), "completed")

    status = world.status()

    assert world.read_count("team-mel") == reads_before_release + 1
    assert status["samples"] == {"team-mel": {"review": [8.0]}}


def test_should_refuse_a_negative_or_non_finite_estimate_before_taking_a_reservation(
    world: PoolWorld,
) -> None:
    world.set_meter("team-mel", weekly_left=0.0)
    world.set_meter("team-jon", weekly_left=0.0)
    world.set_meter("codex-3", weekly_left=0.0, plan="pro")
    world.set_meter("editor", weekly_left=0.0, plan="plus")

    all_refusals = [
        subprocess.run(
            world.command(
                "select",
                "--product",
                "codex",
                "--job-id",
                "review-pr-20",
                "--workload",
                "review",
                f"--estimate={each_estimate}",
            ),
            env=world.environment(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=PROCESS_TIMEOUT_SECONDS,
            check=False,
        )
        for each_estimate in ("-100", "nan", "inf")
    ]

    assert [(each.returncode, each.stdout) for each in all_refusals] == [(2, "")] * 3
    assert all("--estimate" in each.stderr for each in all_refusals)
    ledger_path = world.pool_state / "codex-reservations.json"
    assert not ledger_path.exists() or world.ledger().get("reservations", {}) == {}


def test_should_give_a_credit_funded_account_one_job_at_a_time(
    world: PoolWorld,
) -> None:
    world.set_meter("team-mel", weekly_left=0.0)
    world.set_meter("team-jon", weekly_left=0.0)
    world.set_meter("codex-3", weekly_left=0.0, plan="pro", credit_balance=25.0)
    world.set_meter("editor", weekly_left=0.0, plan="plus")

    first_exit, first = world.select("convert-cell-21", workload="convert_image")
    second_exit, second = world.select("convert-cell-22", workload="convert_image")
    world.release(str(_decision(first)["reservation_id"]), "failed")
    third_exit, third = world.select("convert-cell-22", workload="convert_image")

    assert (first_exit, _decision(first)["funding"]) == (0, "credits")
    assert second_exit == WAIT_EXIT_CODE
    assert (_decision(second)["action"], _decision(second)["wait_cause"]) == (
        "wait",
        "reserved",
    )
    assert (third_exit, _decision(third)["funding"]) == (0, "credits")


def test_should_wait_for_the_session_reset_when_only_the_session_floor_blocks_the_job(
    world: PoolWorld,
) -> None:
    world.set_meter(
        "team-mel",
        weekly_left=9.0,
        session_left=19.0,
        session_reset_hours=2.0,
        weekly_reset_hours=72.0,
    )

    exit_code, payload = world.select("review-pr-23", "--eligible", "team-mel")

    assert exit_code == WAIT_EXIT_CODE
    assert _decision(payload)["wait_cause"] == "no_room"
    assert _decision(payload)["resets_at"] == world.now + 2 * HOUR_SECONDS


def test_should_hold_an_exhausted_account_one_hour_when_its_tightest_window_reports_no_reset(
    world: PoolWorld,
) -> None:
    held = _decision(world.select("review-pr-24", "--eligible", "team-mel")[1])
    world.set_meter("team-mel", weekly_left=0.0, weekly_reset_hours=None)
    world.release(str(held["reservation_id"]), "exhausted")

    spent_until = world.status()["spent"]["team-mel"]["until"]

    assert spent_until <= int(time.time()) + HOUR_SECONDS
    assert spent_until > world.now


def test_should_see_a_release_under_one_name_when_selecting_under_another_name_for_the_same_home(
    world: PoolWorld,
) -> None:
    world.select("review-pr-25", "--observe")
    world.select("review-pr-25", "--observe", "--eligible", "codex-3")
    held = _decision(world.select("review-pr-26", "--eligible", "personal")[1])
    world.set_meter("codex-3", weekly_left=0.0, plan="pro")
    world.release(str(held["reservation_id"]), "completed")

    exit_code, payload = world.select("review-pr-27", "--eligible", "codex-3")

    assert held["account"] == "personal"
    assert exit_code == WAIT_EXIT_CODE
    assert _decision(payload)["wait_cause"] == "no_room"


def test_should_report_a_meter_detected_sign_out_in_select_and_status(
    world: PoolWorld,
) -> None:
    world.break_meter(
        "team-mel",
        "codex account authentication required to read rate limits",
    )

    _, payload = world.select("review-pr-28")
    status = world.status()

    all_selected = {
        each_entry["canonical_account"]: each_entry for each_entry in payload["accounts"]
    }
    all_status = {
        each_entry["canonical_account"]: each_entry for each_entry in status["accounts"]
    }
    assert _decision(payload)["canonical_account"] == "team-jon"
    assert all_selected["team-mel"]["signed_out"] is True
    assert all_status["team-mel"]["signed_out"] is True
    assert all_status["team-jon"]["signed_out"] is False
