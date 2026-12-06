"""Read and validate one harness suite: the pre-registered eval set of a harness other than Claude Code.

A suite fixes the model and the reasoning effort once for every arm of its
harness, names the ledgerflow tasks it runs, and lists a baseline arm and its
treatment arms::

    {"harness": "codex-cli", "model": "gpt-6.2-sol", "reasoning_effort": "high",
     "account_route": "broker", "max_turns": 60, "timeout_seconds": 1800,
     "trials_per_task_per_arm": 5, "task_ids": ["count-limit-failures", ...],
     "parity_caveats": ["..."],
     "arms": [{"arm": "baseline", "hypothesis": "baseline",
               "extra_cli_arguments": [], "prompt_prefix": ""}, ...]}

The tasks, their ground truth and the grader stay the ones in ``tasks.json``
and ``grade.py``. So a pass means the same thing in every harness. The loader
refuses a suite that breaks any of these rules:

- It names at least 5 known tasks and at least 5 trials per task per arm.
- It has one ``baseline`` arm with no extra words and no prompt prefix.
- It has at least one treatment arm.
- Its reasoning effort is one the harness offers.
- An Antigravity model name ends with that effort, as ``claude-opus-5-5-high`` does.
- No extra word is a flag the launcher sets itself, in any spelling the
  harness parses: ``--flag=value``, a Codex short flag with its value
  attached (``-mgpt``), or an Antigravity flag with one dash (``-model``).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from comparison_support.config.constants import MINIMUM_TRIALS_PER_TASK_PER_ARM
from harness_extractors.config.constants import ANTIGRAVITY_HARNESS
from harness_suites.config.constants import (
    ALL_EFFORTS_BY_HARNESS,
    ALL_HYPOTHESES,
    ALL_RESERVED_FLAGS_BY_HARNESS,
    ALL_ROUTES_BY_HARNESS,
    ALL_SUITE_ARM_KEYS,
    ALL_SUITE_KEYS,
    BASELINE_ARM,
    BASELINE_HYPOTHESIS,
    FLAG_VALUE_SEPARATOR,
    LONG_FLAG_PREFIX,
    MINIMUM_SUITE_TASKS,
    MODEL_EFFORT_SEPARATOR,
    SHORT_FLAG_LENGTH,
    SHORT_FLAG_PREFIX,
    TASKS_PATH,
)
from token_table_support.config.constants import (
    IDENTIFIER_PATTERN,
    IDENTIFIER_RULE,
    TEXT_ENCODING,
)
from token_table_support.strict_json import decode_strict_json
from trial_support.definitions import TrialRunFatal, load_tasks


class SuiteRunFatal(ValueError):
    """Refuse the whole run when a suite file breaks its schema."""


@dataclass(frozen=True)
class SuiteArm:
    arm: str
    hypothesis: str
    extra_cli_arguments: tuple[str, ...]
    prompt_prefix: str


@dataclass(frozen=True)
class HarnessSuite:
    harness: str
    model: str
    reasoning_effort: str
    account_route: str
    max_turns: int
    timeout_seconds: int
    trials_per_task_per_arm: int
    task_ids: tuple[str, ...]
    parity_caveats: tuple[str, ...]
    arms: tuple[SuiteArm, ...]

    def arm_named(self, arm_name: str) -> SuiteArm:
        """Return the arm with this name.

        Args:
            arm_name: The arm's name.

        Returns:
            The arm.

        Raises:
            SuiteRunFatal: The suite has no arm with that name.
        """
        for each_arm in self.arms:
            if each_arm.arm == arm_name:
                return each_arm
        raise SuiteRunFatal(f"{self.harness}: no arm named {arm_name!r}")


def _identifier(candidate: object, location: str) -> str:
    if (
        not isinstance(candidate, str)
        or IDENTIFIER_PATTERN.fullmatch(candidate) is None
    ):
        raise SuiteRunFatal(
            f"{location}: must match {IDENTIFIER_RULE}, got {candidate!r}"
        )
    return candidate


def _positive_count(candidate: object, location: str, minimum: int) -> int:
    if (
        isinstance(candidate, bool)
        or not isinstance(candidate, int)
        or candidate < minimum
    ):
        raise SuiteRunFatal(
            f"{location}: must be an integer of at least {minimum}, got {candidate!r}"
        )
    return candidate


def _text_list(candidate: object, location: str) -> tuple[str, ...]:
    if not isinstance(candidate, list) or not all(
        isinstance(each_entry, str) for each_entry in candidate
    ):
        raise SuiteRunFatal(f"{location}: must be a list of strings")
    return tuple(candidate)


def _require_keys(
    all_fields: object, all_expected_keys: frozenset[str], location: str
) -> dict[str, object]:
    if not isinstance(all_fields, dict) or set(all_fields) != all_expected_keys:
        raise SuiteRunFatal(
            f"{location}: must be an object with exactly the keys {sorted(all_expected_keys)}"
        )
    return all_fields


def _flag_name(word: str, harness: str) -> str:
    flag_text = word.split(FLAG_VALUE_SEPARATOR, 1)[0]
    if not flag_text.startswith(SHORT_FLAG_PREFIX):
        return flag_text
    if harness == ANTIGRAVITY_HARNESS:
        return LONG_FLAG_PREFIX + flag_text.lstrip(SHORT_FLAG_PREFIX)
    is_attached_short_flag = not flag_text.startswith(LONG_FLAG_PREFIX) and flag_text.startswith(SHORT_FLAG_PREFIX)
    return flag_text[:SHORT_FLAG_LENGTH] if is_attached_short_flag else flag_text


def _is_reserved(word: str, harness: str) -> bool:
    if harness == ANTIGRAVITY_HARNESS:
        all_reserved_names = {
            LONG_FLAG_PREFIX + each_flag.lstrip(SHORT_FLAG_PREFIX) for each_flag in ALL_RESERVED_FLAGS_BY_HARNESS[harness]
        }
        return _flag_name(word, harness) in all_reserved_names
    return _flag_name(word, harness) in ALL_RESERVED_FLAGS_BY_HARNESS[harness]


def _parse_arm(all_fields: object, harness: str, location: str) -> SuiteArm:
    all_arm_fields = _require_keys(all_fields, ALL_SUITE_ARM_KEYS, location)
    arm_name = _identifier(all_arm_fields["arm"], f"{location}.arm")
    hypothesis = all_arm_fields["hypothesis"]
    if hypothesis not in ALL_HYPOTHESES:
        raise SuiteRunFatal(
            f"{location}.hypothesis: must be one of {sorted(ALL_HYPOTHESES)}, got {hypothesis!r}"
        )
    all_extra_words = _text_list(
        all_arm_fields["extra_cli_arguments"], f"{location}.extra_cli_arguments"
    )
    all_reserved = [
        each_word
        for each_word in all_extra_words
        if _is_reserved(each_word, harness)
    ]
    if all_reserved:
        raise SuiteRunFatal(
            f"{location}.extra_cli_arguments: the launcher sets {all_reserved} itself"
        )
    prompt_prefix = all_arm_fields["prompt_prefix"]
    if not isinstance(prompt_prefix, str):
        raise SuiteRunFatal(f"{location}.prompt_prefix: must be a string")
    return SuiteArm(arm_name, str(hypothesis), all_extra_words, prompt_prefix)


def _require_arm_set(all_arms: tuple[SuiteArm, ...], location: str) -> None:
    all_folded_names = [each_arm.arm.casefold() for each_arm in all_arms]
    if len(set(all_folded_names)) != len(all_folded_names):
        raise SuiteRunFatal(f"{location}: two arms share a name, ignoring letter case")
    all_baselines = [each_arm for each_arm in all_arms if each_arm.arm == BASELINE_ARM]
    if len(all_baselines) != 1:
        raise SuiteRunFatal(f"{location}: needs exactly one {BASELINE_ARM!r} arm")
    baseline = all_baselines[0]
    if (
        baseline.hypothesis != BASELINE_HYPOTHESIS
        or baseline.extra_cli_arguments
        or baseline.prompt_prefix
    ):
        raise SuiteRunFatal(
            f"{location}: the baseline arm runs the harness defaults, with no extra words or prefix"
        )
    all_treatments = [each_arm for each_arm in all_arms if each_arm is not baseline]
    if not all_treatments:
        raise SuiteRunFatal(f"{location}: needs at least one treatment arm")
    if any(each_arm.hypothesis == BASELINE_HYPOTHESIS for each_arm in all_treatments):
        raise SuiteRunFatal(
            f"{location}: a treatment arm must name the hypothesis it tests"
        )


def _require_model_and_effort(
    harness: str, model: str, reasoning_effort: str, location: str
) -> None:
    if reasoning_effort not in ALL_EFFORTS_BY_HARNESS[harness]:
        raise SuiteRunFatal(
            f"{location}.reasoning_effort: {harness} offers {sorted(ALL_EFFORTS_BY_HARNESS[harness])}, got {reasoning_effort!r}"
        )
    is_effort_suffixed = model.endswith(MODEL_EFFORT_SEPARATOR + reasoning_effort)
    if harness == ANTIGRAVITY_HARNESS and not is_effort_suffixed:
        raise SuiteRunFatal(
            f"{location}.model: an Antigravity model name carries its effort, so it must end with -{reasoning_effort}"
        )


def _require_tasks(
    all_task_ids: tuple[str, ...], tasks_path: Path, location: str
) -> None:
    if len(all_task_ids) < MINIMUM_SUITE_TASKS or len(set(all_task_ids)) != len(
        all_task_ids
    ):
        raise SuiteRunFatal(
            f"{location}.task_ids: needs at least {MINIMUM_SUITE_TASKS} distinct tasks"
        )
    try:
        all_known_ids = {each_task.task_id for each_task in load_tasks(tasks_path)}
    except TrialRunFatal as error:
        raise SuiteRunFatal(f"{location}: {error}") from error
    all_unknown = sorted(set(all_task_ids) - all_known_ids)
    if all_unknown:
        raise SuiteRunFatal(
            f"{location}.task_ids: {all_unknown} are not in {tasks_path.name}"
        )


def parse_suite(
    all_fields: object, location: str, tasks_path: Path = TASKS_PATH
) -> HarnessSuite:
    """Validate one decoded suite document.

    Args:
        all_fields: The decoded JSON document.
        location: A name for failure messages, such as the file name.
        tasks_path: The tasks file the suite's task ids must name.

    Returns:
        The suite.

    Raises:
        SuiteRunFatal: Any rule in the module docstring is broken.
    """
    all_suite_fields = _require_keys(all_fields, ALL_SUITE_KEYS, location)
    harness = all_suite_fields["harness"]
    if harness not in ALL_ROUTES_BY_HARNESS:
        raise SuiteRunFatal(
            f"{location}.harness: must be one of {sorted(ALL_ROUTES_BY_HARNESS)}, got {harness!r}"
        )
    harness_name = str(harness)
    model = _identifier(all_suite_fields["model"], f"{location}.model")
    reasoning_effort = _identifier(
        all_suite_fields["reasoning_effort"], f"{location}.reasoning_effort"
    )
    _require_model_and_effort(harness_name, model, reasoning_effort, location)
    account_route = all_suite_fields["account_route"]
    if account_route not in ALL_ROUTES_BY_HARNESS[harness_name]:
        raise SuiteRunFatal(
            f"{location}.account_route: {harness_name} runs through {sorted(ALL_ROUTES_BY_HARNESS[harness_name])}, got {account_route!r}"
        )
    all_task_ids = _text_list(all_suite_fields["task_ids"], f"{location}.task_ids")
    _require_tasks(all_task_ids, tasks_path, location)
    all_arm_entries = all_suite_fields["arms"]
    if not isinstance(all_arm_entries, list):
        raise SuiteRunFatal(f"{location}.arms: must be a list")
    all_arms = tuple(
        _parse_arm(each_entry, harness_name, f"{location}.arms[{each_index}]")
        for each_index, each_entry in enumerate(all_arm_entries)
    )
    _require_arm_set(all_arms, f"{location}.arms")
    return HarnessSuite(
        harness=harness_name,
        model=model,
        reasoning_effort=reasoning_effort,
        account_route=str(account_route),
        max_turns=_positive_count(
            all_suite_fields["max_turns"], f"{location}.max_turns", 1
        ),
        timeout_seconds=_positive_count(
            all_suite_fields["timeout_seconds"], f"{location}.timeout_seconds", 1
        ),
        trials_per_task_per_arm=_positive_count(
            all_suite_fields["trials_per_task_per_arm"],
            f"{location}.trials_per_task_per_arm",
            MINIMUM_TRIALS_PER_TASK_PER_ARM,
        ),
        task_ids=all_task_ids,
        parity_caveats=_text_list(
            all_suite_fields["parity_caveats"], f"{location}.parity_caveats"
        ),
        arms=all_arms,
    )


def load_suite(suite_path: Path, tasks_path: Path = TASKS_PATH) -> HarnessSuite:
    """Read a suite file with the strict JSON decoder and validate it.

    Args:
        suite_path: The suite file, such as ``harness_suites/codex.json``.
        tasks_path: The tasks file the suite's task ids must name.

    Returns:
        The suite.

    Raises:
        SuiteRunFatal: The file is unreadable, is not strict JSON, or breaks a rule.
    """
    try:
        all_fields = decode_strict_json(suite_path.read_bytes().decode(TEXT_ENCODING))
    except (OSError, UnicodeDecodeError, ValueError) as error:
        raise SuiteRunFatal(
            f"{suite_path.name}: cannot be read as strict JSON ({error})"
        ) from error
    return parse_suite(all_fields, suite_path.name, tasks_path)
