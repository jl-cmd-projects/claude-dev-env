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
from .model import Diagnostic, DocumentSet, Location, Severity
from .public_surface import Break, breaks_between


def _retired_by_path(document_set: DocumentSet) -> dict[PurePosixPath, list[str]]:
    list_path = PurePosixPath(constants.OUTSIDE_CALLERS_LIST_PATH)
    list_file = document_set.repository_root / list_path
    prior_by_path = {each.path: each.prior_text for each in document_set.documents}
    if list_path in prior_by_path:
        list_text = prior_by_path[list_path]
    else:
        list_text = list_file.read_text("utf-8") if list_file.is_file() else None
    if list_text is None:
        return {}
    retired_by_file = json.loads(list_text)[constants.OUTSIDE_CALLERS_FILES_KEY]
    return {
        PurePosixPath(constants.OUTSIDE_CALLERS_PACKAGE_PATH, each_file): each_names
        for each_file, each_names in retired_by_file.items()
    }


def _breaks(document_set: DocumentSet) -> Iterator[tuple[PurePosixPath, Break]]:
    retired_by_path = _retired_by_path(document_set)
    all_kept_paths = {
        PurePosixPath(constants.OUTSIDE_CALLERS_LIST_PATH),
        *retired_by_path,
    }
    all_gone_paths = {
        *document_set.deleted_paths,
        *(each_old_path for each_old_path, _ in document_set.renamed_paths),
    }
    for each_path in sorted(all_gone_paths & all_kept_paths):
        yield each_path, Break(1, each_path.name, "is deleted or moved")
    for each_document in document_set.documents:
        path, prior_text = each_document.path, each_document.prior_text
        if (
            path in retired_by_path
            and prior_text is not None
            and path.suffix == constants.PYTHON_SUFFIX
        ):
            yield from (
                (path, each_break)
                for each_break in breaks_between(prior_text, each_document.text)
                if each_break.name not in retired_by_path[path]
            )


def outside_caller_diagnostics(document_set: DocumentSet) -> Iterator[Diagnostic]:
    """Yield one error for each break in a file that outside code uses.

    Args:
        document_set: Staged or base change selection.

    Yields:
        An error for the list or a listed file that is deleted or moved, and
        for each public name or flag an old caller loses.
    """
    for each_path, each_break in _breaks(document_set):
        yield Diagnostic(
            constants.OUTSIDE_CALLERS_RULE_ID,
            Severity.ERROR,
            constants.OUTSIDE_CALLERS_MESSAGE.format(
                name=each_break.name, reason=each_break.reason
            ),
            Location(each_path, each_break.line, 1),
        )
