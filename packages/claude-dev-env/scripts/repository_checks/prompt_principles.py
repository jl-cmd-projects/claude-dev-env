"""Committed-tree check that every prompt generator carries single-source working principles."""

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
_ALL_SKIPPED_SEGMENTS = frozenset({"skills-archived", "evals", "tests", "test_files"})
_ALL_REQUIRED_SKILLS = frozenset(
    "handoff clean-handoff full-send correction e-teamwork e-swarm orchestrator grok-spawn "
    "second-account-workers cleanup target-sweep search-before-acting issue-tracker "
    "team-advisor efficient-review e-code-review".split()
)
_ALL_REQUIRED_FILES = frozenset(
    ".agents/agents/verifier.md _shared/advisor/reference/warm-up.md "
    "_shared/advisor/reference/advisor-block.md hooks/blocking/handoff_packet.py "
    "hooks/routing/spawn_oversight_hook.py hooks/git-hooks/git_hooks_constants/lean_pass_constants.py "
    "hooks/git-hooks/git_hooks_constants/push_review_constants.py scripts/spawn_grok_batch.py "
    "scripts/claude_account_worker.py .agents/skills/correction/scripts/correction_task_card.py "
    ".agents/skills/e-teamwork/scripts/session_spawn.py".split()
)
_GENERATOR_PATTERN = re.compile(
    r"\b(?:worker brief|spawn prompt|delegation brief|standalone brief|handoff brief|Give it this prompt)\b",
    re.IGNORECASE,
)
_OPPOSITE_PATTERN = re.compile(
    r"(?P<speed_is_settled>\bspeed is settled\b|principle-speed-is-settled)"
    r"|(?P<suppress_rules>say that earlier rules exist,?\s+without repeating them)"
    r"|(?P<waiver_recommendation>requesting a [a-z-]+ waiver)"
    r"|(?P<stop_at_first_pass>make the smallest edit that passes)",
    re.IGNORECASE,
)


def _is_scannable(relative_path: str) -> bool:
    if relative_path == _PRINCIPLES_REL or not relative_path.endswith((".md", ".py")) or not relative_path.startswith(_ALL_SCAN_PREFIXES):
        return False
    all_parts = relative_path.split("/")
    return not (_ALL_SKIPPED_SEGMENTS.intersection(all_parts) or all_parts[-1].startswith("test_") or all_parts[-1].endswith(("_test.py", ".test.mjs")))


def _scan_file(relative_path: str, tracked_path: str, raw_text: str, duplicate_pattern: re.Pattern[str]) -> list[RepositoryFinding]:
    all_findings: list[RepositoryFinding] = []
    is_python = relative_path.endswith(".py")
    if relative_path in _ALL_REQUIRED_FILES and is_python and "prompt_principles" not in raw_text and "WORKING_PRINCIPLES_BLOCK" not in raw_text:
        all_findings.append(RepositoryFinding(CHECK_ID_PROMPT_PRINCIPLES, tracked_path, "prompt-building script does not load working principles from prompt_principles"))
    elif relative_path in _ALL_REQUIRED_FILES and not is_python and _PRINCIPLES_REL not in raw_text and "prompt_principles" not in raw_text:
        all_findings.append(RepositoryFinding(CHECK_ID_PROMPT_PRINCIPLES, tracked_path, "prompt template does not reference _shared/prompt-principles/principles.md"))
    if duplicate_pattern.search(raw_text):
        all_findings.append(RepositoryFinding(CHECK_ID_PROMPT_PRINCIPLES, tracked_path, "duplicate copy of working principles; load or reference _shared/prompt-principles/principles.md"))
    if not relative_path.startswith("scripts/"):
        all_findings.extend(
            RepositoryFinding(CHECK_ID_PROMPT_PRINCIPLES, tracked_path, f"opposite-teaching text ({each_label}) conflicts with working principles")
            for each_label in dict.fromkeys(each_match.lastgroup.replace("_", "-") for each_match in _OPPOSITE_PATTERN.finditer(raw_text) if each_match.lastgroup)
        )
    return all_findings


def _record_skill(relative_path: str, raw_text: str, all_seen: set[str], all_referenced: set[str], all_detected: set[str]) -> None:
    if not (relative_path.startswith(_SKILLS_PREFIX) and relative_path.endswith(".md")):
        return
    skill_name = relative_path.removeprefix(_SKILLS_PREFIX).split("/", 1)[0]
    if skill_name.startswith("_"):
        return
    all_seen.add(skill_name)
    if _PRINCIPLES_REL in raw_text or "prompt_principles" in raw_text:
        all_referenced.add(skill_name)
    elif _GENERATOR_PATTERN.search(raw_text):
        all_detected.add(skill_name)


def _scan_package_files(repository_root: Path, all_package_paths: Sequence[str], duplicate_pattern: re.Pattern[str]) -> list[RepositoryFinding]:
    all_findings: list[RepositoryFinding] = []
    all_seen, all_referenced, all_detected = set[str](), set[str](), set[str]()
    for each_tracked in all_package_paths:
        relative = each_tracked.removeprefix(_PACKAGE_PREFIX)
        file_path = repository_root / each_tracked
        if not _is_scannable(relative) or not file_path.is_file():
            continue
        raw_text = file_path.read_text(encoding=UTF8_ENCODING, errors="replace")
        all_findings.extend(_scan_file(relative, each_tracked, raw_text, duplicate_pattern))
        _record_skill(relative, raw_text, all_seen, all_referenced, all_detected)
    all_findings.extend(
        RepositoryFinding(CHECK_ID_PROMPT_PRINCIPLES, f"{_PACKAGE_PREFIX}{_SKILLS_PREFIX}{each_skill}/SKILL.md", "prompt-generating skill does not reference _shared/prompt-principles/principles.md")
        for each_skill in (all_seen - all_referenced) & (_ALL_REQUIRED_SKILLS | all_detected)
    )
    return all_findings


def collect_prompt_principles_findings(repository_root: Path, all_tracked_paths: Sequence[str]) -> list[RepositoryFinding]:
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
    all_bullets = (
        tuple(each_line.removeprefix(_BULLET_PREFIX).strip() for each_line in principles_file.read_text(encoding=UTF8_ENCODING).splitlines() if each_line.startswith(_BULLET_PREFIX) and len(each_line.strip()) > _MINIMUM_BULLET_LENGTH)
        if principles_file.is_file()
        else ()
    )
    if not all_bullets:
        return [RepositoryFinding(CHECK_ID_PROMPT_PRINCIPLES, _PACKAGE_PREFIX + _PRINCIPLES_REL, "single-source working principles file is missing or empty")]
    duplicate_pattern = re.compile("|".join(r"\s+".join(re.escape(each_word) for each_word in each_bullet.split()) for each_bullet in all_bullets), re.IGNORECASE)
    return _scan_package_files(repository_root, all_package_paths, duplicate_pattern)
