/**
 * Named values the installer reads, kept out of the code that uses them.
 *
 * `install.mjs` holds the install pipeline; the tables below hold the data that
 * pipeline compares against, so a value has one home and one spelling.
 */

/**
 * Entry names the source walk keeps out of installed trees.
 *
 * Each name represents local metadata or build output.
 * A contributor who runs the test suites and then runs `node bin/install.mjs`
 * copies from a source tree carrying these entries, so skipping the names at
 * the walk keeps installed trees and the install manifest focused on runtime
 * files.
 */
export const SKIPPED_SOURCE_ENTRY_NAMES = new Set([
    '__pycache__',
    '.ruff_cache',
    '.pytest_cache',
    '.mypy_cache',
    'node_modules',
    '.DS_Store',
]);

/**
 * File extensions the source walk leaves behind, compared in lower case.
 *
 * Python writes a `.pyc` beside a module inside `__pycache__` and a `.pyo` under
 * an optimized run, and either can land outside a cache directory, so the
 * extension check stands alongside the name check.
 */
export const SKIPPED_SOURCE_FILE_EXTENSIONS = new Set(['.pyc', '.pyo']);

/**
 * The name shape a run backup directory carries under
 * `~/.claude/.claude-dev-env-pruned/`.
 *
 * The installer names each run backup from an ISO timestamp with every `:` and
 * `.` rewritten as `-`, for example `2026-07-25T18-04-11-923Z`. The retention
 * sweep removes only a direct child matching this shape, so a directory any
 * other tool or person left in the backup directory stays where it is.
 */
export const RUN_BACKUP_DIRECTORY_NAME_PATTERN =
    /^\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2}-\d{3}Z$/;

/**
 * Package subdirectory that holds the canonical skill and agent source trees.
 *
 * This package keeps those trees at `<package-root>/.agents/skills` and
 * `<package-root>/.agents/agents`. `packages/claude-dev-env/.claude/skills` and
 * `.claude/agents` are directory pointers to that home. A dependency package
 * may still keep `skills/` and `agents/` at its package root; the source
 * resolver tries this directory first and falls back to the package-root name.
 */
export const PACKAGE_AGENTS_HOME_DIRECTORY_NAME = '.agents';

export const SUBAGENT_MODEL_POLICY_FILE_NAME = 'subagent-model-policy.json';

/**
 * The directory name skill directories carry in a package source and under
 * the agents home.
 *
 * The copy loop reads `<package-root>/.agents/skills` (or `<package-root>/skills`
 * when a dependency still ships that layout) and writes `~/.agents/skills`.
 * Claude Code still looks up skills at `~/.claude/skills`, which the installer
 * fills with one directory link per skill in that agents-home folder. A skill
 * whose SKILL.md sets `disable-model-invocation: true` is copied to
 * `~/.claude/skills` alone and kept out of the agents home, so Codex and other
 * scanners that ignore the flag never load it on their own; named-only skills
 * are listed in `~/.gemini/config/skills.json`, and Antigravity Desktop
 * `hub-2.42.0` omits skills with `disable-model-invocation: true` from `<skills>`.
 * The
 * dependency walk reads the resolved skills source, the retired-skill prune
 * reads the installed skill directories, and the per-root stale-file prune
 * names the agents-home folder as one of its roots. One spelling serves every
 * one of them, so the copy destination and the prune target stay the same
 * directory.
 */
export const MANAGED_SKILLS_DIRECTORY_NAME = 'skills';

/**
 * The directory name agent definition files carry in a package source and under
 * the agents home.
 *
 * The copy loop reads `<package-root>/.agents/agents` (or `<package-root>/agents`
 * when a dependency still ships that layout) and writes `~/.agents/agents`.
 * Claude Code still looks up agents at `~/.claude/agents`, which the installer
 * publishes as a directory pointer to that agents-home folder.
 */
export const MANAGED_AGENTS_DIRECTORY_NAME = 'agents';

/**
 * The directory name hook scripts carry in a package source and under
 * the agents home.
 *
 * The copy loop reads `<package-root>/.agents/hooks` (or `<package-root>/hooks`
 * for a dependency with the legacy layout) and writes `~/.agents/hooks`.
 * Claude and Codex lookup paths point at that canonical directory.
 */
export const MANAGED_HOOKS_DIRECTORY_NAME = 'hooks';
export const MANAGED_NATIVE_HOOK_NODE_LAUNCHER = 'managed_native_hook_launcher.mjs';
export const MANAGED_NATIVE_HOOK_SHELL_LAUNCHER = 'managed_native_hook_launcher.sh';

/**
 * The directory name reusable scripts carry in a package source and under the
 * agents home.
 */
export const MANAGED_SCRIPTS_DIRECTORY_NAME = 'scripts';

/**
 * Directory name Codex uses for installed hook scripts.
 */
export const CODEX_HOOKS_DIRECTORY_NAME = 'hooks';

/**
 * The `~/.claude` file name that holds the user's harness settings.
 *
 * The hook merge writes it, the retired-hook prune rewrites it, and the uninstall
 * purge rewrites it, so all three reach the file through one name.
 */
export const SETTINGS_FILE_NAME = 'settings.json';

/**
 * The home-directory file name `install_mypy_ini.mjs` writes.
 *
 * mypy reads its configuration from the home directory, so this is the one file
 * the installer writes outside `~/.claude`. The install records the path and the
 * uninstall containment guard names it as a permitted location, so `--uninstall`
 * removes the file the install created.
 */
export const MYPY_INI_FILE_NAME = '.mypy.ini';

/**
 * Environment variable Codex uses for its config home. When unset, Codex reads
 * `~/.codex`. The installer copies shipped exec-policy files into
 * `<that home>/rules`.
 */
export const CODEX_HOME_ENVIRONMENT_VARIABLE = 'CODEX_HOME';

/**
 * Directory name Codex uses under the user home when `CODEX_HOME` is unset.
 */
export const DEFAULT_CODEX_DIRECTORY_NAME = '.codex';

/**
 * Directory name under the Codex home that holds `*.rules` exec-policy files.
 * Codex loads every file in that directory; see `load_exec_policy` in Codex.
 */
export const CODEX_RULES_DIRECTORY_NAME = 'rules';

/**
 * Package subdirectory that holds the shipped Codex exec-policy files. The
 * installer copies this tree into the Codex rules directory, not into
 * `~/.claude/`.
 */
export const CODEX_RULES_PACKAGE_DIRECTORY_NAME = 'codex-rules';

/**
 * Shipped exec-policy file name. A distinct name keeps a local `default.rules`
 * file in place.
 */
export const CODEX_RULES_SHIPPED_FILE_NAME = 'claude-dev-env.rules';

/**
 * Directory name Cursor uses under the user home for editor config.
 */
export const DEFAULT_CURSOR_DIRECTORY_NAME = '.cursor';

/**
 * Directory name for rule files, under the Cursor home and under the agents home.
 */
export const CURSOR_RULES_DIRECTORY_NAME = 'rules';

/**
 * Windows Python launcher command the installer may bake into hook settings.
 */
export const WINDOWS_PYTHON_LAUNCHER_COMMAND = 'py -3';

/**
 * Maximum time each Python interpreter probe may run during detection.
 */
export const PYTHON_PROBE_TIMEOUT_MILLISECONDS = 10_000;
export const ADDITIONAL_SETTINGS_BLOB_PREFIX = 'settings-';
export const CODEX_NATIVE_ROUTING_MATCHER = 'multi_agent_v1__spawn_agent';
export const CODEX_TASK_STOP_SCRIPT = 'open_tasks_stop_gate.py';
export const ALL_CODEX_NATIVE_STOP_HOOK_SCRIPT_NAMES = new Set([CODEX_TASK_STOP_SCRIPT]);
export const ALL_CODEX_EXCLUDED_USER_PROMPT_SUBMIT_HOOK_SCRIPT_NAMES = new Set([
    'chosen_account_gate.py',
    'turn_review_gate.py',
]);
export const CODEX_RECALL_SCRIPT = 'compaction_recall_prompt.py';
export const ALL_CODEX_NATIVE_SESSION_START_HOOK_SCRIPT_NAMES = new Set([CODEX_RECALL_SCRIPT]);
export const ALL_CODEX_NATIVE_POST_TOOL_USE_HOOK_SCRIPT_NAMES = new Set([
    'owned_pr_review_loop.py',
]);
export const CODEX_SHELL_TOOL_MATCHER = 'Bash|PowerShell';
export const CURSOR_HOOKS_FILE_NAME = 'hooks.json';
export const CURSOR_HOOKS_SCHEMA_VERSION = 1;
export const CURSOR_HOOK_TIMEOUT_SECONDS = 10;
export const CURSOR_GUIDANCE_HOOK_RELATIVE_PATH = Object.freeze(['session', 'cursor_agents_guidance.py']);
export const CURSOR_OPEN_TASKS_HOOK_RELATIVE_PATH = Object.freeze(['blocking', 'open_tasks_stop_gate.py']);
export const CLOSING_QUESTION_ROUND_HOOK_RELATIVE_PATH = Object.freeze(['blocking', 'closing_question_round_gate.py']);
export const REVIEW_RECORDER_HOOK_RELATIVE_PATH = Object.freeze(['lifecycle', 'push_review_record.py']);
export const ALL_PROFILE_STOP_GATE_HOOK_RELATIVE_PATHS = Object.freeze([
    CURSOR_OPEN_TASKS_HOOK_RELATIVE_PATH,
    CLOSING_QUESTION_ROUND_HOOK_RELATIVE_PATH,
]);
export const CURSOR_SESSION_START_EVENT = 'sessionStart';
export const CURSOR_BEFORE_SUBMIT_PROMPT_EVENT = 'beforeSubmitPrompt';
export const CURSOR_STOP_EVENT = 'stop';
export const CURSOR_NATIVE_EVENT_NAME_BY_LEGACY_NAME = Object.freeze({
    SessionStart: CURSOR_SESSION_START_EVENT,
    SessionEnd: 'sessionEnd',
    UserPromptSubmit: CURSOR_BEFORE_SUBMIT_PROMPT_EVENT,
    Stop: CURSOR_STOP_EVENT,
    SubagentStop: 'subagentStop',
    PreToolUse: 'preToolUse',
    PostToolUse: 'postToolUse',
    PreCompact: 'preCompact',
});
export const ALL_CURSOR_LIFECYCLE_EVENT_NAMES = new Set([
    CURSOR_SESSION_START_EVENT,
    'sessionEnd',
    CURSOR_BEFORE_SUBMIT_PROMPT_EVENT,
    CURSOR_STOP_EVENT,
    'subagentStop',
    'preCompact',
]);
export const ANTIGRAVITY_CONFIG_DIRECTORY_PARTS = Object.freeze(['.gemini', 'config']);
export const ANTIGRAVITY_HOOKS_FILE_NAME = 'hooks.json';
export const ANTIGRAVITY_SKILLS_MANIFEST_FILE_NAME = 'skills.json';
export const ANTIGRAVITY_HOOKS_ENTRY_NAME = 'claude-dev-env';
export const ANTIGRAVITY_HOOK_BRIDGE_SCRIPT_NAME = 'antigravity_hook_bridge.py';
export const ANTIGRAVITY_HOOK_TIMEOUT_SECONDS = 30;
