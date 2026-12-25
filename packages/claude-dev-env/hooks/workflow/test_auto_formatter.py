"""Tests for the auto_formatter hook.

Exercises the real hook against real ruff inside a real git repository. A
brand-new (untracked) Python file carrying an unused import is fixed in
place, while the same file arriving through the Edit tool is left untouched
so the fix stays scoped to newly created files.

The sandbox is rooted under the user's home directory via ``tempfile.mkdtemp``
rather than the OS temp directory, matching the sibling workflow-hook tests.
"""

import functools
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Generator
from pathlib import Path
from types import ModuleType

import pytest

from hooks_constants.windows_filesystem import force_rmtree

HOOK_SCRIPT_PATH = os.path.join(os.path.dirname(__file__), "auto_formatter.py")
HOOKS_DIRECTORY_PATH = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POST_TOOL_USE_DISPATCHER_PATH = os.path.join(
    HOOKS_DIRECTORY_PATH, "validation", "post_tool_use_dispatcher.py"
)
PLUGIN_ROOT_PATH = os.path.dirname(HOOKS_DIRECTORY_PATH)
HOOKS_JSON_PATH = os.path.join(HOOKS_DIRECTORY_PATH, "hooks.json")
POST_TOOL_USE_DISPATCHER_COMMAND_FRAGMENT = "validation/post_tool_use_dispatcher.py"
UNUSED_IMPORT_SOURCE = "import os\n\n\nVALUE = 1\n"
HOOK_RUN_TIMEOUT_SECONDS = 60
WINDOWS_NO_WINDOW_FLAG = 0x08000000
EXPECTED_HIDDEN_WINDOW_FLAGS = WINDOWS_NO_WINDOW_FLAG if sys.platform == "win32" else 0


def build_fixture_git_environment() -> dict[str, str]:
    return {
        each_name: each_value
        for each_name, each_value in os.environ.items()
        if not each_name.upper().startswith("GIT_")
    }


def build_dispatcher_payload(tool_name: str, file_path: Path) -> str:
    return json.dumps({"tool_name": tool_name, "tool_input": {"file_path": str(file_path)}})


@functools.lru_cache(maxsize=1)
def _get_sandbox_parent_directory() -> str:
    return tempfile.mkdtemp(prefix="pytest_auto_formatter_", dir=str(Path.home()))


@pytest.fixture(scope="session", autouse=True)
def _cleanup_sandbox_parent_directory() -> Generator[None]:
    yield
    if _get_sandbox_parent_directory.cache_info().currsize:
        force_rmtree(_get_sandbox_parent_directory())
        _get_sandbox_parent_directory.cache_clear()


@pytest.fixture
def git_repository() -> Generator[Path]:
    repository_path = Path(tempfile.mkdtemp(dir=_get_sandbox_parent_directory()))
    subprocess.run(
        ["git", "init"],
        cwd=repository_path,
        capture_output=True,
        check=True,
        env=build_fixture_git_environment(),
    )
    yield repository_path
    force_rmtree(str(repository_path))


def _run_hook(
    tool_name: str, file_path: Path, session_directory: Path | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, HOOK_SCRIPT_PATH],
        input=build_dispatcher_payload(tool_name, file_path),
        capture_output=True,
        text=True,
        timeout=HOOK_RUN_TIMEOUT_SECONDS,
        check=False,
        cwd=session_directory,
        env=build_fixture_git_environment(),
    )


def _run_post_tool_use_dispatcher(
    tool_name: str, file_path: Path, environment: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, POST_TOOL_USE_DISPATCHER_PATH, PLUGIN_ROOT_PATH],
        input=build_dispatcher_payload(tool_name, file_path),
        capture_output=True,
        text=True,
        check=False,
        timeout=HOOK_RUN_TIMEOUT_SECONDS,
        env=environment,
    )


class TestRuffFixOnNewFiles:
    def should_remove_unused_import_from_new_untracked_python_file(
        self, git_repository: Path
    ) -> None:
        new_file = git_repository / "brand_new.py"
        new_file.write_text(UNUSED_IMPORT_SOURCE, encoding="utf-8")

        completed_hook = _run_hook("Write", new_file)

        assert completed_hook.returncode == 0
        assert "import os" not in new_file.read_text(encoding="utf-8")

    def should_leave_file_arriving_through_edit_untouched(self, git_repository: Path) -> None:
        edited_file = git_repository / "edited.py"
        edited_file.write_text(UNUSED_IMPORT_SOURCE, encoding="utf-8")

        completed_hook = _run_hook("Edit", edited_file)

        assert completed_hook.returncode == 0
        assert "import os" in edited_file.read_text(encoding="utf-8")

    def should_leave_tracked_python_file_arriving_through_write_untouched(
        self, git_repository: Path
    ) -> None:
        tracked_file = git_repository / "tracked.py"
        tracked_file.write_text(UNUSED_IMPORT_SOURCE, encoding="utf-8")
        subprocess.run(
            ["git", "add", "tracked.py"],
            cwd=git_repository,
            capture_output=True,
            check=True,
            env=build_fixture_git_environment(),
        )

        completed_hook = _run_hook("Write", tracked_file)

        assert completed_hook.returncode == 0
        assert "import os" in tracked_file.read_text(encoding="utf-8")


def test_write_outside_any_repository_keeps_the_file_as_written(git_repository: Path) -> None:
    scratch_file = Path(tempfile.mkdtemp(dir=git_repository.parent)) / "scratch.py"
    scratch_file.write_text(UNUSED_IMPORT_SOURCE, encoding="utf-8")

    completed_hook = _run_hook("Write", scratch_file)

    assert completed_hook.returncode == 0
    assert scratch_file.read_text(encoding="utf-8") == UNUSED_IMPORT_SOURCE


def test_changed_file_is_reported_to_the_agent(git_repository: Path) -> None:
    new_file = git_repository / "reported.py"
    new_file.write_text(UNUSED_IMPORT_SOURCE, encoding="utf-8")

    completed_hook = _run_hook("Write", new_file)

    hook_output = json.loads(completed_hook.stdout)["hookSpecificOutput"]
    assert hook_output["hookEventName"] == "PostToolUse"
    assert str(new_file) in hook_output["additionalContext"]


def test_file_the_formatter_leaves_alone_adds_no_note(git_repository: Path) -> None:
    clean_file = git_repository / "clean.py"
    clean_file.write_text("VALUE = 1\n", encoding="utf-8")

    assert _run_hook("Write", clean_file).stdout == ""


@pytest.mark.parametrize("session_folder", [".", "web"])
@pytest.mark.parametrize("config_folder", [".", "web", "web/source"])
def test_prettier_runs_from_the_project_that_holds_the_ignore_file(
    git_repository: Path, session_folder: str, config_folder: str
) -> None:
    project_folder = git_repository / "web"
    source_file = project_folder / "source" / "module.ts"
    source_file.parent.mkdir(parents=True)
    source_file.write_text("const a = 1\n", encoding="utf-8")
    (project_folder / ".prettierignore").write_text("generated/\n", encoding="utf-8")
    (project_folder / "package.json").write_text("{}", encoding="utf-8")
    (git_repository / config_folder / ".prettierrc").write_text("{}", encoding="utf-8")
    bin_folder = project_folder / "node_modules" / ".bin"
    bin_folder.mkdir(parents=True)
    project_prettier = bin_folder / "prettier"
    project_prettier.write_text('#!/bin/sh\npwd -P > "$2"\n', encoding="utf-8")
    project_prettier.chmod(0o755)
    if os.name == "nt":
        (bin_folder / "prettier.cmd").write_text('@echo off\r\ncd > "%~2"\r\n', encoding="utf-8")

    _run_hook("Write", source_file, session_directory=git_repository / session_folder)

    assert source_file.read_text(encoding="utf-8").strip() == str(project_folder.resolve())


@pytest.mark.parametrize(
    ("config_folder", "expected_folder"),
    [("..", "."), (".", "."), ("web", "web")],
)
def test_prettier_folder_without_an_ignore_file_stays_inside_the_repository(
    git_repository: Path, config_folder: str, expected_folder: str
) -> None:
    source_file = git_repository / "web" / "source" / "module.ts"
    source_file.parent.mkdir(parents=True)
    config_file = git_repository / config_folder / ".prettierrc"
    config_file.write_text("{}", encoding="utf-8")

    try:
        chosen_folder = _load_auto_formatter_module().prettier_working_directory(str(source_file))
    finally:
        config_file.unlink()

    assert chosen_folder == (git_repository / expected_folder).resolve()


def test_tracked_write_leaves_unused_import_in_place(git_repository: Path) -> None:
    tracked_file = git_repository / "tracked_module.py"
    tracked_file.write_text(UNUSED_IMPORT_SOURCE, encoding="utf-8")
    subprocess.run(
        ["git", "add", "tracked_module.py"],
        cwd=git_repository,
        capture_output=True,
        check=True,
        env=build_fixture_git_environment(),
    )

    completed_hook = _run_hook("Write", tracked_file)

    assert completed_hook.returncode == 0
    assert "import os" in tracked_file.read_text(encoding="utf-8")


def _load_auto_formatter_module() -> ModuleType:
    module_spec = importlib.util.spec_from_file_location("auto_formatter", HOOK_SCRIPT_PATH)
    assert module_spec is not None and module_spec.loader is not None
    auto_formatter_module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(auto_formatter_module)
    return auto_formatter_module


def test_successful_format_does_not_access_notifications(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    formatter = _load_auto_formatter_module()
    all_touched_names: list[str] = []

    class RecordingNotificationModule(ModuleType):
        def __getattr__(self, attribute_name: str) -> object:
            if not attribute_name.startswith("__"):
                all_touched_names.append(attribute_name)
            return lambda *_arguments, **_options: False

    monkeypatch.setitem(sys.modules, "notification_utils", RecordingNotificationModule("notification_utils"))

    def report_formatter_success(
        command: list[str], _file_path: str, _timeout_seconds: int, **_options: object
    ) -> tuple[subprocess.CompletedProcess[str], bool]:
        return subprocess.CompletedProcess(command, 0, "", ""), False

    monkeypatch.setattr(formatter, "_run_command", report_formatter_success)

    formatter.run_eligible_formatter("formatted_module.py")
    formatter._run_prettier("formatted_module.js")

    assert all_touched_names == []


def test_formatter_eligibility_requires_write_tool_and_untracked_source(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    auto_formatter_module = _load_auto_formatter_module()
    source_file = tmp_path / "new_module.py"
    monkeypatch.setattr(auto_formatter_module, "is_untracked_in_git", lambda _: True)

    assert auto_formatter_module.is_formatter_eligible("Write", str(source_file))
    assert not auto_formatter_module.is_formatter_eligible("Bash", str(source_file))


def test_formatter_eligibility_protects_hook_tree(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    auto_formatter_module = _load_auto_formatter_module()
    hooks_directory = tmp_path / "hooks"
    protected_file = hooks_directory / "generated.py"
    monkeypatch.setattr(
        auto_formatter_module,
        "HOOKS_DIR",
        f"{hooks_directory}{os.sep}",
    )

    assert auto_formatter_module.is_protected_path(str(protected_file))


def test_formatter_eligibility_protects_symlinked_hook_tree(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    auto_formatter_module = _load_auto_formatter_module()
    hooks_directory = tmp_path / "hooks"
    hooks_directory.mkdir()
    outside_file = tmp_path / "outside.py"
    outside_file.write_text(UNUSED_IMPORT_SOURCE, encoding="utf-8")
    symlinked_file = hooks_directory / "linked.py"
    try:
        symlinked_file.symlink_to(outside_file)
    except (OSError, NotImplementedError):
        return
    monkeypatch.setattr(
        auto_formatter_module,
        "HOOKS_DIR",
        f"{hooks_directory}{os.sep}",
    )
    monkeypatch.setattr(auto_formatter_module, "is_untracked_in_git", lambda _: True)

    assert auto_formatter_module.is_formatter_eligible("Write", str(symlinked_file)) is False


def test_formatter_eligibility_protects_symlink_target_inside_hook_tree(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    auto_formatter_module = _load_auto_formatter_module()
    hooks_directory = tmp_path / "hooks"
    hooks_directory.mkdir()
    protected_file = hooks_directory / "protected.py"
    protected_file.write_text(UNUSED_IMPORT_SOURCE, encoding="utf-8")
    symlinked_file = tmp_path / "linked.py"
    try:
        symlinked_file.symlink_to(protected_file)
    except (OSError, NotImplementedError):
        return
    monkeypatch.setattr(
        auto_formatter_module,
        "HOOKS_DIR",
        f"{hooks_directory}{os.sep}",
    )
    monkeypatch.setattr(auto_formatter_module, "is_untracked_in_git", lambda _: True)

    assert auto_formatter_module.is_formatter_eligible("Write", str(symlinked_file)) is False


def test_formatter_diagnostic_stays_on_stderr(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    auto_formatter_module = _load_auto_formatter_module()

    def return_formatter_failure(
        command: list[str], **_options: object
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            command,
            3,
            "formatter stdout",
            "formatter stderr",
        )

    monkeypatch.setattr(subprocess, "run", return_formatter_failure)
    auto_formatter_module.run_eligible_formatter("broken.py")

    captured_output = capsys.readouterr()
    assert "formatter stdout" in captured_output.err
    assert "formatter stderr" in captured_output.err
    assert captured_output.out == ""


def test_prettier_command_uses_windows_npx_and_resolved_file_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    auto_formatter_module = _load_auto_formatter_module()
    candidate_file = tmp_path / "linked_module.js"
    captured_commands: list[list[str]] = []

    def capture_formatter_command(
        command: list[str], _file_path: str, _timeout_seconds: int, **_options: object
    ) -> tuple[subprocess.CompletedProcess[str], bool]:
        captured_commands.append(command)
        return subprocess.CompletedProcess(command, 0, "", ""), False

    monkeypatch.setattr(auto_formatter_module, "_run_command", capture_formatter_command)

    auto_formatter_module._run_prettier(str(candidate_file))

    assert captured_commands == [
        [
            auto_formatter_module.NPX_EXECUTABLE,
            "--yes",
            "prettier",
            "--write",
            os.path.realpath(candidate_file),
        ]
    ]


def test_tracked_write_ignores_redirected_git_dir(
    git_repository: Path,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    tracked_file = git_repository / "redirected_git_dir.py"
    tracked_file.write_text(UNUSED_IMPORT_SOURCE, encoding="utf-8")
    subprocess.run(
        ["git", "add", "redirected_git_dir.py"],
        cwd=git_repository,
        capture_output=True,
        check=True,
        env=build_fixture_git_environment(),
    )
    redirected_repository = tmp_path / "redirected_repository"
    redirected_repository.mkdir()
    subprocess.run(
        ["git", "init"],
        cwd=redirected_repository,
        capture_output=True,
        check=True,
        env=build_fixture_git_environment(),
    )
    monkeypatch.setenv("GIT_DIR", str(redirected_repository / ".git"))

    completed_hook = _run_hook("Write", tracked_file)

    assert completed_hook.returncode == 0
    assert "import os" in tracked_file.read_text(encoding="utf-8")


def test_dispatcher_preserves_redirected_git_dir_until_formatter_hook(
    git_repository: Path,
    tmp_path: Path,
) -> None:
    tracked_file = git_repository / "dispatcher_redirected_git_dir.py"
    tracked_file.write_text(UNUSED_IMPORT_SOURCE, encoding="utf-8")
    subprocess.run(
        ["git", "add", "dispatcher_redirected_git_dir.py"],
        cwd=git_repository,
        capture_output=True,
        check=True,
        env=build_fixture_git_environment(),
    )
    redirected_repository = tmp_path / "dispatcher_redirected_repository"
    redirected_repository.mkdir()
    subprocess.run(
        ["git", "init"],
        cwd=redirected_repository,
        capture_output=True,
        check=True,
        env=build_fixture_git_environment(),
    )
    dispatcher_environment = os.environ.copy()
    dispatcher_environment["GIT_DIR"] = str(redirected_repository / ".git")

    completed_dispatcher = _run_post_tool_use_dispatcher(
        "Write", tracked_file, dispatcher_environment
    )

    assert completed_dispatcher.returncode == 0
    assert "import os" in tracked_file.read_text(encoding="utf-8")


def test_dispatcher_run_uses_hook_timeout(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    captured_options: dict[str, object] = {}

    def capture_dispatcher_run(
        command: list[str], **options: object
    ) -> subprocess.CompletedProcess[str]:
        captured_options.update(options)
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(subprocess, "run", capture_dispatcher_run)

    _run_post_tool_use_dispatcher("Write", tmp_path / "module.py", {})

    assert captured_options["timeout"] == HOOK_RUN_TIMEOUT_SECONDS


def test_python_formatting_preserves_crlf_line_endings(git_repository: Path) -> None:
    source_file = git_repository / "crlf_module.py"
    source_file.write_bytes(b"x=1\r\ny  =  2\r\n")

    completed_hook = _run_hook("Write", source_file)

    assert completed_hook.returncode == 0
    formatted_source = source_file.read_bytes()
    assert b"\r\n" in formatted_source
    assert b"\n" not in formatted_source.replace(b"\r\n", b"")


def _registered_auto_formatter_timeout() -> int:
    with open(HOOKS_JSON_PATH, encoding="utf-8") as hooks_file:
        hooks_configuration = json.load(hooks_file)
    for each_event in hooks_configuration["hooks"].values():
        for each_matcher in each_event:
            for each_hook in each_matcher["hooks"]:
                if POST_TOOL_USE_DISPATCHER_COMMAND_FRAGMENT in each_hook.get("command", ""):
                    return int(each_hook["timeout"])
    raise AssertionError(
        "post_tool_use_dispatcher (which hosts auto_formatter) is not registered in hooks.json"
    )


class TestPythonFormatTimeoutBudget:
    def should_keep_both_sequential_python_subprocesses_under_the_harness_budget(self) -> None:
        auto_formatter_module = _load_auto_formatter_module()
        budgeted_total = auto_formatter_module.budgeted_python_format_seconds()

        assert budgeted_total < _registered_auto_formatter_timeout()


def _record_creation_flags(
    auto_formatter_module: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> dict[str, object]:
    all_recorded_keyword_arguments: dict[str, object] = {}

    def _record(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        del args
        all_recorded_keyword_arguments.update(kwargs)
        return subprocess.CompletedProcess([], 1, stdout="", stderr="")

    monkeypatch.setattr(auto_formatter_module.subprocess, "run", _record)
    return all_recorded_keyword_arguments


def test_untracked_probe_should_start_without_a_console_window(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    auto_formatter_module = _load_auto_formatter_module()
    all_recorded_keyword_arguments = _record_creation_flags(auto_formatter_module, monkeypatch)

    assert auto_formatter_module.is_untracked_in_git(str(tmp_path / "module.py")) is True
    assert all_recorded_keyword_arguments["creationflags"] == EXPECTED_HIDDEN_WINDOW_FLAGS


def test_formatter_command_should_start_without_a_console_window(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    auto_formatter_module = _load_auto_formatter_module()
    all_recorded_keyword_arguments = _record_creation_flags(auto_formatter_module, monkeypatch)

    auto_formatter_module._run_command(
        ["ruff", "format"], str(tmp_path / "module.py"), HOOK_RUN_TIMEOUT_SECONDS
    )

    assert all_recorded_keyword_arguments["creationflags"] == EXPECTED_HIDDEN_WINDOW_FLAGS
