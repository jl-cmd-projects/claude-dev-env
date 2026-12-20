"""Constants for ``start_context_projection.py``."""

from __future__ import annotations

START_CONTEXT_CHARACTER_CEILING = 20_000
UTF8_ENCODING = "utf-8"
BYTE_ORDER_MARK = "\ufeff"
FRONTMATTER_FENCE = "---"
LINE_SEPARATOR = "\n"
SKILL_MANIFEST_FILE_NAME = "SKILL.md"
AGENT_INSTRUCTIONS_FILE_NAME = "AGENTS.md"
SESSION_AGENT_FILE_NAME = "dev-env-session.md"
ALL_SKILLS_DIRECTORY_PARTS: tuple[str, ...] = (".agents", "skills")
ALL_AGENTS_DIRECTORY_PARTS: tuple[str, ...] = (".agents", "agents")
RULES_DIRECTORY_NAME = "rules"
MARKDOWN_GLOB = "*.md"
NAME_KEY = "name"
DESCRIPTION_KEY = "description"
PATHS_KEY = "paths"
MODEL_INVOCATION_OFF_KEY = "disable-model-invocation"
TRUE_TEXT = "true"
ALL_BLOCK_SCALAR_MARKERS: tuple[str, ...] = (">", ">-", "|", "|-")
ALL_QUOTE_CHARACTERS = "\"'"
LISTING_LINE_TEMPLATE = "- {name}: {description}"
SYSTEM_PROMPT_BLOCK = "system prompt"
INSTRUCTION_FILES_BLOCK = "always-loaded instruction files"
SKILL_LISTING_BLOCK = "skill listing lines"
AGENT_LISTING_BLOCK = "agent listing lines"
TOTAL_LINE_TEMPLATE = "start context projection {total} characters; ceiling {ceiling}"
MISSING_SESSION_AGENT_TEMPLATE = (
    "the session agent file {path} is missing, so the system prompt block cannot be measured"
)
BLOCK_LINE_TEMPLATE = "{block}\t{characters}"
OVER_CEILING_TEMPLATE = (
    "the projection is {excess} characters over the ceiling. Move the new text behind a"
    " `paths:` rule, the `disable-model-invocation` key, or a reference file the skill reads"
    " on demand, or raise START_CONTEXT_CHARACTER_CEILING in"
    " dev_env_scripts_constants/start_context_projection_constants.py with the reason in"
    " the pull request."
)
CHECK_FLAG = "--check"
CHECK_HELP = "Exit 1 when the projection is over the ceiling."
PACKAGE_ROOT_FLAG = "--package-root"
PACKAGE_ROOT_HELP = "The claude-dev-env package folder to measure."
COMMAND_DESCRIPTION = (
    "Measure the start context the claude-dev-env package projects into every session."
)
SUCCESS_EXIT_CODE = 0
FAILURE_EXIT_CODE = 1
