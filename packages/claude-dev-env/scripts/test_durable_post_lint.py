"""Tests for action-aware durable GitHub post linting."""

from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

import pytest

import durable_post_lint
from dev_env_scripts_constants.private_term_constants import PrivateTermDigest

SCRIPT_PATH = Path(__file__).resolve().parent / "durable_post_lint.py"
FLOWCHART_BLOCK = """```mermaid
flowchart LR
    before[Text-only body] --> after[Body with a flowchart]
```"""
VALID_PR_BODY = f"""## What this does

What this does text.

{FLOWCHART_BLOCK}

## Scope

Scope text.

## Tradeoffs

Tradeoffs text.

## Blast Radius

Blast radius text.

## Risk

Risk text.

## How to revert

Revert text.

## Existing work

`scripts/durable_post_lint.py:1` holds the post checks.

## Proof in practice

Ran `python scripts/durable_post_lint.py --action pr-create --body-file body.md` on the new body.

## Eval

`python scripts/durable_post_lint.py --action pr-create --body-file eval_body.md`
"""
MINIMAL_PR_BODY = """## Why

Why text.

## Verification

Verification text.
"""


@pytest.mark.parametrize(
    ("action", "title", "body_text"),
    [
        ("pr-create", "feat: add durable post linting", VALID_PR_BODY),
        ("pr-edit", "fix(cli): validate post input", None),
        ("pr-comment", None, "Comment body."),
        ("pr-review", None, "Review body."),
        ("issue-create", None, "Issue body."),
        ("issue-edit", None, "Updated issue body."),
        ("issue-comment", None, "Issue comment."),
        ("github-mcp-post", None, "MCP body."),
        ("github-mcp-comment", None, "Reply body."),
    ],
)
def test_all_actions_accept_valid_inputs(
    action: str, title: str | None, body_text: str | None
) -> None:
    all_findings = durable_post_lint.lint_durable_post(
        action=action,
        title=title,
        body_text=body_text,
    )
    assert all_findings == ()


def test_unknown_action_raises_usage_error() -> None:
    with pytest.raises(durable_post_lint.DurablePostUsageError):
        durable_post_lint.lint_durable_post(
            action="release-create",
            title=None,
            body_text="Release body.",
        )


@pytest.mark.parametrize(
    ("title", "body_text"),
    [
        (None, VALID_PR_BODY),
        ("feat: add durable post linting", None),
    ],
)
def test_pr_create_requires_title_and_body(
    title: str | None, body_text: str | None
) -> None:
    with pytest.raises(durable_post_lint.DurablePostUsageError):
        durable_post_lint.lint_durable_post(
            action="pr-create",
            title=title,
            body_text=body_text,
        )


def test_pr_edit_requires_one_edit_field() -> None:
    with pytest.raises(durable_post_lint.DurablePostUsageError):
        durable_post_lint.lint_durable_post(
            action="pr-edit",
            title=None,
            body_text=None,
        )


@pytest.mark.parametrize(
    "action",
    [
        "pr-comment",
        "pr-review",
        "issue-create",
        "issue-edit",
        "issue-comment",
        "github-mcp-post",
        "github-mcp-comment",
    ],
)
def test_body_actions_require_body(action: str) -> None:
    with pytest.raises(durable_post_lint.DurablePostUsageError):
        durable_post_lint.lint_durable_post(
            action=action,
            title=None,
            body_text=None,
        )


@pytest.mark.parametrize(
    "title",
    [
        "feat: add durable post linting",
        "fix(cli): validate body files",
        "refactor!: replace post validation",
        "docs(skill)!: explain durable posts",
    ],
)
def test_pr_titles_accept_repository_conventional_forms(title: str) -> None:
    all_findings = durable_post_lint.lint_durable_post(
        action="pr-edit",
        title=title,
        body_text=None,
    )
    assert all_findings == ()


@pytest.mark.parametrize(
    "title",
    [
        "Add durable post linting",
        "feature: add durable post linting",
        "fix(): add durable post linting",
        "fix:add durable post linting",
        "fix: ",
    ],
)
def test_pr_titles_reject_nonconventional_forms(title: str) -> None:
    all_findings = durable_post_lint.lint_durable_post(
        action="pr-edit",
        title=title,
        body_text=None,
    )
    assert [each_finding.code for each_finding in all_findings] == ["invalid-pr-title"]


@pytest.mark.parametrize(
    "missing_heading",
    durable_post_lint.ALL_REQUIRED_PR_DESCRIPTION_HEADINGS,
)
def test_pr_body_reports_each_missing_heading(missing_heading: str) -> None:
    body_text = VALID_PR_BODY.replace(f"## {missing_heading}\n", "")
    all_findings = durable_post_lint.lint_durable_post(
        action="pr-create",
        title="feat: add durable post linting",
        body_text=body_text,
    )
    assert [each_finding.message for each_finding in all_findings] == [
        f"body is missing required heading: {missing_heading}"
    ]


def should_accept_an_edit_body_without_the_reader_headings() -> None:
    all_findings = durable_post_lint.lint_durable_post(
        action="pr-edit",
        title="fix(cli): tighten input handling",
        body_text=MINIMAL_PR_BODY,
    )
    assert all_findings == ()


def should_still_accept_a_body_published_under_the_superseded_heading_set() -> None:
    all_findings = durable_post_lint.lint_durable_post(
        action="pr-edit",
        title=None,
        body_text=(
            "## Summary\n\nSummary text.\n\n"
            "## Description\n\nDescription text.\n\n"
            "## Why\n\nWhy text.\n\n"
            "## How\n\nHow text.\n\n"
            "## Verification\n\nVerification text.\n"
        ),
    )
    assert all_findings == ()


def should_leave_an_edit_body_with_no_existing_work_section_clean() -> None:
    all_findings = durable_post_lint.lint_durable_post(
        action="pr-edit",
        title=None,
        body_text=MINIMAL_PR_BODY,
    )
    assert all_findings == ()


def should_accept_a_short_review_reply() -> None:
    all_findings = durable_post_lint.lint_durable_post(
        action="github-mcp-comment",
        title=None,
        body_text="Fixed in `abc1234`.\n\nThe parser now rejects an empty header.",
    )
    assert all_findings == ()


def should_exit_clean_for_a_short_review_reply(tmp_path: Path) -> None:
    body_file = tmp_path / "reply.md"
    body_file.write_text("Fixed in `abc1234`.\n", encoding="utf-8")
    completed_process = subprocess.run(
        [
            sys.executable,
            str(SCRIPT_PATH),
            "--action",
            "github-mcp-comment",
            "--body-file",
            str(body_file),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed_process.returncode == 0


def test_non_pr_body_needs_no_pr_headings() -> None:
    all_findings = durable_post_lint.lint_durable_post(
        action="issue-comment",
        title=None,
        body_text="A concise issue comment.",
    )
    assert all_findings == ()


@pytest.mark.parametrize(
    ("body_text", "expected_marker"),
    [
        (
            r"See C:\Users\example\.claude-profile-a\jobs\job-1\artifact.png",
            ".claude-profile-a/jobs/",
        ),
        (
            r"Edited C:\Users\example\.claude\worktrees\feature\file.py",
            ".claude/worktrees/",
        ),
        (
            r"Saved in C:\Users\example\AppData\Local\Temp\report.txt",
            "appdata/local/temp",
        ),
        ("Saved in /tmp/report.txt", "/tmp/"),
        (r"Saved in %TEMP%\report.txt", "%temp%"),
        (r"Saved in $env:TEMP\report.txt", "$env:temp"),
        ("Saved in $CLAUDE_JOB_DIR/report.txt", "$claude_job_dir"),
    ],
)
def test_volatile_path_markers_match_hook_behavior(
    body_text: str, expected_marker: str
) -> None:
    assert durable_post_lint.find_volatile_path_marker(body_text) == expected_marker


@pytest.mark.parametrize(
    "body_text",
    [
        "the `.claude/worktrees/` prefix is a manifest key",
        ".claude/worktrees/ entries are skipped by the manifest",
        "(.claude-profile-a/jobs/) is a directory name",
        "worktrees live under `.claude/worktrees/<name>`",
        "the constant is `.claude/worktrees/`. Next.",
    ],
)
def test_anchored_marker_near_misses_remain_allowed(body_text: str) -> None:
    assert durable_post_lint.find_volatile_path_marker(body_text) is None


def test_volatile_body_returns_content_finding() -> None:
    all_findings = durable_post_lint.lint_durable_post(
        action="issue-comment",
        title=None,
        body_text="Saved in /tmp/report.txt",
    )
    assert [each_finding.code for each_finding in all_findings] == [
        "volatile-local-path"
    ]


def test_read_body_file_accepts_utf8(tmp_path: Path) -> None:
    body_file = tmp_path / "body.md"
    body_file.write_text("Café", encoding="utf-8")
    assert durable_post_lint.read_body_file(body_file) == "Café"


def test_read_body_file_rejects_missing_file(tmp_path: Path) -> None:
    missing_file = tmp_path / "missing.md"
    with pytest.raises(durable_post_lint.DurablePostInputError):
        durable_post_lint.read_body_file(missing_file)


def test_read_body_file_rejects_invalid_utf8(tmp_path: Path) -> None:
    body_file = tmp_path / "body.md"
    body_file.write_bytes(b"\xff\xfe")
    with pytest.raises(durable_post_lint.DurablePostInputError):
        durable_post_lint.read_body_file(body_file)


def test_cli_returns_clean_exit_for_valid_pr_create(tmp_path: Path) -> None:
    body_file = tmp_path / "body.md"
    body_file.write_text(VALID_PR_BODY, encoding="utf-8")
    completed_process = subprocess.run(
        [
            sys.executable,
            str(SCRIPT_PATH),
            "--action",
            "pr-create",
            "--title",
            "feat: add durable post linting",
            "--body-file",
            str(body_file),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed_process.returncode == 0
    assert completed_process.stdout == ""
    assert completed_process.stderr == ""


def test_cli_returns_content_exit_without_echoing_body(tmp_path: Path) -> None:
    body_text = "private body words saved in /tmp/report.txt"
    body_file = tmp_path / "body.md"
    body_file.write_text(body_text, encoding="utf-8")
    completed_process = subprocess.run(
        [
            sys.executable,
            str(SCRIPT_PATH),
            "--action",
            "issue-comment",
            "--body-file",
            str(body_file),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed_process.returncode == 1
    assert "volatile local artifact path" in completed_process.stderr
    assert body_text not in completed_process.stderr


def test_cli_returns_usage_exit_for_missing_body_file(tmp_path: Path) -> None:
    missing_file = tmp_path / "missing.md"
    completed_process = subprocess.run(
        [
            sys.executable,
            str(SCRIPT_PATH),
            "--action",
            "issue-comment",
            "--body-file",
            str(missing_file),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed_process.returncode == 2
    assert "body file is not readable" in completed_process.stderr


def test_cli_has_no_inline_body_flag() -> None:
    completed_process = subprocess.run(
        [
            sys.executable,
            str(SCRIPT_PATH),
            "--action",
            "issue-comment",
            "--body",
            "Inline body.",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed_process.returncode == 2
    assert "unrecognized arguments" in completed_process.stderr


RELEASE_BRANCH = "release-please--branches--main--components--claude-dev-env"
RELEASE_BODY = """:robot: I have created a release *beep* *boop*
---


## [7.0.0](https://example.invalid/compare/v6.0.0...v7.0.0) (2026-01-01)


### Features

* a shipped change

---
This PR was generated with [Release Please](https://example.invalid/release-please).
"""


def should_accept_a_release_body_without_the_house_headings() -> None:
    all_findings = durable_post_lint.lint_durable_post(
        action="pr-edit",
        title=None,
        body_text=RELEASE_BODY,
        head_branch=RELEASE_BRANCH,
    )
    assert all_findings == ()


@pytest.mark.parametrize(
    "damaged_body",
    [
        RELEASE_BODY.replace(":robot: I have created a release *beep* *boop*", ""),
        RELEASE_BODY.replace("This PR was generated with [Release Please]", ""),
    ],
)
def should_report_a_release_body_that_lost_a_marker(damaged_body: str) -> None:
    all_findings = durable_post_lint.lint_durable_post(
        action="pr-edit",
        title=None,
        body_text=damaged_body,
        head_branch=RELEASE_BRANCH,
    )
    assert [each_finding.code for each_finding in all_findings] == [
        "rewritten-release-body"
    ]


def should_report_a_release_body_rewritten_into_house_prose() -> None:
    all_findings = durable_post_lint.lint_durable_post(
        action="pr-edit",
        title=None,
        body_text="This pull request publishes claude-dev-env 2.37.0.",
        head_branch=RELEASE_BRANCH,
    )
    assert [each_finding.code for each_finding in all_findings] == [
        "rewritten-release-body"
    ]


def should_keep_the_house_headings_for_an_ordinary_branch() -> None:
    all_findings = durable_post_lint.lint_durable_post(
        action="pr-create",
        title="fix(cli): tighten input handling",
        body_text="Body without the required headings.",
        head_branch="fix/ordinary-branch",
    )
    assert MISSING_HEADING_CODE_NAME in {
        each_finding.code for each_finding in all_findings
    }


MISSING_HEADING_CODE_NAME = "missing-pr-description-heading"


def should_report_a_rewritten_release_body_through_the_command_line(
    tmp_path: Path,
) -> None:
    body_path = tmp_path / "body.md"
    body_path.write_text("This pull request publishes the package.", encoding="utf-8")
    completed_process = subprocess.run(
        [
            sys.executable,
            str(SCRIPT_PATH),
            "--action",
            "pr-edit",
            "--body-file",
            str(body_path),
            "--head-branch",
            RELEASE_BRANCH,
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed_process.returncode == 1
    assert "keep the generated text whole" in completed_process.stderr


def test_contrast_framing_in_a_body_reports() -> None:
    all_findings = durable_post_lint.lint_durable_post(
        action="pr-comment",
        title=None,
        body_text="The queue ejected the entry, not the runner.\n",
    )

    assert [each_finding.code for each_finding in all_findings] == ["contrast-framing"]
    assert "trailing-comma-not" in all_findings[0].message


def test_contrast_framing_in_a_title_reports() -> None:
    all_findings = durable_post_lint.lint_durable_post(
        action="pr-create",
        title="fix(lint): read the base rather than the worktree",
        body_text=VALID_PR_BODY,
    )

    assert [each_finding.code for each_finding in all_findings] == ["contrast-framing"]
    assert "substitution-rather-than" in all_findings[0].message


def test_a_body_stating_what_is_stays_clean() -> None:
    all_findings = durable_post_lint.lint_durable_post(
        action="pr-comment",
        title=None,
        body_text="The queue ejected the entry. The runner stayed up.\n",
    )

    assert all_findings == ()


def test_a_release_body_carrying_a_contrast_stays_accepted() -> None:
    all_findings = durable_post_lint.lint_durable_post(
        action="pr-edit",
        title=None,
        body_text=RELEASE_BODY.replace(
            "This PR was generated with",
            "Bumped rather than pinned. This PR was generated with",
        ),
        head_branch=RELEASE_BRANCH,
    )

    assert all_findings == ()


_PRIVATE_FIXTURE_TERM = "acmewidget"
_ALL_PRIVATE_FIXTURE_DIGESTS = frozenset(
    {
        PrivateTermDigest(
            length=len(_PRIVATE_FIXTURE_TERM),
            sha256=hashlib.sha256(_PRIVATE_FIXTURE_TERM.encode("utf-8")).hexdigest(),
        )
    }
)


@pytest.fixture
def private_fixture_terms(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        durable_post_lint, "ALL_PRIVATE_TERM_DIGESTS", _ALL_PRIVATE_FIXTURE_DIGESTS
    )


@pytest.mark.usefixtures("private_fixture_terms")
def test_a_body_naming_a_private_organization_reports_its_line() -> None:
    all_findings = durable_post_lint.lint_durable_post(
        action="pr-comment",
        title=None,
        body_text="Fixed.\nSee Acme-Widgets-Inc/tools#12.\n",
    )

    assert [each_finding.code for each_finding in all_findings] == ["private-term"]
    assert "Line 2" in all_findings[0].message
    assert "Acme" not in all_findings[0].message


@pytest.mark.usefixtures("private_fixture_terms")
def test_a_title_naming_a_private_organization_reports() -> None:
    all_findings = durable_post_lint.lint_durable_post(
        action="pr-create",
        title="fix: handle the acme widgets upload",
        body_text=VALID_PR_BODY,
    )

    assert [each_finding.code for each_finding in all_findings] == ["private-term"]


@pytest.mark.usefixtures("private_fixture_terms")
def test_a_post_inside_the_private_organization_may_name_it() -> None:
    all_findings = durable_post_lint.lint_durable_post(
        action="pr-comment",
        title=None,
        body_text="See Acme-Widgets-Inc/tools#12.\n",
        repository="Acme-Widgets-Inc/tools",
    )

    assert all_findings == ()


@pytest.mark.usefixtures("private_fixture_terms")
def test_a_post_to_a_public_repository_may_not_name_it() -> None:
    all_findings = durable_post_lint.lint_durable_post(
        action="pr-comment",
        title=None,
        body_text="See Acme-Widgets-Inc/tools#12.\n",
        repository="pat/public-tools",
    )

    assert [each_finding.code for each_finding in all_findings] == ["private-term"]


def test_cli_accepts_a_repository(tmp_path: Path) -> None:
    body_file = tmp_path / "body.md"
    body_file.write_text("Comment body.\n", encoding="utf-8")
    completed_process = subprocess.run(
        [
            sys.executable,
            str(SCRIPT_PATH),
            "--action",
            "pr-comment",
            "--repository",
            "pat/public-tools",
            "--body-file",
            str(body_file),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed_process.returncode == 0
    assert completed_process.stderr == ""


THEME_LINE_DRAWING = """```mermaid
flowchart TD
  SP(( )) ~~~ S1
  S1("📋 <b>1 Plan</b><br/>topics, briefs") --> S2("🎨 <b>2 Draw</b><br/>home and lock")
  S2 --> S3("📱 <b>3 Preview</b><br/>phone screens")
  S3 --> S4("👤 <b>4 Owner</b><br/>approves")
  S4 --> S5("⚙️ <b>5 Convert</b><br/>whole theme")
  S5 --> S6("🛒 <b>6 Store</b><br/>submit, ship")
  S6 -.- H("⭐ <b>THIS CHANGE</b><br/>Job guidance")
```"""
SESSION_LINE_DRAWING = """```mermaid
flowchart TD
  SP(( )) ~~~ S1
  S1("🧰 <b>1 Install</b><br/>into home") --> S2("🚀 <b>2 Start</b><br/>rules load")
  S2 --> S3("💬 <b>3 Prompt</b><br/>user turn")
  S3 --> S4("🛠️ <b>4 Tool call</b><br/>hooks gate it")
  S4 --> S5("📤 <b>5 Publish</b><br/>commit, PR")
  S5 --> S6("🏁 <b>6 Stop</b><br/>end checks")
  S2 -.- H("⭐ <b>THIS CHANGE</b><br/>Rule text")
```"""
_THEME_FIXTURE_REPOSITORY = "Acme-Widgets/theme-line"


def _body_with_drawing(drawing: str) -> str:
    return VALID_PR_BODY.replace(FLOWCHART_BLOCK, drawing)


def _run_pr_create_lint(
    tmp_path: Path, body_text: str, repository: str
) -> subprocess.CompletedProcess[str]:
    body_file = tmp_path / "body.md"
    body_file.write_text(body_text, encoding="utf-8")
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT_PATH),
            "--action",
            "pr-create",
            "--title",
            "docs(rules): route diagnosis through saved evidence",
            "--repository",
            repository,
            "--body-file",
            str(body_file),
        ],
        check=False,
        capture_output=True,
        text=True,
    )


def test_cli_refuses_the_theme_line_in_a_pull_request_for_another_system(
    tmp_path: Path,
) -> None:
    completed_process = _run_pr_create_lint(
        tmp_path,
        _body_with_drawing(THEME_LINE_DRAWING),
        "jl-cmd-projects/claude-dev-env",
    )

    assert completed_process.returncode == 1
    assert "flow of the system that holds this pull request" in (
        completed_process.stderr
    )


def test_cli_passes_the_session_line_in_a_claude_dev_env_pull_request(
    tmp_path: Path,
) -> None:
    completed_process = _run_pr_create_lint(
        tmp_path,
        _body_with_drawing(SESSION_LINE_DRAWING),
        "jl-cmd-projects/claude-dev-env",
    )

    assert completed_process.returncode == 0
    assert completed_process.stderr == ""


def test_the_theme_repository_may_draw_its_own_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    normalized_repository = "".join(
        each_character
        for each_character in _THEME_FIXTURE_REPOSITORY.lower()
        if each_character.isalnum()
    )
    monkeypatch.setattr(
        durable_post_lint,
        "THEME_REPOSITORY_DIGEST",
        PrivateTermDigest(
            length=len(normalized_repository),
            sha256=hashlib.sha256(normalized_repository.encode("utf-8")).hexdigest(),
        ),
    )

    all_findings = durable_post_lint.lint_durable_post(
        action="pr-create",
        title="docs(rules): route diagnosis through saved evidence",
        body_text=_body_with_drawing(THEME_LINE_DRAWING),
        repository=_THEME_FIXTURE_REPOSITORY,
    )

    assert all_findings == ()


@pytest.mark.parametrize(
    "drawing",
    [
        THEME_LINE_DRAWING.replace("<b>1 Plan</b>", "<b>1</b> <b>Plan</b>")
        .replace("<b>2 Draw</b>", "<b>2</b> <b>Draw</b>")
        .replace("<b>5 Convert</b>", "<b>5</b> <b>Convert</b>"),
        THEME_LINE_DRAWING.replace("```mermaid", "~~~mermaid").replace("```", "~~~"),
        THEME_LINE_DRAWING.lower(),
    ],
)
def test_cli_refuses_other_spellings_of_the_theme_line(
    tmp_path: Path, drawing: str
) -> None:
    completed_process = _run_pr_create_lint(
        tmp_path, _body_with_drawing(drawing), "jl-cmd-projects/claude-dev-env"
    )

    assert completed_process.returncode == 1
    assert "flow of the system that holds this pull request" in (
        completed_process.stderr
    )


@pytest.mark.parametrize(
    "repository_form",
    [
        "github.com/Acme-Widgets/theme-line",
        "https://github.com/Acme-Widgets/theme-line",
        "https://github.com/Acme-Widgets/theme-line.git",
    ],
)
def test_the_theme_repository_may_draw_its_own_line_in_any_repo_form(
    monkeypatch: pytest.MonkeyPatch, repository_form: str
) -> None:
    normalized_repository = "acmewidgetsthemeline"
    monkeypatch.setattr(
        durable_post_lint,
        "THEME_REPOSITORY_DIGEST",
        PrivateTermDigest(
            length=len(normalized_repository),
            sha256=hashlib.sha256(normalized_repository.encode("utf-8")).hexdigest(),
        ),
    )

    all_findings = durable_post_lint.lint_durable_post(
        action="pr-create",
        title="docs(rules): route diagnosis through saved evidence",
        body_text=_body_with_drawing(THEME_LINE_DRAWING),
        repository=repository_form,
    )

    assert all_findings == ()


def test_cli_passes_a_theme_line_shown_as_earlier_state_below_the_top(
    tmp_path: Path,
) -> None:
    body_text = _body_with_drawing(SESSION_LINE_DRAWING).replace(
        "## Existing work\n", f"## Existing work\n\n{THEME_LINE_DRAWING}\n\n"
    )

    completed_process = _run_pr_create_lint(
        tmp_path, body_text, "jl-cmd-projects/claude-dev-env"
    )

    assert completed_process.returncode == 0
    assert completed_process.stderr == ""


@pytest.mark.parametrize(
    "drawing",
    [
        THEME_LINE_DRAWING.replace("```mermaid", "```mermaid title"),
        THEME_LINE_DRAWING.replace("1 Plan", "1. Plan")
        .replace("2 Draw", "2. Draw")
        .replace("5 Convert", "5. Convert"),
        THEME_LINE_DRAWING.replace("1 Plan", "1&nbsp;Plan")
        .replace("2 Draw", "2&nbsp;Draw")
        .replace("5 Convert", "5&nbsp;Convert"),
    ],
)
def test_cli_refuses_more_spellings_of_the_theme_line(
    tmp_path: Path, drawing: str
) -> None:
    completed_process = _run_pr_create_lint(
        tmp_path, _body_with_drawing(drawing), "jl-cmd-projects/claude-dev-env"
    )

    assert completed_process.returncode == 1


def test_cli_passes_a_drawing_with_three_common_stage_words(tmp_path: Path) -> None:
    drawing = """```mermaid
flowchart TD
  A("1 Plan") --> B("2 Draw") --> C("3 Preview")
```"""

    completed_process = _run_pr_create_lint(
        tmp_path, _body_with_drawing(drawing), "jl-cmd-projects/claude-dev-env"
    )

    assert completed_process.returncode == 0


def test_cli_reads_only_the_top_drawing_under_a_decorated_heading(
    tmp_path: Path,
) -> None:
    body_text = (
        _body_with_drawing(SESSION_LINE_DRAWING)
        .replace("## What this does\n", "## What this does 🧭\n")
        .replace("## Existing work\n", f"## Existing work\n\n{THEME_LINE_DRAWING}\n\n")
    )

    completed_process = _run_pr_create_lint(
        tmp_path, body_text, "jl-cmd-projects/claude-dev-env"
    )

    assert "flow of the system that holds this pull request" not in (
        completed_process.stderr
    )


@pytest.mark.usefixtures("private_fixture_terms")
def test_a_post_inside_the_private_organization_may_name_it_in_url_form() -> None:
    all_findings = durable_post_lint.lint_durable_post(
        action="pr-comment",
        title=None,
        body_text="See Acme-Widgets-Inc/tools#12.\n",
        repository="https://github.com/Acme-Widgets-Inc/tools",
    )

    assert all_findings == ()


@pytest.mark.parametrize(
    "top_text",
    [
        THEME_LINE_DRAWING.replace(
            "  S3 --> S4", "```\n\n```mermaid\nflowchart TD\n  S3 --> S4"
        ),
        THEME_LINE_DRAWING.replace("<b>3 Preview</b>", "3 &lt;b&gt;Preview").replace(
            "<b>6 Store</b>", "6 &lt;b&gt;Store"
        ),
        f"## Why now\n\nThe old drawing was wrong.\n\n{THEME_LINE_DRAWING}",
    ],
)
def test_cli_refuses_the_theme_line_split_encoded_or_after_why_now(
    tmp_path: Path, top_text: str
) -> None:
    completed_process = _run_pr_create_lint(
        tmp_path, _body_with_drawing(top_text), "jl-cmd-projects/claude-dev-env"
    )

    assert completed_process.returncode == 1


def test_the_theme_repository_may_draw_its_own_line_from_a_pull_request_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    normalized_repository = "acmewidgetsthemeline"
    monkeypatch.setattr(
        durable_post_lint,
        "THEME_REPOSITORY_DIGEST",
        PrivateTermDigest(
            length=len(normalized_repository),
            sha256=hashlib.sha256(normalized_repository.encode("utf-8")).hexdigest(),
        ),
    )

    all_findings = durable_post_lint.lint_durable_post(
        action="pr-edit",
        title=None,
        body_text=_body_with_drawing(THEME_LINE_DRAWING),
        repository="https://github.com/Acme-Widgets/theme-line/pull/12",
    )

    assert all_findings == ()


FAKE_CHECKER_MAIN = """import sys

body = sys.stdin.read()
title = sys.argv[sys.argv.index("--title") + 1] if "--title" in sys.argv else ""
if "CRASH" in body:
    sys.stderr.write("checker broke\\n")
    raise SystemExit(3)
if "BAD" in body or "snake_case" in title:
    sys.stdout.write("This text needs 2 fixes.\\n\\n1. Add a Request section.\\n\\n2. Rename the title.\\n")
    raise SystemExit(1)
sys.stdout.write("No findings.\\n")
"""


def _write_fake_checker(root: Path) -> None:
    package = root / "tools" / "pr_body_preview"
    package.mkdir(parents=True)
    (root / ".git").mkdir()
    (root / ".claude" / "hooks").mkdir(parents=True)
    (root / ".claude" / "hooks" / "request_section_gate.py").write_text(
        "", encoding="utf-8"
    )
    (root / "tools" / "__init__.py").write_text("", encoding="utf-8")
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "all_findings.py").write_text("", encoding="utf-8")
    (package / "__main__.py").write_text(FAKE_CHECKER_MAIN, encoding="utf-8")


def test_should_add_every_hook_finding_beside_the_volatile_path_finding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_fake_checker(tmp_path)
    nested = tmp_path / "nested"
    nested.mkdir()
    monkeypatch.chdir(nested)
    all_findings = durable_post_lint.lint_durable_post(
        action="pr-create",
        title="feat: add snake_case name",
        body_text="BAD body that cites /tmp/scratch/out.txt",
    )
    all_codes = [each_finding.code for each_finding in all_findings]
    assert all_codes == ["pr-open-hook-finding", "volatile-local-path"]
    assert "1. Add a Request section." in all_findings[0].message
    assert "2. Rename the title." in all_findings[0].message


def test_should_drop_the_local_heading_and_title_rules_when_the_checker_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_fake_checker(tmp_path)
    monkeypatch.chdir(tmp_path)
    all_findings = durable_post_lint.lint_durable_post(
        action="pr-create",
        title="Add a thing",
        body_text=MINIMAL_PR_BODY,
    )
    assert all_findings == ()


def test_should_keep_the_local_rules_with_no_checker_in_reach(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    all_codes = [
        each_finding.code
        for each_finding in durable_post_lint.lint_durable_post(
            action="pr-create",
            title="Add a thing",
            body_text=MINIMAL_PR_BODY,
        )
    ]
    assert "invalid-pr-title" in all_codes
    assert "missing-pr-description-heading" in all_codes


def test_should_refuse_when_the_checker_cannot_grade_the_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_fake_checker(tmp_path)
    monkeypatch.chdir(tmp_path)
    all_findings = durable_post_lint.lint_durable_post(
        action="pr-create",
        title="feat: add a thing",
        body_text="CRASH",
    )
    assert [each_finding.code for each_finding in all_findings] == [
        "pr-open-hook-checker-failed"
    ]
    assert "checker broke" in all_findings[0].message


def test_should_not_run_a_checker_outside_the_checkout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_fake_checker(tmp_path)
    inner_checkout = tmp_path / "other_repository"
    (inner_checkout / ".git").mkdir(parents=True)
    monkeypatch.chdir(inner_checkout)
    all_codes = [
        each_finding.code
        for each_finding in durable_post_lint.lint_durable_post(
            action="pr-create",
            title="Add a thing",
            body_text="BAD",
        )
    ]
    assert "pr-open-hook-finding" not in all_codes
    assert "invalid-pr-title" in all_codes


def test_should_not_run_a_checker_without_the_hook_it_grades_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_fake_checker(tmp_path)
    (tmp_path / ".claude" / "hooks" / "request_section_gate.py").unlink()
    monkeypatch.chdir(tmp_path)
    all_codes = [
        each_finding.code
        for each_finding in durable_post_lint.lint_durable_post(
            action="pr-create",
            title="Add a thing",
            body_text="BAD",
        )
    ]
    assert "pr-open-hook-finding" not in all_codes
    assert "invalid-pr-title" in all_codes


FAKE_PR_DESCRIPTION_CHECK = """from dataclasses import dataclass

@dataclass(frozen=True)
class Verdict:
    is_ok: bool
    summary: str

def description_verdict(title: str, body: str) -> Verdict:
    if "## Request" not in body:
        return Verdict(False, "Missing ## Request section.")
    if "set -e" in title:
        return Verdict(False, "Title contains flag -e.")
    return Verdict(True, "ok")
"""


def _write_fake_pr_description_checker(root: Path) -> None:
    (root / ".git").mkdir(parents=True)
    ci = root / ".github" / "ci"
    ci.mkdir(parents=True)
    hooks = root / ".claude" / "hooks"
    hooks.mkdir(parents=True)
    (ci / "pr_description_check.py").write_text(
        FAKE_PR_DESCRIPTION_CHECK, encoding="utf-8"
    )
    (hooks / "request_section_gate_body.py").write_text("", encoding="utf-8")


def test_should_fall_back_to_pr_description_check_when_all_findings_is_absent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_fake_pr_description_checker(tmp_path)
    monkeypatch.chdir(tmp_path)
    all_findings = durable_post_lint.lint_durable_post(
        action="pr-create",
        title="fix(ci): update check",
        body_text=VALID_PR_BODY,
    )
    assert [each.code for each in all_findings] == ["pr-open-hook-finding"]
    assert "Missing ## Request section." in all_findings[0].message


def test_should_use_repo_root_even_when_cwd_is_another_checkout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "target_repo"
    other = tmp_path / "other_repo"
    _write_fake_pr_description_checker(target)
    (other / ".git").mkdir(parents=True)
    monkeypatch.chdir(other)
    body_file = tmp_path / "body.md"
    body_file.write_text(VALID_PR_BODY, encoding="utf-8")
    completed_process = subprocess.run(
        [
            sys.executable,
            str(Path(durable_post_lint.__file__)),
            "--action",
            "pr-create",
            "--title",
            "fix(ci): handle set -e",
            "--body-file",
            str(body_file),
            "--repo-root",
            str(target),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed_process.returncode == 1
    assert "Missing ## Request section." in completed_process.stderr
