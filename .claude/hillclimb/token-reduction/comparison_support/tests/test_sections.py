"""Check how comparisons.md splits into keyed sections and joins back."""

from __future__ import annotations

import pytest

from comparison_support.sections import (
    SectionKey,
    SectionRunFatal,
    compose_sections,
    drift_diff,
    parse_sections,
    section_heading,
)

FIRST_KEY = SectionKey("h", "base", "treat")
SECOND_KEY = SectionKey("h", "base", "other")


def _section(key: SectionKey, body: str) -> str:
    return f"{section_heading(key)}\n\n{body}\n"


def test_compose_sorts_sections_and_parse_reads_them_back() -> None:
    all_sections = {FIRST_KEY: _section(FIRST_KEY, "one"), SECOND_KEY: _section(SECOND_KEY, "two")}
    composed = compose_sections(all_sections)
    assert composed == (
        "# Arm comparisons\n\n## h: base versus other\n\ntwo\n\n## h: base versus treat\n\none\n"
    )
    assert parse_sections(composed) == all_sections


def test_empty_file_has_no_sections() -> None:
    assert parse_sections("") == {}


def test_compose_of_no_sections_is_the_title_only() -> None:
    assert compose_sections({}) == "# Arm comparisons\n"


def test_unrecognized_heading_is_refused() -> None:
    with pytest.raises(SectionRunFatal, match="comparisons.md:3: heading"):
        parse_sections("# Arm comparisons\n\n## something else\n")


def test_repeated_key_is_refused() -> None:
    repeated = "# Arm comparisons\n\n## h: base versus treat\n\n## h: base versus treat\n"
    with pytest.raises(SectionRunFatal, match="comparisons.md:5: repeats"):
        parse_sections(repeated)


def test_drift_diff_labels_both_sides_and_splits_on_newline_only() -> None:
    diff_text = drift_diff("# Arm comparisons\nold\rline\n", "# Arm comparisons\nnew\n")
    assert diff_text.startswith("--- comparisons.md\n+++ regenerated\n")
    assert "-old\rline\n" in diff_text
    assert "+new\n" in diff_text


def test_drift_diff_of_identical_text_is_empty() -> None:
    assert drift_diff("same\n", "same\n") == ""


def test_parse_drops_the_ladder_summary_and_compose_appends_it_last() -> None:
    all_sections = {FIRST_KEY: _section(FIRST_KEY, "one")}
    summary_text = "## Ladder summary\n\nsummary\n"
    composed = compose_sections(all_sections, summary_text)
    assert composed == "# Arm comparisons\n\n## h: base versus treat\n\none\n\n## Ladder summary\n\nsummary\n"
    assert parse_sections(composed) == all_sections
