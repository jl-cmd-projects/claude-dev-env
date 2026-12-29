"""Persistent state, atomic JSON writes, and validated task-split loading."""

from __future__ import annotations

import json
import logging
import os
import sys
import tempfile
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path

from config.nightly_training_constants import (
    DECISION_HEADER,
    JSON_INDENT,
    PAUSE_FILENAME,
    REACTION_ID_LENGTH,
    REACTIONS_FILENAME,
    TAB_SEPARATOR,
    TEMP_FILE_SUFFIX,
)
from models import (
    ReactionHypothesis,
    ReasoningEffort,
    SplitName,
    TaskSpec,
    TrialOutcome,
    sha256_text,
)


class SplitMismatchRunFatal(ValueError):
    """Raised when a task inside a split directory violates the expected split boundary."""


def emit_json_stdout(payload: object) -> None:
    """Emit formatted JSON to standard output through a dedicated CLI logger.

    Args:
        payload: JSON-serializable object to emit.
    """
    cli_logger = logging.getLogger("nightly_training.cli")
    if not cli_logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter("%(message)s"))
        cli_logger.addHandler(handler)
        cli_logger.setLevel(logging.INFO)
        cli_logger.propagate = False
    cli_logger.info(json.dumps(payload, indent=JSON_INDENT))


def write_json_atomic(path: Path, payload: object) -> None:
    """Write formatted JSON to path via a sibling temp file and atomic rename.

    Args:
        path: Destination JSON file path.
        payload: JSON-serializable object to persist.

    Raises:
        OSError: When writing, syncing, or replacing the file fails.
        TypeError: When ``payload`` cannot be JSON-serialized.
        ValueError: When ``payload`` fails JSON encoding.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    rendered = json.dumps(payload, indent=JSON_INDENT) + "\n"
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=TEMP_FILE_SUFFIX, dir=path.parent
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(rendered)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except (OSError, TypeError, ValueError):
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _sanitize_tsv_cell(raw_cell: str) -> str:
    cleaned = raw_cell.replace("\t", " ").replace("\r", " ").replace("\n", " ").strip()
    if cleaned and cleaned[0] in ("=", "+", "-", "@", '"'):
        return "'" + cleaned
    return cleaned


def append_decision_row(
    log_path: Path,
    phase: str,
    decision: str,
    why: str,
    evidence: str,
    outcome_text: str,
) -> None:
    """Append one show-me-your-work TSV row, creating the header on first write.

    Args:
        log_path: Path to ``decision.tsv``.
        phase: Training phase label.
        decision: Short summary of the action taken.
        why: Hypothesis or rationale for the decision.
        evidence: Reference artifact supporting the decision.
        outcome_text: Recorded outcome summary.
    """
    log_path.parent.mkdir(parents=True, exist_ok=True)
    if not log_path.exists():
        log_path.write_text(DECISION_HEADER, encoding="utf-8", newline="\n")
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    cells = [
        _sanitize_tsv_cell(each_cell)
        for each_cell in (ts, phase, decision, why, evidence, outcome_text)
    ]
    with log_path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(TAB_SEPARATOR.join(cells) + "\n")


def load_split_tasks(
    tasks_dir: Path,
    expected_split: SplitName,
    limit: int | None = None,
) -> list[TaskSpec]:
    """Load TaskSpecs for expected_split in manifest order, validating every split.

    Args:
        tasks_dir: Directory containing ``manifest.json`` or ``certified_manifest.json``.
        expected_split: Required split name (``train`` or ``holdout``).
        limit: Optional maximum number of tasks to return.

    Returns:
        Ordered list of validated TaskSpec objects.

    Raises:
        SplitMismatchRunFatal: When the manifest or any task file belongs to another split.
    """
    certified_path = tasks_dir / "certified_manifest.json"
    manifest_path = (
        certified_path if certified_path.is_file() else (tasks_dir / "manifest.json")
    )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_split = manifest.get("split")
    if manifest_split != expected_split:
        raise SplitMismatchRunFatal(
            f"Refusing non-{expected_split} manifest: {manifest_split}"
        )
    task_ids = list(manifest["task_ids"])
    if limit is not None:
        task_ids = task_ids[:limit]
    specs: list[TaskSpec] = []
    for each_tid in task_ids:
        task_record = json.loads(
            (tasks_dir / each_tid / "task.json").read_text(encoding="utf-8")
        )
        spec = TaskSpec.from_dict(task_record)
        if spec.split != expected_split:
            raise SplitMismatchRunFatal(
                f"Task {spec.task_id} has split '{spec.split}' inside {expected_split} directory"
            )
        specs.append(spec)
    return specs


def load_train_tasks(train_tasks_dir: Path, limit: int | None = None) -> list[TaskSpec]:
    """Load public training TaskSpecs in manifest order, preferring certified tasks.

    Args:
        train_tasks_dir: Public training task directory.
        limit: Optional maximum number of tasks to return.

    Returns:
        Ordered list of training TaskSpec objects.
    """
    return load_split_tasks(train_tasks_dir, "train", limit=limit)


def load_recorded_outcomes(trials_path: Path) -> dict[tuple[str, str], TrialOutcome]:
    """Load stored (task_id, setup_digest) outcomes for idempotent resume.

    Args:
        trials_path: Path to the JSONL trial checkpoint file.

    Returns:
        Mapping from ``(task_id, setup_digest)`` to TrialOutcome.
    """
    recorded: dict[tuple[str, str], TrialOutcome] = {}
    if not trials_path.is_file():
        return recorded
    for each_line in trials_path.read_text(encoding="utf-8").splitlines():
        stripped = each_line.strip()
        if not stripped:
            continue
        outcome = TrialOutcome.from_dict(json.loads(stripped))
        recorded[(outcome.task_id, outcome.setup_digest)] = outcome
    return recorded


def record_outcome(trials_path: Path, outcome: TrialOutcome) -> None:
    """Append one TrialOutcome to the JSONL checkpoint log.

    Args:
        trials_path: Destination JSONL trial log path.
        outcome: Completed TrialOutcome to append.
    """
    trials_path.parent.mkdir(parents=True, exist_ok=True)
    with trials_path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(outcome.to_dict(), sort_keys=True) + "\n")


def read_pause_state(state_dir: Path) -> dict[str, str] | None:
    """Return pause metadata when state_dir/PAUSE exists, else None.

    Args:
        state_dir: Nightly training state directory.

    Returns:
        Dictionary with ``paused_at`` and ``reason``, or None when not paused.
    """
    pause_path = state_dir / PAUSE_FILENAME
    if not pause_path.is_file():
        return None
    try:
        pause_payload = json.loads(pause_path.read_text(encoding="utf-8"))
        if isinstance(pause_payload, dict):
            return {
                "paused_at": str(pause_payload.get("paused_at", "")),
                "reason": str(pause_payload.get("reason", "paused by user")),
            }
    except json.JSONDecodeError:
        pass
    return {
        "paused_at": "",
        "reason": pause_path.read_text(encoding="utf-8").strip() or "paused by user",
    }


def pause_loop(state_dir: Path, reason: str = "paused by user") -> dict[str, str]:
    """Write the PAUSE sentinel so scheduled nightly runs skip work until resumed.

    Args:
        state_dir: Nightly training state directory.
        reason: Human-readable reason stored in the pause file.

    Returns:
        Written pause metadata dictionary.
    """
    payload = {
        "paused_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "reason": reason.strip() or "paused by user",
    }
    write_json_atomic(state_dir / PAUSE_FILENAME, payload)
    return payload


def resume_loop(state_dir: Path) -> bool:
    """Remove the PAUSE sentinel and return True when a pause file existed.

    Args:
        state_dir: Nightly training state directory.

    Returns:
        True when a PAUSE file was removed, else False.
    """
    pause_path = state_dir / PAUSE_FILENAME
    if not pause_path.is_file():
        return False
    pause_path.unlink()
    return True


def record_reaction(
    state_dir: Path,
    note: str,
    *,
    all_drop_hooks: Sequence[str] = (),
    all_drop_rules: Sequence[str] = (),
    all_drop_skills: Sequence[str] = (),
    all_drop_plugins: Sequence[str] = (),
    model: str | None = None,
    reasoning_effort: ReasoningEffort | None = None,
) -> ReactionHypothesis:
    """Append one reaction hypothesis to state_dir/reactions.jsonl.

    Args:
        state_dir: Nightly training state directory.
        note: Short description of the hypothesis.
        all_drop_hooks: Hook IDs to drop from the incumbent setup.
        all_drop_rules: Rule filenames to drop from the incumbent setup.
        all_drop_skills: Skill names to drop from the incumbent setup.
        all_drop_plugins: Plugin names to drop from the incumbent setup.
        model: Optional model override.
        reasoning_effort: Optional reasoning effort override.

    Returns:
        Persisted ReactionHypothesis record.
    """
    state_dir.mkdir(parents=True, exist_ok=True)
    created_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    fingerprint = sha256_text(
        json.dumps(
            {
                "created_at": created_at,
                "note": note,
                "drop_hooks": list(all_drop_hooks),
                "drop_rules": list(all_drop_rules),
                "drop_skills": list(all_drop_skills),
                "drop_plugins": list(all_drop_plugins),
                "model": model,
                "reasoning_effort": reasoning_effort,
            },
            sort_keys=True,
        )
    )[:REACTION_ID_LENGTH]
    reaction = ReactionHypothesis(
        reaction_id=fingerprint,
        created_at=created_at,
        note=note.strip(),
        drop_hooks=tuple(all_drop_hooks),
        drop_rules=tuple(all_drop_rules),
        drop_skills=tuple(all_drop_skills),
        drop_plugins=tuple(all_drop_plugins),
        model=model,
        reasoning_effort=reasoning_effort,
    )
    reactions_path = state_dir / REACTIONS_FILENAME
    with reactions_path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(reaction.to_dict(), sort_keys=True) + "\n")
    return reaction


def load_reactions(state_dir: Path) -> list[ReactionHypothesis]:
    """Read stored reaction hypotheses from state_dir/reactions.jsonl.

    Args:
        state_dir: Nightly training state directory.

    Returns:
        Ordered list of ReactionHypothesis records.
    """
    reactions_path = state_dir / REACTIONS_FILENAME
    if not reactions_path.is_file():
        return []
    reactions: list[ReactionHypothesis] = []
    for each_line in reactions_path.read_text(encoding="utf-8").splitlines():
        stripped = each_line.strip()
        if not stripped:
            continue
        reactions.append(ReactionHypothesis.from_dict(json.loads(stripped)))
    return reactions


def build_status_report(state_dir: Path) -> dict[str, object]:
    """Return a summary of pause state, incumbent, trial count, and reaction count.

    Args:
        state_dir: Nightly training state directory.

    Returns:
        Status summary dictionary suitable for JSON output.
    """
    pause_state = read_pause_state(state_dir)
    incumbent_path = state_dir / "incumbent.json"
    incumbent = (
        json.loads(incumbent_path.read_text(encoding="utf-8"))
        if incumbent_path.is_file()
        else None
    )
    trials = load_recorded_outcomes(state_dir / "trials.jsonl")
    reactions = load_reactions(state_dir)
    return {
        "state_dir": str(state_dir),
        "paused": pause_state is not None,
        "pause_state": pause_state,
        "incumbent_name": (
            incumbent.get("name") if isinstance(incumbent, dict) else None
        ),
        "recorded_trials": len(trials),
        "recorded_reactions": len(reactions),
    }
