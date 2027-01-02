import re

INCOMPLETE_EXIT_CODE = 3
INVALID_INPUT_EXIT_CODE = 2
GIT_EXECUTABLE = "git"
UTF8_ENCODING = "utf-8"
PATH_SEPARATOR = "/"
ARCHIVED_SKILLS_DIRECTORY_NAME = "skill-archive"
ARCHIVED_HOOKS_DIRECTORY_NAME = "hooks-archived"
ARCHIVED_AUDIT_RUBRICS_DIRECTORY_NAME = "audit-rubrics-archived"
NUL_BYTE = b"\0"
ALL_GIT_ROOT_ARGUMENTS = ("rev-parse", "--show-toplevel")
ALL_GIT_HEAD_ARGUMENTS = ("rev-parse", "--verify", "HEAD")
ALL_UNBORN_HEAD_ERROR_FRAGMENTS = ("needed a single revision",)
GIT_MERGE_BASE_ARGUMENT = "merge-base"
GIT_HEAD_REFERENCE = "HEAD"
GIT_INDEX_REFERENCE_PREFIX = ""
GIT_ENVIRONMENT_VARIABLE_PREFIX = "GIT_"
GIT_INDEX_ENVIRONMENT_VARIABLE = "GIT_INDEX_FILE"
ALL_GIT_BLOB_ARGUMENTS = ("cat-file", "--batch", "-z")
GIT_BATCH_BLOB_HEADER_PATTERN = re.compile(rb"[0-9a-f]+ blob (\d+)\n")
GIT_DIFF_ARGUMENT = "diff"
GIT_CACHED_FLAG = "--cached"
GIT_NAME_STATUS_FLAG = "--name-status"
GIT_FIND_RENAMES_FLAG = "--find-renames"
GIT_ZERO_TERMINATED_FLAG = "-z"
GIT_DIRECTORY_NAME = ".git"
GIT_FILES_ARGUMENT = "ls-files"
GIT_SEPARATOR = "--"
ALL_GIT_CALLER_FILES_ARGUMENTS = (
    GIT_FILES_ARGUMENT,
    GIT_CACHED_FLAG,
    "--others",
    "--exclude-standard",
    GIT_ZERO_TERMINATED_FLAG,
)
ALL_DIFF_CHANGED_TAGS = frozenset({"replace", "insert"})
NEW_DOCUMENT_ORIGIN_LINE = 1
RENAME_PATH_COUNT = 2
PYTHON_SUFFIX = ".py"
ALL_FORK_START_METHODS_BY_PLATFORM = {"linux": "fork"}
ALL_CODE_SUFFIXES = frozenset({".py", ".js", ".jsx", ".ts", ".tsx", ".mjs"})
ALL_MARKDOWN_SUFFIXES = frozenset({".md", ".mdx"})
ALL_GENERATED_DOCUMENT_NAMES = frozenset({"changelog.md"})
ALL_STORED_PROMPT_SEGMENTS = (
    "/.agents/",
    "/commands/",
    "/rules/",
    "/system-prompts/",
)
ALL_HOOK_REGISTRATION_KEYS = frozenset({"command", "path", "script", "entrypoint"})
ALL_DECISION_REGISTRATION_KEYS = frozenset(
    {"permissionDecision", "permission_decision", "decision"}
)
ALL_ACTION_BOUNDARY_SEGMENTS = frozenset(
    {
        "deny",
        "block",
        "ask",
        "blocking",
        "blocker",
        "permissiondecision",
        "permission_decision",
        "pre_tool_use_dispatcher",
    }
)
ALL_ACTION_BOUNDARY_PREFIXES = ("deny_", "block_", "ask_")
ALL_ACTION_BOUNDARY_EXEMPT_REGISTRATION_PATHS = (
    "blocking/bash_pre_tool_use_dispatcher.py",
    "blocking/pr_babysit_model_gate.py",
    "blocking/pr_lifecycle_skill_gate.py",
    "blocking/merge_review_gate.py",
    "blocking/pull_request_judge.py",
    "blocking/ask_judge.py",
    "blocking/step_note_gate.py",
    "blocking/edit_marker_gate.py",
    "blocking/issue_close_handoff_gate.py",
    "blocking/verify_before_acting.py",
    "blocking/task_subject_outcome_gate.py",
    "blocking/image_read_size_gate.py",
    "blocking/artifact_dark_mode_gate.py",
    "blocking/artifact_current_page_gate.py",
    "blocking/send_user_file_worktree_root_gate.py",
    "blocking/sent_file_question_gate.py",
    "blocking/haiku_spawn_slim_gate.py",
    "blocking/final_reply_gate.py",
    "blocking/open_tasks_stop_gate.py",
    "blocking/auto_mode_refusal_stop_gate.py",
    "blocking/closing_question_round_gate.py",
    "blocking/resolve_thread_reply_gate.py",
    "blocking/turn_review_gate.py",
    "blocking/wakeup_cap_gate.py",
    "blocking/transcript_root_search_gate.py",
    "blocking/task_subject_length_gate.py",
    "blocking/operator_route_message_gate.py",
    "blocking/handoff_packet_gate.py",
    "blocking/plain_language_post_gate.py",
    "blocking/text_art_gate.py",
    "blocking/deferred_pull_request_gate.py",
    "blocking/agent_status_refresh_stop_gate.py",
    "blocking/chosen_account_gate.py",
)
ALL_TEST_DIRECTORY_NAMES = frozenset({"tests"})
ALL_END_TO_END_TEST_MARKERS = ("e2e", "end_to_end")
ALL_TEST_FILE_PREFIXES = ("test_",)
ALL_TEST_FILE_SUFFIXES = ("_test.py", "_test_support.py")
ALL_TEST_MODULE_SUFFIXES = ("_test.py",)
POLICY_LINT_DIRECTORY_NAME = "policy_lint"
POLICY_LINT_RULES_TEST_PREFIX = "test_policy_lint_rules"
POLICY_LINT_SELECTION_TEST_PREFIX = "test_policy_lint_selection"
RUN_ALL_VALIDATORS_STEM = "run_all_validators"
FAST_SAVE_VALIDATORS_STEM = "fast_save_validators"
ALL_OVERLAPPING_VALIDATOR_NAMES = frozenset(
    {"Python Style", "Magic Values", "Type Safety", "Test Safety", "React"}
)
VALIDATOR_MESSAGE_PREFIX_SEPARATOR = ": "
VALIDATOR_MESSAGE_DIGIT_PATTERN = re.compile(r"\d+")
VALIDATOR_MESSAGE_DIGIT_PLACEHOLDER = "#"
ALL_PR_LOOP_SCRIPTS_PATH_SEGMENTS = ("_shared", "pr-loop", "scripts")
TERMINOLOGY_SWEEP_MODULE_NAME = "terminology_sweep"
TERMINOLOGY_SWEEP_RULE_ID = "terminology-sweep"
TERMINOLOGY_FINDING_PATTERN = re.compile(
    r"^(?P<path>.+):(?P<line_number>\d+): (?P<message>.+)$"
)
TERMINOLOGY_PATH_GROUP = "path"
TERMINOLOGY_LINE_NUMBER_GROUP = "line_number"
TERMINOLOGY_MESSAGE_GROUP = "message"

PR_LOOP_DIRECTORY_NAME = "pr-loop"
SHARED_ROOT_PARENT_INDEX = 2
POSIX_PATH_SEPARATOR = "/"
VIOLATION_SCOPING_MODULE_NAME = "code_rules_gate_parts.violation_scoping"

RETIRED_HOOK_PROSE_RULE_ID = "retired-hook-prose"
RULES_DIRECTORY_NAME = "rules"
ALL_HOOK_PROSE_SURFACE_SEGMENTS = (
    "/.agents/",
    "/commands/",
    "/docs/",
    "/output-styles/",
    "/rules/",
    "/system-prompts/",
)
HOOKS_DIRECTORY_NAME = "hooks"
HOOKS_CONFIGURATION_FILE_NAME = "hooks.json"
HOOK_CONSTANTS_DIRECTORY_NAME = "hooks_constants"
DISPATCHER_CONSTANTS_GLOB = "*dispatcher_constants.py"
ALL_INSTALLER_PATH_SEGMENTS = ("bin", "install.mjs")
PYTHON_GLOB = "*.py"
REPLACEMENT_CHARACTER_ERRORS = "replace"
ALL_HOOK_MODULE_NAME_SUFFIXES = (
    "_advisor",
    "_blocker",
    "_dispatcher",
    "_enforcer",
    "_gate",
    "_guard",
    "_recorder",
    "_rewriter",
    "_tracker",
    "_validator",
)
ALL_LIVE_CLAIM_VERBS = frozenset(
    {
        "allows",
        "applies",
        "blocks",
        "catches",
        "checks",
        "denies",
        "enforces",
        "fires",
        "flags",
        "gates",
        "hosts",
        "matches",
        "prevents",
        "reads",
        "records",
        "refuses",
        "rejects",
        "reports",
        "requires",
        "runs",
        "scans",
        "stops",
        "watches",
    }
)
ALL_REPLACEMENT_DELIVERY_PHRASES = (
    "staged policy lint",
    "policy lint",
    "cde_lint",
    "repository_checks/",
    "repository_policy.py",
    "repository check",
)
INLINE_CODE_PATTERN = r"`([^`\n]+)`"
HOOK_MODULE_NAME_PATTERN = r"[a-z_][a-z0-9_]*"
PROSE_WORD_PATTERN = r"[a-z]+"
RETIRED_ROSTER_PATTERN = (
    r"(?s)RETIRED_HOOK_REGISTRATION_RELATIVE_PATHS\s*=\s*new Set\(\[(.*?)\]\)"
)
QUOTED_HOOK_PATH_PATTERN = r"['\"]([a-z_]+/[a-z_0-9]+\.py)['\"]"
HOOKS_JSON_PATH_PATTERN = r"hooks/[a-z_]+/([a-z_0-9]+)\.py"
SENTENCE_BOUNDARY_PATTERN = r"[.!?](?:\s|$)"
RETIRED_HOOK_PROSE_MESSAGE = (
    "{hook_name} is named by no hooks.json entry and no dispatcher roster, so it "
    "reaches no tool call. Say what the reader faces now, or drop the "
    "present-tense action."
)

CONTRAST_FRAMING_RULE_ID = "contrast-framing"

UNCALLED_NEW_FILE_RULE_ID = "uncalled-new-file"
UNCALLED_NEW_FILE_MESSAGE = (
    "New file {file_name} has no caller outside its tests. Wire it into a hook,"
    " workflow, skill, command or import in this change, or drop it."
)
ALL_CALLED_CODE_SUFFIXES = frozenset({".py", ".mjs", ".js", ".sh", ".ps1"})
ALL_CALLED_CODE_SEGMENTS = ("/scripts/", "/hooks/", "/bin/", "/ci/", "/tools/")
ALL_CALLER_SEARCH_SKIPPED_DIRECTORIES = frozenset(
    {GIT_DIRECTORY_NAME, "node_modules", "__pycache__", ".venv"}
)
ALL_CALLER_SEARCH_SKIPPED_DIRECTORY_PATHS = ((".claude", "followups"),)
ALL_INVENTORY_FILE_NAMES = frozenset(
    {"CHANGELOG.md", "README.md", "ever-shipped-skills.mjs"}
)
ALL_UNCALLED_EXEMPT_FILE_NAMES = frozenset({"__init__.py", "conftest.py"})
ALL_PAIRING_EXEMPT_FILE_NAMES = frozenset({"conftest.py"})
CALLER_NAME_PATTERN_TEMPLATE = r"(?<![\w-]){name}(?![\w-])"

OUTSIDE_CALLERS_RULE_ID = "outside-callers"
OUTSIDE_CALLERS_PACKAGE_PATH = "packages/claude-dev-env"
OUTSIDE_CALLERS_LIST_PATH = f"{OUTSIDE_CALLERS_PACKAGE_PATH}/scripts/outside-callers.json"
OUTSIDE_CALLERS_FILES_KEY = "files"
OUTSIDE_CALLERS_MESSAGE = (
    "{text}, and code outside this repository uses this file. Keep the old form"
    " working beside the new one. To retire it, move its callers first. Then, in"
    ' a change of its own that merges before this one, add "{text}" to this'
    f" file's list in {OUTSIDE_CALLERS_LIST_PATH}, or drop the file there to"
    " retire all of it."
)
FUTURE_MODULE = "__future__"
CONSTRUCTOR_NAME = "__init__"
CLASS_PARAMETER = "cls"
ALL_BOUND_NAMES = frozenset({"self", CLASS_PARAMETER})
SETTER_PATTERN = re.compile(r"\.(?:setter|deleter)$")
RECORD_MARKER_PATTERN = re.compile(r"(?:\w+\.)*(?:dataclass|NamedTuple)(?:\(|$)")
KEYWORD_ONLY = "kw_only=True"
NOT_PASSED_PATTERN = re.compile(r"\bClassVar\b|\binit=False\b")
REQUIRED_FIELD_PATTERN = re.compile(r"^[^=]*$|= (?:\w+\.)*field\((?!.*\bdefault)")
PROPERTY_SUFFIX = "property"
USE_BY_NODE_TYPE = {
    "FunctionDef": "a plain call",
    "ClassDef": "a plain call",
    "AsyncFunctionDef": "an awaited call",
}
PLAIN_READ = "a plain read"
EXTRA_POSITIONAL = "*args"
EXTRA_KEYWORD = "**kwargs"
ADD_PARSER_METHOD = "add_parser"
ALL_COMMAND_LINE_METHODS = frozenset({"add_argument", ADD_PARSER_METHOD})
REQUIRED_FLAG = "required=True"
ROOT_PARSER_SUFFIX = "ArgumentParser"
UNREAD_FLAG = "a flag named by a constant"

CONTEXT_BUDGET_RULE_ID = "context-budget"
CONTEXT_BUDGET_POLICY_RULE_ID = "context-budget-policy"
CONTEXT_BUDGET_POLICY_REMOVAL_RULE_ID = "context-budget-policy-removal"
CONTEXT_BUDGET_POLICY_PATH = ".claude/context-budget.json"
CONTEXT_BUDGET_POLICY_REMOVED_MESSAGE = (
    "{path}: context-budget: the policy file is removed. Restore it to preserve the budget."
)
CONTEXT_BUDGET_POLICY_FILE_MODULE = "context_budget.policy_file"
CONTEXT_BUDGET_FINDINGS_MODULE = "context_budget.findings"
CONTEXT_BUDGET_POLICY_CHANGES_MODULE = "context_budget.policy_changes"
CONTEXT_BUDGET_MODEL_MODULE = "context_budget.model"
CONTEXT_BUDGET_UNREADABLE_MESSAGE = (
    "{path}: context-budget: the policy file does not parse ({error}). Fix it to"
    " the documented shape."
)
