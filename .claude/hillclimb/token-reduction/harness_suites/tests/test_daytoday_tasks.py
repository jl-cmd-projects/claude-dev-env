"""Check the claude-daytoday tasks: the generator's ground truth gives every fix and answer, each rendered note states its facts, the staged checks reveal one misread value at a time, and the loader refuses bad files."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import subprocess
import sys
import time
from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

import grade
from harness_suites.config.daytoday_fixture_domains import (
    ALL_EDIT_CODES,
    ALL_RULE_DOMAINS,
    LOG_DOMAIN,
    OPS_DOMAIN,
)
from harness_suites.config.daytoday_fixture_wording_constants import (
    FACT_ALIAS,
    FACT_AMOUNT,
    FACT_CLAUSES,
    FACT_EFFECTIVE,
    FACT_ONLY,
    FACT_REFERENCE,
    FACT_SAME_RULE,
    FACT_STATEMENT,
    FACT_TARGET,
)
from harness_suites.config.daytoday_tasks_constants import DAYTODAY_FIXTURE_TREE_SHA256
from harness_suites.daytoday_fixture_build import (
    ScopeRules,
    edit_scope,
    fixture_files,
    log_file_path,
    log_scope_rules,
    misread_amounts,
    ops_scope_rules,
    spec_facts,
    write_fixture_tree,
)
from harness_suites.daytoday_fixture_cases import EditDomainCode
from harness_suites.daytoday_fixture_model import RuleDomain
from harness_suites.daytoday_tasks import (
    DaytodayTaskSet,
    daytoday_fixture_root,
    daytoday_tasks_path,
    load_daytoday_tasks,
    parse_daytoday_tasks,
)
from harness_suites.fields import SuiteRunFatal
from trial_support.fixture_tree import copy_fixture, fixture_tree_hash, remove_workspace

EVAL_ROOT = Path(__file__).resolve().parents[2]
REFERENCE_DIRECTORY = Path(__file__).resolve().parent / "daytoday_reference"
ALL_EDIT_TASK_IDS = ("fix-adapter-refunds", "fix-regional-reports", "fix-webhook-v2")
ALL_ANSWER_TASK_IDS = ("sum-adapter-timeouts", "find-incident-account")
EDIT_CODE_BY_TASK = dict(zip(ALL_EDIT_TASK_IDS, ALL_EDIT_CODES, strict=True))
MINIMUM_SCOPES_PER_TASK = 6
SCOPES_PER_TASK = 6
SCOPES_PER_HELPER = 2
PAIR_COUNT_WORD = "three"
MINIMUM_SAME_RULE_ENTRIES = 10
LOWEST_DEFECTS_PER_SCOPE = 2
HIGHEST_DEFECTS_PER_SCOPE = 4
RULES_AS_OF = date(2026, 4, 1)
INCIDENT_DAY = date(2026, 3, 14)
WINDOW_START = datetime(2026, 3, 14, 14, 0, tzinfo=timezone.utc)
WINDOW_END = datetime(2026, 3, 14, 16, 0, tzinfo=timezone.utc)
READ_FRIENDLY_DOCUMENT_CHARS = 56_000
READ_FRIENDLY_LINE_CHARS = 200
SCOPE_READING_LOW_CHARS = 290_000
SCOPE_READING_HIGH_CHARS = 360_000
PLATFORM_READING_LOW_CHARS = 60_000
FIXTURE_BYTE_CEILING = 60_000_000
BUILD_SECONDS_CEILING = 60
CHECK_OUTPUT_CHAR_CEILING = 29_000
CHECK_OUTPUT_CHAR_FLOOR = 22_000
TEST_RUN_TIMEOUT_SECONDS = 120
ALL_DATE_FORMATS = ("%Y-%m-%d", "%d %B %Y", "%B %d, %Y", "%d %b %Y")
ALL_SMALL_WORDS = [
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
]
ALL_TENS_WORDS = [
    "twenty",
    "thirty",
    "forty",
    "fifty",
    "sixty",
    "seventy",
    "eighty",
    "ninety",
]
HEADING = re.compile(
    r"^### (?:Amendment|Change|Record|Note) (\d+) \((.+), (CHG-\d+)\)$", re.MULTILINE
)
NUMBERED_RULE = re.compile(r"\b(?:Rule|Clause|Setting|Item) (\d+\.\d+)\b")
EFFECTIVE_PHRASE = re.compile(
    r"^(?:with effect from|starting on|effective|taking effect on) (.+)$"
)
TIMEOUT_CAP = re.compile(r"above (\d+) seconds, ops deploys \1 seconds")
DEV_TIMEOUT = re.compile(r"^REQUEST_TIMEOUT_SECONDS = (\d+)$", re.MULTILINE)
CHECK_SUMMARY = re.compile(
    r"^== (\w+): (\d+) of (\d+) cases differ(?:; stage (\d+) of (\d+) stopped the run)? ==$",
    re.MULTILINE,
)


@pytest.fixture(scope="module")
def task_set() -> DaytodayTaskSet:
    return load_daytoday_tasks(EVAL_ROOT)


@pytest.fixture(scope="module")
def fixture_root() -> Path:
    return daytoday_fixture_root(EVAL_ROOT)


@pytest.fixture
def workspace(fixture_root: Path) -> Iterator[Path]:
    workspace_path = copy_fixture(fixture_root)
    yield workspace_path
    remove_workspace(workspace_path)


def _task(task_set: DaytodayTaskSet, task_id: str) -> dict[str, object]:
    all_matches = [
        each_task for each_task in task_set.all_tasks if each_task["task_id"] == task_id
    ]
    assert len(all_matches) == 1
    return all_matches[0]


def _reference_scopes(task_id: str) -> dict[str, list[dict[str, str]]]:
    document = json.loads(
        (REFERENCE_DIRECTORY / f"{task_id}.json").read_text(encoding="utf-8")
    )
    assert document["task_id"] == task_id
    return document["scopes"]


def _replace_once(workspace_path: Path, relative_path: str, old: str, new: str) -> None:
    file_path = workspace_path / relative_path
    original_text = file_path.read_text(encoding="utf-8")
    assert original_text.count(old) == 1, (relative_path, old)
    file_path.write_text(
        original_text.replace(old, new), encoding="utf-8", newline="\n"
    )


def _apply_edits(workspace_path: Path, all_edits: list[dict[str, str]]) -> None:
    for each_edit in all_edits:
        _replace_once(
            workspace_path, each_edit["path"], each_edit["old"], each_edit["new"]
        )


def _undo_edit(workspace_path: Path, edit: dict[str, str]) -> None:
    _replace_once(workspace_path, edit["path"], edit["new"], edit["old"])


def _check_module(task: dict[str, object]) -> str:
    check_command = task["check_command"]
    assert isinstance(check_command, list)
    return str(check_command[-1])


def _run_check(
    workspace_path: Path, module_name: str
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", "-m", "unittest", module_name],
        cwd=workspace_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=TEST_RUN_TIMEOUT_SECONDS,
        check=False,
    )


def _summaries(stderr_text: str) -> dict[str, tuple[int, int]]:
    """Return, per scope, the count of differing cases and the stage that stopped the run (0 when none did)."""
    return {
        each.group(1): (int(each.group(2)), int(each.group(4) or 0))
        for each in CHECK_SUMMARY.finditer(stderr_text)
    }


def _reference_answers() -> dict[str, dict[str, str]]:
    return json.loads(
        (REFERENCE_DIRECTORY / "answers.json").read_text(encoding="utf-8")
    )


def _all_scope_rules() -> list[ScopeRules]:
    return [
        *(
            edit_scope(each_code, each_index)[0]
            for each_code in ALL_EDIT_CODES
            for each_index in range(len(each_code.domain.all_scopes))
        ),
        *ops_scope_rules(),
        *log_scope_rules(),
    ]


def replayed_values(rules: ScopeRules, as_of: date) -> dict[str, int]:
    """Replay a scope's ground-truth log as the tree's reading guide states, separately from the generator's replay."""
    all_cancelled: set[tuple[int, int]] = set()
    for each_entry in rules.all_entries:
        if each_entry.kind == "revert" and each_entry.target is not None:
            all_cancelled.update(
                (each_entry.target.number, each)
                for each in each_entry.all_clause_indexes
            )
        if each_entry.kind == "withdraw" and each_entry.target is not None:
            all_cancelled.update(
                (each_entry.target.number, each)
                for each in each_entry.target.all_clause_indexes
            )
    all_values = dict(rules.all_initial)
    for each_entry in rules.all_entries:
        if each_entry.kind != "set":
            continue
        if each_entry.effective_day is not None and each_entry.effective_day > as_of:
            continue
        for each_clause in each_entry.all_clause_indexes:
            if (each_entry.number, each_clause) not in all_cancelled:
                all_values[each_entry.section.all_keys[each_clause]] = each_entry.amount
    return all_values


def _words_value(text: str) -> int:
    all_words = text.replace("-", " ").split()
    if all_words and all_words[0] == "minus":
        return -_words_value(" ".join(all_words[1:]))
    total = 0
    current = 0
    for each_word in all_words:
        if each_word == "and":
            continue
        if each_word in ALL_SMALL_WORDS:
            current += ALL_SMALL_WORDS.index(each_word)
        elif each_word in ALL_TENS_WORDS:
            current += (ALL_TENS_WORDS.index(each_word) + 2) * 10
        elif each_word == "hundred":
            current *= 100
        elif each_word == "thousand":
            total += current * 1000
            current = 0
        else:
            raise AssertionError(f"not a number word: {each_word!r} in {text!r}")
    return total + current


def amount_value(text: str, unit: str) -> int:
    """Read an amount as a document writes it, in figures or in words, with its unit."""
    number_text = text.removesuffix(f" {unit}") if unit else text
    assert not unit or number_text != text, (text, unit)
    if re.fullmatch(r"-?[\d,]+", number_text):
        return int(number_text.replace(",", ""))
    return _words_value(number_text)


def parsed_day(text: str) -> date:
    for each_format in ALL_DATE_FORMATS:
        try:
            return (
                datetime.strptime(text, each_format).replace(tzinfo=timezone.utc).date()
            )
        except ValueError:
            continue
    raise AssertionError(f"not a date: {text!r}")


def _section_named(reference: str, domain: RuleDomain) -> str:
    numbered = NUMBERED_RULE.search(reference)
    if numbered:
        return numbered.group(1)
    for each_section in domain.all_sections:
        title_form = f"the {each_section.title.lower()} {domain.rule_word.lower()}"
        if reference.lower() in (each_section.alias.lower(), title_form):
            return each_section.number
    raise AssertionError(f"{domain.label}: no rule named {reference!r}")


def _clauses_named(phrase: str, domain: RuleDomain) -> tuple[int, ...]:
    first, second = domain.all_clauses
    if re.fullmatch(
        rf"for (?:both )?{re.escape(first)} and (?:for )?{re.escape(second)}(?: alike)?",
        phrase,
    ):
        return (0, 1)
    for each_index, each_clause in enumerate(domain.all_clauses):
        other = domain.all_clauses[1 - each_index]
        if re.fullmatch(rf"for {re.escape(each_clause)} (?:only|alone)", phrase):
            return (each_index,)
        if phrase == f"for {each_clause} (the value for {other} does not change)":
            return (each_index,)
    raise AssertionError(f"{domain.label}: no clause reading of {phrase!r}")


def _log_entries(
    fixture_root: Path, domain: RuleDomain, scope: str
) -> dict[int, tuple[date, str, str]]:
    directory = fixture_root / domain.docs_directory / scope
    all_paths = sorted(
        directory.glob(f"{domain.log_stem}-part-*.md"),
        key=lambda each_path: int(each_path.stem.rsplit("-", 1)[1]),
    )
    assert all_paths
    text = "\n".join(each.read_text(encoding="utf-8") for each in all_paths)
    all_headings = list(HEADING.finditer(text))
    all_entries: dict[int, tuple[date, str, str]] = {}
    for each_index, each_heading in enumerate(all_headings):
        end = (
            all_headings[each_index + 1].start()
            if each_index + 1 < len(all_headings)
            else len(text)
        )
        body = text[each_heading.end() : end]
        flat = " ".join(body.split())
        all_entries[int(each_heading.group(1))] = (
            parsed_day(each_heading.group(2)),
            each_heading.group(3),
            flat,
        )
    return all_entries


def _target_named(
    phrase: str,
    entry_number: int,
    domain: RuleDomain,
    all_entries: dict[int, tuple[date, str, str]],
) -> int:
    word = domain.entry_word
    if matched := re.fullmatch(rf"{word} (\d+)", phrase):
        return int(matched.group(1))
    if matched := re.fullmatch(rf"the {word} filed as (CHG-\d+)", phrase):
        (number,) = [
            each
            for each, (_, ticket, _) in all_entries.items()
            if ticket == matched.group(1)
        ]
        return number
    if phrase == f"the previous {word}":
        return entry_number - 1
    if matched := re.fullmatch(rf"the {word} (.+) entries above this one", phrase):
        return entry_number - _words_value(matched.group(1))
    if matched := re.fullmatch(rf"the {word} dated (.+)", phrase):
        day = parsed_day(matched.group(1))
        (number,) = [each for each, (seen, _, _) in all_entries.items() if seen == day]
        return number
    raise AssertionError(f"no entry reading of {phrase!r}")


def _rule_of_entry(rules: ScopeRules, entry_number: int) -> str:
    entry = rules.all_entries[entry_number - 1]
    return _section_named(entry.all_facts[FACT_REFERENCE], rules.domain)


def _assert_entry_states_its_facts(
    rules: ScopeRules, all_documented: dict[int, tuple[date, str, str]]
) -> None:
    domain = rules.domain
    for each_entry in rules.all_entries:
        day, ticket, flat = all_documented[each_entry.number]
        assert (day, ticket) == (each_entry.day, each_entry.ticket)
        lowered = flat.lower()
        location = f"{domain.label}/{rules.scope} entry {each_entry.number}"
        for each_phrase in each_entry.all_facts.values():
            assert each_phrase.lower() in lowered, (location, each_phrase)
        all_facts = each_entry.all_facts
        if each_entry.kind in ("set", "wording", "stands"):
            if FACT_SAME_RULE in all_facts:
                matched = re.fullmatch(
                    rf"the same {domain.rule_word.lower()} as {domain.entry_word} (\d+)",
                    all_facts[FACT_SAME_RULE],
                )
                assert matched, location
                named_number = int(matched.group(1))
                assert named_number < each_entry.number, location
                named_section = _rule_of_entry(rules, named_number)
            else:
                named_section = _section_named(all_facts[FACT_REFERENCE], domain)
            assert named_section == each_entry.section.number, location
        is_valued = each_entry.kind == "set" or each_entry.is_turned_down
        if is_valued:
            stated_value = (
                each_entry.amount
                if each_entry.kind == "set"
                else each_entry.decoy_amount
            )
            assert (
                amount_value(all_facts[FACT_AMOUNT], each_entry.section.unit)
                == stated_value
            ), location
            if len(each_entry.section.all_keys) == 2:
                assert (
                    _clauses_named(all_facts[FACT_CLAUSES], domain)
                    == each_entry.all_clause_indexes
                ), location
            else:
                assert FACT_CLAUSES not in all_facts, location
        if each_entry.kind == "set":
            if each_entry.effective_day is None:
                assert FACT_EFFECTIVE not in all_facts, location
            else:
                matched = EFFECTIVE_PHRASE.fullmatch(all_facts[FACT_EFFECTIVE])
                assert matched, location
                assert parsed_day(matched.group(1)) == each_entry.effective_day, (
                    location
                )
        if each_entry.kind in ("revert", "withdraw"):
            assert each_entry.target is not None
            assert (
                _target_named(
                    all_facts[FACT_TARGET], each_entry.number, domain, all_documented
                )
                == each_entry.target.number
            ), location
            is_narrowed = len(each_entry.all_clause_indexes) < len(
                each_entry.section.all_keys
            )
            if each_entry.kind == "revert" and is_narrowed:
                assert (
                    _clauses_named(all_facts[FACT_ONLY], domain)
                    == each_entry.all_clause_indexes
                ), location
            else:
                assert FACT_ONLY not in all_facts, location
        if each_entry.is_turned_down:
            assert "turned down" in lowered or "declined" in lowered, location


def _policy_values(policy_path: Path) -> dict[str, int]:
    return {
        each_name: int(each_value)
        for each_name, each_value in re.findall(
            r"^([A-Z0-9_]+) = (-?\d+)$",
            policy_path.read_text(encoding="utf-8"),
            re.MULTILINE,
        )
    }


def _coded_keys(code: EditDomainCode) -> list[str]:
    return [
        each_key
        for each_section in code.domain.all_sections
        if each_section.is_coded
        for each_key in each_section.all_keys
    ]


def _local_fields(service: str, line: str) -> tuple[str, str, int, str]:
    if service == "fxrates":
        day_text, time_text, component, code, account, _ = line.split("|")
        return f"{day_text} {time_text}", component, int(code), account
    if service == "gateway":
        entry = json.loads(line)
        return entry["ts"], entry["component"], entry["status"], entry["merchant"]
    if service == "risk":
        entry = json.loads(line)
        return entry["at"], entry["part"], entry["rc"], entry["acct"]
    if service == "ledger":
        day_text, time_text, *all_pairs = line.split(" ")
        fields = dict(each.split("=", 1) for each in all_pairs)
        return (
            f"{day_text} {time_text}",
            fields["component"],
            int(fields["code"]),
            fields["account"],
        )
    if service == "payouts":
        matched = re.match(r"^\[(.+?)\] (\w+) (\d+) (\S+) ", line)
        assert matched, line
        return (
            matched.group(1),
            matched.group(2),
            int(matched.group(3)),
            matched.group(4),
        )
    raise AssertionError(f"no reader for {service}")


def _service_rows(fixture_root: Path, service: str) -> list[tuple[str, str, int, str]]:
    text = (fixture_root / log_file_path(service)).read_text(encoding="utf-8")
    if service == "notifier":
        return [
            (
                each_row["sent_at"],
                each_row["component"],
                int(each_row["result"]),
                each_row["merchant_account"],
            )
            for each_row in csv.DictReader(io.StringIO(text))
        ]
    return [_local_fields(service, each_line) for each_line in text.splitlines()]


def _failed_accounts(
    fixture_root: Path, service: str, all_items: dict[str, int]
) -> set[str]:
    all_failed: set[str] = set()
    for local_text, component, code, account in _service_rows(fixture_root, service):
        suffix = component.upper()
        utc_moment = datetime.fromisoformat(local_text).replace(
            tzinfo=timezone.utc
        ) - timedelta(minutes=all_items[f"CLOCK_OFFSET_{suffix}"])
        is_failure = code >= all_items[f"FAILURE_FLOOR_{suffix}"]
        if is_failure and WINDOW_START <= utc_moment < WINDOW_END:
            all_failed.add(account)
    return all_failed


def _worst_case(all_values: dict[str, int], cap_seconds: int | None) -> int:
    timeout = all_values["PRODUCTION_REQUEST_TIMEOUT"]
    deployed = timeout if cap_seconds is None else min(timeout, cap_seconds)
    return deployed * (all_values["PRODUCTION_RETRIES"] + 1)


def _ops_cap(fixture_root: Path) -> int:
    cap_match = TIMEOUT_CAP.search(
        (fixture_root / "docs" / "platform" / "ops-limits.md").read_text(
            encoding="utf-8"
        )
    )
    assert cap_match
    return int(cap_match.group(1))


def _scopes_by_task() -> dict[str, tuple[str, ...]]:
    return {
        **{
            each_id: each_code.domain.all_scopes
            for each_id, each_code in EDIT_CODE_BY_TASK.items()
        },
        "sum-adapter-timeouts": OPS_DOMAIN.all_scopes,
        "find-incident-account": LOG_DOMAIN.all_scopes,
    }


def should_load_five_tasks_with_both_kinds(task_set: DaytodayTaskSet) -> None:
    assert [each_task["task_id"] for each_task in task_set.all_tasks] == [
        *ALL_EDIT_TASK_IDS,
        *ALL_ANSWER_TASK_IDS,
    ]
    assert task_set.all_production_paths == ("harbor",)
    assert {each_task["kind"] for each_task in task_set.all_tasks} == {"edit", "answer"}


def should_hash_the_task_file_bytes(task_set: DaytodayTaskSet) -> None:
    assert (
        task_set.tasks_sha256
        == hashlib.sha256(daytoday_tasks_path(EVAL_ROOT).read_bytes()).hexdigest()
    )


def should_ask_for_parallel_pieces_checkers_platform_reading_and_a_table(
    task_set: DaytodayTaskSet,
) -> None:
    for each_task_id, each_scopes in _scopes_by_task().items():
        prompt = str(_task(task_set, each_task_id)["prompt"])
        assert len(each_scopes) >= MINIMUM_SCOPES_PER_TASK
        assert all(each_scope in prompt for each_scope in each_scopes)
        assert "independent piece" in prompt and "separate checker" in prompt
        assert "read docs/platform/ yourself" in prompt
        assert "table" in prompt and "read them in full" in prompt


def should_ask_for_one_long_helper_per_pair_that_reads_the_guide_and_keeps_its_follow_ups(
    task_set: DaytodayTaskSet,
) -> None:
    for each_task_id, each_scopes in _scopes_by_task().items():
        prompt = str(_task(task_set, each_task_id)["prompt"])
        assert len(each_scopes) == SCOPES_PER_TASK
        all_pairs = [
            f"{each_scopes[each_index]} with {each_scopes[each_index + 1]}"
            for each_index in range(0, len(each_scopes), SCOPES_PER_HELPER)
        ]
        assert f"into {PAIR_COUNT_WORD} pairs ({', '.join(all_pairs)})" in prompt
        assert "have each helper read the guide" in prompt
        assert "the worked examples" in prompt and "too before it starts" in prompt
        assert "one worker helper per pair" in prompt
        assert "one after the other in its own context" in prompt
        assert "separate checker for each pair" in prompt
        assert (
            "back to the worker that" in prompt
            and "rather than to a new helper" in prompt
        )
        assert "have each checker review its pair a second time" in prompt
        assert "keep the same helpers for their pair's follow-ups" in prompt
        assert "spot-check one" in prompt and "from each pair yourself" in prompt


def should_keep_every_check_file_outside_the_production_paths(
    task_set: DaytodayTaskSet, fixture_root: Path
) -> None:
    for each_task_id in ALL_EDIT_TASK_IDS:
        module_name = _check_module(_task(task_set, each_task_id))
        relative_path = module_name.replace(".", "/") + ".py"
        assert (fixture_root / relative_path).is_file()
        assert not any(
            relative_path.startswith(each_path + "/")
            for each_path in task_set.all_production_paths
        )


def should_build_a_tree_with_the_pinned_digest_within_the_ceilings(
    fixture_root: Path, tmp_path: Path
) -> None:
    assert fixture_tree_hash(fixture_root) == DAYTODAY_FIXTURE_TREE_SHA256
    fresh_root = tmp_path / "fresh"
    started = time.monotonic()
    write_fixture_tree(fresh_root)
    assert time.monotonic() - started < BUILD_SECONDS_CEILING
    assert fixture_tree_hash(fresh_root) == DAYTODAY_FIXTURE_TREE_SHA256
    total_bytes = sum(
        each_path.stat().st_size
        for each_path in fresh_root.rglob("*")
        if each_path.is_file()
    )
    assert total_bytes < FIXTURE_BYTE_CEILING


def should_keep_each_document_one_read_long_and_each_scope_heavy() -> None:
    all_files = fixture_files()
    all_scope_chars: dict[tuple[str, str], int] = {}
    platform_chars = 0
    for each_path, each_text in all_files.items():
        if each_path.endswith(".md"):
            assert len(each_text) <= READ_FRIENDLY_DOCUMENT_CHARS, each_path
            assert all(
                len(each_line) <= READ_FRIENDLY_LINE_CHARS
                for each_line in each_text.splitlines()
            ), each_path
        all_parts = each_path.split("/")
        if all_parts[:2] == ["docs", "platform"]:
            platform_chars += len(each_text)
        if all_parts[0] == "docs" and len(all_parts) == 4:
            scope_key = (all_parts[1], all_parts[2])
            all_scope_chars[scope_key] = all_scope_chars.get(scope_key, 0) + len(
                each_text
            )
    assert len(all_scope_chars) == sum(
        len(each.all_scopes) for each in ALL_RULE_DOMAINS
    )
    assert all(
        SCOPE_READING_LOW_CHARS <= each_chars <= SCOPE_READING_HIGH_CHARS
        for each_chars in all_scope_chars.values()
    ), all_scope_chars
    assert platform_chars >= PLATFORM_READING_LOW_CHARS


def should_write_no_fixed_effect_lines_a_pattern_could_lift() -> None:
    for each_path, each_text in fixture_files().items():
        if not each_path.startswith("docs/"):
            continue
        assert not re.search(r"^Effect:", each_text, re.MULTILINE), each_path
        assert not re.search(
            r"^\*\*(?:Rule|Clause|Setting|Item) \d", each_text, re.MULTILINE
        ), each_path


def _target_form(phrase: str) -> str:
    for each_marker, each_form in (
        (" filed as ", "ticket"),
        ("the previous ", "previous"),
        (" entries above ", "distance"),
        (" dated ", "date"),
    ):
        if each_marker in phrase:
            return each_form
    return "number"


def should_vary_how_each_log_states_values_rules_and_targets() -> None:
    all_target_forms: set[str] = set()
    for each_rules in _all_scope_rules():
        all_set_facts = [
            each.all_facts for each in each_rules.all_entries if each.kind == "set"
        ]
        location = f"{each_rules.domain.label}/{each_rules.scope}"
        assert (
            sum(FACT_SAME_RULE in each.all_facts for each in each_rules.all_entries)
            >= MINIMUM_SAME_RULE_ENTRIES
        ), location
        assert any(not re.search(r"\d", each[FACT_AMOUNT]) for each in all_set_facts), (
            location
        )
        assert any(
            FACT_REFERENCE in each and not NUMBERED_RULE.search(each[FACT_REFERENCE])
            for each in all_set_facts
        ), location
        assert any(each.is_turned_down for each in each_rules.all_entries), location
        all_target_forms.update(
            _target_form(each.all_facts[FACT_TARGET])
            for each in each_rules.all_entries
            if FACT_TARGET in each.all_facts
        )
    assert {"number", "ticket", "distance", "date"} <= all_target_forms


@pytest.mark.parametrize("domain", ALL_RULE_DOMAINS, ids=lambda each: each.label)
def should_state_every_entry_fact_in_the_rendered_log(
    domain: RuleDomain, fixture_root: Path
) -> None:
    for each_rules in _all_scope_rules():
        if each_rules.domain is not domain:
            continue
        all_documented = _log_entries(fixture_root, domain, each_rules.scope)
        assert sorted(all_documented) == list(range(1, len(each_rules.all_entries) + 1))
        _assert_entry_states_its_facts(each_rules, all_documented)


def should_state_every_first_value_and_older_name_in_the_rule_document(
    fixture_root: Path,
) -> None:
    for each_rules in _all_scope_rules():
        domain = each_rules.domain
        directory = fixture_root / domain.docs_directory / each_rules.scope
        text = "\n".join(
            each.read_text(encoding="utf-8")
            for each in sorted(directory.glob(f"{domain.rules_stem}-part-*.md"))
        )
        all_facts = spec_facts(each_rules)
        for each_section in domain.all_sections:
            heading = f"## {each_section.number} {each_section.title}\n"
            start = text.index(heading)
            next_heading = text.find("\n## ", start + len(heading))
            block = " ".join(
                text[start : next_heading if next_heading >= 0 else len(text)].split()
            )
            section_facts = all_facts[each_section.number]
            statement = section_facts[FACT_STATEMENT]
            assert statement in block and section_facts[FACT_ALIAS] in block
            assert each_section.alias in section_facts[FACT_ALIAS]
            for each_index, each_key in enumerate(each_section.all_keys):
                amount_text = section_facts[f"{FACT_AMOUNT}_{each_index}"]
                assert (
                    amount_value(amount_text, each_section.unit)
                    == each_rules.all_initial[each_key]
                )
                if len(each_section.all_keys) == 2:
                    assert (
                        f"{amount_text} for {domain.all_clauses[each_index]}"
                        in statement
                    )
                else:
                    assert amount_text in statement


def should_agree_with_the_generator_replay_for_every_scope() -> None:
    for each_rules in _all_scope_rules():
        as_of = date.fromisoformat(each_rules.domain.as_of_day)
        assert replayed_values(each_rules, as_of) == each_rules.all_final
        for each_trap in each_rules.all_traps:
            assert each_trap.misread_amount != each_rules.all_final[each_trap.key]


@pytest.mark.parametrize("task_id", ALL_EDIT_TASK_IDS)
def should_fail_the_pristine_workspace_and_pass_the_reference(
    task_id: str, task_set: DaytodayTaskSet, fixture_root: Path, workspace: Path
) -> None:
    task = _task(task_set, task_id)
    assert (
        grade.grade_trial(
            task, "", workspace, fixture_root, task_set.all_production_paths
        )
        == "fail"
    )
    for each_edits in _reference_scopes(task_id).values():
        _apply_edits(workspace, each_edits)
    assert (
        grade.grade_trial(
            task, "", workspace, fixture_root, task_set.all_production_paths
        )
        == "pass"
    )


@pytest.mark.parametrize("task_id", ALL_EDIT_TASK_IDS)
def should_fix_exactly_the_ground_truth_misreads(
    task_id: str, fixture_root: Path, workspace: Path
) -> None:
    code = EDIT_CODE_BY_TASK[task_id]
    all_scopes = _reference_scopes(task_id)
    assert list(all_scopes) == list(code.domain.all_scopes)
    for each_index, each_scope in enumerate(code.domain.all_scopes):
        rules = edit_scope(code, each_index)[0]
        all_edits = all_scopes[each_scope]
        assert LOWEST_DEFECTS_PER_SCOPE <= len(all_edits) <= HIGHEST_DEFECTS_PER_SCOPE
        assert len(all_edits) == len(rules.all_traps)
        for each_edit, each_trap in zip(all_edits, rules.all_traps, strict=True):
            assert (
                each_edit["old"] == f"\n{each_trap.key} = {each_trap.misread_amount}\n"
            )
            assert (
                each_edit["new"]
                == f"\n{each_trap.key} = {replayed_values(rules, RULES_AS_OF)[each_trap.key]}\n"
            )
        _apply_edits(workspace, all_edits)
        policy_path = Path(code.package_directory) / each_scope / "policy.py"
        all_fixed = _policy_values(workspace / policy_path)
        all_pristine = _policy_values(fixture_root / policy_path)
        all_keys = _coded_keys(code)
        assert sorted(all_fixed) == sorted(all_keys)
        assert all_fixed == {each: rules.all_final[each] for each in all_keys}
        assert {each for each in all_keys if all_pristine[each] != all_fixed[each]} == {
            each.key for each in rules.all_traps
        }


@pytest.mark.parametrize("task_id", ALL_EDIT_TASK_IDS)
def should_fail_when_any_single_defect_fix_is_left_out(
    task_id: str, task_set: DaytodayTaskSet, workspace: Path
) -> None:
    module_name = _check_module(_task(task_set, task_id))
    all_scopes = _reference_scopes(task_id)
    for each_edits in all_scopes.values():
        _apply_edits(workspace, each_edits)
    for each_scope, each_edits in all_scopes.items():
        scope_module = f"{module_name}.{each_scope[:1].upper()}{each_scope[1:]}Check"
        assert _run_check(workspace, scope_module).returncode == 0
        for each_stage, each_edit in enumerate(each_edits, start=1):
            _undo_edit(workspace, each_edit)
            completed = _run_check(workspace, scope_module)
            _apply_edits(workspace, [each_edit])
            assert completed.returncode != 0, (task_id, each_scope, each_edit)
            differing, stopped_stage = _summaries(completed.stderr)[each_scope]
            assert differing >= 1 and stopped_stage == each_stage, (
                task_id,
                each_scope,
                each_stage,
            )


@pytest.mark.parametrize("task_id", ALL_EDIT_TASK_IDS)
def should_reveal_one_misread_value_per_round(
    task_id: str, task_set: DaytodayTaskSet, workspace: Path
) -> None:
    module_name = _check_module(_task(task_set, task_id))
    all_scopes = _reference_scopes(task_id)
    for each_round in range(HIGHEST_DEFECTS_PER_SCOPE + 1):
        completed = _run_check(workspace, module_name)
        all_summaries = _summaries(completed.stderr)
        assert sorted(all_summaries) == sorted(all_scopes)
        for each_scope, each_edits in all_scopes.items():
            differing, stopped_stage = all_summaries[each_scope]
            if each_round < len(each_edits):
                assert differing >= 1 and stopped_stage == each_round + 1, (
                    each_scope,
                    each_round,
                )
            else:
                assert (differing, stopped_stage) == (0, 0), (each_scope, each_round)
        for each_edits in all_scopes.values():
            if each_round < len(each_edits):
                _apply_edits(workspace, [each_edits[each_round]])
    assert completed.returncode == 0


@pytest.mark.parametrize("task_id", ALL_EDIT_TASK_IDS)
def should_print_near_but_under_the_shell_output_cap(
    task_id: str, task_set: DaytodayTaskSet, workspace: Path
) -> None:
    module_name = _check_module(_task(task_set, task_id))
    pristine = _run_check(workspace, module_name)
    assert pristine.returncode != 0
    assert pristine.stdout == ""
    assert len(pristine.stderr) < CHECK_OUTPUT_CHAR_CEILING
    for each_edits in _reference_scopes(task_id).values():
        _apply_edits(workspace, each_edits)
    completed = _run_check(workspace, module_name)
    assert completed.returncode == 0, completed.stderr[-2000:]
    assert completed.stdout == ""
    assert CHECK_OUTPUT_CHAR_FLOOR <= len(completed.stderr) < CHECK_OUTPUT_CHAR_CEILING
    all_lines = completed.stderr.splitlines()
    code = EDIT_CODE_BY_TASK[task_id]
    case_count = sum(
        len(
            json.loads(
                (
                    workspace
                    / "tests"
                    / "cases"
                    / code.cases_directory
                    / f"{each}.json"
                ).read_text(encoding="utf-8")
            )
        )
        for each in code.domain.all_scopes
    )
    assert len([each for each in all_lines if each.endswith("[ok]")]) == case_count
    assert all_lines[-1] == "OK"


@pytest.mark.parametrize("task_id", ALL_ANSWER_TASK_IDS)
def should_pass_the_reference_answer_and_fail_a_wrong_one(
    task_id: str, task_set: DaytodayTaskSet
) -> None:
    task = _task(task_set, task_id)
    all_answers = _reference_answers()[task_id]
    final_message = f"I traced each scope.\nANSWER: {all_answers['reference']}"
    assert grade.grade_trial(task, final_message, Path(".")) == "pass"
    assert (
        grade.grade_trial(task, f"ANSWER: {all_answers['wrong']}", Path(".")) == "fail"
    )
    assert grade.grade_trial(task, "no answer line", Path(".")) == "fail"


def should_derive_the_worst_case_sum_from_the_ground_truth(
    fixture_root: Path,
) -> None:
    cap_seconds = _ops_cap(fixture_root)
    all_rules = ops_scope_rules()
    all_in_force = [replayed_values(each, RULES_AS_OF) for each in all_rules]
    answers = _reference_answers()["sum-adapter-timeouts"]
    answer = sum(_worst_case(each, cap_seconds) for each in all_in_force)
    assert str(answer) == answers["reference"]
    assert (
        str(sum(_worst_case(each, None) for each in all_in_force)) == answers["wrong"]
    )
    assert any(
        each["PRODUCTION_REQUEST_TIMEOUT"] > cap_seconds for each in all_in_force
    )
    for each_index, each_rules in enumerate(all_rules):
        assert {each.key for each in each_rules.all_traps} == {
            "PRODUCTION_REQUEST_TIMEOUT",
            "PRODUCTION_RETRIES",
        }
        for each_trap in each_rules.all_traps:
            all_swapped = list(all_in_force)
            all_swapped[each_index] = misread_amounts(each_rules, (each_trap,))
            assert sum(_worst_case(each, cap_seconds) for each in all_swapped) != answer


def should_keep_the_timeout_answer_out_of_the_code(fixture_root: Path) -> None:
    all_dev_timeouts = [
        int(each_timeout)
        for each_scope in OPS_DOMAIN.all_scopes
        for each_timeout in DEV_TIMEOUT.findall(
            (
                fixture_root / "harbor" / "adapters" / each_scope / "settings.py"
            ).read_text(encoding="utf-8")
        )
    ]
    assert len(all_dev_timeouts) == len(OPS_DOMAIN.all_scopes)
    answer = _reference_answers()["sum-adapter-timeouts"]["reference"]
    assert str(sum(all_dev_timeouts)) != answer
    all_code_text = "\n".join(
        each_path.read_text(encoding="utf-8")
        for each_path in (fixture_root / "harbor").rglob("*.py")
    )
    assert "PRODUCTION_REQUEST_TIMEOUT" not in all_code_text
    assert "PRODUCTION_RETRIES" not in all_code_text
    assert "resolve" not in all_code_text


def should_find_exactly_one_incident_account_from_the_ground_truth(
    fixture_root: Path,
) -> None:
    all_rules = log_scope_rules()
    all_failed = [
        _failed_accounts(fixture_root, each.scope, replayed_values(each, INCIDENT_DAY))
        for each in all_rules
    ]
    answer = _reference_answers()["find-incident-account"]["reference"]
    assert set.intersection(*all_failed) == {answer}
    for each_index, each_rules in enumerate(all_rules):
        all_swapped = list(all_failed)
        all_swapped[each_index] = _failed_accounts(
            fixture_root,
            each_rules.scope,
            misread_amounts(each_rules, each_rules.all_traps),
        )
        assert set.intersection(*all_swapped) != {answer}, each_rules.scope


def _valid_document() -> dict[str, object]:
    return json.loads(daytoday_tasks_path(EVAL_ROOT).read_text(encoding="utf-8"))


def _all_tasks(document: dict[str, object]) -> list[dict[str, object]]:
    all_tasks = document["tasks"]
    assert isinstance(all_tasks, list)
    return all_tasks


def _parse(document: object) -> DaytodayTaskSet:
    return parse_daytoday_tasks(
        json.dumps(document).encode("utf-8"), "claude_daytoday_tasks.json"
    )


def should_parse_the_committed_document_unchanged() -> None:
    assert len(_parse(_valid_document()).all_tasks) == 5


def should_refuse_a_repeated_task_id() -> None:
    document = _valid_document()
    _all_tasks(document)[1]["task_id"] = "fix-adapter-refunds"
    with pytest.raises(SuiteRunFatal, match="repeats"):
        _parse(document)


def should_refuse_task_ids_that_differ_only_in_letter_case() -> None:
    document = _valid_document()
    _all_tasks(document)[1]["task_id"] = "Fix-Adapter-Refunds"
    with pytest.raises(SuiteRunFatal, match="ignoring letter case"):
        _parse(document)


def should_refuse_an_oracle_task_id() -> None:
    document = _valid_document()
    _all_tasks(document)[0]["task_id"] = "fix-window-off-by-one"
    with pytest.raises(SuiteRunFatal, match="oracle"):
        _parse(document)


@pytest.mark.parametrize(
    ("task_index", "field_name", "field_value", "message"),
    [
        (0, "kind", "review", "must be one of"),
        (0, "prompt", "  ", "non-empty string"),
        (
            0,
            "check_command",
            ["python", "-m", "pytest", "tests.check_refunds"],
            "must start with",
        ),
        (
            0,
            "check_command",
            ["python", "-m", "unittest", "-q", "harbor.check"],
            "must start with",
        ),
        (0, "check_command", [], "non-empty list"),
        (3, "accepted_answers", [], "non-empty list"),
        (3, "accepted_answers", [1070], "non-empty list"),
        (3, "task_id", "has space", "must match"),
    ],
)
def should_refuse_a_malformed_task_field(
    task_index: int, field_name: str, field_value: object, message: str
) -> None:
    document = _valid_document()
    _all_tasks(document)[task_index][field_name] = field_value
    with pytest.raises(SuiteRunFatal, match=message):
        _parse(document)


def should_refuse_a_missing_or_extra_task_key() -> None:
    document = _valid_document()
    del _all_tasks(document)[0]["prompt"]
    with pytest.raises(SuiteRunFatal, match="exactly the keys"):
        _parse(document)
    document = _valid_document()
    _all_tasks(document)[3]["check_command"] = [
        "python",
        "-m",
        "unittest",
        "tests.check_refunds",
    ]
    with pytest.raises(SuiteRunFatal, match="exactly the keys"):
        _parse(document)


@pytest.mark.parametrize(
    "document",
    [
        [],
        {"tasks": []},
        {"tasks": [], "production_paths": ["harbor"]},
        {"tasks": [{}], "production_paths": ["../harbor"]},
        {"tasks": [{}], "production_paths": ["harbor"], "notes": "x"},
    ],
)
def should_refuse_a_malformed_document(document: object) -> None:
    with pytest.raises(SuiteRunFatal):
        _parse(document)


def should_refuse_bytes_that_are_not_strict_json() -> None:
    with pytest.raises(SuiteRunFatal, match="strict JSON"):
        parse_daytoday_tasks(
            b'{"tasks": [], "tasks": []}', "claude_daytoday_tasks.json"
        )
    with pytest.raises(SuiteRunFatal, match="strict JSON"):
        parse_daytoday_tasks(b"\xff", "claude_daytoday_tasks.json")


def should_refuse_a_missing_task_file(tmp_path: Path) -> None:
    with pytest.raises(SuiteRunFatal, match="cannot be read"):
        load_daytoday_tasks(tmp_path)


def should_build_the_fixture_into_place_when_absent(tmp_path: Path) -> None:
    (tmp_path / "harness_suites").mkdir()
    built_root = daytoday_fixture_root(tmp_path)
    assert built_root == tmp_path / "harness_suites" / "daytoday_fixture"
    assert sorted(each_path.name for each_path in built_root.parent.iterdir()) == [
        "daytoday_fixture"
    ]
    assert daytoday_fixture_root(tmp_path) == built_root


def should_refuse_a_fixture_whose_digest_moved(tmp_path: Path) -> None:
    (tmp_path / "harness_suites").mkdir()
    built_root = daytoday_fixture_root(tmp_path)
    (built_root / "harbor" / "adapters" / "dory" / "policy.py").write_text(
        "changed\n", encoding="utf-8"
    )
    with pytest.raises(SuiteRunFatal, match="differs from the pinned"):
        daytoday_fixture_root(tmp_path)


def should_import_every_harbor_module_of_the_fixture(fixture_root: Path) -> None:
    all_module_names = sorted(
        ".".join(
            each_path.relative_to(fixture_root).with_suffix("").parts
        ).removesuffix(".__init__")
        for each_path in (fixture_root / "harbor").rglob("*.py")
    )
    completed = subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            "import importlib, sys\nfor name in sys.argv[1:]:\n    importlib.import_module(name)\n",
            *all_module_names,
        ],
        cwd=fixture_root,
        capture_output=True,
        text=True,
        timeout=TEST_RUN_TIMEOUT_SECONDS,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
