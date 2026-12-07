"""Tests for the hooks' bridge to the shared unattended adapter."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from hooks_constants import unattended_session

PACKAGE_ROOT = Path(__file__).resolve().parents[2]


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
