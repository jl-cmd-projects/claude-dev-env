"""Contract checks that e-teamwork covers the Antigravity /teamwork features."""

import re
from pathlib import Path

import pytest

_SKILL_DIR = Path(__file__).resolve().parent
_SKILL_PATH = _SKILL_DIR / "SKILL.md"
_LINK_PATTERN = re.compile(r"\]\((reference/[^)#]+)")


def _skill_text() -> str:
    return _SKILL_PATH.read_text(encoding="utf-8")


def _linked_paths() -> list[Path]:
    return [
        _SKILL_DIR / each_link for each_link in _LINK_PATTERN.findall(_skill_text())
    ]


def _loaded_text() -> str:
    all_parts = [_skill_text()]
    all_parts.extend(
        each_path.read_text(encoding="utf-8") for each_path in _linked_paths()
    )
    return "\n".join(all_parts)


def test_every_linked_reference_exists() -> None:
    all_linked_paths = _linked_paths()
    assert all_linked_paths
    for each_path in all_linked_paths:
        assert each_path.is_file(), f"SKILL.md links missing {each_path.name}"


@pytest.mark.parametrize(
    "role_name",
    [
        "Sentinel",
        "Project Orchestrator",
        "Explorer",
        "Worker",
        "Critic",
        "Challenger",
        "Auditor",
        "Verifier-Challenger",
        "Success Auditor",
    ],
)
def test_team_names_each_role(role_name: str) -> None:
    assert f"**{role_name}" in _loaded_text()


@pytest.mark.parametrize(
    "path_name",
    ["Bounded", "General", "Iterative", "Document Review", "Math / Proof", "Large Team"],
)
def test_team_names_each_execution_path(path_name: str) -> None:
    assert f"| {path_name}" in _loaded_text()


@pytest.mark.parametrize("mode_name", ["development", "demo", "benchmark"])
def test_team_names_each_integrity_mode(mode_name: str) -> None:
    assert f"| `{mode_name}`" in _loaded_text()


def test_development_is_the_default_integrity_mode() -> None:
    assert "`development` is the default" in _loaded_text()


@pytest.mark.parametrize("artifact_name", ["request.md", "plan.md", "progress.md"])
def test_team_keeps_each_handoff_artifact(artifact_name: str) -> None:
    assert f"`{artifact_name}`" in _loaded_text()


@pytest.mark.parametrize(
    "interview_topic",
    [
        "Scope and purpose",
        "Requirements",
        "Independent check per requirement",
        "Acceptance criteria",
        "Working directory",
        "Off-limits shortcuts",
    ],
)
def test_scoping_interview_covers_each_topic(interview_topic: str) -> None:
    assert f"**{interview_topic}" in _loaded_text()


def test_brief_is_approved_once_before_execution() -> None:
    assert "Show `request.md` and get one approval" in _skill_text()


def test_bracket_parameters_reach_the_brief() -> None:
    assert "copy them into `request.md` under Constraints" in _skill_text()


def test_extra_bans_from_a_stricter_mode_are_recorded() -> None:
    assert "bans a shortcut the user did not rule out" in _loaded_text()


def test_question_without_a_message_tool_ends_the_orchestrator_turn() -> None:
    loaded_text = _loaded_text()
    assert "writes it to `progress.md` and ends its turn" in loaded_text
    assert "write the question to `progress.md` and end your turn" in loaded_text


def test_large_team_attempts_work_in_separate_copies() -> None:
    assert "each in its own copy under" in _loaded_text()


def test_skip_interview_and_no_block_paths_record_assumptions() -> None:
    skill_text = _skill_text()
    assert "the safest default, list each default under Assumptions" in skill_text
    assert '"The user said not to wait on them." under Assumptions' in skill_text


def test_orchestrator_reads_the_no_wait_assumption() -> None:
    assert "When the Assumptions in\n  `request.md` say the user said not to wait" in _loaded_text()


def test_messages_to_the_sentinel_name_their_channel() -> None:
    assert "addressed to the parent session" in _loaded_text()


def test_sentinel_spawns_briefs_when_the_orchestrator_cannot() -> None:
    assert "When an Orchestrator can start neither a session\n  nor a subagent" in _loaded_text()


def test_worktree_exists_before_the_brief_is_written() -> None:
    assert "creates a new worktree on a new branch before it writes" in _loaded_text()


def test_exclude_path_comes_from_git_in_a_linked_worktree() -> None:
    assert "git rev-parse --git-path info/exclude" in _loaded_text()


def test_orchestrator_hands_off_to_a_fresh_successor_between_milestones() -> None:
    assert "fresh successor" in _loaded_text()


def test_milestone_passes_all_three_gates() -> None:
    assert "Critic, Challenger, and Auditor all pass" in _loaded_text()


def test_success_auditor_runs_before_the_final_report() -> None:
    assert "Success Auditor passes before" in _loaded_text()


def test_workers_get_exclusive_files_and_their_own_scratch_directory() -> None:
    loaded_text = _loaded_text()
    assert "exclusive file ownership" in loaded_text
    assert "own scratch directory" in loaded_text


def test_skill_says_when_to_pick_e_swarm_instead() -> None:
    assert "/e-swarm" in _loaded_text()


def test_approval_step_names_the_paths_that_skip_it() -> None:
    assert "except on the\n`[skip-interview]` and do-not-block paths" in _loaded_text()


def test_ruling_out_only_libraries_selects_benchmark() -> None:
    assert "rules out the library shortcut, use `benchmark`" in _loaded_text()


def test_failed_success_audit_starts_a_repair_milestone() -> None:
    assert "repair milestone" in _loaded_text()


def test_every_brief_carries_the_integrity_mode() -> None:
    assert "the integrity mode and what that mode rejects" in _loaded_text()


def test_sentinel_starts_each_successor_orchestrator() -> None:
    loaded_text = " ".join(_loaded_text().split())
    assert "Never start it yourself" in loaded_text
    assert "the Sentinel starts the successor with `build --role orchestrator`" in loaded_text
    assert "the `state`, `team` and `done` parts that note names" in loaded_text
    assert "so you stay its parent" in loaded_text


def test_large_team_rounds_are_defined() -> None:
    assert "at least four\nWorkers on separate attempts" in _loaded_text()


def test_shared_verification_receipt_per_commit_sha() -> None:
    loaded_text = _loaded_text()
    assert ".teamwork/receipts/<short-sha>.md" in loaded_text
    assert "commands run, exit codes, log paths" in loaded_text
    assert "targeted delta checks only" in loaded_text
    assert "when `HEAD` changed" in loaded_text


def test_bounded_fast_track_defines_two_agent_sizing() -> None:
    loaded_text = _loaded_text()
    assert "2-agent fast track" in loaded_text
    assert "exact file paths and base commits" in loaded_text
    assert "Verifier-Challenger" in loaded_text
    assert "open-ended or multi-milestone builds" in loaded_text


def test_event_driven_handoffs_and_forty_line_report_cap() -> None:
    loaded_text = _loaded_text()
    assert "event-driven wakeups" in loaded_text
    assert "zero periodic" in loaded_text
    assert "heartbeat polling loops" in loaded_text
    assert "40 lines" in loaded_text
    for section_name in (
        "Verdict",
        "Changed files",
        "Commands run / Receipt SHA",
        "Open risks",
    ):
        assert f"`{section_name}`" in loaded_text


def test_offline_preflight_runs_before_live_model_calls() -> None:
    loaded_text = _loaded_text()
    assert "offline preflight" in loaded_text
    assert "within 2 seconds" in loaded_text
    assert "resolved model, effort, family" in loaded_text
    assert "assembled prompt metadata" in loaded_text


def test_shared_env_quirks_sheet_is_attached_to_briefs() -> None:
    loaded_text = _loaded_text()
    assert ".teamwork/ENV_QUIRKS.md" in loaded_text
    assert "repo-level quirks doc when present" in loaded_text
    assert "Attach `.teamwork/ENV_QUIRKS.md` to every specialist brief" in loaded_text


def test_single_branch_owner_and_pre_snapshot_lint_gate() -> None:
    loaded_text = _loaded_text()
    assert "one active engineering worktree" in loaded_text
    assert "branch owner per PR" in loaded_text
    assert "`ruff`" in loaded_text
    assert "`mypy`" in loaded_text
    assert "single source of truth" in loaded_text


def test_interview_required_when_core_topics_are_unset() -> None:
    loaded_text = _loaded_text()
    assert "never silently default them" in loaded_text
    assert "do not skip the interview when Scope and purpose" in loaded_text


def test_approval_displays_full_request_inline() -> None:
    loaded_text = _loaded_text()
    assert "Display the full\n   contents of `request.md` inline" in loaded_text
    assert "full\ncontents of `request.md` inline in the approval" in loaded_text


def test_orchestrator_forbids_nested_claude_cli_shellout_and_uses_sentinel_proxy() -> None:
    loaded_text = _loaded_text()
    assert "never shell out to nested\n  `claude -p`" in loaded_text
    assert ".teamwork/scratch/<agent>/brief.md" in loaded_text
    assert ".teamwork/scratch/<agent>/call.json" in loaded_text
    assert "Spawn every listed brief in\n  parallel with your native subagent tool" in loaded_text


def test_sentinel_completion_report_keeps_four_sections_and_no_trailing_block() -> None:
    loaded_text = _loaded_text()
    assert "final completion report at 40 lines" in loaded_text
    assert "do not\n  append a blocking question card" in loaded_text


def test_session_spawn_script_exists() -> None:
    assert (_SKILL_DIR / "scripts" / "session_spawn.py").is_file()


@pytest.mark.parametrize(
    "document_name",
    ["SKILL.md", "reference/team-workflow.md", "reference/sentinel-duties.md"],
)
@pytest.mark.parametrize(
    "phrase",
    [
        "ToolSearch query `select:mcp__ccd_session__start_session`",
        "session-spawn-format.md",
        "session_spawn.py",
        "build --role",
        "printed JSON to the session-start tool unchanged",
        "`[title](#local_...)`",
        "Send follow-ups by session id",
        "end-of-turn note",
        "makes polling unnecessary",
        "brief <call.json>` prints: the `worker.md` line when the `prompt` starts with one",
    ],
)
def test_each_spawn_document_states_the_session_contract(
    document_name: str, phrase: str
) -> None:
    document_text = (_SKILL_DIR / document_name).read_text(encoding="utf-8")
    assert phrase in " ".join(document_text.split())


def test_gates_and_success_auditor_stay_subagents() -> None:
    flat_text = " ".join(_loaded_text().split())
    assert (
        "Critic, Challenger, Auditor, and Verifier-Challenger gates run as background"
        " subagents inside the Orchestrator session"
    ) in flat_text
    assert "Success Auditor stays a background subagent of the Sentinel" in flat_text


def test_env_quirks_initialized_even_without_repo_quirks_doc() -> None:
    loaded_text = _loaded_text()
    assert "PYTHONDONTWRITEBYTECODE=1" in loaded_text
    assert "when no quirks doc exists" in loaded_text
