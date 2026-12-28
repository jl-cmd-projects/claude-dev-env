"""Tests for the broker's unattended launch profile: added to a claude print run only, with the full profile behind the opt-in."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import account_broker
import account_broker_unattended
import claude_account_worker
import invoke_code_review
import pytest
from account_broker_support import Account, Meters, Product, ProductAdapter
from dev_env_scripts_constants.claude_account_worker_constants import DEFAULT_PERMISSION_MODE
from dev_env_scripts_constants.code_review_constants import PERMISSION_MODE_BYPASS

NOW = datetime(2026, 10, 3, tzinfo=timezone.utc)

SECURITY_REVIEW_ARGUMENTS = (
    "claude",
    "-p",
    "--model",
    "claude-opus-5-5",
    "--effort",
    "low",
    "--restricted",
    "--tools",
    "Read,Glob,Grep,Bash,Task,LS",
    "--permission-mode",
    "dontAsk",
    "--mcp-config",
    '{"mcpServers":{}}',
    "--strict-mcp-config",
    "--output-format",
    "json",
    "--json-schema",
    "schema.json",
    "Review the diff.",
)
TRIAL_ARGUMENTS = (
    "claude",
    "-p",
    "--model",
    "claude-sonnet-5-5",
    "--effort",
    "medium",
    "--max-turns",
    "60",
    "--allowedTools",
    "Bash",
    "--permission-mode",
    "acceptEdits",
    "--output-format",
    "stream-json",
    "--verbose",
    "Fix the bug.",
)


def _meters() -> Meters:
    return Meters(
        80,
        NOW + timedelta(hours=5),
        80,
        NOW + timedelta(days=3),
        "team",
        False,
        False,
        None,
    )


@pytest.fixture(autouse=True)
def broker_state_stays_in_the_test_folder(tmp_path: Path) -> None:
    assert tmp_path in account_broker.broker_state_path().parents


@pytest.fixture
def account_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "profiles" / "editor"
    (home / "rules").mkdir(parents=True)
    (home / "CLAUDE.md").write_text("@../AGENTS.md\n", encoding="utf-8")
    account = Account(Product.CLAUDE, "editor", home, profile="editor")
    adapter = ProductAdapter(
        lambda: (account,),
        lambda each_account: _meters(),
        "CLAUDE_CONFIG_DIR",
        ("rate limit",),
    )
    monkeypatch.setitem(account_broker.all_product_adapters, Product.CLAUDE, adapter)
    return home


@pytest.fixture
def codex_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "codex" / "one"
    home.mkdir(parents=True)
    account = Account(Product.CODEX, "one", home)
    adapter = ProductAdapter(
        lambda: (account,),
        lambda each_account: _meters(),
        "CODEX_HOME",
        ("rate limit",),
    )
    monkeypatch.setitem(account_broker.all_product_adapters, Product.CODEX, adapter)
    return home


def _opt_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, all_fields: dict[str, object]
) -> Path:
    opt_in_path = tmp_path / "live-home" / "unattended-adapter.json"
    opt_in_path.parent.mkdir(parents=True, exist_ok=True)
    opt_in_path.write_text(json.dumps(all_fields), encoding="utf-8")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(opt_in_path.parent))
    return opt_in_path


def _launched(
    product: Product, all_argv: tuple[str, ...]
) -> tuple[list[str], dict[str, str], int]:
    all_launches: list[tuple[list[str], dict[str, str]]] = []

    def runner(command: object, **options: object) -> subprocess.CompletedProcess[str]:
        all_launches.append((list(command), dict(options["env"])))
        return subprocess.CompletedProcess(command, 3, "served", "")

    with account_broker.override_subprocess_runner(runner):
        outcome, _ = account_broker._execute(product, all_argv, now=NOW)
    assert len(all_launches) == 1
    return all_launches[0][0], all_launches[0][1], outcome.returncode


@pytest.mark.parametrize("all_fields", [None, {"enabled": "yes"}], ids=["no-file", "not-a-boolean"])
def test_print_trial_leaves_out_only_the_attended_rules_while_the_opt_in_is_off(
    account_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, all_fields: dict[str, object] | None
) -> None:
    if all_fields is not None:
        _opt_in(tmp_path, monkeypatch, all_fields)

    launched_argv, launched_environment, exit_code = _launched(Product.CLAUDE, TRIAL_ARGUMENTS)

    assert launched_argv[:2] == ["claude", "--settings"]
    assert launched_argv[3:] == list(TRIAL_ARGUMENTS[1:])
    rules_directory = (account_home / "rules").as_posix()
    assert json.loads(Path(launched_argv[2]).read_text(encoding="utf-8")) == {
        "claudeMdExcludes": [
            f"{rules_directory}/attended-sessions.md",
            f"{rules_directory}/correction-lens.md",
            f"{rules_directory}/question-presentation.md",
        ]
    }
    assert "CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE" not in launched_environment
    assert exit_code == 3


def test_print_trial_launches_as_written_when_the_opt_in_file_says_false(
    account_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _opt_in(tmp_path, monkeypatch, {"enabled": False})

    launched_argv, _, exit_code = _launched(Product.CLAUDE, TRIAL_ARGUMENTS)

    assert launched_argv == list(TRIAL_ARGUMENTS)
    assert exit_code == 3


def test_print_trial_names_a_linked_rule_file_by_both_paths(account_home: Path, tmp_path: Path) -> None:
    shared_rule = tmp_path / "shared" / "correction-lens.md"
    shared_rule.parent.mkdir()
    shared_rule.write_text("# Correction lens\n", encoding="utf-8")
    try:
        (account_home / "rules" / "correction-lens.md").symlink_to(shared_rule)
    except OSError:
        pytest.skip("this host cannot create a file link")

    launched_argv, _, _ = _launched(Product.CLAUDE, TRIAL_ARGUMENTS)

    all_excludes = json.loads(Path(launched_argv[2]).read_text(encoding="utf-8"))["claudeMdExcludes"]
    assert (account_home / "rules" / "correction-lens.md").as_posix() in all_excludes
    assert shared_rule.resolve().as_posix() in all_excludes


def test_opted_in_print_trial_gets_the_settings_profile_that_excludes_the_rules_and_keeps_the_user_claude_md(
    account_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opt_in_path = _opt_in(tmp_path, monkeypatch, {"enabled": True})

    launched_argv, _, exit_code = _launched(Product.CLAUDE, TRIAL_ARGUMENTS)

    assert launched_argv[0] == "claude"
    assert launched_argv[1] == "--settings"
    assert launched_argv[3:] == list(TRIAL_ARGUMENTS[1:])
    profile = json.loads(Path(launched_argv[2]).read_text(encoding="utf-8"))
    assert profile["claudeMdExcludes"][0] == f"{(account_home / 'rules').as_posix()}/**"
    assert not any(each_pattern.endswith("CLAUDE.md") for each_pattern in profile["claudeMdExcludes"])
    assert profile["env"] == {"CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE": str(opt_in_path)}
    assert exit_code == 3


@pytest.mark.usefixtures("account_home")
@pytest.mark.parametrize(
    "all_fields",
    [{"enabled": True}, {"enabled": True, "prune_tools_and_mcp": True}],
    ids=["profile-on", "pruning-on"],
)
def test_security_review_argv_and_environment_pass_the_broker_byte_identical(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, all_fields: dict[str, object]
) -> None:
    _opt_in(tmp_path, monkeypatch, all_fields)

    launched_argv, launched_environment, _ = _launched(
        Product.CLAUDE, SECURITY_REVIEW_ARGUMENTS
    )

    assert launched_argv == list(SECURITY_REVIEW_ARGUMENTS)
    assert "CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE" not in launched_environment


@pytest.mark.usefixtures("account_home")
def test_opted_in_interactive_claude_command_launches_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _opt_in(tmp_path, monkeypatch, {"enabled": True, "prune_tools_and_mcp": True})

    assert _launched(Product.CLAUDE, ("claude", "--resume", "abc"))[0] == [
        "claude",
        "--resume",
        "abc",
    ]


@pytest.mark.usefixtures("codex_home")
def test_opted_in_codex_child_launches_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _opt_in(tmp_path, monkeypatch, {"enabled": True, "prune_tools_and_mcp": True})
    codex_arguments = ("codex", "exec", "-p", "profile", "--json", "Fix the bug.")

    assert _launched(Product.CODEX, codex_arguments)[0] == list(codex_arguments)


@pytest.mark.usefixtures("account_home")
def test_adapter_that_raises_leaves_the_print_trial_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _opt_in(tmp_path, monkeypatch, {"enabled": True})
    adapter = account_broker_unattended._adapter_module(os.environ)
    assert adapter is not None

    def raise_unreadable(*all_arguments: object) -> object:
        raise ValueError("unreadable adapter file")

    monkeypatch.setattr(adapter, "profile_settings", raise_unreadable)

    assert _launched(Product.CLAUDE, TRIAL_ARGUMENTS)[0] == list(TRIAL_ARGUMENTS)


@pytest.mark.usefixtures("account_home")
def test_adapter_missing_a_function_leaves_the_print_trial_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _opt_in(tmp_path, monkeypatch, {"enabled": True})
    adapter = account_broker_unattended._adapter_module(os.environ)
    assert adapter is not None
    monkeypatch.delattr(adapter, "profile_settings")

    assert _launched(Product.CLAUDE, TRIAL_ARGUMENTS)[0] == list(TRIAL_ARGUMENTS)


@pytest.mark.usefixtures("account_home")
def test_adapter_runtime_error_launches_the_print_trial_unchanged_and_keeps_its_exit_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _opt_in(tmp_path, monkeypatch, {"enabled": True})
    adapter = account_broker_unattended._adapter_module(os.environ)
    assert adapter is not None

    def raise_runtime_error(*all_arguments: object) -> object:
        raise RuntimeError("adapter state broke")

    monkeypatch.setattr(adapter, "profile_settings", raise_runtime_error)

    launched_argv, _, exit_code = _launched(Product.CLAUDE, TRIAL_ARGUMENTS)
    assert launched_argv == list(TRIAL_ARGUMENTS)
    assert exit_code == 3


@pytest.mark.usefixtures("account_home")
def test_adapter_import_runtime_error_launches_the_print_trial_unchanged_and_keeps_its_exit_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _opt_in(tmp_path, monkeypatch, {"enabled": True})

    def raise_runtime_error(module_name: str) -> object:
        raise RuntimeError(f"{module_name} raised while it loaded")

    monkeypatch.setattr(account_broker_unattended, "importlib", SimpleNamespace(import_module=raise_runtime_error))

    launched_argv, _, exit_code = _launched(Product.CLAUDE, TRIAL_ARGUMENTS)
    assert launched_argv == list(TRIAL_ARGUMENTS)
    assert exit_code == 3


@pytest.mark.usefixtures("account_home")
def test_adapter_import_plain_exception_launches_the_print_trial_unchanged_and_keeps_its_exit_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _opt_in(tmp_path, monkeypatch, {"enabled": True})

    def raise_plain_exception(module_name: str) -> object:
        raise Exception(f"{module_name} raised while it loaded")

    monkeypatch.setattr(account_broker_unattended, "importlib", SimpleNamespace(import_module=raise_plain_exception))

    launched_argv, _, exit_code = _launched(Product.CLAUDE, TRIAL_ARGUMENTS)
    assert launched_argv == list(TRIAL_ARGUMENTS)
    assert exit_code == 3


@pytest.mark.usefixtures("account_home")
def test_missing_unattended_launch_module_launches_the_print_trial_unchanged_and_keeps_its_exit_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _opt_in(tmp_path, monkeypatch, {"enabled": True})
    monkeypatch.setitem(sys.modules, account_broker.UNATTENDED_LAUNCH_MODULE_NAME, None)

    launched_argv, _, exit_code = _launched(Product.CLAUDE, TRIAL_ARGUMENTS)
    assert launched_argv == list(TRIAL_ARGUMENTS)
    assert exit_code == 3


@pytest.mark.parametrize("folder_name", ["Tom&Co", "50%", "Hi!", "a^b"])
def test_profile_folder_with_a_cmd_metacharacter_leaves_the_print_trial_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, account_home: Path, folder_name: str
) -> None:
    _opt_in(tmp_path, monkeypatch, {"enabled": True})
    state_directory = tmp_path / folder_name / "account-broker"

    launched_argv = account_broker_unattended.unattended_launch_arguments(TRIAL_ARGUMENTS, account_home, state_directory)

    assert launched_argv == list(TRIAL_ARGUMENTS)
    assert not state_directory.exists()


@pytest.mark.usefixtures("account_home")
def test_profile_survives_another_broker_holding_the_same_profile_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _opt_in(tmp_path, monkeypatch, {"enabled": True})
    replace_file = account_broker_unattended.os.replace

    def replace_held_by_another_broker(staging_path: Path, target_path: Path) -> None:
        replace_file(staging_path, target_path)
        if "unattended-profiles" in Path(target_path).parts:
            raise PermissionError("another broker is reading the profile")

    monkeypatch.setattr(account_broker_unattended.os, "replace", replace_held_by_another_broker)
    first_argv = _launched(Product.CLAUDE, TRIAL_ARGUMENTS)[0]
    profile_directory = Path(first_argv[2]).parent

    assert first_argv[1] == "--settings"
    assert list(profile_directory.glob("*.tmp")) == []


@pytest.mark.usefixtures("account_home")
def test_pruning_adds_the_six_tools_and_the_empty_server_list_to_a_plain_print_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _opt_in(tmp_path, monkeypatch, {"enabled": True, "prune_tools_and_mcp": True})

    launched_argv, _, _ = _launched(Product.CLAUDE, ("claude", "-p", "hello"))

    assert launched_argv[:3] == ["claude", "--tools", "Read,Edit,Write,Glob,Grep,Bash"]
    assert launched_argv[3] == "--mcp-config"
    assert json.loads(Path(launched_argv[4]).read_text(encoding="utf-8")) == {
        "mcpServers": {}
    }
    assert launched_argv[5:7] == ["--strict-mcp-config", "--settings"]
    assert launched_argv[8:] == ["-p", "hello"]


@pytest.mark.usefixtures("account_home")
def test_pruning_limits_a_trial_that_allows_bash_to_the_six_tools(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _opt_in(tmp_path, monkeypatch, {"enabled": True, "prune_tools_and_mcp": True})

    launched_argv, _, _ = _launched(Product.CLAUDE, TRIAL_ARGUMENTS)

    assert launched_argv[:3] == ["claude", "--tools", "Read,Edit,Write,Glob,Grep,Bash"]
    assert launched_argv[launched_argv.index("--settings") + 2 :] == list(TRIAL_ARGUMENTS[1:])


def _account_worker_argv() -> tuple[str, ...]:
    return tuple(
        claude_account_worker._invocation(
            model=None, effort=None, permission_mode=DEFAULT_PERMISSION_MODE, is_streamed=False
        )
    )


def _code_review_argv() -> tuple[str, ...]:
    return ("claude", *invoke_code_review.build_code_review_arguments())


@pytest.mark.usefixtures("account_home")
@pytest.mark.parametrize("build_child_argv", [_account_worker_argv, _code_review_argv], ids=["account-worker", "code-review"])
def test_pruning_adds_no_tool_limit_to_a_child_that_asks_for_every_tool(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, build_child_argv: Callable[[], tuple[str, ...]]
) -> None:
    _opt_in(tmp_path, monkeypatch, {"enabled": True, "prune_tools_and_mcp": True})
    monkeypatch.setattr(invoke_code_review, "PERMISSION_MODE_BYPASS", PERMISSION_MODE_BYPASS)
    child_argv = build_child_argv()

    launched_argv, _, _ = _launched(Product.CLAUDE, child_argv)

    assert "--tools" not in launched_argv
    assert launched_argv[1] == "--mcp-config"
    assert launched_argv[3:5] == ["--strict-mcp-config", "--settings"]
    assert launched_argv[6:] == list(child_argv[1:])


@pytest.mark.usefixtures("account_home")
def test_profile_without_pruning_adds_no_tools_to_a_trial_that_allows_bash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _opt_in(tmp_path, monkeypatch, {"enabled": True})

    launched_argv, _, _ = _launched(Product.CLAUDE, TRIAL_ARGUMENTS)

    assert launched_argv[1] == "--settings"
    assert launched_argv[3:] == list(TRIAL_ARGUMENTS[1:])


@pytest.mark.usefixtures("account_home")
def test_pruning_with_a_broken_instruction_source_launches_the_child_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _opt_in(tmp_path, monkeypatch, {"enabled": True, "prune_tools_and_mcp": True})
    adapter = account_broker_unattended._adapter_module(os.environ)
    assert adapter is not None

    def raise_missing_key() -> object:
        raise KeyError("pruned_built_in_tools")

    monkeypatch.setattr(adapter, "load_instruction_source", raise_missing_key)

    assert _launched(Product.CLAUDE, ("claude", "-p", "hello"))[0] == ["claude", "-p", "hello"]


@pytest.mark.usefixtures("account_home")
def test_profile_without_pruning_writes_no_empty_mcp_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _opt_in(tmp_path, monkeypatch, {"enabled": True})

    launched_argv, _, _ = _launched(Product.CLAUDE, TRIAL_ARGUMENTS)

    assert not (Path(launched_argv[2]).parent / "empty-mcp-config.json").exists()


@pytest.mark.usefixtures("account_home")
def test_ci_exemption_launches_a_github_actions_print_run_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _opt_in(tmp_path, monkeypatch, {"enabled": True, "exempt_ci_jobs": True})
    monkeypatch.setenv("GITHUB_ACTIONS", "true")

    assert _launched(Product.CLAUDE, TRIAL_ARGUMENTS)[0] == list(TRIAL_ARGUMENTS)
