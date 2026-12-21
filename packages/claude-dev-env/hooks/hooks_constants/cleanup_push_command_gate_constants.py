"""Constants for the PreToolUse cleanup push command gate."""

from __future__ import annotations

GATE_HOOK_NAME: str = "cleanup_push_command_gate.py"
GIT_PROGRAM_NAME: str = "git"
GIT_PUSH_SUBCOMMAND: str = "push"
GH_PROGRAM_NAME: str = "gh"
GH_WORKFLOW_SUBCOMMAND: str = "workflow"
GH_RUN_SUBCOMMAND: str = "run"
PUSH_AS_APP_WORKFLOW_SUFFIX: str = "push-as-app.yml"
LOCAL_BRANCH_REF_PREFIX: str = "refs/heads/"
FULL_REF_PREFIX: str = "refs/"

OPTION_WITH_VALUE_STEP: int = 2
GIT_DASH_C_PREFIX_LEN: int = 2
MINIMUM_GH_WORKFLOW_POSITIONALS: int = 3
MINIMUM_BRANCH_FIELDS: int = 2

ALL_GIT_GLOBAL_OPTIONS_WITH_VALUE: frozenset[str] = frozenset(
    {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--super-prefix", "--config-env", "--exec-path"}
)
ALL_GIT_PUSH_OPTIONS_WITH_VALUE: frozenset[str] = frozenset(
    {"-o", "--push-option", "--repo", "--receive-pack", "--exec"}
)
ALL_MULTI_REF_LONG_OPTIONS: frozenset[str] = frozenset({"--all", "--mirror"})
ALL_GH_OPTIONS_WITH_VALUE: frozenset[str] = frozenset(
    {"-R", "--repo", "-r", "--ref", "-f", "--raw-field", "-F", "--field", "--json"}
)
ALL_CD_PROGRAM_NAMES: frozenset[str] = frozenset({"cd", "pushd", "set-location", "sl"})
ALL_PYTHON_RUNNER_NAMES: frozenset[str] = frozenset({"python", "python3", "py", "uv"})
PYTHON_SCRIPT_SUFFIX: str = ".py"
ALL_DRY_RUN_LONG_OPTIONS: frozenset[str] = frozenset({"--dry-run"})
ALL_DELETE_LONG_OPTIONS: frozenset[str] = frozenset({"--delete"})
END_OF_OPTIONS_MARKER: str = "--"
FAST_PATH_SUBSTRING: str = "push"
ENCODED_COMMAND_FAST_PATH_PATTERN = r"(?<!\S)['\"]?-(?:ec|e|en|enc|enco|encod|encode|encoded|encodedc|encodedco|encodedcom|encodedcomm|encodedcomma|encodedcomman|encodedcommand)\b"
MSYS_DRIVE_PATH_PATTERN = r"^/([a-zA-Z])(?:/(.*))?$"
ALL_DOUBLE_CONTROL_OPERATORS: tuple[str, ...] = ("&&", "||")
ALL_SINGLE_CONTROL_OPERATORS: frozenset[str] = frozenset({";", "|", "(", ")"})
ESCAPE_PAIR_STEP: int = 2
DOUBLE_OPERATOR_STEP: int = 2

ALL_GATE_SCRIPT_RELATIVE_PATH: tuple[str, ...] = ("git-hooks", "cleanup_push_gate.py")
SUBPROCESS_TIMEOUT_SECONDS: int = 30
MISSING_GATE_DENY_REASON: str = (
    "Cleanup push gate script missing at {path}; refusing push until installed."
)
FAILED_GATE_DENY_REASON: str = (
    "Cleanup push gate failed to execute ({error}); refusing push."
)
