"""Put this flow on the import path and give tests a symbolic link maker that skips where the host refuses links."""

import os
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

flow_directory = Path(__file__).resolve().parent

if str(flow_directory) not in sys.path:
    sys.path.insert(0, str(flow_directory))


def _symlink_or_skip(link_path: Path, target_path: Path, is_directory: bool = False) -> None:
    try:
        os.symlink(target_path, link_path, target_is_directory=is_directory)
    except OSError:
        pytest.skip("this host cannot create a symbolic link")


@pytest.fixture
def make_symlink() -> Callable[..., None]:
    """Return a function that links ``link_path`` to ``target_path``, or skips the test.

    The test skips only when ``os.symlink`` raises ``OSError``, as it does on
    Windows without Developer Mode or administrator rights.
    """
    return _symlink_or_skip
