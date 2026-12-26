"""Behavior tests for the late checkout markers of the nested hooks forwarder."""

from __future__ import annotations

import pathlib

import pytest

from lifecycle import nested_project_hooks_catch_up


def test_should_take_over_a_stale_claim_once_when_two_events_see_it_stale(
    tmp_path: pathlib.Path,
) -> None:
    claim_path = tmp_path / "beta.claimed"
    claim_path.write_text("1", encoding="utf-8")
    stale_generation = claim_path.stat().st_mtime_ns

    first_takeover = nested_project_hooks_catch_up._take_over(claim_path, stale_generation)
    second_takeover = nested_project_hooks_catch_up._take_over(claim_path, stale_generation)

    assert (first_takeover, second_takeover) == (True, False)
    assert claim_path.exists()


def test_should_mark_a_checkout_reported_without_marking_it_done(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    payload = {"session_id": "session-mark"}
    state_directory = nested_project_hooks_catch_up.session_state_directory("session-mark")

    nested_project_hooks_catch_up.mark_reported(payload, (tmp_path / "alpha",))

    assert sorted(each.name for each in state_directory.iterdir()) == ["alpha.reported"]


def test_should_report_nothing_for_a_session_id_that_names_a_path(
    tmp_path: pathlib.Path,
) -> None:
    report = nested_project_hooks_catch_up.start_late_checkouts(
        tmp_path, {"session_id": "../escape", "hook_event_name": "PreToolUse"}
    )

    assert report == nested_project_hooks_catch_up.CatchUpReport("", ())


def _make_quiet_checkout(session_directory: pathlib.Path, checkout_name: str) -> pathlib.Path:
    checkout_directory = session_directory / checkout_name
    (checkout_directory / ".git").mkdir(parents=True)
    (checkout_directory / ".claude").mkdir()
    (checkout_directory / ".claude" / "settings.json").write_text(
        '{"hooks": {}}', encoding="utf-8"
    )
    return checkout_directory


def _use_home(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))


def test_should_leave_session_start_markers_to_the_forwarder(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use_home(tmp_path, monkeypatch)
    session_directory = tmp_path / "session"
    _make_quiet_checkout(session_directory, "alpha")
    payload = {"session_id": "session-start", "hook_event_name": "SessionStart", "source": "startup"}

    report = nested_project_hooks_catch_up.start_late_checkouts(session_directory, payload)

    state_directory = nested_project_hooks_catch_up.session_state_directory("session-start")
    assert report == nested_project_hooks_catch_up.CatchUpReport("", ())
    assert not state_directory.exists()


def test_should_mark_a_started_checkout_done_and_reported(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use_home(tmp_path, monkeypatch)
    payload = {"session_id": "session-started"}

    nested_project_hooks_catch_up.mark_started(payload, (tmp_path / "alpha",))

    state_directory = nested_project_hooks_catch_up.session_state_directory("session-started")
    assert sorted(each.name for each in state_directory.iterdir()) == [
        "alpha.done",
        "alpha.reported",
    ]


@pytest.mark.parametrize(
    ("payload", "is_marked", "is_expected_started"),
    [
        ({"session_id": "session-look"}, False, False),
        ({"session_id": "session-look"}, True, True),
        ({}, False, True),
    ],
)
def test_should_tell_whether_a_checkout_started(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    payload: dict[str, object],
    is_marked: bool,
    is_expected_started: bool,
) -> None:
    _use_home(tmp_path, monkeypatch)
    if is_marked:
        nested_project_hooks_catch_up.mark_started(payload, (tmp_path / "alpha",))

    assert nested_project_hooks_catch_up.is_started(payload, tmp_path / "alpha") is is_expected_started


def test_should_report_a_checkout_finished_only_with_its_finished_line(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use_home(tmp_path, monkeypatch)
    session_directory = tmp_path / "session"
    beta_checkout = _make_quiet_checkout(session_directory, "beta")
    payload = {"session_id": "session-race", "hook_event_name": "PreToolUse"}
    done_path = nested_project_hooks_catch_up.session_state_directory("session-race") / "beta.done"
    original_report_line = nested_project_hooks_catch_up._report_line

    def finish_after_the_line(session_id: str, checkout: pathlib.Path, is_finished: bool) -> str:
        line = original_report_line(session_id, checkout, is_finished)
        done_path.parent.mkdir(parents=True, exist_ok=True)
        done_path.write_text("", encoding="utf-8")
        return line

    monkeypatch.setattr(nested_project_hooks_catch_up, "_spawn_runner", lambda *_: None)
    monkeypatch.setattr(nested_project_hooks_catch_up, "_wait_for_done", lambda *_: None)
    monkeypatch.setattr(nested_project_hooks_catch_up, "_report_line", finish_after_the_line)

    report = nested_project_hooks_catch_up.start_late_checkouts(session_directory, payload)

    assert "still running" in report.context
    assert beta_checkout not in report.all_finished_checkouts


@pytest.mark.parametrize(
    ("payload", "is_claimed", "is_expected_late"),
    [
        ({"session_id": "session-claim"}, True, True),
        ({"session_id": "session-claim"}, False, False),
        ({}, False, False),
    ],
)
def test_should_tell_whether_a_checkout_was_attached_late(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    payload: dict[str, object],
    is_claimed: bool,
    is_expected_late: bool,
) -> None:
    _use_home(tmp_path, monkeypatch)
    if is_claimed:
        state_directory = nested_project_hooks_catch_up.session_state_directory("session-claim")
        state_directory.mkdir(parents=True)
        (state_directory / "alpha.claimed").write_text("1", encoding="utf-8")

    assert (
        nested_project_hooks_catch_up.is_late_attached(payload, tmp_path / "alpha")
        is is_expected_late
    )


def test_should_write_log_and_done_when_catch_up_runner_hits_unexpected_error(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use_home(tmp_path, monkeypatch)
    session_directory = tmp_path / "session"
    beta_checkout = _make_quiet_checkout(session_directory, "beta")
    payload = {"session_id": "session-runner-crash", "hook_event_name": "PreToolUse"}

    def crash_start_hooks(*_all_args: object) -> list[object]:
        raise RuntimeError("runner crashed unexpectedly")

    monkeypatch.setattr(nested_project_hooks_catch_up, "_start_hooks", crash_start_hooks)

    nested_project_hooks_catch_up.run_catch_up(
        session_directory, "session-runner-crash", beta_checkout, False
    )

    state_directory = nested_project_hooks_catch_up.session_state_directory("session-runner-crash")
    assert nested_project_hooks_catch_up.is_started(payload, beta_checkout)
    assert "runner crashed unexpectedly" in (state_directory / "beta.log").read_text(
        encoding="utf-8"
    )
