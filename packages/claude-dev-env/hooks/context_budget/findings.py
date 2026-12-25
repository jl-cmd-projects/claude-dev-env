"""Compare a context file with its kind limits and its over-budget entry.

::

    unlisted file   lines > limit                         -> file finding
                    unpointed section > detail limit      -> section finding
    agent file      no pointer, or unlinked line > words  -> prose finding, unless skipped
    listed file     lines null, lines > limit             -> file finding
                    lines N, lines > limit and lines > N  -> grown finding
                    section heading not recorded          -> section finding
    CI ratchet      changed file below its record N       -> record the new count, or null
                    changed file lost a recorded section  -> drop it from the entry
                    changed file within budget            -> remove the entry
                    changed agent file                    -> report only the prose findings it added
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable
from dataclasses import replace
from pathlib import PurePosixPath

from context_budget.model import (
    BaselineEntry,
    BudgetFinding,
    BudgetPolicy,
    FileMeasure,
    SectionScan,
)
from context_budget.sections import (
    baseline_entry_for,
    is_path_skipped,
    measure_file,
    prose_word_count,
    scan_prose,
)
from hooks_constants.context_budget_constants import (
    ALL_PROSE_RULE_FILE_NAMES,
    DETAIL_LINE_UNIT,
    FILE_FINDING_TEMPLATE,
    FILE_SCOPE,
    GROWN_FINDING_TEMPLATE,
    GROWN_PAST_PRIOR_TEMPLATE,
    KEBAB_SEPARATOR,
    LINES_KEY,
    NO_POINTER_FINDING_TEMPLATE,
    NO_POINTER_SCOPE,
    NON_KEBAB_CHARACTER_PATTERN,
    PROSE_LINE_FINDING_TEMPLATE,
    PROSE_LINE_SCOPE_PREFIX,
    RATCHET_LOWER_TEMPLATE,
    RATCHET_REMOVE_TEMPLATE,
    SECTION_FINDING_TEMPLATE,
    SECTIONS_KEY,
    WORD_UNIT,
)


def _kebab(heading: str) -> str:
    return NON_KEBAB_CHARACTER_PATTERN.sub(KEBAB_SEPARATOR, heading.lower()).strip(KEBAB_SEPARATOR)


def _section_finding(relative_path: str, scan: SectionScan, limit: int) -> BudgetFinding:
    return BudgetFinding(
        relative_path,
        scan.heading,
        SECTION_FINDING_TEMPLATE.format(
            path=relative_path,
            heading=scan.heading,
            count=scan.detail_line_count,
            limit=limit,
            kebab=_kebab(scan.heading),
        ),
        DETAIL_LINE_UNIT,
        scan.detail_line_count,
    )


def _unrecorded_sections(
    all_sections: Iterable[SectionScan], all_recorded_headings: Iterable[str]
) -> list[SectionScan]:
    remaining_count_by_heading = Counter(all_recorded_headings)
    all_unrecorded: list[SectionScan] = []
    for each_scan in all_sections:
        if remaining_count_by_heading[each_scan.heading] > 0:
            remaining_count_by_heading[each_scan.heading] -= 1
        else:
            all_unrecorded.append(each_scan)
    return all_unrecorded


def _entry_json(entry: BaselineEntry) -> str:
    return json.dumps({LINES_KEY: entry.lines, SECTIONS_KEY: list(entry.all_section_headings)})


def _ratchet_message(
    relative_path: str, measure: FileMeasure, current: BaselineEntry, recorded: BaselineEntry
) -> str:
    return RATCHET_LOWER_TEMPLATE.format(
        path=relative_path,
        recorded_entry_json=_entry_json(recorded),
        count=measure.line_count,
        sections=json.dumps(list(current.all_section_headings)),
        entry_json=_entry_json(current),
    )


def _ratchet_findings(
    relative_path: str, measure: FileMeasure, recorded: BaselineEntry
) -> list[BudgetFinding]:
    current = baseline_entry_for(measure)
    if current is None:
        message = RATCHET_REMOVE_TEMPLATE.format(path=relative_path, count=measure.line_count)
        return [BudgetFinding(relative_path, FILE_SCOPE, message)]
    has_lost_section = bool(
        Counter(recorded.all_section_headings) - Counter(current.all_section_headings)
    )
    has_dropped_lines = recorded.lines is not None and (
        current.lines is None or current.lines < recorded.lines
    )
    if not has_dropped_lines and not has_lost_section:
        return []
    message = _ratchet_message(relative_path, measure, current, recorded)
    return [BudgetFinding(relative_path, FILE_SCOPE, message)]


def _line_limit_findings(relative_path: str, measure: FileMeasure) -> list[BudgetFinding]:
    limit = measure.kind.line_limit or 0
    if measure.line_count <= limit:
        return []
    message = FILE_FINDING_TEMPLATE.format(
        path=relative_path, count=measure.line_count, kind=measure.kind.name, limit=limit
    )
    return [BudgetFinding(relative_path, FILE_SCOPE, message)]


def _grown_findings(
    relative_path: str, measure: FileMeasure, recorded: BaselineEntry, grown_template: str
) -> list[BudgetFinding]:
    if recorded.lines is None:
        return _line_limit_findings(relative_path, measure)
    limit = measure.kind.line_limit or 0
    if measure.line_count <= max(recorded.lines, limit):
        return []
    message = grown_template.format(
        path=relative_path,
        recorded=recorded.lines,
        count=measure.line_count,
        kind=measure.kind.name,
        limit=limit,
    )
    return [BudgetFinding(relative_path, FILE_SCOPE, message)]


def _file_scope_findings(
    relative_path: str,
    measure: FileMeasure,
    recorded: BaselineEntry | None,
    is_ratchet_due: bool,
    grown_template: str,
) -> tuple[list[BudgetFinding], list[SectionScan]]:
    if recorded is None:
        return _line_limit_findings(relative_path, measure), list(measure.all_over_limit_sections)
    all_findings = _grown_findings(relative_path, measure, recorded, grown_template)
    if is_ratchet_due:
        all_findings.extend(_ratchet_findings(relative_path, measure, recorded))
    all_new_sections = _unrecorded_sections(
        measure.all_over_limit_sections, recorded.all_section_headings
    )
    return all_findings, all_new_sections


def _is_prose_rule_path(policy: BudgetPolicy, relative_path: str) -> bool:
    is_agent_file = PurePosixPath(relative_path).name in ALL_PROSE_RULE_FILE_NAMES
    return is_agent_file and not is_path_skipped(policy, relative_path)


def _prose_findings(
    policy: BudgetPolicy, relative_path: str, text: str
) -> tuple[BudgetFinding, ...]:
    if not _is_prose_rule_path(policy, relative_path):
        return ()
    scan = scan_prose(text, policy.prose_line_word_limit)
    all_findings: list[BudgetFinding] = []
    if scan.has_detail_line and not scan.has_pointer_line:
        all_findings.append(
            BudgetFinding(
                relative_path,
                NO_POINTER_SCOPE,
                NO_POINTER_FINDING_TEMPLATE.format(path=relative_path),
            )
        )
    for each_line in scan.all_long_unlinked_lines:
        excerpt = each_line.strip()
        word_count = prose_word_count(each_line)
        all_findings.append(
            BudgetFinding(
                relative_path,
                PROSE_LINE_SCOPE_PREFIX + excerpt,
                PROSE_LINE_FINDING_TEMPLATE.format(
                    path=relative_path,
                    excerpt=excerpt,
                    count=word_count,
                    limit=policy.prose_line_word_limit,
                ),
                WORD_UNIT,
                word_count,
            )
        )
    return tuple(all_findings)


def _prose_findings_added_since(
    policy: BudgetPolicy, relative_path: str, text: str, prior_text: str | None
) -> tuple[BudgetFinding, ...]:
    all_findings = _prose_findings(policy, relative_path, text)
    if prior_text is None or prior_text == text:
        return all_findings
    return _introduced(
        all_findings, _prose_findings(policy, relative_path, prior_text), has_grown=False
    )


def file_findings(
    policy: BudgetPolicy, relative_path: str, text: str, ratchet_prior_text: str | None
) -> tuple[BudgetFinding, ...]:
    """Check one file against its kind, the over-budget list, and the prose rule.

    Args:
        policy: Budget policy.
        relative_path: Repository-relative POSIX path.
        text: Current file text.
        ratchet_prior_text: Prior text when the CI ratchet applies, else None.
            A changed file reports only the prose findings its prior text
            lacked. A reworded line that holds no more words than the line it
            replaces is not reported. An unchanged or new file reports every
            prose finding.

    Returns:
        Findings in file, section, then prose order. Prose findings apply to
        AGENTS.md and CLAUDE.md files whatever kind the policy gives them,
        except a kind the policy skips.
    """
    prose_findings = _prose_findings_added_since(policy, relative_path, text, ratchet_prior_text)
    measure = measure_file(policy, relative_path, text)
    if measure is None:
        return prose_findings
    recorded = policy.baseline_entry_by_path.get(relative_path)
    is_ratchet_due = ratchet_prior_text is not None and ratchet_prior_text != text
    grown_template = (
        GROWN_PAST_PRIOR_TEMPLATE if policy.is_baseline_the_prior_text else GROWN_FINDING_TEMPLATE
    )
    all_findings, all_new_sections = _file_scope_findings(
        relative_path, measure, recorded, is_ratchet_due, grown_template
    )
    return (
        *all_findings,
        *(_section_finding(relative_path, each, policy.section_detail_line_limit)
          for each in all_new_sections),
        *prose_findings,
    )


def _with_prior_as_baseline(
    policy: BudgetPolicy, relative_path: str, prior_text: str
) -> BudgetPolicy:
    prior_measure = measure_file(policy, relative_path, prior_text)
    prior_entry = None if prior_measure is None else baseline_entry_for(prior_measure)
    if prior_entry is None:
        return policy
    return replace(
        policy,
        baseline_entry_by_path={
            **policy.baseline_entry_by_path,
            relative_path: replace(prior_entry, all_section_headings=()),
        },
        is_baseline_the_prior_text=True,
    )


def _beyond_matching_scopes(
    all_findings: Iterable[BudgetFinding], all_other_findings: Iterable[BudgetFinding]
) -> list[BudgetFinding]:
    remaining_count_by_scope = Counter(each.scope for each in all_other_findings)
    all_unmatched: list[BudgetFinding] = []
    for each_finding in all_findings:
        if remaining_count_by_scope[each_finding.scope] > 0:
            remaining_count_by_scope[each_finding.scope] -= 1
        else:
            all_unmatched.append(each_finding)
    return all_unmatched


def _beyond_prior_sizes(
    all_new_findings: list[BudgetFinding], all_replaced_findings: list[BudgetFinding]
) -> list[BudgetFinding]:
    """Drop each new finding that a replaced one of the same unit and at least its size covers.

    The largest new finding picks first, so a reordered file pairs fully.
    """
    all_uncovered: list[BudgetFinding] = []
    all_remaining = list(all_replaced_findings)
    for each_finding in sorted(all_new_findings, key=lambda each: each.count, reverse=True):
        covering_finding = next(
            (
                each_prior
                for each_prior in all_remaining
                if each_prior.counted_unit == each_finding.counted_unit
                and each_prior.count >= each_finding.count
            ),
            None,
        )
        if covering_finding is None:
            all_uncovered.append(each_finding)
        else:
            all_remaining.remove(covering_finding)
    return sorted(all_uncovered, key=all_new_findings.index)


def _introduced(
    all_post_findings: Iterable[BudgetFinding],
    all_prior_findings: Iterable[BudgetFinding],
    has_grown: bool,
) -> tuple[BudgetFinding, ...]:
    all_post = list(all_post_findings)
    all_file_findings = [each for each in all_post if each.scope == FILE_SCOPE and has_grown]
    all_post_parts = [each for each in all_post if each.scope != FILE_SCOPE]
    all_prior_parts = [each for each in all_prior_findings if each.scope != FILE_SCOPE]
    all_new_parts = _beyond_prior_sizes(
        _beyond_matching_scopes(all_post_parts, all_prior_parts),
        _beyond_matching_scopes(all_prior_parts, all_post_parts),
    )
    return (*all_file_findings, *all_new_parts)


def edit_findings(
    policy: BudgetPolicy,
    relative_path: str,
    prior_text: str | None,
    post_text: str,
    is_prior_the_baseline: bool,
) -> tuple[BudgetFinding, ...]:
    """Return the findings an edit adds; a file finding needs added lines.

    Args:
        policy: Budget policy.
        relative_path: Repository-relative POSIX path.
        prior_text: On-disk text before the edit, or None for a new file.
        post_text: Text the edit leaves.
        is_prior_the_baseline: Whether the prior text is the baseline entry.

    Returns:
        Findings present after the edit and absent before it. A reworded long
        line or a renamed long section is absent from the result while it is
        no larger than the one it replaces.
    """
    if prior_text is None:
        return file_findings(policy, relative_path, post_text, None)
    effective_policy = policy
    if is_prior_the_baseline:
        effective_policy = _with_prior_as_baseline(policy, relative_path, prior_text)
    return _introduced(
        file_findings(effective_policy, relative_path, post_text, None),
        file_findings(effective_policy, relative_path, prior_text, None),
        len(post_text.splitlines()) > len(prior_text.splitlines()),
    )
