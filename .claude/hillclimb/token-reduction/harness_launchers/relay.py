"""Run a command and copy each stdout line both to a live file and to this process's stdout, as it arrives.

::

    python relay.py <live file> [--freeze-codex-marketplaces] codex exec --json ...
        relay starts              ->  <live file>.home holds the Codex home it runs under,
                                      <live file>.pid holds the relay's process id
        --freeze-codex-marketplaces  ->  codex starts with the marketplace overrides of that
                                      home before exec (harness_launchers.codex.frozen_codex_command)
        codex prints a line       ->  the line lands in <live file> as printed, and on
                                      stdout at once with non-ASCII characters escaped
        codex exits N             ->  relay exits N
        codex cannot start        ->  relay exits 127

The account broker holds its child's stdout until the child ends. The launcher
puts this relay between the broker and ``codex``, so the live file grows while
the session runs and the launcher can count turns from it. The broker sets
the Codex home variable for each attempt and writes its report only when the child
ends. So the relay records that home beside the live file, and a trial the
launcher stops still names the home that holds its rollout.

A retry on another account starts the relay again. It appends to the live
file, so the byte offsets the launcher has read stay valid. Stdin and stderr
pass straight through. Stdout carries the same events in ASCII, so the broker's
console code page cannot stop it or corrupt the stream.

The relay resolves the command on PATH, as a shell would. A ``.cmd`` or
``.bat`` command runs through cmd.exe, which reads ``& | < > ^ % ! "`` itself,
so the relay refuses such a command when an argument holds one, as the broker
does. Run as a plain script, it puts the eval root on its own import path to read
``harness_launchers/config/constants.py``, and with ``--freeze-codex-marketplaces``
to load ``harness_launchers.codex`` and the eval packages it imports. That path
change stays inside the relay process, so ``codex`` and the commands it runs
never see it.
"""

import importlib
import json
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


def ascii_line(line_bytes: bytes) -> bytes:
    """Return one stream line with every character outside ASCII escaped.

    ::

        a JSON line whose text holds an em dash  ->  the same event, the dash written as a u2014 escape
        a line that is not JSON                  ->  the same text, each other character backslash-escaped

    The broker decodes its child's output and writes it again through its own
    stdout, which uses the console code page on Windows. A character outside
    that code page stops the broker, and a character inside it reaches the
    stream as a byte that is not UTF-8. ASCII passes through either way. A JSON
    line keeps its meaning, because JSON reads the escape as the same character.

    Args:
        line_bytes: One line as the command printed it.

    Returns:
        The line in ASCII with its line ending kept.
    """
    constants = _constants()
    line_text = line_bytes.decode(constants.TEXT_ENCODING, constants.DECODE_ERROR_HANDLER)
    line_body = line_text.rstrip("\r\n")
    line_ending = line_text[len(line_body) :]
    try:
        escaped_body = json.dumps(json.loads(line_body), ensure_ascii=True)
    except ValueError:
        escaped_body = line_body.encode("ascii", "backslashreplace").decode("ascii")
    return (escaped_body + line_ending).encode("ascii")


def relay(live_path: Path, all_command_words: list[str], should_freeze_marketplaces: bool = False) -> int:
    """Run the command and copy its stdout lines to the live file and to stdout.

    Args:
        live_path: The file that receives each line as it arrives.
        all_command_words: The command and its arguments.
        should_freeze_marketplaces: Add the marketplace overrides of the Codex home this
            process runs under before the command's ``exec`` word
            (``harness_launchers.codex.frozen_codex_command``).

    Returns:
        The command's exit code; 127 when it cannot start or cmd.exe would misread its arguments.
    """
    constants = _constants()
    start_failed_exit_code = int(constants.RELAY_START_FAILED_EXIT_CODE)
    pid_record_path(live_path).write_text(str(os.getpid()), encoding="utf-8")
    home_record_path(live_path).write_text(os.environ.get(constants.CODEX_HOME_VARIABLE, ""), encoding="utf-8")
    if should_freeze_marketplaces:
        codex_launcher = importlib.import_module("harness_launchers.codex")
        all_command_words = codex_launcher.frozen_codex_command(
            all_command_words, codex_launcher.default_codex_home()
        )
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
            sys.stdout.buffer.write(ascii_line(each_line))
            sys.stdout.buffer.flush()
        return child.wait()


def main() -> int:
    """Run the command line: the live file, an optional ``--freeze-codex-marketplaces``, then the command words.

    Returns:
        The command's exit code, or 2 when the words are missing.
    """
    logging.basicConfig(format="%(name)s: %(message)s", stream=sys.stderr)
    constants = _constants()
    all_words = sys.argv[1:]
    all_words_after_live_file = all_words[1:]
    should_freeze_marketplaces = all_words_after_live_file[:1] == [constants.RELAY_FREEZE_MARKETPLACES_FLAG]
    if should_freeze_marketplaces:
        del all_words[1]
    if len(all_words) < constants.RELAY_MINIMUM_WORD_COUNT - 1:
        logger.error("usage: relay.py <live file> [%s] <command> [arguments...]", constants.RELAY_FREEZE_MARKETPLACES_FLAG)
        return int(constants.RELAY_USAGE_EXIT_CODE)
    return relay(Path(all_words[0]), all_words[1:], should_freeze_marketplaces)


if __name__ == "__main__":
    sys.exit(main())
