"""Constants for the PreToolUse gate that keeps PR babysitting on one model per host.

Groups: the babysitter each host uses, the calls that count as babysitting,
the Codex rollout keys that hold the effort, and the deny reason.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from hooks_constants.cloud_graphql_gate_constants import ALL_GH_HELP_FLAGS
from hooks_constants.spawn_readiness_hook_constants import SCOPE_SETTLED_PREFIX


@dataclass(frozen=True)
class Babysitter:
    """The one model and effort that may babysit a pull request on a host.

    Attributes:
        model_word: The word that marks the model in its id, such as ``sonnet``.
        effort: The effort it runs at.
        spawn_step: How an agent on this host starts it in the background.
    """

    model_word: str
    effort: str
    spawn_step: str


CLAUDE_BABYSITTER = Babysitter(
    model_word="sonnet",
    effort="low",
    spawn_step='the Agent tool with model "sonnet", effort "low" and run_in_background true',
)
CODEX_BABYSITTER = Babysitter(
    model_word="sol",
    effort="low",
    spawn_step='spawn_agent with model "gpt-6.2-sol" and reasoning_effort "low"',
)
ANTIGRAVITY_BABYSITTER = Babysitter(
    model_word="helium",
    effort="high",
    spawn_step='run_command in the background: agy -p "<brief>" --model gemini-helium-high',
)
CLAUDE_MODEL_PREFIX = "claude-"
CODEX_MODEL_PREFIX = "gpt-"
MODEL_WORD_PATTERN = re.compile(r"[a-z]+")

GATE_HOOK_NAME = "pr_babysit_model_gate.py"
MODEL_KEY = "model"
EFFORT_KEY = "effort"
EFFORT_LEVEL_KEY = "level"
TRANSCRIPT_PATH_KEY = "transcript_path"
TURN_ID_KEY = "turn_id"
ROLLOUT_TYPE_KEY = "type"
ROLLOUT_PAYLOAD_KEY = "payload"
ROLLOUT_TURN_CONTEXT_TYPE = "turn_context"

SKILL_TOOL_NAME = "Skill"
SKILL_INPUT_KEY = "skill"
SKILL_NAMESPACE_SEPARATOR = ":"
BABYSIT_SKILL_PREFIX = "babysit"
READ_TOOL_NAME = "Read"
READ_PATH_INPUT_KEY = "file_path"
SUBSCRIBE_TOOL_SUFFIX = "__subscribe_pr_activity"
ALL_SHELL_COMMAND_INPUT_KEYS = ("command", "cmd")
INSTALLED_BABYSIT_GUIDE_PATTERN = re.compile(
    r"(?:~|\$home|\$\{home\}|[\\/]root|[\\/](?:home|users)[\\/][^\\/]+)"
    r"[\\/]\.(?:claude|codex|agents|gemini)[\\/].*(?:playbooks[\\/]babysit\.md|babysit[\\/]skill\.md)$",
    re.IGNORECASE,
)
INSTALLED_GUIDE_NAME_PATTERN = re.compile(
    r"(?:playbooks/babysit\.md|babysit/skill\.md)$", re.IGNORECASE
)
ALL_INSTALL_ROOT_VARIABLES = ("CLAUDE_CONFIG_DIR", "CODEX_HOME")
ALL_HOME_INSTALL_DIRECTORY_NAMES = (".claude", ".codex", ".agents", ".gemini")
ALL_FILE_READER_PROGRAM_NAMES = frozenset(
    {"bat", "cat", "gc", "get-content", "head", "less", "more", "nl", "sed", "tail", "type"}
)

SED_PROGRAM_NAME = "sed"
SED_IN_PLACE_OPTION_PATTERN = re.compile(r"-[a-hj-z]*i|--in-place")

BABYSIT_COMMAND_HINT_PATTERN = re.compile(
    r"babysit|watch-pr|\bpr\b|\brun\s+watch\b|/pulls/|/commits/", re.IGNORECASE
)
ALL_WATCH_PR_PROGRAM_NAMES = frozenset({"watch-pr", "watch-pr.cmd"})
ALL_WATCH_PR_INTERPRETER_NAMES = frozenset({"bash", "bun", "node", "sh"})
ALL_SINGLE_READ_WATCH_PR_OPTIONS = frozenset({"--status-only", "--help", "-h"})
ALL_WATCH_OFF_ARGUMENTS = frozenset({"--watch=false", "--watch=f", "--watch=0"})
COMMAND_LOOKUP_LENGTH = 2
ALL_COMMAND_LOOKUPS = frozenset({("command", "-v"), ("command", "-V")})
HEREDOC_PATTERN = re.compile(r"(?<!<)<<(?!<)")
ALL_SCRIPT_RUNNER_SUBCOMMANDS = frozenset({"run"})
QUOTED_TEXT_PATTERN = re.compile(r"""\"(?:\\.|[^\"\\])*\"|'[^']*'""", re.DOTALL)
QUOTED_LINE_BREAK = "; "
ALL_NON_READ_GH_OPTIONS = ALL_GH_HELP_FLAGS | {"-f", "-F", "--field", "--raw-field", "--input"}
ALL_PR_READ_COMMAND_PATHS = frozenset({("pr", "checks"), ("pr", "status"), ("pr", "view")})
PR_READ_ENDPOINT_PATTERN = re.compile(r"/pulls/[^/?]+|/commits/[^/]+/(?:check-runs|status)")
MINIMUM_BABYSIT_WAIT_SECONDS = 10.0

DENY_REASON_TEMPLATE = (
    "BLOCKED: only {model_word} at {effort} effort babysits a pull request here, and this agent runs "
    "{current_model}. Start a helper for it through {spawn_step}. Send this brief, filled in:\n"
    "Babysit pull request <url>. Follow the pstack poteto-mode Babysit playbook in drive mode and "
    "watch with its watch-pr script.\n"
    "Outcome: the pull request is ready to merge, or the blocker is named.\n"
    "On a blocker: stop and report it with its evidence.\n"
    f"{SCOPE_SETTLED_PREFIX} this one pull request, no merge.\n"
    "Then finish your other work. With none left, end your turn and leave the pull request to the "
    "helper; its report wakes you. If you cannot start a helper, report that to whoever started you."
)
