"""Behavior of the terminal screen the session-strip drive reads."""

from __future__ import annotations

from terminal_screen import TerminalScreen


def test_cursor_moves_and_erases_should_leave_what_a_person_sees() -> None:
    screen = TerminalScreen(3, 20)
    screen.feed("old text\x1b[1;1Hnew\x1b[K\r\n\x1b[2Cindented")
    assert screen.lines() == ["new", "  indented", ""]


def test_wide_character_should_keep_later_columns_in_place() -> None:
    screen = TerminalScreen(1, 20)
    screen.feed("✅ ok\x1b[1;4HOK")
    assert screen.text() == "✅ OK"


def test_output_past_the_last_row_should_scroll() -> None:
    screen = TerminalScreen(2, 10)
    screen.feed("one\r\ntwo\r\nthree")
    assert screen.lines() == ["two", "three"]


def test_clearing_the_screen_should_remove_every_row() -> None:
    screen = TerminalScreen(2, 10)
    screen.feed("one\r\ntwo\x1b[2J\x1b]0;title\x07")
    assert screen.lines() == ["", ""]
