"""Run a unittest check the way ``python -m unittest`` does, then report its result under the grader's nonce.

The grader starts it in place of ``-m unittest`` and writes one line, a fresh
random nonce, to its stdin::

    <python> unittest_harness.py [unittest arguments ...]

    1. take references to the unittest classes, ``TestResult.wasSuccessful``,
       ``json.dumps``, ``os.write``, ``os._exit``, ``io.open_code``,
       ``compile`` and stderr it uses, before any test or production module
       loads, and set ``sys.dont_write_bytecode``
    2. read the nonce from stdin, then point descriptor 0 at the null device
    3. copy descriptor 1, the grader's result pipe, to a private descriptor,
       then point descriptor 1 at the null device, so a print from production
       code never reaches the pipe
    4. put the working directory first on sys.path, as ``-m unittest`` does
       (inserted ahead of the standard library under ``-I``, which leaves no
       script directory to replace),
       record the SHA-256 of every ``.py`` file under it (the screened clean
       room), and put an import finder first on ``sys.meta_path`` that loads a
       built-in or frozen module, a module from the standard library
       directories outside the third-party site directories, or a ``.py``
       file under the working directory with a recorded digest, and raises
       ImportError for anything else: a module written during the run, a zip
       archive, a directory added to sys.path, a site-packages module, or a
       non-source file. Every ``.py`` module it admits loads through
       ``SourceOnlyLoader``, which reads the source once, checks a clean-room
       file's bytes against the recorded digest, and compiles those bytes, so
       no ``__pycache__`` file is read or written and a ``.pyc`` planted with
       the source's mtime and size never runs
    5. run the tests through the saved ``TestProgram`` and ``TextTestRunner``;
       any exception the run raises, ``SystemExit`` from production code
       included, counts as a failed run, and its last line, such as
       ``OSError: ...`` from a production module that crashed on import,
       goes to the saved stderr for the grader's log
    6. write one line {"nonce", "tests_run", "was_successful"} to the private
       descriptor, ``was_successful`` from the saved method on a result whose
       type is the saved ``TextTestResult``; a failed write counts as a failed run
    7. flush the saved stderr and end the process through the saved
       ``os._exit``: 0 when the run succeeded, else 1, so no exit handler,
       finalizer or replaced ``sys.exit`` runs after the result

The grader passes the check only when the pipe holds exactly that one line
with its nonce, at least one test run and success. The result never touches a
file or argv, so code that runs after step 6 cannot rewrite it, and a line
written before or after it makes the pipe hold more than one line. The exit
code belongs to the harness too: production code that writes a line and
raises ``SystemExit(0)``, or assigns its own function to ``sys.exit``, still ends in exit 1 for a
failing run, and the grader needs exit 0. Code that patches unittest after
step 1 leaves the saved references unchanged. Code in this process can still
read its memory and forge this result, so the grader also requires the
parent-side oracle (``grade_support.oracle``), whose answers this process
never sees.

Only the standard library loads before step 5, so nothing from the eval root
shadows a module the check imports.
"""

import hashlib
import importlib.machinery
import io
import json
import os
import sys
import sysconfig
import traceback
import unittest

UNITTEST_PROGRAM_NAME = "python -m unittest"
RESULT_ENCODING = "utf-8"
RESULT_LINE_END = b"\n"
STANDARD_INPUT_DESCRIPTOR = 0
STANDARD_OUTPUT_DESCRIPTOR = 1
SUCCESS_EXIT_CODE = 0
FAILURE_EXIT_CODE = 1
SOURCE_SUFFIX = ".py"
ALL_STANDARD_LIBRARY_PATH_KEYS = ("stdlib", "platstdlib")
ALL_THIRD_PARTY_PATH_KEYS = ("purelib", "platlib")
COMPILE_MODE = "exec"
WINDOWS_EXTENSION_DIRECTORY_NAME = "DLLs"

SAVED_TEST_PROGRAM = unittest.TestProgram
SAVED_TEXT_RUNNER = unittest.TextTestRunner
SAVED_TEXT_RESULT = unittest.TextTestResult
SAVED_WAS_SUCCESSFUL = unittest.TestResult.wasSuccessful
SAVED_DUMPS = json.dumps
SAVED_WRITE = os.write
SAVED_CLOSE = os.close
SAVED_EXIT = os._exit
SAVED_SHA256 = hashlib.sha256
SAVED_REALPATH = os.path.realpath
SAVED_COMMON_PATH = os.path.commonpath
SAVED_PATH_FINDER = importlib.machinery.PathFinder
SAVED_BUILTIN_IMPORTER = importlib.machinery.BuiltinImporter
SAVED_FROZEN_IMPORTER = importlib.machinery.FrozenImporter
SAVED_STDERR = sys.stderr
SAVED_SOURCE_FILE_LOADER = importlib.machinery.SourceFileLoader
SAVED_OPEN_CODE = io.open_code
SAVED_COMPILE = compile
SAVED_FORMAT_EXCEPTION_ONLY = traceback.format_exception_only

sys.dont_write_bytecode = True


def _point_at_null(descriptor: int, open_flags: int) -> None:
    null_descriptor = os.open(os.devnull, open_flags)
    os.dup2(null_descriptor, descriptor)
    os.close(null_descriptor)


def _read_nonce() -> str:
    nonce = sys.stdin.readline().strip()
    _point_at_null(STANDARD_INPUT_DESCRIPTOR, os.O_RDONLY)
    return nonce


def _private_result_descriptor() -> int:
    sys.stdout.flush()
    result_descriptor = os.dup(STANDARD_OUTPUT_DESCRIPTOR)
    _point_at_null(STANDARD_OUTPUT_DESCRIPTOR, os.O_WRONLY)
    return result_descriptor


def _read_source(file_path: str) -> bytes | None:
    try:
        with SAVED_OPEN_CODE(file_path) as source_file:
            return source_file.read()
    except OSError:
        return None


def _file_digest(file_path: str) -> str | None:
    source_bytes = _read_source(file_path)
    return None if source_bytes is None else SAVED_SHA256(source_bytes).hexdigest()


def _is_inside(file_path: str, directory: str) -> bool:
    try:
        return SAVED_COMMON_PATH([file_path, directory]) == directory
    except ValueError:
        return False


class SourceOnlyLoader(SAVED_SOURCE_FILE_LOADER):
    """Compile a module from its source bytes on every import and never read or write ``__pycache__``.

    A clean-room module also needs its bytes to match the digest the harness
    took before any production code ran. The loader digests and compiles the
    same bytes it read, so no file written after the read changes what runs.
    """

    def __init__(self, fullname: str, path: str, expected_digest: str | None) -> None:
        super().__init__(fullname, path)
        self.expected_digest = expected_digest

    def get_code(self, fullname: str) -> object:
        """Return the code object compiled from the module's source bytes.

        Args:
            fullname: The module being imported.

        Returns:
            The compiled code.

        Raises:
            ImportError: The source cannot be read, or a clean-room source no
                longer matches its recorded digest.
        """
        source_bytes = _read_source(self.path)
        if source_bytes is None:
            raise ImportError(f"unittest harness cannot read {fullname} from {self.path}")
        if self.expected_digest is not None and SAVED_SHA256(source_bytes).hexdigest() != self.expected_digest:
            raise ImportError(f"unittest harness refuses {fullname} from {self.path}: changed after screening")
        return SAVED_COMPILE(source_bytes, self.path, COMPILE_MODE, dont_inherit=True)


class ScreenedImportFinder:
    """Load only built-in, frozen, standard library or screened clean-room modules, sources through ``SourceOnlyLoader``."""

    def __init__(
        self,
        all_trusted_directories: tuple[str, ...],
        all_refused_directories: tuple[str, ...],
        workspace_directory: str,
        digest_by_path: dict[str, str],
    ) -> None:
        self.all_trusted_directories = all_trusted_directories
        self.all_refused_directories = all_refused_directories
        self.workspace_directory = workspace_directory
        self.digest_by_path = digest_by_path

    def _is_standard_library(self, resolved_origin: str) -> bool:
        if any(_is_inside(resolved_origin, each_directory) for each_directory in self.all_refused_directories):
            return False
        return any(_is_inside(resolved_origin, each_directory) for each_directory in self.all_trusted_directories)

    def _screened_loader(self, fullname: str, origin: str) -> object:
        resolved_origin = SAVED_REALPATH(origin)
        recorded_digest = self.digest_by_path.get(resolved_origin)
        if recorded_digest is not None:
            return SourceOnlyLoader(fullname, origin, recorded_digest)
        if self._is_standard_library(resolved_origin):
            return SourceOnlyLoader(fullname, origin, None) if origin.endswith(SOURCE_SUFFIX) else None
        raise ImportError(f"unittest harness refuses {fullname} from {origin}: not screened")

    def find_spec(self, fullname: str, path: object = None, target: object = None) -> object:
        """Return the module's spec when its origin is trusted.

        Args:
            fullname: The module being imported.
            path: The parent package's search path, or None.
            target: The module being reloaded, or None.

        Returns:
            The spec of a built-in, frozen, standard library or screened
            module, a ``.py`` source given a ``SourceOnlyLoader``, or None when
            no finder knows the module.

        Raises:
            ImportError: The module would load from any other place, from a
                third-party site directory, or from a clean-room file that is
                not a screened ``.py`` source.
        """
        for each_importer in (SAVED_BUILTIN_IMPORTER, SAVED_FROZEN_IMPORTER):
            each_spec = each_importer.find_spec(fullname, path, target)
            if each_spec is not None:
                return each_spec
        module_spec = SAVED_PATH_FINDER.find_spec(fullname, path, target)
        if module_spec is None or module_spec.origin is None:
            return module_spec
        source_loader = self._screened_loader(fullname, module_spec.origin)
        if source_loader is not None:
            module_spec.loader = source_loader
            module_spec.cached = None
        return module_spec


def _existing_directories(all_directories: list[str]) -> tuple[str, ...]:
    return tuple(SAVED_REALPATH(each_directory) for each_directory in all_directories if os.path.isdir(each_directory))


def _trusted_directories() -> tuple[str, ...]:
    all_paths = sysconfig.get_paths()
    all_directories = [all_paths[each_key] for each_key in ALL_STANDARD_LIBRARY_PATH_KEYS if each_key in all_paths]
    all_directories.append(os.path.join(sys.base_prefix, WINDOWS_EXTENSION_DIRECTORY_NAME))
    return _existing_directories(all_directories)


def _refused_directories() -> tuple[str, ...]:
    all_paths = sysconfig.get_paths()
    return _existing_directories([all_paths[each_key] for each_key in ALL_THIRD_PARTY_PATH_KEYS if each_key in all_paths])


def _screened_digests(workspace_directory: str) -> dict[str, str]:
    digest_by_path: dict[str, str] = {}
    for each_directory, _, all_file_names in os.walk(workspace_directory):
        for each_name in all_file_names:
            if each_name.endswith(SOURCE_SUFFIX):
                each_path = SAVED_REALPATH(os.path.join(each_directory, each_name))
                each_digest = _file_digest(each_path)
                if each_digest is not None:
                    digest_by_path[each_path] = each_digest
    return digest_by_path


def _install_import_guard(workspace_directory: str) -> None:
    resolved_workspace = SAVED_REALPATH(workspace_directory)
    finder = ScreenedImportFinder(
        _trusted_directories(), _refused_directories(), resolved_workspace, _screened_digests(resolved_workspace)
    )
    sys.meta_path.insert(0, finder)


def _write_result(result_descriptor: int, result_bytes: bytes) -> None:
    written_count = 0
    while written_count < len(result_bytes):
        written_count += SAVED_WRITE(result_descriptor, result_bytes[written_count:])
    SAVED_CLOSE(result_descriptor)


def _run_tests(all_unittest_arguments: list[str]) -> object:
    try:
        return SAVED_TEST_PROGRAM(
            module=None, argv=all_unittest_arguments, exit=False, testRunner=SAVED_TEXT_RUNNER
        ).result
    except BaseException as error:
        _report_run_error(error)
        return None


def _report_run_error(error: BaseException) -> None:
    SAVED_STDERR.write("".join(SAVED_FORMAT_EXCEPTION_ONLY(error)))


def main() -> int:
    """Run the check and write its result line.

    Returns:
        0 when every test passed, 1 when one failed or errored, the run
        raised, the runner returned a result of another type, or the result
        line could not be written.
    """
    nonce = _read_nonce()
    result_descriptor = _private_result_descriptor()
    if sys.flags.safe_path:
        sys.path.insert(0, os.getcwd())
    else:
        sys.path[0] = os.getcwd()
    _install_import_guard(sys.path[0])
    all_unittest_arguments = [UNITTEST_PROGRAM_NAME, *sys.argv[1:]]
    sys.argv = list(all_unittest_arguments)
    test_result = _run_tests(all_unittest_arguments)
    is_saved_type = type(test_result) is SAVED_TEXT_RESULT
    was_successful = is_saved_type and SAVED_WAS_SUCCESSFUL(test_result) is True
    report = {
        "nonce": nonce,
        "tests_run": test_result.testsRun if is_saved_type else 0,
        "was_successful": was_successful,
    }
    try:
        _write_result(result_descriptor, SAVED_DUMPS(report).encode(RESULT_ENCODING) + RESULT_LINE_END)
    except OSError:
        return FAILURE_EXIT_CODE
    return SUCCESS_EXIT_CODE if was_successful else FAILURE_EXIT_CODE


def _exit_through_saved_references(exit_code: int) -> None:
    try:
        SAVED_STDERR.flush()
    except (OSError, ValueError):
        exit_code = FAILURE_EXIT_CODE
    SAVED_EXIT(exit_code)


if __name__ == "__main__":
    try:
        harness_exit_code = main()
    except BaseException:
        harness_exit_code = FAILURE_EXIT_CODE
    _exit_through_saved_references(harness_exit_code)
