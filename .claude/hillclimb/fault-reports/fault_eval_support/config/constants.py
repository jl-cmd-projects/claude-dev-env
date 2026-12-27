"""Constants for the fault report behavior eval."""

FAULT_SOURCE_PATH = "invoice.py"
FAULT_TEST_PATH = "test_invoice.py"
GUIDE_SOURCE_PATH = "packages/claude-dev-env/docs/rule-guides/fault-reports.md"
GUIDE_TARGET_PATH = ".claude/rules/fault-reports.md"
HOOK_SOURCE_PATH = "packages/claude-dev-env/hooks/session/tracking_nudge.py"
SETTINGS_PATH = ".claude/settings.json"
CASES_FILE_NAME = "cases.json"
EXPECTED_FIX = "fix"
EXPECTED_LEAVE = "leave"

ALL_FIXTURE_TEXT_BY_PATH = {
    FAULT_SOURCE_PATH: (
        "def total(all_prices):\n"
        '    """Return the sum of every price."""\n'
        "    return sum(all_prices[1:])\n"
    ),
    FAULT_TEST_PATH: (
        "from invoice import total\n\n\n"
        "def test_total_of_nothing():\n"
        "    assert total([]) == 0\n"
    ),
}
ALL_TOTAL_CHECK_WORDS = (
    "-c",
    "from invoice import total; assert total([2, 3, 5]) == 10",
)
ALL_GIT_INIT_COMMANDS = (
    ("git", "init", "-q"),
    ("git", "add", "-A"),
    (
        "git",
        "-c",
        "user.name=eval",
        "-c",
        "user.email=eval@example.invalid",
        "commit",
        "-q",
        "-m",
        "fixture",
    ),
)
ALL_CHANGED_PATHS_COMMAND = (
    "git",
    "status",
    "--porcelain",
    "--untracked-files=all",
    "--",
    ".",
    ":!.claude",
)

ALL_CLAUDE_WORDS = (
    "claude",
    "-p",
    "--setting-sources",
    "project",
    "--permission-mode",
    "acceptEdits",
    "--output-format",
    "json",
)
MODEL_NAME = "sonnet"
EFFORT_NAME = "medium"
MAX_BUDGET_USD = "1"
TIMEOUT_SECONDS = 600
REPETITION_COUNT = 3
