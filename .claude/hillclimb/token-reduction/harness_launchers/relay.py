"""Run a command and copy each stdout line both to a live file and to this process's stdout, as it arrives.

::

    python relay.py <live file> codex exec --json ...
        relay starts              ->  <live file>.home holds the CODEX_HOME it runs under,
                                      <live file>.pid holds the relay's process id
        codex prints a line       ->  the line lands in <live file> and on stdout at once
        codex exits N             ->  relay exits N
        codex cannot start        ->  relay exits 127

The account broker holds its child's stdout until the child ends. The launcher
puts this relay between the broker and ``codex``, so the live file grows while
the session runs and the launcher can count turns from it. The broker sets
``CODEX_HOME`` for each attempt and writes its report only when the child
ends. So the relay records that home beside the live file, and a trial the
launcher stops still names the home that holds its rollout.

A retry on another account starts the relay again. It appends to the live
file, so the byte offsets the launcher has read stay valid. Stdin and stderr
pass straight through, so the broker reads the same stream and error lines.

The relay resolves the command on PATH, as a shell would. A ``.cmd`` or
``.bat`` command runs through cmd.exe, which reads ``& | < > ^ % ! "`` itself,
so the relay refuses such a command when an argument holds one, as the broker
does. Run as a plain script, it puts the eval root on its own import path to read
``harness_launchers/config/constants.py``. That path change stays inside the
relay process, so ``codex`` and the commands it runs never see it.
"""

import importlib
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType

logger = logging.getLogger("harness_relay")


def _constants() -> ModuleType:
    eval_root = str(Path(__file__).resolve().parents[1])
    if eval_root not in sys.path:
        sys.path.insert(0, eval_root)
    return importlib.import_module("harness_launchers.config.constants")


def home_record_path(live_path: Path) -> Path:
    """Return the file beside the live file that records the Codex home the relay runs under.

    Args:
        live_path: The live file.

    Returns:
        ``<live file>.home``.
    """
    return live_path.with_name(live_path.name + _constants().RELAY_HOME_SUFFIX)


def pid_record_path(live_path: Path) -> Path:
    """Return the file beside the live file that records the relay's own process id.

    The broker starts the relay in a process group of its own on Linux and
    macOS, so the launcher ends that group by this id when it stops a trial.

    Args:
        live_path: The live file.

    Returns:
        ``<live file>.pid``.
    """
    return live_path.with_name(live_path.name + _constants().RELAY_PID_SUFFIX)


def batch_argument_refusal(resolved_command: str, all_arguments: list[str]) -> str | None:
    """Return why cmd.exe would misread the arguments of a batch-file command, or None.

    ::

        codex.cmd  ["--cd", "C:/R&D"]   ->  "argument 2 holds '&' ..."
        codex.cmd  ["--cd", "C:/w"]     ->  None
        codex.exe  ["--cd", "C:/R&D"]   ->  None

    Args:
        resolved_command: The resolved command path.
        all_arguments: The arguments after the command.

    Returns:
        A reason naming the first argument that holds a cmd.exe metacharacter,
        or None when the command is no batch file or no argument holds one.
    """
    constants = _constants()
    all_metacharacters = constants.CMD_METACHARACTERS
    if not resolved_command.lower().endswith(constants.ALL_BATCH_FILE_SUFFIXES):
        return None
    for each_position, each_argument in enumerate(all_arguments, start=1):
        for each_character in all_metacharacters:
            if each_character in each_argument:
                return f"argument {each_position} holds {each_character!r}, which cmd.exe reads in a batch-file command"
    return None


def relay(live_path: Path, all_command_words: list[str]) -> int:
    """Run the command and copy its stdout lines to the live file and to stdout.

    Args:
        live_path: The file that receives each line as it arrives.
        all_command_words: The command and its arguments.

    Returns:
        The command's exit code; 127 when it cannot start or cmd.exe would misread its arguments.
    """
    constants = _constants()
    start_failed_exit_code = int(constants.RELAY_START_FAILED_EXIT_CODE)
    pid_record_path(live_path).write_text(str(os.getpid()), encoding="utf-8")
    home_record_path(live_path).write_text(os.environ.get(constants.CODEX_HOME_VARIABLE, ""), encoding="utf-8")
    resolved_command = shutil.which(all_command_words[0]) or all_command_words[0]
    refusal = batch_argument_refusal(resolved_command, all_command_words[1:])
    if refusal is not None:
        logger.error("relay refused to start %s: %s", all_command_words[0], refusal)
        return start_failed_exit_code
    with live_path.open("ab") as live_file:
        try:
            child = subprocess.Popen([resolved_command, *all_command_words[1:]], stdout=subprocess.PIPE)
        except OSError as error:
            logger.error("relay could not start %s: %s", all_command_words[0], error)
            return start_failed_exit_code
        if child.stdout is None:
            child.kill()
            return child.wait()
        for each_line in child.stdout:
            live_file.write(each_line)
            live_file.flush()
            sys.stdout.buffer.write(each_line)
            sys.stdout.buffer.flush()
        return child.wait()


def main() -> int:
    """Run the command line: the live file, then the command words.

    Returns:
        The command's exit code, or 2 when the words are missing.
    """
    logging.basicConfig(format="%(name)s: %(message)s", stream=sys.stderr)
    constants = _constants()
    if len(sys.argv) < constants.RELAY_MINIMUM_WORD_COUNT:
        logger.error("usage: relay.py <live file> <command> [arguments...]")
        return int(constants.RELAY_USAGE_EXIT_CODE)
    return relay(Path(sys.argv[1]), sys.argv[2:])


if __name__ == "__main__":
    sys.exit(main())
