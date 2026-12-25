"""Constants for the check that keeps a mod's screen claims tied to the app itself."""

from __future__ import annotations

import re

PACKAGES_PREFIX = "packages/"
JSON_SUFFIX = ".json"
MODULES_KEY = "modules"
PLUGIN_MANIFEST_SUFFIX = "/.claude-plugin/plugin.json"
TEST_FILE_PATTERN = re.compile(r"\.test\.[cm]?[jt]sx?$")
PLAIN_FILE_PATTERN = re.compile(r"(?:\.(?:json|md)|\.d\.ts|/(?:LICENSE|\.gitignore))$")
VERIFY_SCRIPTS_PREFIX = ".agents/skills/verify/scripts/"
SCREEN_CALLS_RELATIVE_PATH = "e2e/desktop-app.json"
DRAWING_PATTERN = re.compile(
    r"""['"`]ui\.(?:render|\*)['"`]"""
    r"|\bui\.(?:open|resolve|status|toast)\s*\(|\btheme\.set\s*\("
)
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
SAVING_CALL_PATTERN = re.compile(
    r"(?:\b\w*[wW]rite\w*|\btoFile|\bexecFile|(?<!\.)\bexec|\bexec\w*Sync|\bspawn\w*)\s*\("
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
        "packages/session-strip/hooks/calls.ts",
        "packages/session-strip/hooks/helpers.ts",
        "packages/session-strip/hooks/journal.ts",
        "packages/session-strip/hooks/places.ts",
        "packages/session-strip/hooks/plain.ts",
        "packages/session-strip/hooks/steps.ts",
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
    "defect: this check finds no module of the mod that imports this file; if it shows how the "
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
MISSING_SCREEN_CALLS_MESSAGE = (
    "defect: the mod draws on screen and has no e2e/desktop-app.json, so CI never runs the "
    "desktop app on it; add the file with the list of tool calls that give the mod "
    f"something to draw, then run `{SCREEN_COMMAND}`"
)
