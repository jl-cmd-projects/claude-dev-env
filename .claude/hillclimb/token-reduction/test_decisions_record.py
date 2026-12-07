"""Check that ``decisions.md`` gives a ship or drop decision for every intervention hypothesis and agrees with ``comparisons.md``.

Each hypothesis section of the record names its arm, its decision, and the
``comparisons.md`` sections it cites, each with the verdict and pooled
reduction factor it states. The check reports a problem when:

- a required hypothesis has no section, or has two;
- a section lacks its arm, decision or primary section line;
- a decision is neither ship nor drop;
- the primary section's heading does not end with the section's arm;
- a cited heading is missing from ``comparisons.md``;
- a stated verdict or pooled reduction factor differs from the cited section;
- a ship decision cites a primary section whose verdict is not ship-eligible;
- a drop decision cites a ship-eligible primary section with no drop reason.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

EVAL_ROOT = Path(__file__).resolve().parent
DECISIONS_PATH = EVAL_ROOT / "decisions.md"
COMPARISONS_PATH = EVAL_ROOT / "comparisons.md"

ALL_REQUIRED_HYPOTHESES = (
    "Tool-schema pruning",
    "MCP connector gating",
    "Combined tool-schema pruning and connector gating",
    "Context compaction",
    "Request-count compression",
    "Output-hygiene instructions",
    "Lean static prefix",
)
SHIP_DECISION = "ship"
DROP_DECISION = "drop"
SHIP_ELIGIBLE_VERDICT = "ship-eligible"
SECTION_HEADING_PREFIX = "## "
HYPOTHESIS_LABEL = "Hypothesis: "
HYPOTHESIS_HEADING_PREFIX = f"{SECTION_HEADING_PREFIX}{HYPOTHESIS_LABEL}"
SECTION_SPLIT_PATTERN = re.compile(r"^(?=## )", re.MULTILINE)
POOLED_ROW_LABEL = "all tasks"
REDUCTION_FACTOR_COLUMN = "reduction factor"
OPENING_LINE_COUNT = 5

ARM_LINE_PATTERN = re.compile(r"^- Arm: `(?P<arm>[^`]+)`")
DECISION_LINE_PATTERN = re.compile(r"^- Decision: \*\*(?P<decision>[a-z]+)\*\*")
CITED_LINE_PATTERN = re.compile(
    r"^- (?P<role>Primary section|Also cited): `(?P<heading>[^`]+)`, verdict \*\*(?P<verdict>[a-z-]+)\*\*, "
    r"pooled reduction factor (?P<factor>\d+\.\d+x)"
)
DROP_REASON_LINE_PATTERN = re.compile(r"^- Drop reason: (?P<reason>\S.*)$")
VERDICT_LINE_PATTERN = re.compile(r"^Verdict: \*\*(?P<verdict>[a-z-]+)\*\*$")
PRIMARY_ROLE = "Primary section"


@dataclass(frozen=True)
class CitedSection:
    heading: str
    verdict: str
    factor: str


@dataclass
class DecisionRow:
    hypothesis: str
    arm: str | None = None
    decision: str | None = None
    primary: CitedSection | None = None
    all_also_cited: list[CitedSection] = field(default_factory=list)
    drop_reason: str | None = None


def _split_sections(markdown_text: str) -> list[tuple[str, list[str]]]:
    all_chunks = SECTION_SPLIT_PATTERN.split(markdown_text)
    all_heading_chunks = [
        each_chunk.partition("\n")
        for each_chunk in all_chunks
        if each_chunk.startswith(SECTION_HEADING_PREFIX)
    ]
    return [
        (heading_line[len(SECTION_HEADING_PREFIX) :].strip(), body_text.splitlines())
        for heading_line, _, body_text in all_heading_chunks
    ]


def _table_cells(table_line: str) -> list[str]:
    return [each_cell.strip() for each_cell in table_line.strip().strip("|").split("|")]


def _section_verdict(all_body_lines: list[str]) -> str:
    all_verdicts = [
        verdict_match["verdict"]
        for each_line in all_body_lines
        if (verdict_match := VERDICT_LINE_PATTERN.match(each_line))
    ]
    return all_verdicts[-1] if all_verdicts else ""


def _pooled_reduction_factor(all_body_lines: list[str]) -> str:
    all_table_rows = [
        _table_cells(each_line) for each_line in all_body_lines if each_line.startswith("|")
    ]
    header_row = next(
        (each_row for each_row in all_table_rows if REDUCTION_FACTOR_COLUMN in each_row),
        None,
    )
    pooled_row = next(
        (each_row for each_row in all_table_rows if each_row[0] == POOLED_ROW_LABEL),
        None,
    )
    if header_row is None or pooled_row is None:
        return ""
    return pooled_row[header_row.index(REDUCTION_FACTOR_COLUMN)]


def read_comparison_sections(comparisons_text: str) -> dict[str, CitedSection]:
    """Map each comparisons.md heading to its verdict and its pooled reduction factor."""
    return {
        each_heading: CitedSection(
            each_heading,
            _section_verdict(all_body_lines),
            _pooled_reduction_factor(all_body_lines),
        )
        for each_heading, all_body_lines in _split_sections(comparisons_text)
    }


def _read_decision_line(row: DecisionRow, line: str) -> None:
    arm_match = ARM_LINE_PATTERN.match(line)
    if arm_match:
        row.arm = arm_match["arm"]
        return
    decision_match = DECISION_LINE_PATTERN.match(line)
    if decision_match:
        row.decision = decision_match["decision"]
        return
    reason_match = DROP_REASON_LINE_PATTERN.match(line)
    if reason_match:
        row.drop_reason = reason_match["reason"]
        return
    cited_match = CITED_LINE_PATTERN.match(line)
    if not cited_match:
        return
    cited = CitedSection(cited_match["heading"], cited_match["verdict"], cited_match["factor"])
    if cited_match["role"] == PRIMARY_ROLE:
        row.primary = cited
        return
    row.all_also_cited.append(cited)


def _decision_row(hypothesis: str, all_body_lines: list[str]) -> DecisionRow:
    row = DecisionRow(hypothesis=hypothesis)
    for each_line in all_body_lines:
        _read_decision_line(row, each_line)
    return row


def read_decision_rows(decisions_text: str) -> list[DecisionRow]:
    """Read every ``## Hypothesis:`` section of decisions.md into a row."""
    return [
        _decision_row(each_heading[len(HYPOTHESIS_LABEL) :].strip(), all_body_lines)
        for each_heading, all_body_lines in _split_sections(decisions_text)
        if each_heading.startswith(HYPOTHESIS_LABEL)
    ]


def _cited_section_problems(
    hypothesis: str, cited: CitedSection, section_by_heading: dict[str, CitedSection]
) -> list[str]:
    comparison = section_by_heading.get(cited.heading)
    if comparison is None:
        return [f"{hypothesis}: cited heading not in comparisons.md: {cited.heading}"]
    all_problems: list[str] = []
    if cited.verdict != comparison.verdict:
        all_problems.append(
            f"{hypothesis}: states verdict {cited.verdict} for {cited.heading}, comparisons.md says {comparison.verdict}"
        )
    if cited.factor != comparison.factor:
        all_problems.append(
            f"{hypothesis}: states factor {cited.factor} for {cited.heading}, comparisons.md says {comparison.factor}"
        )
    return all_problems


def _row_problems(
    row: DecisionRow, section_by_heading: dict[str, CitedSection]
) -> list[str]:
    if row.arm is None or row.decision is None or row.primary is None:
        return [
            f"{row.hypothesis}: needs an Arm, a Decision and a Primary section line"
        ]
    all_problems: list[str] = []
    if row.decision not in (SHIP_DECISION, DROP_DECISION):
        all_problems.append(
            f"{row.hypothesis}: decision {row.decision} is neither ship nor drop"
        )
    if not row.primary.heading.endswith(f" versus {row.arm}"):
        all_problems.append(
            f"{row.hypothesis}: primary section {row.primary.heading} does not judge arm {row.arm}"
        )
    for each_cited in [row.primary, *row.all_also_cited]:
        all_problems.extend(
            _cited_section_problems(row.hypothesis, each_cited, section_by_heading)
        )
    primary_comparison = section_by_heading.get(row.primary.heading)
    if primary_comparison is None:
        return all_problems
    is_primary_ship_eligible = primary_comparison.verdict == SHIP_ELIGIBLE_VERDICT
    if row.decision == SHIP_DECISION and not is_primary_ship_eligible:
        all_problems.append(
            f"{row.hypothesis}: ship decision on primary verdict {primary_comparison.verdict}"
        )
    if (
        row.decision == DROP_DECISION
        and is_primary_ship_eligible
        and row.drop_reason is None
    ):
        all_problems.append(
            f"{row.hypothesis}: drop decision on a ship-eligible primary section with no drop reason"
        )
    return all_problems


def find_record_problems(
    decisions_text: str,
    comparisons_text: str,
    all_required_hypotheses: tuple[str, ...] = ALL_REQUIRED_HYPOTHESES,
) -> list[str]:
    """Return every disagreement between decisions.md and comparisons.md, empty when they agree."""
    section_by_heading = read_comparison_sections(comparisons_text)
    all_rows = read_decision_rows(decisions_text)
    all_hypotheses = [each_row.hypothesis for each_row in all_rows]
    row_count_by_hypothesis = {
        each_required: all_hypotheses.count(each_required)
        for each_required in all_required_hypotheses
    }
    all_problems = [
        f"{each_required}: no decision section"
        if row_count == 0
        else f"{each_required}: {row_count} decision sections"
        for each_required, row_count in row_count_by_hypothesis.items()
        if row_count != 1
    ]
    for each_row in all_rows:
        all_problems.extend(_row_problems(each_row, section_by_heading))
    return all_problems


def _committed_decisions_text() -> str:
    return DECISIONS_PATH.read_text(encoding="utf-8")


def _committed_comparisons_text() -> str:
    return COMPARISONS_PATH.read_text(encoding="utf-8")


def _section_bounds(markdown_text: str, heading_line: str) -> tuple[int, int]:
    section_start = markdown_text.index(f"{heading_line}\n")
    next_heading = markdown_text.find(
        f"\n{SECTION_HEADING_PREFIX}", section_start + len(heading_line)
    )
    section_end = len(markdown_text) if next_heading == -1 else next_heading + 1
    return section_start, section_end


def _hypothesis_bounds(decisions_text: str, hypothesis: str) -> tuple[int, int]:
    return _section_bounds(decisions_text, f"{HYPOTHESIS_HEADING_PREFIX}{hypothesis}")


def _replace_in_section(
    markdown_text: str, heading_line: str, old_text: str, new_text: str
) -> str:
    section_start, section_end = _section_bounds(markdown_text, heading_line)
    section_text = markdown_text[section_start:section_end]
    assert old_text in section_text, f"{old_text!r} not in the {heading_line} section"
    return (
        markdown_text[:section_start]
        + section_text.replace(old_text, new_text)
        + markdown_text[section_end:]
    )


def _replace_in_hypothesis(
    decisions_text: str, hypothesis: str, old_text: str, new_text: str
) -> str:
    return _replace_in_section(
        decisions_text, f"{HYPOTHESIS_HEADING_PREFIX}{hypothesis}", old_text, new_text
    )


def _remove_hypothesis(decisions_text: str, hypothesis: str) -> str:
    section_start, section_end = _hypothesis_bounds(decisions_text, hypothesis)
    return decisions_text[:section_start] + decisions_text[section_end:]


def test_committed_record_agrees_with_comparisons() -> None:
    assert (
        find_record_problems(_committed_decisions_text(), _committed_comparisons_text())
        == []
    )


def test_committed_record_opens_by_citing_comparisons_and_the_preregistered_rule() -> (
    None
):
    opening_text = " ".join(
        _committed_decisions_text().splitlines()[:OPENING_LINE_COUNT]
    )
    assert "comparisons.md" in opening_text
    assert "pre-registered" in opening_text


def test_every_required_hypothesis_has_exactly_one_committed_row() -> None:
    all_hypotheses = [
        each_row.hypothesis
        for each_row in read_decision_rows(_committed_decisions_text())
    ]
    assert sorted(all_hypotheses) == sorted(ALL_REQUIRED_HYPOTHESES)


def test_a_broken_primary_heading_is_reported() -> None:
    broken_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Tool-schema pruning",
        "baseline-s1 versus reduced-tool-schema-s1`",
        "baseline-s1 versus reduced-tool-schema-s9`",
    )
    all_problems = find_record_problems(broken_text, _committed_comparisons_text())
    assert (
        "Tool-schema pruning: cited heading not in comparisons.md: claude-code: baseline-s1 versus reduced-tool-schema-s9"
        in all_problems
    )


def test_a_broken_also_cited_heading_is_reported() -> None:
    broken_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Request-count compression",
        "`claude-code: baseline-s1 versus batched-turns-s1`",
        "`claude-code: baseline-s1 versus batched-turn-s1`",
    )
    all_problems = find_record_problems(broken_text, _committed_comparisons_text())
    assert (
        "Request-count compression: cited heading not in comparisons.md: claude-code: baseline-s1 versus batched-turn-s1"
        in all_problems
    )


def test_a_ship_decision_on_a_primary_that_is_not_ship_eligible_is_reported() -> None:
    broken_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Tool-schema pruning",
        "- Decision: **drop**",
        "- Decision: **ship**",
    )
    all_problems = find_record_problems(broken_text, _committed_comparisons_text())
    assert all_problems == [
        "Tool-schema pruning: ship decision on primary verdict no-effect"
    ]


def test_a_drop_decision_on_a_ship_eligible_primary_needs_a_reason() -> None:
    dropped_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Lean static prefix",
        "- Decision: **ship**",
        "- Decision: **drop**",
    )
    all_problems = find_record_problems(dropped_text, _committed_comparisons_text())
    assert all_problems == [
        "Lean static prefix: drop decision on a ship-eligible primary section with no drop reason"
    ]
    reasoned_text = _replace_in_hypothesis(
        dropped_text,
        "Lean static prefix",
        "- Decision: **drop**",
        "- Decision: **drop**\n- Drop reason: a stated reason",
    )
    assert find_record_problems(reasoned_text, _committed_comparisons_text()) == []


def test_a_missing_hypothesis_is_reported() -> None:
    shortened_text = _remove_hypothesis(
        _committed_decisions_text(), "Context compaction"
    )
    all_problems = find_record_problems(shortened_text, _committed_comparisons_text())
    assert all_problems == ["Context compaction: no decision section"]


def test_a_duplicated_hypothesis_is_reported() -> None:
    decisions_text = _committed_decisions_text()
    section_start, section_end = _hypothesis_bounds(
        decisions_text, "Context compaction"
    )
    duplicated_text = decisions_text + "\n" + decisions_text[section_start:section_end]
    all_problems = find_record_problems(duplicated_text, _committed_comparisons_text())
    assert all_problems == ["Context compaction: 2 decision sections"]


def test_a_decision_that_is_neither_ship_nor_drop_is_reported() -> None:
    broken_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Context compaction",
        "- Decision: **drop**",
        "- Decision: **defer**",
    )
    all_problems = find_record_problems(broken_text, _committed_comparisons_text())
    assert all_problems == [
        "Context compaction: decision defer is neither ship nor drop"
    ]


def test_a_row_without_its_decision_line_is_reported() -> None:
    broken_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Context compaction",
        "- Decision: **drop**",
        "- Choice: drop",
    )
    all_problems = find_record_problems(broken_text, _committed_comparisons_text())
    assert all_problems == [
        "Context compaction: needs an Arm, a Decision and a Primary section line"
    ]


def test_a_stated_verdict_that_contradicts_the_cited_section_is_reported() -> None:
    broken_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Output-hygiene instructions",
        "lean-prefix-s1 versus output-hygiene-s1`, verdict **no-effect**",
        "lean-prefix-s1 versus output-hygiene-s1`, verdict **ship-eligible**",
    )
    all_problems = find_record_problems(broken_text, _committed_comparisons_text())
    assert all_problems == [
        "Output-hygiene instructions: states verdict ship-eligible for "
        "claude-code: lean-prefix-s1 versus output-hygiene-s1, comparisons.md says no-effect"
    ]


def test_a_stated_factor_that_differs_from_the_cited_section_is_reported() -> None:
    broken_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Combined tool-schema pruning and connector gating",
        "pooled reduction factor 7.36x",
        "pooled reduction factor 9.36x",
    )
    all_problems = find_record_problems(broken_text, _committed_comparisons_text())
    assert all_problems == [
        "Combined tool-schema pruning and connector gating: states factor 9.36x for "
        "claude-code: baseline-s1 versus reduced-tools-no-mcp-s1, comparisons.md says 7.36x"
    ]


def test_a_primary_section_for_another_arm_is_reported() -> None:
    broken_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Context compaction",
        "- Arm: `tool-output-compaction-s1`",
        "- Arm: `output-hygiene-s1`",
    )
    all_problems = find_record_problems(broken_text, _committed_comparisons_text())
    assert all_problems == [
        "Context compaction: primary section claude-code: lean-prefix-s1 versus tool-output-compaction-s1 "
        "does not judge arm output-hygiene-s1"
    ]


def test_a_changed_comparison_verdict_turns_a_ship_row_red() -> None:
    changed_comparisons = _replace_in_section(
        _committed_comparisons_text(),
        "## claude-code: baseline-s1 versus lean-prefix-s1",
        "Verdict: **ship-eligible**",
        "Verdict: **no-effect**",
    )
    all_problems = find_record_problems(
        _committed_decisions_text(), changed_comparisons
    )
    assert all_problems == [
        "Lean static prefix: states verdict ship-eligible for "
        "claude-code: baseline-s1 versus lean-prefix-s1, comparisons.md says no-effect",
        "Lean static prefix: ship decision on primary verdict no-effect",
    ]
