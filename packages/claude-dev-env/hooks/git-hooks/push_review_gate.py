"""Refuse an agent's git push until a reviewer subagent has passed the pushed commit."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

from git_hooks_constants import LOCAL_BRANCH_REFERENCE_PREFIX
from git_hooks_constants.push_review_constants import (
    AGENT_SESSION_ENVIRONMENT_VARIABLE,
    AGENT_SESSION_VALUE,
    ALL_DISABLED_PUSH_ADDRESSES,
    ALL_STATE_DIRECTORY_SUBPATH,
    BLOCKED_COMMIT_MESSAGE,
    BLOCKED_KEY,
    BLOCKING_ROUND_LIMIT,
    BRANCH_KEY_LENGTH,
    CLAIM_REFERENCE_PREFIX,
    COMMAND_WORD_SEPARATOR,
    FINDINGS_LINE_SEPARATOR,
    LEFTOVERS_MESSAGE,
    MARKER_PATTERN,
    MAXIMUM_FINDINGS_CHARACTERS,
    NETWORK_REMOTE_PATTERN,
    PARTIAL_STATE_SUFFIX,
    PASSED_KEY,
    REFUSAL_MESSAGE,
    REMOTE_TRACKING_NAMESPACE_TEMPLATE,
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
        check=False,
    )
    return completed.stdout.splitlines() if completed.returncode == 0 else [remote]


def _is_disabled_push_address(address: str) -> bool:
    return address.lower() in ALL_DISABLED_PUSH_ADDRESSES


def _is_network_remote(repo_dir: Path, remote: str) -> bool:
    all_addresses = _remote_addresses(repo_dir, remote)
    return any(NETWORK_REMOTE_PATTERN.match(each_address) for each_address in all_addresses)


def _requires_push_review(repo_dir: Path, remote: str) -> bool:
    all_addresses = _remote_addresses(repo_dir, remote, "--push", "--all")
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


def record_review_report(report: object) -> None:
    """Record the verdict when a subagent's reply closes with the review marker.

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
    if int(marker["blocking"]):
        findings = FINDINGS_LINE_SEPARATOR.join(all_finding_lines)
        findings_by_blocked_commit[commit] = findings[:MAXIMUM_FINDINGS_CHARACTERS]
    else:
        all_passed.append(commit)
    _write_state(marker["branch_key"], all_passed, findings_by_blocked_commit)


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
    sent to a branch under the claim prefix needs no review.

    Args:
        repo_dir: The repository being pushed from.
        base_commit: The merge base of the pushed commit, empty when no base branch is found.
        local_object: The object name git is about to push.
        remote_ref: The remote ref that receives it.
        remote: The remote name or address git was given.
        all_environment: The environment that says whether an agent is pushing.

    Returns:
        False when an agent session pushes a commit that still needs a review.
    """
    environment = os.environ if all_environment is None else all_environment
    is_agent = environment.get(AGENT_SESSION_ENVIRONMENT_VARIABLE) == AGENT_SESSION_VALUE
    if not is_agent or not _requires_push_review(repo_dir, remote):
        return True
    if _is_empty_claim(repo_dir, local_object, remote_ref):
        return True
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
        return True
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
        )
    )
    return False
