"""Core immutable data models for the nightly training loop."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Literal

SplitName = Literal["train", "holdout"]
TestRunnerKind = Literal["pytest", "node", "mixed"]
McpMode = Literal["default", "none"]
ReasoningEffort = Literal["low", "medium", "high", "xhigh", "max"]
VerdictKind = Literal["keep", "revert", "inconclusive"]

VALID_SPLITS: frozenset[str] = frozenset({"train", "holdout"})
VALID_TEST_RUNNERS: frozenset[str] = frozenset({"pytest", "node", "mixed"})
VALID_MCP_MODES: frozenset[str] = frozenset({"default", "none"})
VALID_REASONING_EFFORTS: frozenset[str] = frozenset({"low", "medium", "high", "xhigh", "max"})


def _validate_literal(value: object, valid: frozenset[str], field_name: str) -> str:
    text = str(value)
    if text not in valid:
        raise ValueError(f"Invalid {field_name}: {text!r} (expected one of {sorted(valid)})")
    return text


def canonical_json(payload: object) -> str:
    """Serialize a payload to deterministic ASCII JSON for hashing and persistence."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def sha256_text(text: str) -> str:
    """Return the hex SHA-256 digest of UTF-8 text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class TaskSpec:
    """Public task specification exposed to the agent under test."""

    task_id: str
    pr_number: int
    merged_at: str
    split: SplitName
    base_commit: str
    prompt: str
    test_runner: TestRunnerKind
    production_paths: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "task_id": self.task_id,
            "pr_number": self.pr_number,
            "merged_at": self.merged_at,
            "split": self.split,
            "base_commit": self.base_commit,
            "prompt": self.prompt,
            "test_runner": self.test_runner,
            "production_paths": list(self.production_paths),
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> TaskSpec:
        return cls(
            task_id=str(data["task_id"]),
            pr_number=int(data["pr_number"]),
            merged_at=str(data["merged_at"]),
            split=_validate_literal(data["split"], VALID_SPLITS, "split"),
            base_commit=str(data["base_commit"]),
            prompt=str(data["prompt"]),
            test_runner=_validate_literal(data["test_runner"], VALID_TEST_RUNNERS, "test_runner"),
            production_paths=tuple(str(p) for p in data["production_paths"]),
        )


@dataclass(frozen=True)
class HiddenTestBundle:
    """Sealed test metadata stored only in the separate grader vault."""

    task_id: str
    fix_commit: str
    split: SplitName
    test_files: tuple[str, ...]
    test_commands: tuple[tuple[str, ...], ...]
    test_patch_sha256: str
    gold_patch_sha256: str
    verified_fail_at_base: bool
    verified_pass_at_gold: bool

    def to_dict(self) -> dict[str, object]:
        return {
            "task_id": self.task_id,
            "fix_commit": self.fix_commit,
            "split": self.split,
            "test_files": list(self.test_files),
            "test_commands": [list(cmd) for cmd in self.test_commands],
            "test_patch_sha256": self.test_patch_sha256,
            "gold_patch_sha256": self.gold_patch_sha256,
            "verified_fail_at_base": self.verified_fail_at_base,
            "verified_pass_at_gold": self.verified_pass_at_gold,
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> HiddenTestBundle:
        return cls(
            task_id=str(data["task_id"]),
            fix_commit=str(data["fix_commit"]),
            split=_validate_literal(data["split"], VALID_SPLITS, "split"),
            test_files=tuple(str(p) for p in data["test_files"]),
            test_commands=tuple(tuple(str(arg) for arg in cmd) for cmd in data["test_commands"]),
            test_patch_sha256=str(data["test_patch_sha256"]),
            gold_patch_sha256=str(data["gold_patch_sha256"]),
            verified_fail_at_base=bool(data["verified_fail_at_base"]),
            verified_pass_at_gold=bool(data["verified_pass_at_gold"]),
        )


@dataclass(frozen=True)
class ModelRates:
    """Per-million-token dollar rates for one model."""

    model: str
    uncached_input_per_mtok: Decimal
    cache_write_per_mtok: Decimal
    cache_read_per_mtok: Decimal
    output_per_mtok: Decimal


@dataclass(frozen=True)
class CostBreakdown:
    """Exact plan-dollar breakdown for one trial or request."""

    uncached_input_usd: Decimal
    cache_write_usd: Decimal
    cache_read_usd: Decimal
    output_usd: Decimal

    @property
    def total_usd(self) -> Decimal:
        return self.uncached_input_usd + self.cache_write_usd + self.cache_read_usd + self.output_usd


@dataclass(frozen=True)
class SetupConfig:
    """Declarative representation of one candidate agent setup."""

    name: str
    model: str
    reasoning_effort: ReasoningEffort
    built_in_tools: tuple[str, ...] | None
    mcp_servers: McpMode
    enabled_hooks: tuple[str, ...]
    enabled_rules: tuple[str, ...]
    enabled_skills: tuple[str, ...]
    enabled_plugins: tuple[str, ...]
    prompt_prefix: str = ""
    setting_sources: str | None = None
    max_turns: int = 40

    @property
    def config_digest(self) -> str:
        payload = self.to_dict()
        payload.pop("name", None)
        return sha256_text(canonical_json(payload))[:16]

    def to_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "model": self.model,
            "reasoning_effort": self.reasoning_effort,
            "built_in_tools": list(self.built_in_tools) if self.built_in_tools is not None else None,
            "mcp_servers": self.mcp_servers,
            "enabled_hooks": list(self.enabled_hooks),
            "enabled_rules": list(self.enabled_rules),
            "enabled_skills": list(self.enabled_skills),
            "enabled_plugins": list(self.enabled_plugins),
            "prompt_prefix": self.prompt_prefix,
            "setting_sources": self.setting_sources,
            "max_turns": self.max_turns,
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> SetupConfig:
        raw_tools = data.get("built_in_tools")
        tools = tuple(str(t) for t in raw_tools) if raw_tools is not None else None
        raw_sources = data.get("setting_sources")
        return cls(
            name=str(data["name"]),
            model=str(data["model"]),
            reasoning_effort=_validate_literal(data["reasoning_effort"], VALID_REASONING_EFFORTS, "reasoning_effort"),
            built_in_tools=tools,
            mcp_servers=_validate_literal(data["mcp_servers"], VALID_MCP_MODES, "mcp_servers"),
            enabled_hooks=tuple(str(h) for h in data["enabled_hooks"]),
            enabled_rules=tuple(str(r) for r in data["enabled_rules"]),
            enabled_skills=tuple(str(s) for s in data["enabled_skills"]),
            enabled_plugins=tuple(str(p) for p in data["enabled_plugins"]),
            prompt_prefix=str(data.get("prompt_prefix", "")),
            setting_sources=str(raw_sources) if raw_sources is not None else None,
            max_turns=int(data.get("max_turns", 40)),
        )


@dataclass(frozen=True)
class TrialOutcome:
    """Recorded outcome and dollar cost of one setup running one sealed task."""

    task_id: str
    setup_name: str
    setup_digest: str
    model: str
    passed: bool
    cost_usd: Decimal
    uncached_input_tokens: int
    cache_write_tokens: int
    cache_read_tokens: int
    output_tokens: int
    requests: int
    duration_seconds: float
    terminal_status: str
    error_reason: str | None = None
    account_name: str | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "task_id": self.task_id,
            "setup_name": self.setup_name,
            "setup_digest": self.setup_digest,
            "model": self.model,
            "passed": self.passed,
            "cost_usd": str(self.cost_usd),
            "uncached_input_tokens": self.uncached_input_tokens,
            "cache_write_tokens": self.cache_write_tokens,
            "cache_read_tokens": self.cache_read_tokens,
            "output_tokens": self.output_tokens,
            "requests": self.requests,
            "duration_seconds": self.duration_seconds,
            "terminal_status": self.terminal_status,
            "error_reason": self.error_reason,
            "account_name": self.account_name,
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> TrialOutcome:
        raw_err = data.get("error_reason")
        raw_account = data.get("account_name")
        return cls(
            task_id=str(data["task_id"]),
            setup_name=str(data["setup_name"]),
            setup_digest=str(data["setup_digest"]),
            model=str(data["model"]),
            passed=bool(data["passed"]),
            cost_usd=Decimal(str(data["cost_usd"])),
            uncached_input_tokens=int(data["uncached_input_tokens"]),
            cache_write_tokens=int(data["cache_write_tokens"]),
            cache_read_tokens=int(data["cache_read_tokens"]),
            output_tokens=int(data["output_tokens"]),
            requests=int(data["requests"]),
            duration_seconds=float(data["duration_seconds"]),
            terminal_status=str(data["terminal_status"]),
            error_reason=str(raw_err) if raw_err is not None else None,
            account_name=str(raw_account) if raw_account is not None else None,
        )


@dataclass(frozen=True)
class ReactionHypothesis:
    """User reaction logged as a testable setup hypothesis for the training loop."""

    reaction_id: str
    created_at: str
    note: str
    drop_hooks: tuple[str, ...] = ()
    drop_rules: tuple[str, ...] = ()
    drop_skills: tuple[str, ...] = ()
    drop_plugins: tuple[str, ...] = ()
    model: str | None = None
    reasoning_effort: ReasoningEffort | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "reaction_id": self.reaction_id,
            "created_at": self.created_at,
            "note": self.note,
            "drop_hooks": list(self.drop_hooks),
            "drop_rules": list(self.drop_rules),
            "drop_skills": list(self.drop_skills),
            "drop_plugins": list(self.drop_plugins),
            "model": self.model,
            "reasoning_effort": self.reasoning_effort,
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> ReactionHypothesis:
        raw_model = data.get("model")
        raw_effort = data.get("reasoning_effort")
        return cls(
            reaction_id=str(data["reaction_id"]),
            created_at=str(data["created_at"]),
            note=str(data["note"]),
            drop_hooks=tuple(str(item) for item in data.get("drop_hooks", ())),
            drop_rules=tuple(str(item) for item in data.get("drop_rules", ())),
            drop_skills=tuple(str(item) for item in data.get("drop_skills", ())),
            drop_plugins=tuple(str(item) for item in data.get("drop_plugins", ())),
            model=str(raw_model) if raw_model is not None else None,
            reasoning_effort=(
                _validate_literal(raw_effort, VALID_REASONING_EFFORTS, "reasoning_effort")
                if raw_effort is not None
                else None
            ),
        )


@dataclass(frozen=True)
class PairedVerdict:
    """Paired statistical comparison of candidate against baseline on identical tasks."""

    baseline_name: str
    candidate_name: str
    n_pairs: int
    baseline_passes: int
    candidate_passes: int
    both_pass: int
    both_fail: int
    baseline_only_passes: int
    candidate_only_passes: int
    baseline_cost_usd: Decimal
    candidate_cost_usd: Decimal
    baseline_tasks_per_dollar: Decimal
    candidate_tasks_per_dollar: Decimal
    gain_ratio: Decimal
    pass_rate_delta: float
    mcnemar_two_sided_p: float
    gain_ratio_ci_low: float
    gain_ratio_ci_high: float
    verdict: VerdictKind
    reason: str

    def to_dict(self) -> dict[str, object]:
        result = asdict(self)
        for key in (
            "baseline_cost_usd",
            "candidate_cost_usd",
            "baseline_tasks_per_dollar",
            "candidate_tasks_per_dollar",
            "gain_ratio",
        ):
            result[key] = str(result[key])
        return result
