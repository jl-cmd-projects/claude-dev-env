"""Committed-tree check for single-source working principles."""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path

from policy_lint.config.constants import UTF8_ENCODING
from repository_checks.config.constants import CHECK_ID_PROMPT_PRINCIPLES
from repository_checks.models import RepositoryFinding

_PKG = "packages/claude-dev-env/"
_REF = "_shared/prompt-principles/principles.md"
_SKILLS = ".agents/skills/"
_BULLET = "- "
_MIN_BULLET = 20
_SCAN = (_SKILLS, ".agents/agents/", "hooks/", "scripts/", "_shared/")
_SKIP = frozenset({"skills-archived", "evals", "tests", "test_files"})
_REQ_SKILLS = frozenset(
    "handoff clean-handoff full-send correction e-teamwork e-swarm orchestrator grok-spawn "
    "second-account-workers cleanup target-sweep search-before-acting issue-tracker "
    "team-advisor efficient-review e-code-review".split()
)
_REQ_FILES = frozenset(
    "verifier.md warm-up.md advisor-block.md handoff_packet.py spawn_oversight_hook.py "
    "lean_pass_constants.py push_review_constants.py spawn_grok_batch.py "
    "claude_account_worker.py correction_task_card.py session_spawn.py".split()
)
_GEN_RE = re.compile(
    r"\b(?:(?:worker|delegation|standalone|handoff) brief|spawn prompt|Give it this prompt)\b",
    re.IGNORECASE,
)
_OPP_RE = re.compile(
    r"(?P<speed_is_settled>\bspeed is settled\b|principle-speed-is-settled)"
    r"|(?P<suppress_rules>say that earlier rules exist,?\s+without repeating them)"
    r"|(?P<waiver_recommendation>requesting a [a-z-]+ waiver)"
    r"|(?P<stop_at_first_pass>make the smallest edit that passes)",
    re.IGNORECASE,
)


def _finding(path: str, message: str) -> RepositoryFinding:
    return RepositoryFinding(CHECK_ID_PROMPT_PRINCIPLES, path, message)


def _is_scannable(rel: str) -> bool:
    all_parts = rel.split("/")
    name = all_parts[-1]
    return (
        rel != _REF
        and rel.startswith(_SCAN)
        and name.endswith((".md", ".py"))
        and not (_SKIP.intersection(all_parts) or name.startswith("test_") or name.endswith(("_test.py", ".test.mjs")))
    )


def _scan_one(rel: str, tracked: str, raw: str, all_bullets: Sequence[str]) -> tuple[list[RepositoryFinding], bool]:
    name = rel.rsplit("/", 1)[-1]
    has_ref = _REF in raw or "prompt_principles" in raw or (name.endswith(".py") and "WORKING_PRINCIPLES_BLOCK" in raw)
    all_findings: list[RepositoryFinding] = []
    if name in _REQ_FILES and not has_ref:
        all_findings.append(_finding(tracked, "missing principles reference"))
    norm = " ".join(raw.lower().split())
    if any(each in norm for each in all_bullets):
        all_findings.append(_finding(tracked, "duplicate copy of working principles"))
    if not rel.startswith("scripts/"):
        all_findings.extend(
            _finding(tracked, f"opposite-teaching text ({each.replace('_', '-')})")
            for each in {each_m.lastgroup for each_m in _OPP_RE.finditer(raw) if each_m.lastgroup}
        )
    return all_findings, has_ref


def _record_skill(rel: str, raw: str, has_ref: bool, all_seen: set[str], all_linked: set[str], all_found: set[str]) -> None:
    if not (rel.startswith(_SKILLS) and rel.endswith(".md")):
        return
    skill = rel.removeprefix(_SKILLS).split("/", 1)[0]
    if skill.startswith("_"):
        return
    all_seen.add(skill)
    if has_ref:
        all_linked.add(skill)
    elif _GEN_RE.search(raw):
        all_found.add(skill)


def collect_prompt_principles_findings(repository_root: Path, all_tracked_paths: Sequence[str]) -> list[RepositoryFinding]:
    """Report prompt generators lacking single-source principles, duplicates, or opposite prose.

    Args:
        repository_root: Git repository root.
        all_tracked_paths: Repository-relative tracked paths.

    Returns:
        Findings for missing references, duplicate copies, or opposite prose.
    """
    all_pkg = [each for each in all_tracked_paths if each.startswith(_PKG)]
    if not all_pkg:
        return []
    principles_file = repository_root / _PKG / _REF
    all_bullets = [
        " ".join(each.removeprefix(_BULLET).lower().split())
        for each in (principles_file.read_text(encoding=UTF8_ENCODING).splitlines() if principles_file.is_file() else ())
        if each.startswith(_BULLET) and len(each.strip()) > _MIN_BULLET
    ]
    if not all_bullets:
        return [_finding(_PKG + _REF, "missing principles.md")]
    all_findings: list[RepositoryFinding] = []
    seen, linked, found = set[str](), set[str](), set[str]()
    for each_tracked in all_pkg:
        rel = each_tracked.removeprefix(_PKG)
        file_path = repository_root / each_tracked
        if not _is_scannable(rel) or not file_path.is_file():
            continue
        raw = file_path.read_text(encoding=UTF8_ENCODING, errors="replace")
        each_findings, has_ref = _scan_one(rel, each_tracked, raw, all_bullets)
        all_findings.extend(each_findings)
        _record_skill(rel, raw, has_ref, seen, linked, found)
    all_findings.extend(
        _finding(f"{_PKG}{_SKILLS}{each}/SKILL.md", "missing principles reference")
        for each in (seen - linked) & (_REQ_SKILLS | found)
    )
    return all_findings
