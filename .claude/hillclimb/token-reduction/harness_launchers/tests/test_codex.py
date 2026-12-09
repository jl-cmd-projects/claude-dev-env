"""Check the Codex command words, turn counting, rollout lookup and final message."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

from harness_launchers.codex import (
    brokered_words,
    codex_account_home,
    codex_final_message,
    codex_home,
    codex_thread_count,
    codex_thread_identity,
    codex_turn_key,
    codex_words,
    default_codex_home,
    find_rollout,
    frozen_codex_command,
    is_thread_start,
    marketplace_freeze_words,
)
from harness_launchers.tests.fake_runs import (
    CODEX_STREAM_FIXTURE,
    FIXTURE_THREAD,
    chatgpt_suite,
    codex_suite,
)


def should_pin_model_effort_sandbox_and_approval_in_the_baseline_words(
    tmp_path: Path,
) -> None:
    suite = codex_suite()
    all_words = codex_words(
        suite, suite.arm_named("baseline"), tmp_path, tmp_path / "last.txt", ("codex",)
    )
    assert all_words == [
        "codex",
        "exec",
        "--json",
        "--skip-git-repo-check",
        "--cd",
        str(tmp_path),
        "--model",
        "gpt-6.2-sol",
        "--config",
        "model_reasoning_effort=medium",
        "--sandbox",
        "danger-full-access",
        "--config",
        "approval_policy=never",
        "--config",
        "features.memories=false",
        "--output-last-message",
        str(tmp_path / "last.txt"),
        "-",
    ]


def should_put_the_treatment_words_before_the_stdin_marker(tmp_path: Path) -> None:
    suite = codex_suite()
    all_words = codex_words(
        suite,
        suite.arm_named("no-user-config"),
        tmp_path,
        tmp_path / "last.txt",
        ("codex",),
    )
    assert all_words[-3:] == ["--ignore-user-config", "--ignore-rules", "-"]
    assert all_words[all_words.index("--model") + 1] == "gpt-6.2-sol"


def should_keep_cmd_metacharacters_out_of_every_word(tmp_path: Path) -> None:
    suite = codex_suite()
    for each_arm in suite.arms:
        all_words = codex_words(
            suite, each_arm, Path("C:/w"), Path("C:/w/last.txt"), ("codex",)
        )
        assert not any(
            each_mark in each_word
            for each_word in all_words
            for each_mark in '&|<>^%!"'
        )


def should_wrap_the_command_in_a_pinned_broker_run(tmp_path: Path) -> None:
    all_words = brokered_words(
        ["codex", "exec"], tmp_path / "r.json", "0d6e4079e367", ("py", "broker.py")
    )
    assert all_words == [
        "py",
        "broker.py",
        "run",
        "--product",
        "codex",
        "--report",
        str(tmp_path / "r.json"),
        "--account-digest",
        "0d6e4079e367",
        "--",
        "codex",
        "exec",
    ]


def should_leave_the_pin_out_when_no_digest_is_given(tmp_path: Path) -> None:
    all_words = brokered_words(
        ["codex"], tmp_path / "r.json", None, ("py", "broker.py")
    )
    assert "--account-digest" not in all_words
    assert all_words[-2:] == ["--", "codex"]


@pytest.mark.parametrize(
    ("line_fields", "expected_key"),
    [
        (
            {
                "type": "item.started",
                "item": {"id": "item_3", "type": "command_execution"},
            },
            "item_3",
        ),
        (
            {"type": "item.completed", "item": {"id": "item_5", "type": "file_change"}},
            "item_5",
        ),
        (
            {
                "type": "item.completed",
                "item": {"id": "item_4", "type": "agent_message"},
            },
            None,
        ),
        (
            {"type": "item.completed", "item": {"id": "item_6", "type": "reasoning"}},
            None,
        ),
        ({"type": "turn.completed", "usage": {}}, None),
    ],
)
def should_count_a_turn_per_tool_item(
    line_fields: dict[str, object], expected_key: str | None
) -> None:
    assert codex_turn_key(line_fields) == expected_key


def should_read_the_thread_from_the_first_thread_started_event(tmp_path: Path) -> None:
    assert codex_thread_identity(CODEX_STREAM_FIXTURE) == FIXTURE_THREAD
    assert codex_thread_identity(tmp_path / "absent.jsonl") is None


def should_find_exactly_one_rollout_for_a_thread(tmp_path: Path) -> None:
    day_folder = tmp_path / "sessions" / "2026" / "12" / "06"
    day_folder.mkdir(parents=True)
    rollout_path = day_folder / f"rollout-2026-12-06T00-00-00-{FIXTURE_THREAD}.jsonl"
    rollout_path.write_text("{}\n", encoding="utf-8")
    (day_folder / "rollout-2026-12-06T00-00-00-other-thread.jsonl").write_text(
        "{}\n", encoding="utf-8"
    )
    assert find_rollout(tmp_path, FIXTURE_THREAD) == rollout_path
    assert find_rollout(tmp_path, "missing-thread") is None


def should_refuse_two_rollouts_for_one_thread(tmp_path: Path) -> None:
    for each_day in ("05", "06"):
        day_folder = tmp_path / "sessions" / "2026" / "12" / each_day
        day_folder.mkdir(parents=True)
        (
            day_folder / f"rollout-2026-12-{each_day}T00-00-00-{FIXTURE_THREAD}.jsonl"
        ).write_text("{}\n", encoding="utf-8")
    assert find_rollout(tmp_path, FIXTURE_THREAD) is None


def should_prefer_the_broker_home_then_codex_home_then_the_default(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "environment-home"))
    assert (
        codex_home({"final_decision": {"home": str(tmp_path / "broker-home")}})
        == tmp_path / "broker-home"
    )
    assert codex_home(None) == tmp_path / "environment-home"
    monkeypatch.setenv("CODEX_HOME", "  ")
    assert codex_home({"final_decision": {"home": None}}) == Path.home() / ".codex"


def should_read_the_last_message_file_or_nothing(tmp_path: Path) -> None:
    message_path = tmp_path / "last.txt"
    message_path.write_bytes(b"ANSWER: 7\n")
    assert codex_final_message(message_path) == "ANSWER: 7\n"
    message_path.write_bytes(b"\xff")
    assert codex_final_message(message_path) == ""
    assert codex_final_message(tmp_path / "absent.txt") == ""


def should_prefer_the_relay_record_when_no_report_names_a_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "environment-home"))
    assert codex_home({}, str(tmp_path / "relay-home")) == tmp_path / "relay-home"
    assert codex_home({}, "  ") == tmp_path / "environment-home"


def should_read_the_last_thread_of_a_retried_live_file(tmp_path: Path) -> None:
    live_path = tmp_path / "live.jsonl"
    live_path.write_bytes(
        CODEX_STREAM_FIXTURE.read_bytes() + b'{"type": "thread.started", "thread_id": "thread-retry-2"}\n'
    )
    assert codex_thread_identity(live_path) == "thread-retry-2"
    assert is_thread_start({"type": "thread.started"})
    assert not is_thread_start({"type": "turn.started"})


def should_count_the_threads_of_a_retried_live_file(tmp_path: Path) -> None:
    live_path = tmp_path / "live.jsonl"
    live_path.write_bytes(CODEX_STREAM_FIXTURE.read_bytes() * 2)
    assert codex_thread_count(live_path) == 2
    assert codex_thread_count(CODEX_STREAM_FIXTURE) == 1
    assert codex_thread_count(tmp_path / "absent.jsonl") == 0


def should_run_the_chatgpt_suite_as_codex_exec_with_its_own_arm_words(tmp_path: Path) -> None:
    suite = chatgpt_suite()
    all_words = codex_words(suite, suite.arm_named("no-apps-plugins"), tmp_path, tmp_path / "last.txt", ("codex",))
    assert all_words[:2] == ["codex", "exec"]
    assert all_words[-5:] == ["--disable", "apps", "--disable", "plugins", "-"]
    assert all_words[all_words.index("--model") + 1] == "gpt-6.2-sol"


def _fake_broker(tmp_path: Path, printed: str) -> tuple[str, ...]:
    broker_script = tmp_path / "fake_broker.py"
    broker_script.write_text(
        "import sys\n"
        "assert sys.argv[1:] == ['accounts', '--product', 'codex'], sys.argv\n"
        f"sys.stdout.write({printed!r})\n",
        encoding="utf-8",
    )
    return (sys.executable, str(broker_script))


def should_find_the_codex_home_of_the_account_with_the_digest(tmp_path: Path) -> None:
    all_accounts = [
        {"name": "first", "home": "C:/p/first"},
        {"name": "second", "home": "C:/p/second"},
    ]
    digest = hashlib.sha256(b"second").hexdigest()[:12]
    all_broker_words = _fake_broker(tmp_path, json.dumps({"accounts": all_accounts}))
    assert codex_account_home(digest, all_broker_words) == Path("C:/p/second")


@pytest.mark.parametrize(
    "printed",
    [
        json.dumps({"accounts": [{"name": "first", "home": "C:/p/first"}]}),
        json.dumps({"accounts": [{"name": "second"}]}),
        json.dumps(
            {
                "accounts": [
                    {"name": "second", "home": "a"},
                    {"name": "second", "home": "b"},
                ]
            }
        ),
        json.dumps({"accounts": "second"}),
        "not json",
    ],
)
def should_find_no_codex_home_unless_exactly_one_account_matches(
    tmp_path: Path, printed: str
) -> None:
    digest = hashlib.sha256(b"second").hexdigest()[:12]
    assert codex_account_home(digest, _fake_broker(tmp_path, printed)) is None


def should_find_the_default_codex_home_for_the_default_account_without_a_roster(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
    default_digest = hashlib.sha256(b"default").hexdigest()[:12]
    all_broker_words = _fake_broker(tmp_path, json.dumps({"accounts": []}))
    assert codex_account_home(default_digest, all_broker_words) == tmp_path / "codex-home"
    assert codex_account_home("0" * 12, all_broker_words) is None


def should_find_no_codex_home_when_the_broker_cannot_start(tmp_path: Path) -> None:
    assert codex_account_home("0" * 12, (str(tmp_path / "no-such-broker.exe"),)) is None


def should_use_the_codex_home_variable_or_the_user_codex_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CODEX_HOME", "  ")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    assert default_codex_home() == tmp_path / ".codex"
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "chosen"))
    assert default_codex_home() == tmp_path / "chosen"


_MARKETPLACE_CONFIG = """
model = "gpt-6.2-sol"

[marketplaces.team-tools]
source_type = "git"
source = "https://example.invalid/team-tools.git"
last_revision = "0000000000000000000000000000000000000001"

[marketplaces.bundled]
source_type = "local"
source = "C:/bundled"

[marketplaces.Alpha]
source_type = "git"
source = "https://example.invalid/alpha.git"

[plugins."lint@team-tools"]
enabled = true
"""


def _home_with_config(tmp_path: Path, config_text: str) -> Path:
    home = tmp_path / "account-home"
    home.mkdir()
    (home / "config.toml").write_text(config_text, encoding="utf-8")
    for each_name in ("team-tools", "Alpha", "acme.tools"):
        (home / ".tmp" / "marketplaces" / each_name).mkdir(parents=True)
    return home


def should_name_each_git_marketplace_local_at_its_installed_folder(tmp_path: Path) -> None:
    home = _home_with_config(tmp_path, _MARKETPLACE_CONFIG)
    assert marketplace_freeze_words(home) == [
        "--config",
        "marketplaces.Alpha.source_type=local",
        "--config",
        f"marketplaces.Alpha.source={home.as_posix()}/.tmp/marketplaces/Alpha",
        "--config",
        "marketplaces.team-tools.source_type=local",
        "--config",
        f"marketplaces.team-tools.source={home.as_posix()}/.tmp/marketplaces/team-tools",
    ]


def should_freeze_nothing_without_a_readable_config_or_a_git_marketplace(tmp_path: Path) -> None:
    assert marketplace_freeze_words(tmp_path / "no-home") == []
    assert marketplace_freeze_words(_home_with_config(tmp_path, "marketplaces = [")) == []
    local_only = tmp_path / "local-only"
    local_only.mkdir()
    (local_only / "config.toml").write_text(
        '[marketplaces.bundled]\nsource_type = "local"\nsource = "C:/bundled"\n', encoding="utf-8"
    )
    assert marketplace_freeze_words(local_only) == []


def should_leave_a_git_marketplace_without_its_installed_folder_unfrozen(tmp_path: Path) -> None:
    home = _home_with_config(tmp_path, _MARKETPLACE_CONFIG)
    (home / ".tmp" / "marketplaces" / "Alpha").rmdir()
    assert marketplace_freeze_words(home) == [
        "--config",
        "marketplaces.team-tools.source_type=local",
        "--config",
        f"marketplaces.team-tools.source={home.as_posix()}/.tmp/marketplaces/team-tools",
    ]


def should_leave_a_git_marketplace_whose_name_is_not_a_bare_key_unfrozen(tmp_path: Path) -> None:
    home = _home_with_config(
        tmp_path,
        '[marketplaces."acme.tools"]\nsource_type = "git"\nsource = "https://example.invalid/acme.git"\n',
    )
    assert marketplace_freeze_words(home) == []


def should_name_the_installed_folder_of_a_relative_home_absolute(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = _home_with_config(tmp_path, _MARKETPLACE_CONFIG)
    monkeypatch.chdir(tmp_path)
    all_words = marketplace_freeze_words(Path(home.name))
    assert all_words[3] == f"marketplaces.Alpha.source={home.as_posix()}/.tmp/marketplaces/Alpha"


def should_read_a_config_saved_with_a_byte_order_mark(tmp_path: Path) -> None:
    home = _home_with_config(tmp_path, "﻿" + _MARKETPLACE_CONFIG)
    assert marketplace_freeze_words(home)[1] == "marketplaces.Alpha.source_type=local"


def should_put_the_freeze_words_before_exec_in_every_chatgpt_arm(tmp_path: Path) -> None:
    home = _home_with_config(tmp_path, _MARKETPLACE_CONFIG)
    suite = chatgpt_suite()
    all_freeze_words = marketplace_freeze_words(home)
    for each_arm in suite.arms:
        all_plain_words = codex_words(suite, each_arm, tmp_path, tmp_path / "last.txt", ("codex",))
        all_frozen_words = frozen_codex_command(all_plain_words, home)
        assert all_frozen_words == ["codex", *all_freeze_words, *all_plain_words[1:]]
        assert all('"' not in each_word for each_word in all_frozen_words)


def should_leave_a_command_that_drops_the_user_config_unchanged(tmp_path: Path) -> None:
    home = _home_with_config(tmp_path, _MARKETPLACE_CONFIG)
    suite = codex_suite()
    all_words = codex_words(
        suite, suite.arm_named("no-user-config"), tmp_path, tmp_path / "last.txt", ("codex",)
    )
    assert "--ignore-user-config" in all_words
    assert frozen_codex_command(all_words, home) == all_words
    assert frozen_codex_command(["codex", "--version"], home) == ["codex", "--version"]


def should_put_the_freeze_words_after_every_word_that_starts_codex(tmp_path: Path) -> None:
    home = _home_with_config(tmp_path, _MARKETPLACE_CONFIG)
    all_frozen_words = frozen_codex_command([sys.executable, "fake.py", "exec", "--json", "-"], home)
    assert all_frozen_words[:2] == [sys.executable, "fake.py"]
    assert all_frozen_words[2:-3] == marketplace_freeze_words(home)
    assert all_frozen_words[-3:] == ["exec", "--json", "-"]
