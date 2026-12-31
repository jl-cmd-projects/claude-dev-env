"""Constants for cross-harness skill invocation and Antigravity manifest checks."""

from __future__ import annotations

import re

CODEX_POLICY_CONTENT = "policy:\n  allow_implicit_invocation: false\n"
ALL_CODEX_POLICY_RELATIVE_PARTS = ("agents", "openai.yaml")
CODEX_POLICY_RELATIVE_PATH = "agents/openai.yaml"
SKILL_MANIFEST_NAME = "SKILL.md"
FRONTMATTER_FENCE = "---"
PACKAGE_ROOT_SEGMENT = "packages"
CDE_PACKAGE_SEGMENT = "claude-dev-env"
AGENTS_SEGMENT = ".agents"
SKILLS_SEGMENT = "skills"
CDE_SKILL_MIN_PARTS = 6
CDE_SKILL_NAME_INDEX = 4
PACKAGE_SKILL_MIN_PARTS = 5
PACKAGE_SKILL_NAME_INDEX = 3
PACKAGE_SKILL_DIR_INDEX = 2
ALL_EXCLUDED_SKILL_SEGMENTS: frozenset[str] = frozenset(
    {"skills-archived", "tests", "fixtures"}
)
ALL_EXCLUDED_SOURCE_SEGMENTS: frozenset[str] = frozenset(
    {"skills-archived", "tests", "fixtures", "__tests__"}
)
ALL_ALLOWED_ANTIGRAVITY_WRITER_PATHS: frozenset[str] = frozenset(
    {
        "packages/claude-dev-env/bin/skill-invocation-policy.mjs",
    }
)
EXCLUDED_SOURCE_PREFIX = "packages/claude-dev-env/scripts/repository_checks/"
ALL_SCANNED_SOURCE_SUFFIXES: frozenset[str] = frozenset(
    {".js", ".mjs", ".cjs", ".ts", ".tsx", ".py", ".ps1", ".sh"}
)
ALL_TEST_FILE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^test_.*\.py$"),
    re.compile(r".*_test\.py$"),
    re.compile(r".*\.(?:test|spec)\.[cm]?[jt]sx?$"),
    re.compile(r".*\.Tests\.ps1$", re.IGNORECASE),
)
MODEL_INVOCATION_OFF_PATTERN = re.compile(r"^disable-model-invocation:\s*true\s*$")
ALLOW_IMPLICIT_INVOCATION_OFF_PATTERN = re.compile(
    r"^\s*allow_implicit_invocation\s*:\s*false\s*$", re.MULTILINE
)
ANTIGRAVITY_TARGET_WORD = "skills"
ANTIGRAVITY_TARGET_PATTERN = re.compile(
    r"(?:\.gemini[/\\]+config[/\\]+skills|['\"]\.gemini['\"]\s*,\s*['\"]config['\"]\s*,\s*['\"]skills['\"]"
    r"|\bantigravitySkillsInstallDirectory\b|\bANTIGRAVITY_SKILLS_(?:INSTALL_)?DIRECTORY\b"
    r"|\bskills\.json\b|\bANTIGRAVITY_SKILLS_MANIFEST_FILE_NAME\b)",
    re.IGNORECASE,
)
DIRECT_WRITE_OR_LINK_PATTERN = re.compile(
    r"(?:\bsymlinkSync\b|\bsymlink\s*\(|\bos\.symlink\b|\bsymlink_to\s*\(|\bmklink\b|\bNew-Item\b"
    r"|\bwriteFileSync\b|\bwriteFileAtomically\b|\bwriteFile\s*\(|\bwrite_text\s*\(|\bwrite_bytes\s*\("
    r"|\bcpSync\b|\bcopyFileSync\b|\bcopyFile\s*\(|\brenameSync\b|\brename\s*\(|\bshutil\.copy\w*\b"
    r"|\bCopy-Item\b|\bSet-Content\b|\bOut-File\b"
    r"|\bopen\s*\([^)]*(?:['\"][wa+]|mode\s*=\s*['\"][wa+]))"
)
LINE_COMMENT_PATTERN = re.compile(r"^\s*(?://|#)")
STATEMENT_WINDOW_LINES = 6
CRLF_NEWLINE = "\r\n"
CR_NEWLINE = "\r"
LF_NEWLINE = "\n"
MISSING_CODEX_POLICY_MESSAGE = (
    "SKILL.md sets disable-model-invocation: true; "
    "add agents/openai.yaml with exact 'policy:\\n  allow_implicit_invocation: false\\n'"
)
REVERSE_DRIFT_MESSAGE = (
    "agents/openai.yaml sets allow_implicit_invocation: false; "
    "add 'disable-model-invocation: true' to SKILL.md frontmatter"
)
DIRECT_ANTIGRAVITY_WRITE_MESSAGE = (
    "direct link or write targeting Antigravity skills or skills.json; "
    "route through packages/claude-dev-env/bin/skill-invocation-policy.mjs"
)
