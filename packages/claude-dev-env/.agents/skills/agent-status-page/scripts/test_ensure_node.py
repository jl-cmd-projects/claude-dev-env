"""Behavior tests for ensure_node with a stand-in nodejs.org, so no test downloads or installs Node."""

from __future__ import annotations

import hashlib
import http.client
import importlib
import io
import json
import sys
import tarfile
from collections.abc import Callable
from pathlib import Path

import pytest

SCRIPTS_DIRECTORY = Path(__file__).resolve().parent
if str(SCRIPTS_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIRECTORY))

ensure_node = importlib.import_module("ensure_node")

VERSION = "v26.15.1"
PROGRAM = b"stand-in node program"


def _archive(member_name: str) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        member = tarfile.TarInfo(member_name)
        member.size = len(PROGRAM)
        archive.addfile(member, io.BytesIO(PROGRAM))
    return buffer.getvalue()


def _nodejs_org(
    file_name: str, content: bytes, checksum: str | None = None
) -> Callable[[str], bytes]:
    root = f"https://nodejs.org/dist/{VERSION}"
    listed = checksum or hashlib.sha256(content).hexdigest()
    all_pages = {
        "https://nodejs.org/dist/index.json": json.dumps(
            [{"version": "v27.0.0", "lts": False}, {"version": VERSION, "lts": "Name"}]
        ).encode(),
        f"{root}/SHASUMS256.txt": f"{listed}  {file_name}\n".encode(),
        f"{root}/{file_name}": content,
    }
    return all_pages.__getitem__


def _refuse_fetch(url: str) -> bytes:
    raise AssertionError(f"nothing may be downloaded, but {url} was asked for")


@pytest.fixture
def home_without_node(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    return tmp_path


def test_present_on_path_prints_it_and_downloads_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(ensure_node.shutil, "which", lambda _command: "/usr/bin/node")
    assert ensure_node.main(_refuse_fetch) == 0
    assert capsys.readouterr().out.strip() == str(Path("/usr/bin/node"))


@pytest.mark.parametrize(
    ("system", "machine", "file_name", "content", "installed_name"),
    [
        ("Windows", "AMD64", "win-x64/node.exe", PROGRAM, "node.exe"),
        (
            "Linux",
            "x86_64",
            f"node-{VERSION}-linux-x64.tar.gz",
            _archive(f"node-{VERSION}-linux-x64/bin/node"),
            "node",
        ),
        (
            "Darwin",
            "arm64",
            f"node-{VERSION}-darwin-arm64.tar.gz",
            _archive(f"node-{VERSION}-darwin-arm64/bin/node"),
            "node",
        ),
    ],
)
def test_missing_installs_the_long_term_support_program_once(
    home_without_node: Path,
    system: str,
    machine: str,
    file_name: str,
    content: bytes,
    installed_name: str,
) -> None:
    fetch = _nodejs_org(file_name, content)
    assert ensure_node.find_node(system) is None
    installed = ensure_node.install_node(system, machine, fetch, lambda _program: None)
    assert installed == home_without_node / ".local" / "bin" / installed_name
    assert installed.read_bytes() == PROGRAM
    assert ensure_node.find_node(system) == installed
    assert [each.name for each in installed.parent.iterdir()] == [installed_name]


def test_a_wrong_checksum_installs_nothing(home_without_node: Path) -> None:
    fetch = _nodejs_org("win-x64/node.exe", PROGRAM, checksum="0" * 64)
    with pytest.raises(ValueError, match="does not match the checksum"):
        ensure_node.install_node("Windows", "AMD64", fetch, lambda _program: None)
    assert ensure_node.find_node("Windows") is None


def test_a_program_that_does_not_run_is_removed_and_reported(
    home_without_node: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(ensure_node.platform, "system", lambda: "Windows")
    monkeypatch.setattr(ensure_node.platform, "machine", lambda: "AMD64")
    assert ensure_node.main(_nodejs_org("win-x64/node.exe", PROGRAM)) == 1
    assert capsys.readouterr().err.startswith("Node.js is missing and was not installed")
    assert list((home_without_node / ".local" / "bin").iterdir()) == []


def test_an_unsupported_machine_is_named(home_without_node: Path) -> None:
    with pytest.raises(ValueError, match="FreeBSD on amd64"):
        ensure_node.install_node("FreeBSD", "amd64", _refuse_fetch)


def test_a_dropped_download_is_reported_in_one_line(
    home_without_node: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(ensure_node.platform, "system", lambda: "Windows")
    monkeypatch.setattr(ensure_node.platform, "machine", lambda: "AMD64")

    def dropped(_url: str) -> bytes:
        raise http.client.IncompleteRead(b"")

    assert ensure_node.main(dropped) == 1
    assert len(capsys.readouterr().err.splitlines()) == 1


def test_a_second_install_during_the_first_leaves_one_working_node(
    home_without_node: Path,
) -> None:
    fetch = _nodejs_org("win-x64/node.exe", PROGRAM)
    target = home_without_node / ".local" / "bin" / "node.exe"

    def other_install_finishes_first(_program: Path) -> None:
        target.write_bytes(PROGRAM)

    installed = ensure_node.install_node(
        "Windows", "AMD64", fetch, other_install_finishes_first
    )
    assert installed == target
    assert [each.name for each in target.parent.iterdir()] == ["node.exe"]


def test_a_missing_node_is_installed_and_its_path_is_printed(
    home_without_node: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(ensure_node.platform, "system", lambda: "Windows")
    monkeypatch.setattr(ensure_node.platform, "machine", lambda: "AMD64")
    fetch = _nodejs_org("win-x64/node.exe", PROGRAM)
    assert ensure_node.main(fetch, lambda _program: None) == 0
    installed = home_without_node / ".local" / "bin" / "node.exe"
    assert capsys.readouterr().out.strip() == str(installed)
    assert installed.read_bytes() == PROGRAM
