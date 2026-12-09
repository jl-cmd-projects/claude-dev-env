"""File names, pre-registration and run-log keys, pilot layout and profile gates of the ``claude-daytoday`` runner."""

from fractions import Fraction
from pathlib import PurePosixPath

DAYTODAY_SUITE_RELATIVE_PATH = PurePosixPath("harness_suites", "claude_daytoday.json")
DAYTODAY_AGENTS_RELATIVE_PATH = PurePosixPath("harness_suites", "daytoday_agents")
DAYTODAY_ARMS_RELATIVE_PATH = PurePosixPath("harness_suites", "daytoday_arms")
DAYTODAY_TASKS_RELATIVE_PATH = PurePosixPath(
    "harness_suites", "claude_daytoday_tasks.json"
)

ALL_CLAUDE_VERSION_WORDS = ("claude",)
BROKER_SCRIPT_CHECKOUT_DEPTH = 3

AGENT_FILES_DIGEST_KEY = "agent_files_sha256"
SETTINGS_DELTA_DIGEST_KEY = "settings_delta_sha256"
TASKS_SHA256_KEY = "tasks_sha256"
TASKS_PATH_KEY = "tasks_path"
FIXTURE_SHA256_KEY = "fixture_sha256"
SESSION_DIGEST_KEY = "session_digest"
SESSION_DIGEST_LENGTH = 12
SHORT_DIGEST_LENGTH = 12

USER_CONFIG_SETTLE_SECONDS = 60
OPT_IN_PROBE_PREFIX = "daytoday-opt-in-"

GRADER_INTERPRETER_REFUSAL_TEMPLATE = (
    "grader interpreter {executable}: {unreadable}: unreadable while fingerprinting ({reason});"
    " the grader fingerprints this interpreter around every check and would stop the run"
    " at the first edit task. Start run_trials.py with the full path of an interpreter"
    " whose standard library and site-packages this account can read"
)
GRADER_INTERPRETER_READABLE_TEMPLATE = "grader interpreter: {executable} readable, {entry_count} entries fingerprinted in {seconds:.2f} s"

DAYTODAY_OUTPUT_TOKENS_FINAL = False

FAILURE_TRANSCRIPT_INCOMPLETE = "transcript-incomplete"

REQUEST_COUNT_KEY = "request_count"
CUMULATIVE_INPUT_KEY = "cumulative_input_tokens"
MAIN_THREAD_INPUT_KEY = "main_thread_input_tokens"
SUBAGENT_INPUT_KEY = "subagent_input_tokens"
UNLOGGED_INPUT_KEY = "unlogged_input_tokens_by_model"
CACHE_WRITE_KEY = "cache_write_tokens"
COMPACTION_COUNT_KEY = "compaction_count"
WALL_SECONDS_KEY = "wall_seconds"
GENERATED_TOTALS_AGREE_KEY = "generated_totals_agree"
TERMINAL_SUBTYPE_KEY = "terminal_subtype"
OUTCOME_KEY = "outcome"
ARM_KEY = "arm"
TASK_ID_KEY = "task_id"
TRIAL_ID_KEY = "trial_id"
STATUS_KEY = "status"

REPOSITORY_MARKER_NAME = ".git"
PILOT_RUN_LOG_FILE_NAME = "run_log.jsonl"
PILOT_STREAM_FILE_NAME = "stream.jsonl"
PILOT_RECORDS_FILE_NAME = "records.jsonl"
PILOT_SUMMARY_FILE_NAME = "summary.json"
PILOT_GRADE_FILE_NAME = "grade.json"
PILOT_TRANSCRIPTS_DIRECTORY_NAME = "transcripts"
PILOT_MAIN_TRANSCRIPT_FILE_NAME = "main.jsonl"
PILOT_SUBAGENTS_DIRECTORY_NAME = "subagents"
DEFAULT_PILOT_TRIAL_COUNT = 1
SCRATCH_DIRECTORY_NAME = "scratch"
ATTEMPT_SUFFIX_TEMPLATE = "{trial_id}-a{attempt}"

PILOT_OUT_FLAG = "--pilot-out"
PILOT_TRIALS_FLAG = "--pilot-trials"

MINIMUM_BASELINE_CONTEXT_PER_REQUEST = 150_000
MINIMUM_SUBAGENT_SHARE = Fraction(40, 100)
MINIMUM_POOLED_PASS_SHARE = Fraction(4, 5)
MINIMUM_TASK_PASS_SHARE = Fraction(3, 5)
DEFAULT_LADDER_STEP = 1
PROFILE_GATE_ARM = "baseline"
PROFILE_PASS_WORD = "PASS"
PROFILE_FAIL_WORD = "FAIL"
PROFILE_GATES_PASS_EXIT_CODE = 0
PROFILE_GATES_FAIL_EXIT_CODE = 1
PROFILE_INPUT_EXIT_CODE = 2
PASS_OUTCOME = "pass"
TRIAL_LINE_KIND = "trial"
KIND_KEY = "kind"
HARNESS_KEY = "harness"
MANIFEST_FILE_NAME = "trials.jsonl"
RUN_LOGS_DIRECTORY_NAME = "run_logs"
RUN_LOG_SUFFIX = ".jsonl"
LADDER_ARM_SEPARATOR = "-s"
PERCENT_SCALE = 100
DRY_RUN_WORKER_COUNT = 2
WORD_SEPARATOR = " "
REASON_SEPARATOR = "; "
LINE_END = "\n"
