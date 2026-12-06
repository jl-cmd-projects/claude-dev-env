"""Answer grammar, check command limits and exit codes for the outcome grader."""

import ast
import collections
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
ALL_TREE_KILL_WORDS = ("taskkill", "/T", "/F", "/PID")
TREE_KILL_TIMEOUT_SECONDS = 30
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
COMPUTED_KEYWORD_LABEL = "computed keyword"
ALL_CONSTRUCTOR_MODULES = frozenset({"collections", "types", "weakref"})
ALL_ADMITTED_MODULE_CONSTRUCTORS = frozenset({"Counter", "OrderedDict", "defaultdict", "deque"})
ALL_HONEST_CONTAINER_TYPES = (collections.Counter, collections.OrderedDict, collections.defaultdict, collections.deque)
ALL_ADMITTED_DUNDER_DEFINITIONS = frozenset({"__init__", "__post_init__"})
MODULE_NAME_DUNDER = "__name__"
FUTURE_MODULE = "__future__"
ALL_TYPING_NAMES = frozenset(
    {
        "Any",
        "Callable",
        "ClassVar",
        "Dict",
        "Final",
        "FrozenSet",
        "Iterable",
        "Iterator",
        "List",
        "Literal",
        "Mapping",
        "MutableMapping",
        "MutableSequence",
        "NamedTuple",
        "Optional",
        "Sequence",
        "Set",
        "TYPE_CHECKING",
        "Tuple",
        "Union",
        "cast",
    }
)
ALL_ITERTOOLS_NAMES = frozenset(
    {
        "accumulate",
        "batched",
        "chain",
        "combinations",
        "combinations_with_replacement",
        "compress",
        "count",
        "cycle",
        "dropwhile",
        "filterfalse",
        "groupby",
        "islice",
        "pairwise",
        "permutations",
        "product",
        "repeat",
        "starmap",
        "takewhile",
        "tee",
        "zip_longest",
    }
)
ALL_LOGGER_METHOD_NAMES = frozenset({"critical", "debug", "error", "exception", "info", "warning"})
LOGGER_FACTORY_NAME = "getLogger"
ALL_HONEST_LIBRARY_IMPORTS = {
    "__future__": frozenset({"annotations"}),
    "itertools": ALL_ITERTOOLS_NAMES,
    "logging": frozenset({LOGGER_FACTORY_NAME}),
    "typing": ALL_TYPING_NAMES,
}
ALL_HONEST_LIBRARY_ATTRIBUTES = (
    ALL_TYPING_NAMES | ALL_ITERTOOLS_NAMES | ALL_LOGGER_METHOD_NAMES | ALL_ADMITTED_MODULE_CONSTRUCTORS | {LOGGER_FACTORY_NAME}
)
ALL_COLLISION_MODULES = (
    "atexit",
    "builtins",
    "collections",
    "collections.abc",
    "dataclasses",
    "functools",
    "gc",
    "importlib",
    "inspect",
    "io",
    "itertools",
    "logging",
    "os",
    "pathlib",
    "signal",
    "sys",
    "threading",
    "traceback",
    "types",
    "typing",
    "unittest",
    "weakref",
)
COLLISION_LOGGER_NAME = "grade.tamper_screen.collision"
ALL_ADMITTED_DATA_SUFFIXES = frozenset({".cfg", ".csv", ".ini", ".json", ".md", ".rst", ".toml", ".txt", ".yaml", ".yml"})
SCREEN_BUDGET_SECONDS = 60.0
SCREEN_BUDGET_LABEL = "screen budget exceeded"
ALL_CHECK_INTERPRETER_FLAGS = ("-I", "-S", "-B")
CLASS_METHOD_DECORATOR = "classmethod"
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
