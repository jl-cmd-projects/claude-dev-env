"""Check that an arm cannot pass a flag that changes the session's agents, plugins, directories or slash commands."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from trial_support.definitions import TrialRunFatal, load_arms

BASE_ARM = {
    "harness": "claude-code",
    "arm": "baseline",
    "model": "claude-fable-5-2",
    "reasoning_effort": "high",
    "extra_cli_arguments": [],
    "prompt_prefix": "",
    "setting_sources": None,
    "max_turns": 60,
}


def _arms_file(tmp_path: Path, all_extra_words: list[str]) -> Path:
    treatment = {**BASE_ARM, "arm": "treatment", "extra_cli_arguments": all_extra_words}
    arms_path = tmp_path / "arms.json"
    arms_path.write_text(json.dumps({"arms": [BASE_ARM, treatment]}), encoding="utf-8")
    return arms_path


@pytest.mark.parametrize(
    "all_extra_words",
    [
        ["--agent", "reviewer"],
        ["--agents", "{}"],
        ["--plugin-dir=C:/plugins"],
        ["--add-dir", "C:/elsewhere"],
        ["--disable-slash-commands"],
    ],
)
def should_refuse_a_flag_that_changes_the_session_surface(
    tmp_path: Path, all_extra_words: list[str]
) -> None:
    with pytest.raises(TrialRunFatal, match="may not set runner flags"):
        load_arms(_arms_file(tmp_path, all_extra_words))


def should_keep_a_flag_that_only_starts_like_one(tmp_path: Path) -> None:
    all_arms = load_arms(_arms_file(tmp_path, ["--agentic-note"]))
    assert all_arms[1].extra_cli_arguments == ("--agentic-note",)
