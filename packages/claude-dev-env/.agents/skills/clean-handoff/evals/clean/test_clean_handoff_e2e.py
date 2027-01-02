"""Write a clean handoff through the runner, then send it through the packet tool."""

import json
import os
import subprocess
import sys
from pathlib import Path

SUITE_ROOT = Path(__file__).resolve().parent
if str(SUITE_ROOT) not in sys.path:
    sys.path.insert(0, str(SUITE_ROOT))

from clean_checks.grading import grade

PACKET_SCRIPT = SUITE_ROOT.parents[4] / "hooks" / "blocking" / "handoff_packet.py"
PRINCIPLES_FILE = SUITE_ROOT.parents[4] / "_shared" / "prompt-principles" / "principles.md"
STAND_IN_CODEX = """import json, sys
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


def test_runner_handoffs_pass_the_checks_and_the_packet_tool(tmp_path: Path) -> None:
    stand_in = tmp_path / "stand_in_codex.py"
    stand_in.write_text(
        STAND_IN_CODEX.format(
            cases=str(SUITE_ROOT / "cases.json"),
            replies=str(SUITE_ROOT / "candidate-responses.json"),
        ),
        encoding="utf-8",
    )
    responses_path = tmp_path / "responses.json"

    completed_run = subprocess.run(
        [
            sys.executable,
            str(SUITE_ROOT / "run.py"),
            str(responses_path),
            "--live",
            "--codex",
            sys.executable,
            str(stand_in),
        ],
        env=dict(os.environ, CODEX_HOME=str(tmp_path / "signed-out")),
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed_run.returncode == 0, completed_run.stderr
    assert completed_run.stderr.count("8/8, failed: none") == 3
    handoff_by_case = json.loads(responses_path.read_text(encoding="utf-8-sig"))
    canonical_principles = PRINCIPLES_FILE.read_text(encoding="utf-8").strip()
    all_cases = json.loads((SUITE_ROOT / "cases.json").read_text(encoding="utf-8-sig"))
    case_by_id = {each["id"]: each for each in all_cases}

    for each_case_id, each_handoff in handoff_by_case.items():
        draft_path = tmp_path / f"{each_case_id}.md"
        draft_path.write_text(each_handoff, encoding="utf-8")
        built_path = tmp_path / f"{each_case_id}-handoff.md"
        missing_check = subprocess.run(
            [sys.executable, str(PACKET_SCRIPT), "check", str(draft_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert missing_check.returncode == 1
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
        built_text = built_path.read_text(encoding="utf-8")
        assert canonical_principles in built_text
        assert built_text.strip().startswith(each_handoff.strip())
        assert all(grade(case_by_id[each_case_id], built_text).values())
