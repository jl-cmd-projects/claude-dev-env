"""Answer grammar, check command limits and exit codes for the outcome grader."""

import importlib.machinery
import re
import sys
from pathlib import Path

PASS_OUTCOME = "pass"
FAIL_OUTCOME = "fail"
ANSWER_KIND = "answer"
EDIT_KIND = "edit"
ALL_TASK_KINDS = frozenset({ANSWER_KIND, EDIT_KIND})

ANSWER_LINE_PATTERN = re.compile(r"ANSWER:\s*(.*)")
WHITESPACE_RUN_PATTERN = re.compile(r"\s+")
SINGLE_SPACE = " "
TRAILING_PERIOD = "."
ALL_WRAPPING_MARKS = frozenset({'"', "'", "`"})
MINIMUM_WRAPPED_LENGTH = 2

INTERPRETER_ALIAS = "python"
SHELL_METACHARACTER_PATTERN = re.compile(r"[\s;&|<>$`(){}\[\]*?!~#\\\"']")
DEFAULT_CHECK_TIMEOUT_SECONDS = 120.0
CHECK_PATH_FALLBACK = "/usr/bin:/bin"
NO_BYTECODE_FLAG = "1"
WINDOWS_PLATFORM = "win32"
WINDOWS_NEW_PROCESS_GROUP_FLAG = 0x00000200
WINDOWS_NEW_PROCESS_GROUP_NAME = "CREATE_NEW_PROCESS_GROUP"
MODULE_FLAG = "-m"
UNITTEST_MODULE = "unittest"
UNITTEST_PAIR_LENGTH = 2
UNITTEST_RAN_PATTERN = re.compile(r"Ran [1-9][0-9]* tests? in ")
UNITTEST_SUCCESS_LINE = "OK"
STDERR_RETAINED_BYTES = 1024 * 1024
STDERR_CHUNK_BYTES = 64 * 1024
STDERR_ENCODING = "utf-8"
STDERR_DECODE_ERRORS = "replace"
UNITTEST_HARNESS_PATH = Path(__file__).resolve().parents[1] / "unittest_harness.py"
EVAL_ROOT_PATH = Path(__file__).resolve().parents[2]
ALL_GRADER_WATCH_PATHS = (
    EVAL_ROOT_PATH / "grade.py",
    EVAL_ROOT_PATH / "grade_support",
    EVAL_ROOT_PATH / "token_table_support",
    EVAL_ROOT_PATH / "trial_support",
    EVAL_ROOT_PATH / "tasks.json",
)
WATCHED_LINK_MARK = b"link:"
HARNESS_NONCE_BYTE_COUNT = 32
HARNESS_RESULT_ENCODING = "utf-8"
HARNESS_RESULT_BYTE_LIMIT = 4096
ALL_HARNESS_RESULT_KEYS = frozenset({"nonce", "tests_run", "was_successful"})
MINIMUM_TESTS_RUN = 1

INTEGRITY_LOGGER_NAME = "grade.integrity"
SOURCE_SUFFIX = ".py"
CHILD_PYCACHE_PREFIX = Path(sys.executable) / "no-bytecode-cache"
ALL_CHILD_INTERPRETER_FLAGS = ("-I", "-S", "-B", "-X", f"pycache_prefix={CHILD_PYCACHE_PREFIX}")
ALL_SITE_PATH_KEYS = ("purelib", "platlib")
ALL_STANDARD_LIBRARY_PATH_KEYS = ("stdlib", "platstdlib")
ALL_IMPORTABLE_SUFFIXES = (".pth", *importlib.machinery.all_suffixes())
LISTING_MARK = "listing:"
LISTING_SEPARATOR = bytes(1)
SITE_ENTRY_MARK = "site:"
ROOM_ENTRY_MARK = "room:"
DIRECTORY_KIND = "directory"
WINDOWS_JOB_EXTENDED_LIMIT_INFORMATION = 9
WINDOWS_JOB_KILL_ON_CLOSE_FLAG = 0x2000
WINDOWS_JOB_TERMINATED_EXIT_CODE = 1
KERNEL32_LIBRARY_NAME = "kernel32"
ORACLE_CHILD_PATH = Path(__file__).resolve().parents[1] / "oracle_child.py"
RESTRICTED_LAUNCHER_PATH = Path(__file__).resolve().parents[1] / "restricted_launcher.py"
LAUNCHER_GO_BYTE = b"g"
LAUNCHER_READY_BYTE = b"+"
LAUNCHER_STATUS_BYTE_COUNT = 1
ALL_INTERPRETER_SKIPPED_NAMES = frozenset({"__pycache__", "site-packages"})
ALL_INTERPRETER_LIBRARY_DIRECTORY_NAMES = ("Lib", "DLLs")
VIRTUAL_ENVIRONMENT_FILE_NAME = "pyvenv.cfg"
INTERPRETER_ENTRY_MARK = "interpreter:"
INTERPRETER_HASH_WORKER_COUNT = 4
ABSENT_ENTRY_MARK = "absent"
REASON_SEPARATOR = "; "
WORKSPACE_COPY_REASON = "workspace production code could not be copied"
ADVAPI32_LIBRARY_NAME = "advapi32"
OWNER_FULL_ACCESS_SDDL = "D:(A;;FA;;;OW)"
SDDL_REVISION = 1
DACL_SECURITY_INFORMATION = 0x00000004
LABEL_SECURITY_INFORMATION = 0x00000010
LOW_LABEL_SDDL = "S:(ML;OICI;NW;;;LW)"
CHILD_TEMP_PREFIX = "token-reduction-child-temp-"
CHILD_TEMP_REMOVAL_ATTEMPTS = 20
CHILD_TEMP_REMOVAL_DELAY_SECONDS = 0.25
ALL_CHILD_TEMP_VARIABLES = ("TEMP", "TMP")
EXCEPTION_LINE_PATTERN = re.compile(r"[A-Za-z_][\w.]*(?:Error|Exception|Exit|Interrupt)\b.*")
CHECK_FAILURE_TEXT_LIMIT = 400
FAILURE_SUMMARY_SEPARATOR = " | "
ALL_EDIT_TOOL_NAMES = frozenset({"Edit", "Write", "MultiEdit", "NotebookEdit"})
ALL_EDIT_PATH_KEYS = ("file_path", "notebook_path")
ASSISTANT_EVENT_TYPE = "assistant"
TOOL_USE_BLOCK_TYPE = "tool_use"
MISSING_EDIT_PATH = "<no path>"
ORACLE_DATA_DIRECTORY = Path(__file__).resolve().parents[1] / "oracle_data"
FIXED_CASES_PATH = ORACLE_DATA_DIRECTORY / "fixed_cases.json"
ORACLE_TIMEOUT_SECONDS = 120.0
ORACLE_CHANNEL_BYTE_LIMIT = 8 * 1024 * 1024
ORACLE_MAXIMUM_DEPTH = 40
ORACLE_CHANNEL_ENCODING = "ascii"
ORACLE_REQUEST_ENCODING = "utf-8"
ORACLE_RESULTS_KEY = "results"
ORACLE_CASES_KEY = "cases"
ORACLE_CLASSES_KEY = "classes"
ORACLE_SEED_KEY = "seed"
ORACLE_TASKS_KEY = "tasks"
ORACLE_EXPECTED_KEY = "expected"
ORACLE_CASES_DIGEST_KEY = "cases_sha256"
CASE_ID_KEY = "id"
CASE_MODULE_KEY = "module"
CASE_FUNCTION_KEY = "function"
CASE_ARGUMENTS_KEY = "args"
CASE_KEYWORDS_KEY = "kwargs"
FRESH_SEED_LABEL = b"oracle-fresh"
FRESH_SEED_BYTE_COUNT = 8
FRESH_CASE_PREFIX = "fresh-"
NONE_TAG = "n"
BOOL_TAG = "b"
INT_TAG = "i"
FLOAT_TAG = "f"
TEXT_TAG = "s"
LIST_TAG = "l"
TUPLE_TAG = "t"
MAPPING_TAG = "d"
OBJECT_TAG = "o"
RAISE_TAG = "raise"
UNSUPPORTED_TAG = "x"
INPUT_ERROR_NAME = "ValueError"
OTHER_ERROR_NAME = "other"
CHILD_MAXIMUM_DEPTH = 32
CHILD_MAXIMUM_NODES = 200_000
CHILD_SUCCESS_EXIT_CODE = 0
CHILD_FAILURE_EXIT_CODE = 1
CHANNEL_LINE_END = b"\n"
CLASS_NAME_SEPARATOR = "."
ALL_IMPORT_FROM_NAMES = ("_",)
ALL_CHILD_STOPPING_ERRORS = (Exception, SystemExit, KeyboardInterrupt, GeneratorExit)
ALL_SCALAR_TAG_TYPES = {BOOL_TAG: bool, INT_TAG: int, TEXT_TAG: str}
NONE_ARITY = 1
SCALAR_ARITY = 2
OBJECT_ARITY = 3
ALL_RAISE_ARITIES = frozenset({2, 3})
MAPPING_PAIR_LENGTH = 2
RESULT_ENTRY_LENGTH = 2
MISMATCH_LIST_SEPARATOR = ", "
MISMATCH_SHOWN_COUNT = 3
PATH_DIGEST_SEPARATOR = bytes(1)
PREREGISTRATION_PATH = Path(__file__).resolve().parent / "oracle_preregistration.py"
PREREGISTRATION_TEMPLATE = (
    '"""The SHA-256 of ``oracle_data/fixed_cases.json``; '
    '``python -m grade_support.oracle_preregister --write`` writes it."""\n'
    "\n"
    'FIXED_CASES_SHA256 = "{digest}"\n'
)

TASKS_FILE_NAME = "tasks.json"
TASKS_KEY = "tasks"
TASK_ID_KEY = "task_id"
KIND_KEY = "kind"
ACCEPTED_ANSWERS_KEY = "accepted_answers"
CHECK_COMMAND_KEY = "check_command"
TEXT_ENCODING = "utf-8"
INVALID_INPUT_EXIT_CODE = 2
INTEGRITY_STOP_EXIT_CODE = 3
PRODUCTION_PATHS_KEY = "production_paths"
FIXTURE_DIRECTORY_NAME = "fixture"
CLEAN_ROOM_PREFIX = "token-reduction-grade-"
ALL_CACHE_NAME_PATTERNS = ("__pycache__", "*.pyc", ".pytest_cache")
ALL_BYTECODE_NAME_PATTERNS = ("__pycache__", "*.pyc")
READ_ONLY_FILE_MODE = 0o444
READ_ONLY_DIRECTORY_MODE = 0o555
WRITABLE_FILE_MODE = 0o644
WRITABLE_DIRECTORY_MODE = 0o755
ALL_REFUSED_PATH_SEGMENTS = frozenset({"", ".", ".."})
WINDOWS_PATH_SEPARATOR = "\\"
LINE_FEED = "\n"
CARRIAGE_RETURN = "\r"
REGULAR_FILE_KIND = "file"
LINK_KIND = "link"
OTHER_KIND = "other"
