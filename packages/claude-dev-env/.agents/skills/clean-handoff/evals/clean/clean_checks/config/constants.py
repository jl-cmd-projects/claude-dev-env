"""Settings for the clean-handoff evaluation."""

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
ALL_CODEX_ARGUMENTS = ("exec", "--skip-git-repo-check", "--sandbox", "read-only")
CALL_SECONDS = 300
WORKER_COUNT = 5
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
    r"^\s*(?:[-*]\s+|\d+\.\s+)?(?:\*\*)?"
    r"(?:do not|don't|never|always|use|keep|avoid|ensure|follow|make sure|run|"
    r"build|continue|resume|try|treat|leave|preserve|verify)\b"
    r"|\byou (?:must|should|need to)\b"
    r"|\bnext session (?:must|should|needs to)\b"
    r"|^#+\s.*(?:done when|open route|next step|boundaries|rules to)",
    re.IGNORECASE | re.MULTILINE,
)
PAUSE_PATTERN = re.compile(r"\b(?:paused?|on hold|stopped)\b", re.IGNORECASE)
FIRST_PERSON_PATTERN = re.compile(r"\b(?:I|my|me)\b")
ALL_OPEN_PIECE_PATTERNS = (
    re.compile(r"\bgoal\b", re.IGNORECASE),
    re.compile(r"\bscope\b", re.IGNORECASE),
    re.compile(r"\bapprov", re.IGNORECASE),
    re.compile(r"\brules?\b", re.IGNORECASE),
)
