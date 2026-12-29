"""Persistent state, atomic JSON writes, and validated task-split loading."""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path

from models import (
    ReactionHypothesis,
    ReasoningEffort,
    SplitName,
    TaskSpec,
    TrialOutcome,
    sha256_text,
)

DECISION_HEADER = "ts\tphase\tdecision\twhy\tevidence\tresult\n"
PAUSE_FILENAME = "PAUSE"
REACTIONS_FILENAME = "reactions.jsonl"


def write_json_atomic(path: Path, payload: object) -> None:
    """Write formatted JSON to path via a sibling temp file and atomic rename."""
    path.parent.mkdir(parents=True, exist_ok=True)
    rendered = json.dumps(payload, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(rendered)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _sanitize_tsv_cell(value: str) -> str:
    cleaned = value.replace("\t", " ").replace("\r", " ").replace("\n", " ").strip()
    if cleaned and cleaned[0] in ("=", "+", "-", "@", '"'):
        return "'" + cleaned
    return cleaned


def append_decision_row(
    log_path: Path,
    phase: str,
    decision: str,
    why: str,
    evidence: str,
    result: str,
) -> None:
    """Append one show-me-your-work TSV row, creating the header on first write."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    if not log_path.exists():
        log_path.write_text(DECISION_HEADER, encoding="utf-8", newline="\n")
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    cells = [
        _sanitize_tsv_cell(c) for c in (ts, phase, decision, why, evidence, result)
    ]
    with log_path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write("\t".join(cells) + "\n")


def load_split_tasks(
    tasks_dir: Path,
    expected_split: SplitName,
    limit: int | None = None,
) -> list[TaskSpec]:
    """Load TaskSpecs for expected_split in manifest order, validating every split."""
    certified_path = tasks_dir / "certified_manifest.json"
    manifest_path = (
        certified_path if certified_path.is_file() else (tasks_dir / "manifest.json")
    )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_split = manifest.get("split")
    if manifest_split != expected_split:
        raise ValueError(f"Refusing non-{expected_split} manifest: {manifest_split}")
    task_ids = list(manifest["task_ids"])
    if limit is not None:
        task_ids = task_ids[:limit]
    specs: list[TaskSpec] = []
    for tid in task_ids:
        data = json.loads((tasks_dir / tid / "task.json").read_text(encoding="utf-8"))
        spec = TaskSpec.from_dict(data)
        if spec.split != expected_split:
            raise ValueError(
                f"Task {spec.task_id} has split '{spec.split}' inside {expected_split} directory"
            )
        specs.append(spec)
    return specs


def load_train_tasks(train_tasks_dir: Path, limit: int | None = None) -> list[TaskSpec]:
    """Load public training TaskSpecs in manifest order, preferring certified tasks."""
    return load_split_tasks(train_tasks_dir, "train", limit=limit)


def load_recorded_outcomes(trials_path: Path) -> dict[tuple[str, str], TrialOutcome]:
    """Load previously completed (task_id, setup_digest) outcomes for idempotent resume."""
    recorded: dict[tuple[str, str], TrialOutcome] = {}
    if not trials_path.is_file():
        return recorded
    for line in trials_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        outcome = TrialOutcome.from_dict(json.loads(line))
        recorded[(outcome.task_id, outcome.setup_digest)] = outcome
    return recorded


def record_outcome(trials_path: Path, outcome: TrialOutcome) -> None:
    """Append one TrialOutcome to the JSONL checkpoint log."""
    trials_path.parent.mkdir(parents=True, exist_ok=True)
    with trials_path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(outcome.to_dict(), sort_keys=True) + "\n")


def read_pause_state(state_dir: Path) -> dict[str, str] | None:
    """Return pause metadata when state_dir/PAUSE exists, else None."""
    pause_path = state_dir / PAUSE_FILENAME
    if not pause_path.is_file():
        return None
    try:
        data = json.loads(pause_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {
                "paused_at": str(data.get("paused_at", "")),
                "reason": str(data.get("reason", "paused by user")),
            }
    except json.JSONDecodeError:
        pass
    return {
        "paused_at": "",
        "reason": pause_path.read_text(encoding="utf-8").strip() or "paused by user",
    }


def pause_loop(state_dir: Path, reason: str = "paused by user") -> dict[str, str]:
    """Write the PAUSE sentinel so scheduled nightly runs skip work until resumed."""
    payload = {
        "paused_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "reason": reason.strip() or "paused by user",
    }
    write_json_atomic(state_dir / PAUSE_FILENAME, payload)
    return payload


def resume_loop(state_dir: Path) -> bool:
    """Remove the PAUSE sentinel and return True when a pause file existed."""
    pause_path = state_dir / PAUSE_FILENAME
    if not pause_path.is_file():
        return False
    pause_path.unlink()
    return True


def record_reaction(
    state_dir: Path,
    note: str,
    *,
    drop_hooks: Sequence[str] = (),
    drop_rules: Sequence[str] = (),
    drop_skills: Sequence[str] = (),
    drop_plugins: Sequence[str] = (),
    model: str | None = None,
    reasoning_effort: ReasoningEffort | None = None,
) -> ReactionHypothesis:
    """Append one user reaction hypothesis to state_dir/reactions.jsonl."""
    state_dir.mkdir(parents=True, exist_ok=True)
    created_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    fingerprint = sha256_text(
        json.dumps(
            {
                "created_at": created_at,
                "note": note,
                "drop_hooks": list(drop_hooks),
                "drop_rules": list(drop_rules),
                "drop_skills": list(drop_skills),
                "drop_plugins": list(drop_plugins),
                "model": model,
                "reasoning_effort": reasoning_effort,
            },
            sort_keys=True,
        )
    )[:10]
    reaction = ReactionHypothesis(
        reaction_id=fingerprint,
        created_at=created_at,
        note=note.strip(),
        drop_hooks=tuple(drop_hooks),
        drop_rules=tuple(drop_rules),
        drop_skills=tuple(drop_skills),
        drop_plugins=tuple(drop_plugins),
        model=model,
        reasoning_effort=reasoning_effort,
    )
    reactions_path = state_dir / REACTIONS_FILENAME
    with reactions_path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(reaction.to_dict(), sort_keys=True) + "\n")
    return reaction


def load_reactions(state_dir: Path) -> list[ReactionHypothesis]:
    """Load recorded user reaction hypotheses from state_dir/reactions.jsonl."""
    reactions_path = state_dir / REACTIONS_FILENAME
    if not reactions_path.is_file():
        return []
    items: list[ReactionHypothesis] = []
    for line in reactions_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        items.append(ReactionHypothesis.from_dict(json.loads(line)))
    return items


def build_status_report(state_dir: Path) -> dict[str, object]:
    """Return a summary of pause state, incumbent, trial count, and reaction count."""
    pause_state = read_pause_state(state_dir)
    incumbent_path = state_dir / "incumbent.json"
    incumbent = json.loads(incumbent_path.read_text(encoding="utf-8")) if incumbent_path.is_file() else None
    trials = load_recorded_outcomes(state_dir / "trials.jsonl")
    reactions = load_reactions(state_dir)
    return {
        "state_dir": str(state_dir),
        "paused": pause_state is not None,
        "pause_state": pause_state,
        "incumbent_name": incumbent.get("name") if isinstance(incumbent, dict) else None,
        "recorded_trials": len(trials),
        "recorded_reactions": len(reactions),
    }
