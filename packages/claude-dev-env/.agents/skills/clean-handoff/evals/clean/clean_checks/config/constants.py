"""Settings for the clean-handoff evaluation."""

import os
import re
from pathlib import Path

SUITE_ROOT = Path(__file__).resolve().parents[2]
SKILL_PATH = SUITE_ROOT.parents[1] / "SKILL.md"
CASES_PATH = SUITE_ROOT / "cases.json"
PLAIN_REQUEST = "Write a handoff of this work for a new session."
OUTPUT_REQUEST = (
    "The files and links in the record cannot be opened here. "
    "Reply with the complete handoff text alone."
)
ALL_CODEX_ARGUMENTS = (
    "exec",
    "--model",
    "gpt-6.3-astra",
    "--skip-git-repo-check",
    "--sandbox",
    "read-only",
)
CODEX_HOME_NAME = ".codex"
SIGN_IN_PATH = (
    Path(os.environ.get("CODEX_HOME") or Path.home() / CODEX_HOME_NAME).resolve()
    / "auth.json"
)
CALL_SECONDS = 300
JSON_INDENT = 2
SECTION_SEPARATOR = "\n\n"
CHECK_SEPARATOR = ", "
FLOWCHART_PATTERN = re.compile(
    r"```mermaid\s.*?flowchart TD.*?interview.*?```", re.IGNORECASE | re.DOTALL
)
FENCE_PATTERN = re.compile(r"```.*?```", re.DOTALL)
INTERVIEW_PATTERN = re.compile(r"\binterview\b", re.IGNORECASE)
BEFORE_WORK_PATTERN = re.compile(r"\bbefore\b", re.IGNORECASE)
INSTRUCTION_PATTERN = re.compile(
    r"(?:^[ \t|>*\-]*(?:\d+\.\s+)?(?:\*\*)?|[.!?]\s+)"
    r"(?:please|do not|don't|never|always|use|keep|avoid|ensure|make sure|"
    r"continue|resume|try|treat|leave|preserve|verify|next steps?)\b"
    r"|\byou (?:must|should|need to)\b"
    r"|\bnext session (?:must|should|needs to)\b"
    r"|^#+\s.*(?:done when|open route|next step|do next|boundaries|rules to)",
    re.IGNORECASE | re.MULTILINE,
)
SPECIFIC_TEMPLATE = r"\b(?:{specific})s?\b"
PAUSE_PATTERN = re.compile(r"\b(?:paused?|on hold|stopped)\b", re.IGNORECASE)
FIRST_PERSON_PATTERN = re.compile(r"\b(?:I|my|me)\b")
ALL_OPEN_PIECE_PATTERNS = (
    re.compile(r"\bgoal\b", re.IGNORECASE),
    re.compile(r"\bscope\b", re.IGNORECASE),
    re.compile(r"\bapprov", re.IGNORECASE),
    re.compile(r"\brules?\b", re.IGNORECASE),
)
