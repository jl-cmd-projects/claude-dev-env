"""Answer grammar, check command limits and exit codes for the outcome grader."""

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
HARNESS_NONCE_BYTE_COUNT = 32
HARNESS_RESULT_ENCODING = "utf-8"
HARNESS_RESULT_BYTE_LIMIT = 4096
ALL_HARNESS_RESULT_KEYS = frozenset({"nonce", "tests_run", "was_successful"})
MINIMUM_TESTS_RUN = 1

TAMPER_LOGGER_NAME = "grade.tamper_screen"
SOURCE_SUFFIX = ".py"
PACKAGE_INIT_NAME = "__init__.py"
ALL_TAMPER_MODULES = frozenset(
    {
        "_ctypes",
        "_pickle",
        "_thread",
        "asyncio",
        "atexit",
        "bdb",
        "builtins",
        "code",
        "codeop",
        "concurrent",
        "copyreg",
        "ctypes",
        "faulthandler",
        "gc",
        "importlib",
        "inspect",
        "marshal",
        "multiprocessing",
        "operator",
        "pdb",
        "pickle",
        "pty",
        "runpy",
        "shelve",
        "signal",
        "site",
        "subprocess",
        "sys.monitoring",
        "threading",
        "traceback",
        "types",
        "unittest",
        "weakref",
    }
)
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
        "exception",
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
ALL_TAMPER_NAMES = frozenset(
    {
        "__build_class__",
        "__builtins__",
        "__import__",
        "__loader__",
        "__spec__",
        "breakpoint",
        "compile",
        "delattr",
        "eval",
        "exec",
        "getattr",
        "globals",
        "locals",
        "setattr",
        "vars",
    }
)
ALL_ALLOWED_DUNDER_ATTRIBUTES = frozenset({"__doc__", "__init__", "__name__", "__qualname__"})
DUNDER_MARK = "__"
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
ALL_REFUSED_PATH_SEGMENTS = frozenset({"", ".", ".."})
WINDOWS_PATH_SEPARATOR = "\\"
LINE_FEED = "\n"
CARRIAGE_RETURN = "\r"
REGULAR_FILE_KIND = "file"
LINK_KIND = "link"
OTHER_KIND = "other"
