#!/usr/bin/env -S python3 -I
"""Install or run the per-user session refresh on Linux."""
import argparse
import contextlib
import fcntl
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path

constants_dir = str(Path(__file__).resolve().parent / "dev_env_scripts_constants")
if constants_dir not in sys.path:
    sys.path.insert(0, constants_dir)
import session_skills_constants as settings


def _read(path: Path) -> object:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return None


def _read_dict(path: Path) -> dict:
    parsed = _read(path)
    return parsed if isinstance(parsed, dict) else {}


def _read_opt_outs(path: Path) -> list[str]:
    parsed = _read(path)
    if not isinstance(parsed, list):
        return []
    return [opt_out for opt_out in parsed if isinstance(opt_out, str) and opt_out.startswith("CDE_INSTALL_")]


def _atomic(path: Path, data: bytes) -> None:
    if path.is_symlink():
        path = path.resolve(strict=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_bytes() == data:
        return
    mode = path.stat().st_mode & 0o777 if path.exists() else None
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
            temporary_path = Path(temporary.name)
            temporary.write(data)
        if mode is not None:
            os.chmod(temporary_path, mode)
        os.replace(temporary_path, path)
    except OSError:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        raise


def _register(is_enabled: bool) -> None:
    locations = (settings.CLAUDE / "settings.json", settings.CODEX / "hooks.json", settings.GEMINI / "hooks.json")
    for each_name, each_path in zip(settings.ALL_HOSTS, locations, strict=True):
        if not is_enabled and not each_path.exists():
            continue
        config = _read_dict(each_path)
        command = shlex.join([sys.executable, "-I", str(settings.SCRIPT), each_name])
        hook = {"type": "command", "command": command, "timeout": settings.HOOK_TIMEOUT}
        if each_name == "antigravity":
            config.pop("cde-session-refresh", None)
            if is_enabled:
                config["cde-session-refresh"] = {"SessionStart": [hook]}
        else:
            hooks = config.setdefault("hooks", {})
            groups = []
            raw_groups = hooks.get("SessionStart", [])
            for each_group in raw_groups if isinstance(raw_groups, list) else []:
                if not isinstance(each_group, dict):
                    continue
                raw_hooks = each_group.get("hooks", [])
                keep = [
                    each_hook for each_hook in (raw_hooks if isinstance(raw_hooks, list) else [])
                    if isinstance(each_hook, dict)
                    and shlex.quote(str(settings.SCRIPT)) not in (each_hook.get("command") if isinstance(each_hook.get("command"), str) else "")
                ]
                if keep:
                    groups.append(dict(each_group, hooks=keep))
            if is_enabled:
                groups.insert(0, {"matcher": "startup|resume|clear", "hooks": [hook]})
            hooks["SessionStart"] = groups
        _atomic(each_path, (json.dumps(config, indent=settings.JSON_INDENT, ensure_ascii=False) + "\n").encode())


def _run(all_command: list[str], timeout: int, codex: Path = settings.CODEX) -> str:
    allowed = "CDE_HOOKS_DAEMON GIT_CONFIG_GLOBAL XDG_CONFIG_HOME CLAUDE_CODE_REMOTE HOME PATH USER LANG TMPDIR HTTPS_PROXY HTTP_PROXY NO_PROXY https_proxy http_proxy no_proxy NODE_EXTRA_CA_CERTS SSL_CERT_FILE"
    env = {each_variable: os.environ[each_variable] for each_variable in allowed.split() if each_variable in os.environ}
    for each_key in _read_opt_outs(settings.STATE / "plugin-opt-outs.json"):
        env[each_key] = "0"
    for each_key, each_setting in os.environ.items():
        if each_key.startswith("CDE_INSTALL_") and each_setting in ("0", "1"):
            env[each_key] = each_setting
    env[settings.CODEX_ENV] = str(codex)
    return subprocess.check_output(["timeout", "--kill-after=5", str(timeout), *all_command],
                                   cwd=settings.STATE, env=env, stdin=subprocess.DEVNULL,
                                   stderr=subprocess.PIPE, text=True)


def _same_skill(left: Path, right: Path) -> bool:
    try:
        return left.samefile(right)
    except (FileNotFoundError, NotADirectoryError):
        return False


def _valid(manifest: dict, codex: Path = settings.CODEX) -> bool:
    names = manifest.get("skills")
    if not settings.LINKER.is_file() or not names or manifest.get("package") != "claude-dev-env":
        return False
    if any(not os.path.exists(each_path) for each_path in manifest.get("files", []) if "/skills/" in each_path):
        return False
    skills = settings.CLAUDE / "skills"
    gemini_entries = None
    for each_name in names:
        skill = skills / each_name
        if not (skill / "SKILL.md").is_file():
            return False
        policy = skill / "agents/openai.yaml"
        if policy.is_file() and "allow_implicit_invocation: false" in policy.read_text():
            target = codex / "skills" / each_name
            if not _same_skill(target, skill):
                if not target.exists():
                    return False
                print("Kept local skill. Package copy:", skill, file=sys.stderr)
            if gemini_entries is None:
                raw_entries = _read_dict(settings.GEMINI / "skills.json").get("entries", [])
                gemini_entries = raw_entries if isinstance(raw_entries, list) else []
            if not any(
                isinstance(entry, dict)
                and entry.get("path") == str(skills)
                and isinstance(entry.get("include_only"), list)
                and each_name in entry["include_only"]
                for entry in gemini_entries
            ):
                return False
        elif not _same_skill(settings.HOME / ".agents/skills" / each_name, skill):
            return False
    return True


def _release_key(version: str) -> tuple:
    base, _, suffix = version.split("+")[0].partition("-")
    if not re.fullmatch(r"\d+\.\d+\.\d+", base):
        return ()
    parts = tuple((0, int(each_part)) if each_part.isdigit() else (1, each_part) for each_part in suffix.split("."))
    return tuple(map(int, base.split("."))), not suffix, parts


class _SkillNameRunFatal(ValueError):
    """Unsafe package names prevent publication."""


def _expose_named_skills(manifest: dict, assets: Path) -> None:
    directory = settings.CODEX / "skills"
    directory.mkdir(parents=True, exist_ok=True)
    for each_path in directory.iterdir():
        if each_path.name not in manifest["skills"] and each_path.is_symlink() and each_path.readlink() == assets / "skills" / each_path.name:
            each_path.unlink()
    for each_name in manifest["skills"]:
        if Path(each_name).name != each_name or each_name in ("", ".", ".."):
            raise _SkillNameRunFatal("Invalid skill name")
        source = assets / "skills" / each_name
        target = directory / each_name
        if source.is_symlink() and (source / "SKILL.md").is_file():
            if not os.path.lexists(target):
                target.symlink_to(source, target_is_directory=True)
            elif not _same_skill(target, source):
                print("Kept existing skill", each_name, file=sys.stderr)
        elif target.is_symlink() and target.readlink() == source:
            target.unlink()


def _refresh(is_cloud: bool) -> dict:
    codex = settings.STATE / "cloud-assets" if is_cloud else settings.CODEX
    manifest = _read_dict(settings.MANIFEST)
    installed = manifest.get("version")
    stamp = settings.STATE / "full-install.json"
    installed_at = manifest.get("installedAt")
    is_verified = isinstance(installed_at, str) and bool(installed_at) and _read_dict(stamp).get("installedAt") == installed_at

    try:
        version = _run(["npm", "view", "claude-dev-env@latest", "version", settings.REGISTRY,
                       "--prefer-online", "--fetch-retries=1", "--fetch-timeout=5000", "--loglevel=error"], settings.LOOKUP_TIMEOUT).strip()
    except subprocess.CalledProcessError:
        if not installed or not _valid(manifest, codex):
            raise
        print("Registry unavailable. Using installed skills.")
        version = installed
        is_verified = True
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:-[\w.-]+)?", version):
        raise ValueError("Invalid npm release version")
    if isinstance(installed, str) and _release_key(installed) > _release_key(version):
        version = installed
    if installed != version or not is_verified or not _valid(manifest, codex):
        command = ["npx", "--yes", "--package=claude-dev-env@" + version, settings.REGISTRY, "claude-dev-env", "--update"]
        hooks = subprocess.run(settings.ALL_GIT_HOOKS_QUERY,
                               cwd=settings.STATE, capture_output=True, text=True, check=False)
        if Path(hooks.stdout.strip()).resolve() != (settings.CLAUDE / "hooks/git-hooks").resolve():
            command.append("--no-git-hooks")
        _run(command, settings.INSTALL_TIMEOUT, codex)
        manifest = _read_dict(settings.MANIFEST)
        if manifest.get("version") != version or not _valid(manifest, codex):
            raise RuntimeError("Incomplete installation of " + version)
        _atomic(stamp, json.dumps({"installedAt": manifest.get("installedAt")}).encode())
    if is_cloud:
        _expose_named_skills(manifest, codex)
    summary = _run([sys.executable, str(settings.LINKER), "--codex-home", str(settings.CODEX)], settings.LINK_TIMEOUT, codex).strip()
    print(version, len(manifest["skills"]), "skills", summary)
    if re.search(r"\b[1-9]\d* skipped", summary):
        print(summary, file=sys.stderr)
    return manifest


def _main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", choices=settings.ALL_SOURCES)
    source = parser.parse_args().source
    if source == "claude" and os.environ.get(settings.BRIDGE_ENV) == "1":
        return
    if Path(os.environ.get(settings.CLAUDE_ENV) or settings.CLAUDE).resolve() != settings.CLAUDE.resolve():
        sys.exit("Session refresh requires the default Claude home")
    settings.STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock = settings.CLAUDE / "refresh-on-start.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("a") as handle, (settings.STATE / "refresh.log").open("a") as log, contextlib.redirect_stdout(log):
        fcntl.flock(handle, fcntl.LOCK_EX)
        print(time.strftime("%FT%T%z"), source, flush=True)
        marker = settings.STATE / "installed"
        had_install = source in settings.ALL_HOSTS and marker.exists()
        if source == "disable" or (had_install and not settings.MANIFEST.exists() and not settings.LINKER.exists()
                                   and not any(Path(each_file).exists() for each_file in marker.read_text().splitlines())):
            _register(False)
            marker.unlink(missing_ok=True)
            return
        if source == "install":
            preferences = settings.STATE / "plugin-opt-outs.json"
            opt_outs = set(_read_opt_outs(preferences))
            opt_outs.update(each_key for each_key in os.environ if each_key.startswith("CDE_INSTALL_") and os.environ[each_key] == "0")
            _atomic(preferences, json.dumps(sorted(each_key for each_key in opt_outs if os.environ.get(each_key) != "1")).encode())
            _atomic(settings.STATE / settings.CONFIG_FILE, (Path(__file__).resolve().parent / settings.CONFIG_FILE).read_bytes())
            _atomic(settings.SCRIPT, Path(__file__).read_bytes())
        try:
            manifest = _refresh(source == "cloud")
            if source != "cloud":
                package_files = (str(settings.HOME / ".agents/skills" / each_name / "SKILL.md") for each_name in manifest["skills"])
                _atomic(marker, os.linesep.join(package_files).encode())
        except (OSError, ValueError, subprocess.SubprocessError, RuntimeError) as error:
            print(type(error).__name__, str(error))
            error_stderr = getattr(error, "stderr", None)
            if error_stderr:
                print(error_stderr.strip() if isinstance(error_stderr, str) else error_stderr.decode("utf-8", "replace").strip())
            sys.exit("claude-dev-env refresh failed. See " + str(settings.STATE / "refresh.log"))
        finally:
            if source == "install":
                _register(True)

    if source == "cloud":
        print(f"claude-dev-env {manifest['version']}: {len(manifest['skills'])} skills in {settings.CLAUDE}/skills")
    if source in settings.ALL_HOSTS:
        context = (f"claude-dev-env {manifest['version']} skills in {settings.CLAUDE}/skills/<name>/SKILL.md: "
                   + settings.NAME_SEPARATOR.join(manifest["skills"])
                   + ". Honor explicit invocation restrictions in each skill.")
        if source == "antigravity":
            print(json.dumps({"injectSteps": [{"systemMessage": {"systemMessage": context}}]}))
        else:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context}}))


if __name__ == "__main__":
    _main()
