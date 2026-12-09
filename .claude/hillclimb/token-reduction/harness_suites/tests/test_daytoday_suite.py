"""Check the committed day-to-day suite and every rule its loader enforces."""

from __future__ import annotations

import copy
import hashlib
import json
import re
from pathlib import Path

import pytest

from harness_suites.config.daytoday_suite_constants import (
    ALL_LAUNCHER_SET_FLAGS,
    ALL_REFUSED_ENVIRONMENT_KEYS,
    DAYTODAY_ARMS_ROOT,
    DAYTODAY_SUITE_PATH,
)
from harness_suites.daytoday_suite import (
    DaytodaySuite,
    load_daytoday_suite,
    parse_daytoday_suite,
)
from harness_suites.fields import SuiteRunFatal

PLACEHOLDER_SHA256 = "0123456789ab"


def _framed_sha256_prefix(all_named_inputs: list[tuple[str, bytes]]) -> str:
    hasher = hashlib.sha256()
    for each_name, each_bytes in sorted(all_named_inputs):
        hasher.update(each_name.encode("utf-8"))
        hasher.update(b"\x00")
        hasher.update(len(each_bytes).to_bytes(8, "big"))
        hasher.update(each_bytes)
    return hasher.hexdigest()[:12]


def _document() -> dict[str, object]:
    document = json.loads(DAYTODAY_SUITE_PATH.read_text(encoding="utf-8"))
    assert isinstance(document, dict)
    return document


def _baseline_entry() -> dict[str, object]:
    all_arms = _document()["arms"]
    assert isinstance(all_arms, list)
    return copy.deepcopy(all_arms[0])


def _treatment_entry(arm_name: str = "lean", **all_levers: object) -> dict[str, object]:
    entry = _baseline_entry()
    entry["arm"] = arm_name
    entry["hypothesis"] = "context-compaction"
    entry.update(all_levers)
    return entry


def _with_arms(*all_arm_entries: dict[str, object]) -> dict[str, object]:
    document = _document()
    document["arms"] = list(all_arm_entries)
    return document


def _parse(
    document: dict[str, object], agents_root: Path | None = None
) -> DaytodaySuite:
    if agents_root is None:
        return parse_daytoday_suite(
            document, "claude_daytoday.json", 1, PLACEHOLDER_SHA256
        )
    return parse_daytoday_suite(
        document, "claude_daytoday.json", 1, PLACEHOLDER_SHA256, agents_root
    )


def _agents_root(tmp_path: Path, folder_name: str, all_files: dict[str, bytes]) -> Path:
    folder = tmp_path / "daytoday_agents" / folder_name
    folder.mkdir(parents=True)
    for each_name, each_bytes in all_files.items():
        (folder / each_name).write_bytes(each_bytes)
    return tmp_path / "daytoday_agents"


def should_load_the_committed_suite_at_ladder_step_one() -> None:
    suite = load_daytoday_suite(DAYTODAY_SUITE_PATH, 1)
    step = suite.step
    assert (step.model, step.reasoning_effort) == ("claude-sonnet-5-5", "medium")
    assert (step.setting_sources, step.agent) == (
        "user,project,local",
        "dev-env-session",
    )
    assert step.max_turns >= 1 and step.timeout_seconds >= 1
    assert suite.harness == "claude-daytoday"
    assert [each_arm.arm for each_arm in suite.arms] == ["baseline"]
    baseline = suite.arm_named("baseline")
    assert not baseline.has_levers()
    assert baseline.agent_files is None and baseline.all_agent_file_paths == ()


def should_digest_the_suite_bytes_and_an_empty_agent_file_set() -> None:
    suite = load_daytoday_suite(DAYTODAY_SUITE_PATH, 1)
    assert (
        suite.suite_sha256
        == hashlib.sha256(DAYTODAY_SUITE_PATH.read_bytes()).hexdigest()[:12]
    )
    assert suite.agent_files_sha256 == hashlib.sha256(b"").hexdigest()[:12]


def should_refuse_a_ladder_step_the_suite_lacks() -> None:
    with pytest.raises(SuiteRunFatal, match="no step 2"):
        load_daytoday_suite(DAYTODAY_SUITE_PATH, 2)


def should_refuse_a_file_that_is_not_strict_json(tmp_path: Path) -> None:
    broken_path = tmp_path / "claude_daytoday.json"
    broken_path.write_text('{"harness": "a", "harness": "b"}', encoding="utf-8")
    with pytest.raises(SuiteRunFatal, match="strict JSON"):
        load_daytoday_suite(broken_path, 1)


@pytest.mark.parametrize(
    "removed_key", ["setting_sources", "agent", "max_turns", "timeout_seconds"]
)
def should_refuse_a_suite_missing_a_key(removed_key: str) -> None:
    document = _document()
    del document[removed_key]
    with pytest.raises(SuiteRunFatal, match="exactly the keys"):
        _parse(document)


def should_refuse_an_unknown_suite_key() -> None:
    document = _document()
    document["task_ids"] = []
    with pytest.raises(SuiteRunFatal, match="exactly the keys"):
        _parse(document)


def should_refuse_an_unknown_arm_key() -> None:
    entry = _baseline_entry()
    entry["run_approved"] = True
    with pytest.raises(
        SuiteRunFatal, match=r"arms\[0\]: must be an object with exactly the keys"
    ):
        _parse(_with_arms(entry))


def should_refuse_another_harness_name() -> None:
    document = _document()
    document["harness"] = "claude-code"
    with pytest.raises(SuiteRunFatal, match="harness"):
        _parse(document)


def should_refuse_an_effort_claude_code_does_not_offer() -> None:
    document = _document()
    document["ladder"] = [
        {"ladder_step": 1, "model": "claude-sonnet-5-5", "reasoning_effort": "ultra"}
    ]
    with pytest.raises(SuiteRunFatal, match="reasoning_effort"):
        _parse(document)


@pytest.mark.parametrize("setting_sources", ["", "user,user", "user,global", "User"])
def should_refuse_unknown_or_repeated_setting_sources(setting_sources: str) -> None:
    document = _document()
    document["setting_sources"] = setting_sources
    with pytest.raises(SuiteRunFatal, match="setting_sources"):
        _parse(document)


def should_accept_several_setting_sources() -> None:
    document = _document()
    document["setting_sources"] = "user,project,local"
    assert _parse(document).step.setting_sources == "user,project,local"


@pytest.mark.parametrize("flag_name", sorted(ALL_LAUNCHER_SET_FLAGS))
def should_refuse_an_extra_word_naming_a_launcher_flag(flag_name: str) -> None:
    entry = _treatment_entry(extra_cli_arguments=[flag_name, "value"])
    with pytest.raises(SuiteRunFatal, match="the launcher sets"):
        _parse(_with_arms(_baseline_entry(), entry))


@pytest.mark.parametrize(
    "flag_name",
    [
        "--resume",
        "-r",
        "--continue",
        "-c",
        "--session-id",
        "--add-dir",
        "--mcp-config",
        "--plugin-dir",
    ],
)
def should_refuse_an_extra_word_that_resumes_a_session_or_adds_files_servers_or_plugins(
    flag_name: str,
) -> None:
    for each_words in ([flag_name, "value"], [f"{flag_name}=value"]):
        entry = _treatment_entry(extra_cli_arguments=each_words)
        with pytest.raises(SuiteRunFatal, match=f"the launcher sets {flag_name}"):
            _parse(_with_arms(_baseline_entry(), entry))


def should_refuse_a_launcher_flag_written_with_its_value() -> None:
    entry = _treatment_entry(extra_cli_arguments=["--model=claude-opus-5-5"])
    with pytest.raises(SuiteRunFatal, match="the launcher sets --model"):
        _parse(_with_arms(_baseline_entry(), entry))


def should_accept_other_extra_words_in_order() -> None:
    entry = _treatment_entry(extra_cli_arguments=["--disallowedTools", "WebSearch"])
    suite = _parse(_with_arms(_baseline_entry(), entry))
    assert suite.arm_named("lean").extra_cli_arguments == (
        "--disallowedTools",
        "WebSearch",
    )


@pytest.mark.parametrize("environment_key", sorted(ALL_REFUSED_ENVIRONMENT_KEYS))
def should_refuse_an_env_key_that_moves_files_or_the_account(
    environment_key: str,
) -> None:
    entry = _treatment_entry(env={environment_key: "x"})
    with pytest.raises(SuiteRunFatal, match=environment_key):
        _parse(_with_arms(_baseline_entry(), entry))


@pytest.mark.parametrize("environment_key", sorted(ALL_REFUSED_ENVIRONMENT_KEYS))
def should_refuse_the_same_key_in_the_settings_env(environment_key: str) -> None:
    entry = _treatment_entry(settings={"env": {environment_key: "x"}})
    with pytest.raises(SuiteRunFatal, match=environment_key):
        _parse(_with_arms(_baseline_entry(), entry))


@pytest.mark.parametrize(
    "environment",
    [{"lower_case": "1"}, {"CLAUDE_CODE_AUTO_COMPACT_WINDOW": 100000}, ["A"]],
)
def should_refuse_a_malformed_env(environment: object) -> None:
    entry = _treatment_entry(env=environment)
    with pytest.raises(SuiteRunFatal, match=r"\.env"):
        _parse(_with_arms(_baseline_entry(), entry))


def should_keep_env_pairs_sorted_and_settings_canonical() -> None:
    entry = _treatment_entry(
        env={"ZED_SWITCH": "1", "CLAUDE_CODE_AUTO_COMPACT_WINDOW": "100000"},
        settings={"b": 1, "a": {"y": 2, "x": 1}},
    )
    arm = _parse(_with_arms(_baseline_entry(), entry)).arm_named("lean")
    assert arm.all_environment == (
        ("CLAUDE_CODE_AUTO_COMPACT_WINDOW", "100000"),
        ("ZED_SWITCH", "1"),
    )
    assert arm.settings_text == '{"a":{"x":1,"y":2},"b":1}'


@pytest.mark.parametrize(
    "agents_json",
    [
        {"helper": {"description": "Helps."}},
        {"helper": {"description": "", "prompt": "Do it."}},
        {"helper": "Do it."},
        {"bad name": {"description": "Helps.", "prompt": "Do it."}},
        [],
    ],
)
def should_refuse_an_agent_definition_without_text(agents_json: object) -> None:
    entry = _treatment_entry(agents_json=agents_json)
    with pytest.raises(SuiteRunFatal, match="agents_json"):
        _parse(_with_arms(_baseline_entry(), entry))


def should_accept_an_agent_definition_with_description_and_prompt() -> None:
    entry = _treatment_entry(
        agents_json={
            "helper": {"description": "Helps.", "prompt": "Do it.", "model": "haiku"}
        }
    )
    arm = _parse(_with_arms(_baseline_entry(), entry)).arm_named("lean")
    assert json.loads(arm.agents_text)["helper"]["model"] == "haiku"


def should_pin_agent_files_by_their_digest(tmp_path: Path) -> None:
    all_files = {
        "b-helper.md": b"---\nname: b\n---\nB.\n",
        "a-helper.md": b"---\nname: a\n---\nA.\n",
    }
    agents_root = _agents_root(tmp_path, "lean-set", all_files)
    entry = _treatment_entry(agent_files="lean-set")
    suite = _parse(_with_arms(_baseline_entry(), entry), agents_root)
    arm = suite.arm_named("lean")
    assert [each_path.name for each_path in arm.all_agent_file_paths] == [
        "a-helper.md",
        "b-helper.md",
    ]
    expected = _framed_sha256_prefix(
        [
            ("lean-set/" + each_name, each_bytes)
            for each_name, each_bytes in all_files.items()
        ]
    )
    assert arm.agent_files_sha256 == expected
    assert suite.agent_files_sha256 == expected


def should_move_the_combined_digest_when_an_agent_file_changes(tmp_path: Path) -> None:
    agents_root = _agents_root(tmp_path, "lean-set", {"helper.md": b"one\n"})
    document = _with_arms(_baseline_entry(), _treatment_entry(agent_files="lean-set"))
    first_digest = _parse(document, agents_root).agent_files_sha256
    (agents_root / "lean-set" / "helper.md").write_bytes(b"two\n")
    assert _parse(document, agents_root).agent_files_sha256 != first_digest


def should_refuse_a_missing_agent_folder(tmp_path: Path) -> None:
    entry = _treatment_entry(agent_files="absent")
    with pytest.raises(SuiteRunFatal, match="no agent folder"):
        _parse(_with_arms(_baseline_entry(), entry), tmp_path)


def should_refuse_an_empty_agent_folder(tmp_path: Path) -> None:
    agents_root = _agents_root(tmp_path, "empty", {})
    entry = _treatment_entry(agent_files="empty")
    with pytest.raises(SuiteRunFatal, match="one or more"):
        _parse(_with_arms(_baseline_entry(), entry), agents_root)


def should_refuse_an_agent_folder_with_other_files(tmp_path: Path) -> None:
    agents_root = _agents_root(
        tmp_path, "mixed", {"helper.md": b"A.\n", "notes.txt": b"x\n"}
    )
    entry = _treatment_entry(agent_files="mixed")
    with pytest.raises(SuiteRunFatal, match="notes.txt"):
        _parse(_with_arms(_baseline_entry(), entry), agents_root)


def should_refuse_an_agent_folder_with_a_subfolder(tmp_path: Path) -> None:
    agents_root = _agents_root(tmp_path, "nested", {"helper.md": b"A.\n"})
    (agents_root / "nested" / "inner.md").mkdir()
    entry = _treatment_entry(agent_files="nested")
    with pytest.raises(SuiteRunFatal, match="inner.md"):
        _parse(_with_arms(_baseline_entry(), entry), agents_root)


@pytest.mark.parametrize(
    ("lever_name", "lever_setting"),
    [
        ("env", {"CLAUDE_CODE_AUTO_COMPACT_WINDOW": "100000"}),
        ("settings", {"autoCompactWindow": 100000}),
        ("agents_json", {"helper": {"description": "Helps.", "prompt": "Do it."}}),
        ("prompt_prefix", "Be brief. "),
        ("append_subagent_system_prompt", "Reply in one line."),
        ("extra_cli_arguments", ["--disallowedTools", "WebSearch"]),
    ],
)
def should_refuse_a_baseline_that_sets_a_lever(
    lever_name: str, lever_setting: object
) -> None:
    entry = _baseline_entry()
    entry[lever_name] = lever_setting
    with pytest.raises(SuiteRunFatal, match="sets no lever"):
        _parse(_with_arms(entry))


def should_refuse_a_suite_without_one_baseline() -> None:
    with pytest.raises(SuiteRunFatal, match="exactly one 'baseline'"):
        _parse(_with_arms(_treatment_entry(prompt_prefix="x")))
    with pytest.raises(SuiteRunFatal, match="share a name"):
        _parse(_with_arms(_baseline_entry(), _baseline_entry()))


def should_refuse_a_treatment_with_no_lever() -> None:
    with pytest.raises(SuiteRunFatal, match="sets at least one lever"):
        _parse(_with_arms(_baseline_entry(), _treatment_entry()))


def should_refuse_a_treatment_naming_the_baseline_hypothesis() -> None:
    entry = _treatment_entry(prompt_prefix="x")
    entry["hypothesis"] = "baseline"
    with pytest.raises(SuiteRunFatal, match="names its hypothesis"):
        _parse(_with_arms(_baseline_entry(), entry))


def should_refuse_an_unknown_hypothesis() -> None:
    entry = _treatment_entry(prompt_prefix="x")
    entry["hypothesis"] = "smaller"
    with pytest.raises(SuiteRunFatal, match="hypothesis"):
        _parse(_with_arms(_baseline_entry(), entry))


def should_refuse_two_arms_with_one_name_ignoring_case() -> None:
    with pytest.raises(SuiteRunFatal, match="share a name"):
        _parse(
            _with_arms(
                _baseline_entry(),
                _treatment_entry("Lean", prompt_prefix="x"),
                _treatment_entry("lean", prompt_prefix="y"),
            )
        )


def should_refuse_two_arms_with_the_same_levers() -> None:
    with pytest.raises(SuiteRunFatal, match="same levers"):
        _parse(
            _with_arms(
                _baseline_entry(),
                _treatment_entry("lean-a", prompt_prefix="x"),
                _treatment_entry("lean-b", prompt_prefix="x"),
            )
        )


def should_refuse_a_string_lever_of_another_type() -> None:
    entry = _treatment_entry(prompt_prefix=["x"])
    with pytest.raises(SuiteRunFatal, match="prompt_prefix"):
        _parse(_with_arms(_baseline_entry(), entry))


def should_name_a_missing_arm() -> None:
    suite = load_daytoday_suite(DAYTODAY_SUITE_PATH, 1)
    with pytest.raises(SuiteRunFatal, match="no arm named 'lean'"):
        suite.arm_named("lean")


AUDIT_DELTA: dict[str, object] = {
    "remove_hooks": [
        {"event": "PreToolUse", "script": "routing/spawn_hook.py"},
        {"event": "Stop", "script": "cde-hooks.exe"},
    ],
    "remove_keys": ["statusLine"],
    "set_keys": {"enabledPlugins": {"booster@market": False}},
}
AUDIT_OVERLAY: dict[str, bytes] = {
    "CLAUDE.md": b"# Rules\n",
    "agents/dev-env-session.md": b"---\nname: dev-env-session\n---\nLean.\n",
    "rules/one-rule.md": b"# One rule\n",
}


def _arms_root(
    tmp_path: Path,
    delta: object = AUDIT_DELTA,
    all_overlay_files: dict[str, bytes] | None = None,
    arm_name: str = "audit",
) -> Path:
    arm_folder = tmp_path / "daytoday_arms" / arm_name
    arm_folder.mkdir(parents=True)
    (arm_folder / "settings_delta.json").write_text(json.dumps(delta), encoding="utf-8")
    for each_name, each_bytes in (
        AUDIT_OVERLAY if all_overlay_files is None else all_overlay_files
    ).items():
        target = arm_folder / "overlay" / each_name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(each_bytes)
    return tmp_path / "daytoday_arms"


def _audit_entry(arm_name: str = "audit", **all_fields: object) -> dict[str, object]:
    entry = _treatment_entry(arm_name)
    entry["hypothesis"] = "user-config-gating"
    entry.update(
        {
            "setting_sources": "project,local",
            "settings_from_user_delta": f"{arm_name}/settings_delta.json",
            "overlay_files": f"{arm_name}/overlay",
        }
    )
    entry.update(all_fields)
    return entry


def _parse_audit(
    tmp_path: Path, arms_root: Path, *all_arm_entries: dict[str, object]
) -> DaytodaySuite:
    return parse_daytoday_suite(
        _with_arms(_baseline_entry(), *all_arm_entries),
        "claude_daytoday.json",
        1,
        PLACEHOLDER_SHA256,
        tmp_path / "daytoday_agents",
        arms_root,
    )


def should_load_an_audit_arm_with_its_sources_delta_and_overlay(
    tmp_path: Path,
) -> None:
    arms_root = _arms_root(tmp_path)
    suite = _parse_audit(tmp_path, arms_root, _audit_entry())
    arm = suite.arm_named("audit")
    assert arm.setting_sources == "project,local" and arm.has_own_setting_sources
    assert suite.arm_named("baseline").setting_sources == "user,project,local"
    assert suite.step.setting_sources == "user,project,local"
    delta = arm.settings_delta
    assert delta is not None
    assert delta.relative_path == "audit/settings_delta.json"
    assert [(each.event, each.script) for each in delta.all_hook_removals] == [
        ("PreToolUse", "routing/spawn_hook.py"),
        ("Stop", "cde-hooks.exe"),
    ]
    assert delta.all_removed_keys == ("statusLine",)
    assert json.loads(delta.set_keys_text) == {
        "enabledPlugins": {"booster@market": False}
    }
    delta_bytes = (arms_root / "audit" / "settings_delta.json").read_bytes()
    assert delta.sha256 == _framed_sha256_prefix(
        [("audit/settings_delta.json", delta_bytes)]
    )
    assert suite.settings_delta_sha256 == delta.sha256
    assert arm.overlay_files == "audit/overlay"
    assert [each.relative_target.as_posix() for each in arm.all_overlay_files] == [
        "CLAUDE.md",
        "agents/dev-env-session.md",
        "rules/one-rule.md",
    ]
    expected_overlay = _framed_sha256_prefix(
        [
            ("audit/overlay/" + each_name, each_bytes)
            for each_name, each_bytes in AUDIT_OVERLAY.items()
        ]
    )
    assert arm.overlay_files_sha256 == expected_overlay
    assert suite.agent_files_sha256 == expected_overlay


def should_join_overlay_files_to_the_agent_file_digest(tmp_path: Path) -> None:
    arms_root = _arms_root(tmp_path)
    agents_root = _agents_root(tmp_path, "lean-set", {"helper.md": b"one\n"})
    document = _with_arms(
        _baseline_entry(),
        _treatment_entry(agent_files="lean-set"),
        _audit_entry(),
    )
    suite = parse_daytoday_suite(
        document, "claude_daytoday.json", 1, PLACEHOLDER_SHA256, agents_root, arms_root
    )
    assert suite.agent_files_sha256 == _framed_sha256_prefix(
        [
            ("lean-set/helper.md", b"one\n"),
            *(
                ("audit/overlay/" + each_name, each_bytes)
                for each_name, each_bytes in AUDIT_OVERLAY.items()
            ),
        ]
    )
    first_digest = suite.agent_files_sha256
    (arms_root / "audit" / "overlay" / "CLAUDE.md").write_bytes(b"# Changed\n")
    assert (
        parse_daytoday_suite(
            document,
            "claude_daytoday.json",
            1,
            PLACEHOLDER_SHA256,
            agents_root,
            arms_root,
        ).agent_files_sha256
        != first_digest
    )


def should_count_own_setting_sources_as_a_lever_only_when_they_differ(
    tmp_path: Path,
) -> None:
    same_sources = _treatment_entry(setting_sources="user,project,local")
    with pytest.raises(SuiteRunFatal, match="sets at least one lever"):
        _parse(_with_arms(_baseline_entry(), same_sources))
    other_sources = _treatment_entry(setting_sources="project,local")
    arm = _parse(_with_arms(_baseline_entry(), other_sources)).arm_named("lean")
    assert arm.has_levers() and arm.setting_sources == "project,local"
    baseline = _baseline_entry()
    baseline["setting_sources"] = "project"
    with pytest.raises(SuiteRunFatal, match="sets no lever"):
        _parse(_with_arms(baseline))


@pytest.mark.parametrize("setting_sources", ["", "user,user", "global", 7])
def should_refuse_arm_setting_sources_the_suite_value_would_refuse(
    setting_sources: object,
) -> None:
    entry = _treatment_entry(setting_sources=setting_sources)
    with pytest.raises(SuiteRunFatal, match=r"arms\[1\]\.setting_sources"):
        _parse(_with_arms(_baseline_entry(), entry))


@pytest.mark.parametrize(
    "delta_path",
    [
        "other/settings_delta.json",
        "audit/../audit/settings_delta.json",
        "/audit/settings_delta.json",
        "audit",
        "audit/.hidden.json",
        ["audit", "settings_delta.json"],
    ],
)
def should_refuse_a_delta_path_outside_the_arm_folder(
    tmp_path: Path, delta_path: object
) -> None:
    arms_root = _arms_root(tmp_path)
    with pytest.raises(SuiteRunFatal, match="settings_from_user_delta: must be null"):
        _parse_audit(
            tmp_path, arms_root, _audit_entry(settings_from_user_delta=delta_path)
        )


def should_refuse_a_missing_delta_file_or_another_suffix(tmp_path: Path) -> None:
    arms_root = _arms_root(tmp_path)
    (arms_root / "audit" / "delta.txt").write_text("{}", encoding="utf-8")
    for each_path in ("audit/absent.json", "audit/delta.txt", "audit/overlay"):
        with pytest.raises(SuiteRunFatal, match="no .json file"):
            _parse_audit(
                tmp_path, arms_root, _audit_entry(settings_from_user_delta=each_path)
            )


@pytest.mark.parametrize(
    ("delta", "message"),
    [
        ({**AUDIT_DELTA, "drop_user_keys": []}, "exactly the keys"),
        ({"remove_hooks": [], "remove_keys": []}, "exactly the keys"),
        ({**AUDIT_DELTA, "remove_hooks": {}}, "remove_hooks: must be a list"),
        (
            {**AUDIT_DELTA, "remove_hooks": [{"event": "Stop"}]},
            r"remove_hooks\[0\]: must be an object",
        ),
        (
            {**AUDIT_DELTA, "remove_hooks": [{"event": "stop", "script": "a.py"}]},
            r"remove_hooks\[0\]\.event",
        ),
        (
            {**AUDIT_DELTA, "remove_hooks": [{"event": "Stop", "script": "../a.py"}]},
            r"remove_hooks\[0\]\.script",
        ),
        (
            {
                **AUDIT_DELTA,
                "remove_hooks": [{"event": "Stop", "script": "C:/hooks/a.py"}],
            },
            r"remove_hooks\[0\]\.script",
        ),
        (
            {
                **AUDIT_DELTA,
                "remove_hooks": [
                    {"event": "Stop", "script": "a.py"},
                    {"event": "Stop", "script": "a.py"},
                ],
            },
            "names one removal twice",
        ),
        ({**AUDIT_DELTA, "remove_keys": ["hooks"]}, "only remove_hooks changes"),
        ({**AUDIT_DELTA, "remove_keys": ["a", "a"]}, "names one key twice"),
        ({**AUDIT_DELTA, "set_keys": {"hooks": {}}}, "only remove_hooks changes"),
        ({**AUDIT_DELTA, "set_keys": []}, "set_keys: must be an object"),
        (
            {**AUDIT_DELTA, "set_keys": {"statusLine": {}}},
            r"removes and sets the keys \['statusLine'\]",
        ),
        (
            {**AUDIT_DELTA, "set_keys": {"env": {"CLAUDE_CONFIG_DIR": "x"}}},
            "CLAUDE_CONFIG_DIR",
        ),
    ],
)
def should_refuse_a_delta_that_breaks_its_schema(
    tmp_path: Path, delta: object, message: str
) -> None:
    arms_root = _arms_root(tmp_path, delta)
    with pytest.raises(SuiteRunFatal, match=message):
        _parse_audit(tmp_path, arms_root, _audit_entry())


def should_refuse_a_delta_that_is_not_strict_json(tmp_path: Path) -> None:
    arms_root = _arms_root(tmp_path)
    (arms_root / "audit" / "settings_delta.json").write_text(
        '{"remove_keys": [], "remove_keys": []}', encoding="utf-8"
    )
    with pytest.raises(SuiteRunFatal, match="strict JSON"):
        _parse_audit(tmp_path, arms_root, _audit_entry())


def should_refuse_a_delta_that_keeps_the_user_setting_source(tmp_path: Path) -> None:
    arms_root = _arms_root(tmp_path)
    with pytest.raises(SuiteRunFatal, match="keep 'user'"):
        _parse_audit(
            tmp_path, arms_root, _audit_entry(setting_sources="user,project,local")
        )
    entry = _audit_entry()
    del entry["setting_sources"]
    with pytest.raises(SuiteRunFatal, match="keep 'user'"):
        _parse_audit(tmp_path, arms_root, entry)


def should_refuse_a_delta_beside_arm_settings(tmp_path: Path) -> None:
    arms_root = _arms_root(tmp_path)
    with pytest.raises(SuiteRunFatal, match="leaves settings empty"):
        _parse_audit(
            tmp_path, arms_root, _audit_entry(settings={"autoCompactWindow": 1})
        )


@pytest.mark.parametrize(
    "all_overlay_files",
    [
        {},
        {"CLAUDE.md": b"x\n", "settings.json": b"{}"},
        {"CLAUDE.md": b"x\n", "agents/notes.txt": b"x\n"},
        {"CLAUDE.md": b"x\n", ".hidden/rule.md": b"x\n"},
    ],
)
def should_refuse_an_overlay_with_other_files_or_none(
    tmp_path: Path, all_overlay_files: dict[str, bytes]
) -> None:
    arms_root = _arms_root(tmp_path, all_overlay_files=all_overlay_files)
    (arms_root / "audit" / "overlay").mkdir(exist_ok=True)
    with pytest.raises(SuiteRunFatal, match="must hold one or more .md files"):
        _parse_audit(tmp_path, arms_root, _audit_entry())


def should_refuse_a_missing_overlay_folder_or_one_outside_the_arm(
    tmp_path: Path,
) -> None:
    arms_root = _arms_root(tmp_path)
    with pytest.raises(SuiteRunFatal, match="no overlay folder"):
        _parse_audit(tmp_path, arms_root, _audit_entry(overlay_files="audit/absent"))
    with pytest.raises(SuiteRunFatal, match="no overlay folder"):
        _parse_audit(
            tmp_path,
            arms_root,
            _audit_entry(overlay_files="audit/settings_delta.json"),
        )
    with pytest.raises(SuiteRunFatal, match="overlay_files: must be null"):
        _parse_audit(tmp_path, arms_root, _audit_entry(overlay_files="other/overlay"))


def should_refuse_an_overlay_agent_the_agent_files_also_install(
    tmp_path: Path,
) -> None:
    arms_root = _arms_root(tmp_path)
    agents_root = _agents_root(
        tmp_path, "lean-set", {"dev-env-session.md": b"---\nname: x\n---\n"}
    )
    document = _with_arms(_baseline_entry(), _audit_entry(agent_files="lean-set"))
    with pytest.raises(SuiteRunFatal, match="both install"):
        parse_daytoday_suite(
            document,
            "claude_daytoday.json",
            1,
            PLACEHOLDER_SHA256,
            agents_root,
            arms_root,
        )


def should_tell_apart_two_arms_that_differ_only_in_their_overlay(
    tmp_path: Path,
) -> None:
    arms_root = _arms_root(tmp_path)
    _arms_root(
        tmp_path, all_overlay_files={"CLAUDE.md": b"# Other\n"}, arm_name="audit-b"
    )
    first = _audit_entry()
    second = _audit_entry("audit-b")
    suite = _parse_audit(tmp_path, arms_root, first, second)
    assert (
        suite.arm_named("audit").lever_key() != suite.arm_named("audit-b").lever_key()
    )


def should_refuse_an_unknown_optional_key_beside_the_new_ones(tmp_path: Path) -> None:
    arms_root = _arms_root(tmp_path)
    with pytest.raises(SuiteRunFatal, match="and optionally"):
        _parse_audit(tmp_path, arms_root, _audit_entry(settings_from_user=None))


def _home_spellings() -> set[str]:
    return {str(Path.home()), Path.home().as_posix()}


def should_load_the_committed_harness_audit_files() -> None:
    entry = _audit_entry("harness-audit")
    suite = parse_daytoday_suite(
        _with_arms(_baseline_entry(), entry),
        "claude_daytoday.json",
        1,
        PLACEHOLDER_SHA256,
    )
    arm = suite.arm_named("harness-audit")
    assert arm.settings_delta is not None and arm.settings_delta.all_hook_removals
    assert {each.relative_target.as_posix() for each in arm.all_overlay_files} >= {
        "CLAUDE.md",
        "AGENTS.md",
        "agents/dev-env-session.md",
        "rules/correction-lens.md",
    }
    home_spellings = _home_spellings()
    for each_path in (DAYTODAY_ARMS_ROOT / "harness-audit").rglob("*"):
        if each_path.is_file():
            text = each_path.read_text(encoding="utf-8")
            assert not any(each_home in text for each_home in home_spellings)
            assert re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text) is None
