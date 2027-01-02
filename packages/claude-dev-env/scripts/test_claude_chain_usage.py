"""Tests for Claude meter probes used by the account broker."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import urllib.error
from datetime import datetime, timezone
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from email.message import Message
from pathlib import Path

import pytest

import claude_chain_usage as usage
from dev_env_scripts_constants.claude_chain_usage_constants import RESOLVE_USAGE_WINDOW_MODULE_NAME


def test_probe_reads_both_meters_and_resets(monkeypatch: pytest.MonkeyPatch) -> None:
    session_reset = datetime(2026, 10, 4, tzinfo=timezone.utc)
    weekly_reset = datetime(2026, 10, 7, tzinfo=timezone.utc)

    class Windows:
        session_utilization = 12.0
        session_resets_at = session_reset
        weekly_utilization = 64.0
        weekly_resets_at = weekly_reset

    class Resolver:
        def read_oauth_access_token(self, credentials_path: Path, now: datetime) -> str:
            assert credentials_path == Path("account.json")
            return "fixture-token"

        def _fetch_usage_payload(self, access_token: str) -> dict[str, object]:
            assert access_token == "fixture-token"
            return {"usage": 64.0}

        def extract_usage_windows(self, payload: dict[str, object]) -> Windows:
            assert payload == {"usage": 64.0}
            return Windows()

    monkeypatch.setattr(usage, "_load_resolve_usage_window_module", lambda: Resolver())

    assert usage.probe_account_meters(Path("account.json")) == usage.AccountUsageMeters(
        12.0, session_reset, 64.0, weekly_reset
    )


def test_probe_reads_the_session_token_for_the_session_account(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session_credentials = Path("home") / ".claude" / ".credentials.json"
    all_fetched_tokens: list[str] = []

    class Windows:
        session_utilization = 15.0
        session_resets_at = None
        weekly_utilization = 70.0
        weekly_resets_at = None

    class Resolver:
        def read_oauth_access_token(self, credentials_path: Path, now: datetime) -> None:
            return None

        def default_credentials_path(self) -> Path:
            return session_credentials

        def read_session_ingress_token(self) -> str:
            return "session-token"

        def _fetch_usage_payload(self, access_token: str) -> dict[str, object]:
            all_fetched_tokens.append(access_token)
            return {"usage": 70.0}

        def extract_usage_windows(self, payload: dict[str, object]) -> Windows:
            return Windows()

    monkeypatch.setattr(usage, "_load_resolve_usage_window_module", lambda: Resolver())

    assert usage.probe_account_meters(session_credentials) == usage.AccountUsageMeters(
        15.0, None, 70.0, None
    )
    assert all_fetched_tokens == ["session-token"]


def test_probe_rejects_missing_access_token_for_another_account(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Resolver:
        def read_oauth_access_token(self, credentials_path: Path, now: datetime) -> None:
            return None

        def default_credentials_path(self) -> Path:
            return Path("home") / ".claude" / ".credentials.json"

        def read_session_ingress_token(self) -> str:
            return "session-token"

        def _fetch_usage_payload(self, access_token: str) -> dict[str, object]:
            pytest.fail("meter request must not run")

    monkeypatch.setattr(usage, "_load_resolve_usage_window_module", lambda: Resolver())

    with pytest.raises(usage.WeeklyUtilizationProbeError, match="bearer token"):
        usage.probe_account_meters(Path("home") / ".claude-profiles" / "ev" / ".credentials.json")


def test_scripts_directory_follows_the_installed_scripts_link(tmp_path: Path, create_directory_link: Callable[..., None]) -> None:
    home = tmp_path.resolve()
    (home / ".agents" / "scripts").mkdir(parents=True)
    (home / ".claude").mkdir()
    create_directory_link(
        from_link=home / ".claude" / "scripts", to_target=home / ".agents" / "scripts"
    )

    scripts_directory = usage._usage_pause_scripts_directory(
        home / ".claude" / "scripts" / "claude_chain_usage.py"
    )

    assert scripts_directory == home / ".agents" / "skills" / "usage-pause" / "scripts"


def test_scripts_directory_in_the_package_tree(tmp_path: Path) -> None:
    package_root = tmp_path.resolve() / "claude-dev-env"

    scripts_directory = usage._usage_pause_scripts_directory(
        package_root / "scripts" / "claude_chain_usage.py"
    )

    assert scripts_directory == package_root / ".agents" / "skills" / "usage-pause" / "scripts"


def test_probe_wraps_network_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    class Resolver:
        def read_oauth_access_token(self, credentials_path: Path, now: datetime) -> str:
            return "fixture-token"

        def _fetch_usage_payload(self, access_token: str) -> dict[str, object]:
            raise urllib.error.URLError("unavailable")

    monkeypatch.setattr(usage, "_load_resolve_usage_window_module", lambda: Resolver())

    with pytest.raises(usage.WeeklyUtilizationProbeError, match="unavailable"):
        usage.probe_account_meters(Path("account.json"))


def test_probe_keeps_a_rate_limit_reply_as_the_cause(monkeypatch: pytest.MonkeyPatch) -> None:
    headers = Message()
    headers["Retry-After"] = "900"
    rate_limit_reply = urllib.error.HTTPError("https://usage.invalid", 429, "Too Many Requests", headers, None)

    class Resolver:
        def read_oauth_access_token(self, credentials_path: Path, now: datetime) -> str:
            return "fixture-token"

        def _fetch_usage_payload(self, access_token: str) -> dict[str, object]:
            raise rate_limit_reply

    monkeypatch.setattr(usage, "_load_resolve_usage_window_module", lambda: Resolver())

    with pytest.raises(usage.WeeklyUtilizationProbeError, match="HTTP Error 429") as probe_failure:
        usage.probe_account_meters(Path("account.json"))

    assert probe_failure.value.__cause__ is rate_limit_reply
    assert probe_failure.value.__cause__.headers["Retry-After"] == "900"


def test_failed_module_load_does_not_poison_cache(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delitem(sys.modules, RESOLVE_USAGE_WINDOW_MODULE_NAME, raising=False)
    (tmp_path / "resolve_usage_window.py").write_text(
        "raise ImportError('intentional load failure')\n", encoding="utf-8"
    )
    monkeypatch.setattr(usage, "_usage_pause_scripts_directory", lambda _module_file: tmp_path)

    with pytest.raises(ImportError, match="intentional load failure"):
        usage._load_resolve_usage_window_module()

    assert RESOLVE_USAGE_WINDOW_MODULE_NAME not in sys.modules


def test_loader_reuses_cached_probe_module() -> None:
    first = usage._load_resolve_usage_window_module()

    assert callable(first.read_oauth_access_token)
    assert callable(first.extract_usage_windows)
    assert usage._load_resolve_usage_window_module() is first


def test_should_give_every_thread_the_whole_resolver(monkeypatch: pytest.MonkeyPatch) -> None:
    thread_count = 8
    all_threads_ready = threading.Barrier(thread_count, timeout=10)

    def load(_number: int) -> bool:
        all_threads_ready.wait()
        return hasattr(usage._load_resolve_usage_window_module(), "read_oauth_access_token")

    monkeypatch.delitem(sys.modules, RESOLVE_USAGE_WINDOW_MODULE_NAME, raising=False)
    with ThreadPoolExecutor(max_workers=thread_count) as executor:
        assert all(executor.map(load, range(thread_count)))


def test_usage_module_imports_without_picker() -> None:
    scripts_directory = str(Path(__file__).resolve().parent)
    import_probe = (
        "import sys; "
        f"sys.path.insert(0, {scripts_directory!r}); "
        "import claude_chain_usage; "
        "assert callable(claude_chain_usage.probe_account_meters)"
    )
    completed = subprocess.run(
        [sys.executable, "-S", "-E", "-c", import_probe],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr


def _expiring_resolver(all_tokens: list[str | None], all_fetched_tokens: list[str]) -> object:
    class Windows:
        session_utilization = 10.0
        session_resets_at = None
        weekly_utilization = 40.0
        weekly_resets_at = None

    class Resolver:
        def read_oauth_access_token(self, credentials_path: Path, now: datetime) -> str | None:
            return all_tokens.pop(0)

        def default_credentials_path(self) -> Path:
            return Path("session") / ".credentials.json"

        def read_session_ingress_token(self) -> None:
            return None

        def _fetch_usage_payload(self, access_token: str) -> dict[str, object]:
            all_fetched_tokens.append(access_token)
            return {}

        def extract_usage_windows(self, payload: dict[str, object]) -> Windows:
            return Windows()

    return Resolver()


def _write_credentials(credentials_path: Path, refresh_token: str) -> None:
    credentials_path.write_text(
        json.dumps({"claudeAiOauth": {"accessToken": "", "refreshToken": refresh_token, "expiresAt": 0}}),
        encoding="utf-8",
    )


def test_should_refresh_an_expired_login_and_read_the_meter(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    account_home = tmp_path / "ev"
    account_home.mkdir()
    credentials_path = account_home / ".credentials.json"
    _write_credentials(credentials_path, "refresh-value")
    all_refreshed_homes: list[Path] = []
    all_fetched_tokens: list[str] = []
    monkeypatch.setattr(usage, "_load_resolve_usage_window_module", lambda: _expiring_resolver([None, "fresh-token"], all_fetched_tokens))

    meters = usage.probe_account_meters(credentials_path, all_refreshed_homes.append)

    assert all_refreshed_homes == [account_home]
    assert all_fetched_tokens == ["fresh-token"]
    assert meters.weekly_utilization == 40.0


def test_should_report_no_token_when_the_refresh_saves_none(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    credentials_path = tmp_path / ".credentials.json"
    _write_credentials(credentials_path, "refresh-value")
    monkeypatch.setattr(usage, "_load_resolve_usage_window_module", lambda: _expiring_resolver([None, None], []))

    with pytest.raises(usage.ClaudeSignedOutError, match="bearer token"):
        usage.probe_account_meters(credentials_path, lambda home: True)


@pytest.mark.parametrize("credentials_text", ["{}", '{"claudeAiOauth": {"accessToken": "", "refreshToken": "", "expiresAt": 0}}', "not json"])
def test_should_skip_the_refresh_for_a_signed_out_account(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, credentials_text: str
) -> None:
    credentials_path = tmp_path / ".credentials.json"
    credentials_path.write_text(credentials_text, encoding="utf-8")
    all_refreshed_homes: list[Path] = []
    monkeypatch.setattr(usage, "_load_resolve_usage_window_module", lambda: _expiring_resolver([None], []))

    with pytest.raises(usage.ClaudeSignedOutError, match="bearer token"):
        usage.probe_account_meters(credentials_path, all_refreshed_homes.append)

    assert all_refreshed_homes == []


def _refusing_resolver(all_tokens: list[str | None], all_fetched_tokens: list[str], all_refused_tokens: set[str], status: int) -> object:
    resolver = _expiring_resolver(all_tokens, all_fetched_tokens)
    accepted_fetch = resolver._fetch_usage_payload

    def fetch_or_refuse(access_token: str) -> dict[str, object]:
        if access_token in all_refused_tokens:
            all_fetched_tokens.append(access_token)
            raise urllib.error.HTTPError("https://usage.invalid", status, "refused", Message(), None)
        return accepted_fetch(access_token)

    resolver._fetch_usage_payload = fetch_or_refuse
    return resolver


def test_should_refresh_once_and_read_the_meter_when_the_endpoint_refuses_an_unexpired_token_with_401(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    account_home = tmp_path / "ev"
    account_home.mkdir()
    credentials_path = account_home / ".credentials.json"
    _write_credentials(credentials_path, "refresh-value")
    all_refreshed_homes: list[Path] = []
    all_fetched_tokens: list[str] = []
    resolver = _refusing_resolver(["revoked-token", "fresh-token"], all_fetched_tokens, {"revoked-token"}, 401)
    monkeypatch.setattr(usage, "_load_resolve_usage_window_module", lambda: resolver)

    meters = usage.probe_account_meters(credentials_path, all_refreshed_homes.append)

    assert all_refreshed_homes == [account_home]
    assert all_fetched_tokens == ["revoked-token", "fresh-token"]
    assert meters.weekly_utilization == 40.0


def test_should_keep_the_401_when_the_refresh_leaves_the_same_token(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    credentials_path = tmp_path / ".credentials.json"
    _write_credentials(credentials_path, "refresh-value")
    all_refreshed_homes: list[Path] = []
    all_fetched_tokens: list[str] = []
    resolver = _refusing_resolver(["revoked-token", "revoked-token"], all_fetched_tokens, {"revoked-token"}, 401)
    monkeypatch.setattr(usage, "_load_resolve_usage_window_module", lambda: resolver)

    with pytest.raises(usage.WeeklyUtilizationProbeError, match="HTTP Error 401") as raised:
        usage.probe_account_meters(credentials_path, all_refreshed_homes.append)

    assert isinstance(raised.value.__cause__, urllib.error.HTTPError)
    assert all_refreshed_homes == [tmp_path]
    assert all_fetched_tokens == ["revoked-token"]


@pytest.mark.parametrize(
    ("status", "credentials_text"),
    [
        (403, '{"claudeAiOauth": {"accessToken": "", "refreshToken": "refresh-value", "expiresAt": 0}}'),
        (401, '{"claudeAiOauth": {"accessToken": "", "refreshToken": "", "expiresAt": 0}}'),
    ],
)
def test_should_not_refresh_for_a_403_or_without_a_refresh_token(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, status: int, credentials_text: str
) -> None:
    credentials_path = tmp_path / ".credentials.json"
    credentials_path.write_text(credentials_text, encoding="utf-8")
    all_refreshed_homes: list[Path] = []
    resolver = _refusing_resolver(["refused-token"], [], {"refused-token"}, status)
    monkeypatch.setattr(usage, "_load_resolve_usage_window_module", lambda: resolver)

    with pytest.raises(usage.WeeklyUtilizationProbeError, match=f"HTTP Error {status}"):
        usage.probe_account_meters(credentials_path, all_refreshed_homes.append)

    assert all_refreshed_homes == []
