"""Committed-tree check that every prompt generator carries the single-source working principles."""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path

from policy_lint.config.constants import UTF8_ENCODING

from repository_checks.config.constants import CHECK_ID_PROMPT_PRINCIPLES
from repository_checks.models import RepositoryFinding

_PACKAGE_PREFIX = "packages/claude-dev-env/"
_PRINCIPLES_RELATIVE_PATH = _PACKAGE_PREFIX + "_shared/prompt-principles/principles.md"
_ALL_PRINCIPLES_REFERENCE_TOKENS = (
    "_shared/prompt-principles/principles.md",
    "prompt_principles.py",
    "prompt_principles",
)
_ALL_REQUIRED_MARKDOWN_GENERATOR_DIRS = (
    _PACKAGE_PREFIX + ".agents/skills/handoff",
    _PACKAGE_PREFIX + ".agents/skills/clean-handoff",
    _PACKAGE_PREFIX + ".agents/skills/full-send",
    _PACKAGE_PREFIX + ".agents/skills/correction",
    _PACKAGE_PREFIX + ".agents/skills/e-teamwork",
    _PACKAGE_PREFIX + ".agents/skills/e-swarm",
    _PACKAGE_PREFIX + ".agents/skills/orchestrator",
    _PACKAGE_PREFIX + ".agents/skills/grok-spawn",
    _PACKAGE_PREFIX + ".agents/skills/second-account-workers",
    _PACKAGE_PREFIX + ".agents/skills/cleanup",
    _PACKAGE_PREFIX + ".agents/skills/target-sweep",
    _PACKAGE_PREFIX + ".agents/skills/search-before-acting",
    _PACKAGE_PREFIX + ".agents/skills/issue-tracker",
    _PACKAGE_PREFIX + ".agents/skills/team-advisor",
    _PACKAGE_PREFIX + ".agents/skills/efficient-review",
    _PACKAGE_PREFIX + ".agents/skills/e-code-review",
)
_ALL_REQUIRED_SINGLE_MARKDOWN_FILES = (
    _PACKAGE_PREFIX + ".agents/agents/verifier.md",
    _PACKAGE_PREFIX + "_shared/advisor/reference/warm-up.md",
    _PACKAGE_PREFIX + "_shared/advisor/reference/advisor-block.md",
)
_ALL_REQUIRED_PYTHON_GENERATORS = (
    _PACKAGE_PREFIX + "hooks/blocking/handoff_packet.py",
    _PACKAGE_PREFIX + "hooks/routing/spawn_oversight_hook.py",
    _PACKAGE_PREFIX + "hooks/git-hooks/git_hooks_constants/lean_pass_constants.py",
    _PACKAGE_PREFIX + "hooks/git-hooks/git_hooks_constants/push_review_constants.py",
    _PACKAGE_PREFIX + "scripts/spawn_grok_batch.py",
    _PACKAGE_PREFIX + "scripts/claude_account_worker.py",
    _PACKAGE_PREFIX + ".agents/skills/correction/scripts/correction_task_card.py",
    _PACKAGE_PREFIX + ".agents/skills/e-teamwork/scripts/session_spawn.py",
)
_ALL_PYTHON_PRINCIPLES_TOKENS = ("prompt_principles", "WORKING_PRINCIPLES_BLOCK")
_SKILLS_ROOT_PREFIX = _PACKAGE_PREFIX + ".agents/skills/"
_PROMPT_GENERATOR_DETECTION_PATTERN = re.compile(
    r"\b(?:worker brief|spawn prompt|delegation brief|standalone brief|handoff brief|Give it this prompt)\b",
    re.IGNORECASE,
)
_ALL_OPPOSITE_TEACHING_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("speed-is-settled", re.compile(r"\bspeed is settled\b|principle-speed-is-settled", re.IGNORECASE)),
    (
        "suppress-rules",
        re.compile(r"say that earlier rules exist,?\s+without repeating them", re.IGNORECASE),
    ),
    ("waiver-recommendation", re.compile(r"requesting a [a-z-]+ waiver", re.IGNORECASE)),
    ("stop-at-first-pass", re.compile(r"make the smallest edit that passes", re.IGNORECASE)),
)
_ALL_DUPLICATE_SCAN_PREFIXES = (
    _PACKAGE_PREFIX + ".agents/skills/",
    _PACKAGE_PREFIX + ".agents/agents/",
    _PACKAGE_PREFIX + "hooks/",
    _PACKAGE_PREFIX + "scripts/",
    _PACKAGE_PREFIX + "_shared/",
)
_ALL_OPPOSITE_SCAN_PREFIXES = (
    _PACKAGE_PREFIX + ".agents/skills/",
    _PACKAGE_PREFIX + ".agents/agents/",
    _PACKAGE_PREFIX + "hooks/",
    _PACKAGE_PREFIX + "_shared/",
)
_ALL_SKIPPED_PATH_SEGMENTS = ("skills-archived", "evals", "tests", "test_files")
_WHITESPACE_PATTERN = re.compile(r"\s+")
_BULLET_PREFIX = "- "
_BULLET_PREFIX_LENGTH = len(_BULLET_PREFIX)
_MINIMUM_BULLET_LENGTH = 20


def _normalized(text: str) -> str:
    return _WHITESPACE_PATTERN.sub(" ", text).strip().lower()


def _is_skipped_path(relative_path: str) -> bool:
    all_parts = relative_path.split("/")
    if any(each_part in _ALL_SKIPPED_PATH_SEGMENTS for each_part in all_parts):
        return True
    filename = all_parts[-1]
    return filename.startswith("test_") or filename.endswith(("_test.py", ".test.mjs"))


def _canonical_bullets(repository_root: Path) -> tuple[str, ...]:
    principles_file = repository_root / _PRINCIPLES_RELATIVE_PATH
    if not principles_file.is_file():
        return ()
    text = principles_file.read_text(encoding=UTF8_ENCODING)
    return tuple(
        _normalized(each_line[_BULLET_PREFIX_LENGTH:])
        for each_line in text.splitlines()
        if each_line.startswith(_BULLET_PREFIX) and len(each_line.strip()) > _MINIMUM_BULLET_LENGTH
    )


def _skill_markdown_paths(all_tracked_paths: Sequence[str]) -> dict[str, list[str]]:
    by_skill_dir: dict[str, list[str]] = {}
    for each_path in all_tracked_paths:
        if not each_path.startswith(_SKILLS_ROOT_PREFIX) or not each_path.endswith(".md"):
            continue
        if _is_skipped_path(each_path):
            continue
        skill_name = each_path[len(_SKILLS_ROOT_PREFIX) :].split("/", 1)[0]
        if skill_name.startswith("_"):
            continue
        by_skill_dir.setdefault(_SKILLS_ROOT_PREFIX + skill_name, []).append(each_path)
    return by_skill_dir


def _references_single_source(text: str) -> bool:
    return any(each_token in text for each_token in _ALL_PRINCIPLES_REFERENCE_TOKENS)


def _skill_generator_findings(
    repository_root: Path, all_tracked_paths: Sequence[str]
) -> list[RepositoryFinding]:
    all_findings: list[RepositoryFinding] = []
    required_dirs = set(_ALL_REQUIRED_MARKDOWN_GENERATOR_DIRS)
    for each_skill_dir, each_md_paths in _skill_markdown_paths(all_tracked_paths).items():
        combined = "\n".join(
            (repository_root / each_md).read_text(encoding=UTF8_ENCODING, errors="replace")
            for each_md in each_md_paths
            if (repository_root / each_md).is_file()
        )
        is_generator = each_skill_dir in required_dirs or bool(
            _PROMPT_GENERATOR_DETECTION_PATTERN.search(combined)
        )
        if is_generator and not _references_single_source(combined):
            all_findings.append(
                RepositoryFinding(
                    CHECK_ID_PROMPT_PRINCIPLES,
                    f"{each_skill_dir}/SKILL.md",
                    "prompt-generating skill does not reference _shared/prompt-principles/principles.md",
                )
            )
    return all_findings


def _required_file_findings(
    repository_root: Path, all_tracked_paths_set: set[str]
) -> list[RepositoryFinding]:
    all_findings: list[RepositoryFinding] = []
    for each_md_file in _ALL_REQUIRED_SINGLE_MARKDOWN_FILES:
        if each_md_file not in all_tracked_paths_set:
            continue
        file_text = (repository_root / each_md_file).read_text(encoding=UTF8_ENCODING, errors="replace")
        if not _references_single_source(file_text):
            all_findings.append(
                RepositoryFinding(
                    CHECK_ID_PROMPT_PRINCIPLES,
                    each_md_file,
                    "prompt template does not reference _shared/prompt-principles/principles.md",
                )
            )
    for each_py_file in _ALL_REQUIRED_PYTHON_GENERATORS:
        if each_py_file not in all_tracked_paths_set:
            continue
        file_text = (repository_root / each_py_file).read_text(encoding=UTF8_ENCODING, errors="replace")
        if not any(each_token in file_text for each_token in _ALL_PYTHON_PRINCIPLES_TOKENS):
            all_findings.append(
                RepositoryFinding(
                    CHECK_ID_PROMPT_PRINCIPLES,
                    each_py_file,
                    "prompt-building script does not load working principles from prompt_principles",
                )
            )
    return all_findings


def _one_file_content_findings(
    relative_path: str, raw_text: str, all_bullets: tuple[str, ...]
) -> list[RepositoryFinding]:
    all_findings: list[RepositoryFinding] = []
    if relative_path.startswith(_ALL_DUPLICATE_SCAN_PREFIXES):
        normalized_text = _normalized(raw_text)
        if any(each_bullet in normalized_text for each_bullet in all_bullets):
            all_findings.append(
                RepositoryFinding(
                    CHECK_ID_PROMPT_PRINCIPLES,
                    relative_path,
                    "duplicate copy of working principles; load or reference _shared/prompt-principles/principles.md",
                )
            )
    if relative_path.startswith(_ALL_OPPOSITE_SCAN_PREFIXES):
        all_findings.extend(
            RepositoryFinding(
                CHECK_ID_PROMPT_PRINCIPLES,
                relative_path,
                f"opposite-teaching text ({each_label}) conflicts with working principles",
            )
            for each_label, each_pattern in _ALL_OPPOSITE_TEACHING_PATTERNS
            if each_pattern.search(raw_text)
        )
    return all_findings


def _content_scan_findings(
    repository_root: Path, all_tracked_paths: Sequence[str], all_bullets: tuple[str, ...]
) -> list[RepositoryFinding]:
    all_findings: list[RepositoryFinding] = []
    for each_path in all_tracked_paths:
        if each_path == _PRINCIPLES_RELATIVE_PATH or _is_skipped_path(each_path):
            continue
        if not each_path.endswith((".md", ".py")):
            continue
        file_path = repository_root / each_path
        if not file_path.is_file():
            continue
        raw_text = file_path.read_text(encoding=UTF8_ENCODING, errors="replace")
        all_findings.extend(_one_file_content_findings(each_path, raw_text, all_bullets))
    return all_findings


def collect_prompt_principles_findings(
    repository_root: Path, all_tracked_paths: Sequence[str]
) -> list[RepositoryFinding]:
    """Report prompt generators lacking the single-source principles, duplicate copies, or opposite prose.

    Args:
        repository_root: Git repository root holding tracked files.
        all_tracked_paths: Repository-relative tracked paths.

    Returns:
        Findings for missing references, duplicate copies, and opposite guidance.
    """
    if not any(each_path.startswith(_PACKAGE_PREFIX) for each_path in all_tracked_paths):
        return []
    all_bullets = _canonical_bullets(repository_root)
    if not all_bullets:
        return [
            RepositoryFinding(
                CHECK_ID_PROMPT_PRINCIPLES,
                _PRINCIPLES_RELATIVE_PATH,
                "single-source working principles file is missing or empty",
            )
        ]
    return [
        *_skill_generator_findings(repository_root, all_tracked_paths),
        *_required_file_findings(repository_root, set(all_tracked_paths)),
        *_content_scan_findings(repository_root, all_tracked_paths, all_bullets),
    ]
