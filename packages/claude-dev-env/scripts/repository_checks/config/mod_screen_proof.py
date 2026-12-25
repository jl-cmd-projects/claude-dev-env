"""Constants for the check that keeps a mod's screen claims tied to the app itself."""

from __future__ import annotations

import re

PACKAGES_PREFIX = "packages/"
MODULES_KEY = "modules"
HOOKS_KEY = "hooks"
HOOK_FILE_SUFFIX = "/hooks/hooks.json"
PLUGIN_MANIFEST_SUFFIX = "/.claude-plugin/plugin.json"
ALL_PLUGIN_FILE_SUFFIXES = (HOOK_FILE_SUFFIX, PLUGIN_MANIFEST_SUFFIX)
TEST_FILE_PATTERN = re.compile(r"\.test\.[cm]?[jt]sx?$")
PLAIN_FILE_PATTERN = re.compile(r"(?:\.(?:json|md)|\.d\.ts|/(?:LICENSE|\.gitignore))$")
VERIFY_SCRIPTS_PREFIX = ".agents/skills/verify/scripts/"
SCREEN_CALLS_RELATIVE_PATH = "e2e/desktop-app.json"
DRAWING_PATTERN = re.compile(
    r"""['"`]ui\.(?:render|\*)['"`]"""
    r"|\bui\.(?:open|resolve|status|toast)\s*\(|\btheme\.set\s*\("
)
READ_PLACE_PATTERN = re.compile(r"\bAbovePrompt")
APP_JOB_FOLDER_PATTERN = re.compile(r"packages/(?!claude-dev-env/|\.)[^/]+/")
MOD_MENTION_PATTERN = re.compile(r"\bAbovePrompt|\bui\.render\b|--plugin-dir\b")
ALL_MODULE_SUFFIXES: frozenset[str] = frozenset(
    {".cjs", ".cts", ".js", ".jsx", ".mjs", ".mts", ".ts", ".tsx"}
)
ALL_IMPORT_ENDINGS = (
    "",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".mjs",
    "/index.ts",
    "/index.tsx",
    "/index.js",
)
BUILT_SUFFIX = ".js"
OWN_IMPORT_PATTERN = re.compile(
    r"""\b(?:from|import)\s*(?:\(\s*)?['"](\.[^'"\n]+)['"]"""
)
STRING_PATTERN = (
    r"""'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*"|`(?:\\[\s\S]?|[^`\\])*(?:`|\Z)"""
)
SEARCH_LITERAL_PATTERN = (
    r"(?:(?<=[(,=:\[!&|?;])|(?<=[(,=:\[!&|?;]\s)|(?<==>\s)|(?<=\n\s\s)|(?<=\breturn\s))"
    r"/(?![/*])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\[\n])+/"
)
LITERAL_OR_COMMENT_PATTERN = re.compile(
    rf"({STRING_PATTERN}|{SEARCH_LITERAL_PATTERN})"
    r"|(?<![^\s;,{}()])(?://.*|/\*[\s\S]*?(?:\*/|\Z))"
)
TYPE_IMPORT_PATTERN = re.compile(
    r"\b(?:import|export)(?:\s+type(?:\s*\{[^{}]*\}|\s*\*(?:\s*as\s+[\w$]+)?"
    r"|\s+[\w$]+)"
    r"|\s*\{\s*type\s+[\w$]+(?:\s+as\s+[\w$]+)?"
    r"(?:\s*,\s*type\s+[\w$]+(?:\s+as\s+[\w$]+)?)*(?:\s*,)?\s*\})"
    r"\s*from\s*['\"][^'\"\n]+['\"]"
    r"|\btypeof\s+import\s*\([^()]*\)"
    r"|\bimport\s*\([^()]*\)\s*\.\s*(?!catch\b|finally\b|then\b|\s)"
)

PICTURE_TOOL_PATTERN = re.compile(
    r"""(?:(?:\b(?:from|import|require|resolve)|\))\s*(?:\(\s*)?['"`]"""
    r"""|['"`][^'"`\n]{0,300}\bnode_modules/)"""
    r"(?:@playwright/test|(?:playwright|puppeteer)(?:-[a-z]+)*|selenium-webdriver)"
    r"""(?:[/@][\w./^~-]*)?['"`]"""
    r"""|\bplaywright(?:@[\w.^~-]+)?['"`,\s]{1,9}(?:screenshot|pdf)\b|--screenshot\b"""
    r"|\b(?:chromium|firefox|webkit)\s*\.\s*(?:connect|launch)"
    r"|\.\s*(?:screenshot|setContent)\s*\("
    r"|\bcreateCanvas\s*\(|\brenderTo(?:Static|String)"
)
PICTURE_FILE_PATTERN = re.compile(r"\.(?:avif|bmp|gif|html?|jpe?g|pdf|png|svg|webp)\b")
PLAIN_TARGET_PATTERN = re.compile(
    r"""\s*(?:[\w.]*\b(?:join|resolve)\s*\([\s\S]*,\s*)?"""
    r"""['"`][^'"`]*\.(?:json|jsonl|log|md|txt)['"`][\s,)]*"""
)
SAVING_CALL_PATTERN = re.compile(
    r"\bchild_process\b|\b(?:copyFile|execFile|spawn|symlink)"
    r"|(?:\btoFile|(?<!\.)\bexeca?|\bexec\w*Sync|\bcp(?:Sync)?|\blinkSync|\brename\w*)\s*\("
)
WRITE_TARGET_PATTERN = re.compile(
    r"\b(?=\w*(?:[wW]rite|appendFile))\w+\s*\("
    r"((?:[^(),]|\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\))*)"
)
MARKUP_PATTERN = re.compile(
    r"<[a-z]+\s[^<>]{0,200}?\b(?:class|color|fill|height|stroke|style|width)"
    r"""\s?=\s?["']?[^<>"'`]{0,200}(?:\$\{|['"`]\s?\+)"""
)
STAND_IN_PATTERN = re.compile(
    r"""createServer\s*\(|http\.Server\s*\(|serverInfo|['"`]tools/(?:call|list)['"`]"""
    r"|\b(?:nock|msw|sinon|McpServer|MockAgent|spyOn|stubGlobal"
    r"|(?:jest|vi|mock)\.(?:fn|mock|method|module))\b"
)

ALL_EARLIER_STAND_IN_PATHS: frozenset[str] = frozenset(
    {
        ".agents/skills/verify/scripts/stub-claude-api.mjs",
        "packages/session-strip/e2e/archive-server.mjs",
        "packages/session-strip/e2e/model.mjs",
        "packages/session-strip/e2e/notes-server.mjs",
        "packages/session-strip/e2e/plan-server.mjs",
    }
)
ALL_REVIEWED_PATHS: frozenset[str] = ALL_EARLIER_STAND_IN_PATHS | frozenset(
    {
        ".agents/skills/verify/scripts/desktop-app/observer/hooks/register.tsx",
        ".agents/skills/verify/scripts/verify-session-plugins.mjs",
        "packages/session-strip/e2e/before-after.mjs",
        "packages/session-strip/e2e/processes.mjs",
        "packages/session-strip/e2e/secrets.e2e.mjs",
        "packages/session-strip/e2e/session.mjs",
        "packages/session-strip/e2e/stage.mjs",
        "packages/session-strip/e2e/states.e2e.mjs",
        "packages/session-strip/e2e/sweeper.mjs",
        "packages/session-strip/e2e/teardown.e2e.mjs",
        "packages/session-strip/e2e/terminal.mjs",
        "packages/session-strip/e2e/waiting.e2e.mjs",
        "packages/session-strip/hooks/moves.ts",
        "packages/session-strip/hooks/view.ts",
    }
)

SCREEN_COMMAND = (
    "node .agents/skills/verify/scripts/verify-desktop-app.mjs run --mod packages/<mod>"
)
CONSTANTS_PATH = (
    "packages/claude-dev-env/scripts/repository_checks/config/mod_screen_proof.py"
)
FALSE_MATCH_ADVICE = (
    f"if it does neither, narrow the pattern it matched in {CONSTANTS_PATH}, "
    "where a reviewer sees it"
)
UNREVIEWED_FILE_MESSAGE = (
    "defect: this check finds no module of the mod that loads this file; if it shows how the "
    f"mod looks, delete it and run `{SCREEN_COMMAND}`, which saves the app's own window; if it "
    f"does not, or the mod ships it, add its path to ALL_REVIEWED_PATHS in {CONSTANTS_PATH}, "
    "where a reviewer sees it"
)
DRAWING_HELPER_MESSAGE = (
    "defect: this file draws or saves a picture or a page, which says nothing about how the "
    f"desktop app shows a mod; delete it and run `{SCREEN_COMMAND}`, which saves the app's own "
    f"window; {FALSE_MATCH_ADVICE}"
)
STAND_IN_MESSAGE = (
    "defect: this file mocks a call or answers as a server in place of the thing under test; "
    f"delete it and drive the shipped app and Claude Code with `{SCREEN_COMMAND}`; "
    f"{FALSE_MATCH_ADVICE}"
)
OUTSIDE_APP_JOB_MESSAGE = (
    "defect: the mod draws on screen from a folder that the desktop-app CI job does not "
    "run; move the mod to its own folder directly in packages/, then run "
    f"`{SCREEN_COMMAND}`"
)
UNREAD_PLACE_MESSAGE = (
    "defect: the mod draws on screen and never names AbovePrompt, the one place that "
    "verify-desktop-app.mjs reads; if it draws there too, name AbovePrompt in its hook; if "
    "it does not, teach that command to read the place this mod draws in, "
    f"add the place to READ_PLACE_PATTERN in {CONSTANTS_PATH}, then add "
    f"e2e/desktop-app.json and run `{SCREEN_COMMAND}`"
)
MISSING_SCREEN_CALLS_MESSAGE = (
    "defect: the mod draws on screen and has no e2e/desktop-app.json, so CI never runs the "
    "desktop app on it; add the file with the list of tool calls that give the mod "
    f"something to draw, then run `{SCREEN_COMMAND}`"
)
