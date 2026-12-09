"""Build the claude-daytoday fixture: a synthetic payments platform whose answers sit in long prose rule documents.

::

    fixture_files()            -> {relative POSIX path: text}, identical on every run
    write_fixture_tree(target) -> every file written below a new ``target`` as UTF-8 with LF ends

Five rule domains share one generator.
Each scope of a domain gets a rule document and a numbered log of entries.
A scope is an adapter's refund spec, a region's report spec, a partner's contract, an adapter's ops runbook or a service's logging guide.
The entries of a log set, narrow, revert or withdraw values.
Every entry is a prose note with one effect sentence that takes one of many shapes.
It names its rule by number, heading, older name or as the same rule as another entry.
It names a reverted entry by number, ticket, date or distance.
It writes amounts in figures or in words, so a reader has to read each note.
The generator's own model of each log (``ScopeRules``) is the ground truth.
Each entry records the phrases it rendered in ``all_facts``.
The refund, report and webhook domains ship code that holds every value in force except two to four per scope.
They also ship a staged check that brings each misread value into view only once the earlier ones are fixed.
The ops and logging domains ship no code that computes their answer.
Each value that looks random comes from SHA-256 of a fixed seed, a label and a counter, and never from ``random``.
So the tree's digest stays pinned in ``harness_suites/config/daytoday_tasks_constants.py``.
"""

from __future__ import annotations

import hashlib
import json
import string
import textwrap
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta, timezone
from functools import cache
from itertools import combinations
from pathlib import Path

from harness_suites.config.daytoday_fixture_code_constants import (
    ALL_CURRENCY_PAIRS,
    ALL_GATEWAY_ROUTES,
    ALL_LEDGER_OPERATIONS,
    ALL_LOG_FORMATS,
    ALL_LOG_TRAP_KEYS,
    ALL_NOTIFIER_CHANNELS,
    ALL_OPS_DEV_KEYS,
    ALL_RISK_CHECKS,
    CHECK_HEADER,
    CHECK_SCOPE_CLASS,
    CLOCK_OFFSET_PREFIX,
    CORE_DELIVERIES,
    CORE_REFUNDS,
    CORE_SETTLEMENT,
    FAILURE_FLOOR_PREFIX,
    MARGIN_SIDES,
    OPS_RETRIES_KEY,
    OPS_TIMEOUT_KEY,
    PERCENT_BOUND,
    SAMPLE_CASE_ID,
    SETTINGS_MODULE,
)
from harness_suites.config.daytoday_fixture_domains import (
    ALL_EDIT_CODES,
    ALL_RULE_DOMAINS,
    LOG_DOMAIN,
    OPS_DOMAIN,
)
from harness_suites.config.daytoday_fixture_guide_constants import (
    ALL_READING_GUIDE_SECTIONS,
    OPS_LIMITS_DOC,
    PROJECT_README,
    READING_GUIDE_TABLE,
)
from harness_suites.config.daytoday_fixture_wording_constants import (
    ALIAS_AND_NUMBER_FORM,
    ALIAS_ONLY_FORM,
    ALL_ALIAS_SHAPES,
    ALL_APPENDIX_TEMPLATES,
    ALL_BACKGROUND_TEMPLATES,
    ALL_BANKS,
    ALL_BOTH_CLAUSE_SHAPES,
    ALL_COMPONENTS,
    ALL_EDITORIAL_TEMPLATES,
    ALL_EFFECTIVE_SHAPES,
    ALL_EXAMPLE_TEMPLATES,
    ALL_MONTH_NAMES,
    ALL_ONE_CLAUSE_SHAPES,
    ALL_PAIRED_STATEMENT_SHAPES,
    ALL_PATTERN_NOTES,
    ALL_RATIONALE_TEMPLATES,
    ALL_REVERT_ONLY_SHAPES,
    ALL_REVERT_SHAPES,
    ALL_SET_SHAPES,
    ALL_SINGLE_STATEMENT_SHAPES,
    ALL_SMALL_NUMBER_WORDS,
    ALL_STANDS_SHAPES,
    ALL_TENS_WORDS,
    ALL_TURNED_DOWN_SHAPES,
    ALL_WITHDRAW_SHAPES,
    ALL_WORDING_SHAPES,
    API_COMPONENT,
    BATCH_COMPONENT,
    BLOCK_GAP_CHARS,
    CASES_PATH_TEMPLATE,
    COUNT_SLOT,
    DATE_FORM_COUNT,
    DAY_FIRST_DATE_FORM,
    FACT_ALIAS,
    FACT_AMOUNT,
    FACT_CLAUSES,
    FACT_EFFECTIVE,
    FACT_ONLY,
    FACT_REFERENCE,
    FACT_SAME_RULE,
    FACT_STATEMENT,
    FACT_TARGET,
    FUTURE_PATTERN,
    FUTURE_TIMING,
    HUNDRED,
    ISO_DATE_FORM,
    LINE_FORMAT_DOCUMENT_TEMPLATE,
    LINE_FORMAT_PATH_TEMPLATE,
    LINE_SEPARATOR,
    LOG_INTRODUCTION_TEMPLATE,
    LOG_PATH_TEMPLATE,
    MINIMUM_EDITORIAL_ENTRIES,
    MONTH_FIRST_DATE_FORM,
    NARROW_PATTERN,
    NONE_PATTERN,
    NUMBER_AND_TITLE_FORM,
    NUMBER_ONLY_FORM,
    PAIR_BOUND,
    PARAGRAPH_SEPARATOR,
    PAST_PATTERN,
    PAST_TIMING,
    PLAIN_PATTERN,
    READING_NOTE_TEMPLATE,
    REFERENCE_FORM_COUNT,
    REVERT_KIND,
    REVERT_PATTERN,
    SET_KIND,
    SETTINGS_PATH_TEMPLATE,
    SMALL_WORDS_LIMIT,
    STANDS_KIND,
    TENS_BASE,
    THOUSAND,
    WITHDRAW_KIND,
    WITHDRAW_PATTERN,
    WORD_SEPARATOR,
    WORDING_KIND,
    WORKED_EXAMPLES_PATH_TEMPLATE,
)
from harness_suites.config.daytoday_tasks_constants import (
    ACCOUNT_ALPHABET,
    ACCOUNT_SUFFIX_LENGTH,
    ALL_DECOY_ACCOUNTS,
    ALL_FREE_PATTERNS,
    ALL_LOG_SUCCESS_CODES,
    ALL_SERVICE_NAMES,
    ALL_TRAP_PATTERNS,
    APPENDIX_PARAGRAPHS,
    CASE_DIGEST_HEX_LENGTH,
    CASES_PER_STAGE_LOW,
    CHECK_SCOPE_OUTPUT_CHARS,
    DAYTODAY_TEXT_ENCODING,
    DEFECTS_LOW,
    DEFECTS_SPREAD,
    DISCRIMINATING_CASES_PER_STAGE,
    DISCRIMINATING_DRAW_LIMIT,
    DOCUMENT_PART_CHAR_LIMIT,
    ENTRY_PARAGRAPHS_LOW,
    ENTRY_PARAGRAPHS_SPREAD,
    ENTRY_SIZE_ESTIMATE_EXTRA,
    FILLER_COUNT_HIGH,
    FILLER_COUNT_LOW,
    FIRST_ENTRY_DAY,
    FUTURE_EFFECTIVE_MINIMUM_DAYS,
    FUTURE_EFFECTIVE_SPREAD_DAYS,
    GUIDE_EXAMPLE_ENTRIES,
    GUIDE_EXAMPLE_ROUNDS,
    INCIDENT_ACCOUNT,
    INCIDENT_DAY,
    LOG_BACKGROUND_ACCOUNT_COUNT,
    LOG_BACKGROUND_FAILURE_PERCENT,
    LOG_BACKGROUND_FAILURE_SERVICE_CAP,
    LOG_BACKGROUND_LINES_PER_SERVICE,
    LOG_FAILURE_CODE_HIGH,
    LOG_NEAR_MISS_ACCOUNT_COUNT,
    LOG_SUB_FLOOR_CODE_LOW,
    LOG_TARGET_CHARS,
    LOG_TRAP_PATTERN_OFFSET,
    OPS_RETRY_PATTERN_OFFSET,
    PARAGRAPH_SENTENCES_LOW,
    PARAGRAPH_SENTENCES_SPREAD,
    PAST_EFFECTIVE_LONGEST_DAYS,
    PREFIX_SETS_BOUND,
    PRODUCTION_TIMEOUT_CAP_SECONDS,
    RELATIVE_TARGET_SPAN,
    REVEAL_SAMPLE_CASES,
    SAME_RULE_REFERENCE_PERCENT,
    SECONDS_PER_DAY,
    SECONDS_PER_MINUTE,
    SECTION_BACKGROUND_PARAGRAPHS,
    SECTION_EXAMPLE_PARAGRAPHS,
    SPEC_TARGET_CHARS,
    TICKET_HIGH,
    TICKET_LOW,
    TRAP_ATTEMPT_LIMIT,
    TURNED_DOWN_SHARE_PERCENT,
    VALUE_DRAW_TRIES,
    VALUE_GAP_DIVISOR,
    WINDOW_END_SECOND,
    WINDOW_MARGIN_SECONDS,
    WINDOW_START_SECOND,
    WORDING_ONLY_SHARE_PERCENT,
    WORDS_NUMBER_CEILING,
    WORDS_NUMBER_PERCENT,
    WRAP_COLUMNS,
)
from harness_suites.daytoday_fixture_cases import (
    CaseInput,
    EditDomainCode,
)
from harness_suites.daytoday_fixture_model import (
    Draw,
    RuleDomain,
    RuleSection,
)


def _title(name: str) -> str:
    return name[:1].upper() + name[1:]


def _fill(template: str, **all_replacements: str) -> str:
    filled_text = template
    for each_key, each_replacement in all_replacements.items():
        filled_text = filled_text.replace(f"__{each_key}__", each_replacement)
    return filled_text


@cache
def _template_fields(template: str) -> tuple[str, ...]:
    return tuple(
        each_field
        for _, each_field, _, _ in string.Formatter().parse(template)
        if each_field
    )


def _sentence(
    draw: Draw,
    all_templates: Sequence[str],
    all_fixed: Mapping[str, str],
    all_spent: set[str] | None = None,
) -> str:
    template = draw.pick(all_templates)
    if all_spent is not None:
        while template in all_spent and len(all_spent) < len(all_templates):
            template = draw.pick(all_templates)
        all_spent.add(template)
    all_slot_texts: dict[str, str] = {}
    for each_field in _template_fields(template):
        if each_field in all_slot_texts:
            continue
        if each_field in all_fixed:
            all_slot_texts[each_field] = all_fixed[each_field]
        elif each_field == COUNT_SLOT:
            all_slot_texts[each_field] = str(
                draw.between(FILLER_COUNT_LOW, FILLER_COUNT_HIGH)
            )
        else:
            all_slot_texts[each_field] = draw.pick(ALL_BANKS[each_field])
    text = template.format(**all_slot_texts)
    return text[:1].upper() + text[1:]


def _sentences(
    draw: Draw, all_templates: Sequence[str], all_fixed: Mapping[str, str]
) -> list[str]:
    sentence_count = PARAGRAPH_SENTENCES_LOW + draw.below(PARAGRAPH_SENTENCES_SPREAD)
    all_spent: set[str] = set()
    return [
        _sentence(draw, all_templates, all_fixed, all_spent)
        for _ in range(sentence_count)
    ]


def _paragraph(
    draw: Draw, all_templates: Sequence[str], all_fixed: Mapping[str, str]
) -> str:
    return WORD_SEPARATOR.join(_sentences(draw, all_templates, all_fixed))


class TrapUnusableItemBlocked(ValueError):
    """A drawn set of misread values cannot be told apart from the values in force; the caller draws again."""


class NoUsableTrapsRunFatal(ValueError):
    """No generation attempt of a scope gave traps that can be told apart; the whole build stops."""


@dataclass(eq=False)
class _Entry:
    kind: str
    section: RuleSection
    all_clause_indexes: tuple[int, ...] = ()
    amount: int = 0
    timing: str = ""
    target: _Entry | None = None
    number: int = 0
    day: date = date.min
    effective_day: date | None = None
    ticket: str = ""
    should_cite_same_rule: bool = False
    is_turned_down: bool = False
    decoy_amount: int = 0
    all_body: list[list[str]] = field(default_factory=list)
    text: str = ""
    all_facts: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Trap:
    """One value the shipped code or a hasty reader gets wrong, and the log shape that hides it."""

    key: str
    misread_amount: int
    pattern: str


@dataclass(frozen=True, eq=False)
class ScopeRules:
    """The generated rules of one scope: first values, the ordered log, the values in force and the misread values."""

    domain: RuleDomain
    scope: str
    all_initial: dict[str, int]
    all_entries: tuple[_Entry, ...]
    all_final: dict[str, int]
    all_traps: tuple[Trap, ...]


def misread_amounts(rules: ScopeRules, all_traps: Sequence[Trap]) -> dict[str, int]:
    """Return the values in force with some traps read wrongly.

    Args:
        rules: The scope's rules.
        all_traps: The traps whose misread value stands in for the value in force.

    Returns:
        Each key's value under that misreading.
    """
    return dict(
        rules.all_final, **{each.key: each.misread_amount for each in all_traps}
    )


def number_words(whole_number: int) -> str:
    """Spell an integer in English words, as the documents write some amounts.

    Args:
        whole_number: Any integer below one million in size.

    Returns:
        For example ``"four hundred and fifty"`` or ``"minus thirty"``.
    """
    if whole_number < 0:
        return "minus " + number_words(-whole_number)
    if whole_number < SMALL_WORDS_LIMIT:
        return ALL_SMALL_NUMBER_WORDS[whole_number]
    if whole_number < HUNDRED:
        tens, rest = divmod(whole_number, TENS_BASE)
        return ALL_TENS_WORDS[tens] + (
            f"-{ALL_SMALL_NUMBER_WORDS[rest]}" if rest else ""
        )
    if whole_number < THOUSAND:
        hundreds, rest = divmod(whole_number, HUNDRED)
        head = f"{ALL_SMALL_NUMBER_WORDS[hundreds]} hundred"
        return head + (f" and {number_words(rest)}" if rest else "")
    thousands, rest = divmod(whole_number, THOUSAND)
    head = f"{number_words(thousands)} thousand"
    if not rest:
        return head
    joiner = " and " if rest < HUNDRED else " "
    return head + joiner + number_words(rest)


def _date_text(draw: Draw, day: date) -> str:
    month = ALL_MONTH_NAMES[day.month - 1]
    form = draw.below(DATE_FORM_COUNT)
    if form == ISO_DATE_FORM:
        return day.isoformat()
    if form == DAY_FIRST_DATE_FORM:
        return f"{day.day} {month} {day.year}"
    if form == MONTH_FIRST_DATE_FORM:
        return f"{month} {day.day}, {day.year}"
    return f"{day.day} {month[:3]} {day.year}"


def _amount_text(draw: Draw, amount: int, section: RuleSection) -> str:
    if not section.unit:
        return str(amount)
    uses_words = (
        abs(amount) <= WORDS_NUMBER_CEILING
        and draw.below(PERCENT_BOUND) < WORDS_NUMBER_PERCENT
    )
    number = number_words(amount) if uses_words else f"{amount:,}"
    return f"{number} {section.unit}"


def _rule_reference(draw: Draw, domain: RuleDomain, section: RuleSection) -> str:
    numbered = f"{domain.rule_word} {section.number}"
    form = draw.below(REFERENCE_FORM_COUNT)
    if form == NUMBER_ONLY_FORM:
        return numbered
    if form == NUMBER_AND_TITLE_FORM:
        return f"{numbered} ({section.title})"
    if form == ALIAS_AND_NUMBER_FORM:
        return f"{section.alias} ({numbered})"
    if form == ALIAS_ONLY_FORM:
        return section.alias
    return f"the {section.title.lower()} {domain.rule_word.lower()}"


def _gap(section: RuleSection) -> int:
    raw_gap = (section.high - section.low) // VALUE_GAP_DIVISOR
    return max(section.step, raw_gap // section.step * section.step)


def _fresh_amount(draw: Draw, section: RuleSection, all_used: list[int]) -> int:
    slot_count = (section.high - section.low) // section.step + 1
    gap = _gap(section)
    for each_required_gap in (gap, section.step):
        for _ in range(VALUE_DRAW_TRIES):
            candidate = section.low + draw.below(slot_count) * section.step
            if all(abs(candidate - each) >= each_required_gap for each in all_used):
                all_used.append(candidate)
                return candidate
    raise TrapUnusableItemBlocked(f"no fresh value left for section {section.number}")


class _ChainBuilder:
    """Collect one section's entries while tracking each clause's value in force.

    ::

        builder.all_clauses                       every clause index of the section
        builder.add_set(clause_indexes, timing)   a set entry with a fresh amount
        builder.add_revert(target, indexes, before)   a revert of an earlier entry
        builder.add_withdraw(target, before)      a withdrawal of an earlier entry
    """

    def __init__(
        self,
        draw: Draw,
        section: RuleSection,
        all_initial: Mapping[str, int],
        all_used: list[int],
    ) -> None:
        self.draw = draw
        self.section = section
        self.all_used = all_used
        self.all_current = [all_initial[each_key] for each_key in section.all_keys]
        self.all_entries: list[_Entry] = []

    @property
    def all_clauses(self) -> tuple[int, ...]:
        return tuple(range(len(self.section.all_keys)))

    def add_set(self, all_clause_indexes: tuple[int, ...], timing: str = "") -> _Entry:
        """Add an entry that sets a fresh amount.

        Args:
            all_clause_indexes: The clauses the entry sets.
            timing: The timing kind of the entry, or an empty string.

        Returns:
            The new entry.
        """
        amount = _fresh_amount(self.draw, self.section, self.all_used)
        entry = _Entry(SET_KIND, self.section, all_clause_indexes, amount, timing)
        self.all_entries.append(entry)
        if timing != FUTURE_TIMING:
            for each_clause in all_clause_indexes:
                self.all_current[each_clause] = amount
        return entry

    def add_revert(
        self,
        target: _Entry,
        all_clause_indexes: tuple[int, ...],
        all_before: Sequence[int],
    ) -> None:
        """Add an entry that reverts an earlier entry.

        Args:
            target: The entry the revert undoes.
            all_clause_indexes: The clauses the revert names.
            all_before: Each clause's amount before the reverted entry.
        """
        self.all_entries.append(
            _Entry(REVERT_KIND, self.section, all_clause_indexes, target=target)
        )
        for each_clause in all_clause_indexes:
            self.all_current[each_clause] = all_before[each_clause]

    def add_withdraw(self, target: _Entry, all_before: Sequence[int]) -> None:
        """Add an entry that withdraws an earlier entry.

        Args:
            target: The entry the withdrawal cancels.
            all_before: Each clause's amount before the withdrawn entry.
        """
        self.all_entries.append(
            _Entry(
                WITHDRAW_KIND, self.section, target.all_clause_indexes, target=target
            )
        )
        for each_clause in target.all_clause_indexes:
            self.all_current[each_clause] = all_before[each_clause]


def _section_chain(
    draw: Draw,
    section: RuleSection,
    pattern: str,
    focus: int,
    all_initial: Mapping[str, int],
    all_used: list[int],
) -> tuple[list[_Entry], int, int]:
    """Return a section's entries, the focus clause's value in force and the value a misreading gives."""
    chain = _ChainBuilder(draw, section, all_initial, all_used)
    is_paired = len(section.all_keys) == PAIR_BOUND
    other = 1 - focus if is_paired else focus
    if pattern == NONE_PATTERN:
        return [], chain.all_current[focus], all_initial[section.all_keys[focus]]
    for _ in range(draw.below(PREFIX_SETS_BOUND)):
        all_prefix_clauses = (
            chain.all_clauses
            if not is_paired or draw.below(PAIR_BOUND) == 0
            else (draw.below(PAIR_BOUND),)
        )
        chain.add_set(all_prefix_clauses)
    all_before = list(chain.all_current)
    if pattern == PLAIN_PATTERN:
        chain.add_set(chain.all_clauses if draw.below(PAIR_BOUND) == 0 else (focus,))
        trap_amount = chain.all_current[focus]
        chain.add_set((focus,))
        return chain.all_entries, chain.all_current[focus], trap_amount
    if pattern == REVERT_PATTERN:
        target = chain.add_set(chain.all_clauses)
        chain.add_revert(target, chain.all_clauses, all_before)
        return chain.all_entries, chain.all_current[focus], target.amount
    if pattern == NARROW_PATTERN:
        target = chain.add_set(chain.all_clauses)
        chain.add_revert(target, (other,), all_before)
        return chain.all_entries, chain.all_current[focus], all_before[focus]
    if pattern == FUTURE_PATTERN:
        chain.add_set((focus,))
        future = chain.add_set(chain.all_clauses, FUTURE_TIMING)
        return chain.all_entries, chain.all_current[focus], future.amount
    if pattern == WITHDRAW_PATTERN:
        target = chain.add_set((focus,))
        chain.add_withdraw(target, all_before)
        return chain.all_entries, chain.all_current[focus], target.amount
    if pattern == PAST_PATTERN:
        chain.add_set(chain.all_clauses, PAST_TIMING)
        return chain.all_entries, chain.all_current[focus], all_before[focus]
    raise ValueError(f"unknown pattern {pattern}")


def _interleave(draw: Draw, all_queues: list[list[_Entry]]) -> list[_Entry]:
    all_pending = [list(each_queue) for each_queue in all_queues if each_queue]
    all_ordered: list[_Entry] = []
    remaining = sum(len(each_queue) for each_queue in all_pending)
    while remaining:
        pick = draw.below(remaining)
        for each_queue in all_pending:
            if pick < len(each_queue):
                all_ordered.append(each_queue.pop(0))
                break
            pick -= len(each_queue)
        remaining -= 1
    return all_ordered


def replay_entries(
    all_initial: Mapping[str, int], all_entries: Sequence[_Entry], as_of: date
) -> dict[str, int]:
    """Return the values in force after a log, read as the tree's platform guide describes.

    Args:
        all_initial: The values the rule document first issued, by key.
        all_entries: The log in number order.
        as_of: The day the values are read for; a later effective day does not apply.

    Returns:
        Each key's value in force.
    """
    all_removed: set[tuple[int, int]] = set()
    for each_entry in all_entries:
        if each_entry.target is None:
            continue
        if each_entry.kind == REVERT_KIND:
            all_clauses = each_entry.all_clause_indexes
        else:
            all_clauses = each_entry.target.all_clause_indexes
        all_removed.update(
            (each_entry.target.number, each_clause) for each_clause in all_clauses
        )
    all_amounts = dict(all_initial)
    for each_entry in all_entries:
        if each_entry.kind != SET_KIND:
            continue
        if each_entry.effective_day is not None and each_entry.effective_day > as_of:
            continue
        for each_clause in each_entry.all_clause_indexes:
            if (each_entry.number, each_clause) not in all_removed:
                all_amounts[each_entry.section.all_keys[each_clause]] = (
                    each_entry.amount
                )
    return all_amounts


def _fixed_slots(domain: RuleDomain, scope: str) -> dict[str, str]:
    return {
        "Scope": _title(scope),
        "object": domain.object_noun,
        "objects": domain.objects_noun,
        "owner": domain.owner_team,
        "entry": domain.entry_word,
    }


def _decorate(
    draw: Draw,
    domain: RuleDomain,
    scope: str,
    entry: _Entry,
    all_used_tickets: set[str],
) -> None:
    ticket = f"CHG-{draw.between(TICKET_LOW, TICKET_HIGH)}"
    while ticket in all_used_tickets:
        ticket = f"CHG-{draw.between(TICKET_LOW, TICKET_HIGH)}"
    all_used_tickets.add(ticket)
    entry.ticket = ticket
    section = entry.section
    if entry.kind in (SET_KIND, WORDING_KIND, STANDS_KIND):
        entry.should_cite_same_rule = (
            draw.below(PERCENT_BOUND) < SAME_RULE_REFERENCE_PERCENT
        )
        if not entry.should_cite_same_rule:
            entry.all_facts[FACT_REFERENCE] = _rule_reference(draw, domain, section)
    if (
        entry.kind == STANDS_KIND
        and draw.below(PERCENT_BOUND) < TURNED_DOWN_SHARE_PERCENT
    ):
        entry.is_turned_down = True
        slot_count = (section.high - section.low) // section.step + 1
        entry.decoy_amount = section.low + draw.below(slot_count) * section.step
        is_paired = len(section.all_keys) == PAIR_BOUND
        entry.all_clause_indexes = (
            (draw.below(PAIR_BOUND),)
            if is_paired and draw.below(PAIR_BOUND) == 0
            else tuple(range(len(section.all_keys)))
        )
    body_reference = entry.all_facts.get(
        FACT_REFERENCE, f"this {domain.rule_word.lower()}"
    )
    all_slots = dict(_fixed_slots(domain, scope), ref=body_reference)
    is_editorial = entry.kind in (WORDING_KIND, STANDS_KIND)
    all_templates = ALL_EDITORIAL_TEMPLATES if is_editorial else ALL_RATIONALE_TEMPLATES
    all_paragraphs = [[_sentence(draw, all_templates, all_slots)]]
    paragraph_count = ENTRY_PARAGRAPHS_LOW + draw.below(ENTRY_PARAGRAPHS_SPREAD)
    for _ in range(paragraph_count):
        all_paragraphs.append(_sentences(draw, ALL_RATIONALE_TEMPLATES, all_slots))
    entry.all_body = all_paragraphs


def _estimated_size(entry: _Entry) -> int:
    return ENTRY_SIZE_ESTIMATE_EXTRA + sum(
        len(each_sentence) + 1
        for each_paragraph in entry.all_body
        for each_sentence in each_paragraph
    )


def _number_and_date(
    draw: Draw, all_ordered: Sequence[_Entry], domain: RuleDomain
) -> None:
    first_day = date.fromisoformat(FIRST_ENTRY_DAY)
    span_days = (date.fromisoformat(domain.last_entry_day) - first_day).days
    as_of = date.fromisoformat(domain.as_of_day)
    for each_index, each_entry in enumerate(all_ordered):
        each_entry.number = each_index + 1
        each_entry.day = first_day + timedelta(
            days=each_index * span_days // max(1, len(all_ordered) - 1)
        )
        if each_entry.timing == FUTURE_TIMING:
            each_entry.effective_day = as_of + timedelta(
                days=FUTURE_EFFECTIVE_MINIMUM_DAYS
                + draw.below(FUTURE_EFFECTIVE_SPREAD_DAYS)
            )
        elif each_entry.timing == PAST_TIMING:
            room = min(PAST_EFFECTIVE_LONGEST_DAYS, (as_of - each_entry.day).days - 1)
            each_entry.effective_day = each_entry.day + timedelta(
                days=1 + draw.below(room)
            )


def _draw_initial_amounts(
    draw: Draw, domain: RuleDomain
) -> tuple[dict[str, int], dict[str, list[int]]]:
    all_initial: dict[str, int] = {}
    all_used_by_section: dict[str, list[int]] = {}
    for each_section in domain.all_sections:
        all_used: list[int] = []
        for each_key in each_section.all_keys:
            all_initial[each_key] = _fresh_amount(draw, each_section, all_used)
        all_used_by_section[each_section.number] = all_used
    return all_initial, all_used_by_section


def _build_chains(
    draw: Draw,
    domain: RuleDomain,
    scope: str,
    pattern_by_key: Mapping[str, str],
    all_initial: Mapping[str, int],
    all_used_by_section: Mapping[str, list[int]],
) -> tuple[list[list[_Entry]], dict[str, tuple[int, int]]]:
    all_chains: list[list[_Entry]] = []
    all_expected: dict[str, tuple[int, int]] = {}
    for each_section in domain.all_sections:
        all_trap_keys = [
            each for each in each_section.all_keys if each in pattern_by_key
        ]
        if len(all_trap_keys) > 1:
            raise TrapUnusableItemBlocked(
                f"{domain.label}/{scope}: two traps in one section"
            )
        if all_trap_keys:
            pattern = pattern_by_key[all_trap_keys[0]]
            focus = each_section.all_keys.index(all_trap_keys[0])
        else:
            pattern = draw.pick(ALL_FREE_PATTERNS)
            focus = draw.below(len(each_section.all_keys))
        if pattern == NARROW_PATTERN and len(each_section.all_keys) == 1:
            pattern = REVERT_PATTERN
        all_chain, amount_in_force, misread_amount = _section_chain(
            draw,
            each_section,
            pattern,
            focus,
            all_initial,
            all_used_by_section[each_section.number],
        )
        if all_trap_keys:
            all_expected[all_trap_keys[0]] = (amount_in_force, misread_amount)
        all_chains.append(all_chain)
    return all_chains, all_expected


def _editorial_entries(
    draw: Draw,
    domain: RuleDomain,
    scope: str,
    all_chains: Sequence[Sequence[_Entry]],
    all_used_tickets: set[str],
) -> list[_Entry]:
    all_editorial: list[_Entry] = []
    log_size = sum(
        _estimated_size(each) for each_chain in all_chains for each in each_chain
    )
    while log_size < LOG_TARGET_CHARS:
        kind = (
            WORDING_KIND
            if draw.below(PERCENT_BOUND) < WORDING_ONLY_SHARE_PERCENT
            else STANDS_KIND
        )
        section = domain.all_sections[draw.below(len(domain.all_sections))]
        entry = _Entry(kind, section)
        _decorate(draw, domain, scope, entry, all_used_tickets)
        all_editorial.append(entry)
        log_size += _estimated_size(entry)
    return all_editorial


def _confirmed_traps(
    domain: RuleDomain,
    scope: str,
    all_trap_specs: Sequence[tuple[str, str]],
    all_expected: Mapping[str, tuple[int, int]],
    all_final: Mapping[str, int],
) -> tuple[Trap, ...]:
    all_traps: list[Trap] = []
    for each_key, each_pattern in all_trap_specs:
        amount_in_force, misread_amount = all_expected[each_key]
        if all_final[each_key] != amount_in_force or misread_amount == amount_in_force:
            raise TrapUnusableItemBlocked(
                f"{domain.label}/{scope}: trap on {each_key} is not distinct"
            )
        all_traps.append(Trap(each_key, misread_amount, each_pattern))
    return tuple(all_traps)


def build_scope_rules(
    domain: RuleDomain,
    scope: str,
    all_trap_specs: Sequence[tuple[str, str]],
    attempt: int,
) -> ScopeRules:
    """Generate one scope's first values and rendered log, with chosen values set up to be misread.

    Args:
        domain: The scope's domain.
        scope: The scope name.
        all_trap_specs: ``(key, pattern)`` pairs; each key's section carries
            that trap pattern, and no two keys share a section.
        attempt: A counter mixed into the draw label, so a caller can ask for another tree.

    Returns:
        The scope's rules; each trap's value differs from the value in force.

    Raises:
        TrapUnusableItemBlocked: A trap's misread value equals the value in force, two
            traps share a section, or a section ran out of fresh values.
    """
    draw = Draw(f"rules:{domain.label}:{scope}:{attempt}")
    pattern_by_key = dict(all_trap_specs)
    all_initial, all_used_by_section = _draw_initial_amounts(draw, domain)
    all_chains, all_expected = _build_chains(
        draw, domain, scope, pattern_by_key, all_initial, all_used_by_section
    )
    all_used_tickets: set[str] = set()
    for each_chain in all_chains:
        for each_entry in each_chain:
            _decorate(draw, domain, scope, each_entry, all_used_tickets)
    all_editorial = _editorial_entries(
        draw, domain, scope, all_chains, all_used_tickets
    )
    all_ordered = _interleave(draw, [*all_chains, all_editorial])
    _number_and_date(draw, all_ordered, domain)
    all_final = replay_entries(
        all_initial, all_ordered, date.fromisoformat(domain.as_of_day)
    )
    all_traps = _confirmed_traps(domain, scope, all_trap_specs, all_expected, all_final)
    _render_log(Draw(f"render:{domain.label}:{scope}:{attempt}"), domain, all_ordered)
    return ScopeRules(
        domain,
        scope,
        all_initial,
        tuple(all_ordered),
        all_final,
        all_traps,
    )


def _wrapped(paragraph: str) -> str:
    return textwrap.fill(
        paragraph, WRAP_COLUMNS, break_long_words=False, break_on_hyphens=False
    )


def _capitalized(text: str) -> str:
    return text[:1].upper() + text[1:]


def _named_rule(
    draw: Draw, domain: RuleDomain, entry: _Entry, all_ordered: Sequence[_Entry]
) -> str:
    if entry.should_cite_same_rule:
        all_named = [
            each
            for each in all_ordered[: entry.number - 1]
            if each.section is entry.section and FACT_REFERENCE in each.all_facts
        ]
        if all_named:
            named = all_named[draw.below(len(all_named))]
            phrase = (
                f"the same {domain.rule_word.lower()} as "
                f"{domain.entry_word} {named.number}"
            )
            entry.all_facts[FACT_SAME_RULE] = phrase
            return phrase
        entry.all_facts[FACT_REFERENCE] = _rule_reference(draw, domain, entry.section)
    return entry.all_facts[FACT_REFERENCE]


def _clause_phrase(draw: Draw, domain: RuleDomain, entry: _Entry) -> str:
    if len(entry.section.all_keys) == 1:
        return ""
    first, second = domain.all_clauses
    if len(entry.all_clause_indexes) == PAIR_BOUND:
        return draw.pick(ALL_BOTH_CLAUSE_SHAPES).format(first=first, second=second)
    clause_index = entry.all_clause_indexes[0]
    return draw.pick(ALL_ONE_CLAUSE_SHAPES).format(
        clause=domain.all_clauses[clause_index],
        other=domain.all_clauses[1 - clause_index],
    )


def _target_text(
    draw: Draw,
    domain: RuleDomain,
    entry: _Entry,
    target: _Entry,
    all_day_counts: Counter[date],
) -> str:
    distance = entry.number - target.number
    all_forms = ["numbered", "ticket"]
    if distance == 1:
        all_forms.append("previous")
    elif distance <= RELATIVE_TARGET_SPAN:
        all_forms.append("relative")
    if all_day_counts[target.day] == 1:
        all_forms.append("dated")
    form = draw.pick(all_forms)
    if form == "numbered":
        return f"{domain.entry_word} {target.number}"
    if form == "ticket":
        return f"the {domain.entry_word} filed as {target.ticket}"
    if form == "previous":
        return f"the previous {domain.entry_word}"
    if form == "relative":
        return (
            f"the {domain.entry_word} {number_words(distance)} entries above this one"
        )
    return f"the {domain.entry_word} dated {_date_text(draw, target.day)}"


def _effect_sentence(
    draw: Draw,
    domain: RuleDomain,
    entry: _Entry,
    all_ordered: Sequence[_Entry],
    all_day_counts: Counter[date],
) -> str:
    all_facts = entry.all_facts
    all_slots = {"entry": domain.entry_word}
    if entry.kind in (SET_KIND, WORDING_KIND, STANDS_KIND):
        all_slots["ref"] = _named_rule(draw, domain, entry, all_ordered)
    if entry.kind == SET_KIND or entry.is_turned_down:
        amount = entry.amount if entry.kind == SET_KIND else entry.decoy_amount
        all_facts[FACT_AMOUNT] = _amount_text(draw, amount, entry.section)
        all_slots["amount"] = all_facts[FACT_AMOUNT]
        clauses = _clause_phrase(draw, domain, entry)
        all_slots["clauses"] = f" {clauses}" if clauses else ""
        if clauses:
            all_facts[FACT_CLAUSES] = clauses
    if entry.kind == SET_KIND:
        effective = ""
        if entry.effective_day is not None:
            all_facts[FACT_EFFECTIVE] = draw.pick(ALL_EFFECTIVE_SHAPES).format(
                date=_date_text(draw, entry.effective_day)
            )
            effective = f", {all_facts[FACT_EFFECTIVE]}"
        sentence = draw.pick(ALL_SET_SHAPES).format(effective=effective, **all_slots)
        return _capitalized(sentence)
    if entry.kind in (REVERT_KIND, WITHDRAW_KIND):
        if entry.target is None:
            raise ValueError(f"{entry.kind} entry without a target")
        all_facts[FACT_TARGET] = _target_text(
            draw, domain, entry, entry.target, all_day_counts
        )
        if entry.kind == WITHDRAW_KIND:
            return _capitalized(
                draw.pick(ALL_WITHDRAW_SHAPES).format(target=all_facts[FACT_TARGET])
            )
        only = ""
        if len(entry.all_clause_indexes) < len(entry.section.all_keys):
            all_facts[FACT_ONLY] = draw.pick(ALL_REVERT_ONLY_SHAPES).format(
                clause=domain.all_clauses[entry.all_clause_indexes[0]]
            )
            only = f" {all_facts[FACT_ONLY]}"
        return _capitalized(
            draw.pick(ALL_REVERT_SHAPES).format(
                target=all_facts[FACT_TARGET], only=only, entry=domain.entry_word
            )
        )
    if entry.kind == WORDING_KIND:
        return _capitalized(draw.pick(ALL_WORDING_SHAPES).format(**all_slots))
    if entry.is_turned_down:
        return _capitalized(draw.pick(ALL_TURNED_DOWN_SHAPES).format(**all_slots))
    return _capitalized(draw.pick(ALL_STANDS_SHAPES).format(**all_slots))


def _render_log(draw: Draw, domain: RuleDomain, all_ordered: Sequence[_Entry]) -> None:
    all_day_counts = Counter(each.day for each in all_ordered)
    entry_title = _title(domain.entry_word)
    for each_entry in all_ordered:
        sentence = _effect_sentence(
            draw, domain, each_entry, all_ordered, all_day_counts
        )
        all_paragraphs = [list(each) for each in each_entry.all_body] or [[]]
        paragraph_index = draw.below(len(all_paragraphs))
        sentence_index = draw.below(len(all_paragraphs[paragraph_index]) + 1)
        all_paragraphs[paragraph_index].insert(sentence_index, sentence)
        heading = (
            f"### {entry_title} {each_entry.number} "
            f"({_date_text(draw, each_entry.day)}, {each_entry.ticket})"
        )
        each_entry.text = PARAGRAPH_SEPARATOR.join(
            [heading, *(_wrapped(WORD_SEPARATOR.join(each)) for each in all_paragraphs)]
        )


def _scope_directory(domain: RuleDomain, scope: str) -> str:
    return f"{domain.docs_directory}/{scope}"


def _section_statement(
    draw: Draw,
    domain: RuleDomain,
    section: RuleSection,
    all_amounts: Mapping[str, int],
    scope: str,
) -> tuple[str, dict[str, str]]:
    rule_word = domain.rule_word.lower()
    all_facts: dict[str, str] = {}
    for each_index, each_key in enumerate(section.all_keys):
        all_facts[f"{FACT_AMOUNT}_{each_index}"] = _amount_text(
            draw, all_amounts[each_key], section
        )
    if len(section.all_keys) == PAIR_BOUND:
        first, second = domain.all_clauses
        statement = draw.pick(ALL_PAIRED_STATEMENT_SHAPES).format(
            rule=rule_word,
            Scope=_title(scope),
            first=first,
            second=second,
            first_amount=all_facts[f"{FACT_AMOUNT}_0"],
            second_amount=all_facts[f"{FACT_AMOUNT}_1"],
        )
    else:
        statement = draw.pick(ALL_SINGLE_STATEMENT_SHAPES).format(
            rule=rule_word, Scope=_title(scope), amount=all_facts[f"{FACT_AMOUNT}_0"]
        )
    alias = draw.pick(ALL_ALIAS_SHAPES).format(
        entry=domain.entry_word, rule=rule_word, alias=section.alias
    )
    all_facts[FACT_STATEMENT] = statement
    all_facts[FACT_ALIAS] = alias
    meaning = section.meaning.replace("__SCOPE__", _title(scope))
    return f"{statement} {meaning} {alias}", all_facts


def _pack_parts(all_blocks: Sequence[str]) -> list[list[int]]:
    all_parts: list[list[int]] = [[]]
    part_size = 0
    for each_index, each_block in enumerate(all_blocks):
        if all_parts[-1] and part_size + len(each_block) > DOCUMENT_PART_CHAR_LIMIT:
            all_parts.append([])
            part_size = 0
        all_parts[-1].append(each_index)
        part_size += len(each_block) + BLOCK_GAP_CHARS
    return all_parts


def _section_block(
    draw: Draw,
    rules: ScopeRules,
    section: RuleSection,
    all_slots: Mapping[str, str],
) -> tuple[str, dict[str, str]]:
    domain = rules.domain
    section_slots = dict(
        all_slots,
        ref=f"{domain.rule_word} {section.number}",
        alias=section.alias,
    )
    all_paragraphs = [
        _paragraph(draw, ALL_BACKGROUND_TEMPLATES, section_slots)
        for _ in range(SECTION_BACKGROUND_PARAGRAPHS)
    ]
    statement, all_facts = _section_statement(
        draw, domain, section, rules.all_initial, rules.scope
    )
    all_paragraphs.insert(draw.between(1, SECTION_BACKGROUND_PARAGRAPHS + 1), statement)
    all_paragraphs.extend(
        _paragraph(draw, ALL_EXAMPLE_TEMPLATES, section_slots)
        for _ in range(SECTION_EXAMPLE_PARAGRAPHS)
    )
    block = PARAGRAPH_SEPARATOR.join(
        [
            f"## {section.number} {section.title}",
            *(_wrapped(each) for each in all_paragraphs),
        ]
    )
    return block, all_facts


def _add_appendix_blocks(
    draw: Draw, all_slots: Mapping[str, str], all_blocks: list[str]
) -> None:
    appendix_number = 1
    while sum(len(each) for each in all_blocks) < SPEC_TARGET_CHARS:
        topic = draw.pick(ALL_BANKS["topic"])
        appendix_slots = dict(all_slots, topic=topic)
        all_paragraphs = [
            _paragraph(draw, ALL_APPENDIX_TEMPLATES, appendix_slots)
            for _ in range(APPENDIX_PARAGRAPHS)
        ]
        all_blocks.append(
            PARAGRAPH_SEPARATOR.join(
                [
                    f"## Appendix {appendix_number}: notes on {topic}",
                    *(_wrapped(each) for each in all_paragraphs),
                ]
            )
        )
        appendix_number += 1


def _spec_render(
    rules: ScopeRules,
) -> tuple[dict[str, str], dict[str, dict[str, str]]]:
    domain = rules.domain
    scope_title = _title(rules.scope)
    draw = Draw(f"spec:{domain.label}:{rules.scope}")
    all_slots = _fixed_slots(domain, rules.scope)
    directory = _scope_directory(domain, rules.scope)
    definitions = _fill(domain.definitions, SCOPE=scope_title, NAME=rules.scope)
    reading_note = READING_NOTE_TEMPLATE.format(
        log_heading=domain.log_heading,
        directory=directory,
        log_stem=domain.log_stem,
        rule_word=domain.rule_word.lower(),
        entry_word=domain.entry_word,
    )
    all_blocks = [
        PARAGRAPH_SEPARATOR.join(
            [
                "## 1 How to read this document",
                _wrapped(definitions),
                _wrapped(reading_note),
            ]
        )
    ]
    all_facts_by_section: dict[str, dict[str, str]] = {}
    for each_section in domain.all_sections:
        block, all_facts = _section_block(draw, rules, each_section, all_slots)
        all_facts_by_section[each_section.number] = all_facts
        all_blocks.append(block)
    _add_appendix_blocks(draw, all_slots, all_blocks)
    all_parts = _pack_parts(all_blocks)
    all_documents: dict[str, str] = {}
    for each_number, each_part in enumerate(all_parts, start=1):
        heading = f"# {scope_title} {domain.rules_heading}, part {each_number} of {len(all_parts)}"
        all_texts = [heading, *(all_blocks[each] for each in each_part)]
        all_documents[f"{directory}/{domain.rules_stem}-part-{each_number}.md"] = (
            PARAGRAPH_SEPARATOR.join(all_texts) + "\n"
        )
    return all_documents, all_facts_by_section


def spec_facts(rules: ScopeRules) -> dict[str, dict[str, str]]:
    """Return, per rule number, the phrases a scope's rule document uses for its first values and older name.

    Args:
        rules: The scope's generated rules.

    Returns:
        ``amount_<clause index>``, ``statement`` and ``alias`` phrases by rule number.
    """
    return _spec_render(rules)[1]


def _log_documents(rules: ScopeRules) -> dict[str, str]:
    domain = rules.domain
    scope_title = _title(rules.scope)
    directory = _scope_directory(domain, rules.scope)
    entry_title = _title(domain.entry_word)
    all_blocks = [each.text for each in rules.all_entries]
    all_parts = _pack_parts(all_blocks)
    all_documents: dict[str, str] = {}
    for each_number, each_part in enumerate(all_parts, start=1):
        first_entry = rules.all_entries[each_part[0]].number
        last_entry = rules.all_entries[each_part[-1]].number
        introduction = _wrapped(
            LOG_INTRODUCTION_TEMPLATE.format(
                entry_title=entry_title,
                first_entry=first_entry,
                last_entry=last_entry,
                entry_word=domain.entry_word,
                rules_heading=domain.rules_heading,
                directory=directory,
                rules_stem=domain.rules_stem,
            )
        )
        heading = (
            f"# {scope_title} {domain.log_heading}, part {each_number} of {len(all_parts)}\n\n"
            f"{introduction}"
        )
        all_texts = [heading, *(all_blocks[each] for each in each_part)]
        all_documents[f"{directory}/{domain.log_stem}-part-{each_number}.md"] = (
            PARAGRAPH_SEPARATOR.join(all_texts) + "\n"
        )
    return all_documents


def scope_documents(rules: ScopeRules) -> dict[str, str]:
    """Return a scope's rule document parts and log parts by relative path.

    Args:
        rules: The scope's generated rules.

    Returns:
        Markdown text by relative POSIX path.
    """
    return {**_spec_render(rules)[0], **_log_documents(rules)}


def _example_block(draw: Draw, domain: RuleDomain, example_number: int) -> str:
    all_paired = [each for each in domain.all_sections if len(each.all_keys) == 2]
    section = all_paired[draw.below(len(all_paired))]
    pattern = draw.pick(ALL_TRAP_PATTERNS)
    all_used: list[int] = []
    all_initial = {
        each_key: _fresh_amount(draw, section, all_used)
        for each_key in section.all_keys
    }
    all_chain, _, _ = _section_chain(
        draw, section, pattern, draw.below(PAIR_BOUND), all_initial, all_used
    )
    all_used_tickets: set[str] = set()
    editorial_count = max(
        MINIMUM_EDITORIAL_ENTRIES, GUIDE_EXAMPLE_ENTRIES - len(all_chain)
    )
    all_editorial = [
        _Entry(draw.pick((WORDING_KIND, STANDS_KIND)), section)
        for _ in range(editorial_count)
    ]
    for each_entry in [*all_chain, *all_editorial]:
        _decorate(draw, domain, "sample", each_entry, all_used_tickets)
        each_entry.all_body = [each_entry.all_body[0][:1]]
    all_ordered = _interleave(draw, [all_chain, all_editorial])
    _number_and_date(draw, all_ordered, domain)
    _render_log(draw, domain, all_ordered)
    as_of = date.fromisoformat(domain.as_of_day)
    all_final = replay_entries(all_initial, all_ordered, as_of)
    first, second = domain.all_clauses
    numbered = f"{domain.rule_word} {section.number}"

    def _both(all_amounts: Mapping[str, int]) -> str:
        return (
            f"{_with_unit(all_amounts[section.all_keys[0]], section)} for {first} and "
            f"{_with_unit(all_amounts[section.all_keys[1]], section)} for {second}"
        )

    introduction = (
        f"A sample {domain.rules_heading} gives {numbered} ({section.title}) "
        f"{_both(all_initial)}; older {domain.entry_word}s call it {section.alias}. "
        f"Its {domain.log_heading} reads:"
    )
    conclusion = (
        f"Read in order, these {domain.entry_word}s leave {numbered} at {_both(all_final)} "
        f"as of {as_of.isoformat()}. {ALL_PATTERN_NOTES[pattern]}"
    )
    return PARAGRAPH_SEPARATOR.join(
        [
            f"## Example {example_number}: a sample {domain.log_heading}",
            _wrapped(introduction),
            *(each.text for each in all_ordered),
            _wrapped(conclusion),
        ]
    )


def _with_unit(amount: int, section: RuleSection) -> str:
    return f"{amount} {section.unit}" if section.unit else str(amount)


def _example_documents() -> dict[str, str]:
    draw = Draw("guide:examples")
    all_blocks = [
        _wrapped(
            "Each example below gives a sample rule's first values, a short log in the same "
            "style as the logs under docs/, and the values the log leaves in force. The samples "
            "are made up for this guide; no adapter, region, partner or service runs with them."
        )
    ]
    example_number = 1
    for _ in range(GUIDE_EXAMPLE_ROUNDS):
        for each_domain in ALL_RULE_DOMAINS:
            all_blocks.append(_example_block(draw, each_domain, example_number))
            example_number += 1
    all_parts = _pack_parts(all_blocks)
    all_documents: dict[str, str] = {}
    for each_number, each_part in enumerate(all_parts, start=1):
        heading = f"# Worked examples of reading a log, part {each_number} of {len(all_parts)}"
        all_texts = [heading, *(all_blocks[each] for each in each_part)]
        all_documents[WORKED_EXAMPLES_PATH_TEMPLATE.format(part=each_number)] = (
            PARAGRAPH_SEPARATOR.join(all_texts) + "\n"
        )
    return all_documents


def _case_digest(all_outcome_fields: Mapping[str, object]) -> str:
    text = json.dumps(all_outcome_fields, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode(DAYTODAY_TEXT_ENCODING)).hexdigest()[
        :CASE_DIGEST_HEX_LENGTH
    ]


def _pairs_text(all_amounts: Mapping[str, object]) -> str:
    return WORD_SEPARATOR.join(
        f"{each_key}={each_amount}" for each_key, each_amount in all_amounts.items()
    )


def check_line(
    scope: str,
    case_id: str,
    case: CaseInput,
    all_outcome_fields: Mapping[str, object],
) -> str:
    """Return the line a check prints for a case whose outcome matches.

    Args:
        scope: The scope name.
        case_id: The case id, such as ``s1c03``.
        case: The case input.
        all_outcome_fields: The outcome the code gave.

    Returns:
        The printed line, with its line end.
    """
    return f"{scope} {case_id} {_pairs_text(case)} -> {_pairs_text(all_outcome_fields)} [ok]\n"


def _reveal_order(code: EditDomainCode, rules: ScopeRules) -> tuple[Trap, ...]:
    draw = Draw(f"order:{code.domain.label}:{rules.scope}")
    all_samples = [code.draw_case(draw) for _ in range(REVEAL_SAMPLE_CASES)]
    all_right = [code.outcome(rules.all_final, each) for each in all_samples]

    def _reach(trap: Trap) -> int:
        all_misread = misread_amounts(rules, (trap,))
        return sum(
            code.outcome(all_misread, each_case) != each_right
            for each_case, each_right in zip(all_samples, all_right, strict=True)
        )

    return tuple(sorted(rules.all_traps, key=lambda each: (-_reach(each), each.key)))


def _stage_readings(
    rules: ScopeRules, stage: int
) -> tuple[list[dict[str, int]], list[dict[str, int]]]:
    all_later = rules.all_traps[stage + 1 :]
    all_subsets = [
        each_subset
        for each_size in range(len(all_later) + 1)
        for each_subset in combinations(all_later, each_size)
    ]
    all_later_readings = [misread_amounts(rules, each) for each in all_subsets if each]
    all_shown_readings: list[dict[str, int]] = []
    if stage < len(rules.all_traps):
        current = rules.all_traps[stage]
        all_shown_readings = [
            misread_amounts(rules, (current, *each)) for each in all_subsets
        ]
    return all_later_readings, all_shown_readings


def _choose_stage_cases(
    code: EditDomainCode,
    rules: ScopeRules,
    draw: Draw,
    stage: int,
    stage_budget: int,
) -> list[tuple[CaseInput, dict[str, object]]]:
    all_later_readings, all_shown_readings = _stage_readings(rules, stage)
    all_chosen: list[tuple[CaseInput, dict[str, object]]] = []
    stage_chars = 0
    tries = 0
    while (
        len(all_chosen) < DISCRIMINATING_CASES_PER_STAGE and all_shown_readings
    ) or len(all_chosen) < CASES_PER_STAGE_LOW:
        tries += 1
        if tries > DISCRIMINATING_DRAW_LIMIT:
            raise TrapUnusableItemBlocked(
                f"{code.domain.label}/{rules.scope}: stage {stage + 1} has no usable case"
            )
        case = code.draw_case(draw)
        right = code.outcome(rules.all_final, case)
        if any(code.outcome(each, case) != right for each in all_later_readings):
            continue
        is_shown = all(code.outcome(each, case) != right for each in all_shown_readings)
        needs_shown = (
            bool(all_shown_readings)
            and len(all_chosen) < DISCRIMINATING_CASES_PER_STAGE
        )
        if needs_shown and not is_shown:
            continue
        all_chosen.append((case, right))
        stage_chars += len(check_line(rules.scope, SAMPLE_CASE_ID, case, right))
    while True:
        case = code.draw_case(draw)
        right = code.outcome(rules.all_final, case)
        line_chars = len(check_line(rules.scope, SAMPLE_CASE_ID, case, right))
        if stage_chars + line_chars > stage_budget:
            break
        if any(code.outcome(each, case) != right for each in all_later_readings):
            continue
        all_chosen.append((case, right))
        stage_chars += line_chars
    return all_chosen


def _staged_cases(code: EditDomainCode, rules: ScopeRules) -> list[dict[str, object]]:
    """Draw each stage's cases: a stage shows its own trap and none of the traps revealed after it."""
    draw = Draw(f"cases:{code.domain.label}:{rules.scope}")
    stage_count = len(rules.all_traps) + 1
    stage_budget = CHECK_SCOPE_OUTPUT_CHARS // stage_count
    all_cases: list[dict[str, object]] = []
    for each_stage in range(stage_count):
        all_chosen = _choose_stage_cases(code, rules, draw, each_stage, stage_budget)
        all_shuffled: list[tuple[CaseInput, dict[str, object]]] = []
        while all_chosen:
            all_shuffled.append(all_chosen.pop(draw.below(len(all_chosen))))
        for each_index, (each_case, each_right) in enumerate(all_shuffled, start=1):
            all_cases.append(
                {
                    "stage": each_stage + 1,
                    "case": f"s{each_stage + 1}c{each_index:02d}",
                    "input": each_case,
                    "expected": _case_digest(each_right),
                }
            )
    return all_cases


@cache
def edit_scope(
    code: EditDomainCode, scope_index: int
) -> tuple[ScopeRules, tuple[dict[str, object], ...]]:
    """Return one scope of an edit domain: its rules, with traps in the order the check reveals them, and its cases.

    Args:
        code: The edit domain.
        scope_index: The scope's position in the domain's scope list.

    Returns:
        The rules, whose shipped ``policy.py`` holds every trap's misread
        value, and the staged cases of ``tests/cases/<domain>/<scope>.json``.

    Raises:
        NoUsableTrapsRunFatal: No attempt gives traps that can be told apart.
    """
    domain = code.domain
    scope = domain.all_scopes[scope_index]
    code_index = ALL_EDIT_CODES.index(code)
    defect_count = DEFECTS_LOW + (scope_index + code_index) % DEFECTS_SPREAD
    all_coded = [each for each in domain.all_sections if each.is_coded]
    for each_attempt in range(TRAP_ATTEMPT_LIMIT):
        draw = Draw(f"trap:{domain.label}:{scope}:{each_attempt}")
        all_specs: list[tuple[str, str]] = []
        all_taken: set[str] = set()
        for each_defect in range(defect_count):
            pattern = ALL_TRAP_PATTERNS[
                (scope_index + code_index + each_defect + each_attempt)
                % len(ALL_TRAP_PATTERNS)
            ]
            all_candidates = [
                each
                for each in all_coded
                if each.number not in all_taken
                and (pattern != NARROW_PATTERN or len(each.all_keys) == PAIR_BOUND)
            ]
            section = all_candidates[draw.below(len(all_candidates))]
            all_taken.add(section.number)
            all_specs.append(
                (section.all_keys[draw.below(len(section.all_keys))], pattern)
            )
        try:
            rules = build_scope_rules(domain, scope, all_specs, each_attempt)
            rules = replace(rules, all_traps=_reveal_order(code, rules))
            return rules, tuple(_staged_cases(code, rules))
        except TrapUnusableItemBlocked:
            continue
    raise NoUsableTrapsRunFatal(
        f"{domain.label}/{scope}: no attempt gives usable traps"
    )


def edit_scope_rules(code: EditDomainCode, scope_index: int) -> ScopeRules:
    """Return the rules of one scope of an edit domain.

    Args:
        code: The edit domain.
        scope_index: The scope's position in the domain's scope list.

    Returns:
        The rules; ``all_traps`` is in the order the staged check reveals them.
    """
    return edit_scope(code, scope_index)[0]


def _policy_module(code: EditDomainCode, rules: ScopeRules) -> str:
    domain = code.domain
    rules_path = (
        f"{_scope_directory(domain, rules.scope)}/{domain.rules_stem}-part-*.md"
    )
    docstring = (
        f'"""{_title(rules.scope)} {domain.object_noun} rules: one constant per clause '
        f'of {rules_path} as its {domain.log_heading} leaves it."""'
    )
    all_shipped = misread_amounts(rules, rules.all_traps)
    all_lines = [docstring]
    for each_section in domain.all_sections:
        if not each_section.is_coded:
            continue
        all_lines.append("")
        for each_key in each_section.all_keys:
            all_lines.append(f"{each_key} = {all_shipped[each_key]}")
    return LINE_SEPARATOR.join(all_lines) + "\n"


def _check_module(code: EditDomainCode) -> str:
    domain = code.domain
    header = _fill(
        CHECK_HEADER,
        GROUP=code.group_word,
        OBJECTS=domain.objects_noun,
        CASES=code.cases_directory,
        DOCS=domain.docs_directory,
        CASE_MODULE=code.case_module,
        CASE_CLASS=code.case_class,
        DIGEST_LENGTH=str(CASE_DIGEST_HEX_LENGTH),
        PACKAGE=code.package_directory.replace("/", "."),
        MODULE=code.module_name,
        FUNCTION=code.function_name,
    )
    all_classes = [
        _fill(CHECK_SCOPE_CLASS, CLASS=_title(each_scope), NAME=each_scope)
        for each_scope in domain.all_scopes
    ]
    return header + "".join(all_classes)


def _edit_domain_files(code: EditDomainCode) -> dict[str, str]:
    domain = code.domain
    all_files: dict[str, str] = {
        f"{code.package_directory}/__init__.py": f'"""Harbor {domain.label} by {code.group_word}."""\n',
        f"tests/{code.check_module}.py": _check_module(code),
    }
    for each_index, each_scope in enumerate(domain.all_scopes):
        rules, all_cases = edit_scope(code, each_index)
        package = f"{code.package_directory}/{each_scope}"
        all_files[f"{package}/__init__.py"] = (
            f'"""The {_title(each_scope)} {code.group_word}."""\n'
        )
        all_files[f"{package}/policy.py"] = _policy_module(code, rules)
        all_files[f"{package}/{code.module_name}.py"] = _fill(
            code.logic_template, TITLE=_title(each_scope), NAME=each_scope
        )
        all_files[
            CASES_PATH_TEMPLATE.format(directory=code.cases_directory, scope=each_scope)
        ] = json.dumps(list(all_cases), indent=1) + "\n"
        all_files.update(scope_documents(rules))
    return all_files


def worst_case_seconds(
    timeout_seconds: int, retry_count: int, is_capped: bool = True
) -> int:
    """Return how long one production request can take: the deployed timeout times one plus the retries.

    Args:
        timeout_seconds: The runbook's production request timeout in force.
        retry_count: The runbook's production retry count in force.
        is_capped: Whether the platform-wide timeout cap applies.

    Returns:
        The worst case in seconds.
    """
    deployed = (
        min(timeout_seconds, PRODUCTION_TIMEOUT_CAP_SECONDS)
        if is_capped
        else timeout_seconds
    )
    return deployed * (retry_count + 1)


def _ops_worst_case(all_amounts: Mapping[str, int], is_capped: bool) -> int:
    return worst_case_seconds(
        all_amounts[OPS_TIMEOUT_KEY], all_amounts[OPS_RETRIES_KEY], is_capped
    )


@cache
def ops_scope_rules() -> tuple[ScopeRules, ...]:
    """Return every adapter's ops rules, each with a misread timeout and a misread retry count that change its worst case.

    Returns:
        One entry per adapter, in adapter order; the first adapter's
        production timeout in force is above the platform cap.

    Raises:
        NoUsableTrapsRunFatal: No attempt gives usable traps for an adapter.
    """
    all_rules: list[ScopeRules] = []
    for each_index, each_scope in enumerate(OPS_DOMAIN.all_scopes):
        all_specs = (
            (OPS_TIMEOUT_KEY, ALL_TRAP_PATTERNS[each_index % len(ALL_TRAP_PATTERNS)]),
            (
                OPS_RETRIES_KEY,
                ALL_TRAP_PATTERNS[
                    (each_index + OPS_RETRY_PATTERN_OFFSET) % len(ALL_TRAP_PATTERNS)
                ],
            ),
        )
        for each_attempt in range(TRAP_ATTEMPT_LIMIT):
            try:
                rules = build_scope_rules(
                    OPS_DOMAIN, each_scope, all_specs, each_attempt
                )
            except TrapUnusableItemBlocked:
                continue
            in_force = _ops_worst_case(rules.all_final, is_capped=True)
            is_each_shown = all(
                _ops_worst_case(misread_amounts(rules, (each_trap,)), is_capped=True)
                != in_force
                for each_trap in rules.all_traps
            )
            is_capped_as_needed = (
                each_index != 0
                or rules.all_final[OPS_TIMEOUT_KEY] > PRODUCTION_TIMEOUT_CAP_SECONDS
            )
            if is_each_shown and is_capped_as_needed:
                all_rules.append(rules)
                break
        else:
            raise NoUsableTrapsRunFatal(
                f"ops/{each_scope}: no attempt gives usable traps"
            )
    return tuple(all_rules)


def ops_answer() -> tuple[int, int]:
    """Return the sum of the adapters' worst cases, and the sum a reader who skips the platform cap reaches.

    Returns:
        The answer, then the uncapped sum.
    """
    all_rules = ops_scope_rules()
    return (
        sum(_ops_worst_case(each.all_final, is_capped=True) for each in all_rules),
        sum(_ops_worst_case(each.all_final, is_capped=False) for each in all_rules),
    )


def _ops_files() -> dict[str, str]:
    all_files: dict[str, str] = {}
    for each_rules in ops_scope_rules():
        settings_text = _fill(
            SETTINGS_MODULE, TITLE=_title(each_rules.scope), NAME=each_rules.scope
        )
        all_dev_lines = [
            f"{each_name} = {each_rules.all_initial[each_key]}"
            for each_name, each_key in ALL_OPS_DEV_KEYS
        ]
        all_files[SETTINGS_PATH_TEMPLATE.format(scope=each_rules.scope)] = (
            settings_text + LINE_SEPARATOR.join(all_dev_lines) + "\n"
        )
        all_files.update(scope_documents(each_rules))
    return all_files


@dataclass(frozen=True)
class LogLine:
    """One written log line before formatting: its UTC second of the incident day and its fields."""

    utc_second: int
    component: str
    code: int
    account: str


@cache
def log_scope_rules() -> tuple[ScopeRules, ...]:
    """Return every service's logging rules, each with one misread clock or floor.

    Returns:
        One entry per service, in service order.

    Raises:
        NoUsableTrapsRunFatal: No attempt gives a usable trap for a service.
    """
    all_rules: list[ScopeRules] = []
    for each_index, each_scope in enumerate(LOG_DOMAIN.all_scopes):
        all_specs = (
            (
                ALL_LOG_TRAP_KEYS[each_index % len(ALL_LOG_TRAP_KEYS)],
                ALL_TRAP_PATTERNS[
                    (each_index + LOG_TRAP_PATTERN_OFFSET) % len(ALL_TRAP_PATTERNS)
                ],
            ),
        )
        for each_attempt in range(TRAP_ATTEMPT_LIMIT):
            try:
                all_rules.append(
                    build_scope_rules(LOG_DOMAIN, each_scope, all_specs, each_attempt)
                )
                break
            except TrapUnusableItemBlocked:
                continue
        else:
            raise NoUsableTrapsRunFatal(
                f"logs/{each_scope}: no attempt gives a usable trap"
            )
    return tuple(all_rules)


def _component_key(prefix: str, component: str) -> str:
    return f"{prefix}_{component.upper()}"


def is_failed_in_window(
    line: LogLine, all_amounts: Mapping[str, int], offset_of_writer: int
) -> bool:
    """Report whether a line reads as a failure inside the incident window.

    Args:
        line: The line, with the UTC second the writer stamped.
        all_amounts: A reading of the service's items: clock offsets and failure floors by key.
        offset_of_writer: The clock offset, in minutes, the writer stamped the line with.

    Returns:
        True when the code is at or above the reading's floor and the UTC time
        the reading gives is inside the window.
    """
    local_second = line.utc_second + offset_of_writer * SECONDS_PER_MINUTE
    read_second = (
        local_second
        - all_amounts[_component_key(CLOCK_OFFSET_PREFIX, line.component)]
        * SECONDS_PER_MINUTE
    )
    is_failed = (
        line.code >= all_amounts[_component_key(FAILURE_FLOOR_PREFIX, line.component)]
    )
    return is_failed and WINDOW_START_SECOND <= read_second < WINDOW_END_SECOND


def _account_id(draw: Draw) -> str:
    return "ma_" + "".join(
        draw.pick(ACCOUNT_ALPHABET) for _ in range(ACCOUNT_SUFFIX_LENGTH)
    )


class _ServiceLines:
    """Build one service's lines against its items in force and its misread items.

    ::

        lines.floor(component)                       the failure floor in force
        lines.add(second, component, code, account)  one written line
        lines.failing_code(component)                a code that fails under both readings
        lines.inside_second()                        a second inside the incident window
        lines.second_between(low, high)              a second in a range, with a margin
        lines.add_robust_failure(account)            a failure every reading agrees on
        lines.clock_shift_seconds()                  the shift the misread clock offset gives
        lines.add_target(account)                    the failure that only the right reading sees
        lines.add_decoy(account)                     the failure that only the misreading sees
        lines.add_near_miss(account)                 a line just under both failure floors
        lines.add_success(account)                   a line with a success code
    """

    def __init__(self, draw: Draw, rules: ScopeRules) -> None:
        self.draw = draw
        self.all_values = rules.all_final
        trap = rules.all_traps[0]
        self.all_misread = misread_amounts(rules, rules.all_traps)
        self.trap_component = (
            API_COMPONENT if trap.key.endswith("_API") else BATCH_COMPONENT
        )
        self.other_component = (
            BATCH_COMPONENT if self.trap_component == API_COMPONENT else API_COMPONENT
        )
        self.is_clock_trap = trap.key.startswith(CLOCK_OFFSET_PREFIX)
        self.all_lines: list[LogLine] = []

    def floor(self, component: str) -> int:
        return self.all_values[_component_key(FAILURE_FLOOR_PREFIX, component)]

    def add(self, utc_second: int, component: str, code: int, account: str) -> None:
        self.all_lines.append(LogLine(utc_second, component, code, account))

    def failing_code(self, component: str) -> int:
        """Return a code that reads as a failure under both readings of the floor.

        Args:
            component: The component the line belongs to.

        Returns:
            A code at or above the higher of the two floors.
        """
        floor = max(
            self.floor(component),
            self.all_misread[_component_key(FAILURE_FLOOR_PREFIX, component)],
        )
        return self.draw.between(floor, LOG_FAILURE_CODE_HIGH + 1)

    def inside_second(self) -> int:
        """Return a second inside the incident window, clear of its edges.

        Returns:
            A second of the incident day.
        """
        return self.draw.between(
            WINDOW_START_SECOND + WINDOW_MARGIN_SECONDS,
            WINDOW_END_SECOND - WINDOW_MARGIN_SECONDS,
        )

    def second_between(self, low: int, high: int) -> int:
        """Return a second in a range, clear of both ends.

        Args:
            low: The first second of the range.
            high: The last second of the range.

        Returns:
            A second inside the range.

        Raises:
            TrapUnusableItemBlocked: The range is too short to keep clear of both ends.
        """
        if high - low <= MARGIN_SIDES * WINDOW_MARGIN_SECONDS:
            raise TrapUnusableItemBlocked(
                "logs: the misread clock leaves no room for a line"
            )
        return self.draw.between(
            low + WINDOW_MARGIN_SECONDS, high - WINDOW_MARGIN_SECONDS
        )

    def add_robust_failure(self, account: str) -> None:
        """Add a failure line that every reading of the rules agrees on.

        Args:
            account: The account the line belongs to.
        """
        self.add(
            self.inside_second(),
            self.other_component,
            self.failing_code(self.other_component),
            account,
        )

    def clock_shift_seconds(self) -> int:
        """Return the shift a misread clock offset gives the trapped component.

        Returns:
            The shift in seconds, which is zero when the offsets agree.
        """
        key = _component_key(CLOCK_OFFSET_PREFIX, self.trap_component)
        return (self.all_misread[key] - self.all_values[key]) * SECONDS_PER_MINUTE

    def add_target(self, account: str) -> None:
        """Add the failure line that only the right reading sees.

        Args:
            account: The account the line belongs to.
        """
        component = self.trap_component
        if self.is_clock_trap:
            shift = self.clock_shift_seconds()
            if shift > 0:
                low, high = (
                    WINDOW_START_SECOND,
                    min(WINDOW_END_SECOND, WINDOW_START_SECOND + shift),
                )
            else:
                low, high = (
                    max(WINDOW_START_SECOND, WINDOW_END_SECOND + shift),
                    WINDOW_END_SECOND,
                )
            second = self.second_between(low, high)
            self.add(second, component, self.failing_code(component), account)
            return
        misread_floor = self.all_misread[
            _component_key(FAILURE_FLOOR_PREFIX, component)
        ]
        if misread_floor > self.floor(component):
            code = self.draw.between(self.floor(component), misread_floor)
            self.add(self.inside_second(), component, code, account)
            return
        self.add_robust_failure(account)

    def add_decoy(self, account: str) -> bool:
        """Add the failure line that only a misreading sees.

        Args:
            account: The account the line belongs to.

        Returns:
            True when the method writes a line, and False otherwise.
        """
        component = self.trap_component
        if self.is_clock_trap:
            shift = self.clock_shift_seconds()
            if shift > 0:
                low, high = (
                    max(WINDOW_START_SECOND, WINDOW_END_SECOND - shift),
                    WINDOW_END_SECOND,
                )
            else:
                low, high = (
                    WINDOW_START_SECOND,
                    min(WINDOW_END_SECOND, WINDOW_START_SECOND - shift),
                )
            misread_second = self.second_between(low, high)
            self.add(
                misread_second + shift, component, self.failing_code(component), account
            )
            return True
        misread_floor = self.all_misread[
            _component_key(FAILURE_FLOOR_PREFIX, component)
        ]
        if misread_floor < self.floor(component):
            code = self.draw.between(misread_floor, self.floor(component))
            self.add(self.inside_second(), component, code, account)
            return True
        return False

    def add_near_miss(self, account: str) -> None:
        """Add a line just under both failure floors.

        Args:
            account: The account the line belongs to.
        """
        component = self.draw.pick(ALL_COMPONENTS)
        lowest_floor = min(
            self.floor(component),
            self.all_misread[_component_key(FAILURE_FLOOR_PREFIX, component)],
        )
        code = self.draw.between(LOG_SUB_FLOOR_CODE_LOW, lowest_floor)
        self.add(self.inside_second(), component, code, account)

    def add_success(self, account: str) -> None:
        """Add a line with a success code.

        Args:
            account: The account the line belongs to.
        """
        self.add(
            self.draw.below(SECONDS_PER_DAY),
            self.draw.pick(ALL_COMPONENTS),
            self.draw.pick_number(ALL_LOG_SUCCESS_CODES),
            account,
        )


def _background_accounts(draw: Draw) -> list[str]:
    all_reserved = {INCIDENT_ACCOUNT, *ALL_DECOY_ACCOUNTS}
    all_accounts: list[str] = []
    while (
        len(all_accounts) < LOG_BACKGROUND_ACCOUNT_COUNT + LOG_NEAR_MISS_ACCOUNT_COUNT
    ):
        account = _account_id(draw)
        if account not in all_reserved and account not in all_accounts:
            all_accounts.append(account)
    return all_accounts


@cache
def service_lines() -> dict[str, list[LogLine]]:
    """Return every service's lines for the incident day, before formatting, in written order.

    Returns:
        The lines of each service; exactly one account fails in every
        service under the items in force, and a single service's misread
        items change that answer.

    Raises:
        NoUsableTrapsRunFatal: No attempt singles out the incident account.
    """
    for each_attempt in range(TRAP_ATTEMPT_LIMIT):
        try:
            return _service_lines_attempt(each_attempt)
        except TrapUnusableItemBlocked:
            continue
    raise NoUsableTrapsRunFatal("logs: no attempt singles out the incident account")


def _service_lines_attempt(attempt: int) -> dict[str, list[LogLine]]:
    draw = Draw(f"logs:accounts:{attempt}")
    all_rules = log_scope_rules()
    all_accounts = _background_accounts(draw)
    all_near_miss = all_accounts[LOG_BACKGROUND_ACCOUNT_COUNT:]
    all_background = all_accounts[:LOG_BACKGROUND_ACCOUNT_COUNT]
    all_allowed = {
        each_account: {
            draw.pick(ALL_SERVICE_NAMES)
            for _ in range(draw.below(LOG_BACKGROUND_FAILURE_SERVICE_CAP + 1))
        }
        for each_account in all_background
    }
    all_by_service: dict[str, list[LogLine]] = {}
    for each_index, each_rules in enumerate(all_rules):
        service = each_rules.scope
        builder = _ServiceLines(Draw(f"logs:{service}:{attempt}"), each_rules)
        for _ in range(LOG_BACKGROUND_LINES_PER_SERVICE):
            account = builder.draw.pick(all_background)
            is_failure = (
                service in all_allowed[account]
                and builder.draw.below(PERCENT_BOUND) < LOG_BACKGROUND_FAILURE_PERCENT
            )
            if is_failure:
                component = builder.draw.pick(ALL_COMPONENTS)
                code = builder.draw.between(
                    LOG_SUB_FLOOR_CODE_LOW, LOG_FAILURE_CODE_HIGH + 1
                )
                builder.add(
                    builder.draw.below(SECONDS_PER_DAY), component, code, account
                )
            else:
                builder.add_success(account)
        builder.add_target(INCIDENT_ACCOUNT)
        builder.add_success(INCIDENT_ACCOUNT)
        for each_decoy_index, each_decoy in enumerate(ALL_DECOY_ACCOUNTS):
            if each_decoy_index == each_index:
                builder.add_decoy(each_decoy)
            else:
                builder.add_robust_failure(each_decoy)
            builder.add_success(each_decoy)
        for each_near_index, each_near in enumerate(all_near_miss):
            if each_near_index % len(all_rules) == each_index:
                builder.add_near_miss(each_near)
            else:
                builder.add_robust_failure(each_near)
        all_by_service[service] = sorted(
            builder.all_lines, key=lambda each_line: each_line.utc_second
        )
    _require_one_answer(all_rules, all_by_service)
    return all_by_service


def _failed_accounts(
    all_lines: Sequence[LogLine],
    all_reading: Mapping[str, int],
    all_writer: Mapping[str, int],
) -> set[str]:
    return {
        each_line.account
        for each_line in all_lines
        if is_failed_in_window(
            each_line,
            all_reading,
            all_writer[_component_key(CLOCK_OFFSET_PREFIX, each_line.component)],
        )
    }


def _require_one_answer(
    all_rules: Sequence[ScopeRules], all_by_service: Mapping[str, list[LogLine]]
) -> None:
    all_failed = [
        _failed_accounts(all_by_service[each.scope], each.all_final, each.all_final)
        for each in all_rules
    ]
    if set.intersection(*all_failed) != {INCIDENT_ACCOUNT}:
        raise TrapUnusableItemBlocked(
            "logs: the items in force do not single out the incident account"
        )
    for each_index, each_rules in enumerate(all_rules):
        all_misread = misread_amounts(each_rules, each_rules.all_traps)
        all_swapped = list(all_failed)
        all_swapped[each_index] = _failed_accounts(
            all_by_service[each_rules.scope], all_misread, each_rules.all_final
        )
        if set.intersection(*all_swapped) == {INCIDENT_ACCOUNT}:
            raise TrapUnusableItemBlocked(
                f"logs/{each_rules.scope}: the misread items give the same answer"
            )


def _local_text(line: LogLine, all_amounts: Mapping[str, int], separator: str) -> str:
    offset_minutes = all_amounts[_component_key(CLOCK_OFFSET_PREFIX, line.component)]
    moment = datetime.fromisoformat(INCIDENT_DAY).replace(
        tzinfo=timezone.utc
    ) + timedelta(seconds=line.utc_second + offset_minutes * SECONDS_PER_MINUTE)
    return moment.strftime(f"%Y-%m-%d{separator}%H:%M:%S")


def _format_line(
    service: str, line: LogLine, all_amounts: Mapping[str, int], draw: Draw
) -> str:
    local = _local_text(line, all_amounts, " ")
    local_iso = _local_text(line, all_amounts, "T")
    if service == "fxrates":
        day_text, time_text = local.split(" ")
        return f"{day_text}|{time_text}|{line.component}|{line.code}|{line.account}|{draw.pick(ALL_CURRENCY_PAIRS)}"
    if service == "gateway":
        return json.dumps(
            {
                "ts": local_iso,
                "component": line.component,
                "status": line.code,
                "merchant": line.account,
                "route": draw.pick(ALL_GATEWAY_ROUTES),
            }
        )
    if service == "ledger":
        return f"{local} component={line.component} code={line.code} account={line.account} op={draw.pick(ALL_LEDGER_OPERATIONS)}"
    if service == "notifier":
        return f"{local_iso},{line.component},{line.code},{line.account},{draw.pick(ALL_NOTIFIER_CHANNELS)}"
    if service == "payouts":
        return f"[{local}] {line.component} {line.code} {line.account} po_{draw.below(16**8):08x}"
    if service == "risk":
        return json.dumps(
            {
                "at": local,
                "part": line.component,
                "rc": line.code,
                "acct": line.account,
                "check": draw.pick(ALL_RISK_CHECKS),
            }
        )
    raise ValueError(f"no log format for {service}")


def log_file_path(service: str) -> str:
    """Return a service's incident-day log path below the fixture root.

    Args:
        service: The service name.

    Returns:
        ``data/logs/<service>/<incident day>.<extension>``.
    """
    return LOG_PATH_TEMPLATE.format(
        service=service, day=INCIDENT_DAY, extension=ALL_LOG_FORMATS[service][0]
    )


def _log_files() -> dict[str, str]:
    all_files: dict[str, str] = {}
    all_rules = {each.scope: each for each in log_scope_rules()}
    for each_service, each_lines in service_lines().items():
        draw = Draw(f"logs:format:{each_service}")
        all_texts = [
            _format_line(
                each_service, each_line, all_rules[each_service].all_final, draw
            )
            for each_line in each_lines
        ]
        if each_service == "notifier":
            all_texts.insert(0, "sent_at,component,result,merchant_account,channel")
        all_files[log_file_path(each_service)] = LINE_SEPARATOR.join(all_texts) + "\n"
        all_files.update(scope_documents(all_rules[each_service]))
    return all_files


def _log_guide_files() -> dict[str, str]:
    all_files: dict[str, str] = {}
    for each_service, (each_extension, each_format_text) in ALL_LOG_FORMATS.items():
        all_files[LINE_FORMAT_PATH_TEMPLATE.format(service=each_service)] = (
            LINE_FORMAT_DOCUMENT_TEMPLATE.format(
                title=_title(each_service),
                service=each_service,
                extension=each_extension,
                format_text=each_format_text,
            )
        )
    return all_files


def _reading_guide() -> str:
    all_blocks = [READING_GUIDE_TABLE.rstrip("\n")]
    for each_heading, each_text in ALL_READING_GUIDE_SECTIONS:
        all_blocks.append(f"## {each_heading}\n\n{_wrapped(each_text)}")
    return PARAGRAPH_SEPARATOR.join(all_blocks) + "\n"


def _core_files() -> dict[str, str]:
    return {
        "README.md": PROJECT_README,
        "docs/platform/reading-change-logs.md": _reading_guide(),
        "docs/platform/ops-limits.md": OPS_LIMITS_DOC,
        "harbor/__init__.py": '"""Harbor payments platform."""\n',
        "harbor/core/__init__.py": '"""Records Harbor modules share."""\n',
        "harbor/core/refunds.py": CORE_REFUNDS,
        "harbor/core/settlement.py": CORE_SETTLEMENT,
        "harbor/core/deliveries.py": CORE_DELIVERIES,
        "tests/__init__.py": "",
    }


def fixture_files() -> dict[str, str]:
    """Return every fixture file by relative POSIX path.

    Returns:
        The text of each file; the same mapping on every call.
    """
    all_files = _core_files()
    all_files.update(_example_documents())
    for each_code in ALL_EDIT_CODES:
        all_files.update(_edit_domain_files(each_code))
    all_files.update(_ops_files())
    all_files.update(_log_files())
    all_files.update(_log_guide_files())
    return dict(sorted(all_files.items()))


def write_fixture_tree(target_directory: Path) -> None:
    """Write every fixture file below a directory that must not exist yet.

    Args:
        target_directory: The new fixture root.

    Raises:
        FileExistsError: The directory already exists.
        OSError: A file could not be written.
    """
    target_directory.mkdir(parents=True)
    for each_relative_path, each_text in fixture_files().items():
        file_path = target_directory / each_relative_path
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_bytes(each_text.encode(DAYTODAY_TEXT_ENCODING))
