"""Configuration constants for the e-teamwork session spawn command."""

ROLE_ORCHESTRATOR = "orchestrator"
ROLE_WORKER = "worker"
ALL_ROLES = (ROLE_ORCHESTRATOR, ROLE_WORKER)
ALL_EFFORTS = ("low", "medium", "high", "xhigh", "max")
USE_WORKTREE_BY_ROLE = {ROLE_ORCHESTRATOR: False, ROLE_WORKER: True}
ALL_FIXED_FIELDS = (
    ("initiation", "user_asked"),
    ("context", "fresh"),
    ("wake_when_done", True),
)
ALL_CALL_KEYS = (
    "initiation",
    "title",
    "name",
    "context",
    "model",
    "effort",
    "use_worktree",
    "wake_when_done",
    "background",
    "prompt",
)
HANDLE_PATTERN = r"[a-z0-9-]{1,24}"
MAXIMUM_TITLE_CHARACTERS = 59
MINIMUM_BACKGROUND_CHARACTERS = 80
WORKER_RULES_FILENAME = "worker.md"
WORKER_RULES_LINE_PATTERN = r"Read (?P<path>.+[\\/]worker\.md) before anything else\."
WORKER_RULES_LINE_TEMPLATE = "Read {path} before anything else."
GOAL_LABEL = "Goal: "
ALL_DEEPSTACK_LABELS = (
    "SCOPE (role):",
    "EXAMPLES (illustration only):",
    "ZOOM-IN BLOCKER:",
)
READS_HEADING = "Read these files in order:"
STATE_HEADING = "State the parent verified:"
TEAM_HEADING_BY_ROLE = {
    ROLE_ORCHESTRATOR: "How the team runs here:",
    ROLE_WORKER: "Your track:",
}
CARRY_HEADING = "What every brief carries and where progress goes:"
LIMITS_HEADING = "Hard limits, quoted word for word from the user:"
DONE_HEADING = "Done for the first turn:"
TEAMWORK_FOLDER = ".teamwork"
ALL_TEAMWORK_READS = ("request.md", "ENV_QUIRKS.md", "progress.md")
PROGRESS_FILENAME = "progress.md"
TEAM_WORKFLOW_RELATIVE_PATH = ("reference", "team-workflow.md")
CARRY_LINES_BY_ROLE = {
    ROLE_ORCHESTRATOR: (
        (
            "Start each Worker as a session: run `python {script} build --role worker ...`"
            " and pass the printed JSON to `mcp__ccd_session__start_session` unchanged."
        ),
        "Each Worker logs one line per step to `{progress}`.",
    ),
    ROLE_WORKER: ("Log one line per step to `{progress}`.",),
}
ALL_DONE_TAIL_LINES = (
    (
        "Report in at most 40 lines with `Verdict`, `Changed files`,"
        " `Commands run / Receipt SHA`, and `Open risks`, then end your turn."
    ),
    (
        "Link each session you start as `[title](#local_...)`. Send follow-ups by session id."
        " Act on each completion note; do not poll."
    ),
)
DEFECT_HANDLE = "name: {value!r} must be 1 to 24 characters of [a-z0-9-]"
DEFECT_TITLE = "title: {length} characters; the limit is 59"
DEFECT_BACKGROUND = "background: {length} characters; the minimum is 80"
DEFECT_WORKER_LINE = "prompt: the first line must be `Read <absolute path>/worker.md before anything else.`"
DEFECT_GOAL = "prompt: no `Goal:` line"
DEFECT_DEEPSTACK = "prompt: no `{label}` line"
DEFECT_LIMITS = "prompt: no hard-limits part (`" + LIMITS_HEADING + "`)"
DEFECT_DONE = "prompt: no done-for-first-turn part (`" + DONE_HEADING + "`)"
DEFECT_WORKTREE = "use_worktree: must be {expected} for the {role} role"
DEFECT_FIXED_FIELD = "{key}: must be {expected!r}"
DEFECT_KEYS = "keys: missing {missing}, unexpected {unexpected}"
BRIEF_SEPARATOR = "\n\n"
JSON_INDENT = 2
STDIN_MARKER = "-"
PASS_LINE_TEMPLATE = "ok: {source}"
DEFECT_EXIT_CODE = 1
PASS_EXIT_CODE = 0
