"""Assemble the prompt that hands one session record and the skill to a model."""

import re
from pathlib import Path

from handoff_checks.config.constants import (
    FRONTMATTER_FENCE,
    FRONTMATTER_PART_COUNT,
    NEWLINE,
    PROMPT_END,
    PROMPT_FILE_CLOSE,
    PROMPT_FILE_OPEN_TEMPLATE,
    PROMPT_RECORD_CLOSE,
    PROMPT_RECORD_OPEN,
    PROMPT_RECORD_START,
    PROMPT_SKILL_CLOSE,
    PROMPT_SKILL_OPEN,
    PROMPT_SKILL_START,
    SKILL_LINK_PATTERN,
)
from handoff_checks.grading import EvaluationRunFatal


def skill_with_linked_files(skill_path: Path) -> str:
    """Read a skill and append each file it links, as a session would read it.

    ::

        SKILL.md links (reference/structure.md)
        -> SKILL.md text
           <skill_file path="reference/structure.md">
           ...text of that file...
           </skill_file>

    The model under test has no tools, so the linked text travels in the
    prompt. A skill with no such link comes back unchanged.

    Args:
        skill_path: Path of the SKILL.md file under test.

    Returns:
        The skill text, followed by one block per linked Markdown file.

    Raises:
        EvaluationRunFatal: The skill links a file that does not exist.
    """
    skill_text = skill_path.read_text(encoding="utf-8")
    all_file_blocks: list[str] = []
    for each_relative_path in dict.fromkeys(re.findall(SKILL_LINK_PATTERN, skill_text)):
        linked_path = skill_path.parent / each_relative_path
        if not linked_path.is_file():
            raise EvaluationRunFatal(f"linked skill file missing: {each_relative_path}")
        all_file_blocks.extend(
            [
                PROMPT_FILE_OPEN_TEMPLATE.format(path=each_relative_path),
                linked_path.read_text(encoding="utf-8").strip(),
                PROMPT_FILE_CLOSE,
            ]
        )
    if not all_file_blocks:
        return skill_text
    return NEWLINE.join([skill_text.rstrip(), *all_file_blocks]) + NEWLINE


def skill_body(skill_text: str) -> str:
    """Drop the YAML frontmatter, as a skill load does.

    Args:
        skill_text: Full text of a SKILL.md file.

    Returns:
        The instructions that follow the frontmatter.
    """
    all_parts = skill_text.split(FRONTMATTER_FENCE, FRONTMATTER_PART_COUNT - 1)
    if (
        skill_text.startswith(FRONTMATTER_FENCE)
        and len(all_parts) == FRONTMATTER_PART_COUNT
    ):
        return all_parts[-1].strip()
    return skill_text.strip()


def prompt(each_case: dict, skill_text: str) -> str:
    """Supply the session record and the skill, with controller labels left out.

    Args:
        each_case: Case containing the session record.
        skill_text: Full text of the handoff skill under test.

    Returns:
        Task prompt for one fresh model call.
    """
    return NEWLINE.join(
        [
            PROMPT_RECORD_START,
            PROMPT_RECORD_OPEN,
            each_case["session_record"],
            PROMPT_RECORD_CLOSE,
            PROMPT_SKILL_START,
            PROMPT_SKILL_OPEN,
            skill_body(skill_text),
            PROMPT_SKILL_CLOSE,
            PROMPT_END,
        ]
    )
