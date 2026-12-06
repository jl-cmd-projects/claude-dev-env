"""Run a command and copy each stdout line both to a live file and to this process's stdout, as it arrives.

::

    python relay.py <live file> codex exec --json ...
        codex prints a line   ->  the line lands in <live file> and on stdout at once
        codex exits N         ->  relay exits N

The account broker holds its child's stdout until the child ends. The launcher
puts this relay between the broker and ``codex``, so the live file grows while
the session runs and the launcher can count turns from it. Stdin and stderr
pass straight through, so the broker reads the same stream and the same error
lines it reads without the relay. The relay resolves the command on PATH, as
a shell would. It imports the standard library only, so it runs as a plain
script from any working folder.
"""

import logging
import shutil
import subprocess
import sys
from pathlib import Path

logger = logging.getLogger("harness_relay")


def relay(live_path: Path, all_command_words: list[str]) -> int:
    """Run the command and copy its stdout lines to the live file and to stdout.

    Args:
        live_path: The file that receives each line as it arrives.
        all_command_words: The command and its arguments.

    Returns:
        The command's exit code.
    """
    resolved_command = shutil.which(all_command_words[0]) or all_command_words[0]
    with live_path.open("wb") as live_file:
        child = subprocess.Popen(
            [resolved_command, *all_command_words[1:]], stdout=subprocess.PIPE
        )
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
    minimum_word_count = 3
    if len(sys.argv) < minimum_word_count:
        logging.basicConfig(format="%(name)s: %(message)s", stream=sys.stderr)
        logger.error("usage: relay.py <live file> <command> [arguments...]")
        return 2
    return relay(Path(sys.argv[1]), sys.argv[2:])


if __name__ == "__main__":
    sys.exit(main())
