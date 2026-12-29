from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from ..config.witness_constants import (
    CHANGE_EXCEPTION_CHANGED,
    CHANGE_FIX_CRASH,
    CHANGE_REGRESSION_CRASH,
    CHANGE_RETURN_CHANGED,
    CHANGE_TIMEOUT,
    CHANGE_UNCHANGED,
    CHANGE_VISUAL_CHANGED,
    INPUT_ORIGIN_GENERATED,
    INPUT_ORIGIN_PROBE,
    INPUT_ORIGIN_RECORDED,
    INPUT_ORIGIN_TEST_EXTRACTED,
    INTENT_BEHAVIOR_CHANGE,
    INTENT_BUGFIX,
    INTENT_REFACTOR,
    INTENT_VAGUE,
    PARAM_KIND_POSITIONAL_OR_KEYWORD,
    VERDICT_BROKEN,
    VERDICT_QUESTION,
    VERDICT_SAFE,
)


class VerdictKind(str, Enum):
    """Final witness verdict for one pull request."""

    SAFE = VERDICT_SAFE
    BROKEN = VERDICT_BROKEN
    QUESTION = VERDICT_QUESTION


class ChangeKind(str, Enum):
    """Observed behavioral difference between old and new code."""

    UNCHANGED = CHANGE_UNCHANGED
    RETURN_CHANGED = CHANGE_RETURN_CHANGED
    REGRESSION_CRASH = CHANGE_REGRESSION_CRASH
    FIX_CRASH = CHANGE_FIX_CRASH
    EXCEPTION_CHANGED = CHANGE_EXCEPTION_CHANGED
    TIMEOUT = CHANGE_TIMEOUT
    VISUAL_CHANGED = CHANGE_VISUAL_CHANGED


class InputOrigin(str, Enum):
    """Provenance of one differential input."""

    RECORDED = INPUT_ORIGIN_RECORDED
    TEST_EXTRACTED = INPUT_ORIGIN_TEST_EXTRACTED
    GENERATED = INPUT_ORIGIN_GENERATED
    PROBE = INPUT_ORIGIN_PROBE


class RequestIntent(str, Enum):
    """Broad intent class extracted from the pull request request text."""

    REFACTOR = INTENT_REFACTOR
    BUGFIX = INTENT_BUGFIX
    BEHAVIOR_CHANGE = INTENT_BEHAVIOR_CHANGE
    VAGUE = INTENT_VAGUE


@dataclass(frozen=True)
class ParameterSpec:
    """Signature details for one callable parameter."""

    name: str
    type_hint: str
    has_default: bool
    default_repr: str | None = None
    kind: str = PARAM_KIND_POSITIONAL_OR_KEYWORD


@dataclass(frozen=True)
class CallableTarget:
    """One changed top-level Python function discovered between base and head."""

    module_path: str
    module_name: str
    symbol_name: str
    all_parameters: tuple[ParameterSpec, ...]
    change_status: str
    has_signature_change: bool = False
    all_base_parameters: tuple[ParameterSpec, ...] = ()

    @property
    def target_label(self) -> str:
        """Return a stable module-and-symbol identifier."""
        return f"{self.module_path}::{self.symbol_name}"


@dataclass(frozen=True)
class WitnessInput:
    """One recorded or generated input run against old and new code."""

    target_label: str
    origin: InputOrigin
    all_positional_arguments: tuple[object, ...]
    all_keyword_arguments: tuple[tuple[str, object], ...]
    source_note: str


@dataclass(frozen=True)
class ExecutionObservation:
    """Structured outcome from running one side on one input."""

    did_succeed: bool
    did_load: bool = True
    return_repr: str | None = None
    return_digest: str = ""
    args_mutation_digest: str = ""
    exception_type: str | None = None
    exception_message: str | None = None
    exception_digest: str = ""
    stdout_text: str = ""
    stdout_digest: str = ""
    stderr_text: str = ""
    stderr_digest: str = ""
    exit_code: int = 0
    did_timeout: bool = False


@dataclass(frozen=True)
class BehaviorChange:
    """One observed difference between old and new execution on a shared input."""

    target_label: str
    change_kind: ChangeKind
    witness_input: WitnessInput
    before: ExecutionObservation
    after: ExecutionObservation
    matched_request_clause: str | None = None


@dataclass(frozen=True)
class VisualChange:
    """One observed image or theme visual difference between base and head."""

    relative_path: str
    before_path: str | None
    after_path: str | None
    before_dimensions: tuple[int, int] | None
    after_dimensions: tuple[int, int] | None
    changed_pixel_ratio: float
    max_channel_delta: int
    changed_bounding_box: tuple[int, int, int, int] | None
    comparison_image_path: str | None = None


@dataclass(frozen=True)
class ProbeDefinition:
    """One repository-declared differential command executed on base and head."""

    name: str
    all_command_tokens: tuple[str, ...]
    all_artifact_image_paths: tuple[str, ...] = ()
    all_path_prefixes: tuple[str, ...] = ()


@dataclass(frozen=True)
class WitnessVerdict:
    """Single verdict combining behavioral, visual, and coverage evidence."""

    kind: VerdictKind
    summary: str
    failing_input: WitnessInput | None = None
    question: str | None = None
    before_summary: str | None = None
    after_summary: str | None = None
    all_matched_changes: tuple[BehaviorChange, ...] = ()
    all_unmatched_changes: tuple[BehaviorChange, ...] = ()
    all_unobservable_targets: tuple[str, ...] = ()
    all_visual_changes: tuple[VisualChange, ...] = ()


@dataclass(frozen=True)
class WitnessReport:
    """Full differential witness report for one pull request comparison."""

    base_revision: str
    head_revision: str
    request_text: str
    request_intent: RequestIntent
    all_changed_files: tuple[str, ...]
    executed_input_count: int
    all_behavior_changes: tuple[BehaviorChange, ...]
    all_visual_changes: tuple[VisualChange, ...]
    all_unobservable_targets: tuple[str, ...]
    verdict: WitnessVerdict
