"""End-to-end test of the mod screen proof check through the policy command."""

from __future__ import annotations

import re
import sys
from pathlib import Path

_TESTS_DIRECTORY = Path(__file__).resolve().parent
if str(_TESTS_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIRECTORY))

from repository_policy_test_support import (
    commit_tracked_files,
    run_policy,
    seed_clean_repository,
    write_text,
)

_NAMES_A_MODULE = '{ "modules": ["./register.tsx"] }'
_MOD_FILES = {
    "packages/strip/hooks/hooks.json": _NAMES_A_MODULE,
    "packages/strip/hooks/register.tsx": (
        "import { icon } from '../src/icon'\nimport { dot } from '../src/dot.js'\n"
        "import { TOOLS } from './places.ts'\n"
        "on('ui.render', { component: 'AbovePrompt' }, draw)"
    ),
    "packages/strip/hooks/places.ts": "export const TOOLS = ['pytest', 'jest', 'playwright']",
    "packages/strip/e2e/desktop-app.json": "[]",
}
_FILES_TO_LEAVE_ALONE = {
    ".agents/skills/verify/scripts/observer/hooks/hooks.json": _NAMES_A_MODULE,
    ".agents/skills/verify/scripts/observer/hooks/register.tsx": "on('ui.render', save)",
    ".agents/skills/verify/scripts/stub-claude-api.mjs": "createServer(answer('strip'))",
    ".agents/skills/verify/scripts/verify-registry.mjs": "createServer(answer)",
    ".agents/skills/verify/scripts/verify-status-page.mjs": "import { chromium } from 'playwright'",
    "packages/page/hooks/hooks.json": '{ "hooks": {} }',
    "packages/page/tests/page.test.js": "html('<div>a</div>')",
    "packages/quiet/e2e/words.mjs": "refuse('ui.render')",
    "packages/quiet/hooks/hooks.json": _NAMES_A_MODULE,
    "packages/quiet/hooks/register.tsx": "on('tool.call', keep)",
    "packages/strip/.vscode/settings.json": '{ "modules": "all" } // a note',
    "packages/strip/deep.json": "[" * 200_000,
    "packages/strip/e2e/README.md": "This mod has no playwright script.",
    "packages/strip/e2e/run.sh": "npx playwright test",
    "packages/strip/e2e/session.mjs": "import { createServer } from 'node:http'; knock(); jest.fnord; '<divider> tools/list'; i<body.length",
    "packages/strip/hooks/redact.test.ts": "redact('<body><div>key</div></body>', `<pre>key: ${KEY}</pre>`)",
    "packages/strip/hooks/places.test.ts": "expect(kindOf(['jest', 'playwright'])).toBe('Tests')",
    "packages/strip/src/dot.ts": "export const dot = `<svg r=\"${SIZE}\">`",
    "packages/strip/src/icon.tsx": "import './mark'\nexport const icon = <svg><circle/></svg>",
    "packages/strip/src/mark/index.ts": "export const mark = `<svg width=\"${SIZE}\">`",
    "packages/strip/src/rows.ts": "read<Table, { id: string }>(rows)",
    "packages/page/skills/sample/template/hooks/hooks.json": _NAMES_A_MODULE,
    "packages/page/skills/sample/template/hooks/register.tsx": "on('tool.call', keep)",
    "packages/page/tests/shots.mjs": "import { chromium } from 'playwright'",
    "packages/strip/tests/list.json": '{ "modules": ["./list.md", 3] }',
}
_DRAWING_HELPERS = {
    ".agents/skills/verify/scripts/stub-claude-api.mjs": "createServer(answer(`<div>${row}</div>`, 'strip'))",
    ".agents/skills/verify/scripts/look.mjs": "import puppeteer from 'puppeteer'; show('AbovePrompt')",
    "packages/strip/e2e/frame.js": "const page = '<html lang=en>'",
    "packages/strip/e2e/look.mts": "import puppeteer from 'puppeteer'",
    "packages/strip/e2e/markup.jsx": "renderToStaticMarkup(strip)",
    "packages/strip/e2e/page.htm": "<body>",
    "packages/strip/e2e/page.html": "<!DOCTYPE html>",
    "packages/strip/e2e/paint.py": "ImageDraw.Draw(image)",
    "packages/strip/e2e/paint.ts": "createCanvas(320, 40)",
    "packages/strip/e2e/picture.cts": "renderToString(strip)",
    "packages/strip/e2e/picture.mjs": "const picture = `<svg>${row}</svg>`",
    "packages/strip/e2e/render.mjs": 'const htmlOf = node => `<span style="${style}">${inside}</span>`',
    "packages/strip/e2e/shots.cjs": "const { chromium } = require('playwright')",
    "packages/strip/e2e/shots.ps1": "chrome --screenshot=strip.png strip.txt",
    "packages/strip/e2e/shots.py": "from selenium import webdriver",
    "packages/strip/e2e/shots.sh": "npx playwright screenshot page",
    "packages/strip/e2e/rows.mjs": "`<table>${rows}</table>`",
    "packages/strip/e2e/screen.mjs": '`<pre style="font:${font}">`',
    "packages/strip/e2e/joined.mjs": "'<div>' + row + '</div>'",
    "packages/strip/e2e/newest.sh": "npx playwright@latest screenshot page",
    "packages/strip/e2e/split.mjs": "`<div\\n  style=${style}>`",
    "packages/strip/e2e/subpath.mjs": "import { chromium } from 'playwright/test'",
    "packages/strip/e2e/installed.mjs": "import { chromium } from '/opt/lib/node_modules/playwright/index.mjs'",
    "packages/strip/e2e/loaded.cjs": "createRequire(here)('playwright')",
    "packages/strip/e2e/named.mjs": "const TOOL = '/opt/lib/node_modules/playwright'",
    "packages/strip/e2e/spawned.mjs": "spawn('npx', ['playwright', 'screenshot', page])",
    "packages/strip/hooks/shots.test.ts": "import { chromium } from 'playwright'",
    "packages/strip/hooks/look.test.mjs": "const { chromium } = await import(TOOL); await chromium.launch()",
    "packages/strip/hooks/saved.test.mjs": "await tab.setContent(PAGE); await tab.screenshot({ path })",
    "packages/strip/hooks/draw.test.mjs": "await sharp(Buffer.from(strip)).toFile('strip.png')",
    "packages/strip/e2e/annotate.mjs": "execFileSync('convert', ['xc:white', '-annotate', '0', '4 done', 'strip.png'])",
    "packages/strip/e2e/styled.mjs": "writeFileSync('strip.html', row)",
    "packages/strip/hooks/picture.test.ts": "expect('<div style=\"' + look + '\">').toBe(picture)",
    "packages/strip/hooks/bars.test.ts": "`<svg><rect width=\"${wide}\"/></svg>`",
    "packages/strip/hooks/render.mjs": "const page = '<!doctype html>'",
    "packages/strip/hooks/register.e2e.test.tsx": "expect(`<div style=${look}>`).toBe(picture)",
}
_STAND_INS = {
    ".agents/skills/verify/scripts/second-api.mjs": "run('--plugin-dir'); createServer (answer)",
    "packages/strip/e2e/archive.mjs": "reply({ serverInfo })",
    "packages/strip/e2e/fake-agent.mjs": "new MockAgent()",
    "packages/strip/e2e/fake-call.mjs": "jest.fn()",
    "packages/strip/e2e/fake-global.mjs": "vi.stubGlobal('fetch', answer)",
    "packages/strip/e2e/fake-host.mjs": "nock(host)",
    "packages/strip/e2e/fake-method.mjs": "mock.method(api, 'send')",
    "packages/strip/e2e/fake-module.mjs": "mock.module('./api.mjs')",
    "packages/strip/e2e/fake-patch.py": "from unittest.mock import patch",
    "packages/strip/e2e/fake-patcher.py": "mocker.patch('api.send')",
    "packages/strip/e2e/fake-python.py": "from unittest import mock",
    "packages/strip/e2e/fake-reply.mjs": "import { http } from 'msw'",
    "packages/strip/e2e/fake-setting.py": "monkeypatch.setattr(api, 'send', answer)",
    "packages/strip/e2e/fake-spied.mjs": "jest.spyOn(api, 'send')",
    "packages/strip/e2e/fake-spy.mjs": "sinon.stub(api)",
    "packages/strip/e2e/fake-whole.mjs": "vi.mock('./api.mjs')",
    "packages/strip/e2e/notes.mjs": 'if (method === "tools/list") answer()',
    "packages/strip/e2e/host.mjs": "new http.Server(answer)",
    "packages/strip/e2e/kit.mjs": "new McpServer(kit)",
    "packages/strip/e2e/calls.mjs": "if (method === `tools/call`) answer()",
    "packages/strip/hooks/server.mjs": "createServer(answer)",
    "packages/strip/e2e/plan.mjs": "const RESULTS = { 'tools/list': () => ({ tools: [] }) }",
}
_OWN_PICTURE = "defect: this file draws its own picture of a mod"
_STAND_IN = "defect: this file answers in place of the thing under test"
_NO_APP_RUN = "defect: the mod draws on screen and has no e2e/desktop-app.json"


def _commit_files(tmp_path: Path, all_files: dict[str, str]) -> Path:
    repository_root = seed_clean_repository(tmp_path / "repo")
    for each_path, each_text in all_files.items():
        write_text(repository_root / each_path, each_text)
    commit_tracked_files(repository_root)
    return repository_root


def _assert_refused(repository_root: Path, message_by_path: dict[str, str]) -> None:
    exit_code, stdout_text, _stderr_text = run_policy(repository_root)
    all_lines = stdout_text.splitlines()
    assert exit_code == 1
    assert [re.split("[,;] ", each_line)[0] for each_line in all_lines] == [
        f"mod-screen-proof: {each_path}: {each_message}"
        for each_path, each_message in sorted(message_by_path.items())
    ]
    assert all("verify-desktop-app.mjs run --mod" in each for each in all_lines)


def test_should_pass_a_mod_whose_look_the_app_proves(tmp_path: Path) -> None:
    repository_root = _commit_files(tmp_path, {**_MOD_FILES, **_FILES_TO_LEAVE_ALONE})
    assert run_policy(repository_root)[:2] == (0, "")


def test_should_refuse_every_drawing_helper_and_new_stand_in(tmp_path: Path) -> None:
    _assert_refused(
        _commit_files(tmp_path, {**_MOD_FILES, **_DRAWING_HELPERS, **_STAND_INS}),
        dict.fromkeys(_DRAWING_HELPERS, _OWN_PICTURE)
        | dict.fromkeys(_STAND_INS, _STAND_IN),
    )


def test_should_refuse_a_drawing_mod_that_the_app_never_runs(tmp_path: Path) -> None:
    all_files = {
        **_MOD_FILES,
        "packages/tray/hooks/hooks.json": _NAMES_A_MODULE,
        "packages/tray/hooks/register.tsx": 'on("ui.render", draw)',
        "packages/dusk/hooks/hooks.json": _NAMES_A_MODULE,
        "packages/dusk/hooks/register.tsx": "$.theme.set({ colors })",
        "packages/light/hooks/hooks.json": _NAMES_A_MODULE,
        "packages/light/hooks/register.tsx": "$.ui.status('build green')",
        "packages/whole/hooks/hooks.json": _NAMES_A_MODULE,
        "packages/whole/hooks/register.tsx": "on('*', async ($, e) => $.ui.resolve(e))",
        "packages/tail/settings/mod.json": '{ "modules": ["../lib/register.tsx"] }',
        "packages/tail/lib/register.tsx": "on('ui.render', draw)",
        "packages/tick/hooks/hooks.json": _NAMES_A_MODULE,
        "packages/tick/hooks/register.tsx": "import { draw } from '../src/draw'",
        "packages/tick/src/draw.tsx": "on(`ui.render`, draw)",
        "packages/kit/samples/tock/.claude-plugin/plugin.json": "{}",
        "packages/kit/samples/tock/a/b/hooks.json": _NAMES_A_MODULE,
        "packages/kit/samples/tock/a/b/register.tsx": "on('ui.render', draw)",
        "packages/lone/hooks.json": _NAMES_A_MODULE,
        "packages/lone/register.tsx": "on('ui.render', draw)",
    }
    del all_files["packages/strip/e2e/desktop-app.json"]
    _assert_refused(
        _commit_files(tmp_path, all_files),
        dict.fromkeys(
            (
                "packages/dusk",
                "packages/kit/samples/tock",
                "packages/light",
                "packages/lone",
                "packages/strip",
                "packages/tail",
                "packages/tick",
                "packages/tray",
                "packages/whole",
            ),
            _NO_APP_RUN,
        ),
    )


def test_should_read_past_a_deleted_file_and_a_stray_byte(tmp_path: Path) -> None:
    gone_path = "packages/strip/e2e/gone.mjs"
    shots_path = "packages/strip/e2e/shots.cjs"
    repository_root = _commit_files(
        tmp_path, {**_MOD_FILES, gone_path: "", shots_path: ""}
    )
    (repository_root / gone_path).unlink()
    (repository_root / shots_path).write_bytes(b"\xff require('playwright')")
    _assert_refused(repository_root, {shots_path: _OWN_PICTURE})
