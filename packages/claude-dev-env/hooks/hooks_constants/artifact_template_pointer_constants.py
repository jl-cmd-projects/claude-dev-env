"""Names and pointer text for the artifact_template_pointer PreToolUse hook."""

from __future__ import annotations

from pathlib import Path

__all__ = [
    "ARTIFACT_ACTION_INPUT_KEY",
    "ARTIFACT_QUICKSTART_ACTION",
    "ARTIFACT_TEMPLATE_PATH",
    "ARTIFACT_TOOL_NAME",
    "GUIDE_TOOL_NAME",
    "PACKAGE_ROOT_DIRECTORY",
    "HTML_PLAN_TEMPLATE_README_PATH",
    "POINTER_TEXT_TEMPLATE",
    "SKILL_NAME_INPUT_KEY",
    "SKILL_TOOL_NAME",
    "ALL_ARTIFACT_DESIGN_SKILL_NAMES",
]

ARTIFACT_TOOL_NAME = "Artifact"
ARTIFACT_ACTION_INPUT_KEY = "action"
ARTIFACT_QUICKSTART_ACTION = "quickstart"
GUIDE_TOOL_NAME = "mcp__claude-artifacts__guide"
SKILL_TOOL_NAME = "Skill"
SKILL_NAME_INPUT_KEY = "skill"
ALL_ARTIFACT_DESIGN_SKILL_NAMES = frozenset({"artifact-design"})
PACKAGE_ROOT_DIRECTORY = Path(__file__).resolve().parents[2]
TEMPLATES_DIRECTORY = PACKAGE_ROOT_DIRECTORY / "docs" / "templates"
ARTIFACT_TEMPLATE_PATH = TEMPLATES_DIRECTORY / "artifact-page" / "README.md"
HTML_PLAN_TEMPLATE_README_PATH = TEMPLATES_DIRECTORY / "html-plan" / "README.md"
POINTER_TEXT_TEMPLATE = (
    "Read {path_of_page_readme} first. A page someone watches while work moves: Let it update"
    " itself. A status or progress report, one flow, one comparison or an explainer: Draw it"
    " fresh, unless the person asks for another shape. Questions for a person: decision.html"
    " beside that file. A multi-part plan or evidence: {path_of_plan_readme}."
)
