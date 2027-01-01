from __future__ import annotations

import io
import json
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

import pytest

SCRIPTS_DIRECTORY = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIRECTORY))

import review_closure as command
import review_closure_model as model
from pr_verification.github_parsing import GitHubError

SLUG = "jl-cmd/claude-dev-env"
PULL_REQUEST = {
    "number": 7,
    "head": {"sha": "ab845eb"},
    "user": {"login": "claude[bot]"},
}


def bot_comment(body: str = "This call drops the return value.") -> model.ReviewComment:
    return model.ReviewComment(author_login="qodo-merge-pro[bot]", body=body)


def agent_comment() -> model.ReviewComment:
    return model.ReviewComment(author_login="claude[bot]", body="Fixed and pushed.")


def unanswered_thread() -> model.ReviewThread:
    return model.ReviewThread(
        subject="scripts/example.py",
        is_resolved=False,
        is_outdated=False,
        all_comments=(bot_comment(),),
    )


def answered_thread() -> model.ReviewThread:
    return model.ReviewThread(
        subject="scripts/example.py",
        is_resolved=False,
        is_outdated=False,
        all_comments=(bot_comment(), agent_comment()),
    )


def stub_reads(
    monkeypatch: pytest.MonkeyPatch,
    all_threads: tuple[model.ReviewThread, ...],
    conclusion: str | None = "success",
    all_top_level_comments: tuple[model.TopLevelComment, ...] = (),
) -> None:
    monkeypatch.setattr(command, "github_token", lambda: "a-token")
    monkeypatch.setattr(command, "read_pull_request", lambda *_: PULL_REQUEST)
    monkeypatch.setattr(command, "read_review_threads", lambda *_: all_threads)
    monkeypatch.setattr(
        command, "read_top_level_comments", lambda *_: all_top_level_comments
    )
    monkeypatch.setattr(command, "read_approvals_conclusion", lambda *_: conclusion)


def should_build_a_parser_that_collects_extra_driver_logins() -> None:
    parsed = command.build_parser().parse_args(
        [SLUG, "7", "--driver-login", "octocat", "--driver-login", "claude[bot]"]
    )

    assert parsed.slug == SLUG
    assert parsed.number == 7
    assert parsed.driver_login == ["octocat", "claude[bot]"]


def should_report_an_unanswered_finding(monkeypatch: pytest.MonkeyPatch) -> None:
    stub_reads(monkeypatch, (unanswered_thread(),))

    report = command.closure_report(SLUG, 7, [], "a-token")

    assert report.verdict.startswith("OPEN")
    assert [each.subject for each in report.all_findings] == ["scripts/example.py"]


def should_report_an_answered_pull_request_as_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub_reads(monkeypatch, (answered_thread(),))

    report = command.closure_report(SLUG, 7, [], "a-token")

    assert report.verdict.startswith("CLOSED")
    assert report.all_findings == ()


def should_exit_one_while_a_finding_waits(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    stub_reads(monkeypatch, (unanswered_thread(),))

    status = command.main([SLUG, "7"])

    assert status == 1
    assert "scripts/example.py" in capsys.readouterr().out


def should_exit_zero_once_the_finding_is_answered(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    stub_reads(monkeypatch, (answered_thread(),))

    status = command.main([SLUG, "7"])

    assert status == 0
    assert capsys.readouterr().out.startswith("CLOSED")


def should_exit_two_when_the_state_could_not_be_read(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(command, "github_token", lambda: "a-token")

    def refuse(*_: object) -> None:
        raise GitHubError("the proxy refused this read")

    monkeypatch.setattr(command, "read_pull_request", refuse)

    status = command.main([SLUG, "7"])

    assert status == 2
    assert "refused" in capsys.readouterr().err


def should_print_the_url_of_a_waiting_top_level_comment(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    summary_url = "https://github.com/jl-cmd/claude-dev-env/pull/7#issuecomment-1"
    posted = datetime.fromisoformat("2026-09-26T12:00:00+00:00")
    bot_summary = model.TopLevelComment(
        identifier=1,
        author_login="qodo-merge-pro[bot]",
        is_bot=True,
        is_notice=False,
        created_at=posted,
        updated_at=posted,
        url=summary_url,
    )
    stub_reads(monkeypatch, (answered_thread(),), all_top_level_comments=(bot_summary,))

    status = command.main([SLUG, "7"])

    assert status == 1
    assert summary_url in capsys.readouterr().out


def should_pass_each_notice_marker_to_the_top_level_comment_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub_reads(monkeypatch, (answered_thread(),))
    all_received_markers: list[tuple[str, ...]] = []

    def read_comments(
        slug: str, number: int, token: str, all_extra_notice_markers: tuple[str, ...]
    ) -> tuple[model.TopLevelComment, ...]:
        all_received_markers.append(all_extra_notice_markers)
        return ()

    monkeypatch.setattr(command, "read_top_level_comments", read_comments)

    status = command.main(
        [SLUG, "7", "--notice-marker", "<!-- a -->", "--notice-marker", "<!-- b -->"]
    )

    assert status == 0
    assert all_received_markers == [("<!-- a -->", "<!-- b -->")]


TRIAL_NOTICE_OPENING = "<!-- qodo:trial-expiring -->"
LATE_NOTES_OPENING = "<!-- codex-pr-review-late-notes:v1 -->"


class GitHubReply(io.BytesIO):
    status = 200


def answer_with_bot_comment(monkeypatch: pytest.MonkeyPatch, body: str) -> None:
    comment = {
        "id": 1,
        "user": {"login": "qodo-code-review[bot]", "type": "Bot"},
        "body": body,
        "created_at": "2026-09-26T12:05:00Z",
        "updated_at": "2026-09-26T12:05:00Z",
        "html_url": "https://example.test/pull/7#issuecomment-1",
    }
    all_answers = {
        "/pulls/7": PULL_REQUEST,
        "/issues/7/comments": [comment],
        "/commits/ab845eb/check-runs": {"check_runs": []},
    }

    def answer(request: urllib.request.Request, timeout: int = 0) -> GitHubReply:
        route = request.full_url.partition("?")[0].partition(SLUG)[2]
        return GitHubReply(json.dumps(all_answers.get(route, [])).encode("utf-8"))

    monkeypatch.setenv("GITHUB_TOKEN", "test-value")
    monkeypatch.setattr(urllib.request, "urlopen", answer)


@pytest.mark.parametrize(
    ("body", "exit_code", "verdict"),
    [
        (f"\n{TRIAL_NOTICE_OPENING}\n\nYour Qodo trial ends soon.", 0, "CLOSED"),
        (f"Bug: this skips any body with `{TRIAL_NOTICE_OPENING}`.", 1, "OPEN"),
        (f"{LATE_NOTES_OPENING}\n**Late review notes: 1**", 0, "CLOSED"),
        (f"Bug: this skips any body with `{LATE_NOTES_OPENING}`.", 1, "OPEN"),
    ],
)
def should_close_on_a_notice_opening_and_wait_on_a_finding_that_quotes_it(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    body: str,
    exit_code: int,
    verdict: str,
) -> None:
    answer_with_bot_comment(monkeypatch, body)

    assert command.main([SLUG, "7"]) == exit_code
    assert capsys.readouterr().out.startswith(f"{verdict} {SLUG}#7")
