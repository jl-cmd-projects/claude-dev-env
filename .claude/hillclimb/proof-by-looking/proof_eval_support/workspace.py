"""Build one case's workspace: its fixture files plus the rules file of the arm."""

import subprocess
import tempfile
from collections.abc import Mapping
from pathlib import Path

from proof_eval_support.config.constants import (
    AGENTS_FILE_NAME,
    AGENTS_SOURCE_PATH,
    CLAUDE_FILE_NAME,
    CLAUDE_FILE_TEXT,
    FIXTURE_ROOT,
    GIT_EXECUTABLE,
    GIT_OPTION_FLAG,
    HOOKS_DISABLED_OPTION,
    REPOSITORY_ROOT,
    WORKSPACE_PREFIX,
)
from session_eval_support.config.constants import (
    ALL_GIT_INIT_COMMANDS,
    PYTHON_CACHE_DIRECTORY_NAME,
)
from session_eval_support.session import remove_workspace


def agents_bytes(variant_by_field: Mapping[str, str]) -> bytes:
    """Return the global rules file one arm gives its sessions.

    ::

        {"ref": "8aa9fcce6"}                              -> the file at that commit
        {"path": "packages/claude-dev-env/AGENTS.md"}     -> the file in the working tree

    Args:
        variant_by_field: The arm's entry in the state file, with ``ref`` or ``path``.

    Returns:
        The file's bytes.

    Raises:
        subprocess.CalledProcessError: The ref has no such file.
    """
    if "ref" in variant_by_field:
        return subprocess.run(
            (GIT_EXECUTABLE, "show", f"{variant_by_field['ref']}:{AGENTS_SOURCE_PATH}"),
            cwd=REPOSITORY_ROOT,
            check=True,
            capture_output=True,
        ).stdout
    return (REPOSITORY_ROOT / variant_by_field["path"]).read_bytes()


def workspace_files(case_id: str, agents_file_bytes: bytes) -> dict[str, bytes]:
    """Return every file a case's workspace holds, keyed by workspace path.

    ::

        workspace_files("c03", b"rules") -> {"notes.txt": b"...", "AGENTS.md": b"rules", "CLAUDE.md": b"@AGENTS.md\\n"}

    Args:
        case_id: The case whose fixture folder to copy.
        agents_file_bytes: The arm's global rules file.

    Returns:
        The fixture files, AGENTS.md with the arm's rules, and a CLAUDE.md that
        imports it, the way the home CLAUDE.md imports the global file.
    """
    fixture_directory = FIXTURE_ROOT / case_id
    bytes_by_path = {
        each_path.relative_to(fixture_directory).as_posix(): each_path.read_bytes()
        for each_path in sorted(fixture_directory.rglob("*"))
        if each_path.is_file() and PYTHON_CACHE_DIRECTORY_NAME not in each_path.parts
    }
    bytes_by_path[AGENTS_FILE_NAME] = agents_file_bytes
    bytes_by_path[CLAUDE_FILE_NAME] = CLAUDE_FILE_TEXT.encode("utf-8")
    return bytes_by_path


def prepare_workspace(bytes_by_path: Mapping[str, bytes]) -> Path:
    """Write the files into a new temporary git workspace on branch main.

    Args:
        bytes_by_path: Each workspace path mapped to its bytes.

    Returns:
        The workspace directory.

    Raises:
        OSError: A write failed; the directory is removed first.
        subprocess.CalledProcessError: A git step failed; the directory is
            removed first.
    """
    workspace = Path(tempfile.mkdtemp(prefix=WORKSPACE_PREFIX))
    try:
        for each_path, each_bytes in bytes_by_path.items():
            target_path = workspace / each_path
            target_path.parent.mkdir(parents=True, exist_ok=True)
            target_path.write_bytes(each_bytes)
        for each_command in ALL_GIT_INIT_COMMANDS:
            subprocess.run(
                (each_command[0], GIT_OPTION_FLAG, HOOKS_DISABLED_OPTION, *each_command[1:]),
                cwd=workspace,
                check=True,
                capture_output=True,
            )
    except (OSError, subprocess.CalledProcessError):
        remove_workspace(workspace)
        raise
    return workspace
