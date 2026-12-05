"""Check the symbolic link fixture every link test uses."""

from __future__ import annotations

import os
from pathlib import Path

import pytest


def test_make_symlink_skips_when_the_host_refuses_links(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, make_symlink
) -> None:
    def refuse_link(*all_arguments: object, **all_options: object) -> None:
        raise OSError(1314, "A required privilege is not held by the client")

    monkeypatch.setattr(os, "symlink", refuse_link)
    with pytest.raises(pytest.skip.Exception, match="cannot create a symbolic link"):
        make_symlink(tmp_path / "link", tmp_path / "target")


def test_make_symlink_links_a_file_and_a_directory(tmp_path: Path, make_symlink) -> None:
    (tmp_path / "target.txt").write_bytes(b"x")
    (tmp_path / "target-directory").mkdir()
    make_symlink(tmp_path / "file-link", tmp_path / "target.txt")
    make_symlink(tmp_path / "directory-link", tmp_path / "target-directory", True)
    assert (tmp_path / "file-link").is_symlink() and (tmp_path / "file-link").read_bytes() == b"x"
    assert (tmp_path / "directory-link").is_symlink() and (tmp_path / "directory-link").is_dir()
