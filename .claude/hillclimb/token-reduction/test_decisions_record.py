"""Check that ``decisions.md`` gives a ship or drop decision for each of the seven Claude Code intervention hypotheses and agrees with ``comparisons.md``.

Each hypothesis section of the record names its arm, its decision, and the
``comparisons.md`` sections it cites, each with the verdict and pooled
reduction factor it states. The check reports a problem when:

- a required hypothesis has no section, or has two;
- a section names a hypothesis the record need not decide;
- a ``##`` heading (a space or tab after it, up to three spaces before it) is
  neither a hypothesis nor one of the two note sections, or a setext heading
  (a paragraph line underlined with ``-`` or ``=``) appears;
- a line leaves a bold or code span open, as a span wrapped onto the next
  line does;
- a section names another arm than the one that tests its hypothesis;
- a section lacks its arm, decision or primary section line;
- a line does not match its field's exact format when it opens with a field
  label (after any bullet, number, heading, quote or bold marker, in any letter case,
  with an optional note in parentheses before its colon), or when it holds
  a bold span that contains a verdict name or a code span that contains
  `` versus ``;
- a Drop reason line holds a bold span that contains a verdict name or a code
  span that contains `` versus ``;
- a line in the opening lines or a note section holds a bold span whose first
  word is a ship or drop form or that contains a verdict name, or a code span
  that contains `` versus ``, or a note section appears twice;
- a Decision line's note after the bold decision holds a word that starts
  with ship or drop, or any asterisk, underscore or backtick;
- a line in a hypothesis section, other than the Decision line and the exact
  cited lines, holds a bold span whose first word is ship or drop, or their
  -s, -ped or -ping form;
- an Arm, Decision, Primary section or Drop reason line appears twice, or
  one Also cited line appears twice;
- a decision is neither ship nor drop;
- the arm has no claude-code comparison pair among the arms with trials;
- the primary section is not the arm against its ``reference_arm`` when
  ``arms.json`` names one, else against the baseline of its harness and step,
  both read with the ``comparison_support.ladder`` loaders;
- a cited heading is missing from ``comparisons.md``;
- a stated verdict or pooled reduction factor differs from the cited section;
- a ship decision cites a primary section whose verdict is not ship-eligible;
- a drop decision cites a ship-eligible primary section with no drop reason;
- a ship decision carries a drop reason.

Bold means ``**text**``, ``__text__`` at word edges, or a ``<b>`` or
``<strong>`` element with any attributes and inner tags. A code span is a run
of backticks closed by the same run. Code inside bold counts as bold text,
bold marks inside code do not count, and punctuation and italics inside a
bold span are ignored. A thematic break (``***``, ``___``, ``---``) leaves no
span open. Lines inside fenced code blocks (backtick or tilde fences) are
skipped. The expected pairs come from the arms with trials, as
``compare_arms.py`` builds its required sections.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from comparison_support.config.constants import (
    BASELINE_TOO_WEAK_VERDICT,
    INFERIOR_SUCCESS_VERDICT,
    INSUFFICIENT_DATA_VERDICT,
    NO_EFFECT_VERDICT,
    SHIP_ELIGIBLE_VERDICT,
)
from token_table_support.records import load_trials
from comparison_support.ladder import (
    baseline_arm_of,
    load_ladder_steps,
    load_reference_arms,
)

EVAL_ROOT = Path(__file__).resolve().parent
DECISIONS_PATH = EVAL_ROOT / "decisions.md"
COMPARISONS_PATH = EVAL_ROOT / "comparisons.md"

ARM_BY_REQUIRED_HYPOTHESIS = {
    "Tool-schema pruning": "reduced-tool-schema-s1",
    "MCP connector gating": "no-mcp-servers-s1",
    "Combined tool-schema pruning and connector gating": "reduced-tools-no-mcp-s1",
    "Context compaction": "tool-output-compaction-s1",
    "Request-count compression": "batched-turns-s1",
    "Output-hygiene instructions": "output-hygiene-s1",
    "Lean static prefix": "lean-prefix-s1",
}
SHIP_DECISION = "ship"
DROP_DECISION = "drop"
SECTION_HEADING_PREFIX = "## "
RECORD_HARNESS = "claude-code"
HYPOTHESIS_LABEL = "Hypothesis: "
HYPOTHESIS_HEADING_PREFIX = f"{SECTION_HEADING_PREFIX}{HYPOTHESIS_LABEL}"
SECTION_SPLIT_PATTERN = re.compile(r"^(?= {0,3}##[ \t])", re.MULTILINE)
ATX_SECTION_MARKER = "##"
POOLED_ROW_LABEL = "all tasks"
REDUCTION_FACTOR_COLUMN = "reduction factor"
OPENING_LINE_COUNT = 5
ALL_NOTE_SECTION_HEADINGS = ("How to read a section", "Limits that apply to every decision")
PREAMBLE_LABEL = "Opening lines"

ARM_LINE_PATTERN = re.compile(r"^- Arm: `(?P<arm>[^`]+)`$")
DECISION_LINE_PATTERN = re.compile(
    r"^- Decision: \*\*(?P<decision>[a-z]+)\*\*(, (?![^*`_]*\b(?i:ship|drop))[^*`_]+)?$"
)
CITED_LINE_PATTERN = re.compile(
    r"^- (?P<role>Primary section|Also cited): `(?P<heading>[^`]+)`, verdict \*\*(?P<verdict>[a-z-]+)\*\*, "
    r"pooled reduction factor (?P<factor>\d+\.\d+x)$"
)
DROP_REASON_LINE_PATTERN = re.compile(r"^- Drop reason: (?P<reason>\S.*)$")
VERDICT_LINE_PATTERN = re.compile(r"^Verdict: \*\*(?P<verdict>[a-z-]+)\*\*$")
FIELD_LABEL_PATTERN = re.compile(
    r"^[\s>#*_+\-\d.()]*(arm|decision|primary section|also cited|drop reason)\s*(\([^)\n]*\))?\s*[*_]*\s*:",
    re.IGNORECASE,
)
BOLD_SPAN_PATTERN = re.compile(
    r"\*\*(?P<starred>[^*\n]+?)\*\*"
    r"|(?<![A-Za-z0-9_])__(?P<underscored>[^_\n]+?)__(?![A-Za-z0-9_])"
    r"|<(?P<tag>b|strong)(?:\s[^>\n]*)?>(?P<tagged>[^\n]+?)</(?P=tag)\s*>",
    re.IGNORECASE,
)
CODE_SPAN_PATTERN = re.compile(r"(?P<fence>`+)(?P<code>[^\n]+?)(?P=fence)")
FENCE_OPENER_PATTERN = re.compile(r"^ {0,3}(?P<fence>`{3,}|~{3,})(?P<info>.*)$")
MAXIMUM_BLOCK_INDENT = 3
ALL_CONTAINER_MARKERS = (">", "|")
LIST_ITEM_PATTERN = re.compile(r"^ {0,3}([-*+]|\d+[.)])([ \t]|$)")
ATX_HEADING_PATTERN = re.compile(r"^ {0,3}#{1,6}([ \t]|$)")
THEMATIC_BREAK_PATTERN = re.compile(r"^ {0,3}([-*_])( *\1){2,} *$")
BOLD_SPAN_NOISE_PATTERN = re.compile(r"[^a-z0-9-]+")
BOLD_DECISION_WORD_PATTERN = re.compile(r"^(ship|drop)(s|ped|ping)?\b")
OPEN_HTML_BOLD_PATTERN = re.compile(r"</?(b|strong)\b", re.IGNORECASE)
SETEXT_UNDERLINE_PATTERN = re.compile(r"^ {0,3}(-+|=+)\s*$")
HTML_TAG_PATTERN = re.compile(r"<[^>\n]*>")
CODE_PLACEHOLDER = "\x00"
OPEN_UNDERSCORE_BOLD_PATTERN = re.compile(r"(?<![A-Za-z0-9_])__|__(?![A-Za-z0-9_])")
ALL_VERDICT_NAMES = (
    INSUFFICIENT_DATA_VERDICT,
    BASELINE_TOO_WEAK_VERDICT,
    INFERIOR_SUCCESS_VERDICT,
    SHIP_ELIGIBLE_VERDICT,
    NO_EFFECT_VERDICT,
)
VERSUS_WORD = " versus "
PRIMARY_ROLE = "Primary section"
ARM_LABEL = "Arm"
DECISION_LABEL = "Decision"
DROP_REASON_LABEL = "Drop reason"
ALSO_CITED_LABEL = "Also cited"
ALL_STRICT_FIELD_PATTERNS = (
    ARM_LINE_PATTERN,
    DECISION_LINE_PATTERN,
    CITED_LINE_PATTERN,
    DROP_REASON_LINE_PATTERN,
)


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
    all_malformed_lines: list[str] = field(default_factory=list)
    all_repeated_labels: list[str] = field(default_factory=list)


def _indent_width(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _closes_fence(line: str, open_fence: str) -> bool:
    stripped_line = line.strip()
    return (
        _indent_width(line) <= MAXIMUM_BLOCK_INDENT
        and len(stripped_line) >= len(open_fence)
        and set(stripped_line) == {open_fence[0]}
    )


def _fence_opened_by(line: str) -> str:
    opener_match = FENCE_OPENER_PATTERN.match(line)
    if not opener_match:
        return ""
    if opener_match["fence"].startswith("`") and "`" in opener_match["info"]:
        return ""
    return opener_match["fence"]


def _strip_fenced_blocks(markdown_text: str) -> str:
    all_kept_lines: list[str] = []
    open_fence = ""
    for each_line in markdown_text.split("\n"):
        if open_fence:
            open_fence = "" if _closes_fence(each_line, open_fence) else open_fence
            all_kept_lines.append("")
            continue
        open_fence = _fence_opened_by(each_line)
        all_kept_lines.append("" if open_fence else each_line)
    return "\n".join(all_kept_lines)


def _split_sections(markdown_text: str) -> list[tuple[str, list[str]]]:
    all_chunks = SECTION_SPLIT_PATTERN.split(_strip_fenced_blocks(markdown_text))
    all_heading_chunks = [
        each_chunk.lstrip(" ").partition("\n")
        for each_chunk in all_chunks
        if each_chunk.lstrip(" ").startswith(ATX_SECTION_MARKER)
    ]
    return [
        (heading_line[len(ATX_SECTION_MARKER) :].strip(), body_text.splitlines())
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


def _code_as_plain_text(code_match: re.Match[str]) -> str:
    plain_code = code_match["code"].replace("*", "").replace("_", "")
    return f"{CODE_PLACEHOLDER}{plain_code}{CODE_PLACEHOLDER}"


def _bold_spans(line: str) -> list[str]:
    line_with_plain_code = CODE_SPAN_PATTERN.sub(_code_as_plain_text, line)
    return [
        BOLD_SPAN_NOISE_PATTERN.sub(
            " ",
            HTML_TAG_PATTERN.sub(
                "", each_match["starred"] or each_match["underscored"] or each_match["tagged"]
            ).lower(),
        ).strip()
        for each_match in BOLD_SPAN_PATTERN.finditer(line_with_plain_code)
    ]


def _leaves_a_span_open(line: str) -> bool:
    if THEMATIC_BREAK_PATTERN.match(line):
        return False
    line_without_code = CODE_SPAN_PATTERN.sub("", line)
    if "`" in line_without_code:
        return True
    line_without_bold = BOLD_SPAN_PATTERN.sub("", line_without_code)
    return (
        "**" in line_without_bold
        or bool(OPEN_UNDERSCORE_BOLD_PATTERN.search(line_without_bold))
        or bool(OPEN_HTML_BOLD_PATTERN.search(line_without_bold))
    )


def _code_spans(line: str) -> list[str]:
    return [each_match["code"] for each_match in CODE_SPAN_PATTERN.finditer(line)]


def _holds_a_bold_decision(line: str) -> bool:
    return any(BOLD_DECISION_WORD_PATTERN.match(each_span) for each_span in _bold_spans(line))


def _looks_like_a_citation(line: str) -> bool:
    if any(
        each_name in each_span
        for each_span in _bold_spans(line)
        for each_name in ALL_VERDICT_NAMES
    ):
        return True
    return any(VERSUS_WORD in each_code for each_code in _code_spans(line))


def _is_malformed_field_line(line: str) -> bool:
    if _leaves_a_span_open(line):
        return True
    if CITED_LINE_PATTERN.match(line):
        return False
    if _looks_like_a_citation(line):
        return True
    if _holds_a_bold_decision(line) and not DECISION_LINE_PATTERN.match(line):
        return True
    if not FIELD_LABEL_PATTERN.match(line):
        return False
    return not any(each_pattern.match(line) for each_pattern in ALL_STRICT_FIELD_PATTERNS)


def _note_repeat(row: DecisionRow, label: str, earlier_value: object) -> None:
    if earlier_value is not None:
        row.all_repeated_labels.append(label)


def _read_decision_line(row: DecisionRow, line: str) -> None:
    if _is_malformed_field_line(line):
        row.all_malformed_lines.append(line)
        return
    arm_match = ARM_LINE_PATTERN.match(line)
    if arm_match:
        _note_repeat(row, ARM_LABEL, row.arm)
        row.arm = arm_match["arm"]
        return
    decision_match = DECISION_LINE_PATTERN.match(line)
    if decision_match:
        _note_repeat(row, DECISION_LABEL, row.decision)
        row.decision = decision_match["decision"]
        return
    reason_match = DROP_REASON_LINE_PATTERN.match(line)
    if reason_match:
        _note_repeat(row, DROP_REASON_LABEL, row.drop_reason)
        row.drop_reason = reason_match["reason"]
        return
    cited_match = CITED_LINE_PATTERN.match(line)
    if not cited_match:
        return
    cited = CitedSection(cited_match["heading"], cited_match["verdict"], cited_match["factor"])
    if cited_match["role"] == PRIMARY_ROLE:
        _note_repeat(row, PRIMARY_ROLE, row.primary)
        row.primary = cited
        return
    if cited in row.all_also_cited:
        row.all_repeated_labels.append(ALSO_CITED_LABEL)
    row.all_also_cited.append(cited)


def _decision_row(hypothesis: str, all_body_lines: list[str]) -> DecisionRow:
    row = DecisionRow(hypothesis=hypothesis)
    for each_line in all_body_lines:
        _read_decision_line(row, each_line.rstrip())
    return row


def _preamble_lines(decisions_text: str) -> list[str]:
    unfenced_text = _strip_fenced_blocks(decisions_text)
    return SECTION_SPLIT_PATTERN.split(unfenced_text)[0].splitlines()


def read_note_problems(decisions_text: str) -> list[str]:
    """Report decision or verdict marks outside the hypothesis sections, and a note heading used twice."""
    all_note_sections = [
        (each_heading, all_body_lines)
        for each_heading, all_body_lines in _split_sections(decisions_text)
        if each_heading in ALL_NOTE_SECTION_HEADINGS
    ]
    all_located_lines = [(PREAMBLE_LABEL, each_line) for each_line in _preamble_lines(decisions_text)]
    all_located_lines.extend(
        (each_heading, each_line)
        for each_heading, all_body_lines in all_note_sections
        for each_line in all_body_lines
    )
    all_problems = [
        f"{each_location}: line outside a hypothesis section marks a decision or a verdict: {each_line}"
        for each_location, each_line in all_located_lines
        if _looks_like_a_citation(each_line)
        or _holds_a_bold_decision(each_line)
        or _leaves_a_span_open(each_line)
    ]
    all_note_headings = [each_heading for each_heading, _ in all_note_sections]
    all_problems.extend(
        f"{each_heading}: note section appears {all_note_headings.count(each_heading)} times"
        for each_heading in ALL_NOTE_SECTION_HEADINGS
        if all_note_headings.count(each_heading) > 1
    )
    return all_problems


def _ends_a_paragraph_run(line: str) -> bool:
    return not line.strip() or bool(ATX_HEADING_PATTERN.match(line))


def _paragraph_first_line(all_lines: list[str], last_index: int) -> str:
    first_index = last_index
    while first_index > 0 and not _ends_a_paragraph_run(all_lines[first_index - 1]):
        first_index -= 1
    return all_lines[first_index]


def _starts_a_container(line: str) -> bool:
    return bool(LIST_ITEM_PATTERN.match(line)) or line.lstrip().startswith(ALL_CONTAINER_MARKERS)


def _underlines_a_paragraph(all_lines: list[str], index: int) -> bool:
    if index == 0 or not SETEXT_UNDERLINE_PATTERN.match(all_lines[index]):
        return False
    if _ends_a_paragraph_run(all_lines[index - 1]):
        return False
    return not _starts_a_container(_paragraph_first_line(all_lines, index - 1))


def read_setext_headings(decisions_text: str) -> list[str]:
    """Return the text of every setext heading (a paragraph line underlined with - or =) in decisions.md."""
    all_lines = _strip_fenced_blocks(decisions_text).split("\n")
    return [
        all_lines[each_index - 1].strip()
        for each_index in range(1, len(all_lines))
        if _underlines_a_paragraph(all_lines, each_index)
    ]


def read_unknown_headings(decisions_text: str) -> list[str]:
    """Return every ``## `` heading of decisions.md that is neither a hypothesis nor a note section."""
    return [
        each_heading
        for each_heading, _ in _split_sections(decisions_text)
        if not each_heading.startswith(HYPOTHESIS_LABEL)
        and each_heading not in ALL_NOTE_SECTION_HEADINGS
    ]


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


def _trial_arm_names_by_harness(trials_root: Path) -> dict[str, set[str]]:
    arm_names_by_harness: dict[str, set[str]] = {}
    for each_trial in load_trials(trials_root):
        arm_names_by_harness.setdefault(each_trial.harness, set()).add(each_trial.arm)
    return arm_names_by_harness


def _compared_against(
    harness: str,
    arm: str,
    all_arm_names: set[str],
    step_by_arm: dict[tuple[str, str], int],
    reference_by_arm: dict[tuple[str, str], str],
) -> str | None:
    reference_arm = reference_by_arm.get((harness, arm))
    if reference_arm in all_arm_names:
        return reference_arm
    return baseline_arm_of(harness, arm, all_arm_names, step_by_arm)


def read_expected_primary_headings(arms_root: Path, trials_root: Path) -> dict[tuple[str, str], str]:
    """Map each ``(harness, arm)`` with trials to the heading of the pair it is judged by.

    The pair is the arm against its ``reference_arm`` when arms.json names one
    that has trials, else against the baseline of its own harness and ladder
    step, as ``compare_arms.required_section_keys`` builds the pairs: the
    ``comparison_support.ladder`` loaders read ``arms.json`` under
    ``arms_root``, and the arm names come from the trials under ``trials_root``.
    """
    step_by_arm = load_ladder_steps(arms_root)
    reference_by_arm = load_reference_arms(arms_root)
    return {
        (each_harness, each_arm): f"{each_harness}: {compared_against} versus {each_arm}"
        for each_harness, all_arm_names in _trial_arm_names_by_harness(trials_root).items()
        for each_arm in sorted(all_arm_names)
        if (
            compared_against := _compared_against(
                each_harness, each_arm, all_arm_names, step_by_arm, reference_by_arm
            )
        )
        is not None
    }


def _primary_pairing_problems(
    row: DecisionRow, expected_primary_by_arm: dict[tuple[str, str], str]
) -> list[str]:
    expected_heading = expected_primary_by_arm.get((RECORD_HARNESS, row.arm or ""))
    if expected_heading is None:
        return [f"{row.hypothesis}: arm {row.arm} has no claude-code comparison pair among the arms with trials"]
    if row.primary is not None and row.primary.heading != expected_heading:
        return [
            f"{row.hypothesis}: primary section {row.primary.heading} "
            f"is not the pair arms.json names {expected_heading}"
        ]
    return []


def _row_problems(
    row: DecisionRow,
    section_by_heading: dict[str, CitedSection],
    expected_primary_by_arm: dict[tuple[str, str], str],
) -> list[str]:
    all_problems = [
        f"{row.hypothesis}: malformed line: {each_line}"
        for each_line in row.all_malformed_lines
    ]
    all_problems.extend(
        f"{row.hypothesis}: repeated {each_label} line"
        for each_label in row.all_repeated_labels
    )
    if row.arm is None or row.decision is None or row.primary is None:
        all_problems.append(
            f"{row.hypothesis}: needs an Arm, a Decision and a Primary section line"
        )
        return all_problems
    if row.decision not in (SHIP_DECISION, DROP_DECISION):
        all_problems.append(
            f"{row.hypothesis}: decision {row.decision} is neither ship nor drop"
        )
    if row.decision == SHIP_DECISION and row.drop_reason is not None:
        all_problems.append(f"{row.hypothesis}: ship decision carries a drop reason")
    all_problems.extend(_primary_pairing_problems(row, expected_primary_by_arm))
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
    arms_root: Path,
    arm_by_required_hypothesis: dict[str, str] = ARM_BY_REQUIRED_HYPOTHESIS,
) -> list[str]:
    """Return every disagreement of decisions.md with comparisons.md and arms.json, empty when they agree."""
    section_by_heading = read_comparison_sections(comparisons_text)
    expected_primary_by_arm = read_expected_primary_headings(arms_root, EVAL_ROOT)
    all_rows = read_decision_rows(decisions_text)
    all_hypotheses = [each_row.hypothesis for each_row in all_rows]
    row_count_by_hypothesis = {
        each_required: all_hypotheses.count(each_required)
        for each_required in arm_by_required_hypothesis
    }
    all_problems = [
        f"{each_required}: no decision section"
        if row_count == 0
        else f"{each_required}: {row_count} decision sections"
        for each_required, row_count in row_count_by_hypothesis.items()
        if row_count != 1
    ]
    all_problems.extend(
        f"{each_heading}: a heading inside the record that is neither a hypothesis nor a note section"
        for each_heading in read_unknown_headings(decisions_text)
    )
    all_problems.extend(read_note_problems(decisions_text))
    all_problems.extend(
        f"{each_heading}: a setext heading inside the record"
        for each_heading in read_setext_headings(decisions_text)
    )
    all_problems.extend(
        f"{each_row.hypothesis}: not a hypothesis this record must decide"
        for each_row in all_rows
        if each_row.hypothesis not in arm_by_required_hypothesis
    )
    all_problems.extend(
        f"{each_row.hypothesis}: arm {each_row.arm} is not the arm "
        f"{arm_by_required_hypothesis[each_row.hypothesis]} that tests it"
        for each_row in all_rows
        if each_row.hypothesis in arm_by_required_hypothesis
        and each_row.arm is not None
        and each_row.arm != arm_by_required_hypothesis[each_row.hypothesis]
    )
    for each_row in all_rows:
        all_problems.extend(
            _row_problems(each_row, section_by_heading, expected_primary_by_arm)
        )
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


def _problems_against_committed_files(
    decisions_text: str, comparisons_text: str | None = None
) -> list[str]:
    return find_record_problems(
        decisions_text,
        _committed_comparisons_text() if comparisons_text is None else comparisons_text,
        EVAL_ROOT,
    )


def test_committed_record_agrees_with_comparisons_and_arms() -> None:
    assert _problems_against_committed_files(_committed_decisions_text()) == []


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
    assert sorted(all_hypotheses) == sorted(ARM_BY_REQUIRED_HYPOTHESIS)


def test_a_broken_primary_heading_is_reported() -> None:
    broken_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Tool-schema pruning",
        "baseline-s1 versus reduced-tool-schema-s1`",
        "baseline-s1 versus reduced-tool-schema-s9`",
    )
    all_problems = _problems_against_committed_files(broken_text)
    assert (
        "Tool-schema pruning: cited heading not in comparisons.md: "
        "claude-code: baseline-s1 versus reduced-tool-schema-s9" in all_problems
    )


def test_a_broken_also_cited_heading_is_reported() -> None:
    broken_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Request-count compression",
        "`claude-code: baseline-s1 versus batched-turns-s1`",
        "`claude-code: baseline-s1 versus batched-turn-s1`",
    )
    assert _problems_against_committed_files(broken_text) == [
        "Request-count compression: cited heading not in comparisons.md: "
        "claude-code: baseline-s1 versus batched-turn-s1"
    ]


def test_an_also_cited_line_with_a_drifted_format_is_reported() -> None:
    drifted_line = "- Also cited: `claude-code: baseline-s1 versus reduced-tools-no-mcp-s9`, pooled factor 9.99x"
    broken_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "MCP connector gating",
        "- Also cited: `claude-code: baseline-s1 versus reduced-tools-no-mcp-s1`, "
        "verdict **ship-eligible**, pooled reduction factor 7.36x",
        drifted_line,
    )
    assert _problems_against_committed_files(broken_text) == [
        f"MCP connector gating: malformed line: {drifted_line}"
    ]


@pytest.mark.parametrize(
    "drifted_line",
    [
        "* Also cited: `claude-code: baseline-s1 versus batched-turns-s1`, "
        "verdict **no-effect**, pooled reduction factor 12.36x",
        "- Also Cited: `claude-code: baseline-s1 versus batched-turns-s1`, "
        "verdict **no-effect**, pooled reduction factor 12.36x",
        "  - also cited: `claude-code: baseline-s1 versus batched-turns-s1`, "
        "verdict **no-effect**, pooled reduction factor 12.36x",
        "- Also cited: `claude-code: baseline-s1 versus batched-turns-s1`, "
        "verdict **ship-eligible**, pooled reduction factor 12.36x; `claude-code: nonexistent`",
        "- **Also cited:** `claude-code: baseline-s1 versus batched-turns-s1`, "
        "verdict **no-effect**, pooled reduction factor 99.99x",
        "1. Also cited: `claude-code: baseline-s1 versus batched-turns-s1`, "
        "verdict **no-effect**, pooled reduction factor 99.99x",
        "- Also cited (baseline pair): `claude-code: baseline-s1 versus batched-turns-s1`, "
        "verdict **no-effect**, pooled reduction factor 99.99x",
        "> - Also cited: `claude-code: baseline-s1 versus batched-turns-s1`, "
        "verdict **no-effect**, pooled reduction factor 99.99x",
        "- Also compared: `claude-code: baseline-s1 versus batched-turns-s1`, "
        "verdict **no-effect**, pooled reduction factor 99.99x",
        "- Secondary section: `claude-code: baseline-s1 versus batched-turns-s1`, "
        "verdict **no-effect**, pooled reduction factor 99.99x",
        "- See also `claude-code: baseline-s1 versus batched-turns-s1`",
        "- Secondary section: `baseline-s1 versus batched-turns-s1`, "
        "verdict ship-eligible, pooled reduction factor 99.99x",
        "- __Also cited:__ `claude-code: baseline-s1 versus batched-turns-s1`, "
        "verdict **no-effect**, pooled reduction factor 99.99x",
    ],
)
def test_a_cited_line_in_another_bullet_case_or_with_trailing_text_is_reported(
    drifted_line: str,
) -> None:
    broken_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Request-count compression",
        "- Also cited: `claude-code: baseline-s1 versus batched-turns-s1`, "
        "verdict **ship-eligible**, pooled reduction factor 12.36x",
        drifted_line,
    )
    assert _problems_against_committed_files(broken_text) == [
        f"Request-count compression: malformed line: {drifted_line}"
    ]


@pytest.mark.parametrize(
    ("anchor_line", "repeated_line", "label"),
    [
        (
            "- Primary section: `claude-code: baseline-s1 versus lean-prefix-s1`",
            "- Primary section: `claude-code: baseline-s1 versus lean-prefix-s1`, "
            "verdict **no-effect**, pooled reduction factor 99.99x",
            "Primary section",
        ),
        ("- Decision: **ship**", "- Decision: **drop**", "Decision"),
        ("- Arm: `lean-prefix-s1`", "- Arm: `lean-prefix-s1`", "Arm"),
        ("- Decision: **ship**", "- Drop reason: one\n- Drop reason: two", "Drop reason"),
    ],
)
def test_a_repeated_field_line_is_reported(
    anchor_line: str, repeated_line: str, label: str
) -> None:
    repeated_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Lean static prefix",
        anchor_line,
        f"{repeated_line}\n{anchor_line}",
    )
    all_problems = _problems_against_committed_files(repeated_text)
    assert f"Lean static prefix: repeated {label} line" in all_problems


@pytest.mark.parametrize(
    "second_decision_line",
    ["### Decision: **drop**", "(1) Decision: **drop**"],
)
def test_a_second_decision_as_a_heading_or_numbered_line_is_reported(
    second_decision_line: str,
) -> None:
    revised_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Lean static prefix",
        "- Decision: **ship**",
        f"- Decision: **ship**\n{second_decision_line}",
    )
    assert _problems_against_committed_files(revised_text) == [
        f"Lean static prefix: malformed line: {second_decision_line}"
    ]


def test_a_level_two_heading_inside_a_hypothesis_section_is_reported() -> None:
    revised_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Lean static prefix",
        "- Decision: **ship**",
        "- Decision: **ship**\n\n## Update after the cold run\n\n- Decision: **drop**",
    )
    assert _problems_against_committed_files(revised_text) == [
        "Update after the cold run: a heading inside the record that is neither a hypothesis nor a note section",
        "Lean static prefix: needs an Arm, a Decision and a Primary section line",
    ]


@pytest.mark.parametrize(
    "drifted_line",
    ["- arm: `output-hygiene-s1`", "- Arm (M3): `output-hygiene-s1`", "  - Drop reason: stale"],
)
def test_a_field_line_with_only_a_drifted_label_is_reported(drifted_line: str) -> None:
    revised_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Lean static prefix",
        "- Arm: `lean-prefix-s1`",
        f"- Arm: `lean-prefix-s1`\n{drifted_line}",
    )
    assert _problems_against_committed_files(revised_text) == [
        f"Lean static prefix: malformed line: {drifted_line}"
    ]


def test_a_decision_note_holding_a_plain_underscore_is_reported() -> None:
    revised_line = "- Decision: **ship**, behind prune_tools_and_mcp"
    revised_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "MCP connector gating",
        "- Decision: **ship**, as part of the combined change only",
        revised_line,
    )
    assert _problems_against_committed_files(revised_text) == [
        f"MCP connector gating: malformed line: {revised_line}",
        "MCP connector gating: needs an Arm, a Decision and a Primary section line",
    ]


def test_a_decision_note_holding_an_underscore_bold_verdict_is_reported() -> None:
    revised_line = "- Decision: **ship**, as part of the combined change only, alone it reads __no-effect__"
    revised_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "MCP connector gating",
        "- Decision: **ship**, as part of the combined change only",
        revised_line,
    )
    assert _problems_against_committed_files(revised_text) == [
        f"MCP connector gating: malformed line: {revised_line}",
        "MCP connector gating: needs an Arm, a Decision and a Primary section line",
    ]


@pytest.mark.parametrize(
    "second_decision_line",
    [
        "Updated decision after the cold run: **drop**.",
        "Updated decision after the cold run: __drop__.",
        "Status: **dropped** after the cold run.",
        "Updated decision after the cold run: **_drop_**.",
        "Updated decision after the cold run: **(drop)**.",
        'Updated decision after the cold run: **"drop"**.',
        "Updated decision after the cold run: **`drop`**.",
        "Updated decision after the cold run: <b>drop</b>.",
        "Updated decision after the cold run: **drop the lean prefix**.",
        "Updated decision after the cold run: **Drop.**",
        "Decision update: **drop**, after the cold run",
        "- New decision: **drop**",
        "- Decision: **ship**, later __drop__",
    ],
)
def test_a_bold_ship_or_drop_outside_the_decision_line_is_reported(
    second_decision_line: str,
) -> None:
    revised_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Lean static prefix",
        "Why: the verdict is ship-eligible.",
        f"{second_decision_line}\n\nWhy: the verdict is ship-eligible.",
    )
    assert f"Lean static prefix: malformed line: {second_decision_line}" in (
        _problems_against_committed_files(revised_text)
    )


def test_an_unbolded_second_decision_line_is_reported() -> None:
    revised_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Lean static prefix",
        "- Decision: **ship**",
        "- Decision: **ship**\n- Decision: drop",
    )
    assert _problems_against_committed_files(revised_text) == [
        "Lean static prefix: malformed line: - Decision: drop"
    ]


def test_a_bold_decision_appended_to_the_limits_section_is_reported() -> None:
    appended_line = "- Lean static prefix, after the cold run. Decision: **drop**"
    appended_text = _committed_decisions_text() + appended_line + "\n"
    assert _problems_against_committed_files(appended_text) == [
        "Limits that apply to every decision: line outside a hypothesis section marks a decision "
        f"or a verdict: {appended_line}"
    ]


def test_a_bold_verdict_in_the_opening_lines_is_reported() -> None:
    decisions_text = _committed_decisions_text()
    title_line = decisions_text.splitlines()[0]
    opening_line = "Lean static prefix reads **no-effect** after the cold run."
    revised_text = decisions_text.replace(title_line, f"{title_line}\n\n{opening_line}", 1)
    assert _problems_against_committed_files(revised_text) == [
        f"Opening lines: line outside a hypothesis section marks a decision or a verdict: {opening_line}"
    ]


def test_a_second_note_section_is_reported() -> None:
    second_note = "\n## How to read a section\n\n- Arm: the arm.\n"
    assert _problems_against_committed_files(_committed_decisions_text() + second_note) == [
        "How to read a section: note section appears 2 times"
    ]


def test_a_heading_inside_a_fenced_block_is_not_read_as_a_section() -> None:
    fenced_example = "```\n## Hypothesis: Context compaction\n- Decision: **drop**\n```"
    revised_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Lean static prefix",
        "Why: the verdict is ship-eligible.",
        f"{fenced_example}\n\nWhy: the verdict is ship-eligible.",
    )
    assert _problems_against_committed_files(revised_text) == []


def _insert_before_lean_why(inserted_text: str) -> str:
    return _replace_in_hypothesis(
        _committed_decisions_text(),
        "Lean static prefix",
        "Why: the verdict is ship-eligible.",
        f"{inserted_text}\n\nWhy: the verdict is ship-eligible.",
    )


def test_a_line_with_backticks_in_its_info_string_opens_no_fence() -> None:
    revised_text = _insert_before_lean_why(
        "```x``` is a note\n\n- Decision: **drop**\n\n```\nexample\n```"
    )
    assert "Lean static prefix: repeated Decision line" in _problems_against_committed_files(revised_text)


@pytest.mark.parametrize(
    "wrapped_text",
    [
        "Updated decision after the cold run: **drop\nthe lean prefix**.",
        "Why: see `claude-code: baseline-s1\nversus lean-prefix-s9`.",
        "Updated decision: <b>drop\n</b>",
        "Updated decision: <strong>\ndrop</strong>.",
    ],
)
def test_a_bold_or_code_span_wrapped_onto_a_second_line_is_reported(wrapped_text: str) -> None:
    first_line = wrapped_text.split("\n")[0]
    assert f"Lean static prefix: malformed line: {first_line}" in _problems_against_committed_files(
        _insert_before_lean_why(wrapped_text)
    )


def test_an_indented_level_two_heading_is_reported() -> None:
    all_problems = _problems_against_committed_files(_insert_before_lean_why(" ## Update after cold run"))
    assert (
        "Update after cold run: a heading inside the record that is neither a hypothesis nor a note section"
        in all_problems
    )


def test_a_setext_heading_is_reported() -> None:
    all_problems = _problems_against_committed_files(
        _insert_before_lean_why("Update after the cold run\n---------")
    )
    assert "Update after the cold run: a setext heading inside the record" in all_problems


@pytest.mark.parametrize(
    "html_bold_line",
    ['Updated decision: <b class="x">drop</b>.', "Updated decision: <strong><em>drop</em></strong>."],
)
def test_html_bold_with_attributes_or_nested_tags_is_reported(html_bold_line: str) -> None:
    assert _problems_against_committed_files(_insert_before_lean_why(html_bold_line)) == [
        f"Lean static prefix: malformed line: {html_bold_line}"
    ]


@pytest.mark.parametrize(
    "code_text",
    [
        "Why: write it as `**drop**`.",
        "~~~\n## Hypothesis: Context compaction\n~~~",
        "````md\n```\n- Decision: **drop**\n````",
    ],
)
def test_text_inside_code_is_not_read_as_a_decision(code_text: str) -> None:
    assert _problems_against_committed_files(_insert_before_lean_why(code_text)) == []


@pytest.mark.parametrize(
    "plain_markdown",
    [
        "First paragraph.\n\n***\n\nSecond paragraph.",
        "First paragraph.\n\n___\n\nSecond paragraph.",
        "Example below.\n```\ncode\n```\n---",
        "- item\nlazy continuation\n---",
    ],
)
def test_thematic_breaks_are_not_read_as_open_spans_or_headings(plain_markdown: str) -> None:
    assert _problems_against_committed_files(_insert_before_lean_why(plain_markdown)) == []


def test_a_setext_heading_on_a_hash_word_is_reported() -> None:
    all_problems = _problems_against_committed_files(_insert_before_lean_why("#hashtag line\n---"))
    assert "#hashtag line: a setext heading inside the record" in all_problems


def test_a_level_two_heading_with_a_tab_is_reported() -> None:
    all_problems = _problems_against_committed_files(
        _insert_before_lean_why("##\tUpdate after the cold run\n\nSome text.")
    )
    assert (
        "Update after the cold run: a heading inside the record that is neither a hypothesis nor a note section"
        in all_problems
    )


def test_a_repeated_also_cited_line_is_reported() -> None:
    also_cited_line = (
        "- Also cited: `claude-code: baseline-s1 versus batched-turns-s1`, "
        "verdict **ship-eligible**, pooled reduction factor 12.36x"
    )
    repeated_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Request-count compression",
        also_cited_line,
        f"{also_cited_line}\n{also_cited_line}",
    )
    assert _problems_against_committed_files(repeated_text) == [
        "Request-count compression: repeated Also cited line"
    ]


@pytest.mark.parametrize(
    "revised_line",
    [
        "- Decision: **ship** (changed to **drop** after review)",
        "- Decision: **ship**, later reversed to drop",
        "- Decision: **ship**, or Drop if the cold run disagrees",
        "- Decision: **ship**, dropped after the cold run",
    ],
)
def test_a_decision_line_naming_two_decisions_is_reported(revised_line: str) -> None:
    broken_text = _replace_in_hypothesis(
        _committed_decisions_text(), "Lean static prefix", "- Decision: **ship**", revised_line
    )
    assert _problems_against_committed_files(broken_text) == [
        f"Lean static prefix: malformed line: {revised_line}",
        "Lean static prefix: needs an Arm, a Decision and a Primary section line",
    ]


@pytest.mark.parametrize(
    "bold_verdict_line",
    [
        "Why: against the lean prefix the verdict is **ship-eligible**.",
        "Verdict: **ship-eligible**",
        "Why: the verdict is __no-effect__.",
        "**Ship-eligible** in 100% of resamples.",
        "Why: the verdict is **`no-effect`**.",
        "Why: the verdict is **no-effect here**.",
        "**inferior-success on two tasks**",
        "Why: the pair reads <strong>no-effect</strong>.",
        "Why: see `` claude-code: baseline-s1 versus lean-prefix-s9 ``.",
    ],
)
def test_a_bold_verdict_outside_a_cited_line_is_reported(bold_verdict_line: str) -> None:
    broken_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Context compaction",
        "Why: against the lean prefix",
        f"{bold_verdict_line}\nWhy: against the lean prefix",
    )
    assert _problems_against_committed_files(broken_text) == [
        f"Context compaction: malformed line: {bold_verdict_line}"
    ]


@pytest.mark.parametrize(
    "prose_line",
    [
        "Arm `no-mcp-servers-s1` passed 34 of 35: one loss.",
        "decision may follow. The evidence: weak.",
        "Primary sections judge the increment: see above.",
        "Limit: `no-mcp-servers-s1` used 4,209,181 tokens: 1.16x versus 1.00x for `baseline-s1`.",
        "The **lean prefix** ships on top of the **combined change**.",
        "Tools such as mcp__dropbox__list_files no longer load.",
        "The **Dropbox** connector no longer loads.",
        "With MCP gating, tools such as `mcp__dropbox__list_files` no longer load.",
    ],
)
def test_a_prose_line_that_opens_with_a_label_word_is_not_reported(prose_line: str) -> None:
    prose_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "MCP connector gating",
        "Why: the verdict is ship-eligible",
        f"{prose_line}\nWhy: the verdict is ship-eligible",
    )
    assert _problems_against_committed_files(prose_text) == []


def test_a_ship_decision_on_a_primary_that_is_not_ship_eligible_is_reported() -> None:
    broken_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Tool-schema pruning",
        "- Decision: **drop**",
        "- Decision: **ship**",
    )
    assert _problems_against_committed_files(broken_text) == [
        "Tool-schema pruning: ship decision on primary verdict no-effect"
    ]


def test_a_ship_resting_on_the_baseline_pair_of_an_arm_with_a_reference_arm_is_reported() -> (
    None
):
    reference_line = (
        "- Primary section: `claude-code: lean-prefix-s1 versus batched-turns-s1`, "
        "verdict **no-effect**, pooled reduction factor 1.10x"
    )
    baseline_line = (
        "- Also cited: `claude-code: baseline-s1 versus batched-turns-s1`, "
        "verdict **ship-eligible**, pooled reduction factor 12.36x"
    )
    swapped_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Request-count compression",
        f"{reference_line}\n{baseline_line}",
        f"{baseline_line.replace('- Also cited:', '- Primary section:')}\n"
        f"{reference_line.replace('- Primary section:', '- Also cited:')}",
    )
    shipped_text = _replace_in_hypothesis(
        swapped_text,
        "Request-count compression",
        "- Decision: **drop**",
        "- Decision: **ship**",
    )
    assert _problems_against_committed_files(shipped_text) == [
        "Request-count compression: primary section claude-code: baseline-s1 versus batched-turns-s1 "
        "is not the pair arms.json names claude-code: lean-prefix-s1 versus batched-turns-s1"
    ]


def test_a_drop_decision_on_a_ship_eligible_primary_needs_a_reason() -> None:
    dropped_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Lean static prefix",
        "- Decision: **ship**",
        "- Decision: **drop**",
    )
    assert _problems_against_committed_files(dropped_text) == [
        "Lean static prefix: drop decision on a ship-eligible primary section with no drop reason"
    ]
    reasoned_text = _replace_in_hypothesis(
        dropped_text,
        "Lean static prefix",
        "- Decision: **drop**",
        "- Decision: **drop**\n- Drop reason: a stated reason",
    )
    assert _problems_against_committed_files(reasoned_text) == []


def test_a_drop_reason_that_cites_a_section_is_reported() -> None:
    reason_line = "- Drop reason: `claude-code: baseline-s1 versus lean-prefix-s9` reads **no-effect** on the cold run"
    dropped_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Lean static prefix",
        "- Decision: **ship**",
        f"- Decision: **drop**\n{reason_line}",
    )
    assert _problems_against_committed_files(dropped_text) == [
        f"Lean static prefix: malformed line: {reason_line}",
        "Lean static prefix: drop decision on a ship-eligible primary section with no drop reason",
    ]


def test_a_primary_section_for_another_arm_with_the_arm_line_kept_is_reported() -> None:
    broken_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Context compaction",
        "- Primary section: `claude-code: lean-prefix-s1 versus tool-output-compaction-s1`, "
        "verdict **no-effect**, pooled reduction factor 0.93x",
        "- Primary section: `claude-code: lean-prefix-s1 versus output-hygiene-s1`, "
        "verdict **no-effect**, pooled reduction factor 1.00x",
    )
    assert _problems_against_committed_files(broken_text) == [
        "Context compaction: primary section claude-code: lean-prefix-s1 versus output-hygiene-s1 "
        "is not the pair arms.json names claude-code: lean-prefix-s1 versus tool-output-compaction-s1"
    ]


def test_an_arm_whose_step_comes_from_its_name_suffix_keeps_its_pair(tmp_path: Path) -> None:
    arms_document = json.loads((EVAL_ROOT / "arms.json").read_text(encoding="utf-8"))
    for each_entry in arms_document["arms"]:
        if each_entry["arm"] == "lean-prefix-s1":
            del each_entry["ladder_step"]
    (tmp_path / "arms.json").write_text(json.dumps(arms_document), encoding="utf-8")
    assert (
        find_record_problems(_committed_decisions_text(), _committed_comparisons_text(), tmp_path)
        == []
    )


def test_an_arm_name_shared_with_another_harness_keeps_its_own_pair(tmp_path: Path) -> None:
    arms_document = json.loads((EVAL_ROOT / "arms.json").read_text(encoding="utf-8"))
    all_claude_code_arms = [
        each_entry
        for each_entry in arms_document["arms"]
        if each_entry["arm"] in ("baseline-s1", "lean-prefix-s1")
    ]
    arms_document["arms"].extend(
        {**each_entry, "harness": "zz-other-harness"} for each_entry in all_claude_code_arms
    )
    (tmp_path / "arms.json").write_text(json.dumps(arms_document), encoding="utf-8")
    assert (
        find_record_problems(_committed_decisions_text(), _committed_comparisons_text(), tmp_path)
        == []
    )


def test_a_primary_section_from_another_harness_is_reported(tmp_path: Path) -> None:
    arms_document = json.loads((EVAL_ROOT / "arms.json").read_text(encoding="utf-8"))
    all_shared_arms = [
        each_entry
        for each_entry in arms_document["arms"]
        if each_entry["arm"] in ("baseline-s1", "lean-prefix-s1")
    ]
    arms_document["arms"].extend(
        {**each_entry, "harness": "codex"} for each_entry in all_shared_arms
    )
    (tmp_path / "arms.json").write_text(json.dumps(arms_document), encoding="utf-8")
    lean_section_heading = "## claude-code: baseline-s1 versus lean-prefix-s1"
    comparisons_text = _committed_comparisons_text()
    section_start, section_end = _section_bounds(comparisons_text, lean_section_heading)
    codex_section = comparisons_text[section_start:section_end].replace(
        lean_section_heading, "## codex: baseline-s1 versus lean-prefix-s1"
    )
    widened_comparisons = comparisons_text + "\n" + codex_section
    borrowed_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Lean static prefix",
        "`claude-code: baseline-s1 versus lean-prefix-s1`",
        "`codex: baseline-s1 versus lean-prefix-s1`",
    )
    assert find_record_problems(borrowed_text, widened_comparisons, tmp_path) == [
        "Lean static prefix: primary section codex: baseline-s1 versus lean-prefix-s1 "
        "is not the pair arms.json names claude-code: baseline-s1 versus lean-prefix-s1"
    ]


def test_a_field_line_with_trailing_spaces_still_reads() -> None:
    primary_line = (
        "- Primary section: `claude-code: lean-prefix-s1 versus batched-turns-s1`, "
        "verdict **no-effect**, pooled reduction factor 1.10x"
    )
    spaced_text = _replace_in_hypothesis(
        _committed_decisions_text(), "Request-count compression", primary_line, f"{primary_line}  "
    )
    assert _problems_against_committed_files(spaced_text) == []


def test_a_ship_decision_that_keeps_a_drop_reason_is_reported() -> None:
    stale_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Lean static prefix",
        "- Decision: **ship**",
        "- Decision: **ship**\n- Drop reason: stale reason",
    )
    assert _problems_against_committed_files(stale_text) == [
        "Lean static prefix: ship decision carries a drop reason"
    ]


def test_a_missing_hypothesis_is_reported() -> None:
    shortened_text = _remove_hypothesis(
        _committed_decisions_text(), "Context compaction"
    )
    assert _problems_against_committed_files(shortened_text) == [
        "Context compaction: no decision section"
    ]


def test_a_duplicated_hypothesis_is_reported() -> None:
    decisions_text = _committed_decisions_text()
    section_start, section_end = _hypothesis_bounds(
        decisions_text, "Context compaction"
    )
    duplicated_text = decisions_text + "\n" + decisions_text[section_start:section_end]
    assert _problems_against_committed_files(duplicated_text) == [
        "Context compaction: 2 decision sections"
    ]


def test_a_decision_that_is_neither_ship_nor_drop_is_reported() -> None:
    broken_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Context compaction",
        "- Decision: **drop**",
        "- Decision: **defer**",
    )
    assert _problems_against_committed_files(broken_text) == [
        "Context compaction: decision defer is neither ship nor drop"
    ]


def test_a_row_without_its_decision_line_is_reported() -> None:
    broken_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Context compaction",
        "- Decision: **drop**",
        "- Choice: drop",
    )
    assert _problems_against_committed_files(broken_text) == [
        "Context compaction: needs an Arm, a Decision and a Primary section line"
    ]


def test_a_stated_verdict_that_contradicts_the_cited_section_is_reported() -> None:
    broken_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Output-hygiene instructions",
        "lean-prefix-s1 versus output-hygiene-s1`, verdict **no-effect**",
        "lean-prefix-s1 versus output-hygiene-s1`, verdict **ship-eligible**",
    )
    assert _problems_against_committed_files(broken_text) == [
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
    assert _problems_against_committed_files(broken_text) == [
        "Combined tool-schema pruning and connector gating: states factor 9.36x for "
        "claude-code: baseline-s1 versus reduced-tools-no-mcp-s1, comparisons.md says 7.36x"
    ]


def test_an_arm_line_for_another_arm_is_reported() -> None:
    broken_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Context compaction",
        "- Arm: `tool-output-compaction-s1`",
        "- Arm: `output-hygiene-s1`",
    )
    assert _problems_against_committed_files(broken_text) == [
        "Context compaction: arm output-hygiene-s1 is not the arm tool-output-compaction-s1 that tests it",
        "Context compaction: primary section claude-code: lean-prefix-s1 versus tool-output-compaction-s1 "
        "is not the pair arms.json names claude-code: lean-prefix-s1 versus output-hygiene-s1",
    ]


def test_a_section_copied_from_another_hypothesis_is_reported() -> None:
    decisions_text = _committed_decisions_text()
    compaction_start, compaction_end = _hypothesis_bounds(decisions_text, "Context compaction")
    compaction_body = decisions_text[compaction_start:compaction_end].split("\n", 1)[1]
    hygiene_start, hygiene_end = _hypothesis_bounds(decisions_text, "Output-hygiene instructions")
    copied_text = (
        decisions_text[:hygiene_start]
        + f"{HYPOTHESIS_HEADING_PREFIX}Output-hygiene instructions\n"
        + compaction_body
        + decisions_text[hygiene_end:]
    )
    assert _problems_against_committed_files(copied_text) == [
        "Output-hygiene instructions: arm tool-output-compaction-s1 is not the arm output-hygiene-s1 that tests it"
    ]


def test_a_section_for_a_hypothesis_outside_the_request_is_reported() -> None:
    decisions_text = _committed_decisions_text()
    section_start, section_end = _hypothesis_bounds(decisions_text, "Context compaction")
    extra_section = decisions_text[section_start:section_end].replace(
        "## Hypothesis: Context compaction", "## Hypothesis: Prompt caching"
    )
    assert _problems_against_committed_files(decisions_text + "\n" + extra_section) == [
        "Prompt caching: not a hypothesis this record must decide"
    ]


def test_an_arm_missing_from_arms_json_is_reported() -> None:
    broken_text = _replace_in_hypothesis(
        _committed_decisions_text(),
        "Context compaction",
        "- Arm: `tool-output-compaction-s1`",
        "- Arm: `tool-output-compaction-s9`",
    )
    assert _problems_against_committed_files(broken_text) == [
        "Context compaction: arm tool-output-compaction-s9 is not the arm tool-output-compaction-s1 that tests it",
        "Context compaction: arm tool-output-compaction-s9 has no claude-code comparison pair among the arms with trials",
    ]


def test_a_changed_comparison_verdict_turns_a_ship_row_red() -> None:
    changed_comparisons = _replace_in_section(
        _committed_comparisons_text(),
        "## claude-code: baseline-s1 versus lean-prefix-s1",
        "Verdict: **ship-eligible**",
        "Verdict: **no-effect**",
    )
    assert _problems_against_committed_files(
        _committed_decisions_text(), changed_comparisons
    ) == [
        "Lean static prefix: states verdict ship-eligible for "
        "claude-code: baseline-s1 versus lean-prefix-s1, comparisons.md says no-effect",
        "Lean static prefix: ship decision on primary verdict no-effect",
    ]
