"""Stand in for ``codex``, ``agy`` or the account broker in launcher tests, driven by a JSON spec file.

The spec path comes from the ``FAKE_HARNESS_SPEC`` environment variable. The
script records its argv and stdin, writes the recorded stream to stdout line
by line, writes the final message and a rollout copy where the spec says, and
exits with the spec's code. Run as the broker, it first writes the spec's report
to the path after ``--report``, then exits with the broker code or, on 0, acts
as the child.
"""

import json
import os
import shutil
import sys
import time
from pathlib import Path


def _value_after(flag: str) -> str | None:
    all_words = sys.argv[1:]
    return all_words[all_words.index(flag) + 1] if flag in all_words else None


def main() -> int:
    """Act out the spec.

    Returns:
        The spec's exit code.
    """
    spec = json.loads(Path(os.environ["FAKE_HARNESS_SPEC"]).read_text(encoding="utf-8"))
    stdin_text = sys.stdin.read() if spec.get("reads_stdin", True) else ""
    Path(spec["record_path"]).write_text(
        json.dumps({"argv": sys.argv[1:], "stdin": stdin_text}), encoding="utf-8"
    )
    report_path = _value_after("--report")
    if report_path is not None:
        Path(report_path).write_text(json.dumps(spec["report"]), encoding="utf-8")
        if int(spec["broker_exit_code"]) != 0:
            return int(spec["broker_exit_code"])
    last_message_path = _value_after("--output-last-message")
    if last_message_path is not None and "last_message" in spec:
        Path(last_message_path).write_text(spec["last_message"], encoding="utf-8")
    if "rollout_source" in spec:
        rollout_directory = Path(spec["rollout_directory"])
        rollout_directory.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(
            spec["rollout_source"], rollout_directory / spec["rollout_name"]
        )
    for each_line in Path(spec["stdout_source"]).read_bytes().splitlines(keepends=True):
        sys.stdout.buffer.write(each_line)
        sys.stdout.buffer.flush()
        time.sleep(float(spec.get("seconds_per_line", 0)))
    time.sleep(float(spec.get("seconds_after_stream", 0)))
    return int(spec.get("exit_code", 0))


if __name__ == "__main__":
    sys.exit(main())
