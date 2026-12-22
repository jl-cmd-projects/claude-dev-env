"""Constants for reading the pull request a tool call opens."""

import re

READ_SECONDS = 15
WINDOWS_PLATFORM = "win32"
GIT_BASH_DRIVE_PATTERN = re.compile(r"(?<![\w./:~-])/([a-zA-Z])/")
GIT_BASH_TEMPORARY_PATTERN = re.compile(r"(?<![\w./:~-])/tmp(?=/)")
HERE_DOCUMENT_READ_PATTERN = re.compile(r"\$\(\s*cat\s*<<-?\s*(['\"]?)(?P<tag>\w+)\1\s*\)")
HERE_DOCUMENT_TEMPLATE = r"<<-?\s*['\"]?{tag}['\"]?[^\n]*\n(.*?)\n[ \t]*{tag}[ \t]*(?:\n|$)"
HERE_DOCUMENT_OPENER_TEMPLATE = r"<<-?\s*['\"]?{tag}['\"]?(?!\w)"
NAME_MENTION_TEMPLATE = r"(?<![\w.-]){name}(?![\w.-])"
FILE_READ_PATTERN = re.compile(
    r"\$\(\s*(?:cat\s+|<\s*)(?P<name>[^\s()]+)\s*\)|`\s*cat\s+(?P<quoted>[^\s`]+)\s*`"
)
NAME_SEPARATOR = "/"
EXPANSION_PATTERN = re.compile(r"\s*(?:\$[\w({]|@\S+$)")
UNRESOLVED_EXPANSION_PATTERN = re.compile(r"(?:\$[\w({@*#?$!-]|`)")
GH_PROGRAM = "gh"
BODY_INPUT_NAME = "body"
BODY_FILE_INPUT_PREFIX = "body=@"
LONG_OPTION_PREFIX = "--"
SHORT_OPTION_WIDTH = 2
ALL_FIELD_SPELLING_TYPES = {"--field": True, "-F": True, "--raw-field": False, "-f": False}
BRANCH_MOVE_PATTERN = re.compile(
    r"git (?:commit|switch|checkout|merge|cherry-pick|reset|rebase|pull|am|revert)(?![\w-])"
    r"|gh pr checkout\b"
)
OWN_CALL_REASON = (
    "This command also commits or changes the branch, so the check cannot read the pull request yet."
    " Run those steps first, then open the pull request or mark it ready in a call of its own."
)
ALL_HELP_OPTIONS = frozenset({"--help", "-h"})
ALL_FIELD_NAMES = ("base", "head", "title")
ALL_WORKFLOW_RUN_WORDS = ["workflow", "run"]
ALL_API_WORDS = ["api"]
DISPATCH_PATH_PATTERN = re.compile(r"repos/([^/]+/[^/]+)/actions/workflows/[^/]+/dispatches/?$")
ALL_INPUT_OPTIONS = frozenset({"--input"})
STANDARD_INPUT_NAME = "-"
ALL_OPENING_INPUT_NAMES = frozenset({"head", "title"})
FIELD_OPTION_PATTERN = re.compile(r"^--(?:raw-)?field=")
ALL_REMOTE_WORDS = ("git", "config", "--get-regexp", r"^remote\..*\.(url|gh-resolved)$")
URL_END_PATTERN = re.compile(r"\.git$", re.MULTILINE)
GH_DEFAULT_REMOTE_END = ".gh-resolved base"
ORIGIN_REMOTE = "origin"
ALL_DEFAULT_BASES = ("HEAD", "main")
HEAD_OWNER_SEPARATOR = ":"
ALL_REMOTE_URL_WORDS = ("git", "remote", "get-url")
ALL_CURRENT_BRANCH_WORDS = ("git", "branch", "--show-current")
GITHUB_HOST = "github.com"
DOUBLE_QUOTED_PART_PATTERN = re.compile(r"""'[^']*'|"(?:\\.|[^"\\])*"|\\.""", re.DOTALL)
ESCAPED_EXPANSION_PATTERN = re.compile(r"\\([\\$`])")
ALL_SINGLE_SCRIPT_WORD_PROGRAM_NAMES = frozenset({"bash", "sh", "zsh", "dash", "ksh"})
REDIRECTION_OPERATOR_PATTERN = re.compile(r"&>>?|>>|>&|>\||>|<&|<<<|<")
ALL_EXPANSION_OPENERS = ("$", "`")
ALL_SINGLE_QUOTE_SPECIALS = ("'",)
ALL_DOUBLE_QUOTE_SPECIALS = ("`", "$", "\\", '"')
CMD_PROGRAM_NAME = "cmd"
VARIABLE_OPENER = "$"
PAYLOAD_WORD_PATTERN = re.compile(r"""[\s='"]""")
ALL_CMD_SPECIAL_CHARACTERS = ("%", "!", "^", "$", "`")
FIXED_PATH_PATTERN = re.compile(r"/|~/|[A-Za-z]:[\\/]")
TYPED_FIXED_PATH_PATTERN = re.compile(r"/|[A-Za-z]:[\\/]")
GROUP_CHARACTERS = "(){};"
ALL_GROUP_EDGES = ("(", ")", "{")
ALL_LEADING_KEYWORDS = frozenset(
    {"if", "elif", "else", "then", "do", "while", "until", "!", "time", "command", "builtin", "{"}
)
ASSIGNMENT_PATTERN = re.compile(r"[A-Za-z_]\w*(?:\[[^\]]*\])?\+?=|\{\w+\}$")
LEADING_REDIRECTION_PATTERN = re.compile(r"\d*(?:&>>?|>>|>&|>\||<&|<>|<<<|<<-|<<|<|>)")
OPTION_OPENER = "-"
RUN_SCRIPT_MARK = "workflow"
CALLER_SHELL_PROGRAM_NAME = "eval"
ALL_UNRESOLVED_MARKS = frozenset("$`")
ALL_COMPOUND_WORDS = frozenset(
    {"for", "while", "until", "select", "function", "do", "(", ")", "{", "}"}
)
ALL_GROUP_OPENERS = ("(", "{")
GROUP_OPENER = "("
FUNCTION_MARK = "()"
ALL_FOLDER_MOVE_PROGRAM_NAMES = frozenset(
    {"cd", "pushd", "popd", "chdir", "sl", "set-location", "push-location", "pop-location"}
)
ALL_FOLDER_MOVE_FLAGS = (
    (re.compile(r"-execdir$|-okdir$|--chdir"), ""),
    (re.compile(r"-[A-Za-z0-9]*C"), "env"),
    (re.compile(r"-[A-Za-z]*D"), "sudo"),
)
