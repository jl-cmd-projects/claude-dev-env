"""Paths, file keys, and report lines for the link_plugin_skills script."""

from pathlib import Path

CLAUDE_HOME_DIRECTORY_NAME = ".claude"
AGENTS_HOME_DIRECTORY_NAME = ".agents"
DEFAULT_CLAUDE_HOME = Path.home() / CLAUDE_HOME_DIRECTORY_NAME
INSTALLED_PLUGINS_RELATIVE_PATH = Path("plugins") / "installed_plugins.json"
PLUGIN_CACHE_RELATIVE_PATH = Path("plugins") / "cache"
SETTINGS_FILE_NAME = "settings.json"
SKILLS_DIRECTORY_NAME = "skills"
SKILL_MANIFEST_FILE_NAME = "SKILL.md"
ENABLED_PLUGINS_KEY = "enabledPlugins"
PLUGINS_KEY = "plugins"
INSTALL_PATH_KEY = "installPath"
LAST_UPDATED_KEY = "lastUpdated"
CODEX_HOME_ENVIRONMENT_VARIABLE = "CODEX_HOME"
CODEX_HOME_DIRECTORY_NAME = ".codex"
CODEX_CONFIG_FILE_NAME = "config.toml"
CODEX_CONFIG_ENCODING = "utf-8-sig"
CODEX_PLUGINS_KEY = "plugins"
CODEX_ENABLED_KEY = "enabled"
CODEX_CONFIG_UNPARSED_REPORT = (
    "could not parse {path}, so no plugin counts as loaded by Codex"
)
CREATED_REPORT = "linked {name} -> {target}"
REPOINTED_REPORT = "re-pointed {name} -> {target}"
REMOVED_REPORT = "removed {name} (its skill left the plugin, the plugin is off, or Codex loads the plugin itself)"
CLAUDE_FOLDER_REMOVED_REPORT = "removed {name} from the Claude skills directory"
SKIPPED_REPORT = (
    "skipped {name}: a skill the plugin does not own already uses that name"
)
SUMMARY_REPORT = "{linked} linked, {repointed} re-pointed, {removed} removed, {skipped} skipped, {kept} unchanged"
LINKED_OUTCOME = "linked"
REPOINTED_OUTCOME = "repointed"
REMOVED_OUTCOME = "removed"
SKIPPED_OUTCOME = "skipped"
KEPT_OUTCOME = "kept"
WINDOWS_EXTENDED_PREFIX = "\\\\?\\"
WINDOWS_UNC_PREFIX = "\\\\?\\UNC\\"
PLUGIN_SKILL_SUBPATH_COMPONENTS = 5
