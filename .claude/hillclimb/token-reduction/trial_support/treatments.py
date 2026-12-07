"""Validate an arm's treatment dimensions, map them to claude flags, and digest the resolved arm.

Both keys are optional in ``arms.json``; a missing key takes the harness default::

    built_in_tools: null                     ->  no flag; the harness's default built-in tools load
    built_in_tools: ["Read", "Bash"]         ->  --tools Read,Bash
    mcp_servers: "default"                   ->  no flag; every configured MCP server loads
    mcp_servers: "none"                      ->  --mcp-config <run-directory>/<arm>+<task>+<trial>.mcp-config.json
                                                 --strict-mcp-config
                                                 the file holds {"mcpServers": {}} and is written per trial

Tool names are checked against ``ALL_KNOWN_BUILT_IN_TOOLS`` in
``trial_support.config.constants`` and nothing else. That list is the union of
the ``tools`` field of the stream-json ``system``/``init`` event that claude
2.1.337 printed for the baseline argv (36 names) and for the
``reduced-tools-no-mcp`` argv (which adds Glob and Grep), plus PowerShell,
which ``claude --help`` names as a built-in tool. A name outside it is
refused, so a misspelt tool cannot silently shrink the schema. The default
set differs by machine: the container that produced the list loads no Glob or
Grep by default, so read a trial's init event for the set it ran with.

``--tools`` takes a variadic value, so the runner passes the names as one
comma-joined word. ``--mcp-config`` is variadic too, so the boolean
``--strict-mcp-config`` follows it and ends its value list. The empty server
map goes through a file in place of inline JSON, so a Windows ``claude.cmd``
shim never reparses quotes or braces.

``arm_digest`` is the first 12 hex digits of SHA-256 over the canonical JSON of
the resolved arm: every field, defaults filled in, keys sorted, no spaces.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from pathlib import Path
from typing import Protocol

from token_table_support.config.constants import TEXT_ENCODING
from trial_support.config.constants import (
    ALL_CANONICAL_JSON_SEPARATORS,
    ALL_KNOWN_BUILT_IN_TOOLS,
    ALL_MCP_SERVER_CHOICES,
    ARM_DIGEST_LENGTH,
    BUILT_IN_TOOLS_KEY,
    DEFAULT_MCP_SERVERS,
    EMPTY_MCP_CONFIG_BYTES,
    MCP_CONFIG_FLAG,
    MCP_CONFIG_TEMPLATE,
    MCP_SERVERS_KEY,
    NO_MCP_SERVERS,
    STRICT_MCP_CONFIG_FLAG,
    TOOL_LIST_SEPARATOR,
    TOOLS_FLAG,
)
from trial_support.config.ladder_constants import ALL_ARM_KEYS_OUTSIDE_THE_DIGEST


class TreatmentRefused(ValueError):
    """Name the treatment field that failed validation; definitions turns it into a run refusal."""


class TreatedArm(Protocol):
    built_in_tools: tuple[str, ...] | None
    mcp_servers: str


def parse_built_in_tools(all_fields: dict[str, object]) -> tuple[str, ...] | None:
    """Return the arm's built-in tool list, or None for the harness default.

    Args:
        all_fields: One decoded arm object.

    Returns:
        The tool names in file order, or None when the key is missing or null.

    Raises:
        TreatmentRefused: The value is not null or a nonempty list of distinct known names.
    """
    candidate = all_fields.get(BUILT_IN_TOOLS_KEY)
    if candidate is None:
        return None
    if not isinstance(candidate, list) or not candidate or not all(isinstance(each, str) for each in candidate):
        raise TreatmentRefused(f"{BUILT_IN_TOOLS_KEY} must be null or a nonempty list of tool names, got {candidate!r}")
    all_unknown = sorted(set(candidate) - ALL_KNOWN_BUILT_IN_TOOLS)
    if all_unknown:
        raise TreatmentRefused(
            f"{BUILT_IN_TOOLS_KEY} names unknown tools {all_unknown}; known: {sorted(ALL_KNOWN_BUILT_IN_TOOLS)}"
        )
    if len(set(candidate)) != len(candidate):
        raise TreatmentRefused(f"{BUILT_IN_TOOLS_KEY} lists a tool twice: {candidate!r}")
    return tuple(candidate)


def parse_mcp_servers(all_fields: dict[str, object]) -> str:
    """Return the arm's MCP server choice.

    Args:
        all_fields: One decoded arm object.

    Returns:
        ``default`` when the key is missing, else the stated choice.

    Raises:
        TreatmentRefused: The value is not ``default`` or ``none``.
    """
    candidate = all_fields.get(MCP_SERVERS_KEY, DEFAULT_MCP_SERVERS)
    if not isinstance(candidate, str) or candidate not in ALL_MCP_SERVER_CHOICES:
        raise TreatmentRefused(f"{MCP_SERVERS_KEY} must be one of {sorted(ALL_MCP_SERVER_CHOICES)}, got {candidate!r}")
    return candidate


def mcp_config_path(arm: TreatedArm, run_directory: Path, task_id: str, trial_id: str) -> Path | None:
    """Return the per-trial empty MCP config file an arm without MCP servers starts with.

    Args:
        arm: The arm being run.
        run_directory: The run directory outside the repository.
        task_id: The task id.
        trial_id: The trial id.

    Returns:
        ``<run_directory>/<arm>+<task_id>+<trial_id>.mcp-config.json``, or None when the arm keeps the default servers.
    """
    if arm.mcp_servers != NO_MCP_SERVERS:
        return None
    return run_directory / MCP_CONFIG_TEMPLATE.format(arm=arm.arm, task_id=task_id, trial_id=trial_id)


def treatment_words(all_built_in_tools: tuple[str, ...] | None, config_path: Path | None) -> list[str]:
    """Return the claude words of the treatment dimensions, empty for a default arm.

    Args:
        all_built_in_tools: The arm's tool list, or None.
        config_path: The trial's empty MCP config file, or None.

    Returns:
        ``--tools`` with the joined names when a list is set, then
        ``--mcp-config <path> --strict-mcp-config`` when a config path is set.
    """
    all_words: list[str] = []
    if all_built_in_tools is not None:
        all_words.extend([TOOLS_FLAG, TOOL_LIST_SEPARATOR.join(all_built_in_tools)])
    if config_path is not None:
        all_words.extend([MCP_CONFIG_FLAG, str(config_path), STRICT_MCP_CONFIG_FLAG])
    return all_words


def write_empty_mcp_config(config_path: Path | None) -> None:
    """Write the empty server map, LF only, when the trial has a config path.

    Args:
        config_path: The trial's empty MCP config file, or None.
    """
    if config_path is not None:
        config_path.write_bytes(EMPTY_MCP_CONFIG_BYTES)


def arm_digest(arm: object) -> str:
    """Return the 12-hex-digit digest of a resolved arm.

    Args:
        arm: A dataclass instance holding every arm field.

    Returns:
        The first 12 hex digits of SHA-256 over its sorted-key canonical JSON.
        ``ladder_step`` and ``reference_arm`` stay out of that JSON: the
        arm's ``-s<step>`` name already carries its step, the reference arm
        names a comparison and changes no launch, and each digest stays the
        one it had before either key existed, so records collected before
        they joined ``arms.json`` keep matching their arm.
    """
    all_arm_fields = dataclasses.asdict(arm)
    for each_key in ALL_ARM_KEYS_OUTSIDE_THE_DIGEST:
        all_arm_fields.pop(each_key, None)
    canonical_text = json.dumps(
        all_arm_fields, sort_keys=True, separators=ALL_CANONICAL_JSON_SEPARATORS, ensure_ascii=True
    )
    return hashlib.sha256(canonical_text.encode(TEXT_ENCODING)).hexdigest()[:ARM_DIGEST_LENGTH]
