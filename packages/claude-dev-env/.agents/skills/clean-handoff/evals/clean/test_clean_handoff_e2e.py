"""Write a clean handoff through the runner, then send it through the packet tool."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SUITE_ROOT = Path(__file__).resolve().parent
PACKET_SCRIPT = SUITE_ROOT.parents[4] / "hooks" / "blocking" / "handoff_packet.py"
STAND_IN_CODEX = """#!{python}
import json, sys
from pathlib import Path
prompt = sys.stdin.read()
assert "# Clean handoff" in prompt and "# The clean shape" in prompt
cases = json.loads(Path({cases!r}).read_text(encoding="utf-8-sig"))
replies = json.loads(Path({replies!r}).read_text(encoding="utf-8-sig"))
case = next(each for each in cases if each["session_record"] in prompt)
Path(sys.argv[sys.argv.index("--output-last-message") + 1]).write_text(
    replies[case["id"]], encoding="utf-8"
)
"""


@pytest.mark.skipif(
    sys.platform == "win32", reason="the stand-in codex is a POSIX script"
)
def test_runner_handoffs_pass_the_checks_and_the_packet_tool(tmp_path: Path) -> None:
    stand_in = tmp_path / "bin" / "codex"
    stand_in.parent.mkdir()
    stand_in.write_text(
        STAND_IN_CODEX.format(
            python=sys.executable,
            cases=str(SUITE_ROOT / "cases.json"),
            replies=str(SUITE_ROOT / "candidate-responses.json"),
        ),
        encoding="utf-8",
    )
    stand_in.chmod(0o755)
    responses_path = tmp_path / "responses.json"
    search_path = os.pathsep.join([str(stand_in.parent), os.environ["PATH"]])

    completed_run = subprocess.run(
        [sys.executable, str(SUITE_ROOT / "run.py"), str(responses_path), "--live"],
        env={**os.environ, "PATH": search_path},
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed_run.returncode == 0, completed_run.stderr
    assert completed_run.stderr.count("8/8, failed: none") == 3
    handoff_by_case = json.loads(responses_path.read_text(encoding="utf-8-sig"))
    for each_case_id, each_handoff in handoff_by_case.items():
        draft_path = tmp_path / f"{each_case_id}.md"
        draft_path.write_text(each_handoff, encoding="utf-8")
        built_path = tmp_path / f"{each_case_id}-handoff.md"
        for each_command in (
            ["build", str(draft_path), "-o", str(built_path)],
            ["check", str(built_path)],
        ):
            packet_call = subprocess.run(
                [sys.executable, str(PACKET_SCRIPT), *each_command],
                capture_output=True,
                text=True,
                check=False,
            )
            assert packet_call.returncode == 0, packet_call.stderr
        assert built_path.read_text(encoding="utf-8").strip() == each_handoff.strip()
