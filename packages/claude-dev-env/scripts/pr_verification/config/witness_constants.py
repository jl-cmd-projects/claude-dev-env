from __future__ import annotations

import re

SAFE_EXIT_CODE = 0
BROKEN_EXIT_CODE = 1
ERROR_EXIT_CODE = 2
QUESTION_EXIT_CODE = 3

VERDICT_SAFE = "safe"
VERDICT_BROKEN = "broken"
VERDICT_QUESTION = "question"

CHANGE_UNCHANGED = "unchanged"
CHANGE_RETURN_CHANGED = "return_changed"
CHANGE_REGRESSION_CRASH = "regression_crash"
CHANGE_FIX_CRASH = "fix_crash"
CHANGE_EXCEPTION_CHANGED = "exception_changed"
CHANGE_TIMEOUT = "timeout"
CHANGE_VISUAL_CHANGED = "visual_changed"

INPUT_ORIGIN_RECORDED = "recorded"
INPUT_ORIGIN_TEST_EXTRACTED = "test_extracted"
INPUT_ORIGIN_GENERATED = "generated"
INPUT_ORIGIN_PROBE = "probe"

INTENT_REFACTOR = "refactor"
INTENT_BUGFIX = "bugfix"
INTENT_BEHAVIOR_CHANGE = "behavior_change"
INTENT_VAGUE = "vague"

SYMBOL_STATUS_MODIFIED = "modified"
SYMBOL_STATUS_ADDED = "added"
SYMBOL_STATUS_DELETED = "deleted"

PARAM_KIND_POSONLY = "posonly"
PARAM_KIND_POSITIONAL_OR_KEYWORD = "positional_or_keyword"
PARAM_KIND_KWONLY = "kwonly"

UTF8_ENCODING = "utf-8"
GIT_EXECUTABLE = "git"
GIT_COMMAND_TIMEOUT_SECONDS = 30.0
EXECUTION_TIMEOUT_SECONDS = 5.0
PROBE_TIMEOUT_SECONDS = 30.0
DEFAULT_RANDOM_SEED = 20261229
DEFAULT_MAX_GENERATED_INPUTS_PER_TARGET = 24
MINIMUM_INPUTS_FOR_SAFE_REFACTOR = 1
MAX_REPR_LENGTH = 240
MAX_QUESTION_CHANGES_SHOWN = 3

CORPUS_DIRECTORY_RELATIVE_PATH = ".pr-witness/corpus"
WITNESS_CONFIG_FILENAME = ".pr-witness.json"
ALL_CORPUS_FILE_SUFFIXES = (".json", ".jsonl")
PYTHON_FILE_SUFFIX = ".py"
ALL_IMAGE_FILE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
TEST_FILE_PREFIX = "test_"
TEST_FILE_SUFFIX = "_test.py"
INIT_MODULE_FILENAME = "__init__.py"

ALL_REFACTOR_KEYWORDS = (
    "refactor",
    "no behavior change",
    "no behaviour change",
    "preserve behavior",
    "preserve behaviour",
    "keep behavior",
    "keep behaviour",
    "behavior unchanged",
    "behaviour unchanged",
    "cleanup",
    "clean up",
    "extract helper",
    "rename",
    "simplify",
)

ALL_BUGFIX_KEYWORDS = (
    "fix",
    "bug",
    "crash",
    "error",
    "exception",
    "regression",
    "broken",
)

ALL_EXPLICIT_CHANGE_KEYWORDS = (
    "change",
    "return",
    "add",
    "support",
    "update",
    "replace",
    "allow",
    "reject",
    "raise",
    "format",
    "sort",
    "filter",
    "include",
    "exclude",
    "default",
)

ALL_VAGUE_REQUEST_PATTERNS = (
    "improve",
    "better",
    "tweak",
    "adjust",
    "polish",
    "update theme",
    "update styles",
    "misc",
    "wip",
    "stuff",
    "things",
)

ALL_RAISE_INTENT_KEYWORDS = (
    "raise",
    "reject",
    "disallow",
    "forbid",
    "refuse",
    "fail closed",
)

ALL_BOUNDARY_INTEGERS = (0, 1, -1, 2, -100, 1000000)
ALL_BOUNDARY_FLOATS = (0.0, 1.0, -1.0, 0.5, 1e6)
ALL_BOUNDARY_STRINGS = ("", " ", "a", "alpha beta", "path/with spaces", "line1\nline2", "0")
ALL_BOUNDARY_BOOLEANS = (False, True)

PIXEL_CHANNEL_DIFFERENCE_THRESHOLD = 0
PIXEL_RGBA_MODE = "RGBA"
ALL_COMPARISON_BACKGROUND_RGBA = (24, 24, 24, 255)
COMPARISON_GAP_PIXELS = 12
SPACE_SEPARATOR = " "
DOT_SEPARATOR = "."
COMMA_SPACE_SEPARATOR = ", "
NEWLINE_SEPARATOR = "\n"
GIT_STATUS_FIELD_COUNT = 2
JSONL_FILE_SUFFIX = ".jsonl"
FULL_CHANGE_RATIO = 1.0
MAX_CHANNEL_DELTA = 255
MINIMUM_EXPLICIT_CLAUSE_TOKENS = 2
MIN_TOKEN_LENGTH = 3
ALL_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "that",
        "this",
        "from",
        "into",
        "when",
        "should",
        "must",
        "will",
        "have",
        "been",
        "code",
        "file",
        "change",
        "changes",
        "update",
    }
)
ALL_MAPPING_HINT_TOKENS = ("dict", "mapping")
ALL_SEQUENCE_HINT_TOKENS = ("list", "sequence", "tuple", "set")
CARTESIAN_PRODUCT_MULTIPLIER = 4
RANDOM_ATTEMPTS_MULTIPLIER = 8
BATCH_TIMEOUT_MULTIPLIER = 4
DEFAULT_OMISSION_SAMPLES_PER_PARAM = 3
DEFAULT_OMISSION_MAX_COMBINATIONS = 4
PERCENTAGE_SCALE = 100.0
PERCENTAGE_DECIMALS = 2
VAGUE_TOKEN_EXTRA_MARGIN = 2
WORD_BOUNDARY_PATTERN_TEMPLATE = r"\b{phrase}\b"
TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_]+")
PAIR_EXECUTOR_WORKERS = 2
PROCESS_KILL_TIMEOUT_SECONDS = 5.0
ARTIFACT_HASH_PREFIX_LENGTH = 8
ALL_PYTHON_312_VERSION_PARTS = (3, 12)
GIT_TERMINAL_PROMPT_ENV_KEY = "GIT_TERMINAL_PROMPT"
ALL_INT_NAME_WORDS = frozenset({"count", "index", "limit", "size", "num", "age", "max", "min"})
ALL_FLOAT_NAME_WORDS = frozenset({"ratio", "rate", "score", "weight", "threshold"})
ALL_BOOL_NAME_WORDS = frozenset({"is", "has", "should", "flag", "enabled"})
ALL_SEQUENCE_NAME_WORDS = frozenset({"items", "all", "list", "entries", "records", "lines", "tokens"})
ALL_MAPPING_NAME_WORDS = frozenset({"map", "dict", "fields", "payload", "config", "options"})
ALL_TEXT_NAME_WORDS = frozenset({"text", "name", "path", "slug", "line", "message", "prefix"})
ALL_ALLOWED_SUBPROCESS_ENV_KEYS = (
    "PATH",
    "PATHEXT",
    "SYSTEMROOT",
    "WINDIR",
    "COMSPEC",
    "TEMP",
    "TMP",
    "TMPDIR",
    "HOME",
    "USERPROFILE",
    "LANG",
    "LC_ALL",
)
ALL_NEGATION_KEYWORDS = (
    "not",
    "no",
    "never",
    "without",
    "avoid",
    "cannot",
    "can't",
    "don't",
    "doesn't",
    "won't",
    "shouldn't",
    "mustn't",
    "isn't",
    "aren't",
    "wasn't",
    "weren't",
    "haven't",
    "hasn't",
    "hadn't",
    "does not",
    "do not",
    "must not",
    "should not",
    "no longer",
    "stop",
    "prevent",
)
WORKER_SCRIPT = """
import contextlib, hashlib, importlib, importlib.util, io, json, pathlib, sys

raw_stdout = sys.stdout
payload = json.loads(sys.stdin.read())
worktree = pathlib.Path(payload["worktree"])
module_path = worktree / payload["module_path"]
module_name = payload["module_name"]
symbol_name = payload["symbol_name"]
max_repr = int(payload["max_repr"])
reply_sentinel = payload["reply_sentinel"]
sys.path.insert(0, str(worktree))

def clip(text):
    if len(text) <= max_repr:
        return text
    return text[:max_repr] + "..."

def digest(text):
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()

def emit(all_records):
    raw_stdout.write("\\n" + reply_sentinel + json.dumps(all_records) + "\\n")
    raw_stdout.flush()

def load_from_path():
    spec_name = module_name or "_witness_target"
    spec = importlib.util.spec_from_file_location(spec_name, module_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec_name] = module
    spec.loader.exec_module(module)
    return module

def load_target():
    if not module_name:
        module = load_from_path()
        return getattr(module, symbol_name)
    try:
        module = importlib.import_module(module_name)
    except ModuleNotFoundError as failure:
        top_package = module_name.split(".", 1)[0]
        if failure.name not in (module_name, top_package):
            raise
        module = load_from_path()
    return getattr(module, symbol_name)

import_stdout = io.StringIO()
import_stderr = io.StringIO()
all_observations = []
try:
    with contextlib.redirect_stdout(import_stdout), contextlib.redirect_stderr(import_stderr):
        callable_target = load_target()
except BaseException as failure:
    message = str(failure)
    for _ in payload["inputs"]:
        all_observations.append({
            "did_succeed": False,
            "did_load": False,
            "return_repr": None,
            "return_digest": "",
            "args_mutation_digest": "",
            "exception_type": type(failure).__name__,
            "exception_message": clip(message),
            "exception_digest": digest(f"{type(failure).__name__}:{message}"),
            "stdout_text": clip(import_stdout.getvalue()),
            "stdout_digest": digest(import_stdout.getvalue()),
            "stderr_text": clip(import_stderr.getvalue()),
            "stderr_digest": digest(import_stderr.getvalue()),
            "exit_code": 0,
            "did_timeout": False,
        })
    emit(all_observations)
    sys.exit(0)

for entry in payload["inputs"]:
    stdout_buffer = io.StringIO()
    stderr_buffer = io.StringIO()
    call_args = entry["args"]
    call_kwargs = entry["kwargs"]
    try:
        with contextlib.redirect_stdout(stdout_buffer), contextlib.redirect_stderr(stderr_buffer):
            returned = callable_target(*call_args, **call_kwargs)
        full_repr = repr(returned)
        out_text = stdout_buffer.getvalue()
        err_text = stderr_buffer.getvalue()
        all_observations.append({
            "did_succeed": True,
            "did_load": True,
            "return_repr": clip(full_repr),
            "return_digest": digest(full_repr),
            "args_mutation_digest": digest(repr((call_args, call_kwargs))),
            "exception_type": None,
            "exception_message": None,
            "exception_digest": "",
            "stdout_text": clip(out_text),
            "stdout_digest": digest(out_text),
            "stderr_text": clip(err_text),
            "stderr_digest": digest(err_text),
            "exit_code": 0,
            "did_timeout": False,
        })
    except BaseException as failure:
        message = str(failure)
        out_text = stdout_buffer.getvalue()
        err_text = stderr_buffer.getvalue()
        all_observations.append({
            "did_succeed": False,
            "did_load": True,
            "return_repr": None,
            "return_digest": "",
            "args_mutation_digest": digest(repr((call_args, call_kwargs))),
            "exception_type": type(failure).__name__,
            "exception_message": clip(message),
            "exception_digest": digest(f"{type(failure).__name__}:{message}"),
            "stdout_text": clip(out_text),
            "stdout_digest": digest(out_text),
            "stderr_text": clip(err_text),
            "stderr_digest": digest(err_text),
            "exit_code": 0,
            "did_timeout": False,
        })

emit(all_observations)
"""
