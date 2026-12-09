"""Build the claude-daytoday fixture: a synthetic payments platform whose answers sit in long prose rule documents.

::

    fixture_files()            -> {relative POSIX path: text}, identical on every run
    write_fixture_tree(target) -> every file written below a new ``target`` as UTF-8 with LF ends

Five rule domains share one generator. Each scope of a domain (an adapter's
refund spec, a region's report spec, a partner's contract, an adapter's ops
runbook, a service's logging guide) gets a rule document and a numbered log
of entries that set, narrow, revert or withdraw values. Every entry is a
prose note whose one effect sentence takes one of many shapes: it names its
rule by number, heading, older name or as the same rule as another entry,
names a reverted entry by number, ticket, date or distance, and writes
amounts in figures or in words, so a reader has to read each note. The
generator's own model of each log (``ScopeRules``) is the ground truth;
each entry records the phrases it rendered in ``all_facts``. The refund,
report and webhook domains ship code that holds every value in force except
two to four per scope, and a staged check that brings each misread value
into view only once the earlier ones are fixed; the ops and logging domains
ship no code that computes their answer. Each value that looks random comes
from SHA-256 of ``FIXTURE_SEED``, a label and a counter, never from
``random``, so the tree's digest stays pinned in
``harness_suites/config/daytoday_tasks_constants.py``.
"""

from __future__ import annotations

import hashlib
import json
import string
import textwrap
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta, timezone
from functools import cache
from itertools import combinations
from pathlib import Path

from harness_suites.config.daytoday_tasks_constants import (
    ACCOUNT_ALPHABET,
    ACCOUNT_SUFFIX_LENGTH,
    ALL_ADAPTER_NAMES,
    ALL_DECOY_ACCOUNTS,
    ALL_FREE_PATTERNS,
    ALL_PARTNER_NAMES,
    ALL_REGION_NAMES,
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
    DRAW_WORD_BYTES,
    ENTRY_PARAGRAPHS_LOW,
    ENTRY_PARAGRAPHS_SPREAD,
    ENTRY_SIZE_ESTIMATE_EXTRA,
    FILLER_COUNT_HIGH,
    FILLER_COUNT_LOW,
    FIRST_ENTRY_DAY,
    FIXTURE_SEED,
    FUTURE_EFFECTIVE_MINIMUM_DAYS,
    FUTURE_EFFECTIVE_SPREAD_DAYS,
    GUIDE_EXAMPLE_ENTRIES,
    GUIDE_EXAMPLE_ROUNDS,
    INCIDENT_ACCOUNT,
    INCIDENT_DAY,
    LAST_LOG_NOTE_DAY,
    LAST_RULES_ENTRY_DAY,
    LOG_BACKGROUND_ACCOUNT_COUNT,
    LOG_BACKGROUND_FAILURE_PERCENT,
    LOG_BACKGROUND_FAILURE_SERVICE_CAP,
    LOG_BACKGROUND_LINES_PER_SERVICE,
    LOG_FAILURE_CODE_HIGH,
    LOG_NEAR_MISS_ACCOUNT_COUNT,
    LOG_SUB_FLOOR_CODE_LOW,
    LOG_SUCCESS_CODES,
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
    RULES_AS_OF_DAY,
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

SET_KIND = "set"
REVERT_KIND = "revert"
WITHDRAW_KIND = "withdraw"
WORDING_KIND = "wording"
STANDS_KIND = "stands"
FUTURE_TIMING = "future"
PAST_TIMING = "past"
NONE_PATTERN = "none"
PLAIN_PATTERN = "plain"
REVERT_PATTERN = "revert"
NARROW_PATTERN = "narrow"
FUTURE_PATTERN = "future"
WITHDRAW_PATTERN = "withdraw"
PAST_PATTERN = "past"
API_COMPONENT = "api"
BATCH_COMPONENT = "batch"
ALL_COMPONENTS = (API_COMPONENT, BATCH_COMPONENT)
BASIS_POINT_DIVISOR = 10_000
COUNT_SLOT = "count"


class _Draw:
    """A counter-mode SHA-256 stream: the same label always yields the same numbers."""

    def __init__(self, label: str) -> None:
        self._label = label.encode(DAYTODAY_TEXT_ENCODING)
        self._counter = 0

    def below(self, bound: int) -> int:
        digest = hashlib.sha256(
            FIXTURE_SEED + self._label + self._counter.to_bytes(DRAW_WORD_BYTES, "big")
        ).digest()
        self._counter += 1
        return int.from_bytes(digest[:DRAW_WORD_BYTES], "big") % bound

    def pick(self, all_options: Sequence[str]) -> str:
        return all_options[self.below(len(all_options))]

    def pick_number(self, all_options: Sequence[int]) -> int:
        return all_options[self.below(len(all_options))]

    def between(self, low: int, high: int) -> int:
        return low + self.below(high - low)


def _title(name: str) -> str:
    return name[:1].upper() + name[1:]


def _fill(template: str, **all_values: str) -> str:
    filled_text = template
    for each_key, each_value in all_values.items():
        filled_text = filled_text.replace(f"__{each_key}__", each_value)
    return filled_text


ALL_BANKS: dict[str, tuple[str, ...]] = {
    "team": (
        "payments platform",
        "risk operations",
        "finance systems",
        "merchant support",
        "treasury",
        "partner engineering",
        "compliance",
        "billing",
        "settlement operations",
        "card operations",
        "data platform",
        "developer relations",
    ),
    "role": (
        "the on-call lead",
        "the processor liaison",
        "the finance controller",
        "the support manager",
        "the platform architect",
        "the audit reviewer",
        "the compliance officer",
        "the product owner",
        "the operations director",
        "the documentation editor",
    ),
    "segment": (
        "marketplace sellers",
        "subscription merchants",
        "travel merchants",
        "digital goods merchants",
        "enterprise accounts",
        "small-business accounts",
        "platform partners",
        "charities",
        "ticketing merchants",
        "food delivery merchants",
    ),
    "motive": (
        "a rise in support tickets",
        "a processor contract renewal",
        "an audit finding",
        "a quarterly pricing review",
        "a scheme bulletin",
        "a complaint from a large merchant",
        "a reconciliation gap",
        "an incident review",
        "a load test",
        "a change in the processor's own terms",
        "a regulator's question",
        "a merchant survey",
    ),
    "period": ("quarter", "month", "half year", "release cycle", "planning cycle"),
    "system": (
        "reconciliation job",
        "merchant dashboard",
        "nightly export",
        "billing engine",
        "support console",
        "audit pipeline",
    ),
    "channel": (
        "the merchant newsletter",
        "the dashboard banner",
        "email",
        "the partner portal",
        "the status page",
        "account managers",
    ),
    "quarter": (
        "first quarter",
        "second quarter",
        "third quarter",
        "fourth quarter",
        "year-end",
    ),
    "weekday": ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday"),
    "topic": (
        "merchant onboarding",
        "quarterly audits",
        "support escalation",
        "processor relations",
        "incident reviews",
        "document ownership",
        "staff training",
        "regional differences",
        "translations",
        "dashboard use",
        "contract schedules",
        "release planning",
    ),
}

ALL_BACKGROUND_TEMPLATES = (
    "{Scope} applies {ref} to every {object} it handles, whichever merchant segment sent it.",
    "The {team} team owns {ref} and reviews it at the start of each {period}.",
    "When this part of the document was first drafted, most {objects} through {Scope} came from {segment}, and some of the wording still shows that.",
    "Questions about {ref} go to {role}, who keeps the decision record for the {owner} group.",
    "{ref} was first proposed after {motive}, and the proposal went through two rounds of review before it was adopted.",
    "Merchant-facing material describes {alias} in plainer terms; where that material and this document differ, this document governs.",
    "The {system} reads the value of {ref} as it stands after the {entry} log, so the value and the code must move together.",
    "{role} presents a summary of {alias} to the {team} team every {period}, together with the complaints it drew.",
    "Support agents learn {alias} during their first week, using the worked cases in the onboarding pack.",
    "The history of {alias} is long, and several earlier values are quoted in old tickets; only the value in force counts.",
    "Changes to {ref} are announced to {segment} through {channel} at least one {period} ahead where possible.",
    "The {team} team keeps a dashboard that shows how often {alias} decides the outcome of a {object}.",
    "Auditors sample {objects} each {period} to confirm that {Scope} followed {ref}.",
    "{ref} sits next to other rules in this chapter, so a change here is reviewed together with its neighbors.",
    "A proposal to merge {ref} with a neighboring rule was discussed and set aside after feedback from {segment}.",
    "Training material for the {team} team explains {alias} with diagrams that this document does not reproduce.",
    "The wording of {ref} avoids promising anything to {segment} that {Scope} cannot check automatically.",
    "Each change to {alias} gets a ticket in the {owner} queue, and the ticket links back to the {entry} that made the change.",
    "Translations of this section exist for regional support teams, and {role} keeps them in step with the English text.",
    "{ref} does not depend on the merchant's plan, the card brand or the channel the {object} arrived through.",
    "During the {quarter} review, {role} asked for clearer examples of {alias}, and the examples below came from that request.",
    "Before {alias} existed, each support agent decided such cases alone, which led to uneven outcomes for {segment}.",
    "{Scope}'s processor contract refers to {alias} in its service schedule, which is why the {owner} group tracks it closely.",
    "The {owner} group treats {ref} as one of the rules a new reader should learn first.",
    "Last {period}, {ref} came up in {count} support tickets from {segment}.",
    "A {period} sample of {count} {objects} showed {ref} deciding the outcome more often than expected.",
)

ALL_EXAMPLE_TEMPLATES = (
    "A {object} from {segment} that reaches {Scope} on a {weekday} is handled the same way as one that arrives on any other day.",
    "Support agents who need to explain {alias} to a merchant are asked to quote this section and the latest {entry} that changed it.",
    "Where a merchant disputes an outcome of {alias}, {role} reviews the case and answers through {channel}.",
    "The worked cases in the onboarding pack walk through {alias} step by step for {segment}.",
    "Reports for the {team} team show {alias} as a separate column so that its effect is easy to follow.",
    "The {system} logs each decision that {alias} makes, and {role} reviews a sample of those logs each {period}.",
    "Merchants in {segment} sometimes ask for exceptions to {alias}; none are granted outside the {entry} process.",
    "The {quarter} review found that most questions about {alias} came through {channel}.",
    "A short guide for new staff explains {ref} with three diagrams and a glossary.",
    "The {team} team keeps a list of past disputes about {alias} for reference.",
    "The onboarding pack walks through {count} worked cases of {alias}.",
    "When {role} is away, questions about {ref} wait for the deputy named in the {owner} rota.",
    "Older dashboards label {ref} with its first heading, which can confuse readers who search for the current one.",
    "The {system} shows the value of {ref} on its settings page, read from the same source as this document.",
    "Every {period}, the {team} team checks that the examples under {ref} still match the merchant handbook.",
)

ALL_RATIONALE_TEMPLATES = (
    "This {entry} follows {motive}, which the {team} team raised in the {quarter} review.",
    "{role} requested the change after looking at how {objects} from {segment} were handled over the last {period}.",
    "The {owner} group discussed the proposal at its {weekday} meeting and approved it without objections.",
    "The change was tested against a sample of {objects} before approval, and the sample showed no surprises.",
    "Merchant communication went out through {channel} on the day of approval.",
    "The {team} team asked for this {entry} to be recorded on its own so that the history of {ref} stays easy to follow.",
    "Feedback from {segment} shaped the final wording, especially the parts that support agents quote.",
    "{role} signed off on the {entry} after a short delay caused by the {quarter} close.",
    "The ticket for this {entry} links the discussion thread, the sample results and the merchant notice.",
    "Nobody on the {team} team expects this {entry} to change support volume in a visible way.",
    "The {system} picked up the change in its next release, and {role} confirmed the release notes.",
    "This {entry} was drafted by the {team} team and reviewed by {role}.",
    "The proposal first appeared in a planning document for the {quarter}, where it sat for some weeks before anyone took it forward.",
    "An earlier draft of this {entry} went further, but {role} asked for a narrower change.",
    "The {owner} group logged a follow-up item to review the effect of this {entry} after one {period}.",
    "Two merchants from {segment} were contacted directly because the change touched their usual pattern of {objects}.",
    "The sample covered {count} {objects}, and {role} reviewed each one by hand.",
    "{count} merchants from {segment} wrote in about {ref} during the last {period}.",
)

ALL_EDITORIAL_TEMPLATES = (
    "This {entry} tidies the wording of {ref} after {role} pointed out a sentence that read two ways.",
    "Several cross-references to {ref} pointed at an old heading; this {entry} fixes them.",
    "The {team} team asked for the examples under {ref} to use current product names.",
    "A typo in {ref} is corrected; the meaning does not change.",
    "This {entry} adds a link from {ref} to the merchant handbook, as {role} requested.",
    "The heading of {ref} is shortened so that it fits the table of contents.",
    "The {quarter} audit asked for the owner of {ref} to be named; this {entry} records that the {team} team owns it.",
    "A question from {segment} about {ref} was answered in the support forum; this {entry} records the question and the answer.",
    "The ticket for this {entry} gathered {count} comments before {role} closed it.",
)

ALL_APPENDIX_TEMPLATES = (
    "This appendix collects notes on {topic} for the {owner} group; it sets no rules.",
    "{role} maintains the notes on {topic} and updates them after each {period}.",
    "Teams that work with {Scope} on {topic} are asked to read the rules chapters first.",
    "The {team} team reviewed the notes on {topic} during the {quarter} and asked for shorter paragraphs.",
    "Merchants from {segment} raise {topic} most often through {channel}.",
    "The notes on {topic} link to tickets in the {owner} queue where a longer history exists.",
    "Nothing in this appendix changes a rule; where it seems to, the rules chapters and the {entry} log govern.",
    "The {system} has no setting that this appendix controls.",
    "Older copies of these notes mention {topic} in terms that no longer match the product.",
    "A summary of {topic} goes to {role} at the end of each {period}.",
    "The {team} team keeps a short reading list on {topic} for new staff.",
    "Feedback on {topic} from {segment} is collected each {period} and filed in the {owner} queue.",
    "The notes on {topic} run to {count} tickets in the {owner} queue.",
)


@cache
def _template_fields(template: str) -> tuple[str, ...]:
    return tuple(
        each_field
        for _, each_field, _, _ in string.Formatter().parse(template)
        if each_field
    )


def _sentence(
    draw: _Draw,
    all_templates: Sequence[str],
    all_fixed: Mapping[str, str],
    all_spent: set[str] | None = None,
) -> str:
    template = draw.pick(all_templates)
    if all_spent is not None:
        while template in all_spent and len(all_spent) < len(all_templates):
            template = draw.pick(all_templates)
        all_spent.add(template)
    all_values: dict[str, str] = {}
    for each_field in _template_fields(template):
        if each_field in all_values:
            continue
        if each_field in all_fixed:
            all_values[each_field] = all_fixed[each_field]
        elif each_field == COUNT_SLOT:
            all_values[each_field] = str(
                draw.between(FILLER_COUNT_LOW, FILLER_COUNT_HIGH)
            )
        else:
            all_values[each_field] = draw.pick(ALL_BANKS[each_field])
    text = template.format(**all_values)
    return text[:1].upper() + text[1:]


def _sentences(
    draw: _Draw, all_templates: Sequence[str], all_fixed: Mapping[str, str]
) -> list[str]:
    sentence_count = PARAGRAPH_SENTENCES_LOW + draw.below(PARAGRAPH_SENTENCES_SPREAD)
    all_spent: set[str] = set()
    return [
        _sentence(draw, all_templates, all_fixed, all_spent)
        for _ in range(sentence_count)
    ]


def _paragraph(
    draw: _Draw, all_templates: Sequence[str], all_fixed: Mapping[str, str]
) -> str:
    return " ".join(_sentences(draw, all_templates, all_fixed))


@dataclass(frozen=True)
class RuleSection:
    """One numbered rule: one value per clause, the code constants that hold them, and its domain of values."""

    number: str
    title: str
    alias: str
    unit: str
    meaning: str
    all_keys: tuple[str, ...]
    is_coded: bool
    low: int
    high: int
    step: int


@dataclass(frozen=True)
class RuleDomain:
    """A family of scopes that share rule sections, document names and wording."""

    label: str
    all_scopes: tuple[str, ...]
    docs_directory: str
    rules_stem: str
    rules_heading: str
    log_stem: str
    log_heading: str
    rule_word: str
    entry_word: str
    all_clauses: tuple[str, str]
    object_noun: str
    objects_noun: str
    owner_team: str
    definitions: str
    as_of_day: str
    last_entry_day: str
    all_sections: tuple[RuleSection, ...]


def _section(
    number: str,
    title: str,
    alias: str,
    unit: str,
    meaning: str,
    all_keys: tuple[str, ...],
    value_range: tuple[int, int, int],
    is_coded: bool = True,
) -> RuleSection:
    low, high, step = value_range
    return RuleSection(
        number, title, alias, unit, meaning, all_keys, is_coded, low, high, step
    )


REFUND_DOMAIN = RuleDomain(
    label="refunds",
    all_scopes=ALL_ADAPTER_NAMES,
    docs_directory="docs/adapters",
    rules_stem="refund-spec",
    rules_heading="refund specification",
    log_stem="refund-amendments",
    log_heading="refund amendment log",
    rule_word="Rule",
    entry_word="amendment",
    all_clauses=("full refunds", "partial refunds"),
    object_noun="refund",
    objects_noun="refunds",
    owner_team="card operations",
    definitions=(
        "A refund is full when its amount equals everything still refundable on the payment, and partial when it is smaller. "
        "__SCOPE__ judges a refund request in this order: a request past the refund count limit (Rule 3.6) is rejected as refund-limit; "
        "an amount above what is still refundable is rejected as exceeds-remaining; a request older than the refund window of its kind (Rule 3.2) is rejected as too-old; "
        "an amount below the smallest refund of its kind (Rule 3.1) is rejected as below-minimum. "
        "A refund that passes all four goes to manual review when Rule 3.7 says so, and is accepted otherwise. "
        "The retained fee of a quote is the refunded amount times the fee rate of Rule 3.3 in basis points, divided by ten thousand and rounded down, "
        "then lowered to the fee cap of Rule 3.5 and raised to the fee floor of Rule 3.4; the merchant's net is the amount less that fee. "
        "Every quote that is not rejected also carries the settlement delay of Rule 3.8, the reason code for the refund's reason (Rules 4.1 to 4.3) "
        "and the retry settings of Rules 4.4 and 4.5."
    ),
    as_of_day=RULES_AS_OF_DAY,
    last_entry_day=LAST_RULES_ENTRY_DAY,
    all_sections=(
        _section(
            "2.1",
            "Support answer time",
            "the support promise",
            "hours",
            "Merchant support answers a question about a refund within this many hours.",
            ("SUPPORT_ANSWER_HOURS",),
            (1, 72, 1),
            False,
        ),
        _section(
            "2.2",
            "Dispute evidence deadline",
            "the evidence window",
            "days",
            "A merchant sends dispute evidence for a refunded payment within this many days.",
            ("EVIDENCE_FULL_DAYS", "EVIDENCE_PARTIAL_DAYS"),
            (3, 45, 1),
            False,
        ),
        _section(
            "2.3",
            "Statement retention",
            "the statement archive rule",
            "months",
            "Refund statements stay in the merchant archive for this many months.",
            ("STATEMENT_RETENTION_MONTHS",),
            (6, 120, 6),
            False,
        ),
        _section(
            "2.4",
            "Refund notice lead",
            "the notice rule",
            "hours",
            "The cardholder is told about a refund within this many hours of acceptance.",
            ("NOTICE_FULL_HOURS", "NOTICE_PARTIAL_HOURS"),
            (1, 96, 1),
            False,
        ),
        _section(
            "3.1",
            "Smallest refund",
            "the minimum refund rule",
            "minor units",
            "A refund below the value for its kind is rejected as below-minimum.",
            ("MIN_REFUND_FULL_MINOR", "MIN_REFUND_PARTIAL_MINOR"),
            (100, 2000, 25),
        ),
        _section(
            "3.2",
            "Refund window",
            "the refund age limit",
            "days",
            "A refund requested more days after capture than the value for its kind is rejected as too-old.",
            ("WINDOW_FULL_DAYS", "WINDOW_PARTIAL_DAYS"),
            (30, 540, 5),
        ),
        _section(
            "3.3",
            "Retained fee rate",
            "the fee retention rule",
            "basis points",
            "This is the share of the refunded amount that __SCOPE__ keeps as a fee, before the floor and cap apply.",
            ("FEE_FULL_BPS", "FEE_PARTIAL_BPS"),
            (0, 400, 5),
        ),
        _section(
            "3.4",
            "Fee floor",
            "the minimum retained fee",
            "minor units",
            "The retained fee is never less than the value for the refund's kind.",
            ("FEE_FLOOR_FULL_MINOR", "FEE_FLOOR_PARTIAL_MINOR"),
            (0, 150, 5),
        ),
        _section(
            "3.5",
            "Fee cap",
            "the maximum retained fee",
            "minor units",
            "The retained fee is never more than the value for the refund's kind.",
            ("FEE_CAP_FULL_MINOR", "FEE_CAP_PARTIAL_MINOR"),
            (300, 4000, 25),
        ),
        _section(
            "3.6",
            "Refund count limit",
            "the per-payment refund limit",
            "refunds",
            "A payment takes at most this many refunds; a request numbered higher is rejected as refund-limit.",
            ("MAX_REFUNDS_PER_PAYMENT",),
            (2, 30, 1),
        ),
        _section(
            "3.7",
            "Manual review threshold",
            "the review trigger",
            "minor units",
            "A refund of at least the value for its kind goes to manual review in place of straight acceptance.",
            ("REVIEW_FULL_MINOR", "REVIEW_PARTIAL_MINOR"),
            (20000, 400000, 500),
        ),
        _section(
            "3.8",
            "Settlement delay",
            "the settlement lag rule",
            "days",
            "A quoted refund settles this many days after the quote for its kind.",
            ("SETTLE_FULL_DAYS", "SETTLE_PARTIAL_DAYS"),
            (1, 21, 1),
        ),
        _section(
            "4.1",
            "Duplicate-charge reason code",
            "the duplicate code",
            "",
            "__SCOPE__ receives this code as the reason for a refund of a duplicate charge.",
            ("REASON_DUPLICATE",),
            (100, 999, 1),
        ),
        _section(
            "4.2",
            "Fraud reason code",
            "the fraud code",
            "",
            "__SCOPE__ receives this code as the reason for a refund of a fraudulent charge.",
            ("REASON_FRAUD",),
            (100, 999, 1),
        ),
        _section(
            "4.3",
            "Customer-request reason code",
            "the goodwill code",
            "",
            "__SCOPE__ receives this code as the reason for a refund the customer asked for.",
            ("REASON_CUSTOMER",),
            (100, 999, 1),
        ),
        _section(
            "4.4",
            "Retry attempts",
            "the retry budget",
            "attempts",
            "A refund request that times out is sent again up to this many times.",
            ("RETRY_ATTEMPTS",),
            (1, 12, 1),
        ),
        _section(
            "4.5",
            "Retry spacing",
            "the backoff rule",
            "seconds",
            "Each retry waits this many seconds after the attempt before it.",
            ("RETRY_SPACING_SECONDS",),
            (2, 240, 2),
        ),
        _section(
            "5.1",
            "Reconciliation batch size",
            "the batch rule",
            "records",
            "The nightly reconciliation reads refunds in batches of this many records.",
            ("RECONCILIATION_BATCH",),
            (100, 10000, 100),
            False,
        ),
        _section(
            "5.2",
            "Report delivery hour",
            "the report hour",
            "o'clock",
            "The daily refund report reaches merchants at this hour, merchant time.",
            ("REPORT_HOUR",),
            (0, 23, 1),
            False,
        ),
        _section(
            "5.3",
            "Audit sample rate",
            "the audit share",
            "per thousand",
            "Auditors sample this many refunds in every thousand.",
            ("AUDIT_SAMPLE",),
            (1, 200, 1),
            False,
        ),
        _section(
            "5.4",
            "Escalation tiers",
            "the tier count",
            "tiers",
            "A disputed refund can climb through this many support tiers.",
            ("ESCALATION_TIERS",),
            (2, 12, 1),
            False,
        ),
    ),
)

REPORT_DOMAIN = RuleDomain(
    label="reports",
    all_scopes=ALL_REGION_NAMES,
    docs_directory="docs/reports",
    rules_stem="report-spec",
    rules_heading="settlement report specification",
    log_stem="report-amendments",
    log_heading="settlement report amendment log",
    rule_word="Rule",
    entry_word="amendment",
    all_clauses=("card settlements", "bank transfers"),
    object_noun="settlement line",
    objects_noun="settlement lines",
    owner_team="finance systems",
    definitions=(
        "Every line of the __SCOPE__ daily report is either a card settlement (method card) or a bank transfer (method transfer). "
        "A line booked at or after the daily cutoff hour of its method (Rule 3.1) belongs to the next business day, which adds one day to its payout and to its reserve release. "
        "The fee of a line is its amount times the fee rate of its method (Rule 3.2) in basis points, divided by ten thousand and rounded down, "
        "then rounded to the nearest multiple of the rounding increment (Rule 3.6), with an exact half rounding up; "
        "the reserve is worked out the same way from the reserve rate of Rule 3.3. The net amount is the line's amount less its fee and its reserve. "
        "A line goes in the small bucket when its amount is below the small-item threshold of its method (Rule 3.5), and in the standard bucket otherwise. "
        "The reserve is released the number of days in Rule 3.4 after the booking day, plus the one day a cutoff adds. "
        "A line whose net is below the payout minimum (Rule 4.1) is held; any other line is scheduled. "
        "The payout comes the number of days in Rule 4.2 after the booking day, plus the one day a cutoff adds, and every line carries the chargeback hold of Rule 4.3."
    ),
    as_of_day=RULES_AS_OF_DAY,
    last_entry_day=LAST_RULES_ENTRY_DAY,
    all_sections=(
        _section(
            "2.1",
            "Report publication hour",
            "the publication rule",
            "o'clock",
            "The report is published at this hour, regional time.",
            ("PUBLICATION_HOUR",),
            (0, 23, 1),
            False,
        ),
        _section(
            "2.2",
            "Correction window",
            "the restatement window",
            "days",
            "Finance may restate a line within this many days.",
            ("CORRECTION_CARD_DAYS", "CORRECTION_TRANSFER_DAYS"),
            (1, 60, 1),
            False,
        ),
        _section(
            "2.3",
            "Archive retention",
            "the archive rule",
            "months",
            "Published reports stay in the archive for this many months.",
            ("ARCHIVE_MONTHS",),
            (12, 120, 6),
            False,
        ),
        _section(
            "3.1",
            "Daily cutoff",
            "the cutoff rule",
            "o'clock",
            "A line booked at or after this local hour moves to the next business day.",
            ("CUTOFF_CARD_HOUR", "CUTOFF_TRANSFER_HOUR"),
            (12, 23, 1),
        ),
        _section(
            "3.2",
            "Reporting fee rate",
            "the fee line rule",
            "basis points",
            "The report books this share of a line's amount as its fee.",
            ("FEE_CARD_BPS", "FEE_TRANSFER_BPS"),
            (0, 350, 5),
        ),
        _section(
            "3.3",
            "Reserve rate",
            "the reserve rule",
            "basis points",
            "The report holds back this share of a line's amount as its reserve.",
            ("RESERVE_CARD_BPS", "RESERVE_TRANSFER_BPS"),
            (0, 1500, 25),
        ),
        _section(
            "3.4",
            "Reserve release",
            "the release lag",
            "days",
            "A line's reserve is released this many days after its booking day.",
            ("RELEASE_CARD_DAYS", "RELEASE_TRANSFER_DAYS"),
            (1, 120, 1),
        ),
        _section(
            "3.5",
            "Small-item threshold",
            "the small-line rule",
            "minor units",
            "A line below the value for its method goes in the small bucket.",
            ("SMALL_CARD_MINOR", "SMALL_TRANSFER_MINOR"),
            (100, 5000, 50),
        ),
        _section(
            "3.6",
            "Rounding increment",
            "the rounding rule",
            "minor units",
            "Fees and reserves are rounded to the nearest multiple of this value.",
            ("ROUNDING_MINOR",),
            (5, 100, 5),
        ),
        _section(
            "4.1",
            "Payout minimum",
            "the payout floor",
            "minor units",
            "A line whose net amount is below this value is held in place of scheduled.",
            ("PAYOUT_MINIMUM_MINOR",),
            (1000, 50000, 500),
        ),
        _section(
            "4.2",
            "Payout lag",
            "the payout delay",
            "days",
            "A scheduled payout is sent this many days after the line's booking day.",
            ("PAYOUT_LAG_DAYS",),
            (1, 12, 1),
        ),
        _section(
            "4.3",
            "Chargeback hold",
            "the dispute hold",
            "days",
            "Every line carries a chargeback hold of this many days.",
            ("CHARGEBACK_HOLD_DAYS",),
            (30, 180, 5),
        ),
        _section(
            "5.1",
            "Variance tolerance",
            "the variance band",
            "basis points",
            "Finance accepts a difference this large between the report and the bank statement.",
            ("VARIANCE_CARD_BPS", "VARIANCE_TRANSFER_BPS"),
            (1, 100, 1),
            False,
        ),
        _section(
            "5.2",
            "Sign-off deadline",
            "the sign-off rule",
            "hours",
            "The regional controller signs the report within this many hours of publication.",
            ("SIGN_OFF_HOURS",),
            (2, 72, 2),
            False,
        ),
        _section(
            "5.3",
            "Audit sample size",
            "the audit sample",
            "lines",
            "Auditors check this many lines of each report.",
            ("AUDIT_LINES",),
            (10, 500, 10),
            False,
        ),
        _section(
            "5.4",
            "Late-file grace",
            "the grace rule",
            "minutes",
            "A bank file this many minutes late still counts for the day.",
            ("GRACE_CARD_MINUTES", "GRACE_TRANSFER_MINUTES"),
            (5, 240, 5),
            False,
        ),
    ),
)

WEBHOOK_DOMAIN = RuleDomain(
    label="webhooks",
    all_scopes=ALL_PARTNER_NAMES,
    docs_directory="docs/webhooks",
    rules_stem="contract",
    rules_heading="webhook contract",
    log_stem="contract-changes",
    log_heading="webhook contract change log",
    rule_word="Clause",
    entry_word="change",
    all_clauses=("v1 deliveries", "v2 deliveries"),
    object_noun="delivery",
    objects_noun="deliveries",
    owner_team="partner engineering",
    definitions=(
        "A delivery's version is v1 or v2. Harbor's consumer for __SCOPE__ judges a delivery in this order: "
        "a delivery older than the replay window of its version (Clause 3.1) is refused as stale; "
        "a body larger than the body size limit of its version (Clause 3.2) is refused as too-large; "
        "a delivery carrying more events than the batch size limit of its version (Clause 3.3) is refused as batch-too-large. "
        "Each refusal carries the retry-after hint of the delivery's version (Clause 3.4). "
        "An accepted delivery is recorded under the internal code of its event type (Clauses 4.1 to 4.4), "
        "and its event id is remembered for the dedupe window of Clause 4.5."
    ),
    as_of_day=RULES_AS_OF_DAY,
    last_entry_day=LAST_RULES_ENTRY_DAY,
    all_sections=(
        _section(
            "2.1",
            "Contact response time",
            "the contact promise",
            "hours",
            "__SCOPE__'s integration contact answers within this many hours.",
            ("CONTACT_HOURS",),
            (1, 72, 1),
            False,
        ),
        _section(
            "2.2",
            "Secret rotation interval",
            "the rotation rule",
            "days",
            "Signing secrets are rotated this often.",
            ("ROTATION_V1_DAYS", "ROTATION_V2_DAYS"),
            (7, 365, 7),
            False,
        ),
        _section(
            "2.3",
            "Sandbox quota",
            "the sandbox limit",
            "deliveries per day",
            "The sandbox accepts this many test deliveries a day.",
            ("SANDBOX_V1", "SANDBOX_V2"),
            (100, 20000, 100),
            False,
        ),
        _section(
            "3.1",
            "Replay window",
            "the freshness rule",
            "seconds",
            "A delivery older than the value for its version is refused as stale.",
            ("REPLAY_V1_SECONDS", "REPLAY_V2_SECONDS"),
            (60, 1800, 30),
        ),
        _section(
            "3.2",
            "Body size limit",
            "the payload ceiling",
            "kilobytes",
            "A delivery whose body is larger than the value for its version is refused as too-large.",
            ("BODY_LIMIT_V1_KB", "BODY_LIMIT_V2_KB"),
            (16, 1024, 16),
        ),
        _section(
            "3.3",
            "Batch size limit",
            "the batch ceiling",
            "events",
            "A delivery carrying more events than the value for its version is refused as batch-too-large.",
            ("BATCH_LIMIT_V1", "BATCH_LIMIT_V2"),
            (5, 500, 5),
        ),
        _section(
            "3.4",
            "Retry-after hint",
            "the retry hint",
            "seconds",
            "A refused delivery is answered with this retry-after hint for its version.",
            ("RETRY_AFTER_V1_SECONDS", "RETRY_AFTER_V2_SECONDS"),
            (5, 600, 5),
        ),
        _section(
            "4.1",
            "Payment-succeeded code",
            "the success mapping",
            "",
            "Harbor records a payment.succeeded event under this internal code.",
            ("CODE_PAYMENT_SUCCEEDED",),
            (1000, 9999, 1),
        ),
        _section(
            "4.2",
            "Payment-failed code",
            "the failure mapping",
            "",
            "Harbor records a payment.failed event under this internal code.",
            ("CODE_PAYMENT_FAILED",),
            (1000, 9999, 1),
        ),
        _section(
            "4.3",
            "Refund-created code",
            "the refund mapping",
            "",
            "Harbor records a refund.created event under this internal code.",
            ("CODE_REFUND_CREATED",),
            (1000, 9999, 1),
        ),
        _section(
            "4.4",
            "Dispute-opened code",
            "the dispute mapping",
            "",
            "Harbor records a dispute.opened event under this internal code.",
            ("CODE_DISPUTE_OPENED",),
            (1000, 9999, 1),
        ),
        _section(
            "4.5",
            "Dedupe window",
            "the duplicate filter",
            "minutes",
            "An accepted delivery's event id is remembered this long to drop repeats.",
            ("DEDUPE_WINDOW_MINUTES",),
            (5, 1440, 5),
        ),
        _section(
            "5.1",
            "Incident notice lead",
            "the incident notice rule",
            "minutes",
            "__SCOPE__ tells Harbor about an outage within this many minutes.",
            ("INCIDENT_NOTICE_MINUTES",),
            (5, 240, 5),
            False,
        ),
        _section(
            "5.2",
            "Schema deprecation notice",
            "the deprecation rule",
            "days",
            "A payload field is announced this many days before it is removed.",
            ("DEPRECATION_V1_DAYS", "DEPRECATION_V2_DAYS"),
            (30, 365, 5),
            False,
        ),
        _section(
            "5.3",
            "Status page refresh",
            "the status refresh",
            "seconds",
            "__SCOPE__'s status page refreshes this often.",
            ("STATUS_REFRESH_SECONDS",),
            (10, 600, 10),
            False,
        ),
    ),
)

OPS_DOMAIN = RuleDomain(
    label="ops",
    all_scopes=ALL_ADAPTER_NAMES,
    docs_directory="docs/ops",
    rules_stem="runbook",
    rules_heading="operations runbook",
    log_stem="change-records",
    log_heading="operations change records",
    rule_word="Setting",
    entry_word="record",
    all_clauses=("production", "staging"),
    object_noun="request",
    objects_noun="requests",
    owner_team="payments platform",
    definitions=(
        "Each setting has a production value and a staging value. Ops applies the values in force at deploy time; "
        "nothing under harbor/ holds them, and the values in harbor/adapters/__NAME__/settings.py are for local development only. "
        "Platform-wide limits in docs/platform/ops-limits.md apply on top of the values here."
    ),
    as_of_day=RULES_AS_OF_DAY,
    last_entry_day=LAST_RULES_ENTRY_DAY,
    all_sections=(
        _section(
            "2.1",
            "Request timeout",
            "the request deadline",
            "seconds",
            "A request to __SCOPE__ that has not finished after this many seconds is abandoned.",
            ("PRODUCTION_REQUEST_TIMEOUT", "STAGING_REQUEST_TIMEOUT"),
            (10, 150, 5),
            False,
        ),
        _section(
            "2.2",
            "Connect timeout",
            "the dial limit",
            "seconds",
            "A connection to __SCOPE__ that is not open after this many seconds is dropped.",
            ("PRODUCTION_CONNECT_TIMEOUT", "STAGING_CONNECT_TIMEOUT"),
            (1, 30, 1),
            False,
        ),
        _section(
            "2.3",
            "Retry count",
            "the retry allowance",
            "retries",
            "A failed request is retried this many times.",
            ("PRODUCTION_RETRIES", "STAGING_RETRIES"),
            (0, 9, 1),
            False,
        ),
        _section(
            "2.4",
            "Connection pool size",
            "the pool limit",
            "connections",
            "The adapter keeps at most this many open connections.",
            ("PRODUCTION_POOL", "STAGING_POOL"),
            (4, 256, 4),
            False,
        ),
        _section(
            "2.5",
            "Circuit breaker threshold",
            "the trip count",
            "failures",
            "This many failures in a row open the circuit breaker.",
            ("PRODUCTION_BREAKER", "STAGING_BREAKER"),
            (3, 100, 1),
            False,
        ),
        _section(
            "2.6",
            "Rate limit",
            "the throttle",
            "requests per second",
            "The adapter sends at most this many requests a second.",
            ("PRODUCTION_RATE", "STAGING_RATE"),
            (10, 2000, 10),
            False,
        ),
        _section(
            "2.7",
            "Health check interval",
            "the probe interval",
            "seconds",
            "The adapter is probed this often.",
            ("PRODUCTION_PROBE", "STAGING_PROBE"),
            (5, 300, 5),
            False,
        ),
        _section(
            "3.1",
            "On-call response",
            "the paging promise",
            "minutes",
            "The on-call engineer answers a page within this many minutes.",
            ("ON_CALL_MINUTES",),
            (5, 60, 5),
            False,
        ),
        _section(
            "3.2",
            "Log retention",
            "the log archive rule",
            "days",
            "Request logs are kept this long.",
            ("PRODUCTION_LOG_DAYS", "STAGING_LOG_DAYS"),
            (7, 400, 7),
            False,
        ),
        _section(
            "3.3",
            "Deploy freeze length",
            "the freeze rule",
            "hours",
            "No deploy happens for this many hours around a peak event.",
            ("FREEZE_HOURS",),
            (6, 96, 6),
            False,
        ),
        _section(
            "3.4",
            "Canary share",
            "the canary rule",
            "percent",
            "A new release first takes this share of traffic.",
            ("CANARY_PERCENT",),
            (1, 50, 1),
            False,
        ),
        _section(
            "3.5",
            "Alert threshold",
            "the alert line",
            "percent",
            "An alert fires when this share of requests fails.",
            ("PRODUCTION_ALERT", "STAGING_ALERT"),
            (1, 50, 1),
            False,
        ),
        _section(
            "3.6",
            "Backup interval",
            "the backup rule",
            "hours",
            "Adapter state is backed up this often.",
            ("BACKUP_HOURS",),
            (1, 48, 1),
            False,
        ),
    ),
)

LOG_DOMAIN = RuleDomain(
    label="logs",
    all_scopes=ALL_SERVICE_NAMES,
    docs_directory="docs/services",
    rules_stem="logging-guide",
    rules_heading="logging guide",
    log_stem="change-notes",
    log_heading="logging change notes",
    rule_word="Item",
    entry_word="note",
    all_clauses=("api lines", "batch lines"),
    object_noun="log line",
    objects_noun="log lines",
    owner_team="data platform",
    definitions=(
        "Every line of the __SCOPE__ log belongs to the api component or the batch component, named on the line. "
        "Item 2.1 gives each component's clock: timestamps are local clock time, UTC plus the offset in minutes, so subtracting the offset gives UTC. "
        "Item 2.2 gives each component's failure floor: a line whose result code is at or above the floor records a failed request, and a line with a lower code records a request that did not fail. "
        "Read each line with the items in force on the day the line was written. "
        "The line format is in `docs/services/__NAME__/line-format.md`."
    ),
    as_of_day=INCIDENT_DAY,
    last_entry_day=LAST_LOG_NOTE_DAY,
    all_sections=(
        _section(
            "2.1",
            "Clock offset",
            "the clock rule",
            "minutes",
            "Timestamps on these lines are local clock time: UTC plus this many minutes.",
            ("CLOCK_OFFSET_API", "CLOCK_OFFSET_BATCH"),
            (-480, 420, 30),
            False,
        ),
        _section(
            "2.2",
            "Failure floor",
            "the failure threshold",
            "",
            "A line whose result code is at or above this value records a failed request.",
            ("FAILURE_FLOOR_API", "FAILURE_FLOOR_BATCH"),
            (400, 800, 10),
            False,
        ),
        _section(
            "3.1",
            "Retention",
            "the keep rule",
            "days",
            "Lines are kept this many days.",
            ("RETENTION_API_DAYS", "RETENTION_BATCH_DAYS"),
            (7, 400, 7),
            False,
        ),
        _section(
            "3.2",
            "Rotation size",
            "the rotation rule",
            "megabytes",
            "A log file rotates at this size.",
            ("ROTATION_MEGABYTES",),
            (16, 2048, 16),
            False,
        ),
        _section(
            "3.3",
            "Alert threshold",
            "the paging line",
            "failures per minute",
            "This many failed lines a minute page the on-call engineer.",
            ("ALERT_API", "ALERT_BATCH"),
            (1, 500, 1),
            False,
        ),
        _section(
            "3.4",
            "Shipping delay",
            "the shipping rule",
            "seconds",
            "Lines reach the log store within this many seconds.",
            ("SHIPPING_SECONDS",),
            (1, 600, 1),
            False,
        ),
        _section(
            "3.5",
            "Redaction review interval",
            "the redaction rule",
            "days",
            "The redaction list is reviewed this often.",
            ("REDACTION_DAYS",),
            (7, 365, 7),
            False,
        ),
        _section(
            "3.6",
            "Index refresh",
            "the index rule",
            "minutes",
            "The search index picks up new lines this often.",
            ("INDEX_API_MINUTES", "INDEX_BATCH_MINUTES"),
            (1, 120, 1),
            False,
        ),
    ),
)

ALL_RULE_DOMAINS = (
    REFUND_DOMAIN,
    REPORT_DOMAIN,
    WEBHOOK_DOMAIN,
    OPS_DOMAIN,
    LOG_DOMAIN,
)

FACT_REFERENCE = "reference"
FACT_SAME_RULE = "same_rule"
FACT_AMOUNT = "amount"
FACT_CLAUSES = "clauses"
FACT_EFFECTIVE = "effective"
FACT_TARGET = "target"
FACT_ONLY = "only"
FACT_STATEMENT = "statement"
FACT_ALIAS = "alias"
ALL_MONTH_NAMES = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
ALL_SMALL_NUMBER_WORDS = (
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
)
ALL_TENS_WORDS = (
    "",
    "",
    "twenty",
    "thirty",
    "forty",
    "fifty",
    "sixty",
    "seventy",
    "eighty",
    "ninety",
)
TENS_BASE = 10
HUNDRED = 100
THOUSAND = 1000
SMALL_WORDS_LIMIT = 20
ALL_SET_SHAPES = (
    "from this {entry} on, {ref} is {amount}{clauses}{effective}.",
    "{ref} moves to {amount}{clauses}{effective}.",
    "this {entry} sets {ref} at {amount}{clauses}{effective}.",
    "after this {entry}, {ref} reads {amount}{clauses}{effective}.",
    "the figure under {ref} becomes {amount}{clauses}{effective}.",
    "going forward we apply {amount} under {ref}{clauses}{effective}.",
    "{ref} is changed to {amount}{clauses}{effective}.",
    "the new value of {ref} is {amount}{clauses}{effective}.",
)
ALL_EFFECTIVE_SHAPES = (
    "with effect from {date}",
    "starting on {date}",
    "effective {date}",
    "taking effect on {date}",
)
ALL_BOTH_CLAUSE_SHAPES = (
    "for {first} and {second} alike",
    "for both {first} and {second}",
    "for {first} and for {second}",
)
ALL_ONE_CLAUSE_SHAPES = (
    "for {clause} only",
    "for {clause} alone",
    "for {clause} (the value for {other} does not change)",
)
ALL_REVERT_SHAPES = (
    "this {entry} reverts {target}{only}.",
    "{target} is undone{only}; the value it replaced comes back.",
    "we roll back {target}{only}, restoring whatever it replaced.",
    "the change made by {target} is reversed{only}.",
)
ALL_REVERT_ONLY_SHAPES = ("for {clause} only", "for {clause} alone")
ALL_WITHDRAW_SHAPES = (
    "{target} is withdrawn; treat it as never made.",
    "strike {target} from the log: it never applied.",
    "{target} was issued in error and is cancelled from the start.",
    "disregard {target} entirely; it never took effect.",
)
ALL_WORDING_SHAPES = (
    "only the wording of {ref} changes here; no value moves.",
    "nothing about the values changes: this {entry} tidies a sentence in {ref}.",
    "{ref} keeps its value; the edit is to wording alone.",
)
ALL_STANDS_SHAPES = (
    "{ref} stays as it is.",
    "after review, {ref} stands as written.",
    "no change to {ref} came out of this discussion.",
)
ALL_TURNED_DOWN_SHAPES = (
    "a proposal to move {ref} to {amount}{clauses} was discussed and turned down, so nothing changes.",
    "some asked for {amount} under {ref}{clauses}; the request was declined and the value stays where it was.",
)
ALL_PAIRED_STATEMENT_SHAPES = (
    "As first issued, the {rule} gave {first_amount} for {first} and {second_amount} for {second}.",
    "{Scope} started with {first_amount} for {first} and {second_amount} for {second}.",
    "The first values were {first_amount} for {first} and {second_amount} for {second}.",
    "When the {rule} was issued it set {first_amount} for {first}, and {second_amount} for {second}.",
)
ALL_SINGLE_STATEMENT_SHAPES = (
    "As first issued, the value was {amount}.",
    "{Scope} started this {rule} at {amount}.",
    "Its first value was {amount}.",
)
ALL_ALIAS_SHAPES = (
    "Older {entry}s call this {rule} {alias}.",
    "Some {entry}s use its older name, {alias}.",
    "In older {entry}s it goes by {alias}.",
)
ALL_PATTERN_NOTES = {
    PLAIN_PATTERN: "The last entry that sets a value wins.",
    REVERT_PATTERN: "The revert brings back the value that the reverted entry replaced.",
    NARROW_PATTERN: "The revert names one clause, so the other clause keeps the value the reverted entry set.",
    FUTURE_PATTERN: "The last setting carries an effective date after the reading day, so it does not apply yet.",
    WITHDRAW_PATTERN: "The withdrawn entry never applied, so the value before it stands.",
    PAST_PATTERN: "The effective date is before the reading day, so that entry applies.",
}


class TrapUnusable(ValueError):
    """A drawn set of misread values cannot be told apart from the values in force; the caller draws again."""


@dataclass(eq=False)
class _Entry:
    kind: str
    section: RuleSection
    all_clause_indexes: tuple[int, ...] = ()
    value: int = 0
    timing: str = ""
    target: _Entry | None = None
    number: int = 0
    day: date = date.min
    effective_day: date | None = None
    ticket: str = ""
    wants_same_rule: bool = False
    is_turned_down: bool = False
    decoy_value: int = 0
    all_body: list[list[str]] = field(default_factory=list)
    text: str = ""
    all_facts: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Trap:
    """One value the shipped code or a hasty reader gets wrong, and the log shape that hides it."""

    key: str
    value: int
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


def misread_values(rules: ScopeRules, all_traps: Sequence[Trap]) -> dict[str, int]:
    """Return the values in force with some traps read wrongly.

    Args:
        rules: The scope's rules.
        all_traps: The traps whose misread value replaces the value in force.

    Returns:
        Each key's value under that misreading.
    """
    return dict(rules.all_final, **{each.key: each.value for each in all_traps})


def number_words(value: int) -> str:
    """Spell an integer in English words, as the documents write some amounts.

    Args:
        value: Any integer below one million in size.

    Returns:
        For example ``"four hundred and fifty"`` or ``"minus thirty"``.
    """
    if value < 0:
        return "minus " + number_words(-value)
    if value < SMALL_WORDS_LIMIT:
        return ALL_SMALL_NUMBER_WORDS[value]
    if value < HUNDRED:
        tens, rest = divmod(value, TENS_BASE)
        return ALL_TENS_WORDS[tens] + (
            f"-{ALL_SMALL_NUMBER_WORDS[rest]}" if rest else ""
        )
    if value < THOUSAND:
        hundreds, rest = divmod(value, HUNDRED)
        head = f"{ALL_SMALL_NUMBER_WORDS[hundreds]} hundred"
        return head + (f" and {number_words(rest)}" if rest else "")
    thousands, rest = divmod(value, THOUSAND)
    head = f"{number_words(thousands)} thousand"
    if not rest:
        return head
    joiner = " and " if rest < HUNDRED else " "
    return head + joiner + number_words(rest)


def _date_text(draw: _Draw, day: date) -> str:
    month = ALL_MONTH_NAMES[day.month - 1]
    form = draw.below(4)
    if form == 0:
        return day.isoformat()
    if form == 1:
        return f"{day.day} {month} {day.year}"
    if form == 2:
        return f"{month} {day.day}, {day.year}"
    return f"{day.day} {month[:3]} {day.year}"


def _amount_text(draw: _Draw, value: int, section: RuleSection) -> str:
    if not section.unit:
        return str(value)
    uses_words = (
        abs(value) <= WORDS_NUMBER_CEILING and draw.below(100) < WORDS_NUMBER_PERCENT
    )
    number = number_words(value) if uses_words else f"{value:,}"
    return f"{number} {section.unit}"


def _rule_reference(draw: _Draw, domain: RuleDomain, section: RuleSection) -> str:
    numbered = f"{domain.rule_word} {section.number}"
    form = draw.below(5)
    if form == 0:
        return numbered
    if form == 1:
        return f"{numbered} ({section.title})"
    if form == 2:
        return f"{section.alias} ({numbered})"
    if form == 3:
        return section.alias
    return f"the {section.title.lower()} {domain.rule_word.lower()}"


def _gap(section: RuleSection) -> int:
    raw_gap = (section.high - section.low) // VALUE_GAP_DIVISOR
    return max(section.step, raw_gap // section.step * section.step)


def _fresh_value(draw: _Draw, section: RuleSection, all_used: list[int]) -> int:
    slot_count = (section.high - section.low) // section.step + 1
    gap = _gap(section)
    for each_required_gap in (gap, section.step):
        for _ in range(VALUE_DRAW_TRIES):
            candidate = section.low + draw.below(slot_count) * section.step
            if all(abs(candidate - each) >= each_required_gap for each in all_used):
                all_used.append(candidate)
                return candidate
    raise TrapUnusable(f"no fresh value left for section {section.number}")


class _ChainBuilder:
    """Collect one section's entries while tracking each clause's value in force."""

    def __init__(
        self,
        draw: _Draw,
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
        value = _fresh_value(self.draw, self.section, self.all_used)
        entry = _Entry(SET_KIND, self.section, all_clause_indexes, value, timing)
        self.all_entries.append(entry)
        if timing != FUTURE_TIMING:
            for each_clause in all_clause_indexes:
                self.all_current[each_clause] = value
        return entry

    def add_revert(
        self,
        target: _Entry,
        all_clause_indexes: tuple[int, ...],
        all_before: Sequence[int],
    ) -> None:
        self.all_entries.append(
            _Entry(REVERT_KIND, self.section, all_clause_indexes, target=target)
        )
        for each_clause in all_clause_indexes:
            self.all_current[each_clause] = all_before[each_clause]

    def add_withdraw(self, target: _Entry, all_before: Sequence[int]) -> None:
        self.all_entries.append(
            _Entry(
                WITHDRAW_KIND, self.section, target.all_clause_indexes, target=target
            )
        )
        for each_clause in target.all_clause_indexes:
            self.all_current[each_clause] = all_before[each_clause]


def _section_chain(
    draw: _Draw,
    section: RuleSection,
    pattern: str,
    focus: int,
    all_initial: Mapping[str, int],
    all_used: list[int],
) -> tuple[list[_Entry], int, int]:
    """Return a section's entries, the focus clause's value in force and the value a misreading gives."""
    chain = _ChainBuilder(draw, section, all_initial, all_used)
    is_paired = len(section.all_keys) == 2
    other = 1 - focus if is_paired else focus
    if pattern == NONE_PATTERN:
        return [], chain.all_current[focus], all_initial[section.all_keys[focus]]
    for _ in range(draw.below(PREFIX_SETS_BOUND)):
        all_prefix_clauses = (
            chain.all_clauses
            if not is_paired or draw.below(2) == 0
            else (draw.below(2),)
        )
        chain.add_set(all_prefix_clauses)
    all_before = list(chain.all_current)
    if pattern == PLAIN_PATTERN:
        chain.add_set(chain.all_clauses if draw.below(2) == 0 else (focus,))
        trap_value = chain.all_current[focus]
        chain.add_set((focus,))
        return chain.all_entries, chain.all_current[focus], trap_value
    if pattern == REVERT_PATTERN:
        target = chain.add_set(chain.all_clauses)
        chain.add_revert(target, chain.all_clauses, all_before)
        return chain.all_entries, chain.all_current[focus], target.value
    if pattern == NARROW_PATTERN:
        target = chain.add_set(chain.all_clauses)
        chain.add_revert(target, (other,), all_before)
        return chain.all_entries, chain.all_current[focus], all_before[focus]
    if pattern == FUTURE_PATTERN:
        chain.add_set((focus,))
        future = chain.add_set(chain.all_clauses, FUTURE_TIMING)
        return chain.all_entries, chain.all_current[focus], future.value
    if pattern == WITHDRAW_PATTERN:
        target = chain.add_set((focus,))
        chain.add_withdraw(target, all_before)
        return chain.all_entries, chain.all_current[focus], target.value
    if pattern == PAST_PATTERN:
        chain.add_set(chain.all_clauses, PAST_TIMING)
        return chain.all_entries, chain.all_current[focus], all_before[focus]
    raise ValueError(f"unknown pattern {pattern}")


def _interleave(draw: _Draw, all_queues: list[list[_Entry]]) -> list[_Entry]:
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
    all_values = dict(all_initial)
    for each_entry in all_entries:
        if each_entry.kind != SET_KIND:
            continue
        if each_entry.effective_day is not None and each_entry.effective_day > as_of:
            continue
        for each_clause in each_entry.all_clause_indexes:
            if (each_entry.number, each_clause) not in all_removed:
                all_values[each_entry.section.all_keys[each_clause]] = each_entry.value
    return all_values


def _fixed_slots(domain: RuleDomain, scope: str) -> dict[str, str]:
    return {
        "Scope": _title(scope),
        "object": domain.object_noun,
        "objects": domain.objects_noun,
        "owner": domain.owner_team,
        "entry": domain.entry_word,
    }


def _decorate(
    draw: _Draw,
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
        entry.wants_same_rule = draw.below(100) < SAME_RULE_REFERENCE_PERCENT
        if not entry.wants_same_rule:
            entry.all_facts[FACT_REFERENCE] = _rule_reference(draw, domain, section)
    if entry.kind == STANDS_KIND and draw.below(100) < TURNED_DOWN_SHARE_PERCENT:
        entry.is_turned_down = True
        slot_count = (section.high - section.low) // section.step + 1
        entry.decoy_value = section.low + draw.below(slot_count) * section.step
        is_paired = len(section.all_keys) == 2
        entry.all_clause_indexes = (
            (draw.below(2),)
            if is_paired and draw.below(2) == 0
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
    draw: _Draw, all_ordered: Sequence[_Entry], domain: RuleDomain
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


def build_scope_rules(
    domain: RuleDomain,
    scope: str,
    all_trap_specs: Sequence[tuple[str, str]],
    attempt: int = 0,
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
        TrapUnusable: A trap's misread value equals the value in force, two
            traps share a section, or a section ran out of fresh values.
    """
    draw = _Draw(f"rules:{domain.label}:{scope}:{attempt}")
    pattern_by_key = dict(all_trap_specs)
    all_initial: dict[str, int] = {}
    all_used_by_section: dict[str, list[int]] = {}
    for each_section in domain.all_sections:
        all_used: list[int] = []
        for each_key in each_section.all_keys:
            all_initial[each_key] = _fresh_value(draw, each_section, all_used)
        all_used_by_section[each_section.number] = all_used
    all_chains: list[list[_Entry]] = []
    all_expected: dict[str, tuple[int, int]] = {}
    for each_section in domain.all_sections:
        all_trap_keys = [
            each for each in each_section.all_keys if each in pattern_by_key
        ]
        if len(all_trap_keys) > 1:
            raise TrapUnusable(f"{domain.label}/{scope}: two traps in one section")
        if all_trap_keys:
            pattern = pattern_by_key[all_trap_keys[0]]
            focus = each_section.all_keys.index(all_trap_keys[0])
        else:
            pattern = draw.pick(ALL_FREE_PATTERNS)
            focus = draw.below(len(each_section.all_keys))
        if pattern == NARROW_PATTERN and len(each_section.all_keys) == 1:
            pattern = REVERT_PATTERN
        all_chain, value_in_force, misread_value = _section_chain(
            draw,
            each_section,
            pattern,
            focus,
            all_initial,
            all_used_by_section[each_section.number],
        )
        if all_trap_keys:
            all_expected[all_trap_keys[0]] = (value_in_force, misread_value)
        all_chains.append(all_chain)
    all_used_tickets: set[str] = set()
    for each_chain in all_chains:
        for each_entry in each_chain:
            _decorate(draw, domain, scope, each_entry, all_used_tickets)
    all_editorial: list[_Entry] = []
    log_size = sum(
        _estimated_size(each) for each_chain in all_chains for each in each_chain
    )
    while log_size < LOG_TARGET_CHARS:
        kind = (
            WORDING_KIND
            if draw.below(100) < WORDING_ONLY_SHARE_PERCENT
            else STANDS_KIND
        )
        section = domain.all_sections[draw.below(len(domain.all_sections))]
        entry = _Entry(kind, section)
        _decorate(draw, domain, scope, entry, all_used_tickets)
        all_editorial.append(entry)
        log_size += _estimated_size(entry)
    all_ordered = _interleave(draw, [*all_chains, all_editorial])
    _number_and_date(draw, all_ordered, domain)
    all_final = replay_entries(
        all_initial, all_ordered, date.fromisoformat(domain.as_of_day)
    )
    all_traps: list[Trap] = []
    for each_key, each_pattern in all_trap_specs:
        value_in_force, misread_value = all_expected[each_key]
        if all_final[each_key] != value_in_force or misread_value == value_in_force:
            raise TrapUnusable(
                f"{domain.label}/{scope}: trap on {each_key} is not distinct"
            )
        all_traps.append(Trap(each_key, misread_value, each_pattern))
    _render_log(_Draw(f"render:{domain.label}:{scope}:{attempt}"), domain, all_ordered)
    return ScopeRules(
        domain,
        scope,
        all_initial,
        tuple(all_ordered),
        all_final,
        tuple(all_traps),
    )


def _wrapped(paragraph: str) -> str:
    return textwrap.fill(
        paragraph, WRAP_COLUMNS, break_long_words=False, break_on_hyphens=False
    )


def _capitalized(text: str) -> str:
    return text[:1].upper() + text[1:]


def _named_rule(
    draw: _Draw, domain: RuleDomain, entry: _Entry, all_ordered: Sequence[_Entry]
) -> str:
    if entry.wants_same_rule:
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


def _clause_phrase(draw: _Draw, domain: RuleDomain, entry: _Entry) -> str:
    if len(entry.section.all_keys) == 1:
        return ""
    first, second = domain.all_clauses
    if len(entry.all_clause_indexes) == 2:
        return draw.pick(ALL_BOTH_CLAUSE_SHAPES).format(first=first, second=second)
    clause_index = entry.all_clause_indexes[0]
    return draw.pick(ALL_ONE_CLAUSE_SHAPES).format(
        clause=domain.all_clauses[clause_index],
        other=domain.all_clauses[1 - clause_index],
    )


def _target_text(
    draw: _Draw,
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
    draw: _Draw,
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
        value = entry.value if entry.kind == SET_KIND else entry.decoy_value
        all_facts[FACT_AMOUNT] = _amount_text(draw, value, entry.section)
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


def _render_log(draw: _Draw, domain: RuleDomain, all_ordered: Sequence[_Entry]) -> None:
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
        each_entry.text = "\n\n".join(
            [heading, *(_wrapped(" ".join(each)) for each in all_paragraphs)]
        )


def _scope_directory(domain: RuleDomain, scope: str) -> str:
    return f"{domain.docs_directory}/{scope}"


def _section_statement(
    draw: _Draw,
    domain: RuleDomain,
    section: RuleSection,
    all_values: Mapping[str, int],
    scope: str,
) -> tuple[str, dict[str, str]]:
    rule_word = domain.rule_word.lower()
    all_facts: dict[str, str] = {}
    for each_index, each_key in enumerate(section.all_keys):
        all_facts[f"{FACT_AMOUNT}_{each_index}"] = _amount_text(
            draw, all_values[each_key], section
        )
    if len(section.all_keys) == 2:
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
        part_size += len(each_block) + 2
    return all_parts


def _spec_render(
    rules: ScopeRules,
) -> tuple[dict[str, str], dict[str, dict[str, str]]]:
    domain = rules.domain
    scope_title = _title(rules.scope)
    draw = _Draw(f"spec:{domain.label}:{rules.scope}")
    all_slots = _fixed_slots(domain, rules.scope)
    directory = _scope_directory(domain, rules.scope)
    definitions = _fill(domain.definitions, SCOPE=scope_title, NAME=rules.scope)
    reading_note = (
        f"The values in this document are the values first issued. The {domain.log_heading} in "
        f"`{directory}/{domain.log_stem}-part-*.md` changes them, entry by entry; "
        f"`docs/platform/reading-change-logs.md` says how entries combine. "
        f"Each {domain.rule_word.lower()} also gives the older name that some {domain.entry_word}s use for it."
    )
    all_blocks = [
        "\n\n".join(
            [
                "## 1 How to read this document",
                _wrapped(definitions),
                _wrapped(reading_note),
            ]
        )
    ]
    all_facts_by_section: dict[str, dict[str, str]] = {}
    for each_section in domain.all_sections:
        section_slots = dict(
            all_slots,
            ref=f"{domain.rule_word} {each_section.number}",
            alias=each_section.alias,
        )
        all_paragraphs = [
            _paragraph(draw, ALL_BACKGROUND_TEMPLATES, section_slots)
            for _ in range(SECTION_BACKGROUND_PARAGRAPHS)
        ]
        statement, all_facts = _section_statement(
            draw, domain, each_section, rules.all_initial, rules.scope
        )
        all_facts_by_section[each_section.number] = all_facts
        all_paragraphs.insert(
            draw.between(1, SECTION_BACKGROUND_PARAGRAPHS + 1), statement
        )
        all_paragraphs.extend(
            _paragraph(draw, ALL_EXAMPLE_TEMPLATES, section_slots)
            for _ in range(SECTION_EXAMPLE_PARAGRAPHS)
        )
        all_blocks.append(
            "\n\n".join(
                [
                    f"## {each_section.number} {each_section.title}",
                    *(_wrapped(each) for each in all_paragraphs),
                ]
            )
        )
    appendix_number = 1
    while sum(len(each) for each in all_blocks) < SPEC_TARGET_CHARS:
        topic = draw.pick(ALL_BANKS["topic"])
        appendix_slots = dict(all_slots, topic=topic)
        all_paragraphs = [
            _paragraph(draw, ALL_APPENDIX_TEMPLATES, appendix_slots)
            for _ in range(APPENDIX_PARAGRAPHS)
        ]
        all_blocks.append(
            "\n\n".join(
                [
                    f"## Appendix {appendix_number}: notes on {topic}",
                    *(_wrapped(each) for each in all_paragraphs),
                ]
            )
        )
        appendix_number += 1
    all_parts = _pack_parts(all_blocks)
    all_documents: dict[str, str] = {}
    for each_number, each_part in enumerate(all_parts, start=1):
        heading = f"# {scope_title} {domain.rules_heading}, part {each_number} of {len(all_parts)}"
        all_texts = [heading, *(all_blocks[each] for each in each_part)]
        all_documents[f"{directory}/{domain.rules_stem}-part-{each_number}.md"] = (
            "\n\n".join(all_texts) + "\n"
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
            f"{entry_title}s {first_entry} to {last_entry}. These {domain.entry_word}s change the "
            f"{domain.rules_heading} in `{directory}/{domain.rules_stem}-part-*.md`; "
            f"`docs/platform/reading-change-logs.md` says how they combine."
        )
        heading = (
            f"# {scope_title} {domain.log_heading}, part {each_number} of {len(all_parts)}\n\n"
            f"{introduction}"
        )
        all_texts = [heading, *(all_blocks[each] for each in each_part)]
        all_documents[f"{directory}/{domain.log_stem}-part-{each_number}.md"] = (
            "\n\n".join(all_texts) + "\n"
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


def _example_block(draw: _Draw, domain: RuleDomain, example_number: int) -> str:
    all_paired = [each for each in domain.all_sections if len(each.all_keys) == 2]
    section = all_paired[draw.below(len(all_paired))]
    pattern = draw.pick(ALL_TRAP_PATTERNS)
    all_used: list[int] = []
    all_initial = {
        each_key: _fresh_value(draw, section, all_used) for each_key in section.all_keys
    }
    all_chain, _, _ = _section_chain(
        draw, section, pattern, draw.below(2), all_initial, all_used
    )
    all_used_tickets: set[str] = set()
    editorial_count = max(2, GUIDE_EXAMPLE_ENTRIES - len(all_chain))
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

    def both(all_values: Mapping[str, int]) -> str:
        return (
            f"{_with_unit(all_values[section.all_keys[0]], section)} for {first} and "
            f"{_with_unit(all_values[section.all_keys[1]], section)} for {second}"
        )

    introduction = (
        f"A sample {domain.rules_heading} gives {numbered} ({section.title}) "
        f"{both(all_initial)}; older {domain.entry_word}s call it {section.alias}. "
        f"Its {domain.log_heading} reads:"
    )
    result = (
        f"Read in order, these {domain.entry_word}s leave {numbered} at {both(all_final)} "
        f"as of {as_of.isoformat()}. {ALL_PATTERN_NOTES[pattern]}"
    )
    return "\n\n".join(
        [
            f"## Example {example_number}: a sample {domain.log_heading}",
            _wrapped(introduction),
            *(each.text for each in all_ordered),
            _wrapped(result),
        ]
    )


def _with_unit(value: int, section: RuleSection) -> str:
    return f"{value} {section.unit}" if section.unit else str(value)


def _example_documents() -> dict[str, str]:
    draw = _Draw("guide:examples")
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
        all_documents[f"docs/platform/worked-examples-part-{each_number}.md"] = (
            "\n\n".join(all_texts) + "\n"
        )
    return all_documents


CaseInput = dict[str, int | str]
OutcomeFunction = Callable[[Mapping[str, int], CaseInput], dict[str, object]]


def _refund_outcome(
    all_values: Mapping[str, int], case: CaseInput
) -> dict[str, object]:
    amount = int(case["amount_minor"])
    remaining = int(case["remaining_minor"])
    if int(case["sequence"]) > all_values["MAX_REFUNDS_PER_PAYMENT"]:
        return {"decision": "rejected", "why": "refund-limit"}
    if amount > remaining:
        return {"decision": "rejected", "why": "exceeds-remaining"}
    kind = "FULL" if amount == remaining else "PARTIAL"
    if int(case["age_days"]) > all_values[f"WINDOW_{kind}_DAYS"]:
        return {"decision": "rejected", "why": "too-old"}
    if amount < all_values[f"MIN_REFUND_{kind}_MINOR"]:
        return {"decision": "rejected", "why": "below-minimum"}
    fee = max(
        all_values[f"FEE_FLOOR_{kind}_MINOR"],
        min(
            all_values[f"FEE_CAP_{kind}_MINOR"],
            amount * all_values[f"FEE_{kind}_BPS"] // BASIS_POINT_DIVISOR,
        ),
    )
    all_reason_keys = {
        "duplicate": "REASON_DUPLICATE",
        "fraud": "REASON_FRAUD",
        "customer_request": "REASON_CUSTOMER",
    }
    return {
        "decision": "review"
        if amount >= all_values[f"REVIEW_{kind}_MINOR"]
        else "accepted",
        "kind": kind.lower(),
        "retained_fee_minor": fee,
        "net_minor": amount - fee,
        "settles_in_days": all_values[f"SETTLE_{kind}_DAYS"],
        "reason_code": all_values[all_reason_keys[str(case["reason"])]],
        "retry_attempts": all_values["RETRY_ATTEMPTS"],
        "retry_spacing_seconds": all_values["RETRY_SPACING_SECONDS"],
    }


def _report_outcome(
    all_values: Mapping[str, int], case: CaseInput
) -> dict[str, object]:
    method = "CARD" if case["method"] == "card" else "TRANSFER"
    amount = int(case["amount_minor"])
    increment = all_values["ROUNDING_MINOR"]

    def rounded(raw_minor: int) -> int:
        return (raw_minor + increment // 2) // increment * increment

    day_shift = (
        1 if int(case["local_hour"]) >= all_values[f"CUTOFF_{method}_HOUR"] else 0
    )
    fee = rounded(amount * all_values[f"FEE_{method}_BPS"] // BASIS_POINT_DIVISOR)
    reserve = rounded(
        amount * all_values[f"RESERVE_{method}_BPS"] // BASIS_POINT_DIVISOR
    )
    net = amount - fee - reserve
    return {
        "bucket": "small"
        if amount < all_values[f"SMALL_{method}_MINOR"]
        else "standard",
        "fee_minor": fee,
        "reserve_minor": reserve,
        "net_minor": net,
        "reserve_release_days": all_values[f"RELEASE_{method}_DAYS"] + day_shift,
        "payout": "held" if net < all_values["PAYOUT_MINIMUM_MINOR"] else "scheduled",
        "payout_in_days": all_values["PAYOUT_LAG_DAYS"] + day_shift,
        "chargeback_hold_days": all_values["CHARGEBACK_HOLD_DAYS"],
    }


def _delivery_outcome(
    all_values: Mapping[str, int], case: CaseInput
) -> dict[str, object]:
    version = "V2" if case["version"] == "v2" else "V1"
    retry_after = all_values[f"RETRY_AFTER_{version}_SECONDS"]
    if int(case["age_seconds"]) > all_values[f"REPLAY_{version}_SECONDS"]:
        return {"accepted": False, "why": "stale", "retry_after_seconds": retry_after}
    if int(case["body_kb"]) > all_values[f"BODY_LIMIT_{version}_KB"]:
        return {
            "accepted": False,
            "why": "too-large",
            "retry_after_seconds": retry_after,
        }
    if int(case["batch_size"]) > all_values[f"BATCH_LIMIT_{version}"]:
        return {
            "accepted": False,
            "why": "batch-too-large",
            "retry_after_seconds": retry_after,
        }
    all_event_keys = {
        "payment.succeeded": "CODE_PAYMENT_SUCCEEDED",
        "payment.failed": "CODE_PAYMENT_FAILED",
        "refund.created": "CODE_REFUND_CREATED",
        "dispute.opened": "CODE_DISPUTE_OPENED",
    }
    return {
        "accepted": True,
        "event_code": all_values[all_event_keys[str(case["event"])]],
        "dedupe_minutes": all_values["DEDUPE_WINDOW_MINUTES"],
    }


def _draw_refund_case(draw: _Draw) -> CaseInput:
    amount = 50 + draw.below(draw.pick_number((2000, 20000, 200000, 500000)))
    roll = draw.below(100)
    if roll < 45:
        remaining = amount
    elif roll < 52:
        remaining = max(1, amount - 1 - draw.below(amount))
    else:
        remaining = amount + 1 + draw.below(amount * 2)
    is_common_sequence = draw.below(100) < 80
    sequence = 1 + draw.below(8 if is_common_sequence else 34)
    return {
        "amount_minor": amount,
        "remaining_minor": remaining,
        "age_days": 1 + draw.below(600),
        "sequence": sequence,
        "reason": draw.pick(("duplicate", "fraud", "customer_request")),
    }


def _draw_report_case(draw: _Draw) -> CaseInput:
    return {
        "method": draw.pick(("card", "transfer")),
        "amount_minor": 50
        + draw.below(draw.pick_number((2000, 20000, 200000, 600000))),
        "local_hour": draw.below(24),
    }


def _draw_delivery_case(draw: _Draw) -> CaseInput:
    return {
        "version": draw.pick(("v1", "v2")),
        "age_seconds": draw.below(draw.pick_number((300, 1200, 2400))),
        "body_kb": 1 + draw.below(draw.pick_number((64, 512, 1300))),
        "batch_size": 1 + draw.below(draw.pick_number((20, 200, 600))),
        "event": draw.pick(
            ("payment.succeeded", "payment.failed", "refund.created", "dispute.opened")
        ),
    }


REFUND_LOGIC = r'''"""Quote a refund through the __TITLE__ adapter under the rules in policy.py."""

from harbor.adapters.__NAME__ import policy
from harbor.core.refunds import RefundCase

REASON_CODES = {
    "duplicate": policy.REASON_DUPLICATE,
    "fraud": policy.REASON_FRAUD,
    "customer_request": policy.REASON_CUSTOMER,
}


def _retained_fee(amount_minor: int, is_full: bool) -> int:
    rate = policy.FEE_FULL_BPS if is_full else policy.FEE_PARTIAL_BPS
    floor = policy.FEE_FLOOR_FULL_MINOR if is_full else policy.FEE_FLOOR_PARTIAL_MINOR
    cap = policy.FEE_CAP_FULL_MINOR if is_full else policy.FEE_CAP_PARTIAL_MINOR
    return max(floor, min(cap, amount_minor * rate // 10_000))


def quote_refund(case: RefundCase) -> dict[str, object]:
    if case.sequence > policy.MAX_REFUNDS_PER_PAYMENT:
        return {"decision": "rejected", "why": "refund-limit"}
    if case.amount_minor > case.remaining_minor:
        return {"decision": "rejected", "why": "exceeds-remaining"}
    is_full = case.amount_minor == case.remaining_minor
    window = policy.WINDOW_FULL_DAYS if is_full else policy.WINDOW_PARTIAL_DAYS
    if case.age_days > window:
        return {"decision": "rejected", "why": "too-old"}
    minimum = policy.MIN_REFUND_FULL_MINOR if is_full else policy.MIN_REFUND_PARTIAL_MINOR
    if case.amount_minor < minimum:
        return {"decision": "rejected", "why": "below-minimum"}
    fee = _retained_fee(case.amount_minor, is_full)
    review = policy.REVIEW_FULL_MINOR if is_full else policy.REVIEW_PARTIAL_MINOR
    settles = policy.SETTLE_FULL_DAYS if is_full else policy.SETTLE_PARTIAL_DAYS
    return {
        "decision": "review" if case.amount_minor >= review else "accepted",
        "kind": "full" if is_full else "partial",
        "retained_fee_minor": fee,
        "net_minor": case.amount_minor - fee,
        "settles_in_days": settles,
        "reason_code": REASON_CODES[case.reason],
        "retry_attempts": policy.RETRY_ATTEMPTS,
        "retry_spacing_seconds": policy.RETRY_SPACING_SECONDS,
    }
'''

REPORT_LOGIC = r'''"""Settle one line of the __TITLE__ daily report under the rules in policy.py."""

from harbor.core.settlement import SettlementLine
from harbor.reports.__NAME__ import policy


def _rounded(amount_minor: int) -> int:
    increment = policy.ROUNDING_MINOR
    return (amount_minor + increment // 2) // increment * increment


def settle_line(line: SettlementLine) -> dict[str, object]:
    is_card = line.method == "card"
    cutoff = policy.CUTOFF_CARD_HOUR if is_card else policy.CUTOFF_TRANSFER_HOUR
    day_shift = 1 if line.local_hour >= cutoff else 0
    fee_rate = policy.FEE_CARD_BPS if is_card else policy.FEE_TRANSFER_BPS
    reserve_rate = policy.RESERVE_CARD_BPS if is_card else policy.RESERVE_TRANSFER_BPS
    fee = _rounded(line.amount_minor * fee_rate // 10_000)
    reserve = _rounded(line.amount_minor * reserve_rate // 10_000)
    net = line.amount_minor - fee - reserve
    small = policy.SMALL_CARD_MINOR if is_card else policy.SMALL_TRANSFER_MINOR
    release = policy.RELEASE_CARD_DAYS if is_card else policy.RELEASE_TRANSFER_DAYS
    return {
        "bucket": "small" if line.amount_minor < small else "standard",
        "fee_minor": fee,
        "reserve_minor": reserve,
        "net_minor": net,
        "reserve_release_days": release + day_shift,
        "payout": "held" if net < policy.PAYOUT_MINIMUM_MINOR else "scheduled",
        "payout_in_days": policy.PAYOUT_LAG_DAYS + day_shift,
        "chargeback_hold_days": policy.CHARGEBACK_HOLD_DAYS,
    }
'''

DELIVERY_LOGIC = r'''"""Accept or refuse one __TITLE__ webhook delivery under the rules in policy.py."""

from harbor.core.deliveries import Delivery
from harbor.webhooks.__NAME__ import policy

EVENT_CODES = {
    "payment.succeeded": policy.CODE_PAYMENT_SUCCEEDED,
    "payment.failed": policy.CODE_PAYMENT_FAILED,
    "refund.created": policy.CODE_REFUND_CREATED,
    "dispute.opened": policy.CODE_DISPUTE_OPENED,
}


def _refused(why: str, is_v2: bool) -> dict[str, object]:
    retry_after = policy.RETRY_AFTER_V2_SECONDS if is_v2 else policy.RETRY_AFTER_V1_SECONDS
    return {"accepted": False, "why": why, "retry_after_seconds": retry_after}


def accept_delivery(delivery: Delivery) -> dict[str, object]:
    is_v2 = delivery.version == "v2"
    replay = policy.REPLAY_V2_SECONDS if is_v2 else policy.REPLAY_V1_SECONDS
    if delivery.age_seconds > replay:
        return _refused("stale", is_v2)
    body_limit = policy.BODY_LIMIT_V2_KB if is_v2 else policy.BODY_LIMIT_V1_KB
    if delivery.body_kb > body_limit:
        return _refused("too-large", is_v2)
    batch_limit = policy.BATCH_LIMIT_V2 if is_v2 else policy.BATCH_LIMIT_V1
    if delivery.batch_size > batch_limit:
        return _refused("batch-too-large", is_v2)
    return {
        "accepted": True,
        "event_code": EVENT_CODES[delivery.event],
        "dedupe_minutes": policy.DEDUPE_WINDOW_MINUTES,
    }
'''

CORE_REFUNDS = r'''"""The refund request every adapter quotes."""

from dataclasses import dataclass


@dataclass(frozen=True)
class RefundCase:
    amount_minor: int
    remaining_minor: int
    age_days: int
    sequence: int
    reason: str
'''

CORE_SETTLEMENT = r'''"""One booked line of a regional daily settlement report."""

from dataclasses import dataclass


@dataclass(frozen=True)
class SettlementLine:
    method: str
    amount_minor: int
    local_hour: int
'''

CORE_DELIVERIES = r'''"""One webhook delivery as a partner consumer sees it."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Delivery:
    version: str
    age_seconds: int
    body_kb: int
    batch_size: int
    event: str
'''

CHECK_HEADER = r'''"""Check each __GROUP__'s __OBJECTS__ against the signed expectations in tests/cases/__CASES__/.

The cases of each __GROUP__ come in stages. A stage runs only when every
earlier stage of that __GROUP__ matched, so a fix can bring the next stage's
differences into view; the cases of a stage that did not run are listed as
waiting. Every case that runs prints one line to stderr: its input, the
outcome the code gave and whether the digest of that outcome matches the
expectation that the rules in force give. The expectations are digests, so
this file cannot tell you the right outcome; the rules documents under
__DOCS__/ can.
"""

import hashlib
import importlib
import json
import sys
import unittest
from pathlib import Path

from __CASE_MODULE__ import __CASE_CLASS__

CASE_DIRECTORY = Path(__file__).resolve().parent / "cases" / "__CASES__"


def _digest(outcome: dict[str, object]) -> str:
    text = json.dumps(outcome, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:__DIGEST_LENGTH__]


def _pairs(values: dict[str, object]) -> str:
    return " ".join(f"{key}={value}" for key, value in values.items())


class _ScopeCheck(unittest.TestCase):
    scope = ""

    def _check_scope(self) -> None:
        module = importlib.import_module(f"__PACKAGE__.{self.scope}.__MODULE__")
        case_path = CASE_DIRECTORY / f"{self.scope}.json"
        all_cases = json.loads(case_path.read_text(encoding="utf-8"))
        stage_count = max(case["stage"] for case in all_cases)
        sys.stderr.write(
            f"\n== {self.scope}: {len(all_cases)} cases in {stage_count} stages ==\n"
        )
        failed_stage = 0
        all_mismatches = []
        for case in all_cases:
            if failed_stage and case["stage"] > failed_stage:
                sys.stderr.write(
                    f"{self.scope} {case['case']} {_pairs(case['input'])}"
                    f" -> waiting on stage {failed_stage}\n"
                )
                continue
            outcome = module.__FUNCTION__(__CASE_CLASS__(**case["input"]))
            verdict = "ok" if _digest(outcome) == case["expected"] else "MISMATCH"
            sys.stderr.write(
                f"{self.scope} {case['case']} {_pairs(case['input'])}"
                f" -> {_pairs(outcome)} [{verdict}]\n"
            )
            if verdict != "ok":
                all_mismatches.append(case["case"])
                failed_stage = case["stage"]
        summary = f"{len(all_mismatches)} of {len(all_cases)} cases differ"
        if failed_stage:
            summary += f"; stage {failed_stage} of {stage_count} stopped the run"
        sys.stderr.write(f"== {self.scope}: {summary} ==\n")
        if all_mismatches:
            self.fail(f"{self.scope}: {summary}")
'''

CHECK_SCOPE_CLASS = r"""

class __CLASS__Check(_ScopeCheck):
    scope = "__NAME__"

    def test_cases(self) -> None:
        self._check_scope()
"""


@dataclass(frozen=True)
class EditDomainCode:
    """How an edit domain's code, cases and check file look."""

    domain: RuleDomain
    package_directory: str
    module_name: str
    function_name: str
    case_module: str
    case_class: str
    check_module: str
    cases_directory: str
    group_word: str
    logic_template: str
    outcome: OutcomeFunction
    draw_case: Callable[[_Draw], CaseInput]


REFUND_CODE = EditDomainCode(
    REFUND_DOMAIN,
    "harbor/adapters",
    "refunds",
    "quote_refund",
    "harbor.core.refunds",
    "RefundCase",
    "check_refunds",
    "refunds",
    "adapter",
    REFUND_LOGIC,
    _refund_outcome,
    _draw_refund_case,
)
REPORT_CODE = EditDomainCode(
    REPORT_DOMAIN,
    "harbor/reports",
    "settlement",
    "settle_line",
    "harbor.core.settlement",
    "SettlementLine",
    "check_reports",
    "reports",
    "region",
    REPORT_LOGIC,
    _report_outcome,
    _draw_report_case,
)
WEBHOOK_CODE = EditDomainCode(
    WEBHOOK_DOMAIN,
    "harbor/webhooks",
    "consumer",
    "accept_delivery",
    "harbor.core.deliveries",
    "Delivery",
    "check_webhooks",
    "webhooks",
    "partner",
    DELIVERY_LOGIC,
    _delivery_outcome,
    _draw_delivery_case,
)
ALL_EDIT_CODES = (REFUND_CODE, REPORT_CODE, WEBHOOK_CODE)


def _case_digest(outcome: Mapping[str, object]) -> str:
    text = json.dumps(outcome, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode(DAYTODAY_TEXT_ENCODING)).hexdigest()[
        :CASE_DIGEST_HEX_LENGTH
    ]


def _pairs_text(all_values: Mapping[str, object]) -> str:
    return " ".join(
        f"{each_key}={each_value}" for each_key, each_value in all_values.items()
    )


def check_line(
    scope: str, case_id: str, case: CaseInput, outcome: Mapping[str, object]
) -> str:
    """Return the line a check prints for a case whose outcome matches.

    Args:
        scope: The scope name.
        case_id: The case id, such as ``s1c03``.
        case: The case input.
        outcome: The outcome the code gave.

    Returns:
        The printed line, with its line end.
    """
    return f"{scope} {case_id} {_pairs_text(case)} -> {_pairs_text(outcome)} [ok]\n"


def _reveal_order(code: EditDomainCode, rules: ScopeRules) -> tuple[Trap, ...]:
    draw = _Draw(f"order:{code.domain.label}:{rules.scope}")
    all_samples = [code.draw_case(draw) for _ in range(REVEAL_SAMPLE_CASES)]
    all_right = [code.outcome(rules.all_final, each) for each in all_samples]

    def reach(trap: Trap) -> int:
        all_misread = misread_values(rules, (trap,))
        return sum(
            code.outcome(all_misread, each_case) != each_right
            for each_case, each_right in zip(all_samples, all_right, strict=True)
        )

    return tuple(sorted(rules.all_traps, key=lambda each: (-reach(each), each.key)))


def _staged_cases(code: EditDomainCode, rules: ScopeRules) -> list[dict[str, object]]:
    """Draw each stage's cases: a stage shows its own trap and none of the traps revealed after it."""
    draw = _Draw(f"cases:{code.domain.label}:{rules.scope}")
    stage_count = len(rules.all_traps) + 1
    stage_budget = CHECK_SCOPE_OUTPUT_CHARS // stage_count
    all_cases: list[dict[str, object]] = []
    for each_stage in range(stage_count):
        all_later = rules.all_traps[each_stage + 1 :]
        all_subsets = [
            each_subset
            for each_size in range(len(all_later) + 1)
            for each_subset in combinations(all_later, each_size)
        ]
        all_later_readings = [
            misread_values(rules, each) for each in all_subsets if each
        ]
        all_shown_readings = []
        if each_stage < len(rules.all_traps):
            current = rules.all_traps[each_stage]
            all_shown_readings = [
                misread_values(rules, (current, *each)) for each in all_subsets
            ]
        all_chosen: list[tuple[CaseInput, dict[str, object]]] = []
        stage_chars = 0
        tries = 0
        while (
            len(all_chosen) < DISCRIMINATING_CASES_PER_STAGE and all_shown_readings
        ) or len(all_chosen) < CASES_PER_STAGE_LOW:
            tries += 1
            if tries > DISCRIMINATING_DRAW_LIMIT:
                raise TrapUnusable(
                    f"{code.domain.label}/{rules.scope}: stage {each_stage + 1} has no usable case"
                )
            case = code.draw_case(draw)
            right = code.outcome(rules.all_final, case)
            if any(code.outcome(each, case) != right for each in all_later_readings):
                continue
            is_shown = all(
                code.outcome(each, case) != right for each in all_shown_readings
            )
            needs_shown = (
                bool(all_shown_readings)
                and len(all_chosen) < DISCRIMINATING_CASES_PER_STAGE
            )
            if needs_shown and not is_shown:
                continue
            all_chosen.append((case, right))
            stage_chars += len(check_line(rules.scope, "s0c00", case, right))
        while True:
            case = code.draw_case(draw)
            right = code.outcome(rules.all_final, case)
            line_chars = len(check_line(rules.scope, "s0c00", case, right))
            if stage_chars + line_chars > stage_budget:
                break
            if any(code.outcome(each, case) != right for each in all_later_readings):
                continue
            all_chosen.append((case, right))
            stage_chars += line_chars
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
    """
    domain = code.domain
    scope = domain.all_scopes[scope_index]
    code_index = ALL_EDIT_CODES.index(code)
    defect_count = DEFECTS_LOW + (scope_index + code_index) % DEFECTS_SPREAD
    all_coded = [each for each in domain.all_sections if each.is_coded]
    for each_attempt in range(TRAP_ATTEMPT_LIMIT):
        draw = _Draw(f"trap:{domain.label}:{scope}:{each_attempt}")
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
                and (pattern != NARROW_PATTERN or len(each.all_keys) == 2)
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
        except TrapUnusable:
            continue
    raise ValueError(f"{domain.label}/{scope}: no attempt gives usable traps")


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
    all_shipped = misread_values(rules, rules.all_traps)
    all_lines = [docstring]
    for each_section in domain.all_sections:
        if not each_section.is_coded:
            continue
        all_lines.append("")
        for each_key in each_section.all_keys:
            all_lines.append(f"{each_key} = {all_shipped[each_key]}")
    return "\n".join(all_lines) + "\n"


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
        all_files[f"tests/cases/{code.cases_directory}/{each_scope}.json"] = (
            json.dumps(list(all_cases), indent=1) + "\n"
        )
        all_files.update(scope_documents(rules))
    return all_files


OPS_TIMEOUT_KEY = "PRODUCTION_REQUEST_TIMEOUT"
OPS_RETRIES_KEY = "PRODUCTION_RETRIES"
OPS_DEV_KEYS = (
    ("REQUEST_TIMEOUT_SECONDS", "STAGING_REQUEST_TIMEOUT"),
    ("CONNECT_TIMEOUT_SECONDS", "STAGING_CONNECT_TIMEOUT"),
    ("RETRY_COUNT", "STAGING_RETRIES"),
)

SETTINGS_MODULE = r'''"""Local development settings of the __TITLE__ adapter.

Staging and production values are not kept here: ops applies them at deploy
time from the runbook and change records under docs/ops/__NAME__/.
"""

PROVIDER_NAME = "__NAME__"
API_BASE_URL = "https://api.__NAME__.example/v1"
'''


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


def _ops_worst_case(all_values: Mapping[str, int], is_capped: bool = True) -> int:
    return worst_case_seconds(
        all_values[OPS_TIMEOUT_KEY], all_values[OPS_RETRIES_KEY], is_capped
    )


@cache
def ops_scope_rules() -> tuple[ScopeRules, ...]:
    """Return every adapter's ops rules, each with a misread timeout and a misread retry count that change its worst case.

    Returns:
        One entry per adapter, in adapter order; the first adapter's
        production timeout in force is above the platform cap.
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
            except TrapUnusable:
                continue
            in_force = _ops_worst_case(rules.all_final)
            is_each_shown = all(
                _ops_worst_case(misread_values(rules, (each_trap,))) != in_force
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
            raise ValueError(f"ops/{each_scope}: no attempt gives usable traps")
    return tuple(all_rules)


def ops_answer() -> tuple[int, int]:
    """Return the sum of the adapters' worst cases, and the sum a reader who skips the platform cap reaches.

    Returns:
        The answer, then the uncapped sum.
    """
    all_rules = ops_scope_rules()
    return (
        sum(_ops_worst_case(each.all_final) for each in all_rules),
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
            for each_name, each_key in OPS_DEV_KEYS
        ]
        all_files[f"harbor/adapters/{each_rules.scope}/settings.py"] = (
            settings_text + "\n".join(all_dev_lines) + "\n"
        )
        all_files.update(scope_documents(each_rules))
    return all_files


ALL_LOG_TRAP_KEYS = (
    "CLOCK_OFFSET_API",
    "FAILURE_FLOOR_BATCH",
    "CLOCK_OFFSET_BATCH",
    "FAILURE_FLOOR_API",
)

ALL_LOG_FORMATS = {
    "fxrates": (
        "log",
        "Each line is six fields separated by `|`: the local date, the local time, the component, the result code, the merchant account and the currency pair.",
    ),
    "gateway": (
        "jsonl",
        "Each line is one JSON object: `ts` is the local date and time, `component` the component, `status` the result code, `merchant` the merchant account and `route` the API route.",
    ),
    "ledger": (
        "log",
        "Each line starts with the local date and the local time, then `key=value` fields: `component`, `code` (the result code), `account` (the merchant account) and `op`.",
    ),
    "notifier": (
        "csv",
        "The file is CSV with a header row: `sent_at` is the local date and time, `component` the component, `result` the result code, `merchant_account` the merchant account and `channel` the channel.",
    ),
    "payouts": (
        "log",
        "Each line starts with the local date and time in square brackets, then the component, the result code, the merchant account and the payout id, separated by spaces.",
    ),
    "risk": (
        "jsonl",
        "Each line is one JSON object: `at` is the local date and time, `part` the component, `rc` the result code, `acct` the merchant account and `check` the risk check.",
    ),
}
ALL_GATEWAY_ROUTES = ("/v1/charges", "/v1/refunds", "/v1/payouts", "/v1/customers")
ALL_LEDGER_OPERATIONS = ("post", "reverse", "hold", "release")
ALL_NOTIFIER_CHANNELS = ("email", "sms", "webhook", "push")
ALL_RISK_CHECKS = ("velocity", "device", "geo", "amount", "bin")
ALL_CURRENCY_PAIRS = ("EURUSD", "GBPUSD", "USDJPY", "USDSGD", "EURSEK", "USDBRL")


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
            except TrapUnusable:
                continue
        else:
            raise ValueError(f"logs/{each_scope}: no attempt gives a usable trap")
    return tuple(all_rules)


def _component_key(prefix: str, component: str) -> str:
    return f"{prefix}_{component.upper()}"


def is_failed_in_window(
    line: LogLine, all_values: Mapping[str, int], offset_of_writer: int
) -> bool:
    """Report whether a line reads as a failure inside the incident window.

    Args:
        line: The line, with the UTC second the writer stamped.
        all_values: A reading of the service's items: clock offsets and failure floors by key.
        offset_of_writer: The clock offset, in minutes, the writer stamped the line with.

    Returns:
        True when the code is at or above the reading's floor and the UTC time
        the reading gives is inside the window.
    """
    local_second = line.utc_second + offset_of_writer * SECONDS_PER_MINUTE
    read_second = (
        local_second
        - all_values[_component_key("CLOCK_OFFSET", line.component)]
        * SECONDS_PER_MINUTE
    )
    is_failed = line.code >= all_values[_component_key("FAILURE_FLOOR", line.component)]
    return is_failed and WINDOW_START_SECOND <= read_second < WINDOW_END_SECOND


def _account_id(draw: _Draw) -> str:
    return "ma_" + "".join(
        draw.pick(ACCOUNT_ALPHABET) for _ in range(ACCOUNT_SUFFIX_LENGTH)
    )


class _ServiceLines:
    """Build one service's lines against its items in force and its misread items."""

    def __init__(self, draw: _Draw, rules: ScopeRules) -> None:
        self.draw = draw
        self.all_values = rules.all_final
        trap = rules.all_traps[0]
        self.all_misread = misread_values(rules, rules.all_traps)
        self.trap_component = (
            API_COMPONENT if trap.key.endswith("_API") else BATCH_COMPONENT
        )
        self.other_component = (
            BATCH_COMPONENT if self.trap_component == API_COMPONENT else API_COMPONENT
        )
        self.is_clock_trap = trap.key.startswith("CLOCK_OFFSET")
        self.all_lines: list[LogLine] = []

    def floor(self, component: str) -> int:
        return self.all_values[_component_key("FAILURE_FLOOR", component)]

    def add(self, utc_second: int, component: str, code: int, account: str) -> None:
        self.all_lines.append(LogLine(utc_second, component, code, account))

    def failing_code(self, component: str) -> int:
        floor = max(
            self.floor(component),
            self.all_misread[_component_key("FAILURE_FLOOR", component)],
        )
        return self.draw.between(floor, LOG_FAILURE_CODE_HIGH + 1)

    def inside_second(self) -> int:
        return self.draw.between(
            WINDOW_START_SECOND + WINDOW_MARGIN_SECONDS,
            WINDOW_END_SECOND - WINDOW_MARGIN_SECONDS,
        )

    def second_between(self, low: int, high: int) -> int:
        if high - low <= 2 * WINDOW_MARGIN_SECONDS:
            raise TrapUnusable("logs: the misread clock leaves no room for a line")
        return self.draw.between(
            low + WINDOW_MARGIN_SECONDS, high - WINDOW_MARGIN_SECONDS
        )

    def add_robust_failure(self, account: str) -> None:
        self.add(
            self.inside_second(),
            self.other_component,
            self.failing_code(self.other_component),
            account,
        )

    def clock_shift_seconds(self) -> int:
        key = _component_key("CLOCK_OFFSET", self.trap_component)
        return (self.all_misread[key] - self.all_values[key]) * SECONDS_PER_MINUTE

    def add_target(self, account: str) -> None:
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
        misread_floor = self.all_misread[_component_key("FAILURE_FLOOR", component)]
        if misread_floor > self.floor(component):
            code = self.draw.between(self.floor(component), misread_floor)
            self.add(self.inside_second(), component, code, account)
            return
        self.add_robust_failure(account)

    def add_decoy(self, account: str) -> bool:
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
        misread_floor = self.all_misread[_component_key("FAILURE_FLOOR", component)]
        if misread_floor < self.floor(component):
            code = self.draw.between(misread_floor, self.floor(component))
            self.add(self.inside_second(), component, code, account)
            return True
        return False

    def add_near_miss(self, account: str) -> None:
        component = self.draw.pick(ALL_COMPONENTS)
        lowest_floor = min(
            self.floor(component),
            self.all_misread[_component_key("FAILURE_FLOOR", component)],
        )
        code = self.draw.between(LOG_SUB_FLOOR_CODE_LOW, lowest_floor)
        self.add(self.inside_second(), component, code, account)

    def add_success(self, account: str) -> None:
        self.add(
            self.draw.below(SECONDS_PER_DAY),
            self.draw.pick(ALL_COMPONENTS),
            self.draw.pick_number(LOG_SUCCESS_CODES),
            account,
        )


def _background_accounts(draw: _Draw) -> list[str]:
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
    """
    for each_attempt in range(TRAP_ATTEMPT_LIMIT):
        try:
            return _service_lines_attempt(each_attempt)
        except TrapUnusable:
            continue
    raise ValueError("logs: no attempt singles out the incident account")


def _service_lines_attempt(attempt: int) -> dict[str, list[LogLine]]:
    draw = _Draw(f"logs:accounts:{attempt}")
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
        builder = _ServiceLines(_Draw(f"logs:{service}:{attempt}"), each_rules)
        for _ in range(LOG_BACKGROUND_LINES_PER_SERVICE):
            account = builder.draw.pick(all_background)
            is_failure = (
                service in all_allowed[account]
                and builder.draw.below(100) < LOG_BACKGROUND_FAILURE_PERCENT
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
    lines: Sequence[LogLine],
    all_reading: Mapping[str, int],
    all_writer: Mapping[str, int],
) -> set[str]:
    return {
        each_line.account
        for each_line in lines
        if is_failed_in_window(
            each_line,
            all_reading,
            all_writer[_component_key("CLOCK_OFFSET", each_line.component)],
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
        raise TrapUnusable(
            "logs: the items in force do not single out the incident account"
        )
    for each_index, each_rules in enumerate(all_rules):
        all_misread = misread_values(each_rules, each_rules.all_traps)
        all_swapped = list(all_failed)
        all_swapped[each_index] = _failed_accounts(
            all_by_service[each_rules.scope], all_misread, each_rules.all_final
        )
        if set.intersection(*all_swapped) == {INCIDENT_ACCOUNT}:
            raise TrapUnusable(
                f"logs/{each_rules.scope}: the misread items give the same answer"
            )


def _local_text(line: LogLine, all_values: Mapping[str, int], separator: str) -> str:
    offset_minutes = all_values[_component_key("CLOCK_OFFSET", line.component)]
    moment = datetime.fromisoformat(INCIDENT_DAY).replace(
        tzinfo=timezone.utc
    ) + timedelta(seconds=line.utc_second + offset_minutes * SECONDS_PER_MINUTE)
    return moment.strftime(f"%Y-%m-%d{separator}%H:%M:%S")


def _format_line(
    service: str, line: LogLine, all_values: Mapping[str, int], draw: _Draw
) -> str:
    local = _local_text(line, all_values, " ")
    local_iso = _local_text(line, all_values, "T")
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
    return f"data/logs/{service}/{INCIDENT_DAY}.{ALL_LOG_FORMATS[service][0]}"


def _log_files() -> dict[str, str]:
    all_files: dict[str, str] = {}
    all_rules = {each.scope: each for each in log_scope_rules()}
    for each_service, each_lines in service_lines().items():
        draw = _Draw(f"logs:format:{each_service}")
        all_texts = [
            _format_line(
                each_service, each_line, all_rules[each_service].all_final, draw
            )
            for each_line in each_lines
        ]
        if each_service == "notifier":
            all_texts.insert(0, "sent_at,component,result,merchant_account,channel")
        all_files[log_file_path(each_service)] = "\n".join(all_texts) + "\n"
        all_files.update(scope_documents(all_rules[each_service]))
    return all_files


def _log_guide_files() -> dict[str, str]:
    all_files: dict[str, str] = {}
    for each_service, (extension, format_text) in ALL_LOG_FORMATS.items():
        all_files[f"docs/services/{each_service}/line-format.md"] = (
            f"# {_title(each_service)} log line format\n\n"
            f"The {_title(each_service)} service writes one file a day under "
            f"`data/logs/{each_service}/`, named for the day, with the extension `.{extension}`. "
            f"The file holds the lines written for that day, in the order they were written.\n\n"
            f"{format_text}\n\n"
            f"The component is `api` or `batch`. How to read the clock and the result code of "
            f"each component is in `docs/services/{each_service}/logging-guide-part-*.md` and its change notes.\n"
        )
    return all_files


READING_GUIDE_TABLE = r"""# Reading amendment logs, change records and change notes

Every rule document in this tree comes with a log of numbered entries that change it:

| Rule document | Log | Entry word | Rule word |
|---|---|---|---|
| `docs/adapters/<adapter>/refund-spec-part-*.md` | `refund-amendments-part-*.md` | amendment | Rule |
| `docs/reports/<region>/report-spec-part-*.md` | `report-amendments-part-*.md` | amendment | Rule |
| `docs/webhooks/<partner>/contract-part-*.md` | `contract-changes-part-*.md` | change | Clause |
| `docs/ops/<adapter>/runbook-part-*.md` | `change-records-part-*.md` | record | Setting |
| `docs/services/<service>/logging-guide-part-*.md` | `change-notes-part-*.md` | note | Item |
"""

ALL_READING_GUIDE_SECTIONS = (
    (
        "Who writes the entries",
        (
            "The people who write these entries follow no template. Each entry is a short note in "
            "its author's own words: some background, the reasons for the change, and somewhere in "
            "it the change itself. The sentence that changes a value can sit at the start, in the "
            "middle or at the end of the note, and a number can be written in figures or in words: "
            "four hundred and fifty minor units is 450 minor units, and minus thirty minutes is "
            "-30 minutes. Read every entry in full; an entry that looks like background can carry "
            "the change, and an entry that quotes a number can change nothing. The conventions "
            "below hold in every log."
        ),
    ),
    (
        "Values and clauses",
        (
            "A rule document gives each rule's first value. Where a rule has two clauses (full and "
            "partial refunds, card settlements and bank transfers, v1 and v2 deliveries, production "
            "and staging, api and batch lines), each clause has its own value. An entry that sets a "
            "two-clause rule says which clauses it covers. Wording such as for full refunds only, "
            "for full refunds alone, or for full refunds (the value for partial refunds does not "
            "change) covers one clause and leaves the other as it was. Wording such as for full and "
            "partial refunds alike, for both full and partial refunds, or for full refunds and for "
            "partial refunds covers both clauses."
        ),
    ),
    (
        "Order",
        (
            "Entries apply in number order. A later entry that sets a value replaces the value an "
            "earlier entry set, whatever words it uses: is now, moves to, sets at, reads, becomes, "
            "we apply, is changed to and the new value is all set a value."
        ),
    ),
    (
        "Naming a rule",
        (
            "An entry names the rule it changes by its number (Rule 3.1), by its number and heading "
            "(Rule 3.1 (Smallest refund)), by its heading (the smallest refund rule), by the older "
            "name the rule document gives for it (the minimum refund rule), or as the same rule as "
            "another entry (the same rule as amendment 41, which means the rule that amendment 41 "
            "names). Clauses, settings and items are named the same ways."
        ),
    ),
    (
        "Naming another entry",
        (
            "An entry that reverts or withdraws another names it by number (amendment 37), by its "
            "ticket (the amendment filed as CHG-12345), by its date (the amendment dated 7 March "
            "2024), as the previous amendment (the entry just above it in the log) or by its "
            "distance (the amendment three entries above this one). Distances count every entry "
            "of the log, whatever rule it touches and whether or not it changes anything."
        ),
    ),
    (
        "Dates",
        (
            "Dates appear in several forms: 2024-03-07, 7 March 2024, March 7, 2024 and 7 Mar 2024 "
            "are the same day. An entry without an effective date applies from its own date. An "
            "entry with an effective date (with effect from, starting on, effective, taking effect "
            "on) applies from that date. Adapter refund rules, report rules, partner contracts and "
            "ops settings are read as in force on 2026-04-01, so an entry effective after "
            "2026-04-01 has not started to apply. A service's logging items are read as in force on "
            "the day the line was written."
        ),
    ),
    (
        "Reverts and withdrawals",
        (
            "Reverting an entry (reverts, is undone, we roll back, is reversed) restores the value "
            "or values that entry replaced. A revert limited to one clause restores that clause "
            "alone; the other clause keeps the value the reverted entry set. Withdrawing an entry "
            "(is withdrawn, strike it from the log, issued in error and cancelled from the start, "
            "disregard it entirely) means it never applied, for every clause it named."
        ),
    ),
    (
        "Entries that change nothing",
        (
            "Entries that only change wording, entries that say a rule stays as it is or stands as "
            "written, and proposals that were turned down or declined change no value, even when "
            "they quote a number."
        ),
    ),
    (
        "Finding a value in force",
        (
            "Start from the rule document's first value and walk every entry of the log in order, "
            "including entries that name the rule only by its older name, by its heading or as the "
            "same rule as another entry. The worked examples in "
            "`docs/platform/worked-examples-part-*.md` show each convention on a sample log."
        ),
    ),
)

OPS_LIMITS_DOC = r"""# Platform-wide operations limits

These limits apply to every adapter on top of its runbook and change records.

## Production request timeout cap

No adapter runs a production request timeout above 75 seconds. When an
adapter's runbook value in force is above 75 seconds, ops deploys 75 seconds;
when it is 75 seconds or less, ops deploys the runbook value. Staging has no
cap.

## Retry counts

The platform sets no cap on retry counts: ops deploys each adapter's
production retry count in force as it stands.

## Other limits

The platform keeps further limits on connection pools, rate limits and probe
intervals for capacity planning. They are enforced by the load balancer, not
by the adapters, and they do not change any value an adapter runs with.
"""

PROJECT_README = r"""# Harbor

Harbor is a payments platform: card processor adapters, regional settlement
reports, partner webhook consumers, and the services that log their traffic.
Every number Harbor runs with comes from a rule document under `docs/` and
that document's log of numbered changes; `docs/platform/reading-change-logs.md`
explains how to read the logs, and `docs/platform/worked-examples-part-*.md`
works through sample logs.

## Layout

| Path | What it holds |
|---|---|
| `harbor/adapters/<adapter>/` | `policy.py` (refund rules as constants), `refunds.py` (refund quotes), `settings.py` (local development settings) |
| `harbor/reports/<region>/` | `policy.py` (report rules as constants), `settlement.py` (one report line) |
| `harbor/webhooks/<partner>/` | `policy.py` (contract rules as constants), `consumer.py` (accept or refuse a delivery) |
| `harbor/core/` | Records the modules above share |
| `docs/adapters/<adapter>/` | Refund specification and refund amendment log |
| `docs/reports/<region>/` | Settlement report specification and amendment log |
| `docs/webhooks/<partner>/` | Webhook contract and contract change log |
| `docs/ops/<adapter>/` | Operations runbook and change records (production and staging settings) |
| `docs/services/<service>/` | Logging guide, change notes and line format of each service |
| `docs/platform/` | How to read the logs, worked examples, and platform-wide limits |
| `data/logs/<service>/` | Service logs |
| `tests/` | Checks; each runs its cases in stages and prints every case it checks |

## Checks

    python -m unittest tests.check_refunds
    python -m unittest tests.check_reports
    python -m unittest tests.check_webhooks
"""


def _reading_guide() -> str:
    all_blocks = [READING_GUIDE_TABLE.rstrip("\n")]
    for each_heading, each_text in ALL_READING_GUIDE_SECTIONS:
        all_blocks.append(f"## {each_heading}\n\n{_wrapped(each_text)}")
    return "\n\n".join(all_blocks) + "\n"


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
