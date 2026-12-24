"""Let a pull request open through without a review on its second try or with the bypass flag, and log it.

The first refusal leaves a marker file named for the repository, head branch, head commit and base,
so the same open made again is known, while a new commit, branch, base or repository starts over.
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from blocking.merge_review_gate_parts.open_request import (
    OpenRequest,
    WithheldCredit,
    merge_base_setting,
    resolves_to_another_remote,
)
from blocking.merge_review_gate_parts.receipts import receipt_directory
from hooks_constants import merge_review_gate_constants as constants


def _opened_base(request: OpenRequest) -> str | None:
    """Return the base gh opens into, empty for the default branch and None when it is unknown."""
    if request.base is None and request.base_setting_branch is not None:
        return merge_base_setting(request.base_setting_branch, request.folder)
    return request.base


def _marker_path(request: OpenRequest) -> Path:
    all_parts = [request.slug.casefold(), request.head_owner, request.branch, request.head, _opened_base(request)]
    marker_name = hashlib.sha256(json.dumps(all_parts).encode()).hexdigest()
    return receipt_directory() / constants.REFUSED_OPEN_DIRECTORY_NAME / marker_name


def _is_repeatable(request: OpenRequest) -> bool:
    return (
        request.is_head_settled
        and request.is_push_target_known
        and request.is_head_read_on_github
        and request.unknown_base_cause in (None, WithheldCredit.NOT_LONE)
        and _opened_base(request) is not None
        and (request.is_repository_named or not resolves_to_another_remote(request.folder))
    )


def unreviewed_route(request: OpenRequest, has_bypass_flag: bool) -> str | None:
    """Return how an unreviewed open may go through, or None after recording its refusal.

    An open whose head another step in its command may move, or whose head, push target, host,
    repository or base the gate could not read, has no second try, since that try may open
    another commit or open elsewhere. The flag's label says so for such an open.

    Args:
        request: The open the tool call asks for.
        has_bypass_flag: Whether the bypass flag stands in front of the create.
    """
    if has_bypass_flag:
        return constants.BYPASS_FLAG_LABEL if _is_repeatable(request) else constants.UNCONFIRMED_FLAG_LABEL
    if not _is_repeatable(request):
        return None
    marker_path = _marker_path(request)
    if marker_path.is_file():
        return constants.SECOND_TRY_LABEL
    marker_path.parent.mkdir(parents=True, exist_ok=True)
    marker_path.touch()
    return None


def unreviewed_ways_sentence(request: OpenRequest) -> str:
    """Return the sentence that names each way this open can go through without a review."""
    template = (
        constants.SECOND_TRY_SENTENCE if _is_repeatable(request) else constants.FLAG_ONLY_SENTENCE
    )
    return template.format(log_path=receipt_directory() / constants.UNREVIEWED_LOG_NAME)


def record_unreviewed_open(request: OpenRequest, route: str) -> None:
    """Log an open that goes through without a review, and say so on stderr."""
    log_path = receipt_directory() / constants.UNREVIEWED_LOG_NAME
    log_path.parent.mkdir(parents=True, exist_ok=True)
    moment = datetime.now(timezone.utc).isoformat(timespec="seconds")
    base = _opened_base(request) or constants.DEFAULT_BASE_LABEL
    with log_path.open("a", encoding="utf-8") as log_file:
        log_file.write(
            f"{moment} {route}: {request.slug} {request.head} from {request.branch} into {base}\n"
        )
    sys.stderr.write(
        constants.UNREVIEWED_OPEN_MESSAGE.format(
            slug=request.slug, head=request.head, route=route, log_path=log_path
        )
    )
