"""Refuse an agent's git push until a reviewer subagent has passed the pushed commit."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from collections.abc import Mapping
from datetime import datetime, timezone
from itertools import takewhile
from pathlib import Path

from git_hooks_constants import LOCAL_BRANCH_REFERENCE_PREFIX
from git_hooks_constants.push_review_constants import (
    ADDRESS_LOGIN_PATTERN,
    AGENT_SESSION_ENVIRONMENT_VARIABLE,
    AGENT_SESSION_VALUE,
    ALL_DISABLED_PUSH_ADDRESSES,
    ALL_RESULT_FILE_NAMES_BY_REFERENCE_PREFIX,
    ALL_STATE_DIRECTORY_SUBPATH,
    BLOCKED_COMMIT_MESSAGE,
    BLOCKED_KEY,
    BLOCKING_ROUND_LIMIT,
    BRANCH_KEY_LENGTH,
    BYPASS_ENVIRONMENT_VARIABLE,
    BYPASS_FLAG_LABEL,
    CLAIM_REFERENCE_PREFIX,
    COMMAND_WORD_SEPARATOR,
    FINDINGS_LINE_SEPARATOR,
    GIT_FAILURE_MESSAGE,
    GIT_TIMEOUT_SECONDS,
    LEFTOVERS_MESSAGE,
    MARKER_PATTERN,
    MAXIMUM_FINDINGS_CHARACTERS,
    MINIMUM_BYPASS_COMMIT_LENGTH,
    NETWORK_REMOTE_PATTERN,
    PARTIAL_STATE_SUFFIX,
    PASSED_KEY,
    REFUSAL_MESSAGE,
    REFUSED_PUSH_NAME_TEMPLATE,
    REMOTE_TRACKING_NAMESPACE_TEMPLATE,
    RESULT_TREE_ENTRY_TEMPLATE,
    SECOND_TRY_LABEL,
    UNREVIEWED_LOG_NAME,
    UNREVIEWED_PUSH_MESSAGE,
)


def _state_path(branch_key: str) -> Path:
    return Path.home().joinpath(*ALL_STATE_DIRECTORY_SUBPATH, f"{branch_key}.json")


def _read_state(branch_key: str) -> tuple[list[str], dict[str, str]]:
    state_path = _state_path(branch_key)
    if not state_path.is_file():
        return [], {}
    state = json.loads(state_path.read_text(encoding="utf-8"))
    return state[PASSED_KEY], state[BLOCKED_KEY]


def _write_state(
    branch_key: str, all_passed: list[str], findings_by_blocked_commit: dict[str, str]
) -> None:
    state_path = _state_path(branch_key)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    partial_path = state_path.with_suffix(PARTIAL_STATE_SUFFIX)
    partial_path.write_text(
        json.dumps({PASSED_KEY: all_passed, BLOCKED_KEY: findings_by_blocked_commit}),
        encoding="utf-8",
    )
    os.replace(partial_path, state_path)


def _git(repo_dir: Path, *arguments: str, stdin_text: str = "") -> str:
    completed = subprocess.run(
        ["git", *arguments],
        cwd=repo_dir,
        input=stdin_text,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=GIT_TIMEOUT_SECONDS,
        check=True,
    )
    return completed.stdout.strip()


def _remote_addresses(repo_dir: Path, remote: str, *address_options: str) -> list[str]:
    completed = subprocess.run(
        ["git", "remote", "get-url", *address_options, "--", remote],
        cwd=repo_dir,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=GIT_TIMEOUT_SECONDS,
        check=False,
    )
    return completed.stdout.splitlines() if completed.returncode == 0 else [remote]


def _is_disabled_push_address(address: str) -> bool:
    return address.lower() in ALL_DISABLED_PUSH_ADDRESSES


def _is_network_remote(repo_dir: Path, remote: str) -> bool:
    all_addresses = _remote_addresses(repo_dir, remote)
    return any(NETWORK_REMOTE_PATTERN.match(each_address) for each_address in all_addresses)


def _push_addresses_require_review(all_addresses: list[str]) -> bool:
    return any(
        NETWORK_REMOTE_PATTERN.match(each_address) or _is_disabled_push_address(each_address)
        for each_address in all_addresses
    )


def _holds_server_history(repo_dir: Path, remote: str) -> bool:
    if not _is_network_remote(repo_dir, remote):
        return False
    all_push_addresses = _remote_addresses(repo_dir, remote, "--push", "--all")
    if any(NETWORK_REMOTE_PATTERN.match(each_address) for each_address in all_push_addresses):
        return True
    return all(
        _is_disabled_push_address(each_address) and not (repo_dir / each_address).exists()
        for each_address in all_push_addresses
    )


def _network_remote_names(repo_dir: Path) -> list[str]:
    all_names = _git(repo_dir, "remote").splitlines()
    return [each_name for each_name in all_names if _holds_server_history(repo_dir, each_name)]


def _published_base(repo_dir: Path, base_commit: str, all_remote_names: list[str]) -> str:
    if not base_commit or not all_remote_names:
        return ""
    all_namespaces = [REMOTE_TRACKING_NAMESPACE_TEMPLATE.format(remote=each_name) for each_name in all_remote_names]
    holding_ref = _git(repo_dir, "for-each-ref", "--count=1", "--contains", base_commit, *all_namespaces)
    return base_commit if holding_ref else ""


def _review_command(commit: str, published_base: str, all_remote_names: list[str]) -> str:
    if published_base:
        return f"git diff {published_base} {commit}"
    if not all_remote_names:
        return f"git log -p {commit}"
    all_exclusions = [f"--remotes={each_name}" for each_name in all_remote_names]
    return COMMAND_WORD_SEPARATOR.join(["git log -p", commit, "--not", *all_exclusions])


def _branch_key(common_directory: str, remote_ref: str) -> str:
    branch = remote_ref.removeprefix(LOCAL_BRANCH_REFERENCE_PREFIX)
    branch_identity = f"{common_directory}\n{branch}".encode()
    return hashlib.sha256(branch_identity).hexdigest()[:BRANCH_KEY_LENGTH]


def _is_empty_claim(repo_dir: Path, local_object: str, remote_ref: str) -> bool:
    """Return whether this push is an in-flight claim that carries no files and no history.

    The parent check by ``rev-list`` sees a graft, which makes a push send the grafted
    parents. The header check sees a parent that a shallow file hides from ``rev-list``.
    """
    if not remote_ref.startswith(CLAIM_REFERENCE_PREFIX):
        return False
    raw_objects = "--no-replace-objects"
    lineage = _git(repo_dir, raw_objects, "rev-list", "--parents", "--max-count=1", local_object)
    if lineage != local_object:
        return False
    all_commit_lines = _git(repo_dir, raw_objects, "cat-file", "commit", local_object).splitlines()
    empty_tree = _git(repo_dir, "hash-object", "-t", "tree", "--stdin")
    return all_commit_lines[0] == f"tree {empty_tree}" and not all_commit_lines[1].startswith("parent ")


def _raw_tree_and_parents(repo_dir: Path, all_raw_options: tuple[str, ...], commit: str) -> tuple[str, list[str]]:
    tree_line, *all_later_lines = _git(repo_dir, *all_raw_options, "cat-file", "commit", commit).split("\n")
    all_parent_lines = takewhile(lambda each_line: each_line.startswith("parent "), all_later_lines)
    return tree_line.removeprefix("tree "), [each_line.removeprefix("parent ") for each_line in all_parent_lines]


def _history_holds_only(
    repo_dir: Path, all_raw_options: tuple[str, ...], tip: str, entry_pattern: re.Pattern[str]
) -> bool:
    all_pending = [tip]
    all_checked: set[str] = set()
    while all_pending:
        commit = all_pending.pop()
        if commit in all_checked:
            continue
        tree, all_parents = _raw_tree_and_parents(repo_dir, all_raw_options, commit)
        if not entry_pattern.fullmatch(_git(repo_dir, *all_raw_options, "ls-tree", "-z", "--full-tree", tree)):
            return False
        all_checked.add(commit)
        all_pending.extend(all_parents)
    return all_checked.issuperset(_git(repo_dir, *all_raw_options, "rev-list", tip).splitlines())


def is_review_result(
    repo_dir: Path, local_object: str, remote_ref: str, all_git_prefix: tuple[str, ...] = ()
) -> bool:
    """Return whether this push sends only the result file a finished review wrote.

    Every commit in its history must hold that one file and nothing else. The stored commits
    name the parents a shallow file hides, and ``rev-list`` names the ones a graft adds, so
    older files cannot ride along::

        pre-pr-record/<tree> <- pre-pr-record.json alone       True
        pre-pr-record/<tree> <- pre-pr-record.json and a.py    False
        feat/work            <- pre-pr-record.json alone       False

    Args:
        repo_dir: The repository being pushed from.
        local_object: The object name git is about to push.
        remote_ref: The remote ref that receives it.
        all_git_prefix: Git options that name the repository, such as ``--git-dir``.

    Returns:
        False for any other push, and when git cannot read the commits.
    """
    all_file_names = [
        each_name
        for each_prefix, each_name in ALL_RESULT_FILE_NAMES_BY_REFERENCE_PREFIX.items()
        if remote_ref.startswith(each_prefix)
    ]
    if not all_file_names:
        return False
    entry_pattern = re.compile(RESULT_TREE_ENTRY_TEMPLATE.format(file_name=re.escape(all_file_names[0])))
    all_raw_options = (*all_git_prefix, "--no-replace-objects")
    try:
        return _history_holds_only(repo_dir, all_raw_options, local_object, entry_pattern)
    except (OSError, subprocess.TimeoutExpired, subprocess.CalledProcessError):
        return False


def _refusal_path_for_addresses(all_addresses: list[str], branch_key: str, commit: str) -> Path:
    remote_key = hashlib.sha256(json.dumps(all_addresses).encode()).hexdigest()
    refusal_name = REFUSED_PUSH_NAME_TEMPLATE.format(branch_key=branch_key, commit=commit, remote_key=remote_key)
    return _state_path(branch_key).with_name(refusal_name)


def _record_unreviewed_push(log_path: Path, route: str, push_summary: str) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    moment = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with log_path.open("a", encoding="utf-8") as log_file:
        log_file.write(f"{moment} {route}: {push_summary}\n")
    sys.stderr.write(UNREVIEWED_PUSH_MESSAGE.format(push=push_summary, route=route, log_path=log_path))


def record_review_report(report: object) -> None:
    """Record the verdict when a subagent's reply closes with the review marker.

    A verdict also clears the refusals of its commit, so blocking findings are shown
    once before a second try passes.

    Args:
        report: The subagent's final reply text.
    """
    if not isinstance(report, str) or not report.strip():
        return
    all_lines = report.strip().splitlines()
    while all_lines and all_lines[-1].strip().startswith("```"):
        all_lines.pop()
    if not all_lines:
        return
    *all_finding_lines, last_line = all_lines
    marker = MARKER_PATTERN.fullmatch(last_line.strip().strip("`"))
    if marker is None:
        return
    commit = marker["commit"]
    all_passed, findings_by_blocked_commit = _read_state(marker["branch_key"])
    all_passed = [each_commit for each_commit in all_passed if each_commit != commit]
    findings_by_blocked_commit.pop(commit, None)
    refusal_pattern = REFUSED_PUSH_NAME_TEMPLATE.format(**marker.groupdict(), remote_key="*")
    for each_refusal in _state_path(marker["branch_key"]).parent.glob(refusal_pattern):
        each_refusal.unlink()
    if int(marker["blocking"]):
        findings = FINDINGS_LINE_SEPARATOR.join(all_finding_lines)
        findings_by_blocked_commit[commit] = findings[:MAXIMUM_FINDINGS_CHARACTERS]
    else:
        all_passed.append(commit)
    _write_state(marker["branch_key"], all_passed, findings_by_blocked_commit)


def _review_target(
    repo_dir: Path, base_commit: str, local_object: str, remote_ref: str
) -> tuple[str, str, list[str], str] | None:
    if _is_empty_claim(repo_dir, local_object, remote_ref) or is_review_result(repo_dir, local_object, remote_ref):
        return None
    common_directory, commit = _git(
        repo_dir,
        "rev-parse",
        "--path-format=absolute",
        "--git-common-dir",
        f"{local_object}^{{commit}}",
    ).splitlines()
    all_remote_names = _network_remote_names(repo_dir)
    published_base = _published_base(repo_dir, base_commit, all_remote_names)
    if commit == published_base:
        return None
    return common_directory, commit, all_remote_names, published_base


def review_allows_push(
    repo_dir: Path,
    base_commit: str,
    local_object: str,
    remote_ref: str,
    remote: str,
    all_environment: Mapping[str, str] | None = None,
) -> bool:
    """Return whether this push may go ahead, explaining on stderr when it matters.

    A push to a repository on this machine is not checked. A parentless empty-tree commit
    sent to a branch under the claim prefix needs no review, and neither does a review's own
    result file sent to its result branch. An unreviewed commit goes through
    when this gate already refused it for the same remote ref and remote, or when
    ``CLAUDE_REVIEW_GATE_BYPASS`` names it by at least seven characters. The value names one
    commit, so a variable left set does not cover a later commit. Git runs this check once per
    push address, so a remote with several addresses has only the variable. Both write a line to
    ``~/.claude/push-review/unreviewed.log``.

    Args:
        repo_dir: The repository being pushed from.
        base_commit: The merge base of the pushed commit, empty when no base branch is found.
        local_object: The object name git is about to push.
        remote_ref: The remote ref that receives it.
        remote: The remote name or address git was given.
        all_environment: The environment that says whether an agent is pushing.

    Returns:
        False when an agent session pushes a commit that still needs a review or a git query fails.
    """
    environment = os.environ if all_environment is None else all_environment
    if environment.get(AGENT_SESSION_ENVIRONMENT_VARIABLE) != AGENT_SESSION_VALUE:
        return True
    try:
        all_push_addresses = _remote_addresses(repo_dir, remote, "--push", "--all")
        if not _push_addresses_require_review(all_push_addresses):
            return True
        target = _review_target(repo_dir, base_commit, local_object, remote_ref)
    except (OSError, subprocess.TimeoutExpired, subprocess.CalledProcessError) as git_error:
        error_detail = ADDRESS_LOGIN_PATTERN.sub("", COMMAND_WORD_SEPARATOR.join(str(git_error).splitlines()))
        sys.stderr.write(GIT_FAILURE_MESSAGE.format(error=error_detail))
        return False
    if target is None:
        return True
    common_directory, commit, all_remote_names, published_base = target
    branch_key = _branch_key(common_directory, remote_ref)
    all_passed, findings_by_blocked_commit = _read_state(branch_key)
    all_state_files = _state_path(branch_key).parent.glob("*.json")
    if any(commit in _read_state(each_file.stem)[0] for each_file in all_state_files):
        if findings_by_blocked_commit:
            _write_state(branch_key, all_passed, {})
        return True
    rounds = len(findings_by_blocked_commit)
    if rounds >= BLOCKING_ROUND_LIMIT:
        leftovers = list(findings_by_blocked_commit.values())[-1]
        sys.stderr.write(LEFTOVERS_MESSAGE.format(limit=BLOCKING_ROUND_LIMIT, findings=leftovers))
        _write_state(branch_key, [*all_passed, commit], {})
        return True
    refusal_path = _refusal_path_for_addresses(all_push_addresses, branch_key, commit)
    log_path = refusal_path.with_name(UNREVIEWED_LOG_NAME)
    flag = environment.get(BYPASS_ENVIRONMENT_VARIABLE, "").lower()
    has_bypass_flag = len(flag) >= MINIMUM_BYPASS_COMMIT_LENGTH and commit.startswith(flag)
    has_one_address = len(all_push_addresses) == 1
    if has_bypass_flag or (has_one_address and refusal_path.is_file()):
        route = BYPASS_FLAG_LABEL if has_bypass_flag else SECOND_TRY_LABEL
        shown_remote = ADDRESS_LOGIN_PATTERN.sub("", remote)
        push_summary = f"{commit} to {shown_remote} {remote_ref} from {repo_dir.resolve()}"
        _record_unreviewed_push(log_path, route, push_summary)
        return True
    if commit in findings_by_blocked_commit:
        sys.stderr.write(BLOCKED_COMMIT_MESSAGE.format(findings=findings_by_blocked_commit[commit]))
    sys.stderr.write(
        REFUSAL_MESSAGE.format(
            commit=commit,
            diff_command=_review_command(commit, published_base, all_remote_names),
            branch_key=branch_key,
            rounds=rounds,
            limit=BLOCKING_ROUND_LIMIT,
            repository=repo_dir.resolve(),
            bypass_variable=BYPASS_ENVIRONMENT_VARIABLE,
            log_path=log_path,
        )
    )
    refusal_path.parent.mkdir(parents=True, exist_ok=True)
    refusal_path.touch()
    return False
