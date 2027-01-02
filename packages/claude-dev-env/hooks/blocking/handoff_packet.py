#!/usr/bin/env python3
"""Build and check a self-contained handoff packet.

A handoff moves work to a session on another machine. Any file the handoff
names by a path on this machine, such as ``/mnt/project-files/ci-10x/plan.md``,
``/tmp/notes.md`` or ``.task-notes/<thread>/fixes/0001.patch`` under the
project files folder, is gone for the reader. The packet carries each such
file's full contents in a ``## Full contents of files referred to`` section
inside the ``Full detail`` fold, so the handoff is complete on its own.

``build`` writes that section from the files on disk; ``check`` lists each
file it lacks or carries stale. Checkout, binary, oversized and crowded files
are refused: those belong on a pushed branch, named by branch and path.

Usage::

    python3 handoff_packet.py build draft.md -o handoff.md
    python3 handoff_packet.py check handoff.md
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from itertools import islice
from pathlib import Path

hooks_root_directory = str(Path(__file__).resolve().parent.parent)
if hooks_root_directory not in sys.path:
    sys.path.insert(0, hooks_root_directory)
principles_directory = str(Path(__file__).resolve().parents[2] / "_shared" / "prompt-principles")
if principles_directory not in sys.path:
    sys.path.insert(0, principles_directory)

from handoff_packet_appendix import appendix_entry, insert_appendix, split_appendix
from prompt_principles import has_principles, load_principles, strip_principles
from hooks_constants.handoff_packet_constants import (
    ABSOLUTE_PATH_PATTERN,
    ALL_HOME_PREFIXES,
    ALL_INSTALLED_TOOL_RELATIVE_ROOTS,
    ALL_LOCAL_ROOT_TEXTS,
    APPENDIX_HEADING,
    BINARY_KIND,
    BUILD_ACTION,
    BUILD_REFUSAL_TEMPLATE,
    CHECK_ACTION,
    CHECK_FAILURE_TEMPLATE,
    EXPLANATION_BY_KIND,
    FAILURE_EXIT_CODE,
    FINDING_LINE_TEMPLATE,
    GIT_DIRECTORY_NAME,
    IN_CHECKOUT_KIND,
    MAXIMUM_DIRECTORY_FILES,
    MAXIMUM_FILE_BYTES,
    MAXIMUM_PACKET_BYTES,
    MISSING_PRINCIPLES_KIND,
    NEWLINE,
    NOT_INLINED_KIND,
    NUL_CHARACTER,
    OUTPUT_LONG_OPTION,
    OUTPUT_OPTION,
    PACKET_TOO_LARGE_MESSAGE,
    PACKET_TOO_LARGE_PATH,
    PARAGRAPH_BREAK,
    PRINCIPLES_PATH_LABEL,
    RELATIVE_PATH_PATTERN,
    STALE_KIND,
    SUCCESS_EXIT_CODE,
    TOO_LARGE_KIND,
    TOO_MANY_FILES_KIND,
    TRAILING_PATH_PUNCTUATION,
    UTF8_ENCODING,
)


@dataclass(frozen=True)
class Finding:
    """One local file the handoff names and does not carry.

    Attributes:
        reference: The entry name: the path as the handoff wrote it, plus the
            file's path inside a named folder.
        kind: Why the file is a finding, one of the ``*_KIND`` constants.
    """

    reference: str
    kind: str


@dataclass(frozen=True)
class LocalFile:
    """A file on this machine that the handoff must carry.

    Attributes:
        reference: The entry name the packet uses for the file.
        location: Where the file sits on this machine.
    """

    reference: str
    location: Path


class PacketRefusal(Exception):
    """Raised when the handoff names a file that cannot be inlined."""

    def __init__(self, all_findings: list[Finding]) -> None:
        super().__init__(format_findings(all_findings))
        self.all_findings = all_findings


def format_findings(all_findings: Sequence[Finding]) -> str:
    """Render one line per finding, naming the file and what to do."""
    return NEWLINE.join(
        FINDING_LINE_TEMPLATE.format(
            path=each_finding.reference,
            explanation=EXPLANATION_BY_KIND.get(each_finding.kind, each_finding.kind),
        )
        for each_finding in all_findings
    )


def _is_inside_checkout(location: Path) -> bool:
    return any(
        (each_directory / GIT_DIRECTORY_NAME).exists()
        for each_directory in (location, *location.parents)
    )


def default_local_roots() -> tuple[Path, ...]:
    """Return the folders a relative path in a handoff may point into.

    The project files folder is always one. The working folder is one too
    when it sits outside a git checkout, since a checkout's files reach the
    next session through a pushed branch.
    """
    all_roots = [Path(each_root_text) for each_root_text in ALL_LOCAL_ROOT_TEXTS]
    working_folder = Path.cwd()
    if not _is_inside_checkout(working_folder):
        all_roots.append(working_folder)
    return tuple(all_roots)


def _references(body_text: str) -> list[str]:
    all_found = (
        each_match.group("path").rstrip(TRAILING_PATH_PUNCTUATION)
        for each_pattern in (ABSOLUTE_PATH_PATTERN, RELATIVE_PATH_PATTERN)
        for each_match in each_pattern.finditer(body_text)
    )
    return list(dict.fromkeys(each_reference for each_reference in all_found if each_reference))


def _expanded(reference: str, home: Path) -> Path:
    for each_prefix in ALL_HOME_PREFIXES:
        if reference.startswith(each_prefix):
            return home / reference[len(each_prefix) :]
    return Path(reference)


def _resolve(reference: str, all_local_roots: Sequence[Path], home: Path) -> Path | None:
    """Return where a reference sits on this machine, or None when it names no local file.

    A relative path that lands in a git checkout is a repository name and path,
    so it names no local file.
    """
    candidate = _expanded(reference, home)
    if candidate.is_absolute():
        return candidate if candidate.exists() else None
    for each_root in all_local_roots:
        rooted = each_root / candidate
        if rooted.exists() and not _is_inside_checkout(rooted):
            return rooted
    return None


def _is_installed_tool(location: Path, home: Path) -> bool:
    return any(
        location.is_relative_to(home / each_root) for each_root in ALL_INSTALLED_TOOL_RELATIVE_ROOTS
    )


def _file_text(location: Path) -> tuple[str | None, str | None]:
    try:
        raw_bytes = location.read_bytes()
    except OSError:
        return None, NOT_INLINED_KIND
    if len(raw_bytes) > MAXIMUM_FILE_BYTES:
        return None, TOO_LARGE_KIND
    try:
        decoded_text = raw_bytes.decode(UTF8_ENCODING)
    except UnicodeDecodeError:
        return None, BINARY_KIND
    if NUL_CHARACTER in decoded_text:
        return None, BINARY_KIND
    return decoded_text, None


def _files_in_directory(directory: str, all_file_names: list[str]) -> Iterator[Path]:
    for each_name in all_file_names:
        each_path = Path(directory, each_name)
        if each_name != GIT_DIRECTORY_NAME and each_path.is_file():
            yield each_path


def _files_under(folder: Path) -> Iterator[Path]:
    for each_directory, each_folder_names, each_file_names in os.walk(folder):
        each_folder_names[:] = [
            each_name for each_name in each_folder_names if each_name != GIT_DIRECTORY_NAME
        ]
        yield from _files_in_directory(each_directory, each_file_names)


def _named_files(reference: str, location: Path) -> tuple[list[LocalFile], Finding | None]:
    if location.is_file():
        return [LocalFile(reference, location)], None
    all_files = sorted(islice(_files_under(location), MAXIMUM_DIRECTORY_FILES + 1))
    if len(all_files) > MAXIMUM_DIRECTORY_FILES:
        return [], Finding(reference, TOO_MANY_FILES_KIND)
    folder_reference = reference.rstrip("/")
    return [
        LocalFile(f"{folder_reference}/{each_file.relative_to(location).as_posix()}", each_file)
        for each_file in all_files
    ], None


def _files_for_reference(
    reference: str, all_local_roots: Sequence[Path], home: Path
) -> tuple[list[LocalFile], Finding | None]:
    location = _resolve(reference, all_local_roots, home)
    if location is None or _is_installed_tool(location, home):
        return [], None
    if _is_inside_checkout(location):
        return [], Finding(reference, IN_CHECKOUT_KIND)
    return _named_files(reference, location)


def _local_files(
    body_text: str, all_local_roots: Sequence[Path], home: Path
) -> tuple[list[LocalFile], list[Finding]]:
    local_file_by_reference: dict[str, LocalFile] = {}
    all_refusals: list[Finding] = []
    for each_reference in _references(body_text):
        all_named, maybe_refusal = _files_for_reference(each_reference, all_local_roots, home)
        all_refusals.extend([maybe_refusal] if maybe_refusal else [])
        local_file_by_reference.update((each_file.reference, each_file) for each_file in all_named)
    return list(local_file_by_reference.values()), all_refusals


def _same_contents(carried_text: str, file_text: str) -> bool:
    return (
        carried_text.replace("\r\n", NEWLINE).rstrip("\r\n")
        == file_text.replace("\r\n", NEWLINE).rstrip("\r\n")
    )


def _file_finding(local_file: LocalFile, carried_text: str | None) -> Finding | None:
    file_text, maybe_refusal_kind = _file_text(local_file.location)
    if file_text is None:
        return Finding(local_file.reference, maybe_refusal_kind or NOT_INLINED_KIND)
    if carried_text is None:
        return Finding(local_file.reference, NOT_INLINED_KIND)
    if not _same_contents(carried_text, file_text):
        return Finding(local_file.reference, STALE_KIND)
    return None


def findings(
    handoff_text: str,
    all_local_roots: Sequence[Path],
    home: Path,
) -> list[Finding]:
    """List each local file the handoff names and does not carry whole.

    ::

        "Plan is in /mnt/project-files/ci-10x/plan.md" (file exists here)
            -> [Finding("/mnt/project-files/ci-10x/plan.md", "not_inlined")]
        the same text after ``build``                     -> []

    A path that does not exist on this machine is skipped, since there is
    nothing to carry. Installed claude-dev-env tools under the home folder are
    skipped, since every session installs them.

    Args:
        handoff_text: The handoff as it would be sent.
        all_local_roots: Folders a relative path may point into.
        home: The home folder that ``~/`` names.

    Returns:
        One finding per file, in the order the handoff names them.
    """
    body_text, body_by_reference = split_appendix(handoff_text)
    all_local_files, all_findings = _local_files(body_text, all_local_roots, home)
    all_file_findings = (
        _file_finding(each_file, body_by_reference.get(each_file.reference))
        for each_file in all_local_files
    )
    all_reported = all_findings + [each for each in all_file_findings if each is not None]
    if not has_principles(body_text):
        all_reported.append(Finding(PRINCIPLES_PATH_LABEL, MISSING_PRINCIPLES_KIND))
    return all_reported


def _with_principles(body_text: str) -> str:
    if has_principles(body_text):
        return body_text
    cleaned_body = strip_principles(body_text)
    return insert_appendix(cleaned_body, load_principles())


def build_packet(
    handoff_text: str,
    all_local_roots: Sequence[Path],
    home: Path,
) -> str:
    """Return the handoff carrying current working principles and every named local file.

    Any earlier ``Full contents of files referred to`` section is dropped and
    written again from the files as they are now. The working principles block
    and any carried-file section go just before the ``Full detail`` fold closes,
    or at the end when the text has no fold.

    Args:
        handoff_text: The drafted handoff.
        all_local_roots: Folders a relative path may point into.
        home: The home folder that ``~/`` names.

    Returns:
        The packet text, which ``findings`` reports clean.

    Raises:
        PacketRefusal: A named file sits in a git checkout, is not text, is
            too large, or sits in a folder with too many files, or the files
            together pass the packet limit.
    """
    body_text, _ = split_appendix(handoff_text)
    all_local_files, all_refusals = _local_files(body_text, all_local_roots, home)
    all_entries = _entries(all_local_files, all_refusals)
    if all_refusals:
        raise PacketRefusal(all_refusals)
    body_with_principles = _with_principles(body_text)
    if not all_entries:
        return body_with_principles
    appendix_text = NEWLINE.join((APPENDIX_HEADING, "", PARAGRAPH_BREAK.join(all_entries)))
    _require_packet_size(appendix_text)
    return insert_appendix(body_with_principles, appendix_text)


def _entries(all_local_files: Sequence[LocalFile], all_refusals: list[Finding]) -> list[str]:
    all_entries: list[str] = []
    for each_file in all_local_files:
        file_text, maybe_refusal_kind = _file_text(each_file.location)
        if file_text is None:
            all_refusals.append(
                Finding(each_file.reference, maybe_refusal_kind or NOT_INLINED_KIND)
            )
        else:
            all_entries.append(appendix_entry(each_file.reference, file_text))
    return all_entries


def _require_packet_size(appendix_text: str) -> None:
    packet_size = len(appendix_text.encode(UTF8_ENCODING))
    if packet_size > MAXIMUM_PACKET_BYTES:
        raise PacketRefusal(
            [
                Finding(
                    PACKET_TOO_LARGE_PATH,
                    PACKET_TOO_LARGE_MESSAGE.format(size=packet_size, limit=MAXIMUM_PACKET_BYTES),
                )
            ]
        )


def findings_on_this_machine(handoff_text: str) -> list[Finding]:
    """Run ``findings`` with this machine's local folders and home folder."""
    return findings(handoff_text, default_local_roots(), Path.home())


def packet_on_this_machine(handoff_text: str) -> str:
    """Run ``build_packet`` with this machine's local folders and home folder."""
    return build_packet(handoff_text, default_local_roots(), Path.home())


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    all_actions = parser.add_subparsers(dest="action", required=True)
    build_parser = all_actions.add_parser(BUILD_ACTION, help="write the self-contained packet")
    build_parser.add_argument("draft", type=Path)
    build_parser.add_argument(OUTPUT_OPTION, OUTPUT_LONG_OPTION, type=Path, default=None)
    check_parser = all_actions.add_parser(
        CHECK_ACTION, help="list files the handoff does not carry"
    )
    check_parser.add_argument("handoff", type=Path)
    return parser


def main(all_arguments: Sequence[str] | None = None) -> int:
    """Run ``build`` or ``check`` and return the exit code."""
    arguments = _parser().parse_args(all_arguments)
    if arguments.action == CHECK_ACTION:
        all_findings = findings_on_this_machine(arguments.handoff.read_text(encoding=UTF8_ENCODING))
        if all_findings:
            sys.stderr.write(CHECK_FAILURE_TEMPLATE.format(findings=format_findings(all_findings)))
            return FAILURE_EXIT_CODE
        return SUCCESS_EXIT_CODE
    try:
        packet_text = packet_on_this_machine(arguments.draft.read_text(encoding=UTF8_ENCODING))
    except PacketRefusal as refusal:
        sys.stderr.write(
            BUILD_REFUSAL_TEMPLATE.format(findings=format_findings(refusal.all_findings))
        )
        return FAILURE_EXIT_CODE
    if arguments.output is None:
        sys.stdout.write(packet_text)
    else:
        arguments.output.write_text(packet_text, encoding=UTF8_ENCODING, newline=NEWLINE)
    return SUCCESS_EXIT_CODE


if __name__ == "__main__":
    sys.exit(main())
