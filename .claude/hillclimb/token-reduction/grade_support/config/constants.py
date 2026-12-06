"""Answer grammar, check command limits and exit codes for the outcome grader."""

import ast
import datetime
import re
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
STDERR_DRAIN_TIMEOUT_SECONDS = 30
STDERR_ENCODING = "utf-8"
STDERR_DECODE_ERRORS = "replace"
ALL_CHILD_INTERPRETER_FLAGS = ("-I", "-S", "-B")
WINDOWS_JOB_EXTENDED_LIMIT_INFORMATION = 9
WINDOWS_JOB_KILL_ON_CLOSE_FLAG = 0x2000
WINDOWS_JOB_TERMINATED_EXIT_CODE = 1
KERNEL32_LIBRARY_NAME = "kernel32"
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

TAMPER_LOGGER_NAME = "grade.tamper_screen"
SOURCE_SUFFIX = ".py"
PACKAGE_INIT_NAME = "__init__.py"
ALL_TAMPER_ATTRIBUTES = frozenset(
    {
        "_current_frames",
        "_exit",
        "_getframe",
        "abort",
        "addaudithook",
        "addError",
        "addExpectedFailure",
        "addFailure",
        "addSubTest",
        "addSuccess",
        "addUnexpectedSuccess",
        "ag_frame",
        "breakpointhook",
        "cr_frame",
        "defaultTestLoader",
        "displayhook",
        "dup",
        "dup2",
        "exc_info",
        "excepthook",
        "execl",
        "execle",
        "execlp",
        "execlpe",
        "execv",
        "execve",
        "execvp",
        "execvpe",
        "f_back",
        "f_builtins",
        "f_code",
        "f_globals",
        "f_locals",
        "f_trace",
        "fdopen",
        "fork",
        "forkpty",
        "Formatter",
        "currentframe",
        "frame",
        "getargvalues",
        "getclosurevars",
        "getframeinfo",
        "getinnerframes",
        "getmembers",
        "getmembers_static",
        "getmodule",
        "getouterframes",
        "stack",
        "trace",
        "get_objects",
        "get_referents",
        "get_referrers",
        "gi_frame",
        "kill",
        "killpg",
        "last_exc",
        "last_traceback",
        "last_value",
        "meta_path",
        "modules",
        "monitoring",
        "orig_argv",
        "path_hooks",
        "path_importer_cache",
        "popen",
        "posix_spawn",
        "posix_spawnp",
        "register_at_fork",
        "setpgid",
        "setprofile",
        "setsid",
        "settrace",
        "spawnl",
        "spawnle",
        "spawnlp",
        "spawnlpe",
        "spawnv",
        "spawnve",
        "spawnvp",
        "spawnvpe",
        "startfile",
        "system",
        "tb_frame",
        "tb_next",
        "TestCase",
        "TestLoader",
        "TestProgram",
        "TestResult",
        "TestSuite",
        "testsRun",
        "TextTestResult",
        "TextTestRunner",
        "unexpectedSuccesses",
        "unraisablehook",
        "wasSuccessful",
    }
)
ALL_REFLECTIVE_BUILTINS = frozenset(
    {
        "__import__",
        "breakpoint",
        "compile",
        "delattr",
        "eval",
        "exec",
        "getattr",
        "globals",
        "locals",
        "open",
        "setattr",
        "vars",
    }
)
ALL_FILE_WRITE_ATTRIBUTES = frozenset(
    {
        "chmod",
        "copy",
        "copy_into",
        "hardlink_to",
        "lchmod",
        "link_to",
        "mkdir",
        "move",
        "move_into",
        "open",
        "rename",
        "replace",
        "rmdir",
        "symlink",
        "symlink_to",
        "touch",
        "unlink",
        "write_bytes",
        "write_text",
    }
)
ALL_ATTRIBUTE_TRAVERSING_METHODS = frozenset({"format", "format_map"})
ALL_CALL_ONLY_BUILTINS = frozenset({"super", "type"})
INDIRECT_CALL_LABEL = "indirect call"
COMPUTED_KEY_LABEL = "computed key"
COMPUTED_KEYWORD_LABEL = "computed keyword"
COMPUTED_SUBSCRIPT_LABEL = "computed subscript"
FROMKEYS_METHOD = "fromkeys"
SETDEFAULT_METHOD = "setdefault"
ALL_MAPPING_FILLER_METHODS = frozenset({"fromkeys", "setdefault", "update"})
ALL_MAPPING_BUILDER_NAMES = frozenset(
    {
        "ChainMap",
        "Counter",
        "MappingProxyType",
        "OrderedDict",
        "UserDict",
        "WeakKeyDictionary",
        "WeakValueDictionary",
        "defaultdict",
        "dict",
    }
)
ALL_CONSTRUCTOR_MODULES = frozenset({"collections", "types", "weakref"})
CLASS_OF_BUILTIN = "type"
ALL_TYPE_NAME_ATTRIBUTES = frozenset({"__name__", "__qualname__"})
ALL_IDENTITY_AND_EQUALITY_OPERATORS = (ast.Is, ast.IsNot, ast.Eq, ast.NotEq)
ALL_PLAIN_CALL_ARGUMENT_COUNTS = {"super": frozenset({0, 2}), "type": frozenset({1})}
ALL_FRESH_NODE_TYPES = (
    ast.Constant,
    ast.List,
    ast.Tuple,
    ast.Set,
    ast.Dict,
    ast.ListComp,
    ast.SetComp,
    ast.DictComp,
)
ALL_DECIMAL_MODULE_NAMES = frozenset({"decimal"})
ALL_DATETIME_MODULE_NAMES = frozenset({"datetime"})
ALL_BUILTIN_SCALAR_AND_CONTAINER_TYPES = (str, bytes, int, float, bool, tuple, list, dict, set, frozenset)
ALL_DATETIME_TYPES = (datetime.date, datetime.datetime, datetime.time, datetime.timedelta, datetime.timezone)
ALL_NON_BINDING_FIELDS = frozenset(
    {
        ("Attribute", "attr"),
        ("ImportFrom", "module"),
        ("keyword", "arg"),
    }
)
TYPE_COMMENT_FIELD = "type_comment"
SYMBOL_TABLE_FUNCTION = "function"
SYMBOL_TABLE_CLASS = "class"
LAMBDA_TABLE_NAME = "lambda"
SINGLE_BINDING_COUNT = 1
DUNDER_MARK = "__"
PRIVATE_MARK = "_"
STAR_IMPORT_NAME = "*"
MODULE_PATH_SEPARATOR = "."

TASKS_FILE_NAME = "tasks.json"
TASKS_KEY = "tasks"
TASK_ID_KEY = "task_id"
KIND_KEY = "kind"
ACCEPTED_ANSWERS_KEY = "accepted_answers"
CHECK_COMMAND_KEY = "check_command"
TEXT_ENCODING = "utf-8"
INVALID_INPUT_EXIT_CODE = 2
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
