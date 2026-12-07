"""Check which Claude homes, opt-in file and adapter sources the Claude Code configuration digest reads."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

from trial_support import claude_user_config
from trial_support.claude_user_config import (
    claude_config_digest,
    claude_config_files,
    live_claude_config_digest,
    managed_claude_home,
)


def _claude_home(home: Path) -> Path:
    (home / "hooks" / "session").mkdir(parents=True)
    (home / "skills" / "one").mkdir(parents=True)
    (home / "projects").mkdir()
    (home / "settings.json").write_text("{}\n", encoding="utf-8")
    (home / "hooks" / "session" / "start.py").write_text("print(1)\n", encoding="utf-8")
    (home / "skills" / "one" / "SKILL.md").write_text("# one\n", encoding="utf-8")
    (home / "projects" / "transcript.jsonl").write_text("{}\n", encoding="utf-8")
    return home


def _package_root(root: Path) -> Path:
    (root / "scripts").mkdir(parents=True)
    (root / "scripts" / "account_broker_unattended.py").write_text(
        "ADAPTER = 1\n", encoding="utf-8"
    )
    return root


def should_read_the_account_home_the_opt_in_file_and_the_adapter_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE", raising=False)
    home = _claude_home(tmp_path / "home")
    (home / "unattended-adapter.json").write_text(
        '{"enabled": true}\n', encoding="utf-8"
    )
    all_names = [
        each_name
        for each_name, _ in claude_config_files(
            home, home, _package_root(tmp_path / "package")
        )
    ]
    assert all_names == [
        "account/hooks/session/start.py",
        "account/settings.json",
        "account/skills/one/SKILL.md",
        "account/unattended-adapter.json",
        "opt-in/unattended-adapter.json",
        "repository/scripts/account_broker_unattended.py",
    ]


def should_read_the_managed_home_beside_a_brokered_account_home(tmp_path: Path) -> None:
    account_home = _claude_home(tmp_path / "account")
    managed_home = _claude_home(tmp_path / "managed")
    all_names = [
        each_name
        for each_name, _ in claude_config_files(
            account_home, managed_home, tmp_path / "none"
        )
    ]
    assert "managed/hooks/session/start.py" in all_names
    assert "account/hooks/session/start.py" in all_names


def should_change_the_digest_when_the_opt_in_turns_on_and_only_then(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opt_in_path = tmp_path / "opt-in.json"
    monkeypatch.setenv("CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE", str(opt_in_path))
    home = _claude_home(tmp_path / "home")
    first_digest = claude_config_digest(home, home, tmp_path / "none")
    (home / "projects" / "transcript.jsonl").write_text(
        '{"more": 1}\n', encoding="utf-8"
    )
    assert claude_config_digest(home, home, tmp_path / "none") == first_digest
    opt_in_path.write_text('{"enabled": true}\n', encoding="utf-8")
    assert claude_config_digest(home, home, tmp_path / "none") != first_digest


def should_use_the_configured_claude_home_or_the_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "configured"))
    assert managed_claude_home() == tmp_path / "configured"
    monkeypatch.delenv("CLAUDE_CONFIG_DIR")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    assert managed_claude_home() == tmp_path / ".claude"


def _fake_broker(tmp_path: Path, all_accounts: list[dict[str, str]]) -> tuple[str, ...]:
    broker_script = tmp_path / "fake_broker.py"
    printed = json.dumps({"accounts": all_accounts})
    broker_script.write_text(
        "import sys\n"
        "assert sys.argv[1:] == ['accounts', '--product', 'claude'], sys.argv\n"
        f"sys.stdout.write({printed!r})\n",
        encoding="utf-8",
    )
    return (sys.executable, str(broker_script))


def should_digest_the_pinned_account_home_the_broker_lists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    account_home = _claude_home(tmp_path / "account")
    managed_home = _claude_home(tmp_path / "managed")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(managed_home))
    monkeypatch.setattr(claude_user_config, "PACKAGE_ROOT", tmp_path / "none")
    all_broker_words = _fake_broker(
        tmp_path, [{"name": "second", "home": str(account_home)}]
    )
    digest = hashlib.sha256(b"second").hexdigest()[:12]
    assert live_claude_config_digest(
        all_broker_words, digest, False
    ) == claude_config_digest(account_home, managed_home, tmp_path / "none")
    assert live_claude_config_digest(all_broker_words, "0" * 12, False) is None
    assert live_claude_config_digest(all_broker_words, None, False) is None
    assert live_claude_config_digest(
        all_broker_words, None, True
    ) == claude_config_digest(managed_home, managed_home, tmp_path / "none")
