"""Committed-tree check that every prompt generator carries the single-source working principles."""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path

from policy_lint.config.constants import UTF8_ENCODING
from repository_checks.config.constants import CHECK_ID_PROMPT_PRINCIPLES
from repository_checks.models import RepositoryFinding

_PACKAGE_PREFIX = "packages/claude-dev-env/"
_PRINCIPLES_REL = "_shared/prompt-principles/principles.md"
_SKILLS_PREFIX = ".agents/skills/"
_BULLET_PREFIX = "- "
_MINIMUM_BULLET_LENGTH = 20
_ALL_SCAN_PREFIXES = (_SKILLS_PREFIX, ".agents/agents/", "hooks/", "scripts/", "_shared/")
_ALL_REFERENCE_TOKENS = (_PRINCIPLES_REL, "prompt_principles")
_ALL_PYTHON_TOKENS = ("prompt_principles", "WORKING_PRINCIPLES_BLOCK")
_ALL_REQUIRED_SKILLS = frozenset(
    {
        "handoff",
        "clean-handoff",
        "full-send",
        "correction",
        "e-teamwork",
        "e-swarm",
        "orchestrator",
        "grok-spawn",
        "second-account-workers",
        "cleanup",
        "target-sweep",
        "search-before-acting",
        "issue-tracker",
        "team-advisor",
        "efficient-review",
        "e-code-review",
    }
)
_ALL_REQUIRED_MARKDOWN_FILES = frozenset(
    {
        ".agents/agents/verifier.md",
        "_shared/advisor/reference/warm-up.md",
        "_shared/advisor/reference/advisor-block.md",
    }
)
_ALL_REQUIRED_PYTHON_GENERATORS = frozenset(
    {
        "hooks/blocking/handoff_packet.py",
        "hooks/routing/spawn_oversight_hook.py",
        "hooks/git-hooks/git_hooks_constants/lean_pass_constants.py",
        "hooks/git-hooks/git_hooks_constants/push_review_constants.py",
        "scripts/spawn_grok_batch.py",
        "scripts/claude_account_worker.py",
        ".agents/skills/correction/scripts/correction_task_card.py",
        ".agents/skills/e-teamwork/scripts/session_spawn.py",
    }
)
_GENERATOR_PATTERN = re.compile(
    r"\b(?:worker brief|spawn prompt|delegation brief|standalone brief|handoff brief|Give it this prompt)\b",
    re.IGNORECASE,
)
_ALL_OPPOSITE_PATTERNS = (
    ("speed-is-settled", re.compile(r"\bspeed is settled\b|principle-speed-is-settled", re.IGNORECASE)),
    ("suppress-rules", re.compile(r"say that earlier rules exist,?\s+without repeating them", re.IGNORECASE)),
    ("waiver-recommendation", re.compile(r"requesting a [a-z-]+ waiver", re.IGNORECASE)),
    ("stop-at-first-pass", re.compile(r"make the smallest edit that passes", re.IGNORECASE)),
)
_ALL_SKIPPED_SEGMENTS = frozenset({"skills-archived", "evals", "tests", "test_files"})


def _finding(tracked_path: str, message: str) -> RepositoryFinding:
    return RepositoryFinding(CHECK_ID_PROMPT_PRINCIPLES, tracked_path, message)


def _is_scannable(relative_path: str) -> bool:
    if (
        relative_path == _PRINCIPLES_REL
        or not relative_path.endswith((".md", ".py"))
        or not relative_path.startswith(_ALL_SCAN_PREFIXES)
    ):
        return False
    all_parts = relative_path.split("/")
    filename = all_parts[-1]
    return not (
        any(each_part in _ALL_SKIPPED_SEGMENTS for each_part in all_parts)
        or filename.startswith("test_")
        or filename.endswith(("_test.py", ".test.mjs"))
    )


def _references_single_source(text: str) -> bool:
    return any(each_token in text for each_token in _ALL_REFERENCE_TOKENS)


def _scan_file(
    relative_path: str, tracked_path: str, raw_text: str, all_bullets: tuple[str, ...]
) -> list[RepositoryFinding]:
    all_findings: list[RepositoryFinding] = []
    if relative_path in _ALL_REQUIRED_MARKDOWN_FILES and not _references_single_source(raw_text):
        all_findings.append(_finding(tracked_path, "prompt template does not reference _shared/prompt-principles/principles.md"))
    if relative_path in _ALL_REQUIRED_PYTHON_GENERATORS and not any(each_token in raw_text for each_token in _ALL_PYTHON_TOKENS):
        all_findings.append(_finding(tracked_path, "prompt-building script does not load working principles from prompt_principles"))
    normalized_text = " ".join(raw_text.lower().split())
    if any(each_bullet in normalized_text for each_bullet in all_bullets):
        all_findings.append(_finding(tracked_path, "duplicate copy of working principles; load or reference _shared/prompt-principles/principles.md"))
    if not relative_path.startswith("scripts/"):
        all_findings.extend(
            _finding(tracked_path, f"opposite-teaching text ({each_label}) conflicts with working principles")
            for each_label, each_pattern in _ALL_OPPOSITE_PATTERNS
            if each_pattern.search(raw_text)
        )
    return all_findings


def _record_skill(
    relative_path: str,
    raw_text: str,
    all_seen_skills: set[str],
    all_referenced_skills: set[str],
    all_detected_skills: set[str],
) -> None:
    if not (relative_path.startswith(_SKILLS_PREFIX) and relative_path.endswith(".md")):
        return
    skill_name = relative_path.removeprefix(_SKILLS_PREFIX).split("/", 1)[0]
    if skill_name.startswith("_"):
        return
    all_seen_skills.add(skill_name)
    if _references_single_source(raw_text):
        all_referenced_skills.add(skill_name)
    elif _GENERATOR_PATTERN.search(raw_text):
        all_detected_skills.add(skill_name)


def _scan_package_files(
    repository_root: Path, all_package_paths: Sequence[str], all_bullets: tuple[str, ...]
) -> list[RepositoryFinding]:
    all_findings: list[RepositoryFinding] = []
    all_seen_skills: set[str] = set()
    all_referenced_skills: set[str] = set()
    all_detected_skills: set[str] = set()
    for each_tracked in all_package_paths:
        relative = each_tracked.removeprefix(_PACKAGE_PREFIX)
        file_path = repository_root / each_tracked
        if not _is_scannable(relative) or not file_path.is_file():
            continue
        raw_text = file_path.read_text(encoding=UTF8_ENCODING, errors="replace")
        all_findings.extend(_scan_file(relative, each_tracked, raw_text, all_bullets))
        _record_skill(relative, raw_text, all_seen_skills, all_referenced_skills, all_detected_skills)
    all_missing_skills = (all_seen_skills - all_referenced_skills) & (_ALL_REQUIRED_SKILLS | all_detected_skills)
    all_findings.extend(
        _finding(
            f"{_PACKAGE_PREFIX}{_SKILLS_PREFIX}{each_skill}/SKILL.md",
            "prompt-generating skill does not reference _shared/prompt-principles/principles.md",
        )
        for each_skill in all_missing_skills
    )
    return all_findings


def collect_prompt_principles_findings(
    repository_root: Path, all_tracked_paths: Sequence[str]
) -> list[RepositoryFinding]:
    """Report prompt generators lacking single-source principles, duplicates, or opposite prose.

    Args:
        repository_root: Git repository root holding tracked files.
        all_tracked_paths: Repository-relative tracked paths.

    Returns:
        Findings for missing references, duplicate copies, and opposite guidance.
    """
    all_package_paths = [each_path for each_path in all_tracked_paths if each_path.startswith(_PACKAGE_PREFIX)]
    if not all_package_paths:
        return []
    principles_file = repository_root / _PACKAGE_PREFIX / _PRINCIPLES_REL
    if not principles_file.is_file():
        return [_finding(_PACKAGE_PREFIX + _PRINCIPLES_REL, "single-source working principles file is missing or empty")]
    all_bullets = tuple(
        " ".join(each_line.removeprefix(_BULLET_PREFIX).lower().split())
        for each_line in principles_file.read_text(encoding=UTF8_ENCODING).splitlines()
        if each_line.startswith(_BULLET_PREFIX) and len(each_line.strip()) > _MINIMUM_BULLET_LENGTH
    )
    if not all_bullets:
        return [_finding(_PACKAGE_PREFIX + _PRINCIPLES_REL, "single-source working principles file is missing or empty")]
    return _scan_package_files(repository_root, all_package_paths, all_bullets)
