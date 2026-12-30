"""Linux session refresh paths and command settings."""
import os
from pathlib import Path

HOME = Path.home()
STATE = HOME / ".local/share/cde-session"
CLAUDE = HOME / ".claude"
CODEX = Path(os.environ.get("CODEX_HOME") or HOME / ".codex")
GEMINI = HOME / ".gemini/config"
MANIFEST = CLAUDE / ".claude-dev-env-manifest.json"
LINKER = CLAUDE / "skills/sync-dev-env/scripts/link_plugin_skills.py"
SCRIPT = STATE / "session_skills.py"
REGISTRY = "--registry=https://registry.npmjs.org/"
ALL_HOSTS = ("claude", "codex", "antigravity")
ALL_SOURCES = ("install", "disable", *ALL_HOSTS, "cloud")
CONFIG_FILE = Path("dev_env_scripts_constants/session_skills_constants.py")
HOOK_TIMEOUT = 600
JSON_INDENT = 2
CODEX_ENV = "CODEX_HOME"
CLAUDE_ENV = "CLAUDE_CONFIG_DIR"
BRIDGE_ENV = "ANTIGRAVITY_HOOK_BRIDGE"
LOOKUP_TIMEOUT = 20
INSTALL_TIMEOUT = 450
LINK_TIMEOUT = 30
ALL_GIT_HOOKS_QUERY = ["git", "config", "--global", "--path", "--get", "core.hooksPath"]
NAME_SEPARATOR = ", "
