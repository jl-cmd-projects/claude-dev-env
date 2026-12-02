from hooks_constants import chat_note_reminder_constants as constants


def test_label_pattern_matches_a_label_at_the_start_only() -> None:
    assert constants.ALLOWED_LABEL_PATTERN.match("Milestone: step 2 is finished.")
    assert constants.ALLOWED_LABEL_PATTERN.match(
        "**Changed course:** the rename needs its callers."
    )
    assert constants.ALLOWED_LABEL_PATTERN.match("The next milestone is the fix.") is None
    assert constants.ALLOWED_LABEL_PATTERN.match("Milestones so far: two.") is None
    assert constants.ALLOWED_LABEL_PATTERN.match("Blocked by the linter, retrying.") is None
    assert constants.ALLOWED_LABEL_PATTERN.match("**Milestone**: step 2 is finished.")
    assert constants.ALLOWED_LABEL_PATTERN.match("__Milestone:__ step 2 is finished.")
    assert constants.ALLOWED_LABEL_PATTERN.match("_Blocked:_ the push needs a login.")
    assert constants.ALLOWED_LABEL_PATTERN.match("Milestone 2: the clone is ready.")


def test_every_allowed_label_matches_its_own_pattern() -> None:
    assert all(
        constants.ALLOWED_LABEL_PATTERN.match(f"{each_label}: text")
        for each_label in constants.ALL_ALLOWED_LABELS
    )


def test_lookback_covers_one_line_end() -> None:
    assert constants.LINE_END_LOOKBACK_BYTES == len(constants.TRANSCRIPT_LINE_END)


def test_reminder_template_takes_the_quote_and_the_labels() -> None:
    reminder = constants.REMINDER_TEMPLATE.format(quote="Now the fix:", labels="`Blocked:`")

    assert '"Now the fix:"' in reminder
    assert "`Blocked:`" in reminder
