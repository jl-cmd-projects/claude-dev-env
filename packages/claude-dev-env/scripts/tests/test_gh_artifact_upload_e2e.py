"""End-to-end: the upload command rolls over through a stand-in ``gh`` process."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

UPLOAD_SCRIPT = Path(__file__).resolve().parent.parent / "gh_artifact_upload.py"

FAKE_GH = """import json, os, sys
from pathlib import Path

state_path = Path(os.environ["FAKE_GH_STATE"])
state = json.loads(state_path.read_text(encoding="utf-8-sig"))
verb, tag = sys.argv[2], sys.argv[3]
state["calls"].append([verb, tag])
assets_by_tag = state["assets"]
exit_code = 0
if verb == "view":
    if tag not in assets_by_tag:
        exit_code = 1
    else:
        print(json.dumps({"tagName": tag, "assets": assets_by_tag[tag]}))
elif verb == "create":
    assets_by_tag[tag] = []
elif verb == "upload":
    name = Path(sys.argv[4]).name
    url = f"https://example.test/{tag}/{name}"
    created = "2026-01-02T00:00:00Z"
    assets_by_tag[tag].append({"name": name, "url": url, "createdAt": created})
state_path.write_text(json.dumps(state), encoding="utf-8")
sys.exit(exit_code)
"""


DRIVER = """import os, runpy, subprocess, sys
from pathlib import Path

real_run = subprocess.run


def run_with_stand_in(command, **options):
    if command[0] == "gh":
        command = [sys.executable, os.environ["FAKE_GH"], *command[1:]]
    return real_run(command, **options)


subprocess.run = run_with_stand_in
script = os.environ["UPLOAD_SCRIPT"]
sys.path.insert(0, str(Path(script).parent))
runpy.run_path(script, run_name="__main__")
"""


def test_upload_command_moves_to_a_new_release_when_the_first_is_full(
    tmp_path: Path,
) -> None:
    fake_gh = tmp_path / "fake_gh.py"
    fake_gh.write_text(FAKE_GH, encoding="utf-8")
    driver = tmp_path / "driver.py"
    driver.write_text(DRIVER, encoding="utf-8")
    state_path = tmp_path / "state.json"
    full_release = [{"name": str(each_index)} for each_index in range(900)]
    state_path.write_text(
        json.dumps({"assets": {"artifacts": full_release}, "calls": []}),
        encoding="utf-8",
    )
    source_file = tmp_path / "log.txt"
    source_file.write_text("proof", encoding="utf-8")

    completed = subprocess.run(
        [sys.executable, str(driver), str(source_file), "owner/repo"],
        env={
            **os.environ,
            "UPLOAD_SCRIPT": str(UPLOAD_SCRIPT),
            "FAKE_GH": str(fake_gh),
            "FAKE_GH_STATE": str(state_path),
        },
        capture_output=True,
        text=True,
        check=True,
    )

    state = json.loads(state_path.read_text(encoding="utf-8-sig"))
    uploaded_name = state["assets"]["artifacts-2"][0]["name"]
    assert (
        completed.stdout.strip() == f"https://example.test/artifacts-2/{uploaded_name}"
    )
    assert len(state["assets"]["artifacts"]) == 900
    assert state["calls"].count(["view", "artifacts"]) == 1
