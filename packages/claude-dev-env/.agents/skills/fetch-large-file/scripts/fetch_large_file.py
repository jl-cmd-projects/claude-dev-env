#!/usr/bin/env python3
"""Fetch files too large for a connector's download tool over HTTPS, and check each against its metadata.

The agent reads each file's id, name, size, and md5 from the file connector's
metadata, shares the files by link on the user's yes, and runs::

    python fetch_large_file.py --destination work --file 1AbC theme.zip 61234567 9e107d9d372bb6826bd81d3542a419d6
    reachable: drive.google.com
    reachable: drive.usercontent.google.com
    fetched: work/theme.zip 61234567 bytes, md5 matches, sha256 3f79bb7b435b05321651daefd374cd21...
    revoke: turn link sharing off for 1AbC with the file connector's share tool.

Exit codes::

    0  every file fetched and matched its size and md5
    3  a host did not answer; the printed lines name each host to allow once in Network access
    4  a file answered with a web page or an HTTP error, so it is not shared by link yet
    5  a file's size or md5 differs from its metadata; the partial file is removed
    6  a name holds a path part

The revoke lines print for every file whenever any download ran, so the
sharing never outlives the run. ``--url-template`` points the command at
another store's direct download address; it must hold ``{file_id}``.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlsplit

from fetch_large_file_constants.config.constants import (
    ALL_DRIVE_HOSTS,
    ALL_FILE_FIELD_NAMES,
    ALL_UNSAFE_NAMES,
    BLOCKED_HOST_EXIT_CODE,
    BLOCKED_HOST_LINE_TEMPLATE,
    BLOCKED_LEAD_LINE,
    CHUNK_BYTES,
    CONTENT_TYPE_HEADER,
    DRIVE_URL_TEMPLATE,
    FETCHED_EXIT_CODE,
    FETCHED_LINE_TEMPLATE,
    MISMATCH_EXIT_CODE,
    MISMATCH_LINE_TEMPLATE,
    NOT_SHARED_EXIT_CODE,
    NOT_SHARED_LINE_TEMPLATE,
    PAGE_CONTENT_TYPE_PREFIX,
    PARTIAL_SUFFIX,
    PROBE_METHOD,
    PROBE_URL_TEMPLATE,
    REACHABLE_LINE_TEMPLATE,
    REVOKE_LINE_TEMPLATE,
    STATUS_ANSWER_TEMPLATE,
    TIMEOUT_SECONDS,
    UNSAFE_NAME_EXIT_CODE,
    UNSAFE_NAME_LINE_TEMPLATE,
    WEB_PAGE_ANSWER,
)


class FileSpec(NamedTuple):
    """One file to fetch, as the connector's metadata gives it."""

    file_id: str
    name: str
    size: int
    md5: str


def probe_hosts(url_template: str) -> tuple[str, ...]:
    """Return the hosts the download reaches: both Drive hosts for the Drive address, else the template's own host."""
    if url_template == DRIVE_URL_TEMPLATE:
        return ALL_DRIVE_HOSTS
    return (urlsplit(url_template).netloc,)


def _is_reachable(scheme: str, host: str) -> bool:
    probe_request = urllib.request.Request(PROBE_URL_TEMPLATE.format(scheme=scheme, host=host), method=PROBE_METHOD)
    try:
        with urllib.request.urlopen(probe_request, timeout=TIMEOUT_SECONDS):
            return True
    except urllib.error.HTTPError:
        return True
    except (urllib.error.URLError, OSError):
        return False


def _report_blocked(all_blocked_hosts: list[str]) -> int:
    print(BLOCKED_LEAD_LINE)
    for each_host in all_blocked_hosts:
        print(BLOCKED_HOST_LINE_TEMPLATE.format(host=each_host))
    return BLOCKED_HOST_EXIT_CODE


class Download(NamedTuple):
    """The byte count and digests of one downloaded file."""

    byte_count: int
    md5_hex: str
    sha256_hex: str


def _streamed(download_answer: http.client.HTTPResponse, partial_path: Path) -> Download | str:
    if download_answer.headers.get(CONTENT_TYPE_HEADER, "").startswith(PAGE_CONTENT_TYPE_PREFIX):
        return WEB_PAGE_ANSWER
    md5_digest = hashlib.md5(usedforsecurity=False)
    sha256_digest = hashlib.sha256()
    byte_count = 0
    with partial_path.open("wb") as partial_file:
        while chunk := download_answer.read(CHUNK_BYTES):
            partial_file.write(chunk)
            md5_digest.update(chunk)
            sha256_digest.update(chunk)
            byte_count += len(chunk)
    return Download(byte_count, md5_digest.hexdigest(), sha256_digest.hexdigest())


def _downloaded(download_url: str, partial_path: Path) -> Download | str:
    try:
        with urllib.request.urlopen(download_url, timeout=TIMEOUT_SECONDS) as download_answer:
            return _streamed(download_answer, partial_path)
    except urllib.error.HTTPError as http_error:
        return STATUS_ANSWER_TEMPLATE.format(status=http_error.code)


def _report_mismatch(file_spec: FileSpec, download: Download, partial_path: Path) -> int:
    partial_path.unlink()
    print(
        MISMATCH_LINE_TEMPLATE.format(
            file_id=file_spec.file_id,
            size=download.byte_count,
            md5=download.md5_hex,
            expected_size=file_spec.size,
            expected_md5=file_spec.md5,
        )
    )
    return MISMATCH_EXIT_CODE


def fetch_one(file_spec: FileSpec, url_template: str, destination_folder: Path) -> int:
    """Download one file beside a partial name, check its size and md5, and print the outcome line.

    ::

        sizes and md5 match           -> 0, and the file keeps its name
        a web page or an HTTP error    -> 4, and no file stays
        another size or md5            -> 5, and no file stays
        the connection fails           -> 3, and the host to allow prints

    Args:
        file_spec: The file's id, name, size, and md5 from the connector's metadata.
        url_template: The direct download address, with ``{file_id}`` where the id goes.
        destination_folder: The folder the file lands in.

    Returns:
        The exit code for this file.
    """
    download_url = url_template.format(file_id=file_spec.file_id)
    partial_path = destination_folder / (file_spec.name + PARTIAL_SUFFIX)
    try:
        download = _downloaded(download_url, partial_path)
    except (urllib.error.URLError, OSError):
        partial_path.unlink(missing_ok=True)
        return _report_blocked([urlsplit(download_url).netloc])
    if isinstance(download, str):
        print(NOT_SHARED_LINE_TEMPLATE.format(file_id=file_spec.file_id, answer=download))
        return NOT_SHARED_EXIT_CODE
    if download.byte_count != file_spec.size or download.md5_hex != file_spec.md5.lower():
        return _report_mismatch(file_spec, download, partial_path)
    final_path = partial_path.with_name(file_spec.name)
    partial_path.replace(final_path)
    print(FETCHED_LINE_TEMPLATE.format(path=final_path, size=download.byte_count, sha256=download.sha256_hex))
    return FETCHED_EXIT_CODE


def _parsed_arguments(all_arguments: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--destination", type=Path, required=True, dest="destination_folder")
    parser.add_argument("--url-template", default=DRIVE_URL_TEMPLATE)
    parser.add_argument(
        "--file", nargs=len(ALL_FILE_FIELD_NAMES), action="append", required=True, metavar=ALL_FILE_FIELD_NAMES, dest="all_files"
    )
    return parser.parse_args(all_arguments)


def main(all_arguments: list[str]) -> int:
    """Probe the hosts, fetch each file, and print the revoke step for each file once any download ran.

    Args:
        all_arguments: The command-line arguments after the script path.

    Returns:
        The highest exit code any file gave, or the blocked or unsafe-name exit code.
    """
    parsed_arguments = _parsed_arguments(all_arguments)
    all_specs = [
        FileSpec(each_id, each_name, int(each_size), each_md5)
        for each_id, each_name, each_size, each_md5 in parsed_arguments.all_files
    ]
    unsafe_names = [each_spec.name for each_spec in all_specs if Path(each_spec.name).name != each_spec.name]
    unsafe_names += [each_spec.name for each_spec in all_specs if each_spec.name in ALL_UNSAFE_NAMES]
    if unsafe_names:
        print(UNSAFE_NAME_LINE_TEMPLATE.format(name=unsafe_names[0]))
        return UNSAFE_NAME_EXIT_CODE
    scheme = urlsplit(parsed_arguments.url_template).scheme
    all_hosts = probe_hosts(parsed_arguments.url_template)
    all_blocked_hosts = [each_host for each_host in all_hosts if not _is_reachable(scheme, each_host)]
    if all_blocked_hosts:
        return _report_blocked(all_blocked_hosts)
    for each_host in all_hosts:
        print(REACHABLE_LINE_TEMPLATE.format(host=each_host))
    parsed_arguments.destination_folder.mkdir(parents=True, exist_ok=True)
    all_exit_codes = [
        fetch_one(each_spec, parsed_arguments.url_template, parsed_arguments.destination_folder)
        for each_spec in all_specs
    ]
    for each_spec in all_specs:
        print(REVOKE_LINE_TEMPLATE.format(file_id=each_spec.file_id))
    return max(all_exit_codes)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
