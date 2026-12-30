"""Unit and end-to-end tests for setup materializer, state store, broker executor, and proposals."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

NIGHTLY_ROOT = Path(__file__).resolve().parent.parent
if str(NIGHTLY_ROOT) not in sys.path:
    sys.path.insert(0, str(NIGHTLY_ROOT))

from executor import (
    BudgetCapReachedError,
    ClaudeCodeExecutor,
    QuotaExhaustedError,
    TrialExecutionError,
    parse_stream_json_usage,
)
from models import ReactionHypothesis, SetupConfig, TaskSpec, TrialOutcome
from proposals import generate_search_proposals
from setup_config import (
    bare_install_setup,
    build_claude_cli_args,
    current_default_setup,
    discover_inventory,
    filter_hooks_json,
    materialize_setup,
)
from state import (
    SplitMismatchRunFatal,
    append_decision_row,
    build_status_report,
    emit_json_stdout,
    iter_jsonl,
    load_reactions,
    load_recorded_outcomes,
    load_split_tasks,
    load_train_tasks,
    pause_loop,
    read_pause_state,
    record_outcome,
    record_reaction,
    resume_loop,
    write_json_atomic,
)
from task_harvester import harvest_tasks

REPO_ROOT = NIGHTLY_ROOT.parent.parent.parent


def _git(cwd: Path, *all_args: str, date: str | None = None) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "tester",
        "GIT_AUTHOR_EMAIL": "tester@local",
        "GIT_COMMITTER_NAME": "tester",
        "GIT_COMMITTER_EMAIL": "tester@local",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
    }
    if date is not None:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = date
    return subprocess.run(
        ["git", *all_args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    ).stdout


def _commit(repo: Path, files: dict[str, str], message: str, date: str) -> None:
    for each_name, each_body in files.items():
        (repo / each_name).write_text(each_body, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message, date=date)


def _build_synthetic_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q")
    _commit(
        repo,
        {
            "calc.py": "def add(a, b):\n    return a - b\n",
            "test_calc.py": "from calc import add\n\ndef test_smoke():\n    assert callable(add)\n",
        },
        "chore: initial commit",
        "2026-11-01T00:00:00Z",
    )
    _commit(
        repo,
        {
            "calc.py": "def add(a, b):\n    return a + b\n",
            "test_calc.py": "from calc import add\n\ndef test_add():\n    assert add(2, 3) == 5\n",
        },
        "fix(calc): add instead of subtract (#101)",
        "2026-12-01T00:00:00Z",
    )
    return repo


@pytest.fixture(scope="module")
def synthetic_repo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _build_synthetic_repo(tmp_path_factory.mktemp("slice03-repo"))


@pytest.fixture(scope="module")
def harvested_vault(
    tmp_path_factory: pytest.TempPathFactory, synthetic_repo: Path
) -> Path:
    out_dir = tmp_path_factory.mktemp("slice03-vault") / "sealed"
    harvest_tasks(synthetic_repo, out_dir, cutoff_date="2026-12-10T00:00:00Z")
    return out_dir


def test_inventory_discovery_and_setup_materializer(tmp_path: Path) -> None:
    inv = discover_inventory(REPO_ROOT)
    assert len(inv["hooks"]) >= 10
    assert len(inv["rules"]) >= 10
    assert len(inv["skills"]) >= 10
    assert "lean-start" in inv["plugins"]

    default_cfg = current_default_setup(REPO_ROOT)
    bare_cfg = bare_install_setup()
    assert default_cfg.model == "opus"
    assert bare_cfg.model == "opus"
    assert default_cfg.config_digest != bare_cfg.config_digest
    assert len(bare_cfg.enabled_hooks) == 0

    pruned = SetupConfig(
        "pruned",
        "sonnet",
        "medium",
        ("Read", "Edit", "Bash"),
        "none",
        (inv["hooks"][0],),
        (inv["rules"][0],),
        (inv["skills"][0],),
        ("lean-start",),
        prompt_prefix="PREFIX: ",
    )
    mat_dir = materialize_setup(REPO_ROOT, pruned, tmp_path / "cfg")
    assert (mat_dir / "plugin" / ".claude-plugin" / "plugin.json").is_file()
    assert (mat_dir / "setup-config.json").is_file()
    assert not (mat_dir / "hooks").exists()
    assert not (mat_dir / "rules").exists()
    assert not (mat_dir / "skills").exists()

    hooks_json = json.loads(
        (mat_dir / "plugin" / "hooks" / "hooks.json").read_text(encoding="utf-8")
    )
    all_cmds = [
        each_hook["command"]
        for each_matchers in hooks_json["hooks"].values()
        for each_entry in each_matchers
        for each_hook in each_entry["hooks"]
    ]
    assert len(all_cmds) >= 1
    expected_pkg_root = (REPO_ROOT / "packages" / "claude-dev-env").resolve().as_posix()
    assert all("${CLAUDE_PLUGIN_ROOT}" not in each_cmd for each_cmd in all_cmds)
    assert any(expected_pkg_root in each_cmd for each_cmd in all_cmds)

    rules_prompt = mat_dir / "rules_prompt.md"
    assert rules_prompt.is_file()
    assert f"# Rule: {inv['rules'][0]}" in rules_prompt.read_text(encoding="utf-8")
    assert (mat_dir / "plugin" / "skills" / inv["skills"][0] / "SKILL.md").is_file()
    assert (mat_dir / "plugins" / "lean-start").is_dir()

    cli = build_claude_cli_args(pruned, "fix bug", materialized_dir=mat_dir)
    assert cli[0] == "claude"
    assert cli[cli.index("-p") + 1] == "PREFIX: fix bug"
    assert "--dangerously-skip-permissions" in cli
    assert cli[cli.index("--setting-sources") + 1] == ""
    assert "--strict-mcp-config" in cli
    assert "--tools" in cli
    assert str(mat_dir / "plugin") in cli
    assert str(mat_dir / "plugins" / "lean-start") in cli
    assert "--append-system-prompt-file" in cli
    assert str(rules_prompt) in cli

    filtered_sample = filter_hooks_json(
        {
            "description": "sample",
            "hooks": {
                "PreToolUse": [
                    {
                        "matcher": "Bash",
                        "hooks": [
                            {
                                "type": "command",
                                "command": "python ${CLAUDE_PLUGIN_ROOT}/hooks/keep.py",
                            },
                            {
                                "type": "command",
                                "command": "python ${CLAUDE_PLUGIN_ROOT}/hooks/drop.py",
                            },
                        ],
                    }
                ]
            },
        },
        {"PreToolUse:keep.py"},
        plugin_root_replacement="/opt/cde",
    )
    kept_hooks = filtered_sample["hooks"]["PreToolUse"][0]["hooks"]
    assert len(kept_hooks) == 1
    assert kept_hooks[0]["command"] == "python /opt/cde/hooks/keep.py"


def test_parse_stream_json_usage_deduplicates_and_filters_synthetic() -> None:
    stream = "\n".join(
        [
            "not-json-line",
            json.dumps(
                {
                    "type": "assistant",
                    "message": {
                        "id": "m1",
                        "model": "claude-sonnet-5-5",
                        "usage": {
                            "input_tokens": 10,
                            "cache_creation_input_tokens": 1000,
                            "cache_read_input_tokens": 5000,
                            "output_tokens": 20,
                        },
                    },
                }
            ),
            json.dumps(
                {
                    "type": "assistant",
                    "message": {
                        "id": "m1",
                        "model": "claude-sonnet-5-5",
                        "usage": {
                            "input_tokens": 10,
                            "cache_creation_input_tokens": 1000,
                            "cache_read_input_tokens": 5000,
                            "output_tokens": 50,
                        },
                    },
                }
            ),
            json.dumps(
                {
                    "type": "assistant",
                    "message": {
                        "id": "m-synth",
                        "model": "<synthetic>",
                        "usage": {"input_tokens": 999, "output_tokens": 999},
                    },
                }
            ),
            json.dumps({"type": "result", "subtype": "success"}),
        ]
    )
    parsed = parse_stream_json_usage(stream, fallback_model="opus")
    assert parsed["model"] == "claude-sonnet-5-5"
    assert parsed["requests"] == 1
    assert parsed["uncached"] == 10
    assert parsed["cache_write"] == 1000
    assert parsed["cache_read"] == 5000
    assert parsed["output"] == 50
    assert parsed["terminal_status"] == "success"

    empty = parse_stream_json_usage("", fallback_model="opus")
    assert empty["model"] == "opus"
    assert empty["requests"] == 0
    assert empty["terminal_status"] == "unknown"


def test_broker_command_report_parsing_and_error_exit_codes(
    tmp_path: Path,
    synthetic_repo: Path,
    harvested_vault: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spec = TaskSpec.from_dict(
        json.loads(
            (harvested_vault / "train_tasks" / "pr-101" / "task.json").read_text(
                encoding="utf-8"
            )
        )
    )
    setup = bare_install_setup(model="sonnet", reasoning_effort="medium")
    capture_path = tmp_path / "broker-capture.json"
    fake_broker = tmp_path / "fake_broker.py"
    fake_broker.write_text(
        "\n".join(
            [
                "import json, os, sys, time",
                "from pathlib import Path",
                "argv = sys.argv[1:]",
                "report_path = Path(argv[argv.index('--report') + 1])",
                f"Path({str(capture_path)!r}).write_text(json.dumps({{'argv': argv, 'has_claude_config_dir': 'CLAUDE_CONFIG_DIR' in os.environ}}), encoding='utf-8')",
                "mode = os.environ.get('BROKER_MODE', 'pick')",
                "if mode == 'exit3':",
                "    report_path.write_text(json.dumps({'status': 'wait', 'events': []}), encoding='utf-8')",
                "    raise SystemExit(3)",
                "if mode == 'exit4':",
                "    report_path.write_text(json.dumps({'status': 'no_usable_account', 'final_decision': {'action': 'wait', 'account': None}}), encoding='utf-8')",
                "    raise SystemExit(4)",
                "if mode == 'exit2':",
                "    sys.stderr.write('invalid broker config\\n')",
                "    raise SystemExit(2)",
                "if mode == 'exit127':",
                "    sys.stderr.write('claude not found\\n')",
                "    raise SystemExit(127)",
                "if mode == 'cli_crash':",
                "    report_path.write_text(json.dumps({'status': 'command_failed', 'final_decision': {'action': 'run', 'account': 'acct-beta'}}), encoding='utf-8')",
                "    sys.stderr.write('cli crashed before response\\n')",
                "    raise SystemExit(5)",
                "if mode == 'timeout':",
                "    time.sleep(5)",
                "Path('calc.py').write_text('def add(a, b):\\n    return a + b\\n', encoding='utf-8')",
                "if mode == 'final':",
                "    report_path.write_text(json.dumps({'status': 'served', 'final_decision': {'action': 'run', 'account': 'acct-final'}}), encoding='utf-8')",
                "else:",
                "    report_path.write_text(json.dumps({'status': 'served', 'events': [{'type': 'pick', 'decision': {'account': 'acct-alpha'}}]}), encoding='utf-8')",
                "print(json.dumps({'type': 'assistant', 'message': {'id': 'm1', 'model': 'claude-sonnet-5-6', 'usage': {'input_tokens': 100, 'cache_creation_input_tokens': 0, 'cache_read_input_tokens': 0, 'output_tokens': 50}}}))",
                "print(json.dumps({'type': 'result', 'subtype': 'success'}))",
            ]
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )

    executor = ClaudeCodeExecutor(
        synthetic_repo,
        harvested_vault / "grader_vault" / "train",
        account_broker_script=fake_broker,
    )

    monkeypatch.setenv("BROKER_MODE", "pick")
    outcome = executor.run_task(spec, setup)
    assert outcome.passed is True
    assert outcome.account_name == "acct-alpha"
    assert outcome.cost_usd > Decimal(0)
    captured = json.loads(capture_path.read_text(encoding="utf-8"))
    assert captured["argv"][:4] == ["run", "--product", "claude", "--report"]
    assert "--" in captured["argv"]
    assert captured["has_claude_config_dir"] is False

    monkeypatch.setenv("BROKER_MODE", "final")
    assert executor.run_task(spec, setup).account_name == "acct-final"

    trials_path = tmp_path / "trials.jsonl"
    for each_mode, each_exc in (
        ("exit3", QuotaExhaustedError),
        ("exit4", QuotaExhaustedError),
        ("exit2", TrialExecutionError),
        ("exit127", TrialExecutionError),
        ("cli_crash", TrialExecutionError),
    ):
        monkeypatch.setenv("BROKER_MODE", each_mode)
        with pytest.raises(each_exc):
            trial_outcome = executor.run_task(spec, setup)
            record_outcome(trials_path, trial_outcome)
    assert load_recorded_outcomes(trials_path) == {}
    assert issubclass(BudgetCapReachedError, QuotaExhaustedError)

    short_timeout_executor = ClaudeCodeExecutor(
        synthetic_repo,
        harvested_vault / "grader_vault" / "train",
        timeout_seconds=1,
        account_broker_script=fake_broker,
    )
    monkeypatch.setenv("BROKER_MODE", "timeout")
    timed_out = short_timeout_executor.run_task(spec, setup)
    assert timed_out.passed is False
    assert timed_out.terminal_status == "timeout"
    assert timed_out.cost_usd == Decimal(0)


def test_state_store_pause_reactions_split_validation_and_tsv_sanitization(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    state_dir = tmp_path / "state"
    assert read_pause_state(state_dir) is None
    assert resume_loop(state_dir) is False

    pause_info = pause_loop(state_dir, reason="maintenance window")
    assert pause_info["paused_at"]
    assert read_pause_state(state_dir)["reason"] == "maintenance window"
    assert resume_loop(state_dir) is True
    assert read_pause_state(state_dir) is None

    (state_dir / "PAUSE").write_text("manual text pause\n", encoding="utf-8")
    assert read_pause_state(state_dir) == {
        "paused_at": "",
        "reason": "manual text pause",
    }
    assert resume_loop(state_dir) is True

    reaction = record_reaction(
        state_dir,
        note="Drop noisy hook",
        all_drop_hooks=("PreToolUse:noisy.py",),
        model="sonnet",
        reasoning_effort="medium",
    )
    loaded_reactions = load_reactions(state_dir)
    assert loaded_reactions == [ReactionHypothesis.from_dict(reaction.to_dict())]

    write_json_atomic(state_dir / "incumbent.json", bare_install_setup().to_dict())
    outcome = TrialOutcome(
        "pr-101",
        "bare-install",
        bare_install_setup().config_digest,
        "opus",
        True,
        Decimal("0.12"),
        10,
        20,
        30,
        40,
        2,
        1.25,
        "success",
        None,
        "acct-1",
    )
    record_outcome(state_dir / "trials.jsonl", outcome)
    recorded = load_recorded_outcomes(state_dir / "trials.jsonl")
    assert recorded[("pr-101", bare_install_setup().config_digest)] == outcome
    assert len(list(iter_jsonl(state_dir / "trials.jsonl"))) == 1

    status = build_status_report(state_dir)
    assert status["paused"] is False
    assert status["incumbent_name"] == "bare-install"
    assert status["recorded_trials"] == 1
    assert status["recorded_reactions"] == 1

    decision_log = state_dir / "decision.tsv"
    append_decision_row(
        decision_log,
        "coarse",
        "=SUM(A1:A2)",
        "+why\twith\nnewline",
        "evidence.json",
        "-kept",
    )
    rows = decision_log.read_text(encoding="utf-8").splitlines()
    assert len(rows) == 2
    assert rows[0] == "ts\tphase\tdecision\twhy\tevidence\tresult"
    fields = rows[1].split("\t")
    assert fields[2] == "'=SUM(A1:A2)"
    assert fields[3] == "'+why with newline"
    assert fields[5] == "'-kept"

    train_dir = tmp_path / "split-check"
    train_dir.mkdir()
    bad_spec = TaskSpec(
        "pr-1",
        1,
        "2026-12-01T00:00:00Z",
        "holdout",
        "a" * 40,
        "fix",
        "pytest",
        ("x.py",),
    )
    (train_dir / "pr-1").mkdir()
    (train_dir / "pr-1" / "task.json").write_text(
        json.dumps(bad_spec.to_dict()), encoding="utf-8"
    )
    (train_dir / "manifest.json").write_text(
        json.dumps({"split": "holdout", "count": 1, "task_ids": ["pr-1"]}),
        encoding="utf-8",
    )
    with pytest.raises(SplitMismatchRunFatal, match="non-train"):
        load_train_tasks(train_dir)

    (train_dir / "manifest.json").write_text(
        json.dumps({"split": "train", "count": 1, "task_ids": ["pr-1"]}),
        encoding="utf-8",
    )
    with pytest.raises(SplitMismatchRunFatal, match="has split 'holdout'"):
        load_split_tasks(train_dir, "train")

    emit_json_stdout({"ok": True})
    assert json.loads(capsys.readouterr().out) == {"ok": True}


def test_generate_search_proposals_prioritizes_reactions_and_ablations() -> None:
    incumbent = SetupConfig(
        "incumbent",
        "opus",
        "high",
        None,
        "default",
        ("PreToolUse:h1.py", "PreToolUse:h2.py"),
        ("r1.md",),
        ("s1", "s2", "s3"),
        (),
    )
    reaction = ReactionHypothesis(
        reaction_id="abc1234567",
        created_at="2026-12-30T00:00:00Z",
        note="Drop h1 and try sonnet medium",
        drop_hooks=("PreToolUse:h1.py",),
        model="sonnet",
        reasoning_effort="medium",
    )
    noop_reaction = ReactionHypothesis(
        reaction_id="noop000000",
        created_at="2026-12-30T00:00:00Z",
        note="No-op reaction",
    )
    proposals = generate_search_proposals(
        incumbent, all_reactions=[reaction, noop_reaction]
    )
    assert proposals[0].phase == "reaction-hypothesis"
    assert proposals[0].hypothesis == "Drop h1 and try sonnet medium"
    assert proposals[0].setup.enabled_hooks == ("PreToolUse:h2.py",)
    assert proposals[0].setup.model == "sonnet"
    assert proposals[0].setup.reasoning_effort == "medium"

    names = [each.setup.name for each in proposals]
    assert "reaction-noop000000" not in names
    assert "prune-tools-no-mcp" in names
    assert "enable-lean-start" in names
    assert "sonnet-medium" in names
    assert "drop-all-skills" in names
    assert "drop-all-rules" in names
    assert "drop-all-hooks" in names
    assert "drop-hooks-first-half" in names
    assert "drop-hooks-second-half" in names
    assert "drop-rule-r1.md" in names
    assert "drop-skills-first-half" in names
    assert "drop-skills-second-half" in names


def test_e2e_materialize_broker_execute_grade_and_persist_state(
    tmp_path: Path,
) -> None:
    repo = _build_synthetic_repo(tmp_path / "e2e")
    pkg_root = repo / "packages" / "claude-dev-env"
    (pkg_root / "hooks").mkdir(parents=True)
    (pkg_root / "hooks" / "hooks.json").write_text(
        json.dumps(
            {
                "description": "synthetic hooks",
                "hooks": {
                    "PreToolUse": [
                        {
                            "matcher": "Bash",
                            "hooks": [
                                {"type": "command", "command": "python ${CLAUDE_PLUGIN_ROOT}/hooks/h1.py"},
                                {"type": "command", "command": "python ${CLAUDE_PLUGIN_ROOT}/hooks/h2.py"},
                            ],
                        }
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    (pkg_root / "rules").mkdir(parents=True)
    (pkg_root / "rules" / "r1.md").write_text("Always write tests.\n", encoding="utf-8")
    (pkg_root / ".agents" / "skills" / "s1").mkdir(parents=True)
    (pkg_root / ".agents" / "skills" / "s1" / "SKILL.md").write_text("# s1\n", encoding="utf-8")
    (repo / "packages" / "lean-start" / ".claude-plugin").mkdir(parents=True)
    (repo / "packages" / "lean-start" / ".claude-plugin" / "plugin.json").write_text(
        json.dumps({"name": "lean-start", "version": "0.1.0"}), encoding="utf-8"
    )

    vault_dir = tmp_path / "e2e-vault"
    harvest_tasks(repo, vault_dir, cutoff_date="2026-12-10T00:00:00Z")
    tasks = load_train_tasks(vault_dir / "train_tasks")
    assert len(tasks) == 1
    task = tasks[0]

    incumbent = current_default_setup(repo)
    state_dir = tmp_path / "e2e-state"
    reaction = record_reaction(
        state_dir,
        note="Drop h1 and switch to sonnet medium",
        all_drop_hooks=("PreToolUse:h1.py",),
        model="sonnet",
        reasoning_effort="medium",
    )
    proposals = generate_search_proposals(
        incumbent, all_reactions=load_reactions(state_dir)
    )
    candidate = proposals[0].setup
    assert candidate.name == f"reaction-{reaction.reaction_id}"
    assert candidate.enabled_hooks == ("PreToolUse:h2.py",)

    broker_capture = tmp_path / "e2e-broker-capture.json"
    fake_broker = tmp_path / "e2e_broker.py"
    fake_broker.write_text(
        "\n".join(
            [
                "import json, sys",
                "from pathlib import Path",
                "argv = sys.argv[1:]",
                "report_path = Path(argv[argv.index('--report') + 1])",
                "plugin_dirs = [argv[i + 1] for i, tok in enumerate(argv) if tok == '--plugin-dir']",
                "rules_file = Path(argv[argv.index('--append-system-prompt-file') + 1])",
                "hooks_file = next((Path(p) / 'hooks' / 'hooks.json' for p in plugin_dirs if (Path(p) / 'hooks' / 'hooks.json').is_file()), None)",
                "hooks_text = hooks_file.read_text(encoding='utf-8') if hooks_file else ''",
                f"Path({str(broker_capture)!r}).write_text(json.dumps({{'plugin_count': len(plugin_dirs), 'rules_text': rules_file.read_text(encoding='utf-8'), 'hooks_text': hooks_text}}), encoding='utf-8')",
                "Path('calc.py').write_text('def add(a, b):\\n    return a + b\\n', encoding='utf-8')",
                "report_path.write_text(json.dumps({'status': 'served', 'final_decision': {'action': 'run', 'account': 'acct-e2e'}}), encoding='utf-8')",
                "print(json.dumps({'type': 'assistant', 'message': {'id': 'm1', 'model': 'claude-sonnet-5-5', 'usage': {'input_tokens': 200, 'cache_creation_input_tokens': 500, 'cache_read_input_tokens': 1000, 'output_tokens': 80}}}))",
                "print(json.dumps({'type': 'result', 'subtype': 'success'}))",
            ]
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )

    executor = ClaudeCodeExecutor(
        repo,
        vault_dir / "grader_vault" / "train",
        account_broker_script=fake_broker,
    )
    passing_outcome = executor.run_task(task, candidate)
    assert passing_outcome.passed is True
    assert passing_outcome.account_name == "acct-e2e"
    assert passing_outcome.cost_usd > Decimal(0)
    assert passing_outcome.requests == 1

    captured = json.loads(broker_capture.read_text(encoding="utf-8"))
    assert captured["plugin_count"] == 2
    assert "# Rule: r1.md" in captured["rules_text"]
    assert "h2.py" in captured["hooks_text"]
    assert "h1.py" not in captured["hooks_text"]
    assert "${CLAUDE_PLUGIN_ROOT}" not in captured["hooks_text"]

    trials_path = state_dir / "trials.jsonl"
    record_outcome(trials_path, passing_outcome)
    write_json_atomic(state_dir / "incumbent.json", candidate.to_dict())
    append_decision_row(
        state_dir / "decision.tsv",
        proposals[0].phase,
        f"kept {candidate.name}",
        proposals[0].hypothesis,
        str(trials_path),
        f"passed={passing_outcome.passed}",
    )

    reloaded = load_recorded_outcomes(trials_path)
    assert reloaded[(task.task_id, candidate.config_digest)] == passing_outcome
    status = build_status_report(state_dir)
    assert status["incumbent_name"] == candidate.name
    assert status["recorded_trials"] == 1
    assert status["recorded_reactions"] == 1
    assert (state_dir / "decision.tsv").is_file()
