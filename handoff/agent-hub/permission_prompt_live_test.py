import json
import os
import re
import sys
import threading
import time
import urllib.request

from winpty import PtyProcess

scratch = os.path.abspath(sys.argv[2])
work = os.path.join(scratch, "permwork")
os.makedirs(work, exist_ok=True)
env = {
    k: v
    for k, v in os.environ.items()
    if not k.startswith("CLAUDE") or k == "CLAUDE_CONFIG_DIR"
}
env["AGENT_HUB_DIR"] = os.path.join(scratch, "hub")
settings_path = os.path.join(work, "ask.json")
with open(settings_path, "w") as handle:
    json.dump({"permissions": {"ask": ["Bash", "PowerShell"]}}, handle)
session_id = sys.argv[1]
process = PtyProcess.spawn(
    [
        "claude",
        "--session-id",
        session_id,
        "--model",
        "haiku",
        "--permission-mode",
        "default",
        "--settings",
        settings_path,
        "Use the Bash tool to run exactly: touch hubtest.txt",
    ],
    cwd=work,
    env=env,
    dimensions=(50, 140),
)
screen = []


def pump():
    try:
        while True:
            screen.append(process.read(4096))
    except EOFError:
        pass


threading.Thread(target=pump, daemon=True).start()


def text():
    return re.sub(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07]*\x07", " ", "".join(screen))


def row():
    with urllib.request.urlopen("http://127.0.0.1:7983/api/board") as reply:
        for session in json.load(reply)["sessions"]:
            if session["id"] == session_id:
                return session["status_bucket"].rsplit("_BUCKET_")[-1], session[
                    "post_turn_summary"
                ]["needs_action"]
    return None


start = time.time()
last = object()
trusted = False
answered = False
while time.time() - start < 90:
    if not trusted and re.search(r"trust", text(), re.IGNORECASE):
        time.sleep(1)
        print("trust screen tail:", text()[-500:].encode("ascii", "replace").decode())
        process.write("\r")
        trusted = True
    now = row()
    if now != last:
        print(f"{time.time() - start:5.1f}s {now}")
        last = now
    if now and now[0] == "BLOCKED" and not answered:
        time.sleep(2)
        process.write("\r")
        answered = True
        print(f"{time.time() - start:5.1f}s approved in the terminal")
    if (
        answered
        and now
        and now[0] != "BLOCKED"
        and time.time() - start > 5
        and "REVIEW" in now[0]
    ):
        break
    time.sleep(0.5)
print("file made:", os.path.exists(os.path.join(work, "hubtest.txt")))
if not answered:
    print("screen tail:", text()[-1500:].encode("ascii", "replace").decode())
process.terminate(force=True)
