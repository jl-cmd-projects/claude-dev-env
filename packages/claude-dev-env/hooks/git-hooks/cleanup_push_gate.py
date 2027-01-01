#!/usr/bin/env python3
"""Global two-tier cleanup push gate shared by git pre-push and PreToolUse."""

from __future__ import annotations

import argparse
import collections
import contextlib
import datetime
import functools
import io
import json
import os
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from git_hooks_constants import (
    ALL_ZEROS_OBJECT_NAME_CHARACTER, DEFAULT_REMOTE_BASE_REFERENCE, DEFAULT_REMOTE_NAME,
    LOCAL_BRANCH_REFERENCE_PREFIX, LOCAL_REFERENCE_FIELD_INDEX, LOCAL_SHA_FIELD_INDEX,
    REMOTE_REFERENCE_FIELD_INDEX, STDIN_LINE_FIELD_COUNT,
)
from git_hooks_constants.cleanup_push_gate_constants import (
    ALL_COMMON_CLI_FLAGS, ALL_DASH_COMMENT_SUFFIXES, ALL_DEFAULT_RECORD_SUBPATH,
    ALL_DIFF_SKIP_HEADER_PREFIXES, ALL_FULL_REQUIRED_LANES, ALL_GENERATED_BASENAMES,
    ALL_GENERATED_PATH_SEGMENTS, ALL_GENERATED_SUFFIXES, ALL_GIT_CURRENT_BRANCH_QUERY,
    ALL_GIT_DIFF_PREFIX, ALL_GIT_LOCAL_BRANCHES_QUERY, ALL_GIT_UPSTREAM_QUERY, ALL_GIT_VERIFY_PREFIX,
    ALL_HASH_COMMENT_BASENAMES, ALL_HASH_COMMENT_SUFFIXES, ALL_HTML_COMMENT_SUFFIXES,
    ALL_LOCAL_FALLBACK_BASE_BRANCHES, ALL_SKIP_REF_PREFIXES, ALL_SLASH_COMMENT_SUFFIXES,
    ALL_TARGETED_REQUIRED_LANES, CLOUD_CI_SESSION_ENV_VAR, CLOUD_CI_SESSION_SKIP_VALUE,
    DIFF_PLUS_HEADER_PREFIX_LEN, DIFF_QUOTED_B_PREFIX_LEN, DOT_SLASH_PREFIX_LEN, FULL_THRESHOLD_LINES,
    GIT_TIMEOUT_SECONDS, HEX_SHA_PATTERN, JSON_INDENT_SPACES, LANE_CLEANUP_FOCUSED,
    LANE_SPEED_FOCUSED, MAX_ANCESTOR_COMMITS, MINIMUM_BRANCH_REF_FIELDS, MODE_FULL, MODE_TARGETED, REPOSITORY_SLUG_PATTERN, SCHEMA_VERSION,
    SUBCOMMAND_CHECK, SUBCOMMAND_WRITE_RECORD, TARGETED_THRESHOLD_LINES, TREE_SHA_PATTERN,
)
from git_hooks_constants import lean_pass_constants as lean
from git_hooks_constants.push_review_constants import AGENT_SESSION_ENVIRONMENT_VARIABLE, AGENT_SESSION_VALUE
from lean_pass import growth_limit, is_speed_step_due, missing_pass_reason, record_pass, trusted_passes
from pre_push_base_reference import resolve_remote_name_from_arguments, resolve_usable_base_reference
from push_review_gate import is_review_result, review_allows_push


@dataclass(frozen=True)
class PushRefTarget:
    """One ref update read from git pre-push stdin or CLI flags."""

    local_ref: str
    local_sha: str
    remote_ref: str


@dataclass(frozen=True)
class GateEvaluation:
    """Outcome of checking one commit against the two-tier cleanup thresholds."""

    allowed: bool
    functional_added_lines: int
    required_tier: str
    tree_sha: str
    base_commit: str
    reason: str = ""


def default_record_directory() -> Path:
    """Return the default cleanup record directory under the user home."""
    return Path.home().joinpath(*ALL_DEFAULT_RECORD_SUBPATH)


def is_generated_or_ignored_path(relative_path: str) -> bool:
    """Return whether a path matches common generated, lock, or minified files."""
    normalized = relative_path.replace("\\", "/").lower()
    while normalized.startswith("./"):
        normalized = normalized[DOT_SLASH_PREFIX_LEN:]
    normalized = normalized.lstrip("/")
    if not normalized:
        return True
    all_parts = normalized.split("/")
    if any(each_part in ALL_GENERATED_PATH_SEGMENTS for each_part in all_parts[:-1]):
        return True
    basename = all_parts[-1]
    return basename in ALL_GENERATED_BASENAMES or basename.endswith(ALL_GENERATED_SUFFIXES)


def is_comment_only_line(relative_path: str, line_text: str) -> bool:
    """Return whether a source line is blank or comment-only."""
    stripped = line_text.strip()
    if not stripped:
        return True
    basename = relative_path.replace("\\", "/").rsplit("/", 1)[-1].lower()
    suffix = Path(basename).suffix
    if (suffix in ALL_HASH_COMMENT_SUFFIXES or basename in ALL_HASH_COMMENT_BASENAMES) and stripped.startswith("#"):
        return True
    if suffix in ALL_SLASH_COMMENT_SUFFIXES and (stripped.startswith(("//", "/*", "*/", "* ")) or stripped == "*"):
        return True
    if suffix in ALL_DASH_COMMENT_SUFFIXES and stripped.startswith("--"):
        return True
    return suffix in ALL_HTML_COMMENT_SUFFIXES and stripped.startswith(("<!--", "-->"))


def _parse_plus_header(line_text: str) -> tuple[str, bool]:
    target = line_text[DIFF_PLUS_HEADER_PREFIX_LEN:].strip()
    if target == "/dev/null":
        return "", True
    if target.startswith('"b/') and target.endswith('"'):
        path = target[DIFF_QUOTED_B_PREFIX_LEN:-1]
    else:
        path = target.removeprefix("b/")
    return path, is_generated_or_ignored_path(path)


def _is_counted_added_line(current_path: str, line_text: str, is_ignored: bool, is_binary: bool) -> bool:
    if not current_path or is_ignored or is_binary or not line_text.startswith("+"):
        return False
    if line_text.startswith(ALL_DIFF_SKIP_HEADER_PREFIXES):
        return False
    return not is_comment_only_line(current_path, line_text[1:])


def _step_diff_state(
    each_line: str, all_state: tuple[str, bool, bool, bool, int]
) -> tuple[str, bool, bool, bool, int]:
    current_path, is_ignored, is_binary, in_hunk, added_count = all_state
    if each_line.startswith("diff --git "):
        return "", False, False, False, added_count
    if each_line.startswith("@@ "):
        return current_path, is_ignored, is_binary, True, added_count
    if not in_hunk and each_line.startswith("+++ "):
        next_path, next_ignored = _parse_plus_header(each_line)
        return next_path, next_ignored, is_binary, False, added_count
    if not in_hunk and each_line.startswith(("Binary files ", "GIT binary patch")):
        return current_path, is_ignored, True, False, added_count
    if in_hunk and _is_counted_added_line(current_path, each_line, is_ignored, is_binary):
        return current_path, is_ignored, is_binary, True, added_count + 1
    return all_state


def functional_added_lines(diff_text: str) -> list[tuple[str, str]]:
    """List the path and text of each functional line a unified zero-context git diff adds."""
    all_added: list[tuple[str, str]] = []
    all_state: tuple[str, bool, bool, bool, int] = ("", False, False, False, 0)
    for each_line in diff_text.splitlines():
        all_state = _step_diff_state(each_line, all_state)
        if all_state[4] > len(all_added):
            all_added.append((all_state[0], each_line[1:]))
    return all_added


def _count_lean_lines(all_added: list[tuple[str, str]]) -> int:
    """Count prose by line, and code by statement or by its words and symbols at ten a line when that is more."""
    code = [text for path, text in all_added if not path.lower().endswith(lean.ALL_PROSE_SUFFIXES)]
    statements = sum(len(lean.STATEMENT_PATTERN.findall(each_text)) for each_text in code)
    tokens = sum(len(lean.TOKEN_PATTERN.findall(each_text)) for each_text in code)
    return len(all_added) - len(code) + max(statements, tokens // lean.TOKENS_PER_LINE)


def required_tier_for_lines(functional_added_lines: int) -> str | None:
    """Return ``targeted-mode``, ``full-mode``, or ``None`` for a line count."""
    if functional_added_lines <= TARGETED_THRESHOLD_LINES:
        return None
    return MODE_TARGETED if functional_added_lines <= FULL_THRESHOLD_LINES else MODE_FULL


def _is_non_empty_string(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_iso_utc_timestamp(value: object) -> bool:
    if not _is_non_empty_string(value):
        return False
    normalized = str(value).strip()
    normalized = normalized[:-1] + "+00:00" if normalized.endswith("Z") else normalized
    try:
        parsed = datetime.datetime.fromisoformat(normalized)
    except ValueError:
        return False
    return parsed.tzinfo is not None and parsed.utcoffset() == datetime.timedelta(0)


def _validate_lanes_for_mode(mode: str, lanes: object) -> str | None:
    if not isinstance(lanes, list) or not all(isinstance(each_item, str) for each_item in lanes):
        return "lanes must be a list of strings"
    if len(lanes) != len(set(lanes)):
        return "lanes must not contain duplicates"
    lane_set = set(lanes)
    if mode == MODE_FULL:
        return None if lane_set == ALL_FULL_REQUIRED_LANES else "full-mode requires both speed-focused and cleanup-focused lanes"
    if mode == MODE_TARGETED and lane_set == {LANE_CLEANUP_FOCUSED}:
        return "targeted-mode cleanup-focused satisfies neither tier"
    if mode == MODE_TARGETED:
        return None if lane_set == ALL_TARGETED_REQUIRED_LANES else "targeted-mode requires the speed-focused lane"
    return f"unsupported mode {mode!r}"


def _validate_record_header(all_payload: dict[str, object], expected_tree_sha: str) -> str | None:
    schema_version = all_payload.get("schema_version")
    if type(schema_version) is not int or schema_version != SCHEMA_VERSION:
        return f"schema_version must equal integer {SCHEMA_VERSION}"
    tree_value = all_payload.get("tree")
    if not isinstance(tree_value, str) or not TREE_SHA_PATTERN.fullmatch(tree_value) or tree_value != expected_tree_sha:
        return "record tree SHA must match filename and commit tree"
    base_value = all_payload.get("base_commit")
    if not isinstance(base_value, str) or not HEX_SHA_PATTERN.fullmatch(base_value):
        return "base_commit must be a hex commit SHA"
    if not _is_iso_utc_timestamp(all_payload.get("recorded_at")):
        return "recorded_at must be an ISO-8601 UTC timestamp"
    return None


def validate_record_payload(payload: object, expected_tree_sha: str, required_tier: str) -> tuple[bool, str]:
    """Validate one parsed cleanup JSON record against the required tier."""
    if not isinstance(payload, dict):
        return False, "record JSON must be an object"
    header_error = _validate_record_header(payload, expected_tree_sha)
    if header_error is not None:
        return False, header_error
    mode = payload.get("mode")
    if mode not in (MODE_TARGETED, MODE_FULL):
        return False, f"mode must be {MODE_TARGETED!r} or {MODE_FULL!r}"
    lane_error = _validate_lanes_for_mode(mode, payload.get("lanes"))
    if lane_error is not None:
        return False, lane_error
    if not _is_non_empty_string(payload.get("pass1_summary")):
        return False, "pass1_summary must be a non-empty string"
    if mode == MODE_FULL and not _has_full_mode_proofs(payload):
        return False, "full-mode requires non-empty pass2_summary, parity_verified=true, and mutation_verified=true"
    if required_tier == MODE_FULL and mode != MODE_FULL:
        return False, "changes over 200 functional added lines require full-mode"
    return True, ""


def _has_full_mode_proofs(all_payload: dict[str, object]) -> bool:
    return (
        _is_non_empty_string(all_payload.get("pass2_summary"))
        and all_payload.get("parity_verified") is True
        and all_payload.get("mutation_verified") is True
    )


def _read_and_validate_tree_record(record_directory: Path, tree_sha: str, required_tier: str) -> tuple[bool, str]:
    record_path = record_directory / f"{tree_sha}.json"
    if not record_path.is_file():
        return False, ""
    try:
        parsed = json.loads(record_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as parse_error:
        return False, f"invalid JSON in {record_path}: {parse_error}"
    is_valid, detail = validate_record_payload(parsed, tree_sha, required_tier)
    return (True, "") if is_valid else (False, f"record {record_path} rejected: {detail}")


def should_skip_push_target(
    local_ref: str,
    local_sha: str,
    remote_ref: str,
    all_environment: dict[str, str] | None = None,
) -> bool:
    """Return whether a push target bypasses cleanup enforcement by contract."""
    env = os.environ if all_environment is None else all_environment
    if env.get(CLOUD_CI_SESSION_ENV_VAR) == CLOUD_CI_SESSION_SKIP_VALUE:
        return True
    if local_sha and not local_sha.strip(ALL_ZEROS_OBJECT_NAME_CHARACTER):
        return True
    checked_ref = remote_ref if remote_ref else local_ref
    return checked_ref.startswith(ALL_SKIP_REF_PREFIXES)


def parse_pre_push_stdin(stdin_text: str) -> list[PushRefTarget]:
    """Parse git pre-push stdin lines into push targets."""
    return [
        PushRefTarget(all_fields[LOCAL_REFERENCE_FIELD_INDEX], all_fields[LOCAL_SHA_FIELD_INDEX], all_fields[REMOTE_REFERENCE_FIELD_INDEX])
        for each_line in stdin_text.splitlines()
        if len(all_fields := each_line.split()) >= STDIN_LINE_FIELD_COUNT
    ]


def _run_git(repo_dir: Path, all_arguments: list[str], all_git_prefix: tuple[str, ...] = ()) -> tuple[int, str]:
    try:
        completed = subprocess.run(
            ["git", "-c", "gc.auto=0", "-c", "maintenance.auto=false", *all_git_prefix, *all_arguments],
            cwd=repo_dir, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=GIT_TIMEOUT_SECONDS, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as run_error:
        return 1, str(run_error)
    return completed.returncode, completed.stdout.strip()


def _ask_git(
    repo_dir: Path, all_arguments: list[str], all_git_prefix: tuple[str, ...], all_fine_codes: tuple[int, ...] = (0,)
) -> str:
    code, printed = _run_git(repo_dir, all_arguments, all_git_prefix)
    if code not in all_fine_codes:
        raise OSError(f"git {all_arguments} {printed}")
    return printed


def _resolve_commit_sha(repo_dir: Path, ref_spec: str, all_git_prefix: tuple[str, ...] = ()) -> str:
    code, sha_value = _run_git(repo_dir, [*ALL_GIT_VERIFY_PREFIX, f"{ref_spec}^{{commit}}"], all_git_prefix)
    return sha_value if code == 0 else ""


def _resolve_fallback_base(repo_dir: Path, pushed_branch: str, all_git_prefix: tuple[str, ...] = ()) -> str | None:
    upstream_code, upstream_name = _run_git(repo_dir, list(ALL_GIT_UPSTREAM_QUERY), all_git_prefix)
    if upstream_code == 0 and upstream_name and upstream_name.split("/", 1)[-1] != pushed_branch:
        return upstream_name
    for each_branch in ALL_LOCAL_FALLBACK_BASE_BRANCHES:
        ref_name = f"{LOCAL_BRANCH_REFERENCE_PREFIX}{each_branch}"
        if each_branch != pushed_branch and _resolve_commit_sha(repo_dir, ref_name, all_git_prefix):
            return ref_name
    return None


def _resolve_base_reference(
    repo_dir: Path, remote_name: str, explicit_base: str | None, pushed_branch: str,
    all_git_prefix: tuple[str, ...] = (),
) -> str | None:
    if explicit_base:
        return explicit_base if _resolve_commit_sha(repo_dir, explicit_base, all_git_prefix) else None

    ask_git = functools.partial(_run_git, repo_dir, all_git_prefix=all_git_prefix)
    with contextlib.redirect_stderr(io.StringIO()):
        resolved = resolve_usable_base_reference(DEFAULT_REMOTE_BASE_REFERENCE, remote_name, ask_git)
    return resolved if resolved is not None else _resolve_fallback_base(repo_dir, pushed_branch, all_git_prefix)


def _build_block_reason(
    functional_added_lines: int, required_tier: str, tree_sha: str,
    base_commit: str, record_directory: Path, record_error: str,
) -> str:
    dir_flag = f" --record-dir {record_directory}" if record_directory != default_record_directory() else ""
    script_path = Path(__file__).resolve()
    full_cmd = (
        f'python3 "{script_path}" write-record --mode {MODE_FULL} '
        f'--lanes {LANE_SPEED_FOCUSED},{LANE_CLEANUP_FOCUSED} '
        f'--pass1-summary "<summary>" --pass2-summary "<summary>" --parity-verified --mutation-verified{dir_flag}'
    )
    targeted_cmd = (
        f'python3 "{script_path}" write-record --mode {MODE_TARGETED} '
        f'--lanes {LANE_SPEED_FOCUSED} --pass1-summary "<summary>"{dir_flag}'
    )
    detail = f"Problem: {record_error}\n" if record_error else ""
    body = (
        f"Changes add {functional_added_lines} functional lines (101..200 tier). "
        f"Run {MODE_TARGETED} ({LANE_SPEED_FOCUSED}) or {MODE_FULL}:\n  {targeted_cmd}\n  or:\n  {full_cmd}"
        if required_tier == MODE_TARGETED
        else f"Changes add {functional_added_lines} functional lines (>200 tier). Run {MODE_FULL}:\n  {full_cmd}"
    )
    return f"Cleanup push gate blocked push (tree {tree_sha}, base {base_commit[:12]}).\n{detail}{body}\nNote: {MODE_TARGETED} {LANE_CLEANUP_FOCUSED} satisfies neither tier."


def _find_matching_record(
    repo_dir: Path, base_commit: str, target_commit: str,
    tip_tree_sha: str, required_tier: str, record_directory: Path,
    all_git_prefix: tuple[str, ...] = (),
) -> tuple[bool, str]:
    tip_ok, first_error = _read_and_validate_tree_record(record_directory, tip_tree_sha, required_tier)
    if tip_ok:
        return True, ""
    code, output = _run_git(repo_dir, ["log", "--first-parent", f"--max-count={MAX_ANCESTOR_COMMITS}", "--format=%T", f"{base_commit}..{target_commit}"], all_git_prefix)
    for each_tree in output.split() if code == 0 else []:
        ok, error_detail = _read_and_validate_tree_record(record_directory, each_tree, required_tier)
        if ok:
            return True, ""
        first_error = first_error or error_detail
    return False, first_error


def _pushed_branch_or_skip(
    repo_dir: Path, commit_sha: str, local_ref: str, remote_ref: str,
    all_git_prefix: tuple[str, ...] = (), all_environment: dict[str, str] | None = None,
) -> str | None:
    branch = (remote_ref or local_ref).removeprefix(LOCAL_BRANCH_REFERENCE_PREFIX)
    if branch:
        return branch
    _, current_branch = _run_git(repo_dir, list(ALL_GIT_CURRENT_BRANCH_QUERY), all_git_prefix)
    inferred_ref = f"{LOCAL_BRANCH_REFERENCE_PREFIX}{current_branch}" if current_branch and current_branch != "HEAD" else ""
    if inferred_ref and should_skip_push_target(inferred_ref, commit_sha, inferred_ref, all_environment):
        return None
    return current_branch


def _lean_branch_below(
    repo_dir: Path, commit_sha: str, base_tip: str, pushed_branch: str, evaluate_branch: Callable[[str, str], GateEvaluation],
    all_git_prefix: tuple[str, ...],
) -> str:
    """Return the tip of the newest other remote branch this one is stacked on, or an empty string.

    That branch has to meet the lean rule itself. Its lines count in full when it does not. Another name for the
    pushed branch's own remote tip is a backup, so it is no branch below. A branch reached only through a merge can
    be a side branch, so it also needs a lean pass of its own.
    """
    ask_git = functools.partial(_ask_git, repo_dir, all_git_prefix=all_git_prefix)
    all_own_commits = ask_git(["rev-list", "--first-parent", f"{base_tip}..{commit_sha}"]).split()
    if not all_own_commits:
        return ""
    listed = ask_git([*lean.ALL_BRANCHES_BELOW_QUERY, f"--merged={commit_sha}", f"--contains={all_own_commits[-1]}", "refs/remotes"])
    branch_by_tip: dict[str, str] = {}
    own_tips = {commit_sha}
    for each_tip, each_ref in map(str.split, listed.splitlines()):
        branch = each_ref.split("/", 3)[-1]
        is_skipped = f"{LOCAL_BRANCH_REFERENCE_PREFIX}{branch}".startswith(ALL_SKIP_REF_PREFIXES)
        if branch == pushed_branch:
            own_tips.add(each_tip)
        elif not is_skipped and (each_tip in all_own_commits or trusted_passes(ask_git, base_tip, each_tip)):
            branch_by_tip[each_tip] = branch
    for each_own in own_tips:
        branch_by_tip.pop(each_own, None)
    if not branch_by_tip:
        return ""
    tip = ask_git(["rev-list", "--topo-order", "--max-count=1", *branch_by_tip])
    below = evaluate_branch(tip, branch_by_tip[tip])
    return tip if below.allowed or below.tree_sha else ""


def _evaluate_against_base(
    repo_dir: Path, commit_sha: str, merge_base: str, base_tip: str, record_directory: Path,
    all_git_prefix: tuple[str, ...] = (), branch_below: str = "",
) -> GateEvaluation:
    ask_git = functools.partial(_ask_git, repo_dir, all_git_prefix=all_git_prefix)
    resolve_commit = functools.partial(_resolve_commit_sha, repo_dir, all_git_prefix=all_git_prefix)

    @functools.cache
    def merge_into_base(commit: str) -> list[str]:
        merge_command = ["merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", base_tip, commit]
        return ask_git(merge_command, all_fine_codes=(0, 1)).strip("\0").split("\0")

    @functools.cache
    def outstanding_lines(commit: str) -> list[tuple[str, str]]:
        """Return the lines that merging a commit adds to the base, or to the base with the branch below merged in.

        An older commit is measured against the part of the branch below that it contains.
        A conflict exits 1 and lists its files after the tree. That tree keeps whole files the base deleted, so each
        of those files counts by the branch's own diff when it is shorter.
        """
        tree, *all_conflicts = merge_into_base(commit)
        contained = ask_git(["merge-base", branch_below, commit], all_fine_codes=(0, 1)) if branch_below else ""
        before = merge_into_base(contained)[0] if contained else base_tip
        all_added = functional_added_lines(ask_git([*ALL_GIT_DIFF_PREFIX, before, tree]))
        if not all_conflicts:
            return all_added
        own_lines = functional_added_lines(ask_git([*ALL_GIT_DIFF_PREFIX, f"{branch_below or base_tip}...{commit}"]))
        for each_path in all_conflicts:
            own = [each for each in own_lines if each[0] == each_path]
            merged = [each for each in all_added if each[0] == each_path]
            all_added = [each for each in all_added if each[0] != each_path] + min(own, merged, key=len)
        return all_added

    def count_lines(commit: str, typed_lines: str = "") -> int:
        """Count with git, or take the typed number when the commit is not on this machine."""
        if typed_lines and not resolve_commit(commit):
            return int(typed_lines)
        return _count_lean_lines(outstanding_lines(commit))

    try:
        added_lines = len(outstanding_lines(commit_sha))
        size = count_lines(commit_sha)
        all_passes = trusted_passes(ask_git, merge_base, commit_sha)
        reason = missing_pass_reason(all_passes, count_lines, size)
    except OSError as git_error:
        return GateEvaluation(False, 0, "", "", merge_base, lean.GIT_FAILED_MESSAGE.format(detail=git_error))
    if reason:
        all_counts = collections.Counter(path for path, _ in outstanding_lines(commit_sha))
        minutes = lean.SHORT_PASS_MINUTES if size <= lean.SHORT_PASS_LINES else lean.LONG_PASS_MINUTES
        reason = lean.REFUSAL_MESSAGE.format(
            current=size, reason=reason, script=Path(__file__).resolve(), target=int(size * lean.TARGET_SHARE),
            repository=repo_dir.resolve(), base=merge_base, commit=commit_sha,
            files="\n".join(f"{count}\t{path}" for path, count in all_counts.most_common()),
            minutes=minutes, last_minute=minutes - 1,
        )
    elif is_speed_step_due(all_passes):
        reason = lean.SPEED_MESSAGE.format(
            seconds=all_passes[-1][4], script=Path(__file__).resolve(), repository=repo_dir.resolve(), base=merge_base,
            commit=commit_sha, current=size, allowance=int(growth_limit(size) - size),
            minutes=lean.SPEED_STEP_MINUTES, last_minute=lean.SPEED_STEP_MINUTES - 1,
        )
    required_tier = required_tier_for_lines(added_lines)
    if reason or required_tier is None:
        return GateEvaluation(not reason, added_lines, required_tier or "", "", merge_base, reason)
    tree_code, tip_tree = _run_git(repo_dir, [*ALL_GIT_VERIFY_PREFIX, f"{commit_sha}^{{tree}}"], all_git_prefix)
    if tree_code != 0 or not tip_tree:
        return GateEvaluation(False, added_lines, required_tier, "", merge_base, "could not resolve commit tree SHA")
    record_base = f"{all_passes[-1][0]}^" if all_passes else merge_base
    valid, record_error = _find_matching_record(repo_dir, record_base, commit_sha, tip_tree, required_tier, record_directory, all_git_prefix)
    if valid:
        return GateEvaluation(True, added_lines, required_tier, tip_tree, merge_base, "")
    reason = _build_block_reason(added_lines, required_tier, tip_tree, merge_base, record_directory, record_error)
    return GateEvaluation(False, added_lines, required_tier, tip_tree, merge_base, reason)


def _emit_if_denied(evaluation: GateEvaluation) -> int:
    if evaluation.allowed:
        return 0
    sys.stderr.write(evaluation.reason + "\n")
    return 1


def _evaluate_target(
    repo_dir: Path, target_commit: str, remote_name: str,
    explicit_base: str | None, record_directory: Path | None,
    local_ref: str, remote_ref: str, all_git_prefix: tuple[str, ...],
    all_environment: dict[str, str] | None,
) -> GateEvaluation:
    resolved_dir = default_record_directory() if record_directory is None else record_directory
    if should_skip_push_target(local_ref, target_commit, remote_ref, all_environment):
        return GateEvaluation(True, 0, "", "", "")
    commit_sha = _resolve_commit_sha(repo_dir, target_commit, all_git_prefix)
    if not commit_sha or is_review_result(repo_dir, commit_sha, remote_ref, all_git_prefix):
        return GateEvaluation(True, 0, "", "", "")
    pushed_branch = _pushed_branch_or_skip(repo_dir, commit_sha, local_ref, remote_ref, all_git_prefix, all_environment)
    if pushed_branch is None:
        return GateEvaluation(True, 0, "", "", "")
    base_ref = _resolve_base_reference(repo_dir, remote_name, explicit_base, pushed_branch, all_git_prefix)
    if base_ref is None:
        return GateEvaluation(True, 0, "", "", "")
    base_tip = _resolve_commit_sha(repo_dir, base_ref, all_git_prefix)
    base_code, merge_base = _run_git(repo_dir, ["merge-base", base_ref, commit_sha], all_git_prefix)
    if base_code != 0 or not merge_base or not base_tip:
        return GateEvaluation(True, 0, "", "", "")

    def evaluate_branch(tip: str, branch: str) -> GateEvaluation:
        ref = f"{LOCAL_BRANCH_REFERENCE_PREFIX}{branch}"
        return _evaluate_target(repo_dir, tip, remote_name, None, resolved_dir, ref, ref, all_git_prefix, all_environment)

    below = ""
    try:
        if not explicit_base:
            below = _lean_branch_below(repo_dir, commit_sha, base_tip, pushed_branch, evaluate_branch, all_git_prefix)
    except OSError as git_error:
        return GateEvaluation(False, 0, "", "", merge_base, lean.GIT_FAILED_MESSAGE.format(detail=git_error))
    return _evaluate_against_base(repo_dir, commit_sha, below or merge_base, base_tip, resolved_dir, all_git_prefix, below)


def evaluate_commit(
    repo_dir: Path, target_commit: str = "HEAD", remote_name: str = DEFAULT_REMOTE_NAME,
    explicit_base: str | None = None, record_directory: Path | None = None,
    local_ref: str = "", remote_ref: str = "", all_git_prefix: tuple[str, ...] = (),
    all_environment: dict[str, str] | None = None,
) -> GateEvaluation:
    """Evaluate one commit against the cleanup push gate contract."""
    return _evaluate_target(
        repo_dir, target_commit, remote_name, explicit_base, record_directory,
        local_ref, remote_ref, all_git_prefix, all_environment,
    )


def run_pre_push_gate(
    stdin_bytes: bytes, all_hook_arguments: list[str],
    repo_dir: Path | None = None, record_directory: Path | None = None,
    all_environment: dict[str, str] | None = None,
) -> int:
    """Run the blocking cleanup and review gates for a git pre-push invocation."""
    target_dir = Path.cwd() if repo_dir is None else repo_dir
    remote_name = resolve_remote_name_from_arguments(["pre-push", *all_hook_arguments])
    pushed_to = all_hook_arguments[0] if all_hook_arguments else remote_name
    for each_target in parse_pre_push_stdin(stdin_bytes.decode("utf-8", errors="replace")):
        if should_skip_push_target(each_target.local_ref, each_target.local_sha, each_target.remote_ref, all_environment):
            continue
        evaluation = _evaluate_target(
            target_dir, each_target.local_sha, remote_name, None, record_directory,
            each_target.local_ref, each_target.remote_ref, (), all_environment,
        )
        if _emit_if_denied(evaluation) != 0 or not review_allows_push(
            target_dir, evaluation.base_commit, each_target.local_sha, each_target.remote_ref, pushed_to, all_environment
        ):
            return 1
    return 0


def _parse_lanes(all_raw_lanes: list[str]) -> list[str]:
    return [each_part.strip() for each_value in all_raw_lanes for each_part in each_value.split(",") if each_part.strip()]


def _resolve_write_targets(repo_dir: Path, args: argparse.Namespace) -> tuple[str, str, str] | None:
    commit_sha = _resolve_commit_sha(repo_dir, args.commit)
    tree_code, tree_sha = _run_git(repo_dir, [*ALL_GIT_VERIFY_PREFIX, f"{commit_sha}^{{tree}}"]) if commit_sha else (1, "")
    if not commit_sha or tree_code != 0 or not tree_sha:
        sys.stderr.write(f"Could not resolve commit/tree for {args.commit!r}\n")
        return None
    _, branch_name = _run_git(repo_dir, list(ALL_GIT_CURRENT_BRANCH_QUERY))
    base_ref = _resolve_base_reference(repo_dir, args.remote, args.base, branch_name)
    base_code, base_commit = _run_git(repo_dir, ["merge-base", base_ref, commit_sha]) if base_ref else (1, "")
    if not base_ref or base_code != 0 or not base_commit:
        sys.stderr.write("Could not resolve base commit for cleanup record\n")
        return None
    return commit_sha, tree_sha, base_commit


def _repository_slug(repo_dir: Path, remote_name: str) -> str:
    _, remote_url = _run_git(repo_dir, ["remote", "get-url", remote_name])
    slug_match = REPOSITORY_SLUG_PATTERN.search(remote_url)
    return slug_match["slug"] if slug_match else ""


def _write_record_command(args: argparse.Namespace) -> int:
    repo_dir = Path(args.repo).resolve()
    record_dir = Path(args.record_dir) if args.record_dir else default_record_directory()
    targets = _resolve_write_targets(repo_dir, args)
    if targets is None:
        return 1
    commit_sha, tree_sha, base_commit = targets
    record: dict[str, object] = {
        "schema_version": SCHEMA_VERSION, "mode": args.mode, "lanes": _parse_lanes(args.lanes or []),
        "pass1_summary": (args.pass1_summary or "").strip(), "base_commit": base_commit, "tree": tree_sha,
        "recorded_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "commit": commit_sha, "repository": _repository_slug(repo_dir, args.remote),
    }
    if args.mode == MODE_FULL:
        record.update(pass2_summary=(args.pass2_summary or "").strip(), parity_verified=bool(args.parity_verified), mutation_verified=bool(args.mutation_verified))
    is_valid, detail = validate_record_payload(record, tree_sha, args.mode)
    if not is_valid:
        sys.stderr.write(f"Refusing to write invalid cleanup record: {detail}\n")
        return 1
    record_dir.mkdir(parents=True, exist_ok=True)
    record_path = record_dir / f"{tree_sha}.json"
    temp_path = record_path.with_suffix(".json.tmp")
    temp_path.write_text(json.dumps(record, indent=JSON_INDENT_SPACES) + "\n", encoding="utf-8")
    os.replace(temp_path, record_path)
    sys.stdout.write(str(record_path) + "\n")
    return 0


def _git_prefix_from_args(args: argparse.Namespace) -> tuple[str, ...]:
    all_parts: list[str] = []
    if args.git_dir:
        all_parts.extend(["--git-dir", args.git_dir])
    if args.work_tree:
        all_parts.extend(["--work-tree", args.work_tree])
    return tuple(all_parts)


def _check_all_branches(repo_dir: Path, args: argparse.Namespace, record_dir: Path, all_git_prefix: tuple[str, ...]) -> int:
    code, output = _run_git(repo_dir, list(ALL_GIT_LOCAL_BRANCHES_QUERY), all_git_prefix)
    if code != 0:
        sys.stderr.write(f"Cleanup push gate could not list local branches: {output}\n")
        return 1
    for each_line in output.splitlines():
        all_fields = each_line.split()
        if len(all_fields) < MINIMUM_BRANCH_REF_FIELDS:
            continue
        evaluation = evaluate_commit(repo_dir, all_fields[1], args.remote, args.base, record_dir, all_fields[0], all_fields[0], all_git_prefix)
        if _emit_if_denied(evaluation) != 0:
            return 1
    return 0


def _check_command(args: argparse.Namespace) -> int:
    repo_dir = Path(args.repo).resolve()
    record_dir = Path(args.record_dir) if args.record_dir else default_record_directory()
    all_git_prefix = _git_prefix_from_args(args)
    if args.all_branches:
        return _check_all_branches(repo_dir, args, record_dir, all_git_prefix)
    if args.stdin:
        return run_pre_push_gate(sys.stdin.buffer.read(), [args.remote] if args.remote else [], repo_dir, record_dir)
    evaluation = evaluate_commit(repo_dir, args.commit, args.remote, args.base, record_dir, args.local_ref, args.remote_ref, all_git_prefix)
    return _emit_if_denied(evaluation)


def _default_for_flag(flag_name: str) -> str | None:
    return DEFAULT_REMOTE_NAME if flag_name == "--remote" else ("." if flag_name == "--repo" else ("HEAD" if flag_name == "--commit" else None))


def _register_subparser_args(subparser: argparse.ArgumentParser, subcommand_name: str) -> None:
    for each_flag in ALL_COMMON_CLI_FLAGS:
        subparser.add_argument(each_flag, default=_default_for_flag(each_flag))
    if subcommand_name == SUBCOMMAND_CHECK:
        for each_flag in ("--local-ref", "--remote-ref"):
            subparser.add_argument(each_flag, default="")
        for each_flag in ("--stdin", "--all-branches"):
            subparser.add_argument(each_flag, action="store_true")
        return
    subparser.add_argument("--mode", required=True, choices=(MODE_TARGETED, MODE_FULL))
    subparser.add_argument("--lanes", action="append", required=True)
    for each_flag in ("--pass1-summary", "--pass2-summary"):
        subparser.add_argument(each_flag, default="")
    for each_flag in ("--parity-verified", "--mutation-verified"):
        subparser.add_argument(each_flag, action="store_true")


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI parser for ``check`` and ``write-record`` subcommands."""
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    for each_name, each_help in (
        (SUBCOMMAND_CHECK, "Check a push or commit against cleanup thresholds."),
        (SUBCOMMAND_WRITE_RECORD, "Write a validated cleanup record JSON."),
    ):
        _register_subparser_args(subparsers.add_parser(each_name, help=each_help), each_name)
    pass_parser = subparsers.add_parser(lean.RECORD_PASS_SUBCOMMAND, help="Save a lean pass where no subagent hook runs.")
    pass_parser.add_argument("line")
    return parser


def main(all_argv: list[str] | None = None) -> int:
    """Entry point for CLI invocations."""
    args = build_parser().parse_args(all_argv)
    if args.command == lean.RECORD_PASS_SUBCOMMAND:
        if os.environ.get(AGENT_SESSION_ENVIRONMENT_VARIABLE) == AGENT_SESSION_VALUE:
            sys.exit(lean.AGENT_ONLY_MESSAGE)
        return 0 if record_pass(args.line) else sys.exit(lean.NOT_A_PASS_MESSAGE)
    return _check_command(args) if args.command == SUBCOMMAND_CHECK else _write_record_command(args)


if __name__ == "__main__":
    raise SystemExit(main())
