"""Constants for the check that keeps a mod's screen claims tied to the app itself."""

from __future__ import annotations

import re

PACKAGES_PREFIX = "packages/"
JSON_SUFFIX = ".json"
MODULES_KEY = "modules"
PLUGIN_MANIFEST_SUFFIX = "/.claude-plugin/plugin.json"
TEST_FILE_MARKER = ".test."
ALL_TEST_FOLDERS: frozenset[str] = frozenset({"e2e", "tests"})
VERIFY_SCRIPTS_PREFIX = ".agents/skills/verify/scripts/"
SCREEN_CALLS_RELATIVE_PATH = "e2e/desktop-app.json"
DRAWING_PATTERN = re.compile(
    r"""['"`]ui\.(?:render|\*)['"`]"""
    r"|\bui\.(?:open|resolve|status|toast)\s*\(|\btheme\.set\s*\("
)
MOD_MENTION_PATTERN = re.compile(r"\bAbovePrompt|\bui\.render\b|--plugin-dir\b")
ALL_SCANNED_SUFFIXES: frozenset[str] = frozenset(
    {
        ".cjs",
        ".cts",
        ".htm",
        ".html",
        ".js",
        ".jsx",
        ".mjs",
        ".mts",
        ".ps1",
        ".py",
        ".sh",
        ".ts",
        ".tsx",
    }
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
    r"|^[ \t]*(?:from|import)[ \t]+(?:playwright|pyppeteer|selenium)\b"
    r"""|\bplaywright(?:@[\w.^~-]+)?['"`,\s]{1,9}(?:screenshot|pdf)\b|--screenshot\b"""
    r"|\b(?:chromium|firefox|webkit)\s*\.\s*(?:connect|launch)"
    r"|\.\s*(?:screenshot|setContent|set_content)\s*\("
    r"|\bcreateCanvas\s*\(|\bImageDraw\b|\brenderTo(?:Static|String)",
    re.MULTILINE,
)
PICTURE_FILE_PATTERN = re.compile(
    r"""\.(?:avif|bmp|gif|jpe?g|pdf|png|svg|webp)\b|\.html?['"`]"""
)
MARKUP_PATTERN = re.compile(
    r"(?i:<!doctype)\b|<(?:html|body)(?:\s[^<>\n]{0,200})?>"
    r"|<(?:div|pre|span|svg|table)\b"
)
STYLED_MARKUP_PATTERN = re.compile(
    r"<[a-z]+\s[^<>]{0,200}?\b(?:class|color|fill|height|stroke|style|width)"
    r"""\s?=\s?["']?[^<>"'`]{0,200}(?:\$\{|['"`]\s?\+)"""
)
STAND_IN_PATTERN = re.compile(
    r"""createServer\s*\(|http\.Server\s*\(|serverInfo|['"`]tools/(?:call|list)['"`]"""
    r"|\b(?:nock|msw|sinon|McpServer|MockAgent|spyOn|stubGlobal|mocker\.patch"
    r"|monkeypatch\.setattr|unittest\.mock|unittest import mock"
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

SCREEN_COMMAND = (
    "node .agents/skills/verify/scripts/verify-desktop-app.mjs run --mod packages/<mod>"
)
DRAWING_HELPER_MESSAGE = (
    "defect: this file draws its own picture of a mod, which says nothing about the desktop app; "
    f"delete it and run `{SCREEN_COMMAND}`, which saves the app's own window"
)
STAND_IN_MESSAGE = (
    "defect: this file answers in place of the thing under test; delete it and drive the shipped app "
    f"and Claude Code with `{SCREEN_COMMAND}`"
)
MISSING_SCREEN_CALLS_MESSAGE = (
    "defect: the mod draws on screen and has no e2e/desktop-app.json, so CI never runs the "
    "desktop app on it; add the file with the list of tool calls that give the mod "
    f"something to draw, then run `{SCREEN_COMMAND}`"
)
