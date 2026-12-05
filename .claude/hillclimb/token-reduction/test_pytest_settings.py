"""Check that the eval root is its own pytest rootdir and collects with the repository settings."""

from __future__ import annotations

import configparser
from pathlib import Path

import pytest

EVAL_ROOT = Path(__file__).resolve().parent
REPOSITORY_ROOT = EVAL_ROOT.parents[2]
ALL_COLLECTION_KEYS = ("python_files", "python_classes", "python_functions")


def _pytest_section(ini_path: Path) -> configparser.SectionProxy:
    parser = configparser.ConfigParser()
    parser.read(ini_path, encoding="utf-8")
    return parser["pytest"]


def test_eval_root_ini_makes_the_eval_root_the_rootdir(pytestconfig: pytest.Config) -> None:
    assert Path(pytestconfig.rootpath) == EVAL_ROOT
    assert Path(str(pytestconfig.inipath)) == EVAL_ROOT / "pytest.ini"


@pytest.mark.parametrize("setting_key", ALL_COLLECTION_KEYS)
def test_eval_root_ini_collects_with_the_repository_settings(setting_key: str) -> None:
    eval_settings = _pytest_section(EVAL_ROOT / "pytest.ini")
    repository_settings = _pytest_section(REPOSITORY_ROOT / "pytest.ini")
    assert eval_settings[setting_key].split() == repository_settings[setting_key].split()


def test_eval_root_ini_keeps_the_repository_import_mode() -> None:
    assert "--import-mode=importlib" in _pytest_section(REPOSITORY_ROOT / "pytest.ini")["addopts"].split()
    assert "--import-mode=importlib" in _pytest_section(EVAL_ROOT / "pytest.ini")["addopts"].split()
