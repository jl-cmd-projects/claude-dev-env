#!/usr/bin/env -S python3 -I
"""Install or run the per-user session refresh on Linux."""
import argparse
import contextlib
import fcntl
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import time

HOME = Path.home()
STATE = HOME / ".local/share/cde-session"
CLAUDE = HOME / ".claude"
CODEX = Path(os.environ.get("CODEX_HOME") or HOME / ".codex")
GEMINI = HOME / ".gemini/config"
MANIFEST = CLAUDE / ".claude-dev-env-manifest.json"
SCRIPT = STATE / "session_skills.py"
REGISTRY = "--registry=https://registry.npmjs.org/"


def read(path):
    return json.loads(path.read_text()) if path.exists() else {}


def atomic(path, data):
    if path.is_symlink():
        path = path.resolve(strict=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_bytes() == data:
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
    os.replace(f.name, path)


def register():
    for name, path in (("claude", CLAUDE / "settings.json"),
                       ("codex", CODEX / "hooks.json"),
                       ("antigravity", GEMINI / "hooks.json")):
        config = read(path)
        command = shlex.join([sys.executable, "-I", str(SCRIPT), name])
        hook = dict(type="command", command=command, timeout=600)
        if name == "antigravity":
            config["cde-session-refresh"] = {"SessionStart": [hook]}
        else:
            hooks = config.setdefault("hooks", {})
            groups = []
            for group in hooks.get("SessionStart", []):
                keep = [h for h in group["hooks"] if str(SCRIPT) not in h.get("command", "")]
                if keep:
                    groups.append(dict(group, hooks=keep))
            hooks["SessionStart"] = [dict(matcher="startup|resume|clear", hooks=[hook]), *groups]
        atomic(path, (json.dumps(config, indent=2, ensure_ascii=False) + "\n").encode())


def run(args, timeout, codex=CODEX):
    allowed = "GIT_CONFIG_GLOBAL XDG_CONFIG_HOME CLAUDE_CODE_REMOTE HOME PATH USER LANG TMPDIR HTTPS_PROXY HTTP_PROXY NO_PROXY https_proxy http_proxy no_proxy NODE_EXTRA_CA_CERTS SSL_CERT_FILE"
    env = {k: os.environ[k] for k in allowed.split() if k in os.environ}
    for key, value in os.environ.items():
        if key.startswith("CDE_INSTALL_") and value in ("0", "1"):
            env[key] = value
    env["CODEX_HOME"] = str(codex)
    return subprocess.check_output(["timeout", "--kill-after=5", str(timeout), *args],
                                   cwd=STATE, env=env, stdin=subprocess.DEVNULL,
                                   stderr=subprocess.PIPE, text=True)


def valid(manifest, codex=CODEX):
    names = manifest.get("skills")
    if not (CLAUDE / "skills/sync-dev-env/scripts/link_plugin_skills.py").is_file():
        return False
    if not names or manifest.get("package") != "claude-dev-env":
        return False
    skills = CLAUDE / "skills"
    gemini_entries = None
    for name in names:
        skill = skills / name
        if not (skill / "SKILL.md").is_file():
            return False
        policy = skill / "agents/openai.yaml"
        if policy.is_file() and "allow_implicit_invocation: false" in policy.read_text():
            if (codex / "skills" / name).resolve() != skill.resolve():
                return False
            if gemini_entries is None:
                gemini_entries = read(GEMINI / "skills.json").get("entries", [])
            if not any(entry.get("path") == str(skills) and name in entry.get("include_only", [])
                       for entry in gemini_entries):
                return False
        elif (HOME / ".agents/skills" / name).resolve() != skill.resolve():
            return False
    return True


def release_key(version):
    base, _, suffix = version.split("+")[0].partition("-")
    if not re.fullmatch(r"\d+\.\d+\.\d+", base):
        return ()
    parts = tuple((0, int(x)) if x.isdigit() else (1, x) for x in suffix.split("."))
    return tuple(map(int, base.split("."))), not suffix, parts


def expose_named_skills(manifest, assets):
    directory = CODEX / "skills"
    directory.mkdir(parents=True, exist_ok=True)
    for name in manifest["skills"]:
        if Path(name).name != name or name in ("", ".", ".."):
            raise ValueError("Invalid skill name")
        source = assets / "skills" / name
        target = directory / name
        if source.is_symlink() and (source / "SKILL.md").is_file():
            if not os.path.lexists(target):
                target.symlink_to(source, target_is_directory=True)
            elif target.resolve() != source.resolve():
                print("Kept existing skill", name, file=sys.stderr)
        elif target.is_symlink() and target.readlink() == source:
            target.unlink()


def refresh(cloud):
    codex = STATE / "cloud-assets" if cloud else CODEX
    try:
        manifest = read(MANIFEST)
    except json.JSONDecodeError:
        manifest = {}
    version = run(["npm", "view", "claude-dev-env@latest", "version", REGISTRY,
                   "--prefer-online", "--fetch-retries=1", "--fetch-timeout=5000", "--loglevel=error"], 20).strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:-[\w.-]+)?", version):
        raise ValueError("Invalid npm release version")
    installed = manifest.get("version")
    if isinstance(installed, str) and release_key(installed) > release_key(version) and valid(manifest, codex):
        version = installed
    if installed != version or not valid(manifest, codex):
        args = ["npx", "--yes", "--package=claude-dev-env@" + version, REGISTRY, "claude-dev-env", "--update"]
        hooks = subprocess.run(["git", "config", "--global", "--path", "--get", "core.hooksPath"],
                               cwd=STATE, capture_output=True, text=True, check=False)
        if hooks.stdout.strip() != str(CLAUDE / "hooks/git-hooks"):
            args.append("--no-git-hooks")
        run(args, 450, codex)
        manifest = read(MANIFEST)
        if manifest.get("version") != version or not valid(manifest, codex):
            raise RuntimeError("Incomplete installation of " + version)
    if cloud:
        expose_named_skills(manifest, codex)
    linker = CLAUDE / "skills/sync-dev-env/scripts/link_plugin_skills.py"
    result = run([sys.executable, str(linker), "--codex-home", str(CODEX)], 30, codex)
    print(version, len(manifest["skills"]), "skills", result.strip())
    if re.search(r"\b[1-9]\d* skipped", result):
        print(result.strip(), file=sys.stderr)
    return manifest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", choices=["install", "claude", "codex", "antigravity", "cloud"])
    source = parser.parse_args().source
    if source == "claude" and os.environ.get("ANTIGRAVITY_HOOK_BRIDGE") == "1":
        return
    if Path(os.environ.get("CLAUDE_CONFIG_DIR") or CLAUDE).resolve() != CLAUDE.resolve():
        sys.exit("Session refresh requires the default Claude home")
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock = CLAUDE / "refresh-on-start.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("a") as handle, (STATE / "refresh.log").open("a") as log, contextlib.redirect_stdout(log):
        fcntl.flock(handle, fcntl.LOCK_EX)
        print(time.strftime("%FT%T%z"), source, flush=True)
        if source == "install":
            atomic(SCRIPT, Path(__file__).read_bytes())
        try:
            manifest = refresh(source == "cloud")
        except Exception as error:
            print(type(error).__name__, str(error))
            sys.exit("claude-dev-env refresh failed. See " + str(STATE / "refresh.log"))
        finally:
            if source == "install":
                register()

    if source == "cloud":
        print(f"claude-dev-env {manifest['version']}: {len(manifest['skills'])} skills in {CLAUDE}/skills")
    if source in ("claude", "codex", "antigravity"):
        context = (f"claude-dev-env {manifest['version']} skills in {CLAUDE}/skills/<name>/SKILL.md: "
                   + ", ".join(manifest["skills"])
                   + ". Honor explicit invocation restrictions in each skill.")
        if source == "antigravity":
            print(json.dumps({"injectSteps": [{"systemMessage": {"systemMessage": context}}]}))
        else:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context}}))


if __name__ == "__main__":
    main()
