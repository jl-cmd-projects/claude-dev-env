"""Stand in for ``codex``, ``agy`` or the account broker in launcher tests, driven by a JSON spec file.

The spec path comes from the ``FAKE_HARNESS_SPEC`` environment variable. The
script records its argv and stdin, writes the recorded stream to stdout line
by line, writes the final message and a rollout copy where the spec says, and
exits with the spec's code. Run as the broker, it first writes the spec's report
to the path after ``--report``, then exits with the broker code. With
``broker_runs_child`` it runs the words after ``--`` under ``CODEX_HOME`` set to
``broker_home``, holds their stdout until they end, and writes the report only
then, as the broker does. Otherwise, on broker code 0, it acts as the child
itself. With ``live_copy_path`` it writes each line to that file as it
goes and prints the whole stream only at the end. With ``harness_log_text`` it
writes that text to the path after ``--log-file``, as ``agy`` writes its log.
"""

import json
import os
import shutil
import subprocess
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
        if spec.get("broker_runs_child"):
            all_child_words = sys.argv[sys.argv.index("--") + 1 :]
            child_environment = {**os.environ, "CODEX_HOME": spec["broker_home"]}
            for _ in range(int(spec.get("broker_attempts", 1)) - 1):
                subprocess.run(
                    all_child_words,
                    input=stdin_text.encode("utf-8"),
                    stdout=subprocess.DEVNULL,
                    env=child_environment,
                    check=False,
                )
            child = subprocess.run(
                all_child_words,
                input=stdin_text.encode("utf-8"),
                stdout=subprocess.PIPE,
                env=child_environment,
                start_new_session=sys.platform != "win32",
                check=False,
            )
            Path(report_path).write_text(json.dumps(spec["report"]), encoding="utf-8")
            sys.stdout.buffer.write(child.stdout)
            sys.stdout.buffer.flush()
            return child.returncode
        Path(report_path).write_text(json.dumps(spec["report"]), encoding="utf-8")
        if int(spec["broker_exit_code"]) != 0:
            return int(spec["broker_exit_code"])
    harness_log_path = _value_after("--log-file")
    if harness_log_path is not None and "harness_log_text" in spec:
        Path(harness_log_path).write_text(spec["harness_log_text"], encoding="utf-8")
    last_message_path = _value_after("--output-last-message")
    if last_message_path is not None and "last_message" in spec:
        Path(last_message_path).write_text(spec["last_message"], encoding="utf-8")
    if "rollout_source" in spec:
        rollout_directory = Path(spec["rollout_directory"])
        rollout_directory.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(
            spec["rollout_source"], rollout_directory / spec["rollout_name"]
        )
    all_lines = Path(spec["stdout_source"]).read_bytes().splitlines(keepends=True)
    live_copy_path = spec.get("live_copy_path")
    for each_line in all_lines:
        if live_copy_path is None:
            sys.stdout.buffer.write(each_line)
            sys.stdout.buffer.flush()
        else:
            with Path(live_copy_path).open("ab") as live_file:
                live_file.write(each_line)
        time.sleep(float(spec.get("seconds_per_line", 0)))
    time.sleep(float(spec.get("seconds_after_stream", 0)))
    if live_copy_path is not None:
        sys.stdout.buffer.write(b"".join(all_lines))
    return int(spec.get("exit_code", 0))


if __name__ == "__main__":
    sys.exit(main())
