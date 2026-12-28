"""End-to-end: the upload command rolls over through a stand-in ``gh`` process."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from PIL import Image

CONCURRENT_UPLOAD_COUNT = 5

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
        print(json.dumps({"assets": assets_by_tag[tag]}))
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

INTERLEAVING_GH = """import json, os, re, shutil, sys, time
from pathlib import Path

store = Path(os.environ["FAKE_GH_STATE"])
verb, tag = sys.argv[2], sys.argv[3]
if verb == "view":
    assets = [
        {
            "name": each_path.name,
            "url": f"https://example.test/{tag}/{each_path.name}",
            "createdAt": "2026-01-02T00:00:00Z",
        }
        for each_path in sorted(store.iterdir())
    ]
    print(json.dumps({"assets": assets}))
elif verb == "upload":
    source = Path(sys.argv[4])
    stored_name = re.sub("[^A-Za-z0-9_+@-]+", ".", source.name).strip(".")
    shutil.copyfile(source, store / stored_name)
    deadline = time.monotonic() + 60
    while len(list(store.iterdir())) < int(os.environ["FAKE_GH_UPLOADS"]):
        if time.monotonic() > deadline:
            sys.exit("the other uploads never arrived")
        time.sleep(0.02)
"""


DRIVER = """import os, runpy, subprocess, sys
from pathlib import Path

original_run = subprocess.run


def run_with_stand_in(command, **options):
    if command[0] == "gh":
        command = [sys.executable, os.environ["FAKE_GH"], *command[1:]]
    return original_run(command, **options)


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
    source_file = tmp_path / "log.webp"
    Image.new("RGB", (8, 8)).save(source_file)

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


def test_interleaved_uploads_each_print_the_link_of_their_own_file(
    tmp_path: Path,
) -> None:
    fake_gh = tmp_path / "fake_gh.py"
    fake_gh.write_text(INTERLEAVING_GH, encoding="utf-8")
    driver = tmp_path / "driver.py"
    driver.write_text(DRIVER, encoding="utf-8")
    store = tmp_path / "store"
    store.mkdir()
    all_sources = [
        tmp_path / f"sheet 0{each_number} (final).webp"
        for each_number in range(1, CONCURRENT_UPLOAD_COUNT + 1)
    ]
    for each_width, each_source in enumerate(all_sources, start=1):
        Image.new("RGB", (each_width, 8)).save(each_source)

    all_processes = [
        subprocess.Popen(
            [sys.executable, str(driver), str(each_source), "owner/repo"],
            env={
                **os.environ,
                "UPLOAD_SCRIPT": str(UPLOAD_SCRIPT),
                "FAKE_GH": str(fake_gh),
                "FAKE_GH_STATE": str(store),
                "FAKE_GH_UPLOADS": str(CONCURRENT_UPLOAD_COUNT),
            },
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for each_source in all_sources
    ]
    all_outputs = [each_process.communicate() for each_process in all_processes]

    assert [each_error for _, each_error in all_outputs] == [""] * len(all_sources)
    all_linked_pictures = [
        (store / each_url.strip().rsplit("/", 1)[-1]).read_bytes()
        for each_url, _ in all_outputs
    ]
    assert all_linked_pictures == [
        each_source.read_bytes() for each_source in all_sources
    ]
    assert len(set(all_linked_pictures)) == CONCURRENT_UPLOAD_COUNT
