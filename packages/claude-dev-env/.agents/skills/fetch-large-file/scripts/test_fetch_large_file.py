"""Run the fetch command as an agent runs it, against a local file store and a local proxy that refuses hosts."""

from __future__ import annotations

import hashlib
import os
import socketserver
import subprocess
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

SCRIPT_PATH = Path(__file__).resolve().parent / "fetch_large_file.py"
PACKAGE_BYTES = b"theme package bytes " * 4096
OTHER_BYTES = b"second package " * 1024
ALL_STORED_FILES = {"package-a": PACKAGE_BYTES, "package-b": OTHER_BYTES}
NOT_SHARED_ID = "private-file"


def _md5(content: bytes) -> str:
    return hashlib.md5(content, usedforsecurity=False).hexdigest()


class FileStoreHandler(BaseHTTPRequestHandler):
    def do_HEAD(self) -> None:
        self.send_response(404)
        self.end_headers()

    def do_GET(self) -> None:
        file_id = parse_qs(urlsplit(self.path).query).get("id", [""])[0]
        if file_id == NOT_SHARED_ID:
            page = b"<html>Sign in</html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)
            return
        content = ALL_STORED_FILES[file_id]
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, format: str, *all_arguments: object) -> None:
        return None


class RefusingProxyHandler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        self.rfile.readline()
        self.wfile.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")


@pytest.fixture
def store_url() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), FileStoreHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/download?id={{file_id}}"
    server.shutdown()


@pytest.fixture
def refusing_proxy() -> Iterator[str]:
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), RefusingProxyHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def run_fetch(all_arguments: list[str], proxy_url: str = "") -> subprocess.CompletedProcess[str]:
    all_environment = {
        each_name: each_value
        for each_name, each_value in os.environ.items()
        if each_name.lower() not in {"http_proxy", "https_proxy", "no_proxy", "all_proxy"}
    }
    all_environment["NO_PROXY"] = "127.0.0.1,localhost"
    if proxy_url:
        all_environment["HTTPS_PROXY"] = proxy_url
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *all_arguments],
        capture_output=True,
        text=True,
        env=all_environment,
        timeout=60,
        check=False,
    )


def file_arguments(file_id: str, name: str, content: bytes) -> list[str]:
    return ["--file", file_id, name, str(len(content)), _md5(content)]


def test_should_fetch_each_file_check_it_and_print_the_revoke_step(store_url: str, tmp_path: Path) -> None:
    completed = run_fetch(
        [
            "--destination", str(tmp_path),
            "--url-template", store_url,
            *file_arguments("package-a", "a.zip", PACKAGE_BYTES),
            *file_arguments("package-b", "b.zip", OTHER_BYTES),
        ]
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert (tmp_path / "a.zip").read_bytes() == PACKAGE_BYTES
    assert (tmp_path / "b.zip").read_bytes() == OTHER_BYTES
    assert f"sha256 {hashlib.sha256(PACKAGE_BYTES).hexdigest()}" in completed.stdout
    assert "revoke: turn link sharing off for package-a" in completed.stdout
    assert "revoke: turn link sharing off for package-b" in completed.stdout
    assert sorted(each_path.name for each_path in tmp_path.iterdir()) == ["a.zip", "b.zip"]


def test_should_name_each_host_to_allow_when_the_proxy_refuses_it(refusing_proxy: str, tmp_path: Path) -> None:
    completed = run_fetch(
        [
            "--destination", str(tmp_path / "work"),
            "--url-template", "https://files.blocked.test/download?id={file_id}",
            *file_arguments("package-a", "a.zip", PACKAGE_BYTES),
        ],
        refusing_proxy,
    )
    assert completed.returncode == 3
    assert "Network access" in completed.stdout
    assert "  files.blocked.test" in completed.stdout.splitlines()
    assert not (tmp_path / "work").exists()


def test_should_probe_both_drive_hosts_for_the_drive_address(refusing_proxy: str, tmp_path: Path) -> None:
    completed = run_fetch(
        ["--destination", str(tmp_path), *file_arguments("package-a", "a.zip", PACKAGE_BYTES)], refusing_proxy
    )
    assert completed.returncode == 3
    assert "  drive.google.com" in completed.stdout.splitlines()
    assert "  drive.usercontent.google.com" in completed.stdout.splitlines()


def test_should_say_a_file_is_not_shared_when_it_answers_with_a_page(store_url: str, tmp_path: Path) -> None:
    completed = run_fetch(
        [
            "--destination", str(tmp_path),
            "--url-template", store_url,
            *file_arguments(NOT_SHARED_ID, "a.zip", PACKAGE_BYTES),
        ]
    )
    assert completed.returncode == 4
    assert f"not shared: {NOT_SHARED_ID} answered with a web page" in completed.stdout
    assert f"revoke: turn link sharing off for {NOT_SHARED_ID}" in completed.stdout
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    ("expected_size", "expected_md5"),
    [(len(PACKAGE_BYTES) + 1, _md5(PACKAGE_BYTES)), (len(PACKAGE_BYTES), _md5(OTHER_BYTES))],
)
def test_should_remove_a_file_whose_size_or_md5_differs_from_its_metadata(
    store_url: str, tmp_path: Path, expected_size: int, expected_md5: str
) -> None:
    completed = run_fetch(
        [
            "--destination", str(tmp_path),
            "--url-template", store_url,
            "--file", "package-a", "a.zip", str(expected_size), expected_md5,
        ]
    )
    assert completed.returncode == 5
    assert "mismatch: package-a" in completed.stdout
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("unsafe_name", ["../a.zip", "nested/a.zip", ".."])
def test_should_refuse_a_name_that_holds_a_path_part(store_url: str, tmp_path: Path, unsafe_name: str) -> None:
    completed = run_fetch(
        [
            "--destination", str(tmp_path / "work"),
            "--url-template", store_url,
            *file_arguments("package-a", unsafe_name, PACKAGE_BYTES),
        ]
    )
    assert completed.returncode == 6
    assert not (tmp_path / "work").exists()
    assert not (tmp_path / "a.zip").exists()
