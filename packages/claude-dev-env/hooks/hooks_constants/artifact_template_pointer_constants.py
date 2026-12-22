"""Names and pointer text for the artifact_template_pointer PreToolUse hook."""

from __future__ import annotations

from pathlib import Path

__all__ = [
    "ARTIFACT_ACTION_INPUT_KEY",
    "ARTIFACT_QUICKSTART_ACTION",
    "ARTIFACT_TEMPLATE_PATH",
    "ARTIFACT_TOOL_NAME",
    "PACKAGE_ROOT_DIRECTORY",
    "DIAGRAM_TEMPLATE_PATH",
    "HTML_PLAN_TEMPLATE_README_PATH",
    "POINTER_TEXT_TEMPLATE",
    "SKILL_NAME_INPUT_KEY",
    "SKILL_TOOL_NAME",
    "ALL_ARTIFACT_DESIGN_SKILL_NAMES",
]

ARTIFACT_TOOL_NAME = "Artifact"
ARTIFACT_ACTION_INPUT_KEY = "action"
ARTIFACT_QUICKSTART_ACTION = "quickstart"
SKILL_TOOL_NAME = "Skill"
SKILL_NAME_INPUT_KEY = "skill"
ALL_ARTIFACT_DESIGN_SKILL_NAMES = frozenset({"artifact-design"})
PACKAGE_ROOT_DIRECTORY = Path(__file__).resolve().parents[2]
TEMPLATES_DIRECTORY = PACKAGE_ROOT_DIRECTORY / "docs" / "templates"
ARTIFACT_TEMPLATE_PATH = TEMPLATES_DIRECTORY / "artifact-page" / "README.md"
HTML_PLAN_TEMPLATE_README_PATH = TEMPLATES_DIRECTORY / "html-plan" / "README.md"
DIAGRAM_TEMPLATE_PATH = TEMPLATES_DIRECTORY / "artifact-page" / "diagram.html"
POINTER_TEXT_TEMPLATE = (
    "Start from a template. A status or progress report, multi-part ones included, one"
    " flow or one comparison: {path_of_diagram}, unless the person asks for another shape. Questions for a"
    " person: decision.html beside it. A multi-part plan or evidence:"
    " {path_of_plan_readme}. Anything else, and how to fill each: {path_of_page_readme}."
)
