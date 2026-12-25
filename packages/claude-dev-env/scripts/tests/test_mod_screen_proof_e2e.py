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
_DRIVER_SCRIPTS = "packages/claude-dev-env/.agents/skills/mod-in-desktop-app/scripts"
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
    f"{_DRIVER_SCRIPTS}/desktop-app/observer/hooks/hooks.json": _NAMES_A_MODULE,
    f"{_DRIVER_SCRIPTS}/desktop-app/observer/hooks/register.tsx": "on('ui.render', save)",
    ".agents/skills/verify/scripts/stub-claude-api.mjs": "createServer(answer('strip'))",
    ".agents/skills/verify/scripts/verify-registry.mjs": "createServer(answer)",
    ".agents/skills/verify/scripts/verify-status-page.mjs": "import { chromium } from 'playwright'",
    "packages/page/.claude-plugin/plugin.json": '{ "version": "0.1.0", "hooks": { "modules": ["./tests/shots.mjs"] } }',
    "packages/page/hooks/hooks.json": '{ "modules": "all" }',
    "packages/page/tests/page.test.js": "html('<div>a</div>')",
    "packages/quiet/.claude-plugin/plugin.json": '{ "version": "0.1.0", "hooks": ["./gone.json", "./deep.json", "./list.json", "./note.json", 3] }',
    "packages/quiet/deep.json": "[" * 100_000,
    "packages/quiet/list.json": '{ "modules": ["./list.md", 3] }',
    "packages/quiet/note.json": '{ "modules": ["./draw.ts"] } // a note',
    "packages/quiet/hooks/words.test.ts": "refuse('ui.render')",
    "packages/quiet/hooks/hooks.json": _NAMES_A_MODULE,
    "packages/quiet/hooks/register.tsx": "on('tool.call', keep)",
    "packages/session-strip/hooks/hooks.json": _NAMES_A_MODULE,
    "packages/session-strip/hooks/register.tsx": "on('tool.call', keep)",
    "packages/strip/e2e/README.md": "This mod has no playwright script.",
    "packages/session-strip/e2e/session.mjs": "import { createServer } from 'node:http'; knock(); jest.fnord; '<divider> tools/list'; i<body.length",
    "packages/strip/hooks/redact.test.ts": "redact('<body><div>key</div></body>', `<pre>key: ${KEY}</pre>`)",
    "packages/strip/hooks/places.test.ts": "expect(kindOf(['jest', 'playwright'])).toBe('Tests')",
    "packages/strip/src/dot.ts": 'export const dot = `<svg r="${SIZE}">`',
    "packages/strip/src/icon.tsx": "import './mark'\nexport const icon = <svg><circle/></svg>",
    "packages/strip/src/mark/index.ts": 'export const mark = `<svg width="${SIZE}">`',
    "packages/strip/hooks/label.test.ts": "expect(labelOf({ tool: 'Write', path: '/repo/logo.png' })).toBe(WORD.exec(label))",
    "packages/strip/hooks/manifest.test.ts": (
        "writeFileSync(join(folder, 'manifest.json'), text({ icon: 'logo.png' }))\n"
        "await writeFile(\n  join(dirname(fileURLToPath(import.meta.url)), 'list.json'),\n  '[\"logo.png\"]',\n)"
    ),
    "packages/strip/hooks/rows.test.ts": "read<Table, { id: string }>(rows)",
    "packages/strip/types/index.d.ts": "export type Row = string",
    "packages/page/skills/sample/template/hooks/hooks.json": _NAMES_A_MODULE,
    "packages/page/skills/sample/template/hooks/register.tsx": "on('tool.call', keep)",
    "packages/page/tests/shots.mjs": "import { chromium } from 'playwright'",
}
_UNREVIEWED_FILES = {
    ".agents/skills/verify/scripts/draw-strip.mjs": "execFileSync('convert', ['4 done', 'strip-look.png'])",
    ".agents/skills/verify/scripts/look.mjs": "show('AbovePrompt')",
    "packages/strip/draw": "#!/bin/sh",
    "packages/strip/e2e/draw-page.ps1": "$row | Out-File strip.html",
    "packages/strip/e2e/draw-page.py": "subprocess.run('aha > strip.html', shell=True)",
    "packages/strip/e2e/draw-page.sh": "node terminal.mjs | aha > strip.html",
    "packages/strip/e2e/page.html": "<li>4 done</li>",
    "packages/strip/e2e/render.mjs": "writeFileSync(process.argv[2], rows)",
    "packages/strip/e2e/strip.test.py": "draw()",
    "packages/strip/hooks/render.mjs": "export const page = rows",
    "packages/strip/sounds/done.wav": "RIFF",
}
_DRAWINGS = {
    ".agents/skills/verify/scripts/stub-claude-api.mjs": "createServer(answer(`<div class=${look}>`, 'strip'))",
    "packages/session-strip/e2e/stage.mjs": "import puppeteer from 'puppeteer'",
    "packages/strip/hooks/annotate.test.mjs": "execFileSync('convert', ['xc:white', '-annotate', '0', '4 done', 'strip.png'])",
    "packages/strip/hooks/added.test.mjs": "writeFileSync('a.log', 'on'); appendFileSync('strip.svg', shape)",
    "packages/strip/hooks/aimed.test.mjs": "const target = 'strip.png'; writeFileSync(target, 'a.json')",
    "packages/strip/hooks/bars.test.ts": '`<svg><rect width="${wide}"/></svg>`',
    "packages/strip/hooks/blind.test.mjs": "writeFileSync(process.argv[2], 'strip.png')",
    "packages/strip/hooks/canvas.test.ts": "createCanvas(320, 40)",
    "packages/strip/hooks/moved.test.mjs": "writeFileSync('a.json', rows); renameSync('a.json', 'strip.png')",
    "packages/strip/hooks/listed.test.mjs": "for (const [name, rows] of [['strip.png', row]]) writeFileSync(join(find('package.json'), name), rows)",
    "packages/strip/hooks/copied.test.mjs": "writeFileSync('a.txt', rows); cpSync('a.txt', 'strip.html')",
    "packages/strip/hooks/draw.test.mjs": "await sharp(Buffer.from(strip)).toFile('strip.png')",
    "packages/strip/hooks/installed.test.mjs": "import { chromium } from '/opt/lib/node_modules/playwright/index.mjs'",
    "packages/strip/hooks/loaded.test.cjs": "createRequire(here)('playwright')",
    "packages/strip/hooks/look.test.mjs": "const { chromium } = await import(TOOL); await chromium.launch()",
    "packages/strip/hooks/markup.test.tsx": "renderToStaticMarkup(strip)",
    "packages/strip/hooks/named.test.mjs": "const TOOL = '/opt/lib/node_modules/playwright'",
    "packages/strip/hooks/picked.test.mjs": "writeFileSync(isLook ? look : 'a.json', rows); look = 'strip.png'",
    "packages/strip/hooks/picture.test.ts": "expect('<div style=\"' + look + '\">').toBe(picture)",
    "packages/strip/hooks/promised.test.mjs": "await promisify(execFile)('freeze', ['a.txt', '-o', 'strip.png'])",
    "packages/strip/hooks/register.e2e.test.tsx": "expect(`<div style=${look}>`).toBe(picture)",
    "packages/strip/hooks/saved.test.mjs": "await tab.setContent(PAGE); await tab.screenshot({ path })",
    "packages/strip/hooks/shell.test.mjs": "exec('node terminal.mjs | aha > strip.html')",
    "packages/strip/hooks/shots.test.cjs": "const { chromium } = require('playwright')",
    "packages/strip/hooks/shots.test.ts": "import { chromium } from 'playwright'",
    "packages/strip/hooks/spawned.test.mjs": "spawn('npx', ['playwright', 'screenshot', page])",
    "packages/strip/hooks/subpath.test.mjs": "import { chromium } from 'playwright/test'",
    "packages/strip/tests/styled.test.mjs": "writeFileSync('strip.html', row)",
}
_STAND_INS = {
    ".agents/skills/verify/scripts/second-api.test.mjs": "run('--plugin-dir'); createServer (answer)",
    "packages/session-strip/e2e/session.mjs": "createServer(answer)",
    "packages/strip/hooks/agent.test.mjs": "new MockAgent()",
    "packages/strip/hooks/archive.test.mjs": "reply({ serverInfo })",
    "packages/strip/hooks/call.test.mjs": "jest.fn()",
    "packages/strip/hooks/calls.test.mjs": "if (method === `tools/call`) answer()",
    "packages/strip/hooks/global.test.mjs": "vi.stubGlobal('fetch', answer)",
    "packages/strip/hooks/host.test.mjs": "new http.Server(answer)",
    "packages/strip/hooks/kit.test.mjs": "new McpServer(kit)",
    "packages/strip/hooks/knock.test.mjs": "nock(host)",
    "packages/strip/hooks/method.test.mjs": "mock.method(api, 'send')",
    "packages/strip/hooks/module.test.mjs": "mock.module('./api.mjs')",
    "packages/strip/hooks/plan.test.mjs": "const RESULTS = { 'tools/list': () => ({ tools: [] }) }",
    "packages/strip/hooks/reply.test.mjs": "import { http } from 'msw'",
    "packages/strip/hooks/spied.test.mjs": "jest.spyOn(api, 'send')",
    "packages/strip/hooks/spy.test.mjs": "sinon.stub(api)",
    "packages/strip/hooks/whole.test.mjs": "vi.mock('./api.mjs')",
}
_LEADING_LINES_THAT_LOAD_NO_FILE = (
    "\ufeff#!/usr/bin/env node",
    "'use no memo'",
    '"use no memo"',
    "import type { Row } from './braces.ts'",
    "import type Rows from './single.ts'",
    "import type * as shapes from './star.ts'",
    "import { type Row as Line, type Mark, } from './inline.ts'",
    "export type { Row }\n  from './passed.ts'",
    "export type * from './spread.ts'",
    "import {\n  type Row as Cell, // a row, then { a mark }\n  type Mark as Dot,\n} from './explained.ts'",
    "import type /* a row */ { Row as Bar } from './described.ts'",
    "// import './noted.ts'",
    "import { join } from 'node:path' // import './trailing.ts'",
    "import { size, // from './half.ts'\n} from 'sizes'",
    "/*\n * import './blocked.ts'\n */",
    "import 'marks'; /* import './inner.ts'\n import './below.ts' **/",
    "import words from 'words' with { /* } */ 'type': 'json', // }\n}",
    "import { type 'a-row' as Row, type as } from './quoted-type.ts'",
    "// a row\u2028/*\nimport './separated.ts'\n*/",
    "import './rows\\u002fa/../escaped-slash.ts'",
    "import './rows/a.ts?b/../../asked.ts'",
    "import './rows/a.ts#b/../../marked-off.ts'",
    "import './rows/%2e%2e/../../coded-dots.ts'",
    "import './rows//../doubled.ts'",
    "import './rows//nested/../../doubled-twice.ts'",
    "import './\t./../tabbed.ts'",
)
_LEADING_LINES_THAT_LOAD_A_FILE = (
    "import type from './named-type.ts'",
    "import type, { size } from './paired.ts'",
    "import { type as kind } from './renamed.ts'",
    "import { type Row, draw, type Mark } from './mixed.ts'",
    "import { typeLabel } from './labels.ts'",
    "import $ from './dollar.ts'",
    "import /* marks */ './noted-mark.ts'; import\"./close.ts\"",
    "export { rows } from './passed-on.ts'",
    "export * from './spread-on.ts'",
    "export * as 'all rows' from './spread-as.ts'",
    "import { 'draw-row' as row, default as line, } from './quoted-name.ts'",
    "import bar, * as bars from './starred.ts'",
    "import { join } from 'node:p\\u0061th'\nimport './escaped-path.ts'",
    "import { 'a\\\nrow' as cell } from './continued.ts'",
    "import cafe\u0301, { nai\u0308ve } from './marked.ts'",
    "import type\u0301 from './marked-type.ts'",
    "import './/two-slashes.ts'",
    "import './/nested/../stepped.ts'",
)
_FILES_THAT_LOAD_NO_FILE = (
    "export default {}\nfrom\n'./default.ts'",
    "import marks from 'marks' with {\n  type: 'json', // } import './clause.ts'\n}",
    "const quoted = (text) => `'${text.replace(/'/g, `'\\\\''`)}'`\n// import './quoted.ts'",
    "/* import './closed.ts' */",
    "export {}\n'./bare.ts'",
    "import t\\u0079pe { Row } from './escaped-type.ts'",
    "import { t\\u0079pe Row } from './escaped-row-type.ts'",
)
_TEXT_FILE = "import './worded.ts'"
_UNREVIEWED = "defect: this check finds no module of the mod that loads this file"
_OWN_PICTURE = "defect: this file draws or saves a picture or a page"
_STAND_IN = "defect: this file mocks a call or answers as a server in place of the thing under test"
_NO_APP_RUN = "defect: the mod draws on screen and has no e2e/desktop-app.json"
_NO_READ_PLACE = "defect: the mod draws on screen and never names AbovePrompt"
_OUTSIDE_APP_JOB = "defect: the mod draws on screen from a folder that the desktop-app CI job does not run"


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


def test_should_refuse_an_unreviewed_file_and_a_test_that_draws_or_stands_in(
    tmp_path: Path,
) -> None:
    _assert_refused(
        _commit_files(
            tmp_path,
            {
                **_MOD_FILES,
                "packages/session-strip/hooks/hooks.json": _NAMES_A_MODULE,
                "packages/strip/tests/fixture.json": '{ "modules": ["../e2e/render.mjs"] }',
                **_UNREVIEWED_FILES,
                **_DRAWINGS,
                **_STAND_INS,
            },
        ),
        dict.fromkeys(_UNREVIEWED_FILES, _UNREVIEWED)
        | dict.fromkeys(_DRAWINGS, _OWN_PICTURE)
        | dict.fromkeys(_STAND_INS, _STAND_IN),
    )


def _files_named_in(all_lines: tuple[str, ...]) -> dict[str, str]:
    all_names = re.findall(
        r"['\"]\./(?:[^'\"]*/)?([\w-]+\.ts)['\"]", "\n".join(all_lines)
    )
    return {
        f"packages/strip/hooks/{each}": "createCanvas(320, 40)" for each in all_names
    }


def test_should_clear_only_a_file_that_the_mod_imports_above_its_code(
    tmp_path: Path,
) -> None:
    late_import = "import './late.ts'"
    unloaded_files = _files_named_in(
        (
            *_LEADING_LINES_THAT_LOAD_NO_FILE,
            *_FILES_THAT_LOAD_NO_FILE,
            _TEXT_FILE,
            late_import,
        )
    )
    file_text_by_name = {
        "notes.txt": _TEXT_FILE,
        **{
            f"alone{each_index}.ts": each_text
            for each_index, each_text in enumerate(_FILES_THAT_LOAD_NO_FILE)
        },
    }
    test_files = {
        "packages/strip/hooks/kit.test.ts": "createCanvas(320, 40)",
        "packages/strip/hooks/look.test.ts": "createCanvas(320, 40)",
    }
    register_path = "packages/strip/hooks/register.tsx"
    register_text = "\n".join(
        (
            *_LEADING_LINES_THAT_LOAD_NO_FILE,
            *_LEADING_LINES_THAT_LOAD_A_FILE,
            *(f"import './{each_name}'" for each_name in file_text_by_name),
            "import type { Kit } from './kit.test.ts'",
            "import { look } from './look.test.ts'",
            _MOD_FILES[register_path],
            late_import,
        )
    )
    _assert_refused(
        _commit_files(
            tmp_path,
            {
                **_MOD_FILES,
                **unloaded_files,
                **_files_named_in(_LEADING_LINES_THAT_LOAD_A_FILE),
                **test_files,
                **{
                    f"packages/strip/hooks/{each_name}": each_text
                    for each_name, each_text in file_text_by_name.items()
                },
                register_path: register_text,
            },
        ),
        dict.fromkeys(unloaded_files, _UNREVIEWED)
        | dict.fromkeys(test_files, _OWN_PICTURE),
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
        "packages/tail/.claude-plugin/plugin.json": '{ "version": "0.1.0", "hooks": "./settings/mod.json" }',
        "packages/tail/settings/mod.json": '{ "modules": ["../lib/register.tsx"] }',
        "packages/tail/lib/register.tsx": "on('ui.render', draw)",
        "packages/tick/hooks/hooks.json": _NAMES_A_MODULE,
        "packages/tick/hooks/register.tsx": "import { draw } from '../src/draw'",
        "packages/tick/src/draw.tsx": "on(`ui.render`, draw)",
        "packages/kit/samples/tock/.claude-plugin/plugin.json": '{ "version": "0.1.0", "hooks": ["./a/b/hooks.json"] }',
        "packages/kit/samples/tock/a/b/hooks.json": _NAMES_A_MODULE,
        "packages/kit/samples/tock/a/b/register.tsx": "on('ui.render', draw)",
        "packages/kit/samples/tock/e2e/desktop-app.json": "[]",
        "packages/claude-dev-env/hooks/hooks.json": _NAMES_A_MODULE,
        "packages/claude-dev-env/hooks/register.tsx": "$.ui.toast('done')",
        "packages/.hid/hooks/hooks.json": _NAMES_A_MODULE,
        "packages/.hid/hooks/register.tsx": "on('ui.render', draw)",
        "packages/.hid/e2e/desktop-app.json": "[]",
        "packages/lone/.claude-plugin/plugin.json": '{ "version": "0.1.0", "hooks": "hooks.json" }',
        "packages/lone/hooks.json": _NAMES_A_MODULE,
        "packages/lone/register.tsx": "on('ui.render', draw)",
    }
    del all_files["packages/strip/e2e/desktop-app.json"]
    _assert_refused(
        _commit_files(tmp_path, all_files),
        {
            "packages/.hid": _OUTSIDE_APP_JOB,
            "packages/claude-dev-env": _OUTSIDE_APP_JOB,
            "packages/dusk": _NO_READ_PLACE,
            "packages/kit/samples/tock": _OUTSIDE_APP_JOB,
            "packages/light": _NO_READ_PLACE,
            "packages/lone": _NO_READ_PLACE,
            "packages/strip": _NO_APP_RUN,
            "packages/tail": _NO_READ_PLACE,
            "packages/tick": _NO_READ_PLACE,
            "packages/tray": _NO_READ_PLACE,
            "packages/whole": _NO_READ_PLACE,
        },
    )


def test_should_read_past_a_deleted_file_and_a_stray_byte(tmp_path: Path) -> None:
    gone_path = "packages/strip/e2e/gone.mjs"
    shots_path = "packages/strip/hooks/shots.test.cjs"
    repository_root = _commit_files(
        tmp_path, {**_MOD_FILES, gone_path: "", shots_path: ""}
    )
    (repository_root / gone_path).unlink()
    (repository_root / shots_path).write_bytes(b"\xff require('playwright')")
    _assert_refused(repository_root, {shots_path: _OWN_PICTURE})
