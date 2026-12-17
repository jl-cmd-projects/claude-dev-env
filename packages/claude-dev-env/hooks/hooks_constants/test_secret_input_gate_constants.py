"""Check the literal executable path and variable expansion accepted by shell."""

from hooks_constants.secret_input_gate_constants import POSIX_WRITER, WINDOWS_NATIVE_MODE_GUARD, WINDOWS_WRITER


def test_should_match_project_lookup_for_the_selected_shell() -> None:
    create = 'bws secret create -o none -- name "$SYNTHETIC" '
    assert POSIX_WRITER.fullmatch(create + '"$PROJECT" 2>/dev/null')
    assert not POSIX_WRITER.fullmatch(create + '"$env:PROJECT" 2>/dev/null')
    assert WINDOWS_WRITER.fullmatch(WINDOWS_NATIVE_MODE_GUARD + create + '"$env:PROJECT" 2>$null')


def test_should_reject_a_powershell_executable_with_embedded_expansion() -> None:
    edit = ' secret edit id --value="$SYNTHETIC" -o none 2>$null'
    assert WINDOWS_WRITER.fullmatch(WINDOWS_NATIVE_MODE_GUARD + r'& "C:\Program Files\Bitwarden\bws.exe"' + edit)
    assert not WINDOWS_WRITER.fullmatch(WINDOWS_NATIVE_MODE_GUARD + r'& "C:\$TOOL_ROOT\bws.exe"' + edit)
