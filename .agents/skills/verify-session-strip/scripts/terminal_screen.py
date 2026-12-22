"""A small VT screen that turns a terminal byte stream into the lines a person sees."""

from __future__ import annotations

import unicodedata

from verify_session_strip_constants.config import constants


class TerminalScreen:
    """Feed a terminal stream in, then read the visible lines or the whole text."""

    def __init__(self, row_count: int, column_count: int) -> None:
        """Start with a blank screen and the cursor at the top left."""
        self.row_count = row_count
        self.column_count = column_count
        self.all_rows = [self._blank_row() for _ in range(row_count)]
        self.row = 0
        self.column = 0

    def feed(self, stream_text: str) -> None:
        """Apply text and control sequences to the screen.

        Args:
            stream_text: Terminal output that ends on a whole control sequence.
        """
        position = 0
        for each_match in constants.CONTROL_SEQUENCE_PATTERN.finditer(stream_text):
            self._write(stream_text[position : each_match.start()])
            if each_match.group("final"):
                self._control(each_match.group("parameters"), each_match.group("final"))
            position = each_match.end()
        self._write(stream_text[position:])

    def lines(self) -> list[str]:
        """Return the visible rows with trailing blanks removed.

        Returns:
            One string for each row, top first.
        """
        return ["".join(each_row).rstrip() for each_row in self.all_rows]

    def text(self) -> str:
        """Return the whole screen as one string.

        Returns:
            The rows joined by line breaks.
        """
        return constants.SCREEN_LINE_SEPARATOR.join(self.lines())

    def _blank_row(self) -> list[str]:
        return [" "] * self.column_count

    def _line_feed(self) -> None:
        if self.row < self.row_count - 1:
            self.row += 1
            return
        self.all_rows = [*self.all_rows[1:], self._blank_row()]

    def _write(self, plain_text: str) -> None:
        for each_character in plain_text:
            if each_character == "\r":
                self.column = 0
            elif each_character == "\n":
                self._line_feed()
            elif each_character == "\b":
                self.column = max(0, self.column - 1)
            elif each_character >= " ":
                self._put(each_character)

    def _put(self, character: str) -> None:
        if unicodedata.category(character) == constants.NONSPACING_CATEGORY:
            return
        is_wide = (
            unicodedata.east_asian_width(character) in constants.ALL_WIDE_WIDTH_CLASSES
        )
        width = constants.WIDE_CHARACTER_COLUMNS if is_wide else 1
        if self.column + width > self.column_count:
            self.column = 0
            self._line_feed()
        self.all_rows[self.row][self.column] = character
        if is_wide:
            self.all_rows[self.row][self.column + 1] = ""
        self.column += width

    def _control(self, parameters: str, final: str) -> None:
        if parameters.startswith(constants.ALL_PRIVATE_PARAMETER_MARKS):
            return
        all_numbers = [
            int(each_part) if each_part.isdigit() else 0
            for each_part in parameters.split(";")
        ]
        if final == "K":
            self._erase_line(all_numbers[0])
        elif final == "J":
            self._erase_display(all_numbers[0])
        elif final == "X":
            self._erase(self.row, self.column, self.column + (all_numbers[0] or 1))
        else:
            self._move_cursor(all_numbers, final)

    def _move_cursor(self, all_numbers: list[int], final: str) -> None:
        step = all_numbers[0] or 1
        if final in ("H", "f"):
            column_number = all_numbers[1] if len(all_numbers) > 1 else 1
            self._move(step - 1, (column_number or 1) - 1)
        elif final in constants.ALL_CURSOR_DIRECTIONS:
            row_delta, column_delta = constants.ALL_CURSOR_DIRECTIONS[final]
            self._move(self.row + row_delta * step, self.column + column_delta * step)
        elif final == "G":
            self._move(self.row, step - 1)
        elif final == "d":
            self._move(step - 1, self.column)

    def _move(self, row: int, column: int) -> None:
        self.row = min(max(row, 0), self.row_count - 1)
        self.column = min(max(column, 0), self.column_count - 1)

    def _erase(self, row: int, start: int, end: int) -> None:
        for each_column in range(start, min(end, self.column_count)):
            self.all_rows[row][each_column] = " "

    def _erase_line(self, mode: int) -> None:
        start = self.column if mode == 0 else 0
        end = self.column + 1 if mode == 1 else self.column_count
        self._erase(self.row, start, end)

    def _erase_display(self, mode: int) -> None:
        if mode > 1:
            self.all_rows = [self._blank_row() for _ in range(self.row_count)]
            return
        self._erase_line(mode)
        all_other_rows = (
            range(self.row + 1, self.row_count) if mode == 0 else range(self.row)
        )
        for each_row in all_other_rows:
            self._erase(each_row, 0, self.column_count)
