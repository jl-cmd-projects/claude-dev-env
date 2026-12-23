"""Behavioral tests for the artifact template pointer's path."""

from hooks_constants import artifact_template_pointer_constants


def test_template_path_names_the_packaged_template_file() -> None:
    assert artifact_template_pointer_constants.ARTIFACT_TEMPLATE_PATH.is_file()
    assert artifact_template_pointer_constants.ARTIFACT_TEMPLATE_PATH.parent.joinpath("README.md").is_file()


def test_html_plan_readme_path_names_the_packaged_readme_and_house_stylesheet() -> None:
    assert artifact_template_pointer_constants.HTML_PLAN_TEMPLATE_README_PATH.is_file()
    assert artifact_template_pointer_constants.HTML_PLAN_TEMPLATE_README_PATH.parent.joinpath("house.css").is_file()


def test_every_exported_name_resolves_to_a_module_attribute() -> None:
    all_missing_names = [
        each_name
        for each_name in artifact_template_pointer_constants.__all__
        if not hasattr(artifact_template_pointer_constants, each_name)
    ]

    assert all_missing_names == []


def test_every_template_path_sits_under_the_package_root() -> None:
    package_root = artifact_template_pointer_constants.PACKAGE_ROOT_DIRECTORY

    assert (package_root / "hooks" / "hooks_constants").is_dir()
    for each_path in (
        artifact_template_pointer_constants.ARTIFACT_TEMPLATE_PATH,
        artifact_template_pointer_constants.HTML_PLAN_TEMPLATE_README_PATH,
    ):
        assert each_path.relative_to(package_root).parts[:2] == ("docs", "templates")
