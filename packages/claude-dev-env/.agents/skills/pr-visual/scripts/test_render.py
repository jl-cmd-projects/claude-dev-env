"""Exercise numerical provenance, evidence boundaries, and portable rendering."""
import copy
import json
import shutil
import sys
from pathlib import Path

import pytest

SCRIPTS_DIRECTORY = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIRECTORY))
from metrics import MetricRunFatal, prepare_chart
from render import RenderRunFatal, _source_evidence, prepare, render, require_own_card_content

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
FORMATS = ("flow", "bar", "line", "scatter")
EXPECTED_Y = [12, 20, 17]
INVALID_VALUES = (True, None, "12", float("nan"), float("inf"))


@pytest.mark.parametrize("kind", FORMATS)
def test_render_source_backed_format(kind: str, tmp_path: Path) -> None:
    """Every format retains immutable evidence and interactive detail data."""
    scene = prepare(FIXTURES / f"{kind}.scene.json")
    artifact_path = tmp_path / "visual.html"
    render([scene], artifact_path)
    assert "__SCENES__" not in artifact_path.read_text()
    assert scene["nodes"][0]["sources"][0]["url"].endswith("/metrics.json#L4-L5")
    if kind != "flow":
        assert [each_node["values"]["y"] for each_node in scene["nodes"]] == EXPECTED_Y


@pytest.mark.parametrize("value", INVALID_VALUES)
def test_chart_rejects_nonnumeric_measurements(value: object, tmp_path: Path) -> None:
    """Missing and nonnumeric observations cannot become plotted values."""
    scene = json.loads((FIXTURES / "bar.scene.json").read_text())
    (tmp_path / "head").mkdir()
    (tmp_path / "head/metrics.json").write_text(json.dumps({"samples": [{"duration_ms": value}]}))
    with pytest.raises(MetricRunFatal):
        prepare_chart(scene, tmp_path / "snapshot.json")


def test_missing_pointer_fails_instead_of_zero() -> None:
    """A missing observation cannot imply a zero measurement."""
    scene = prepare(FIXTURES / "bar.scene.json")
    scene["nodes"][0]["metrics"]["y"]["pointer"] = "/missing"
    with pytest.raises(MetricRunFatal):
        prepare_chart(scene, FIXTURES / "snapshot.json")


@pytest.mark.parametrize("source", [{"path": "../../outside", "line": 1}, {"path": "metrics.json", "line": 0}, {"path": "metrics.json", "line": 1, "side": "other"}])
def test_source_boundary_rejects_invalid_references(source: dict) -> None:
    """Evidence must remain inside a captured side and a valid line range."""
    snapshot = json.loads((FIXTURES / "snapshot.json").read_text())
    with pytest.raises(RenderRunFatal):
        _source_evidence(source, snapshot, FIXTURES / "snapshot.json")


def test_links_only_is_private_and_does_not_mutate_scene(tmp_path: Path) -> None:
    """Hosted output drops payload excerpts without modifying the prepared scene."""
    scene = prepare(FIXTURES / "flow.scene.json")
    original = copy.deepcopy(scene)
    artifact_path = tmp_path / "visual.html"
    render([scene], artifact_path, is_links_only=True)
    payload = artifact_path.read_text().split("data-scenes>", 1)[1].split("</script>", 1)[0]
    public = json.loads(payload)[0]
    assert "summary" not in public
    assert all("excerpt" not in each_source for each_node in public["nodes"] for each_source in each_node["sources"])
    assert scene == original


def test_embedded_text_cannot_close_script(tmp_path: Path) -> None:
    """Captured prose remains data even when it contains HTML closing tags."""
    scene = prepare(FIXTURES / "flow.scene.json")
    scene["summary"] = "</script><script>window.untrusted=1</script>"
    artifact_path = tmp_path / "visual.html"
    render([scene], artifact_path)
    assert scene["summary"] not in artifact_path.read_text()


def test_tracker_scene_links_each_record_to_its_issue_or_pull_request(tmp_path: Path) -> None:
    """Tracker evidence opens the issue or pull request a captured record came from."""
    scene = prepare(FIXTURES / "tracker.scene.json")
    render([scene], tmp_path / "visual.html")
    all_links = [each_source["url"] for each_node in scene["nodes"] for each_source in each_node["sources"]]
    assert all_links == ["https://github.com/example/project/issues/1", "https://github.com/example/project/issues/2", "https://github.com/example/project/pull/3", "https://github.com/example/project/issues/1"]
    assert scene["pr"]["kind"] == "issue"
    assert scene["pr"]["changed_files"] == 3


def test_tracker_scene_rejects_evidence_outside_captured_records(tmp_path: Path) -> None:
    """A tracker source must name a captured issue, pull request, or the tracker tree."""
    tracker_copy = tmp_path / "tracker"
    shutil.copytree(FIXTURES / "tracker", tracker_copy)
    (tracker_copy / "head/notes.txt").write_text("synthetic\n")
    snapshot = json.loads((tracker_copy / "snapshot.json").read_text())
    with pytest.raises(RenderRunFatal, match="Tracker evidence"):
        _source_evidence({"path": "notes.txt", "line": 1}, snapshot, tracker_copy / "snapshot.json")


def test_tracker_scene_places_every_card_in_its_state_lane(tmp_path: Path) -> None:
    """Each card lands once in the lane for its state, under its epic, with its issue link."""
    scene = prepare(FIXTURES / "tracker.scene.json")
    render([scene], tmp_path / "visual.html", is_links_only=True)
    branches, left, fixed = scene["board"]["lanes"]
    assert [each_lane["node"] for each_lane in scene["board"]["lanes"]] == ["epic", "left", "fixed"]
    assert [(each_card["title"], each_card["note"]) for each_card in left["groups"][0]["cards"]] == [("task without a fix", "")]
    assert [(each_card["title"], each_card["note"]) for each_card in fixed["groups"][0]["cards"]] == [("task with a fix", "Merged in pull request 3")]
    assert fixed["groups"][0]["title"] == "tracker epic"
    assert fixed["groups"][0]["cards"][0]["url"] == "https://github.com/example/project/issues/2"
    assert branches["groups"][0]["cards"][0]["url"] == "https://github.com/example/project/issues/1"
    assert scene["board"]["count"] == 3
    assert left["groups"][0]["cards"][0]["steps"] == [
        {"label": "Today, before the follow-up branch was opened", "kind": "orange", "text": "The sample task has no fix yet."},
        {"label": "Build", "kind": "lime", "inline": True, "text": "Build the sample fix and link it."},
        {"label": "Proof", "kind": "green", "text": "A sample test shows the fix."},
    ]
    assert fixed["groups"][0]["cards"][0]["steps"][0] == {"label": "Today, before the follow-up branch was opened", "kind": "orange", "text": "The sample fix merged, and its task stays open."}
    assert "Task one ships" not in (tmp_path / "visual.html").read_text()


def _board_scene(tmp_path: Path) -> dict:
    shutil.copytree(FIXTURES / "tracker", tmp_path / "tracker")
    return json.loads((FIXTURES / "tracker.scene.json").read_text())


def _prepare_copy(tmp_path: Path, scene: dict) -> dict:
    (tmp_path / "tracker.scene.json").write_text(json.dumps(scene))
    return prepare(tmp_path / "tracker.scene.json")


def test_tracker_cited_card_rejects_a_link_outside_the_repository(tmp_path: Path) -> None:
    """A cited board card cannot point away from the tracked repository."""
    scene = _board_scene(tmp_path)
    scene["board"]["lanes"][0]["groups"][0]["cards"][0]["url"] = "https://example.com/elsewhere"
    with pytest.raises(RenderRunFatal, match="tracked repository"):
        _prepare_copy(tmp_path, scene)


def test_tracker_board_rejects_cards_holding_only_a_title_and_link(tmp_path: Path) -> None:
    """A board of title and link chips stops the render."""
    scene = _board_scene(tmp_path)
    scene["board"]["steps"] = []
    scene["board"]["lanes"][0]["groups"][0]["cards"][0].pop("steps")
    with pytest.raises(RenderRunFatal, match="3 of 3 board cards carry no content of their own"):
        _prepare_copy(tmp_path, scene)


def test_tracker_board_rejects_a_card_whose_text_another_card_repeats(tmp_path: Path) -> None:
    """Text another card repeats is not a card's own content."""
    scene = _board_scene(tmp_path)
    scene["board"]["lanes"][0]["groups"][0]["cards"][0]["steps"] = [{"label": "Today", "text": "The sample task has no fix yet."}]
    with pytest.raises(RenderRunFatal, match="1 of 3 board cards .*Task one follow-up"):
        _prepare_copy(tmp_path, scene)


def test_tracker_board_rejects_a_step_that_repeats_the_title(tmp_path: Path) -> None:
    """A step that only restates the card title is not content."""
    scene = _board_scene(tmp_path)
    scene["board"]["lanes"][0]["groups"][0]["cards"][0]["steps"] = [{"label": "Card", "text": "Task one follow-up"}]
    with pytest.raises(RenderRunFatal, match="Task one follow-up"):
        _prepare_copy(tmp_path, scene)


def test_own_card_content_accepts_cards_that_share_only_a_templated_step() -> None:
    """A shared step is allowed when each card also carries a step of its own."""
    shared_step = {"label": "Your pick", "text": "Skip. Nothing gets built."}
    all_cards = [{"title": f"Card {each_index}", "note": "", "steps": [{"label": "Today", "text": f"Card {each_index} has its own gap."}, shared_step]} for each_index in range(2)]
    assert require_own_card_content({"lanes": [{"groups": [{"cards": all_cards}]}]}) is None


def test_own_card_content_names_the_card_with_only_shared_steps() -> None:
    """The refusal names the card whose every step another card repeats."""
    shared_step = {"label": "Your pick", "text": "Skip. Nothing gets built."}
    all_cards = [{"title": "Own card", "steps": [{"label": "Today", "text": "Own gap."}, shared_step]}, {"title": "Templated card", "steps": [shared_step]}]
    with pytest.raises(RenderRunFatal, match="1 of 2 board cards .*: Templated card$"):
        require_own_card_content({"lanes": [{"groups": [{"cards": all_cards}]}]})


def test_own_card_content_accepts_text_a_card_repeats_only_within_itself() -> None:
    """Two steps of one card that share text still count as that card's own."""
    all_cards = [{"title": "Repeating card", "steps": [{"label": "Today", "text": "See the gap."}, {"label": "Fix", "text": "See the gap."}]}]
    assert require_own_card_content({"lanes": [{"groups": [{"cards": all_cards}]}]}) is None


def test_own_card_content_refuses_steps_without_text() -> None:
    """A step holding only a label is no content."""
    all_cards = [{"title": "Label card", "steps": [{"label": "Today"}]}]
    with pytest.raises(RenderRunFatal, match="Label card"):
        require_own_card_content({"lanes": [{"groups": [{"cards": all_cards}]}]})


def test_own_card_content_refuses_a_card_with_one_textless_step() -> None:
    """A step the viewer would draw with no text stops the render, even beside an own step."""
    all_cards = [{"title": "Half card", "steps": [{"label": "Today", "text": "Own gap."}, {"label": "Fix"}]}]
    with pytest.raises(RenderRunFatal, match="Half card"):
        require_own_card_content({"lanes": [{"groups": [{"cards": all_cards}]}]})


def test_tracker_board_rejects_a_node_with_no_lane(tmp_path: Path) -> None:
    """Every state node on a board sits in exactly one lane."""
    scene = _board_scene(tmp_path)
    scene["board"]["lanes"].pop()
    with pytest.raises(RenderRunFatal, match="exactly one lane"):
        _prepare_copy(tmp_path, scene)


def test_tracker_scene_leaves_out_excluded_issues(tmp_path: Path) -> None:
    """An issue the scene names as not a work item stays off the board."""
    scene = _board_scene(tmp_path)
    scene["board"]["exclude"] = [4]
    left_lane = _prepare_copy(tmp_path, scene)["board"]["lanes"][1]
    assert left_lane["groups"] == [] and left_lane["count"] == 0


def test_tracker_scene_uses_the_plain_title_a_scene_gives(tmp_path: Path) -> None:
    """A card shows the plain title a scene gives for an issue number."""
    scene = _board_scene(tmp_path)
    scene["board"]["titles"] = {"4": "Build the missing fix"}
    left_lane = _prepare_copy(tmp_path, scene)["board"]["lanes"][1]
    assert [each_card["title"] for each_card in left_lane["groups"][0]["cards"]] == ["Build the missing fix"]
