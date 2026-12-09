"""Run the day-to-day launcher against a fake account broker and a fake ``claude``, and check its argv against the shipped unattended adapter."""

from __future__ import annotations

import copy
import dataclasses
import hashlib
import importlib
import json
import re
import sys
from pathlib import Path
from types import ModuleType

import pytest

from harness_launchers.claude_daytoday import (
    DaytodayLaunch,
    DaytodayLaunchError,
    DaytodayLaunchRequest,
    DaytodayUserSettingsError,
    apply_settings_delta,
    arm_settings,
    daytoday_argv,
    daytoday_claude_words,
    daytoday_dry_run_text,
    install_overlay_files,
    launch_daytoday_trial,
    launcher_environment,
    project_dir_name_for,
    stream_session,
    trial_files,
)
from harness_launchers.config.constants import REPOSITORY_ROOT
from harness_suites.config.daytoday_suite_constants import (
    ALL_REFUSED_ENVIRONMENT_KEYS,
    DAYTODAY_SUITE_PATH,
)
from harness_suites.daytoday_suite import (
    DaytodayArm,
    DaytodaySuite,
    load_daytoday_suite,
    parse_daytoday_suite,
)

PLACEHOLDER_SHA256 = "0123456789ab"
PLACEHOLDER_ACCOUNT_NAME = "placeholder-account"
PLACEHOLDER_SESSION = "00000000-0000-4000-8000-000000000000"
TASK_PROMPT = "Fix the failing parser test."
BROKER_SCRIPTS = REPOSITORY_ROOT / "packages" / "claude-dev-env" / "scripts"
ALL_RECORDED_KEYS = (
    "CLAUDE_CONFIG_DIR",
    "CLAUDE_CODE_PROJECT_DIR_NAME",
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY",
    "CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE",
    "CLAUDE_CODE_AUTO_COMPACT_WINDOW",
)

FAKE_BROKER_SOURCE = """
import json, os, subprocess, sys
from pathlib import Path

all_arguments = sys.argv[1:]
if all_arguments[0] == "accounts":
    print(json.dumps({"accounts": [{"name": os.environ["FAKE_ACCOUNT_NAME"], "home": os.environ["FAKE_ACCOUNT_HOME"]}]}))
    raise SystemExit(0)
separator_index = all_arguments.index("--")
all_own, all_child = all_arguments[:separator_index], all_arguments[separator_index + 1:]
report_path = Path(all_own[all_own.index("--report") + 1])
pinned = all_own[all_own.index("--account-digest") + 1] if "--account-digest" in all_own else None
if all_child[0] == "claude":
    all_child = [sys.executable, str(Path(__file__).with_name("fake_claude.py")), *all_child[1:]]
environment = dict(os.environ)
environment["CLAUDE_CONFIG_DIR"] = os.environ["FAKE_ACCOUNT_HOME"]
completed = subprocess.run(all_child, input=sys.stdin.buffer.read(), capture_output=True, env=environment)
if os.environ.get("FAKE_BROKER_MODE") != "no-report":
    report_path.write_text(json.dumps({"final_decision": {"home": os.environ["FAKE_ACCOUNT_HOME"]}, "pinned_account_digest": pinned}), encoding="utf-8")
sys.stdout.buffer.write(completed.stdout)
sys.stderr.buffer.write(completed.stderr)
raise SystemExit(completed.returncode)
"""

FAKE_CLAUDE_SOURCE = """
import json, os, sys, time
from pathlib import Path

all_arguments = sys.argv[1:]
prompt = sys.stdin.buffer.read().decode("utf-8")

def file_text(flag):
    if flag not in all_arguments:
        return None
    return Path(all_arguments[all_arguments.index(flag) + 1]).read_text(encoding="utf-8")

opt_in_path = os.environ.get("CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE")
record = {
    "argv": all_arguments,
    "cwd": os.getcwd(),
    "stdin": prompt,
    "env": {each_key: os.environ.get(each_key) for each_key in os.environ["FAKE_RECORD_KEYS"].split(",")},
    "settings": file_text("--settings"),
    "agents": file_text("--agents"),
    "subagent_prompt": file_text("--append-subagent-system-prompt-file"),
    "opt_in": Path(opt_in_path).read_text(encoding="utf-8") if opt_in_path else None,
}
Path(os.environ["FAKE_RECORD_PATH"]).write_text(json.dumps(record), encoding="utf-8")
if os.environ.get("FAKE_CLAUDE_MODE") == "sleep":
    time.sleep(120)
session = os.environ["FAKE_SESSION"]
print(json.dumps({"type": "system", "subtype": "init", "session_id": session}))
print(json.dumps({"type": "assistant", "message": {"content": []}, "session_id": session}))
print(json.dumps({"type": "result", "subtype": "success", "result": "All tests pass.", "session_id": session}))
"""


@dataclasses.dataclass(frozen=True)
class _FakeRun:
    checkout: Path
    workspace: Path
    scratch: Path
    account_home: Path
    record_path: Path


def _fake_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _FakeRun:
    checkout = tmp_path / "checkout"
    scripts = checkout / "packages" / "claude-dev-env" / "scripts"
    scripts.mkdir(parents=True)
    (scripts / "account_broker.py").write_text(FAKE_BROKER_SOURCE, encoding="utf-8")
    (scripts / "fake_claude.py").write_text(FAKE_CLAUDE_SOURCE, encoding="utf-8")
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    account_home = tmp_path / "account-home"
    account_home.mkdir()
    record_path = tmp_path / "record.json"
    monkeypatch.setenv("FAKE_ACCOUNT_HOME", str(account_home))
    monkeypatch.setenv("FAKE_ACCOUNT_NAME", PLACEHOLDER_ACCOUNT_NAME)
    monkeypatch.setenv("FAKE_RECORD_PATH", str(record_path))
    monkeypatch.setenv("FAKE_RECORD_KEYS", ",".join(ALL_RECORDED_KEYS))
    monkeypatch.setenv("FAKE_SESSION", PLACEHOLDER_SESSION)
    for each_key in ALL_RECORDED_KEYS:
        monkeypatch.delenv(each_key, raising=False)
    return _FakeRun(
        checkout, workspace, tmp_path / "scratch", account_home, record_path
    )


def _baseline_suite() -> DaytodaySuite:
    return load_daytoday_suite(DAYTODAY_SUITE_PATH, 1)


def _treatment_suite(tmp_path: Path) -> DaytodaySuite:
    agents_root = tmp_path / "daytoday_agents"
    (agents_root / "lean-set").mkdir(parents=True)
    (agents_root / "lean-set" / "lean-helper.md").write_text(
        "---\nname: lean-helper\n---\nBe brief.\n", encoding="utf-8"
    )
    document = json.loads(DAYTODAY_SUITE_PATH.read_text(encoding="utf-8"))
    treatment = copy.deepcopy(document["arms"][0])
    treatment.update(
        {
            "arm": "lean",
            "hypothesis": "combined-gating",
            "env": {"CLAUDE_CODE_AUTO_COMPACT_WINDOW": "100000"},
            "settings": {"autoCompactWindow": 100000},
            "agents_json": {"helper": {"description": "Helps.", "prompt": "Do it."}},
            "agent_files": "lean-set",
            "prompt_prefix": "Keep replies short. ",
            "append_subagent_system_prompt": "Reply in one line.",
            "extra_cli_arguments": ["--disallowedTools", "WebSearch"],
        }
    )
    document["arms"].append(treatment)
    return parse_daytoday_suite(
        document, "claude_daytoday.json", 1, PLACEHOLDER_SHA256, agents_root
    )


def _request(
    fake: _FakeRun,
    suite: DaytodaySuite,
    arm: DaytodayArm,
    account_digest: str | None = None,
    timeout_seconds: int | None = None,
) -> DaytodayLaunchRequest:
    step = (
        suite.step
        if timeout_seconds is None
        else dataclasses.replace(suite.step, timeout_seconds=timeout_seconds)
    )
    return DaytodayLaunchRequest(
        workspace=fake.workspace,
        prompt=TASK_PROMPT,
        arm=arm,
        step=step,
        account_digest=account_digest,
        scratch_directory=fake.scratch,
        checkout_path=fake.checkout,
    )


def _record(fake: _FakeRun) -> dict[str, object]:
    recorded = json.loads(fake.record_path.read_text(encoding="utf-8"))
    assert isinstance(recorded, dict)
    return recorded


def should_build_the_baseline_argv_through_the_checkout_broker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _fake_run(tmp_path, monkeypatch)
    suite = _baseline_suite()
    request = _request(
        fake, suite, suite.arm_named("baseline"), account_digest="abcdef012345"
    )
    files = trial_files(request)
    assert daytoday_argv(request) == [
        sys.executable,
        str(
            fake.checkout
            / "packages"
            / "claude-dev-env"
            / "scripts"
            / "account_broker.py"
        ),
        "run",
        "--product",
        "claude",
        "--report",
        str(files.broker_report_path),
        "--account-digest",
        "abcdef012345",
        "--",
        "claude",
        "-p",
        "--model",
        "claude-sonnet-5-5",
        "--effort",
        "medium",
        "--max-turns",
        str(suite.step.max_turns),
        "--output-format",
        "stream-json",
        "--verbose",
        "--setting-sources",
        "user,project,local",
        "--allowedTools",
        "Bash",
        "--permission-mode",
        "acceptEdits",
        "--agent",
        "dev-env-session",
        "--settings",
        str(fake.scratch / "settings.json"),
    ]
    assert files.agents_path is None and files.subagent_prompt_path is None


def should_leave_out_the_account_pin_when_the_broker_chooses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _fake_run(tmp_path, monkeypatch)
    suite = _baseline_suite()
    all_argv = daytoday_argv(_request(fake, suite, suite.arm_named("baseline")))
    assert "--account-digest" not in all_argv
    assert all_argv[all_argv.index("--report") + 2] == "--"


def should_add_each_treatment_lever_to_the_argv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _fake_run(tmp_path, monkeypatch)
    suite = _treatment_suite(tmp_path)
    all_words = daytoday_claude_words(_request(fake, suite, suite.arm_named("lean")))
    assert all_words[-10:] == [
        "--agent",
        "dev-env-session",
        "--settings",
        str(fake.scratch / "settings.json"),
        "--agents",
        str(fake.scratch / "agents.json"),
        "--append-subagent-system-prompt-file",
        str(fake.scratch / "append-subagent-system-prompt.txt"),
        "--disallowedTools",
        "WebSearch",
    ]


def should_print_model_effort_argv_and_environment_keys_for_a_dry_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _fake_run(tmp_path, monkeypatch)
    suite = _treatment_suite(tmp_path)
    request = _request(fake, suite, suite.arm_named("lean"))
    all_lines = daytoday_dry_run_text(request).splitlines()
    assert all_lines[0] == "model: claude-sonnet-5-5"
    assert all_lines[1] == "effort: medium"
    assert json.loads(all_lines[2].removeprefix("argv: ")) == daytoday_argv(request)
    assert all_lines[3] == (
        "environment keys: CLAUDE_CODE_AUTO_COMPACT_WINDOW, CLAUDE_CODE_DISABLE_AUTO_MEMORY, "
        "CLAUDE_CODE_PROJECT_DIR_NAME, CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE"
    )
    assert not fake.scratch.exists()


def should_refuse_in_the_suite_every_key_the_launcher_sets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _fake_run(tmp_path, monkeypatch)
    suite = _baseline_suite()
    all_set_keys = set(
        launcher_environment(_request(fake, suite, suite.arm_named("baseline")), "name")
    )
    assert all_set_keys <= ALL_REFUSED_ENVIRONMENT_KEYS


def should_run_the_baseline_through_the_fake_broker_and_read_what_it_left(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _fake_run(tmp_path, monkeypatch)
    suite = _baseline_suite()
    request = _request(fake, suite, suite.arm_named("baseline"))
    launch = launch_daytoday_trial(request)
    assert isinstance(launch, DaytodayLaunch)
    assert (launch.exit_code, launch.stop_cause) == (0, None)
    assert (launch.session_id, launch.final_message) == (
        PLACEHOLDER_SESSION,
        "All tests pass.",
    )
    assert launch.account_home == fake.account_home
    assert launch.project_dir_name.startswith("daytoday-baseline-")
    assert launch.all_workspace_paths == ()
    assert list(fake.workspace.iterdir()) == []
    assert launch.stream_path == fake.scratch / "stream.jsonl"
    recorded = _record(fake)
    assert Path(str(recorded["cwd"])).resolve() == fake.workspace.resolve()
    assert recorded["stdin"] == TASK_PROMPT
    assert recorded["argv"] == daytoday_claude_words(request)[1:]
    assert recorded["settings"] == "{}\n"
    assert recorded["agents"] is None and recorded["subagent_prompt"] is None
    assert json.loads(str(recorded["opt_in"])) == {"enabled": False}
    assert recorded["env"] == {
        "CLAUDE_CONFIG_DIR": str(fake.account_home),
        "CLAUDE_CODE_PROJECT_DIR_NAME": launch.project_dir_name,
        "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
        "CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE": str(
            fake.scratch / "unattended-adapter-off.json"
        ),
        "CLAUDE_CODE_AUTO_COMPACT_WINDOW": None,
    }


def should_run_a_treatment_with_its_files_env_and_prompt_prefix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _fake_run(tmp_path, monkeypatch)
    suite = _treatment_suite(tmp_path)
    launch = launch_daytoday_trial(_request(fake, suite, suite.arm_named("lean")))
    assert launch.exit_code == 0
    installed = fake.workspace / ".claude" / "agents" / "lean-helper.md"
    assert launch.all_workspace_paths == (installed,)
    assert (
        installed.read_text(encoding="utf-8")
        == "---\nname: lean-helper\n---\nBe brief.\n"
    )
    assert {each_path.name for each_path in launch.all_scratch_paths} == {
        "settings.json",
        "unattended-adapter-off.json",
        "agents.json",
        "append-subagent-system-prompt.txt",
    }
    assert all(
        each_path.parent == fake.scratch for each_path in launch.all_scratch_paths
    )
    recorded = _record(fake)
    assert recorded["stdin"] == "Keep replies short. " + TASK_PROMPT
    assert json.loads(str(recorded["settings"])) == {"autoCompactWindow": 100000}
    assert json.loads(str(recorded["agents"])) == {
        "helper": {"description": "Helps.", "prompt": "Do it."}
    }
    assert recorded["subagent_prompt"] == "Reply in one line."
    recorded_environment = recorded["env"]
    assert isinstance(recorded_environment, dict)
    assert recorded_environment["CLAUDE_CODE_AUTO_COMPACT_WINDOW"] == "100000"


def should_give_each_trial_its_own_project_folder_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _fake_run(tmp_path, monkeypatch)
    suite = _baseline_suite()
    request = _request(fake, suite, suite.arm_named("baseline"))
    first_name, second_name = (
        project_dir_name_for(request),
        project_dir_name_for(request),
    )
    assert first_name != second_name
    assert (
        project_dir_name_for(
            dataclasses.replace(request, project_dir_name="named-trial")
        )
        == "named-trial"
    )


def should_end_the_process_tree_at_the_wall_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _fake_run(tmp_path, monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_MODE", "sleep")
    suite = _baseline_suite()
    launch = launch_daytoday_trial(
        _request(fake, suite, suite.arm_named("baseline"), timeout_seconds=3)
    )
    assert (launch.exit_code, launch.stop_cause) == (None, "timeout")
    assert launch.wall_seconds < 60
    assert launch.session_id is None and launch.final_message is None


def should_read_the_pinned_account_home_from_the_roster_when_the_report_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _fake_run(tmp_path, monkeypatch)
    monkeypatch.setenv("FAKE_BROKER_MODE", "no-report")
    suite = _baseline_suite()
    account_digest = hashlib.sha256(
        PLACEHOLDER_ACCOUNT_NAME.encode("utf-8")
    ).hexdigest()[:12]
    launch = launch_daytoday_trial(
        _request(
            fake, suite, suite.arm_named("baseline"), account_digest=account_digest
        )
    )
    assert not launch.broker_report_path.exists()
    assert launch.account_home == fake.account_home


def should_report_no_account_home_without_a_report_or_a_pin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _fake_run(tmp_path, monkeypatch)
    monkeypatch.setenv("FAKE_BROKER_MODE", "no-report")
    suite = _baseline_suite()
    assert (
        launch_daytoday_trial(
            _request(fake, suite, suite.arm_named("baseline"))
        ).account_home
        is None
    )


def should_refuse_a_scratch_folder_inside_the_workspace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _fake_run(tmp_path, monkeypatch)
    suite = _baseline_suite()
    request = dataclasses.replace(
        _request(fake, suite, suite.arm_named("baseline")),
        scratch_directory=fake.workspace / "scratch",
    )
    with pytest.raises(DaytodayLaunchError, match="inside the workspace"):
        launch_daytoday_trial(request)
    assert not fake.record_path.exists()


def should_refuse_an_agent_file_that_would_overwrite_the_workspace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _fake_run(tmp_path, monkeypatch)
    suite = _treatment_suite(tmp_path)
    existing = fake.workspace / ".claude" / "agents" / "lean-helper.md"
    existing.parent.mkdir(parents=True)
    existing.write_text("kept\n", encoding="utf-8")
    with pytest.raises(DaytodayLaunchError, match="already holds"):
        launch_daytoday_trial(_request(fake, suite, suite.arm_named("lean")))
    assert existing.read_text(encoding="utf-8") == "kept\n"
    assert not fake.record_path.exists()


def should_take_the_session_id_from_init_when_no_result_line_came(
    tmp_path: Path,
) -> None:
    stream_path = tmp_path / "stream.jsonl"
    stream_path.write_text(
        json.dumps(
            {"type": "system", "subtype": "init", "session_id": PLACEHOLDER_SESSION}
        )
        + "\nnot json\n",
        encoding="utf-8",
    )
    assert stream_session(stream_path) == (PLACEHOLDER_SESSION, None)
    assert stream_session(tmp_path / "absent.jsonl") == (None, None)


def _unattended_module(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.syspath_prepend(str(BROKER_SCRIPTS))
    return importlib.import_module("account_broker_unattended")


def _without_settings_pair(all_words: list[str]) -> list[str]:
    flag_index = all_words.index("--settings")
    return [*all_words[:flag_index], *all_words[flag_index + 2 :]]


def should_keep_the_shipped_unattended_profile_off_for_the_launched_words(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _fake_run(tmp_path, monkeypatch)
    suite = _baseline_suite()
    request = _request(fake, suite, suite.arm_named("baseline"))
    launch_daytoday_trial(request)
    unattended = _unattended_module(monkeypatch)
    all_child_words = daytoday_claude_words(request)
    state_directory = tmp_path / "broker-state"
    enabled_opt_in = tmp_path / "enabled-opt-in.json"
    enabled_opt_in.write_text(
        '{"enabled": true, "prune_tools_and_mcp": true}\n', encoding="utf-8"
    )
    monkeypatch.setenv("CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE", str(enabled_opt_in))
    stripped_words = _without_settings_pair(all_child_words)
    profiled_words = unattended.unattended_launch_arguments(
        stripped_words, fake.account_home, state_directory
    )
    assert profiled_words != stripped_words
    assert "--settings" in profiled_words
    assert (
        unattended.unattended_launch_arguments(
            all_child_words, fake.account_home, state_directory
        )
        == all_child_words
    )
    launcher_opt_in = launcher_environment(request, "name")[
        "CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE"
    ]
    monkeypatch.setenv("CLAUDE_DEV_ENV_UNATTENDED_OPT_IN_FILE", launcher_opt_in)
    assert (
        unattended.unattended_launch_arguments(
            stripped_words, fake.account_home, state_directory
        )
        == stripped_words
    )


PLACEHOLDER_ACCOUNT_DIGEST = hashlib.sha256(
    PLACEHOLDER_ACCOUNT_NAME.encode("utf-8")
).hexdigest()[:12]
KEPT_GATE = {
    "type": "command",
    "command": "python C:/placeholder/hooks/blocking/keep_gate.py",
}
SIMILAR_NAME = {
    "type": "command",
    "command": 'node "C:/placeholder/hooks/routing/spawn_hook.py.bak"',
}
OTHER_FOLDER = {
    "type": "command",
    "command": "python C:/placeholder/hooks/myrouting/spawn_hook.py",
}
PROMPT_HOOK = {"type": "prompt", "prompt": "Check routing/spawn_hook.py output."}
SESSION_HOOK = {
    "type": "command",
    "command": "python C:\\placeholder\\hooks\\routing\\spawn_hook.py",
}
USER_SETTINGS: dict[str, object] = {
    "model": "claude-sonnet-5-5",
    "statusLine": {"type": "command", "command": "status.exe"},
    "enabledPlugins": {"booster@market": True, "helper@market": True},
    "hooks": {
        "PreToolUse": [
            {
                "matcher": "*",
                "hooks": [
                    {
                        "type": "command",
                        "command": "C:\\placeholder\\bin\\cde-hooks.exe claude PreToolUse",
                    },
                    KEPT_GATE,
                ],
            },
            {
                "matcher": "Agent|Task",
                "hooks": [
                    {
                        "type": "command",
                        "command": "python C:\\placeholder\\hooks\\routing\\spawn_hook.py",
                    },
                    SIMILAR_NAME,
                    OTHER_FOLDER,
                ],
            },
            {"matcher": "mcp__x", "hooks": [PROMPT_HOOK]},
        ],
        "SessionStart": [{"hooks": [SESSION_HOOK]}],
        "Stop": [
            {
                "hooks": [
                    {
                        "type": "command",
                        "command": "C:/placeholder/bin/cde-hooks.exe claude Stop",
                    }
                ]
            }
        ],
    },
}
AUDIT_HOOK_REMOVALS: list[dict[str, str]] = [
    {"event": "PreToolUse", "script": "cde-hooks.exe"},
    {"event": "PreToolUse", "script": "routing/spawn_hook.py"},
    {"event": "Stop", "script": "cde-hooks.exe"},
]
AUDIT_DELTA: dict[str, object] = {
    "remove_hooks": AUDIT_HOOK_REMOVALS,
    "remove_keys": ["statusLine"],
    "set_keys": {
        "enabledPlugins": {"booster@market": False},
        "claudeMdExcludes": ["**/placeholder-home/.claude/rules/**"],
    },
}
EXPECTED_ARM_SETTINGS: dict[str, object] = {
    "model": "claude-sonnet-5-5",
    "enabledPlugins": {"booster@market": False, "helper@market": True},
    "claudeMdExcludes": ["**/placeholder-home/.claude/rules/**"],
    "hooks": {
        "PreToolUse": [
            {"matcher": "*", "hooks": [KEPT_GATE]},
            {"matcher": "Agent|Task", "hooks": [SIMILAR_NAME, OTHER_FOLDER]},
            {"matcher": "mcp__x", "hooks": [PROMPT_HOOK]},
        ],
        "SessionStart": [{"hooks": [SESSION_HOOK]}],
    },
}
AUDIT_OVERLAY: dict[str, bytes] = {
    "CLAUDE.md": b"# Lean rules\n",
    "agents/dev-env-session.md": b"---\nname: dev-env-session\n---\nLean.\n",
    "rules/one-rule.md": b"# One rule\n",
}


def _audit_suite(tmp_path: Path, delta: object = AUDIT_DELTA) -> DaytodaySuite:
    arm_folder = tmp_path / "daytoday_arms" / "audit"
    arm_folder.mkdir(parents=True)
    (arm_folder / "settings_delta.json").write_text(json.dumps(delta), encoding="utf-8")
    for each_name, each_bytes in AUDIT_OVERLAY.items():
        target = arm_folder / "overlay" / each_name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(each_bytes)
    document = json.loads(DAYTODAY_SUITE_PATH.read_text(encoding="utf-8"))
    audit = copy.deepcopy(document["arms"][0])
    audit.update(
        {
            "arm": "audit",
            "hypothesis": "user-config-gating",
            "setting_sources": "project,local",
            "settings_from_user_delta": "audit/settings_delta.json",
            "overlay_files": "audit/overlay",
        }
    )
    document["arms"].append(audit)
    return parse_daytoday_suite(
        document,
        "claude_daytoday.json",
        1,
        PLACEHOLDER_SHA256,
        tmp_path / "daytoday_agents",
        tmp_path / "daytoday_arms",
    )


def _write_user_settings(fake: _FakeRun, all_settings: dict[str, object]) -> bytes:
    settings_bytes = json.dumps(all_settings, indent=2).encode("utf-8")
    (fake.account_home / "settings.json").write_bytes(settings_bytes)
    return settings_bytes


def should_apply_the_delta_to_a_user_settings_file_the_test_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _fake_run(tmp_path, monkeypatch)
    settings_bytes = _write_user_settings(fake, USER_SETTINGS)
    suite = _audit_suite(tmp_path)
    request = _request(
        fake, suite, suite.arm_named("audit"), account_digest=PLACEHOLDER_ACCOUNT_DIGEST
    )
    built = arm_settings(request)
    assert json.loads(built.settings_text) == EXPECTED_ARM_SETTINGS
    assert built.is_from_user_settings
    assert (built.removed_hook_count, built.kept_hook_count) == (3, 5)
    assert arm_settings(request).settings_text == built.settings_text
    assert built.settings_text.endswith("}\n")
    assert (fake.account_home / "settings.json").read_bytes() == settings_bytes


def should_keep_user_settings_without_hooks_free_of_a_hooks_key(
    tmp_path: Path,
) -> None:
    suite = _audit_suite(
        tmp_path, {"remove_hooks": [], "remove_keys": [], "set_keys": {"a": 1}}
    )
    delta = suite.arm_named("audit").settings_delta
    assert delta is not None
    assert apply_settings_delta({"model": "m"}, delta, tmp_path) == (
        {"model": "m", "a": 1},
        0,
        0,
    )


def should_root_each_home_exclusion_pattern_at_the_home_folder(
    tmp_path: Path,
) -> None:
    all_patterns = ["~/.claude/CLAUDE.md", "**/.claude-profiles/*/rules/**"]
    suite = _audit_suite(
        tmp_path,
        {
            "remove_hooks": [],
            "remove_keys": [],
            "set_keys": {"claudeMdExcludes": all_patterns},
        },
    )
    delta = suite.arm_named("audit").settings_delta
    assert delta is not None
    home_folder = tmp_path / "home" / "person"
    home_glob = "**/" + "/".join(home_folder.parts[1:])
    all_settings, _, _ = apply_settings_delta({"model": "m"}, delta, home_folder)
    assert all_settings["claudeMdExcludes"] == [
        home_glob + "/.claude/CLAUDE.md",
        "**/.claude-profiles/*/rules/**",
    ]


@pytest.mark.parametrize(
    ("removal", "unmatched"),
    [
        (
            {"event": "Stop", "script": "routing/spawn_hook.py"},
            "Stop routing/spawn_hook.py",
        ),
        (
            {"event": "PreToolUse", "script": "outing/spawn_hook.py"},
            "PreToolUse outing/spawn_hook.py",
        ),
        (
            {"event": "SubagentStart", "script": "cde-hooks.exe"},
            "SubagentStart cde-hooks.exe",
        ),
        (
            {"event": "PreToolUse", "script": "spawn_hook.py.ba"},
            "PreToolUse spawn_hook.py.ba",
        ),
    ],
)
def should_refuse_a_hook_removal_that_matches_nothing(
    tmp_path: Path, removal: dict[str, str], unmatched: str
) -> None:
    suite = _audit_suite(
        tmp_path,
        {**AUDIT_DELTA, "remove_hooks": [*AUDIT_HOOK_REMOVALS, removal]},
    )
    delta = suite.arm_named("audit").settings_delta
    assert delta is not None
    with pytest.raises(DaytodayUserSettingsError, match=re.escape(f"['{unmatched}']")):
        apply_settings_delta(USER_SETTINGS, delta, tmp_path)


def should_refuse_a_removed_key_the_user_settings_lack(tmp_path: Path) -> None:
    delta = _audit_suite(tmp_path).arm_named("audit").settings_delta
    assert delta is not None
    all_without_status = {
        each_key: each_value
        for each_key, each_value in USER_SETTINGS.items()
        if each_key != "statusLine"
    }
    with pytest.raises(
        DaytodayUserSettingsError,
        match=re.escape("removed keys missing ['statusLine']"),
    ):
        apply_settings_delta(all_without_status, delta, tmp_path)


def should_refuse_a_trial_whose_user_settings_changed_before_any_file_is_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _fake_run(tmp_path, monkeypatch)
    changed = copy.deepcopy(USER_SETTINGS)
    hooks = changed["hooks"]
    assert isinstance(hooks, dict)
    del hooks["Stop"]
    _write_user_settings(fake, changed)
    suite = _audit_suite(tmp_path)
    request = _request(
        fake, suite, suite.arm_named("audit"), account_digest=PLACEHOLDER_ACCOUNT_DIGEST
    )
    with pytest.raises(DaytodayUserSettingsError, match="Stop cde-hooks.exe"):
        launch_daytoday_trial(request)
    assert not fake.record_path.exists()
    assert not fake.scratch.exists()
    assert list(fake.workspace.iterdir()) == []


def should_refuse_a_delta_arm_without_a_pinned_account_the_broker_lists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _fake_run(tmp_path, monkeypatch)
    _write_user_settings(fake, USER_SETTINGS)
    suite = _audit_suite(tmp_path)
    arm = suite.arm_named("audit")
    with pytest.raises(DaytodayUserSettingsError, match="pass --account-digest"):
        launch_daytoday_trial(_request(fake, suite, arm))
    with pytest.raises(DaytodayUserSettingsError, match="no single account"):
        launch_daytoday_trial(_request(fake, suite, arm, account_digest="ffffffffffff"))
    assert not fake.record_path.exists()


def should_run_an_audit_arm_with_project_sources_its_built_settings_and_overlay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _fake_run(tmp_path, monkeypatch)
    _write_user_settings(fake, USER_SETTINGS)
    suite = _audit_suite(tmp_path)
    request = _request(
        fake, suite, suite.arm_named("audit"), account_digest=PLACEHOLDER_ACCOUNT_DIGEST
    )
    launch = launch_daytoday_trial(request)
    assert (launch.exit_code, launch.stop_cause) == (0, None)
    recorded = _record(fake)
    all_argv = recorded["argv"]
    assert isinstance(all_argv, list)
    assert all_argv[all_argv.index("--setting-sources") + 1] == "project,local"
    assert all_argv[all_argv.index("--settings") + 1] == str(
        fake.scratch / "settings.json"
    )
    assert all_argv[all_argv.index("--agent") + 1] == "dev-env-session"
    assert json.loads(str(recorded["settings"])) == EXPECTED_ARM_SETTINGS
    all_installed = tuple(
        fake.workspace / ".claude" / each_name for each_name in AUDIT_OVERLAY
    )
    assert launch.all_workspace_paths == all_installed
    for each_name, each_bytes in AUDIT_OVERLAY.items():
        assert (fake.workspace / ".claude" / each_name).read_bytes() == each_bytes


def should_refuse_an_overlay_file_that_would_overwrite_the_workspace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _fake_run(tmp_path, monkeypatch)
    _write_user_settings(fake, USER_SETTINGS)
    suite = _audit_suite(tmp_path)
    existing = fake.workspace / ".claude" / "rules" / "one-rule.md"
    existing.parent.mkdir(parents=True)
    existing.write_text("kept\n", encoding="utf-8")
    request = _request(
        fake, suite, suite.arm_named("audit"), account_digest=PLACEHOLDER_ACCOUNT_DIGEST
    )
    with pytest.raises(DaytodayLaunchError, match="already holds"):
        install_overlay_files(request)
    assert existing.read_text(encoding="utf-8") == "kept\n"
    assert not (fake.workspace / ".claude" / "CLAUDE.md").exists()
    with pytest.raises(DaytodayLaunchError, match="already holds"):
        launch_daytoday_trial(request)
    assert not fake.record_path.exists()


def should_print_setting_sources_hook_counts_and_overlay_files_for_a_dry_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _fake_run(tmp_path, monkeypatch)
    _write_user_settings(fake, USER_SETTINGS)
    suite = _audit_suite(tmp_path)
    audit = suite.arm_named("audit")
    pinned_lines = daytoday_dry_run_text(
        _request(fake, suite, audit, account_digest=PLACEHOLDER_ACCOUNT_DIGEST)
    ).splitlines()
    assert pinned_lines[4:] == [
        "setting sources: project,local",
        (
            "settings: account home settings.json with audit/settings_delta.json:"
            " 3 hook registrations removed, 5 kept"
        ),
        (
            "overlay files: audit/overlay -> .claude/ CLAUDE.md,"
            " agents/dev-env-session.md, rules/one-rule.md"
        ),
    ]
    assert daytoday_dry_run_text(_request(fake, suite, audit)).splitlines()[5] == (
        "settings: account home settings.json with audit/settings_delta.json;"
        " not read, pass --account-digest to read it"
    )
    assert daytoday_dry_run_text(
        _request(fake, suite, suite.arm_named("baseline"))
    ).splitlines()[4:] == [
        "setting sources: user,project,local",
        "settings: the arm's settings only",
        "overlay files: none",
    ]
    assert not fake.scratch.exists() and list(fake.workspace.iterdir()) == []
