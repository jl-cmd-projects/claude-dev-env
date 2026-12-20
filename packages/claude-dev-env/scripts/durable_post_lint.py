"""Validate durable GitHub post inputs before publication."""

from __future__ import annotations

import argparse
import hashlib
import html
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from contrast_framing import describe_contrast_framing, find_contrast_framing
from dev_env_scripts_constants.contrast_framing_constants import (
    CONTRAST_FRAMING_FINDING_CODE,
)
from dev_env_scripts_constants.private_term_constants import (
    ALL_PRIVATE_TERM_DIGESTS,
    PRIVATE_TERM_FINDING_CODE,
    PRIVATE_TERM_MESSAGE_TEMPLATE,
    PRIVATE_TERM_TEXT_ENCODING,
    THEME_REPOSITORY_DIGEST,
)
from durable_post_lint_config.config.constants import (
    ACTION_PR_CREATE,
    ACTION_PR_EDIT,
    ALL_BARE_VOLATILE_PATH_MARKERS,
    ALL_BODY_REQUIRED_ACTIONS,
    ALL_DRAWING_CHECK_ACTIONS,
    ALL_FINDINGS_CHECKER_PARTS,
    ALL_FINDINGS_CODE,
    ALL_FINDINGS_FLAG,
    ALL_FINDINGS_HOOK_PARTS,
    ALL_FINDINGS_MODULE,
    ALL_FINDINGS_STANDARD_INPUT,
    ALL_FINDINGS_TIMEOUT_SECONDS,
    ALL_FINDINGS_UNAVAILABLE_CODE,
    ALL_FINDINGS_UNAVAILABLE_MESSAGE_TEMPLATE,
    ALL_PATH_ANCHORED_VOLATILE_PATH_MARKERS,
    ALL_POST_ACTIONS,
    ALL_RELEASE_BODY_MARKERS,
    ALL_REQUIRED_PR_DESCRIPTION_HEADINGS,
    ALL_THEME_LINE_STAGE_PATTERNS,
    ALL_TITLE_ACTIONS,
    BODY_FILE_ENCODING,
    BODY_FILE_UNREADABLE_MESSAGE,
    BODY_MUST_NOT_BE_EMPTY_MESSAGE,
    BODY_REQUIRED_MESSAGE,
    CLEAN_EXIT_CODE,
    CONTENT_FINDING_EXIT_CODE,
    CONVENTIONAL_TITLE_PATTERN,
    DRAWING_TEXT_SEPARATOR,
    EDIT_INPUT_REQUIRED_MESSAGE,
    EMPTY_BODY_CODE,
    FOREIGN_PRODUCTION_LINE_CODE,
    FOREIGN_PRODUCTION_LINE_MESSAGE,
    GIT_FOLDER_NAME,
    GIT_SUFFIX,
    HTML_TAG_PATTERN,
    INPUT_ERROR_EXIT_CODE,
    INVALID_ACTION_MESSAGE,
    INVALID_TITLE_CODE,
    INVALID_TITLE_MESSAGE,
    MERMAID_BLOCK_PATTERN,
    MERMAID_DRAWING_GROUP,
    MINIMUM_THEME_LINE_STAGE_COUNT,
    MISSING_HEADING_CODE,
    MISSING_HEADING_MESSAGE_TEMPLATE,
    PATH_ANCHOR_CHARACTER,
    PATH_SEGMENT_START_CHARACTERS,
    PR_DESCRIPTION_CHECK_RUNNER,
    ALL_PR_DESCRIPTION_CHECKER_PARTS,
    RELEASE_BRANCH_PREFIX,
    REPOSITORY_PATH_SEPARATOR,
    REPOSITORY_PREFIX_PATTERN,
    REPOSITORY_SEGMENT_COUNT,
    ALL_REQUEST_GATE_BODY_PARTS,
    REWRITTEN_RELEASE_BODY_CODE,
    REWRITTEN_RELEASE_BODY_MESSAGE,
    TITLE_NOT_ALLOWED_MESSAGE,
    TITLE_REQUIRED_MESSAGE,
    TOP_SECTION_GROUP,
    TOP_SECTION_PATTERN,
    VOLATILE_PATH_CODE,
    VOLATILE_PATH_MESSAGE,
)
from private_terms import private_term_line_numbers


class DurablePostUsageError(ValueError):
    """Report an invalid GitHub post request shape."""


class DurablePostInputError(OSError):
    """Report an unreadable GitHub post input file."""


@dataclass(frozen=True)
class DurablePostFinding:
    """One GitHub post content finding."""

    code: str
    message: str


def _character_starts_path_segment(character: str) -> bool:
    return bool(character) and (
        character.isalnum() or character in PATH_SEGMENT_START_CHARACTERS
    )


def _text_has_anchored_marker(normalized_text: str, marker: str) -> bool:
    search_start = 0
    while True:
        found_index = normalized_text.find(marker, search_start)
        if found_index < 0:
            return False
        preceding_character = normalized_text[found_index - 1 : found_index]
        following_index = found_index + len(marker)
        following_character = normalized_text[following_index : following_index + 1]
        if (
            preceding_character == PATH_ANCHOR_CHARACTER
            or _character_starts_path_segment(following_character)
        ):
            return True
        search_start = found_index + 1


def find_volatile_path_marker(body_text: str) -> str | None:
    """Return the first volatile path marker in a GitHub post body.

    Args:
        body_text: Markdown body text to scan for volatile local paths.

    Returns:
        The first matching marker string, or None when clean.
    """
    normalized_text = body_text.replace("\\", PATH_ANCHOR_CHARACTER).lower()
    for each_marker in ALL_PATH_ANCHORED_VOLATILE_PATH_MARKERS:
        if _text_has_anchored_marker(normalized_text, each_marker):
            return each_marker
    for each_marker in ALL_BARE_VOLATILE_PATH_MARKERS:
        if each_marker in normalized_text:
            return each_marker
    return None


def read_body_file(body_file: Path) -> str:
    """Read one UTF-8 body file without exposing its contents on failure.

    Args:
        body_file: Path to the UTF-8 text file to read.

    Returns:
        Decoded text contents of the file.

    Raises:
        DurablePostInputError: When the file cannot be read or decoded as UTF-8.
    """
    try:
        return body_file.read_text(encoding=BODY_FILE_ENCODING)
    except (OSError, UnicodeError) as error:
        raise DurablePostInputError(BODY_FILE_UNREADABLE_MESSAGE) from error


def _validate_request_shape(
    action: str,
    title: str | None,
    body_text: str | None,
) -> None:
    if action not in ALL_POST_ACTIONS:
        raise DurablePostUsageError(INVALID_ACTION_MESSAGE)
    if action in ALL_BODY_REQUIRED_ACTIONS and body_text is None:
        raise DurablePostUsageError(BODY_REQUIRED_MESSAGE)
    if action == ACTION_PR_CREATE and not title:
        raise DurablePostUsageError(TITLE_REQUIRED_MESSAGE)
    if action == ACTION_PR_EDIT and title is None and body_text is None:
        raise DurablePostUsageError(EDIT_INPUT_REQUIRED_MESSAGE)
    if title is not None and action not in ALL_TITLE_ACTIONS:
        raise DurablePostUsageError(TITLE_NOT_ALLOWED_MESSAGE)


def _description_heading_findings(body_text: str) -> list[DurablePostFinding]:
    all_body_lines = {each_line.strip() for each_line in body_text.splitlines()}
    return [
        DurablePostFinding(
            code=MISSING_HEADING_CODE,
            message=MISSING_HEADING_MESSAGE_TEMPLATE.format(heading=each_heading),
        )
        for each_heading in ALL_REQUIRED_PR_DESCRIPTION_HEADINGS
        if f"## {each_heading}" not in all_body_lines
    ]


def _contrast_framing_findings(text: str) -> list[DurablePostFinding]:
    all_lines = text.splitlines()
    return [
        DurablePostFinding(
            code=CONTRAST_FRAMING_FINDING_CODE,
            message=describe_contrast_framing(
                all_lines[each_line_number - 1], each_form_name
            ),
        )
        for each_line_number, _each_column, each_form_name in find_contrast_framing(
            text
        )
    ]


def _private_term_findings(
    text: str | None, repository: str | None
) -> list[DurablePostFinding]:
    if text is None:
        return []
    if repository is not None and private_term_line_numbers(
        _owner_and_name(repository)[0], ALL_PRIVATE_TERM_DIGESTS
    ):
        return []
    return [
        DurablePostFinding(
            code=PRIVATE_TERM_FINDING_CODE,
            message=PRIVATE_TERM_MESSAGE_TEMPLATE.format(line_number=each_line_number),
        )
        for each_line_number in private_term_line_numbers(
            text, ALL_PRIVATE_TERM_DIGESTS
        )
    ]


def _owner_and_name(repository: str) -> list[str]:
    repository_path = REPOSITORY_PREFIX_PATTERN.sub("", repository.strip(), count=1)
    owner_and_name = repository_path.split(REPOSITORY_PATH_SEPARATOR)[
        :REPOSITORY_SEGMENT_COUNT
    ]
    return [each_part.removesuffix(GIT_SUFFIX) for each_part in owner_and_name]


def _is_theme_repository(repository: str) -> bool:
    owner_and_name = "".join(_owner_and_name(repository))
    normalized_repository = "".join(
        each_character
        for each_character in owner_and_name.lower()
        if each_character.isascii() and each_character.isalnum()
    )
    return (
        len(normalized_repository) == THEME_REPOSITORY_DIGEST.length
        and hashlib.sha256(
            normalized_repository.encode(PRIVATE_TERM_TEXT_ENCODING)
        ).hexdigest()
        == THEME_REPOSITORY_DIGEST.sha256
    )


def _draws_theme_line(body_text: str) -> bool:
    """Say whether the drawing under What this does shows the theme production line.

    The drawings under What this does, and under a Why now section right after it,
    are read together. They show the line when they hold four of the five stage
    labels 1 Plan, 2 Draw, 3 Preview, 5 Convert and 6 Store, in any case, with
    tags, entities or up to eight other characters between number and name. A
    body with no What this does heading has each of its drawings read.

    ::

        '"<b>1 Plan</b>" "<b>2 Draw</b>" "<b>5 Convert</b>" "<b>6 Store</b>"'  -> True
        '"<b>1</b> <b>plan</b>" "2. draw" "3&nbsp;preview" "5 &lt;b&gt;convert"'   -> True
        'A("1 Plan") --> B("2 Draw") --> C("3 Preview")'                      -> False
        'S1("<b>1 Install</b>") --> S2("<b>2 Start</b>")'                       -> False
    """
    top_section = TOP_SECTION_PATTERN.search(body_text)
    searched_text = (
        body_text if top_section is None else top_section.group(TOP_SECTION_GROUP)
    )
    drawing_text = DRAWING_TEXT_SEPARATOR.join(
        HTML_TAG_PATTERN.sub(
            DRAWING_TEXT_SEPARATOR,
            html.unescape(each_block.group(MERMAID_DRAWING_GROUP)),
        )
        for each_block in MERMAID_BLOCK_PATTERN.finditer(searched_text)
    )
    stage_count = sum(
        1
        for each_pattern in ALL_THEME_LINE_STAGE_PATTERNS
        if each_pattern.search(drawing_text) is not None
    )
    return stage_count >= MINIMUM_THEME_LINE_STAGE_COUNT


def _foreign_production_line_findings(
    action: str, body_text: str | None, repository: str | None
) -> list[DurablePostFinding]:
    if (
        body_text is None
        or repository is None
        or action not in ALL_DRAWING_CHECK_ACTIONS
        or _is_theme_repository(repository)
        or not _draws_theme_line(body_text)
    ):
        return []
    return [
        DurablePostFinding(
            code=FOREIGN_PRODUCTION_LINE_CODE,
            message=FOREIGN_PRODUCTION_LINE_MESSAGE,
        )
    ]


def _find_repo_checker_root(start: Path) -> tuple[Path, str] | None:
    """Return ``(root, kind)`` for the checkout's PR description checker.

    Checks ``tools/pr_body_preview/all_findings.py`` with
    ``.claude/hooks/request_section_gate.py`` first, then falls back to
    ``.github/ci/pr_description_check.py`` with
    ``.claude/hooks/request_section_gate_body.py``. Stops at the first folder
    that holds ``.git``.
    """
    for each_folder in (start, *start.parents):
        if not each_folder.joinpath(GIT_FOLDER_NAME).exists():
            continue
        has_all_findings = all(
            each_folder.joinpath(*each_parts).is_file()
            for each_parts in (ALL_FINDINGS_CHECKER_PARTS, ALL_FINDINGS_HOOK_PARTS)
        )
        if has_all_findings:
            return each_folder, "all-findings"
        has_pr_description_check = all(
            each_folder.joinpath(*each_parts).is_file()
            for each_parts in (ALL_PR_DESCRIPTION_CHECKER_PARTS, ALL_REQUEST_GATE_BODY_PARTS)
        )
        if has_pr_description_check:
            return each_folder, "pr-description-check"
        return None
    return None


def _checker_command(
    root: Path, title: str | None, kind: str = "all-findings"
) -> list[str]:
    if kind == "pr-description-check":
        return [
            sys.executable,
            "-c",
            PR_DESCRIPTION_CHECK_RUNNER,
            title or "",
        ]
    all_command = [
        sys.executable,
        "-m",
        ALL_FINDINGS_MODULE,
        ALL_FINDINGS_FLAG,
        "--body-file",
        ALL_FINDINGS_STANDARD_INPUT,
    ]
    if title is not None:
        all_command.extend(["--title", title])
    return all_command


def _unavailable_finding(root: Path, detail: str) -> list[DurablePostFinding]:
    return [
        DurablePostFinding(
            code=ALL_FINDINGS_UNAVAILABLE_CODE,
            message=ALL_FINDINGS_UNAVAILABLE_MESSAGE_TEMPLATE.format(
                root=root, detail=detail
            ),
        )
    ]


def _delegated_text_findings(
    root: Path, title: str | None, body_text: str, kind: str = "all-findings"
) -> list[DurablePostFinding]:
    """Grade the title and body with the repository's PR description checker.

    Args:
        root: The checkout that holds the checker.
        title: The pull request title, when the action carries one.
        body_text: The pull request body.
        kind: Which checker contract exists at ``root``.

    Returns:
        No findings when the checker passes the text, one finding that holds
        every hook finding when it refuses, or one finding naming why the
        checker could not run.
    """
    try:
        completed = subprocess.run(
            _checker_command(root, title, kind),
            cwd=root,
            input=body_text,
            capture_output=True,
            encoding=BODY_FILE_ENCODING,
            errors="replace",
            timeout=ALL_FINDINGS_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return _unavailable_finding(root, str(error))
    if completed.returncode == CLEAN_EXIT_CODE:
        return []
    if completed.returncode == CONTENT_FINDING_EXIT_CODE:
        return [
            DurablePostFinding(code=ALL_FINDINGS_CODE, message=completed.stdout.strip())
        ]
    return _unavailable_finding(
        root, completed.stderr.strip() or f"exit {completed.returncode}"
    )


def _title_findings(
    title: str | None, *, is_delegated: bool = False
) -> list[DurablePostFinding]:
    if title is None:
        return []
    all_findings = _contrast_framing_findings(title)
    if is_delegated:
        return all_findings
    if CONVENTIONAL_TITLE_PATTERN.fullmatch(title) is None:
        all_findings.append(
            DurablePostFinding(code=INVALID_TITLE_CODE, message=INVALID_TITLE_MESSAGE)
        )
    return all_findings


def _is_release_automation_branch(head_branch: str | None) -> bool:
    return head_branch is not None and head_branch.startswith(RELEASE_BRANCH_PREFIX)


def _release_body_findings(body_text: str) -> list[DurablePostFinding]:
    if all(each_marker in body_text for each_marker in ALL_RELEASE_BODY_MARKERS):
        return []
    return [
        DurablePostFinding(
            code=REWRITTEN_RELEASE_BODY_CODE,
            message=REWRITTEN_RELEASE_BODY_MESSAGE,
        )
    ]


def _body_findings(
    action: str,
    body_text: str | None,
    head_branch: str | None = None,
    *,
    is_delegated: bool = False,
) -> list[DurablePostFinding]:
    if body_text is None:
        return []
    all_findings: list[DurablePostFinding] = []
    if not body_text.strip():
        all_findings.append(
            DurablePostFinding(
                code=EMPTY_BODY_CODE,
                message=BODY_MUST_NOT_BE_EMPTY_MESSAGE,
            )
        )
    if _is_release_automation_branch(head_branch):
        all_findings.extend(_release_body_findings(body_text))
    else:
        if action == ACTION_PR_CREATE and not is_delegated:
            all_findings.extend(_description_heading_findings(body_text))
        all_findings.extend(_contrast_framing_findings(body_text))
    if find_volatile_path_marker(body_text) is not None:
        all_findings.append(
            DurablePostFinding(
                code=VOLATILE_PATH_CODE,
                message=VOLATILE_PATH_MESSAGE,
            )
        )
    return all_findings


def lint_durable_post(
    action: str,
    title: str | None,
    body_text: str | None,
    head_branch: str | None = None,
    repository: str | None = None,
    repo_root: Path | None = None,
) -> tuple[DurablePostFinding, ...]:
    """Return content findings for one locally valid GitHub post request.

    A post to a repository whose owner is a private organization may name that
    organization. Every other post, and a post with no repository given, may not.
    A pull request or issue body for a known repository other than the theme
    repository may not draw the theme production line.

    Args:
        action: The post action, such as ``pr-create`` or ``issue-comment``.
        title: The post title, when the action carries one.
        body_text: The post body, when the action carries one.
        head_branch: The pull request head branch, when known.
        repository: The ``owner/name`` the post targets, when known.
        repo_root: Optional target checkout root holding the PR checker.

    A pull request title and body checked from inside a checkout that holds
    the PR-open hook's checker (or passed via ``repo_root``) are graded by that
    checker in place of the local title and heading rules, so both name the
    same findings.

    Returns:
        Every finding, title findings first.
    """
    _validate_request_shape(action, title, body_text)
    checker_match = (
        _find_repo_checker_root(repo_root if repo_root is not None else Path.cwd())
        if action in ALL_TITLE_ACTIONS
        and body_text is not None
        and not _is_release_automation_branch(head_branch)
        else None
    )
    all_delegated_findings = (
        _delegated_text_findings(checker_match[0], title, body_text, checker_match[1])
        if checker_match is not None and body_text is not None
        else []
    )
    is_delegated = checker_match is not None
    return (
        *_title_findings(title, is_delegated=is_delegated),
        *_private_term_findings(title, repository),
        *all_delegated_findings,
        *_body_findings(action, body_text, head_branch, is_delegated=is_delegated),
        *_foreign_production_line_findings(action, body_text, repository),
        *_private_term_findings(body_text, repository),
    )


def _parse_arguments(all_arguments: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--action", required=True)
    parser.add_argument("--title")
    parser.add_argument("--body-file", type=Path)
    parser.add_argument("--head-branch")
    parser.add_argument("--repository")
    parser.add_argument("--repo-root", type=Path)
    return parser.parse_args(list(all_arguments))


def main(all_arguments: Sequence[str]) -> int:
    """Validate one GitHub post and return its result status.

    Args:
        all_arguments: Command-line arguments excluding the program name.

    Returns:
        Exit code zero when clean, one on content findings, or two on input errors.
    """
    arguments = _parse_arguments(all_arguments)
    try:
        body_text = (
            read_body_file(arguments.body_file)
            if arguments.body_file is not None
            else None
        )
        all_findings = lint_durable_post(
            action=arguments.action,
            title=arguments.title,
            body_text=body_text,
            head_branch=arguments.head_branch,
            repository=arguments.repository,
            repo_root=arguments.repo_root,
        )
    except (DurablePostInputError, DurablePostUsageError) as error:
        sys.stderr.write(f"{error}\n")
        return INPUT_ERROR_EXIT_CODE
    for each_finding in all_findings:
        sys.stderr.write(f"{each_finding.message}\n")
    return CONTENT_FINDING_EXIT_CODE if all_findings else CLEAN_EXIT_CODE


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
