"""Constants for the check that keeps a mod's screen claims tied to the app itself."""

from __future__ import annotations

import re

HOOKS_FILE_NAME = "hooks.json"
HOOKS_DIRECTORY_NAME = "hooks"
MODULES_KEY = "modules"
TEST_FILE_MARKER = ".test."
VERIFY_SCRIPTS_PREFIX = ".agents/skills/verify/scripts/"
SCREEN_CALLS_RELATIVE_PATH = "e2e/desktop-app.json"
DRAWING_HOOK_PATTERN = re.compile(r"""['"]ui\.render['"]""")
ALL_SCANNED_SUFFIXES: frozenset[str] = frozenset(
    {".cjs", ".html", ".js", ".jsx", ".mjs", ".mts", ".py", ".ts", ".tsx"}
)

DRAWING_HELPER_PATTERN = re.compile(
    r"playwright|puppeteer|createCanvas|ImageDraw|renderToStatic"
    r"|<!doctype|<html|<(?:div|span)\b",
    re.IGNORECASE,
)
STAND_IN_PATTERN = re.compile(
    r"""createServer\s*\(|serverInfo|['"]tools/list['"]"""
    r"|\b(?:nock|msw|sinon|unittest\.mock|(?:jest|vi|mock)\.(?:fn|mock|method|module))\b"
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
    "draws its own picture of a mod, which says nothing about the desktop app; "
    f"delete it and run `{SCREEN_COMMAND}`, which saves the app's own window"
)
STAND_IN_MESSAGE = (
    "answers in place of the thing under test; delete it and drive the shipped app "
    f"and Claude Code with `{SCREEN_COMMAND}`"
)
MISSING_SCREEN_CALLS_MESSAGE = (
    "the mod draws on screen and has no e2e/desktop-app.json, so CI never runs the "
    "desktop app on it; add the file with the list of tool calls that give the mod "
    f"something to draw, then run `{SCREEN_COMMAND}`"
)
