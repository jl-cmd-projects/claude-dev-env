"""Report a change that breaks code outside this repository.

::

    outside-callers.json lists scripts/cde_lint.py
    the change drops its --base flag       ->  reported
    the list already retires "--base"      ->  passes

The list as it stood before the change decides, so one change cannot both
retire a name and remove it.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import PurePosixPath

from .config import constants
from .model import Diagnostic, Document, DocumentSet, Location, Severity
from .public_surface import breaks_between


def _list_text(document_set: DocumentSet, list_path: PurePosixPath) -> str | None:
    for each_document in document_set.documents:
        if each_document.path == list_path:
            return each_document.prior_text
    list_file = document_set.repository_root.joinpath(*list_path.parts)
    return list_file.read_text("utf-8") if list_file.is_file() else None


def _diagnostic(path: PurePosixPath, line: int, name: str, reason: str) -> Diagnostic:
    return Diagnostic(
        constants.OUTSIDE_CALLERS_RULE_ID,
        Severity.ERROR,
        constants.OUTSIDE_CALLERS_MESSAGE.format(name=name, reason=reason),
        Location(path, line, 1),
    )


def _gone_diagnostic(path: PurePosixPath) -> Diagnostic:
    return _diagnostic(path, 1, path.name, constants.OUTSIDE_CALLERS_FILE_GONE_REASON)


def _document_diagnostics(
    document: Document, all_retired_names: list[str]
) -> Iterator[Diagnostic]:
    if document.prior_text is None or document.path.suffix != constants.PYTHON_SUFFIX:
        return
    for each_break in breaks_between(document.prior_text, document.text):
        if each_break.name not in all_retired_names:
            yield _diagnostic(
                document.path, each_break.line, each_break.name, each_break.reason
            )


def outside_caller_diagnostics(document_set: DocumentSet) -> Iterator[Diagnostic]:
    """Yield one error for each break in a file that outside code uses.

    Args:
        document_set: Staged or base change selection.

    Yields:
        An error for the list or a listed file that is deleted or moved, and
        for each public name or flag an old caller loses.
    """
    all_gone_paths = {
        *document_set.deleted_paths,
        *(each_old_path for each_old_path, _ in document_set.renamed_paths),
    }
    list_path = PurePosixPath(constants.OUTSIDE_CALLERS_LIST_PATH)
    if list_path in all_gone_paths:
        yield _gone_diagnostic(list_path)
    list_text = _list_text(document_set, list_path)
    if list_text is None:
        return
    retired_by_path = {
        PurePosixPath(constants.OUTSIDE_CALLERS_PACKAGE_PATH, each_file): each_names
        for each_file, each_names in json.loads(list_text)[
            constants.OUTSIDE_CALLERS_FILES_KEY
        ].items()
    }
    for each_path in sorted(all_gone_paths & retired_by_path.keys()):
        yield _gone_diagnostic(each_path)
    for each_document in document_set.documents:
        if each_document.path in retired_by_path:
            yield from _document_diagnostics(
                each_document, retired_by_path[each_document.path]
            )
