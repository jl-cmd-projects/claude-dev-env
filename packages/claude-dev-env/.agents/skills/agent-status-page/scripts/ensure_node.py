"""Print the path of Node.js, and install it from nodejs.org when it is missing.

::

    node on PATH, or in ~/.local/bin -> print its path; nothing is downloaded
    node missing -> download the newest long-term support build from nodejs.org,
        check it against the SHA-256 list published beside it, put the one node
        program in ~/.local/bin, run it once, and print its path
    any failure -> one line on standard error, exit 1, and no node left behind

It needs no administrator rights and does not change PATH.
"""

from __future__ import annotations

import hashlib
import http.client
import io
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import urllib.request
from collections.abc import Callable
from pathlib import Path

scripts_directory = str(Path(__file__).resolve().parent)
if scripts_directory not in sys.path:
    sys.path.insert(0, scripts_directory)

from ensure_node_constants.config.constants import (
    ALL_ARCHITECTURES,
    ALL_ARCHIVE_SYSTEMS,
    ALL_INSTALL_DIRECTORY_PARTS,
    ARCHIVE_MEMBER_TEMPLATE,
    ARCHIVE_TEMPLATE,
    CHECKSUM_FILE_NAME,
    DISTRIBUTION_ROOT,
    DOWNLOAD_TIMEOUT_SECONDS,
    EXECUTABLE_MODE,
    FAILURE_TEMPLATE,
    MISSING_CHECKSUM_TEMPLATE,
    MISSING_MEMBER_TEMPLATE,
    NODE_COMMAND,
    PARTIAL_FILE_SUFFIX,
    RELEASE_INDEX_URL,
    UNSUPPORTED_MACHINE_TEMPLATE,
    VERSION_TIMEOUT_SECONDS,
    WINDOWS_DOWNLOAD_TEMPLATE,
    WINDOWS_NODE_FILE_NAME,
    WINDOWS_SYSTEM,
    WRONG_CHECKSUM_TEMPLATE,
)


def _download(url: str) -> bytes:
    """Return the bytes at an https address on nodejs.org."""
    with urllib.request.urlopen(url, timeout=DOWNLOAD_TIMEOUT_SECONDS) as page:
        return page.read()


def _install_path(system: str) -> Path:
    """Return where this check puts node for the current user."""
    file_name = WINDOWS_NODE_FILE_NAME if system == WINDOWS_SYSTEM else NODE_COMMAND
    return Path.home().joinpath(*ALL_INSTALL_DIRECTORY_PARTS, file_name)


def find_node(system: str) -> Path | None:
    """Return node from PATH, or the copy an earlier check installed.

    Args:
        system: The operating system name `platform.system` gives.

    Returns:
        The path of node, or None when there is none.
    """
    on_path = shutil.which(NODE_COMMAND)
    if on_path is not None:
        return Path(on_path)
    installed = _install_path(system)
    return installed if installed.is_file() else None


def _checked_download(
    version: str, file_name: str, fetch: Callable[[str], bytes]
) -> bytes:
    release_root = f"{DISTRIBUTION_ROOT}/{version}"
    all_checksum_lines = fetch(f"{release_root}/{CHECKSUM_FILE_NAME}").decode("utf-8")
    all_checksums = {
        each_name: each_checksum
        for each_checksum, each_name in map(str.split, all_checksum_lines.splitlines())
    }
    if file_name not in all_checksums:
        raise ValueError(MISSING_CHECKSUM_TEMPLATE.format(file_name=file_name))
    content = fetch(f"{release_root}/{file_name}")
    if hashlib.sha256(content).hexdigest() != all_checksums[file_name]:
        raise ValueError(WRONG_CHECKSUM_TEMPLATE.format(file_name=file_name))
    return content


def _node_program(system: str, machine: str, fetch: Callable[[str], bytes]) -> bytes:
    """Return the checked node program of the newest long-term support release."""
    architecture = ALL_ARCHITECTURES.get(machine.lower())
    archive_system = ALL_ARCHIVE_SYSTEMS.get(system)
    if architecture is None or (archive_system is None and system != WINDOWS_SYSTEM):
        raise ValueError(
            UNSUPPORTED_MACHINE_TEMPLATE.format(system=system, machine=machine)
        )
    all_releases = json.loads(fetch(RELEASE_INDEX_URL))
    version = next(
        each_release["version"] for each_release in all_releases if each_release["lts"]
    )
    if archive_system is None:
        windows_name = WINDOWS_DOWNLOAD_TEMPLATE.format(architecture=architecture)
        return _checked_download(version, windows_name, fetch)
    all_parts = {
        "version": version,
        "system": archive_system,
        "architecture": architecture,
    }
    archive_name = ARCHIVE_TEMPLATE.format(**all_parts)
    archive_content = _checked_download(version, archive_name, fetch)
    with tarfile.open(fileobj=io.BytesIO(archive_content), mode="r:gz") as archive:
        member = archive.extractfile(ARCHIVE_MEMBER_TEMPLATE.format(**all_parts))
        if member is None:
            raise ValueError(MISSING_MEMBER_TEMPLATE.format(file_name=archive_name))
        return member.read()


def _run_once(program: Path) -> None:
    """Run the program's version command, and raise when it does not work."""
    subprocess.run(
        [str(program), "--version"],
        check=True,
        capture_output=True,
        timeout=VERSION_TIMEOUT_SECONDS,
    )


def install_node(
    system: str,
    machine: str,
    fetch: Callable[[str], bytes] = _download,
    prove: Callable[[Path], None] = _run_once,
) -> Path:
    """Install node for the current user.

    Args:
        system: The operating system name `platform.system` gives.
        machine: The processor name `platform.machine` gives.
        fetch: Reads the bytes at an address.
        prove: Runs the program, and raises when it does not work.

    Returns:
        The path of the installed program.
    """
    program = _node_program(system, machine, fetch)
    target = _install_path(system)
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(
        f"{target.stem}.{os.getpid()}{PARTIAL_FILE_SUFFIX}{target.suffix}"
    )
    try:
        partial.write_bytes(program)
        partial.chmod(EXECUTABLE_MODE)
        prove(partial)
        if not target.is_file():
            partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
    return target


def main(
    fetch: Callable[[str], bytes] = _download,
    prove: Callable[[Path], None] = _run_once,
) -> int:
    """Print where node is, installing it first when it is missing.

    Args:
        fetch: Reads the bytes at an address.
        prove: Runs the program, and raises when it does not work.

    Returns:
        0 when node is there, 1 when it could not be installed.
    """
    system = platform.system()
    try:
        node = find_node(system) or install_node(
            system, platform.machine(), fetch, prove
        )
    except (
        OSError,
        ValueError,
        KeyError,
        http.client.HTTPException,
        subprocess.SubprocessError,
    ) as error:
        sys.stderr.write(f"{FAILURE_TEMPLATE.format(reason=error)}\n")
        return 1
    sys.stdout.write(f"{node}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
