"""End-to-end check that the broker renews an expired stored Claude login before it reads the meter.

A driver process runs ``account_broker.py choose --product claude`` over a
per-test home. A stand-in ``claude`` saves a new access token into the account
home it is started for, the way the CLI renews a login from its refresh token.
Only the usage endpoint call is stood in, and it takes renewed tokens alone.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

STANDIN_CLAUDE_SOURCE = """
import json
import os
import time
from pathlib import Path

home = Path(os.environ["CLAUDE_CONFIG_DIR"])
with open(Path(__file__).parent / "renewed-homes.log", "a", encoding="utf-8") as renewed_homes:
    renewed_homes.write(f"{home}\\n")
login = {"accessToken": "renewed", "refreshToken": "kept", "expiresAt": int((time.time() + 3600) * 1000)}
(home / ".credentials.json").write_text(json.dumps({"claudeAiOauth": login}), encoding="utf-8")
"""

DRIVER_SOURCE = """
import account_broker
import claude_chain_usage

def standin_fetch(access_token):
    assert access_token == "renewed"
    return {
        "five_hour": {"utilization": 10.0, "resets_at": "2030-01-01T00:00:00Z"},
        "seven_day": {"utilization": 20.0, "resets_at": "2030-01-05T00:00:00Z"},
    }

claude_chain_usage._load_resolve_usage_window_module()._fetch_usage_payload = standin_fetch
raise SystemExit(account_broker.main(["choose", "--product", "claude"]))
"""


def test_should_renew_each_expired_login_once_and_leave_a_signed_out_account_unread(
    account_test_folder: Path, isolated_home: Path, install_standin_program: Callable[..., str]
) -> None:
    home_by_account = {"main": isolated_home / ".claude"}
    for each_name in ("editor", "review", "signed-out"):
        home_by_account[each_name] = isolated_home / ".claude-profiles" / each_name
    for each_name, each_home in home_by_account.items():
        login = {"accessToken": "stale", "expiresAt": int((time.time() - 60) * 1000)}
        if each_name != "signed-out":
            login["refreshToken"] = "kept"
        each_home.mkdir(parents=True)
        (each_home / ".credentials.json").write_text(json.dumps({"claudeAiOauth": login}), encoding="utf-8")
    (home_by_account["main"] / "extra-profiles.json").write_text(json.dumps(list(home_by_account)[1:]), encoding="utf-8")
    bin_directory = account_test_folder / "standin-bin"

    completed = subprocess.run(
        [sys.executable, "-c", DRIVER_SOURCE],
        cwd=Path(__file__).parent,
        env={**os.environ, "PATH": install_standin_program(bin_directory, "claude", STANDIN_CLAUDE_SOURCE)},
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=240,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    choice = json.loads(completed.stdout)
    assert choice["decision"]["action"] == "run"
    assert "probe unavailable" not in completed.stderr
    account_by_name = {each_account["name"]: each_account for each_account in choice["accounts"]}
    signed_out = account_by_name.pop("signed-out")
    assert signed_out["meters"] is None
    assert "no usable bearer token" in signed_out["unread_reason"]
    assert {
        each_name: (each_account["unread_reason"], each_account["meters"]["weekly_percent_left"])
        for each_name, each_account in account_by_name.items()
    } == dict.fromkeys(("main", "editor", "review"), (None, 80.0))
    all_renewed_homes = (bin_directory / "renewed-homes.log").read_text(encoding="utf-8").splitlines()
    assert sorted(all_renewed_homes) == sorted(str(home_by_account[each_name].resolve()) for each_name in account_by_name)
