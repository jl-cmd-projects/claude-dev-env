"""Check the user configuration digest and the CLI version reader."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from trial_support.user_config import (
    antigravity_user_home,
    cli_version,
    shared_config_files,
    user_config_digest,
    user_config_files,
)


def _codex_home(home: Path) -> Path:
    (home / "rules").mkdir(parents=True)
    (home / "skills" / "one").mkdir(parents=True)
    (home / "sessions").mkdir()
    (home / "config.toml").write_text('model = "x"\n', encoding="utf-8")
    (home / "rules" / "default.rules").write_text("allow\n", encoding="utf-8")
    (home / "skills" / "one" / "SKILL.md").write_text("# one\n", encoding="utf-8")
    (home / "skills" / "one" / "notes.md").write_text("ignored\n", encoding="utf-8")
    (home / "sessions" / "rollout.jsonl").write_text("{}\n", encoding="utf-8")
    (home / "auth.json").write_text("{}\n", encoding="utf-8")
    return home


def should_list_only_the_configuration_a_codex_session_loads(tmp_path: Path) -> None:
    home = _codex_home(tmp_path / "codex-home")
    assert [each_name for each_name, _ in user_config_files("codex", home)] == [
        "config.toml",
        "rules/default.rules",
        "skills/one/SKILL.md",
    ]


def should_change_the_digest_when_a_loaded_file_changes_and_only_then(
    tmp_path: Path,
) -> None:
    home = _codex_home(tmp_path / "codex-home")
    first_digest = user_config_digest("codex", home)
    assert len(first_digest) == 12
    (home / "sessions" / "rollout.jsonl").write_text('{"more": 1}\n', encoding="utf-8")
    (home / "skills" / "one" / "notes.md").write_text(
        "still ignored\n", encoding="utf-8"
    )
    assert user_config_digest("codex", home) == first_digest
    (home / "rules" / "default.rules").write_text("deny\n", encoding="utf-8")
    assert user_config_digest("codex", home) != first_digest


def should_frame_names_relative_to_the_home_so_two_homes_with_equal_files_agree(
    tmp_path: Path,
) -> None:
    assert user_config_digest(
        "codex", _codex_home(tmp_path / "a")
    ) == user_config_digest("codex", _codex_home(tmp_path / "b"))


def should_read_the_antigravity_files_under_the_gemini_home(tmp_path: Path) -> None:
    (tmp_path / "antigravity-cli" / "skills" / "s").mkdir(parents=True)
    (tmp_path / "GEMINI.md").write_text("rules\n", encoding="utf-8")
    (tmp_path / "antigravity-cli" / "settings.json").write_text(
        "{}\n", encoding="utf-8"
    )
    (tmp_path / "antigravity-cli" / "skills" / "s" / "SKILL.md").write_text(
        "# s\n", encoding="utf-8"
    )
    (tmp_path / "antigravity-cli" / "history.jsonl").write_text(
        "{}\n", encoding="utf-8"
    )
    assert [each_name for each_name, _ in user_config_files("agy", tmp_path)] == [
        "GEMINI.md",
        "antigravity-cli/settings.json",
        "antigravity-cli/skills/s/SKILL.md",
    ]


def should_read_the_first_version_line_or_none(tmp_path: Path) -> None:
    version_script = tmp_path / "version.py"
    version_script.write_text(
        "import sys\nprint('tool 1.2.3')\nprint('more')\n", encoding="utf-8"
    )
    assert cli_version((sys.executable, str(version_script))) == "tool 1.2.3"
    failing_script = tmp_path / "failing.py"
    failing_script.write_text("import sys\nsys.exit(3)\n", encoding="utf-8")
    assert cli_version((sys.executable, str(failing_script))) is None
    assert cli_version((str(tmp_path / "no-such-cli.exe"),)) is None


def should_find_the_antigravity_home_under_the_user_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    assert antigravity_user_home() == tmp_path / ".gemini"


def should_add_the_shared_codex_skills_from_the_user_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = _codex_home(tmp_path / "codex-home")
    user_home = tmp_path / "user"
    (user_home / ".agents" / "skills" / "two").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: user_home))
    first_digest = user_config_digest("codex", home)
    (user_home / ".agents" / "skills" / "two" / "SKILL.md").write_text(
        "# two\n", encoding="utf-8"
    )
    assert shared_config_files("codex", user_home) == [
        (
            "user-home/.agents/skills/two/SKILL.md",
            user_home / ".agents" / "skills" / "two" / "SKILL.md",
        )
    ]
    assert shared_config_files("agy", user_home) == []
    assert user_config_digest("codex", home) != first_digest


def should_read_the_agy_hooks_file(tmp_path: Path) -> None:
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "hooks.json").write_text("{}\n", encoding="utf-8")
    assert [each_name for each_name, _ in user_config_files("agy", tmp_path)] == [
        "config/hooks.json"
    ]
