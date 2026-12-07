"""Tests for the hooks' bridge to the shared unattended adapter."""

from __future__ import annotations

import ast
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType

import pytest

from hooks_constants import unattended_session
from hooks_constants.unattended_session_constants import ALL_ADAPTER_FAILURE_TYPES

PACKAGE_ROOT = Path(__file__).resolve().parents[2]
ALL_ADAPTER_MODULE_PREFIXES = ("unattended_adapter", "process_command_line")


def test_bridge_finds_the_adapter_beside_the_hooks_folder() -> None:
    assert unattended_session.adapter_scripts_directory({}) == (
        PACKAGE_ROOT / "_shared" / "unattended-adapter" / "scripts"
    )


def test_bridge_finds_the_adapter_in_the_home_managed_root_when_hooks_run_from_the_agents_home(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    agents_home_module = tmp_path / ".agents" / "hooks" / "hooks_constants" / "unattended_session.py"
    agents_home_module.parent.mkdir(parents=True)
    agents_home_module.touch()
    installed_scripts = tmp_path / ".claude" / "_shared" / "unattended-adapter" / "scripts"
    installed_scripts.mkdir(parents=True)
    (installed_scripts / "unattended_adapter.py").touch()
    monkeypatch.setattr(unattended_session, "__file__", str(agents_home_module))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))

    assert unattended_session.adapter_scripts_directory({}) == installed_scripts


@pytest.fixture
def fresh_adapter_import(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Import the adapter afresh from the test's install and drop that import afterwards."""
    monkeypatch.setattr(sys, "path", list(sys.path))
    all_adapter_modules_before = _drop_adapter_modules()
    yield
    _drop_adapter_modules()
    sys.modules.update(all_adapter_modules_before)


def _drop_adapter_modules() -> dict[str, ModuleType]:
    all_adapter_modules = {
        name: module for name, module in sys.modules.items() if name.startswith(ALL_ADAPTER_MODULE_PREFIXES)
    }
    for each_name in all_adapter_modules:
        del sys.modules[each_name]
    return all_adapter_modules


def _link_directory(from_link: Path, to_target: Path) -> None:
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(from_link), str(to_target)], check=True, capture_output=True)
        return
    from_link.symlink_to(to_target, target_is_directory=True)


def _agents_home_install(install_home: Path, is_hooks_linked: bool) -> tuple[Path, Path]:
    agents_hooks = install_home / ".agents" / "hooks"
    agents_home_module = agents_hooks / "hooks_constants" / "unattended_session.py"
    agents_home_module.parent.mkdir(parents=True)
    agents_home_module.touch()
    managed_root = install_home / ".claude"
    managed_root.mkdir()
    if is_hooks_linked:
        _link_directory(managed_root / "hooks", agents_hooks)
    else:
        (managed_root / "hooks").mkdir()
    installed_scripts = managed_root / "_shared" / "unattended-adapter" / "scripts"
    installed_scripts.mkdir(parents=True)
    (installed_scripts / "unattended_adapter.py").touch()
    return agents_home_module, installed_scripts


@pytest.mark.parametrize(
    ("is_hooks_linked", "is_found"), [(True, True), (False, False)], ids=["hooks-linked", "hooks-not-linked"]
)
def test_bridge_finds_the_adapter_in_the_managed_root_linked_to_the_agents_home_for_another_account_home(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, is_hooks_linked: bool, is_found: bool
) -> None:
    agents_home_module, installed_scripts = _agents_home_install(tmp_path / "install", is_hooks_linked)
    account_home = tmp_path / "install" / ".claude-profiles" / "second"
    account_home.mkdir(parents=True)
    other_home = tmp_path / "other-home"
    other_home.mkdir()
    monkeypatch.setattr(unattended_session, "__file__", str(agents_home_module))
    monkeypatch.setenv("HOME", str(other_home))
    monkeypatch.setenv("USERPROFILE", str(other_home))

    assert unattended_session.adapter_scripts_directory({"CLAUDE_CONFIG_DIR": str(account_home)}) == (
        installed_scripts if is_found else None
    )


def test_bridge_prefers_the_linked_managed_root_over_the_account_home_as_the_broker_does(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    agents_home_module, installed_scripts = _agents_home_install(tmp_path / "install", is_hooks_linked=True)
    account_home = tmp_path / "install" / ".claude-profiles" / "second"
    account_scripts = account_home / "_shared" / "unattended-adapter" / "scripts"
    account_scripts.mkdir(parents=True)
    (account_scripts / "unattended_adapter.py").touch()
    monkeypatch.setattr(unattended_session, "__file__", str(agents_home_module))

    assert unattended_session.adapter_scripts_directory({"CLAUDE_CONFIG_DIR": str(account_home)}) == installed_scripts


def test_bridge_skips_the_linked_managed_root_when_its_hooks_link_cannot_be_read(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    agents_home_module, _ = _agents_home_install(tmp_path / "install", is_hooks_linked=True)
    unreadable_hooks = tmp_path / "install" / ".claude" / "hooks"
    original_is_dir = Path.is_dir

    def is_dir_denied_for_the_hooks_link(self: Path, *all_arguments: object, **all_keywords: object) -> bool:
        if self == unreadable_hooks:
            raise PermissionError(13, "Access is denied", str(self))
        return original_is_dir(self, *all_arguments, **all_keywords)

    monkeypatch.setattr(unattended_session, "__file__", str(agents_home_module))
    monkeypatch.setattr(unattended_session.Path, "is_dir", is_dir_denied_for_the_hooks_link)
    monkeypatch.setenv("HOME", str(tmp_path / "other-home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "other-home"))

    assert unattended_session.adapter_scripts_directory({}) is None


def test_bridge_reports_attended_when_the_linked_install_has_the_adapter_but_the_home_folder_cannot_be_read(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, fresh_adapter_import: None
) -> None:
    agents_home_module, installed_scripts = _agents_home_install(tmp_path / "install", is_hooks_linked=True)
    shutil.copytree(PACKAGE_ROOT / "_shared" / "unattended-adapter", installed_scripts.parent, dirs_exist_ok=True)
    opt_in_path = tmp_path / "unattended-adapter.json"
    opt_in_path.write_text(json.dumps({"enabled": True, "send_batching_paragraph": True}), encoding="utf-8")
    environment = {"CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE": str(opt_in_path), "CLAUDE_CODE_SESSION_ATTENDED": "0"}

    def raise_no_home() -> Path:
        raise RuntimeError("Could not determine home directory.")

    monkeypatch.setattr(unattended_session, "__file__", str(agents_home_module))
    monkeypatch.setattr(unattended_session.Path, "home", staticmethod(raise_no_home))

    assert unattended_session.adapter_scripts_directory(environment) == installed_scripts
    assert unattended_session.is_unattended_adapter_session(environment) is False
    assert unattended_session.unattended_batching_paragraph(environment) is None


def test_bridge_reports_attended_when_the_home_folder_cannot_be_read(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    agents_home_module = tmp_path / ".agents" / "hooks" / "hooks_constants" / "unattended_session.py"
    agents_home_module.parent.mkdir(parents=True)
    agents_home_module.touch()

    def raise_no_home() -> Path:
        raise RuntimeError("Could not determine home directory.")

    monkeypatch.setattr(unattended_session, "__file__", str(agents_home_module))
    monkeypatch.setattr(unattended_session.Path, "home", staticmethod(raise_no_home))

    assert unattended_session.adapter_scripts_directory({}) is None


@pytest.mark.parametrize("is_switch_on", [False, True], ids=["switch-off", "switch-on"])
def test_bridge_reads_the_batching_paragraph_only_when_its_switch_is_on(tmp_path: Path, is_switch_on: bool) -> None:
    source = json.loads((PACKAGE_ROOT / "_shared" / "unattended-adapter" / "unattended.json").read_text(encoding="utf-8"))
    opt_in_path = tmp_path / "unattended-adapter.json"
    opt_in_path.write_text(json.dumps({"enabled": True, "send_batching_paragraph": is_switch_on}), encoding="utf-8")

    paragraph = unattended_session.unattended_batching_paragraph({"CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE": str(opt_in_path)})

    assert paragraph == (source["batching_paragraph"] if is_switch_on else None)


def test_bridge_reports_attended_when_the_adapter_folder_is_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    opt_in_path = tmp_path / "unattended-adapter.json"
    opt_in_path.write_text(json.dumps({"enabled": True}), encoding="utf-8")
    monkeypatch.setattr(
        unattended_session, "adapter_scripts_directory", lambda all_environment: None
    )

    assert (
        unattended_session.is_unattended_adapter_session(
            {
                "CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE": str(opt_in_path),
                "CLAUDE_CODE_SESSION_ATTENDED": "0",
            }
        )
        is False
    )


def test_bridge_reports_an_opted_in_print_run(tmp_path: Path) -> None:
    opt_in_path = tmp_path / "unattended-adapter.json"
    opt_in_path.write_text(json.dumps({"enabled": True}), encoding="utf-8")

    assert (
        unattended_session.is_unattended_adapter_session(
            {
                "CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE": str(opt_in_path),
                "CLAUDE_CODE_SESSION_ATTENDED": "0",
            }
        )
        is True
    )


def test_bridge_reports_attended_for_a_fresh_install(tmp_path: Path) -> None:
    assert (
        unattended_session.is_unattended_adapter_session(
            {"CLAUDE_CONFIG_DIR": str(tmp_path / "fresh"), "CLAUDE_CODE_SESSION_ATTENDED": "0"}
        )
        is False
    )


def test_bridge_reports_attended_when_the_adapter_module_does_not_parse(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    opt_in_path = tmp_path / "unattended-adapter.json"
    opt_in_path.write_text(json.dumps({"enabled": True}), encoding="utf-8")

    def raise_syntax_error(module_name: str) -> object:
        raise SyntaxError("half-written adapter file")

    monkeypatch.setattr(unattended_session.importlib, "import_module", raise_syntax_error)

    assert unattended_session.is_unattended_adapter_session(
        {"CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE": str(opt_in_path), "CLAUDE_CODE_SESSION_ATTENDED": "0"}
    ) is False


def _break_runtime_error_on_import(adapter_text: str) -> str:
    future_import = "from __future__ import annotations\n"
    return adapter_text.replace(future_import, future_import + "raise RuntimeError('adapter broke at import')\n", 1)


def _break_plain_exception_on_import(adapter_text: str) -> str:
    future_import = "from __future__ import annotations\n"
    return adapter_text.replace(future_import, future_import + "raise Exception('adapter broke at import')\n", 1)


def _break_detector_with_stop_iteration(adapter_text: str) -> str:
    return adapter_text.replace(
        "def is_adapter_active(",
        "def is_adapter_active(*all_arguments, **all_options):\n    raise StopIteration\n\n\ndef renamed_is_adapter_active(",
        1,
    )


def _break_detector_name(adapter_text: str) -> str:
    return adapter_text.replace("def is_adapter_active(", "def renamed_is_adapter_active(")


def _break_paragraph_name(adapter_text: str) -> str:
    return adapter_text.replace("def adapter_batching_paragraph(", "def renamed_adapter_batching_paragraph(")


@pytest.mark.parametrize(
    ("break_adapter", "is_session_unattended", "is_paragraph_sent"),
    [
        (_break_runtime_error_on_import, False, False),
        (_break_plain_exception_on_import, False, False),
        (_break_detector_name, False, True),
        (_break_detector_with_stop_iteration, False, True),
        (_break_paragraph_name, True, False),
    ],
    ids=[
        "runtime-error-on-import",
        "plain-exception-on-import",
        "no-is-adapter-active",
        "is-adapter-active-raises-stop-iteration",
        "no-adapter-batching-paragraph",
    ],
)
def test_bridge_falls_back_without_raising_when_the_installed_adapter_is_broken(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    fresh_adapter_import: None,
    break_adapter: Callable[[str], str],
    is_session_unattended: bool,
    is_paragraph_sent: bool,
) -> None:
    source = json.loads((PACKAGE_ROOT / "_shared" / "unattended-adapter" / "unattended.json").read_text(encoding="utf-8"))
    agents_home_module, installed_scripts = _agents_home_install(tmp_path / "install", is_hooks_linked=True)
    shutil.copytree(PACKAGE_ROOT / "_shared" / "unattended-adapter", installed_scripts.parent, dirs_exist_ok=True)
    adapter_path = installed_scripts / "unattended_adapter.py"
    adapter_path.write_text(break_adapter(adapter_path.read_text(encoding="utf-8")), encoding="utf-8")
    opt_in_path = tmp_path / "unattended-adapter.json"
    opt_in_path.write_text(json.dumps({"enabled": True, "send_batching_paragraph": True}), encoding="utf-8")
    environment = {"CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE": str(opt_in_path), "CLAUDE_CODE_SESSION_ATTENDED": "0"}
    monkeypatch.setattr(unattended_session, "__file__", str(agents_home_module))

    assert unattended_session.adapter_scripts_directory(environment) == installed_scripts
    assert unattended_session.is_unattended_adapter_session(environment) is is_session_unattended
    assert unattended_session.unattended_batching_paragraph(environment) == (
        source["batching_paragraph"] if is_paragraph_sent else None
    )


def _assigned_name(assignment: ast.Assign | ast.AnnAssign) -> str | None:
    target = assignment.target if isinstance(assignment, ast.AnnAssign) else assignment.targets[0]
    return target.id if isinstance(target, ast.Name) else None


def test_bridge_catches_the_same_adapter_failure_types_as_the_broker() -> None:
    broker_constants = ast.parse(
        (PACKAGE_ROOT / "scripts" / "dev_env_scripts_constants" / "account_broker_constants.py").read_text(
            encoding="utf-8"
        )
    )
    all_broker_tuples = [
        each_node.value
        for each_node in ast.walk(broker_constants)
        if isinstance(each_node, (ast.Assign, ast.AnnAssign))
        and _assigned_name(each_node) == "ALL_ADAPTER_FAILURE_TYPES"
    ]

    assert len(all_broker_tuples) == 1, "the broker constants hold no single ALL_ADAPTER_FAILURE_TYPES assignment"
    assert isinstance(all_broker_tuples[0], ast.Tuple)
    assert [ast.unparse(each_element) for each_element in all_broker_tuples[0].elts] == [
        each_type.__name__ for each_type in ALL_ADAPTER_FAILURE_TYPES
    ]
