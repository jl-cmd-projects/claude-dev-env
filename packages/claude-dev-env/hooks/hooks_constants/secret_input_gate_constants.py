"""Recognize the accepted direct Bitwarden write forms for each shell."""

import re

from hooks_constants.shell_command_evaluation_constants import ALL_POSIX_SHELLS

ALL_WINDOWS_SHELLS = ("pwsh", "powershell")
ALL_NATIVE_SHELL_TOOLS = ("Bash", "PowerShell")
ALL_GENERIC_SHELL_TOOLS = ("exec_command", "shell_command")
BWS_PROGRAM = r"bws(?:\.exe)?"
WINDOWS_ABSOLUTE_BWS = (
    r"""&[ \t]+(?P<quote>["'])(?:[A-Za-z]:[\\/]|\\\\|/)"""
    r"""(?:[^"'$\x60\r\n]*[\\/])?(?i:bws(?:\.exe)?)(?P=quote)"""
)
POWERSHELL_QUOTED_TEXT = r"""(?:"(?:[^"\x60\r\n]|\x60[^\r\n])*"|'[^'\r\n]*')"""
POWERSHELL_INDEX_ATOM = rf"""(?:[^\[\]"'\r\n]|{POWERSHELL_QUOTED_TEXT})"""
POWERSHELL_ASSIGNABLE = (
    r"(?:\[[\w.\[\], \t]+\]\s*)?"
    r"(?:\$(?:[\w:]+|\{[^{}\r\n]+\})|\[[\w.]+\]::\w+|\(\$[\w:]+\))"
    rf"(?:\.(?:[\w$]+|{POWERSHELL_QUOTED_TEXT}|\([^()\r\n]*\))"
    rf"|\[(?:{POWERSHELL_INDEX_ATOM}|\[(?:{POWERSHELL_INDEX_ATOM}|\[{POWERSHELL_INDEX_ATOM}*\])*\])*\])*"
)
BWS_ASSIGNMENT_PREFIX = re.compile(
    r"(?im)(^|[;|&({])\s*"
    rf"{POWERSHELL_ASSIGNABLE}(?:\s*,\s*{POWERSHELL_ASSIGNABLE})*"
    r"""\s*(?:[+*/%\-]|\?\?)?=\s*(?=[^\s;|&"']*\bbws\b)"""
)
ALL_MARKER_CODE_POINTS = range(0xE000, 0xF900)
POWERSHELL_CONTINUATION = re.compile(r"\x60\r?\n")
ALL_BWS_WRITE_OPERATIONS = (["secret", "create"], ["secret", "edit"])
ALL_BWS_HELP_OPTIONS = ("--help", "-h")
ALL_BWS_OPTIONS_WITH_ARGUMENTS = frozenset({
    "-c", "--color", "-o", "--output", "-t", "--access-token",
    "--profile", "--config-file", "--server-url",
})
QUIET_OUTPUT = r"(?:-o|--output)(?:[ \t]+|=)none"
WINDOWS_NATIVE_MODE_GUARD = (
    "if ($PSVersionTable.PSVersion -lt [version]'7.3') { exit 1 }; "
    r"Microsoft.PowerShell.Utility\Set-Variable PSNativeCommandArgumentPassing Standard -ErrorAction Stop 2>$null; "
)
DENY_REASON = (
    "Use a quoted variable for the Bitwarden write. "
    "For generic shell tools, select Bash or PowerShell explicitly. "
    f"For PowerShell, start the command with: {WINDOWS_NATIVE_MODE_GUARD}"
    "For create use --output none -- before the arguments. "
    "For edit bind --value= to the variable and use --output none. "
    "Discard error text. Report only status and size."
)


def _writer_pattern(program: str, expansion: str, error_sink: str) -> re.Pattern[str]:
    variable = rf'"{expansion}"'
    identifier = rf"(?:[\w.-]+|{variable})"
    bound = rf'(?:--value={variable}|"--value={expansion}")'
    writes = (
        rf"create {QUIET_OUTPUT} -- {identifier} {variable} {identifier}"
        rf"|edit {identifier} {bound} {QUIET_OUTPUT}"
        rf"|edit {QUIET_OUTPUT} {bound} {identifier}"
        rf"|edit {QUIET_OUTPUT} {identifier} {bound}"
        rf"|edit {identifier} {QUIET_OUTPUT} {bound}"
    )
    return re.compile(rf"(?:{program}) secret (?:{writes}) 2>[ \t]*{error_sink}")


POSIX_WRITER = _writer_pattern(BWS_PROGRAM, r"\$[A-Za-z_][A-Za-z_0-9]*", r"/dev/null")
WINDOWS_WRITER = _writer_pattern(
    rf"{re.escape(WINDOWS_NATIVE_MODE_GUARD)}(?:(?:&[ \t]+)?(?i:{BWS_PROGRAM})|{WINDOWS_ABSOLUTE_BWS})",
    r"\$(?:(?i:env):)?[A-Za-z_]\w*",
    r"(?i:\$null)",
)
WRITERS = dict.fromkeys(ALL_WINDOWS_SHELLS, WINDOWS_WRITER) | dict.fromkeys(ALL_POSIX_SHELLS, POSIX_WRITER)
