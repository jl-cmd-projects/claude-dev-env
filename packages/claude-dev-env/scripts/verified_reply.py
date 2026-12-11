"""Run a fresh CLI turn and release only the checked closing reply."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HOOKS = Path(__file__).resolve().parent.parent / "hooks"
STOP_GATE = HOOKS / "blocking" / "final_reply_gate.py"

HOST_OPTIONS = {
    "claude": ("-p", "--output-format", "stream-json", "--verbose"),
    "codex": ("exec", "--json", "--ephemeral", "-"),
    "omp": ("-p", "--mode=json"),
}
HOST_TIMEOUT_SECONDS = 300


def closing_reply(host: str, records: list[dict]) -> str:
    """Extract the closing reply from a completed turn or raise ValueError."""
    if host == "claude":
        result = next((event for event in reversed(records) if event["type"] == "result"), {})
        reply = result.get("result") if result.get("subtype") == "success" else None
    elif host == "codex":
        item = None
        reply = None
        for event in records:
            if event["type"] == "turn.started":
                item = None
                reply = None
            elif event["type"] == "item.completed" and event["item"]["type"] == "agent_message":
                item = event["item"]["text"]
            elif event["type"] == "turn.completed":
                reply = item
            elif event["type"] == "turn.failed":
                reply = None
    else:
        ending = next((event for event in reversed(records) if event["type"] == "agent_end"), {})
        messages = ending.get("messages") or []
        last = messages[-1] if messages else {}
        reply = None
        if last.get("role") == "assistant" and last.get("stopReason") == "stop":
            reply = "\n".join(block["text"] for block in last["content"] if block["type"] == "text")
    if not isinstance(reply, str) or not reply.strip():
        raise ValueError("The client did not return a completed text reply.")
    return reply


def interactive_session(host: str, executable: str) -> int:
    """Open the native terminal with the shared check at its display boundary."""
    env = dict(os.environ)
    if host == "codex":
        command = [sys.executable, str(Path(__file__).with_name("codex_verified_display.py"))]
    elif host == "claude":
        command = [executable, "--plugin-dir", str(HOOKS / "claude" / "reply-verification")]
        env.update(CDE_REPLY_GATE=str(STOP_GATE), CDE_REPLY_PYTHON=sys.executable)
    else:
        adapter = HOOKS / "omp"
        command = [executable, f"--extension={adapter / 'reply-verification.js'}",
                   f"--config={adapter / 'verified-display.yml'}"]
    try:
        return subprocess.run(command, env=env, check=False).returncode
    except OSError as error:
        print(f"The verified terminal could not start: {error}", file=sys.stderr)
        return 1


def main() -> int:
    """Print the checked reply or report a blocker on standard error."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", choices=HOST_OPTIONS)
    parser.add_argument("prompt", nargs="?", help="Omit the prompt to open a verified interactive terminal.")
    args = parser.parse_args()
    launcher = os.environ.get("CDE_CODEX_EXECUTABLE", "codex") if args.host == "codex" else args.host
    executable = shutil.which(launcher)
    if executable is None:
        parser.error(f"the {args.host} launcher is missing")
    if args.prompt is None:
        return interactive_session(args.host, executable)
    try:
        process = subprocess.run(
            [executable, *HOST_OPTIONS[args.host]],
            input=args.prompt,
            capture_output=True,
            encoding="utf-8",
            timeout=HOST_TIMEOUT_SECONDS,
            check=False,
        )
        if process.returncode != 0:
            raise ValueError(f"{args.host} exited with status {process.returncode}.")
        records = [json.loads(line) for line in process.stdout.split("\n") if line.strip()]
        reply = closing_reply(args.host, records)
    except (OSError, subprocess.TimeoutExpired, ValueError, TypeError, KeyError) as error:
        print(f"Reply withheld. {error}", file=sys.stderr)
        return 1
    try:
        checked = subprocess.run(
            [sys.executable, str(STOP_GATE)],
            input=json.dumps({"last_assistant_message": reply, "cwd": str(Path.cwd())}),
            capture_output=True,
            encoding="utf-8",
            timeout=35,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        print(f"Reply withheld. The verification process could not finish: {error}.", file=sys.stderr)
        return 1
    if checked.returncode:
        print(f"Reply withheld. {checked.stderr.strip() or 'Verification failed.'}", file=sys.stderr)
        return 2 if checked.returncode == 2 else 1
    sys.stdout.buffer.write(reply.encode("utf-8") + b"\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
