"""Behavioral tests for gh_artifact_upload.py using a stubbed GitHub CLI."""

from __future__ import annotations

import io
import json
import runpy
import shutil
import subprocess
import sys
import time
import types
from pathlib import Path

import pytest
from PIL import Image

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import gh_artifact_upload as mod

_DOWNLOAD_ROOT = "https://github.com/owner/repo/releases/download"

_OTHER_UPLOAD_ASSET = {
    "name": "20260707_140233_contact_sheet.png",
    "url": (
        "https://github.com/owner/repo/releases/download/artifacts/"
        "20260707_140233_contact_sheet.png"
    ),
    "createdAt": "2026-07-07T14:02:33Z",
}


def _picture_bytes(picture_format: str, frame_count: int = 1) -> bytes:
    picture_file = io.BytesIO()
    first_frame, *later_frames = [
        Image.effect_noise((64, 64), 80) for _ in range(frame_count)
    ]
    first_frame.save(
        picture_file,
        format=picture_format,
        save_all=bool(later_frames),
        append_images=later_frames,
    )
    return picture_file.getvalue()


_PNG_PICTURE = _picture_bytes("PNG")
_WEBP_PICTURE = _picture_bytes("WEBP")
_ZIP_BYTES = b"PK\x03\x04 a renamed zip"

_REAL_WHICH = shutil.which
_REAL_RUN = subprocess.run


@pytest.fixture(autouse=True)
def oxipng_on_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda _name: "oxipng")


def _make_gh_stub(
    recorded_calls: list[list[str]],
    view_return_code: int,
    all_readback_assets: list[dict[str, str]] | None = None,
) -> object:
    def readback_assets() -> list[dict[str, str]]:
        if all_readback_assets is not None:
            return all_readback_assets
        all_uploaded_names = [
            Path(each_call[4]).name
            for each_call in recorded_calls
            if "upload" in each_call
        ]
        return [
            {"name": each_name, "url": f"{_DOWNLOAD_ROOT}/artifacts/{each_name}"}
            for each_name in all_uploaded_names
        ]

    def fake_run(
        all_command_arguments: list[str],
        **_keyword_arguments: object,
    ) -> types.SimpleNamespace:
        recorded_calls.append(all_command_arguments)
        is_release_view = "view" in all_command_arguments
        is_asset_read_back = is_release_view and "assets" in all_command_arguments
        is_created = any("create" in each_call for each_call in recorded_calls)
        if is_asset_read_back and (view_return_code == 0 or is_created):
            return types.SimpleNamespace(
                returncode=0,
                stdout=json.dumps({"assets": readback_assets()}),
                stderr="",
            )
        return_code = view_return_code if is_release_view else 0
        return types.SimpleNamespace(returncode=return_code, stdout="", stderr="")

    return fake_run


def test_timestamped_asset_name_prefixes_basename() -> None:
    asset_name = mod.timestamped_asset_name(r"C:\stage\contact_sheet.png")
    assert asset_name.endswith("_contact_sheet.png")
    assert len(asset_name) > len("_contact_sheet.png")


@pytest.mark.parametrize(
    "source_path",
    [
        r"C:\stage\nested\contact_sheet.png",
        "/stage/nested/contact_sheet.png",
        "C:/stage/nested/contact_sheet.png",
    ],
)
def test_timestamped_asset_name_should_keep_only_the_basename_for_either_slash(
    source_path: str,
) -> None:
    asset_name = mod.timestamped_asset_name(source_path)
    date_part, time_part, fraction_part, basename = asset_name.split("_", 3)
    assert date_part.isdigit()
    assert time_part.isdigit()
    assert fraction_part.isdigit()
    assert basename == "contact_sheet.png"


def test_upload_artifact_returns_the_readback_url(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source_file = tmp_path / "contact_sheet.png"
    source_file.write_bytes(_PNG_PICTURE)
    recorded_calls: list[list[str]] = []
    monkeypatch.setattr(
        subprocess, "run", _make_gh_stub(recorded_calls, view_return_code=0)
    )

    asset_url = mod.upload_artifact(str(source_file), "owner/repo")

    upload_call = next(call for call in recorded_calls if "upload" in call)
    assert asset_url == f"{_DOWNLOAD_ROOT}/artifacts/{Path(upload_call[4]).name}"
    assert any("assets" in call for call in recorded_calls)


def test_upload_artifact_prints_the_sanitized_url_github_serves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source_file = tmp_path / "My Report (v2)...png"
    source_file.write_bytes(_PNG_PICTURE)
    monkeypatch.setattr(subprocess, "run", _make_gh_stub([], view_return_code=0))

    asset_url = mod.upload_artifact(str(source_file), "owner/repo")

    assert asset_url.endswith("_My.Report.v2.png")


@pytest.mark.parametrize(
    "all_readback_assets",
    [[], [_OTHER_UPLOAD_ASSET]],
    ids=["empty", "only-another-upload"],
)
def test_upload_artifact_raises_when_asset_missing_on_readback(
    all_readback_assets: list[dict[str, str]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source_file = tmp_path / "out.png"
    source_file.write_bytes(_PNG_PICTURE)
    monkeypatch.setattr(
        subprocess,
        "run",
        _make_gh_stub([], view_return_code=0, all_readback_assets=all_readback_assets),
    )

    with pytest.raises(mod.ArtifactUploadError, match="found 0"):
        mod.upload_artifact(str(source_file), "owner/repo")


def test_upload_artifact_uploads_to_tag_without_clobber(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source_file = tmp_path / "out.png"
    source_file.write_bytes(_PNG_PICTURE)
    recorded_calls: list[list[str]] = []
    monkeypatch.setattr(
        subprocess, "run", _make_gh_stub(recorded_calls, view_return_code=0)
    )

    mod.upload_artifact(str(source_file), "owner/repo")

    upload_call = next(call for call in recorded_calls if "upload" in call)
    assert "artifacts" in upload_call
    assert "--clobber" not in upload_call


def test_upload_artifact_creates_release_when_absent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source_file = tmp_path / "out.png"
    source_file.write_bytes(_PNG_PICTURE)
    recorded_calls: list[list[str]] = []
    monkeypatch.setattr(
        subprocess, "run", _make_gh_stub(recorded_calls, view_return_code=1)
    )

    mod.upload_artifact(str(source_file), "owner/repo")

    assert any("create" in call for call in recorded_calls)


def test_artifacts_release_exists_true_when_view_succeeds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(subprocess, "run", _make_gh_stub([], view_return_code=0))
    assert mod.artifacts_release_exists("owner/repo") is True


def test_artifacts_release_exists_false_when_view_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(subprocess, "run", _make_gh_stub([], view_return_code=1))
    assert mod.artifacts_release_exists("owner/repo") is False


def test_ensure_artifacts_release_skips_create_when_present(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorded_calls: list[list[str]] = []
    monkeypatch.setattr(
        subprocess, "run", _make_gh_stub(recorded_calls, view_return_code=0)
    )
    mod.ensure_artifacts_release("owner/repo")
    assert not any("create" in call for call in recorded_calls)


def test_upload_artifact_missing_file_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(subprocess, "run", _make_gh_stub([], view_return_code=0))
    with pytest.raises(mod.ArtifactUploadError):
        mod.upload_artifact("does_not_exist_9f3a.png", "owner/repo")


def test_upload_artifact_sends_the_oxipng_shrunk_png(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    image_module = pytest.importorskip("PIL.Image")
    if _REAL_WHICH("oxipng") is None:
        pytest.skip("oxipng is not on PATH")
    monkeypatch.setattr(shutil, "which", _REAL_WHICH)
    source_file = tmp_path / "contact_sheet.png"
    image_module.new("RGB", (64, 64), (200, 40, 40)).save(
        source_file, format="PNG", compress_level=0
    )
    source_bytes = source_file.read_bytes()
    all_uploaded_sizes: list[int] = []
    gh_stub = _make_gh_stub([], view_return_code=0)

    def gh_stub_beside_live_oxipng(
        all_command_arguments: list[str], **keyword_arguments: object
    ) -> object:
        if all_command_arguments[0] != "gh":
            return _REAL_RUN(all_command_arguments, **keyword_arguments)
        if "upload" in all_command_arguments:
            staged_path = Path(all_command_arguments[4])
            all_uploaded_sizes.append(staged_path.stat().st_size)
            with image_module.open(staged_path) as uploaded:
                assert uploaded.convert("RGB").tobytes() == bytes((200, 40, 40)) * 4096
        return gh_stub(all_command_arguments, **keyword_arguments)

    monkeypatch.setattr(subprocess, "run", gh_stub_beside_live_oxipng)

    mod.upload_artifact(str(source_file), "owner/repo")

    assert all_uploaded_sizes and all_uploaded_sizes[0] < len(source_bytes)
    assert source_file.read_bytes() == source_bytes


def test_upload_artifact_refuses_a_png_when_oxipng_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source_file = tmp_path / "out.png"
    source_file.write_bytes(_PNG_PICTURE)
    recorded_calls: list[list[str]] = []
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    monkeypatch.setattr(subprocess, "run", _make_gh_stub(recorded_calls, view_return_code=0))

    with pytest.raises(mod.ArtifactUploadError, match="oxipng"):
        mod.upload_artifact(str(source_file), "owner/repo")

    assert not any("upload" in call for call in recorded_calls)


def test_optimize_png_losslessly_leaves_other_formats_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source_file = tmp_path / "trace.zip"
    source_file.write_bytes(b"PK archive")
    recorded_calls: list[list[str]] = []
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    monkeypatch.setattr(subprocess, "run", _make_gh_stub(recorded_calls, view_return_code=0))

    mod.optimize_png_losslessly(source_file)

    assert source_file.read_bytes() == b"PK archive"
    assert recorded_calls == []


def _assert_refused_before_github(
    source_file: Path, message_pattern: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded_calls: list[list[str]] = []
    monkeypatch.setattr(
        subprocess, "run", _make_gh_stub(recorded_calls, view_return_code=0)
    )

    with pytest.raises(mod.ArtifactUploadError, match=message_pattern):
        mod.upload_artifact(str(source_file), "owner/repo")

    assert recorded_calls == []


@pytest.mark.parametrize(
    ("file_name", "content"),
    [
        ("kit.zip", _PNG_PICTURE),
        ("theme.stp", _PNG_PICTURE),
        ("log.txt", _PNG_PICTURE),
        ("clip.mp4", _PNG_PICTURE),
        ("kit", _PNG_PICTURE),
        ("sheet.png.zip", _PNG_PICTURE),
        ("kit.png", _ZIP_BYTES),
        ("sound.webp", b"RIFF\n\x00\x00\x00WAVE"),
        ("empty.jpg", b""),
        ("photo.png", _picture_bytes("JPEG")),
        ("cut.png", _PNG_PICTURE[: len(_PNG_PICTURE) // 2]),
        ("cut.jpg", _picture_bytes("JPEG")[:1000]),
        ("cut.gif", _picture_bytes("GIF")[:1000]),
        ("cut.webp", _WEBP_PICTURE[: len(_WEBP_PICTURE) // 2]),
        ("cut_animation.gif", _picture_bytes("GIF", frame_count=3)[:-2000] + b";"),
        ("no_end.png", _PNG_PICTURE[:-12]),
        ("no_end.jpg", _picture_bytes("JPEG")[:-2]),
        ("no_end.gif", _picture_bytes("GIF")[:-1]),
        ("no_end.webp", _WEBP_PICTURE[:-1]),
        ("no_length.png", _PNG_PICTURE[:-12] + _PNG_PICTURE[-8:]),
        ("extra.png", _PNG_PICTURE + _ZIP_BYTES),
        ("extra.jpg", _picture_bytes("JPEG") + _ZIP_BYTES),
        ("extra.gif", _picture_bytes("GIF") + _ZIP_BYTES),
        ("extra.webp", _WEBP_PICTURE + _ZIP_BYTES),
        ("header.webp", _WEBP_PICTURE[:12]),
    ],
    ids=lambda case_part: case_part if isinstance(case_part, str) else "content",
)
def test_upload_artifact_refuses_a_working_file_before_contacting_github(
    file_name: str, content: bytes, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source_file = tmp_path / file_name
    source_file.write_bytes(content)

    _assert_refused_before_github(source_file, "Google Drive", monkeypatch)


def test_stage_small_picture_should_name_a_picture_it_cannot_read(
    tmp_path: Path,
) -> None:
    with pytest.raises(mod.ArtifactUploadError, match="could not read .*gone.png"):
        mod.stage_small_picture(tmp_path / "gone.png", tmp_path / "staged")


def test_stage_small_picture_should_refuse_cleanly_wherever_a_gif_is_cut(
    tmp_path: Path,
) -> None:
    source_file = tmp_path / "cut.gif"
    all_frames = [Image.linear_gradient("L").rotate(each) for each in (0, 90, 180)]
    all_frames[0].resize((16, 16)).save(
        source_file,
        save_all=True,
        append_images=[each.resize((16, 16)) for each in all_frames[1:]],
    )
    whole_picture = source_file.read_bytes()
    refused_count = 0
    for each_length in range(len(whole_picture)):
        source_file.write_bytes(whole_picture[:each_length])
        try:
            mod.stage_small_picture(source_file, tmp_path / "staged")
        except mod.ArtifactUploadError:
            refused_count += 1

    assert refused_count == len(whole_picture)


def test_upload_artifact_names_pillow_when_it_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source_file = tmp_path / "out.png"
    source_file.write_bytes(_PNG_PICTURE)
    monkeypatch.setitem(sys.modules, "PIL", None)

    script_without_pillow = runpy.run_path(mod.__file__)

    with pytest.raises(
        script_without_pillow["ArtifactUploadError"], match="pip install Pillow"
    ):
        script_without_pillow["stage_small_picture"](source_file, tmp_path / "staged")


def test_upload_artifact_refuses_a_picture_over_the_size_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source_file = tmp_path / "wall.png"
    source_file.write_bytes(_PNG_PICTURE.ljust(10_000_001, b"0"))

    _assert_refused_before_github(
        source_file, "over the 10,000,000 byte limit", monkeypatch
    )


@pytest.mark.parametrize(
    ("file_name", "picture_format"),
    [
        ("a.png", "PNG"),
        ("a.JPG", "JPEG"),
        ("a.jpeg", "JPEG"),
        ("a.gif", "GIF"),
        ("a.webp", "WEBP"),
    ],
)
def test_upload_artifact_takes_a_picture_at_the_size_limit(
    file_name: str, picture_format: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source_file = tmp_path / file_name
    picture = _picture_bytes(picture_format)
    source_file.write_bytes(picture)
    monkeypatch.setattr(mod, "MAXIMUM_PICTURE_BYTES", len(picture))
    monkeypatch.setattr(subprocess, "run", _make_gh_stub([], view_return_code=0))

    asset_url = mod.upload_artifact(str(source_file), "owner/repo")

    assert asset_url.endswith(f"_{file_name}")


def test_upload_artifact_uploads_staged_bytes_when_source_changes_mid_flight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source_file = tmp_path / "shot.webp"
    validated_bytes = _WEBP_PICTURE
    source_file.write_bytes(validated_bytes)
    all_uploaded_bytes: list[bytes] = []

    asset_name = "20260707_140233_000000_shot.webp"

    def fake_run(
        all_command_arguments: list[str], **_keyword_arguments: object
    ) -> types.SimpleNamespace:
        action = all_command_arguments[2]
        if action == "view" and not all_uploaded_bytes:
            source_file.write_bytes(b"PK\x03\x04" + b"x" * 100)
            return types.SimpleNamespace(
                returncode=0, stdout=json.dumps({"assets": []}), stderr=""
            )
        if action == "upload":
            staged_path = Path(all_command_arguments[4])
            all_uploaded_bytes.append(staged_path.read_bytes())
            return types.SimpleNamespace(returncode=0, stdout="", stderr="")
        return types.SimpleNamespace(
            returncode=0,
            stdout=json.dumps(
                {
                    "assets": [
                        {
                            "name": asset_name,
                            "url": f"{_DOWNLOAD_ROOT}/artifacts/{asset_name}",
                        }
                    ]
                }
            ),
            stderr="",
        )

    monkeypatch.setattr(mod, "timestamped_asset_name", lambda _path: asset_name)
    monkeypatch.setattr(subprocess, "run", fake_run)

    mod.upload_artifact(str(source_file), "owner/repo")

    assert all_uploaded_bytes == [validated_bytes]


def _stub_releases(
    monkeypatch: pytest.MonkeyPatch,
    file_count_by_tag: dict[str, int],
    rival_tag: str = "",
    is_upload_refused: bool = False,
) -> None:
    all_uploaded_assets: list[dict[str, str]] = []

    def fake_run(
        all_command_arguments: list[str], **_keyword_arguments: object
    ) -> types.SimpleNamespace:
        action, tag = all_command_arguments[2:4]
        is_done = tag in file_count_by_tag
        if action == "create":
            is_done = tag != rival_tag
            file_count_by_tag[tag] = 0
        elif action == "upload":
            is_done = not is_upload_refused
            asset_name = Path(all_command_arguments[4]).name
            asset_url = f"{_DOWNLOAD_ROOT}/{tag}/{asset_name}"
            all_uploaded_assets.append({"name": asset_name, "url": asset_url})
        all_earlier_assets = [_OTHER_UPLOAD_ASSET] * file_count_by_tag.get(tag, 0)
        return types.SimpleNamespace(
            returncode=0 if is_done else 1,
            stdout=json.dumps({"assets": all_earlier_assets + all_uploaded_assets}),
            stderr="" if is_done else "HTTP 422: Validation Failed",
        )

    monkeypatch.setattr(subprocess, "run", fake_run)


@pytest.mark.parametrize(
    ("file_count_by_tag", "rival_tag", "expected_tag"),
    [
        ({"artifacts": 899}, "", "artifacts"),
        ({"artifacts": 900, "artifacts-2": 5}, "", "artifacts-2"),
        ({"artifacts": 1000, "artifacts-2": 900}, "", "artifacts-3"),
        ({"artifacts": 1000}, "artifacts-2", "artifacts-2"),
    ],
    ids=["room", "first-full", "first-and-second-full", "lost-create"],
)
def test_upload_artifact_lands_on_the_first_release_with_room(
    file_count_by_tag: dict[str, int],
    rival_tag: str,
    expected_tag: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source_file = tmp_path / "out.webp"
    source_file.write_bytes(_WEBP_PICTURE)
    _stub_releases(monkeypatch, dict(file_count_by_tag), rival_tag)

    asset_url = mod.upload_artifact(str(source_file), "owner/repo")

    assert asset_url.split("/")[-2] == expected_tag


def test_upload_artifact_raises_when_a_release_with_room_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source_file = tmp_path / "out.webp"
    source_file.write_bytes(_WEBP_PICTURE)
    _stub_releases(monkeypatch, {"artifacts": 5}, is_upload_refused=True)

    with pytest.raises(mod.ArtifactUploadError, match="422"):
        mod.upload_artifact(str(source_file), "owner/repo")


def test_names_that_sanitize_alike_stay_distinct_within_one_second() -> None:
    first_name = mod.timestamped_asset_name("stage/a b.png")
    time.sleep(0.001)
    second_name = mod.timestamped_asset_name("stage/a.b.png")
    assert first_name != second_name
