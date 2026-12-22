"""Exercise docked panels, mini-diagrams, source disclosures, and isolation."""
import argparse
import json
import re
import shutil
from pathlib import Path

from playwright.sync_api import Locator, Page, sync_playwright
from visual_config.config import constants as c


def _panel_layout(root: Locator, is_mobile: bool = False) -> None:
    stage_box = root.locator(c.STAGE_SELECTOR).bounding_box()
    panel_box = root.locator(c.DRAWER_SELECTOR).bounding_box()
    assert stage_box is not None and panel_box is not None
    if is_mobile:
        assert panel_box["y"] + panel_box["height"] <= stage_box["y"] + 1
    else:
        assert stage_box["x"] + stage_box["width"] <= panel_box["x"] + 1


def _check_node(root: Locator, node: dict) -> None:
    assert root.locator(c.DRAWER_SELECTOR).is_visible()
    assert root.locator(".drawer .detail-map").is_visible()
    assert root.locator(".drawer .detail-map use").count() == len(node["drilldown"]["steps"])
    assert not root.locator(c.EXACT_SELECTOR).evaluate(c.DISCLOSURE_OPEN_EXPRESSION)
    assert not root.locator(c.STEP_MAP_SELECTOR).evaluate_all(c.CROSSED_LABELS_EXPRESSION), "An arrow crosses a step map label"
    assert not root.locator(c.STEP_MAP_SELECTOR).evaluate_all(c.SHARED_ROUTE_EXPRESSION), "Two arrows share one line"
    assert not root.locator(c.STEP_MAP_TEXT_SELECTOR).evaluate_all(c.OVERFLOW_EXPRESSION), "Step map text is cut off"
    assert not root.locator(c.STEP_MAP_TEXT_SELECTOR).evaluate_all(c.STACKED_TEXT_EXPRESSION), "Step map text overlaps"
    assert not root.locator(c.PANEL_CHART_TEXT_SELECTOR).evaluate_all(c.STACKED_TEXT_EXPRESSION), "Panel chart text overlaps"
    assert not root.locator(c.PANEL_CHART_TEXT_SELECTOR).evaluate_all(c.OVERFLOW_EXPRESSION), "Panel chart text is cut off"
    assert not root.locator(c.CARD_CHART_TEXT_SELECTOR).evaluate_all(c.STACKED_TEXT_EXPRESSION), "Card chart text overlaps"
    assert not root.locator(c.ALL_BAR_CHARTS_SELECTOR).evaluate_all(c.VALUES_ON_BARS_EXPRESSION), "A value must stay off its bar"
    if node.get("chart"):
        assert root.locator(c.PANEL_CONTENT_SELECTOR).evaluate(c.SHOWS_VALUES_EXPRESSION, node["chart"]["points"]), "The panel must show every value"
    if node.get("chart", {}).get("kind") == "bar":
        all_card_labels = root.locator(c.NODE_TARGET_SELECTOR.format(target=node["id"])).evaluate(c.ALL_CARD_LABELS_EXPRESSION)
        assert root.locator(c.PANEL_CONTENT_SELECTOR).evaluate(c.EXPLAINS_BARS_EXPRESSION, [node["chart"]["points"], all_card_labels]), "The panel must explain the labels on its card"
    assert not root.locator(c.PANEL_PARTS_SELECTOR).evaluate_all(c.STACKED_PARTS_EXPRESSION), "Panel parts overlap"
    _panel_layout(root)
    assert root.locator(".drawer [data-embedded-chart]").count() == int(bool(node.get("chart")))
    root.locator(c.DISCLOSURE_SELECTOR).click()
    assert root.locator(".exact-source a").count() == len(node["sources"])
    assert root.locator(".exact-source p").count() == len(node["detail"])
    assert (root.locator(".exact-source pre").count() > 0) == bool(node["sources"][0].get("excerpt"))


def _navigate_related(root: Locator) -> None:
    jumps = root.locator(c.JUMP_SELECTOR)
    if jumps.count():
        target = jumps.first.get_attribute("data-detail-target")
        jumps.first.click()
        assert root.locator(c.NODE_TARGET_SELECTOR.format(target=target)).get_attribute("aria-expanded") == "true"
        assert not root.locator(c.EXACT_SELECTOR).evaluate(c.DISCLOSURE_OPEN_EXPRESSION)


def _open_scene(root: Locator, scene_index: int) -> None:
    all_tabs = root.locator(c.TAB_SELECTOR)
    if all_tabs.count() > 1:
        all_tabs.nth(scene_index).click()
        assert root.get_by_role("tabpanel", name=all_tabs.nth(scene_index).text_content()).is_visible(), "The open tab must name the map area"
    assert all_tabs.nth(scene_index).get_attribute("aria-selected") == "true"


def _check_change_words(root: Locator, scene: dict) -> None:
    for each_side in c.ALL_CHANGE_SIDES:
        expected_words = re.sub(c.SIDE_HEADING_PATTERN.format(side=each_side), "", scene[each_side], flags=re.IGNORECASE)
        assert root.locator(c.SIDE_SELECTOR.format(side=each_side)).text_content() == expected_words, "Only an explicit side heading may be dropped"


def _toolbar_details(root: Locator, scene: dict) -> None:
    for each_label, each_field in c.ALL_PANEL_FIELDS_BY_LABEL.items():
        root.get_by_role("button", name=each_label, exact=True).click()
        assert root.locator(c.DETAIL_TITLE_SELECTOR).text_content() == each_label
        assert root.locator(c.PANEL_WORDS_SELECTOR).all_text_contents() == scene[each_field]
        _check_description(root, scene, each_field)
        root.get_by_role("button", name=c.CLOSE_BUTTON_LABEL).click()


def _check_description(root: Locator, scene: dict, field: str) -> None:
    expected_descriptions = [scene["summary"]] if field == "comparison" and scene.get("summary") else []
    if expected_descriptions:
        root.locator(c.DISCLOSURE_SELECTOR).click()
    description = root.locator(c.DESCRIPTION_TEXT_SELECTOR)
    assert description.all_inner_texts() == expected_descriptions, "The captured description must open with its full text"


def _check_board(root: Locator, scene: dict) -> None:
    all_cards = root.locator(c.BOARD_CARD_SELECTOR)
    if not scene.get("board"):
        assert all_cards.count() == 0
        return
    assert all_cards.count() == scene["board"]["count"]
    assert not all_cards.evaluate_all(c.CARD_FIT_EXPRESSION)
    _check_board_text(root, c.CANVAS_TEXT_SELECTOR)
    first_card = 0
    for each_lane in scene["board"]["lanes"]:
        if not each_lane["count"]:
            continue
        card = each_lane["groups"][0]["cards"][0]
        all_cards.nth(first_card).click()
        assert root.locator(c.DETAIL_TITLE_SELECTOR).text_content() == card["title"]
        assert root.locator(c.CARD_STEP_SELECTOR).count() == len(card["steps"])
        assert not root.locator(c.CARD_FLOW_TEXT_SELECTOR).evaluate_all(c.OVERFLOW_EXPRESSION), "Card step text is cut off"
        drawn_text = "".join("".join(root.locator(c.CARD_FLOW_TEXT_SELECTOR).all_text_contents()).split())
        assert all("".join(each_step["text"].split()) in drawn_text for each_step in card["steps"])
        _check_board_text(root, c.CARD_FLOW_TEXT_SELECTOR)
        root.get_by_role("button", name=c.CLOSE_BUTTON_LABEL).click()
        assert root.locator(c.DRAWER_SELECTOR).is_hidden()
        first_card += each_lane["count"]


def _check_board_text(root: Locator, selector: str) -> None:
    background = root.evaluate(c.BACKGROUND_EXPRESSION)
    for each_text in root.locator(selector).evaluate_all(c.BOARD_TEXT_EXPRESSION):
        assert each_text["size"] >= c.MINIMUM_BOARD_FONT_SIZE, each_text
        assert _contrast(background, each_text["color"]) >= c.MINIMUM_BOARD_CONTRAST, each_text


def _check_text_size(root: Locator) -> None:
    shrunk_text = root.locator(c.ALL_DRAWN_TEXT_SELECTOR).evaluate_all(c.SHRUNK_TEXT_EXPRESSION)
    assert not shrunk_text, f"Drawn below 16 pixels on screen: {shrunk_text}"


def _late_fonts(page: Page, root: Locator, opener_selector: str) -> None:
    opener = root.locator(opener_selector).first
    canvas = root.locator(c.CANVAS_SELECTOR)
    panel = root.locator(c.PANEL_CONTENT_SELECTOR)
    root.get_by_role("button", name=c.ZOOM_BUTTON_LABEL, exact=True).click()
    zoomed_width = canvas.bounding_box()["width"]
    opener.press("Enter")
    opener.focus()
    page.evaluate(c.FINISH_FONTS_EXPRESSION)
    assert opener.evaluate("(n)=>n===document.activeElement"), "Fonts that load late must not take the focus"
    assert canvas.bounding_box()["width"] == zoomed_width, "Fonts that load late must not reset the zoom"
    open_panel = panel.inner_html()
    root.get_by_role("button", name=c.CLOSE_BUTTON_LABEL, exact=True).click()
    assert opener.evaluate("(n)=>n===document.activeElement"), "Closing must return the focus after fonts load late"
    opener.press("Enter")
    assert open_panel == panel.inner_html(), "An open panel must fit the fonts that loaded late"


def _late_fonts_on_link(page: Page, root: Locator) -> None:
    link = root.locator(c.BOARD_LINK_SELECTOR).first
    link.focus()
    page.evaluate(c.FINISH_FONTS_EXPRESSION)
    assert link.evaluate("(n)=>n===document.activeElement"), "Fonts that load late must leave the focus on a link"


def _keyboard_and_zoom(page: Page, root: Locator) -> None:
    first_node = root.locator(c.NODE_SELECTOR).first
    first_node.focus()
    page.keyboard.press("Enter")
    page.keyboard.press("Escape")
    assert first_node.evaluate("(n)=>n===document.activeElement")
    page.mouse.move(0, 0)
    focused_outline = first_node.evaluate(c.NODE_OUTLINE_EXPRESSION)
    first_node.blur()
    assert first_node.evaluate(c.NODE_OUTLINE_EXPRESSION) != focused_outline, "A focused node must look focused"
    canvas = root.locator(c.CANVAS_SELECTOR)
    page.set_viewport_size(c.ALL_WIDE_VIEWPORT)
    fitted_width = canvas.bounding_box()["width"]
    root.get_by_role("button", name=c.ZOOM_BUTTON_LABEL, exact=True).click()
    enlarged_width = canvas.bounding_box()["width"]
    assert enlarged_width > fitted_width, "Zoom in must enlarge a map that already fits a wide screen"
    root.get_by_role("button", name="Zoom out", exact=True).click()
    assert canvas.bounding_box()["width"] < enlarged_width, "Zoom out must shrink the map"
    page.set_viewport_size(c.ALL_DESKTOP_VIEWPORT)
    root.get_by_role("button", name=c.ZOOM_BUTTON_LABEL, exact=True).click()
    page.emulate_media(media="print")
    assert canvas.bounding_box()["width"] <= root.bounding_box()["width"], "A zoomed map must fit the printed page"
    page.emulate_media(media="screen")
    root.get_by_role("button", name="Fit", exact=True).click()
    assert root.locator(c.CANVAS_SELECTOR).evaluate(c.CANVAS_WIDTH_EXPRESSION) == ""
    assert not root.locator(".canvas svg text").evaluate_all(c.OVERFLOW_EXPRESSION)


def _scene_screenshots(page: Page, root: Locator, scene: dict, proof_directory: Path, scene_index: int) -> None:
    page.screenshot(path=str(proof_directory / c.PR_SCREENSHOT_NAME.format(number=scene["pr"]["number"], index=scene_index)), full_page=True)
    if scene.get("board"):
        root.locator(c.WORKSPACE_SELECTOR).evaluate(c.UNCLIP_WORKSPACE_EXPRESSION)
        root.locator(c.CANVAS_SELECTOR).screenshot(path=str(proof_directory / c.BOARD_SCREENSHOT_NAME.format(number=scene["pr"]["number"], index=scene_index)))
        root.locator(c.WORKSPACE_SELECTOR).evaluate(c.RECLIP_WORKSPACE_EXPRESSION)
    all_nodes = root.locator(c.NODE_SELECTOR)
    all_nodes.first.click()
    page.screenshot(path=str(proof_directory / c.DETAIL_SCREENSHOT_NAME.format(number=scene["pr"]["number"], index=scene_index)), full_page=True)
    page.emulate_media(media="print")
    assert root.locator(c.WORKSPACE_SELECTOR).evaluate(c.BLANK_SPACE_EXPRESSION) <= c.MAXIMUM_PRINT_BLANK_SPACE, "An open panel must not leave blank space in print"
    page.emulate_media(media="screen")
    if all_nodes.count() > 1:
        root.locator(c.NODE_TARGET_SELECTOR.format(target=scene["nodes"][1]["id"])).click()
        assert root.locator(c.DETAIL_TITLE_SELECTOR).text_content() == c.SPACE_SEPARATOR.join(scene["nodes"][1]["label"])
    page.keyboard.press("Escape")


def _verify_scene(page: Page, root: Locator, scene: dict, scene_index: int, proof_directory: Path) -> dict:
    _open_scene(root, scene_index)
    _check_text_size(root)
    assert not root.locator(c.INLINE_BARS_SELECTOR).evaluate_all(c.UNNAMED_BARS_EXPRESSION), "Every bar on a step needs its label"
    assert not root.locator(c.CHART_CARD_SELECTOR).evaluate_all(c.CARD_FIT_EXPRESSION), "Text must stay inside its chart card"
    all_nodes = root.locator(c.NODE_SELECTOR)
    for each_node in scene["nodes"]:
        root.locator(c.NODE_TARGET_SELECTOR.format(target=each_node["id"])).click()
        _check_node(root, each_node)
        _check_text_size(root)
        _navigate_related(root)
        page.keyboard.press("Escape")
        assert root.locator(c.DRAWER_SELECTOR).is_hidden()
        assert root.locator(c.SELECTED_NODE_SELECTOR).count() == 0
    _check_change_words(root, scene)
    _toolbar_details(root, scene)
    _check_board(root, scene)
    _keyboard_and_zoom(page, root)
    _scene_screenshots(page, root, scene, proof_directory, scene_index)
    return {"pr": scene["pr"]["number"], "nodes_checked": all_nodes.count(), "docked_panel": "pass", "mini_diagrams": "pass", "related_navigation": "pass", "collapsed_sources": "pass", "keyboard_and_zoom": "pass", "board_cards": scene["board"]["count"] if scene.get("board") else "none"}


def _dashboard(page: Page, root: Locator, all_scenes: list[dict], proof_directory: Path) -> None:
    assert root.locator(c.TAB_SELECTOR).count() == len(all_scenes)
    assert root.locator(".tabs svg").count() == 0
    assert root.locator(c.DASHBOARD_SELECTOR).is_visible() == (len(all_scenes) > 1)
    if len(all_scenes) > 1:
        assert root.locator(c.DASHBOARD_SELECTOR).bounding_box()["height"] <= c.MAXIMUM_DASHBOARD_HEIGHT
    for each_index, each_scene in enumerate(all_scenes):
        _open_scene(root, each_index)
        assert root.locator(c.DRAWER_SELECTOR).is_hidden()
        assert root.locator("[data-step-chart]").count() == (0 if each_scene.get("chart") else sum(bool(each_node.get("chart")) for each_node in each_scene["nodes"]))
    _open_scene(root, 0)
    root.screenshot(path=str(proof_directory / c.DASHBOARD_SCREENSHOT_NAME))


def _verify_mobile(page: Page, root: Locator, proof_directory: Path) -> None:
    all_tabs = root.locator(c.TAB_SELECTOR)
    if all_tabs.count() > 1:
        all_tabs.first.focus()
        page.keyboard.press("ArrowRight")
        assert all_tabs.nth(1).get_attribute("aria-selected") == "true"
    page.set_viewport_size(c.ALL_MOBILE_VIEWPORT)
    root.locator(c.NODE_SELECTOR).first.click()
    _panel_layout(root, is_mobile=True)
    _check_text_size(root)
    assert root.locator(c.STAGE_SELECTOR).evaluate(c.REACHES_RIGHT_EDGE_EXPRESSION), "The whole map must fit the phone or scroll into view"
    page.screenshot(path=str(proof_directory / c.MOBILE_SCREENSHOT_NAME), full_page=True)
    page.keyboard.press("Escape")


def _mount_two_widgets(page: Page, source: str) -> str:
    page.set_viewport_size(c.ALL_DESKTOP_VIEWPORT)
    page.set_content(c.HOST_FIXTURE_HTML)
    background = page.locator(c.HOST_FIXTURE_SELECTOR).evaluate(c.BACKGROUND_EXPRESSION)
    fragment = re.search(c.MAIN_FRAGMENT_PATTERN, source, re.DOTALL).group()
    style = re.search(c.STYLE_FRAGMENT_PATTERN, source, re.DOTALL).group()
    for each_instance in range(2):
        page.evaluate(c.MOUNT_WIDGET_EXPRESSION, style + fragment)
    return background


def _verify_isolation(page: Page, source: str) -> None:
    background = _mount_two_widgets(page, source)
    all_roots = page.locator(c.ROOT_SELECTOR)
    all_roots.nth(0).locator(c.NODE_SELECTOR).first.click()
    assert all_roots.nth(0).locator(c.DRAWER_SELECTOR).is_visible()
    assert all_roots.nth(1).locator(c.DRAWER_SELECTOR).is_hidden()
    all_roots.nth(1).get_by_role("button", name=c.ZOOM_BUTTON_LABEL, exact=True).click()
    assert all_roots.nth(0).locator(c.CANVAS_SELECTOR).evaluate(c.CANVAS_WIDTH_EXPRESSION) == ""
    assert all_roots.nth(0).locator(c.TAB_SELECTOR).first.get_attribute("aria-selected") == "true"
    assert page.locator(c.HOST_FIXTURE_SELECTOR).evaluate(c.BACKGROUND_EXPRESSION) == background
    all_ids = page.locator("[id]").evaluate_all(c.READ_IDS_EXPRESSION)
    assert len(all_ids) == len(set(all_ids)), "Widget instances share SVG or control IDs"
    page.add_style_tag(content=c.HOST_THEME_STYLES)
    for each_scheme in c.ALL_COLOR_SCHEMES:
        page.emulate_media(color_scheme=each_scheme)
        _verify_host_contrast(page, all_roots.nth(0))


def _luminance(color: str) -> float:
    channels = [int(each_component) / c.RGB_CHANNEL_MAXIMUM for each_component in re.findall(c.RGB_COMPONENT_PATTERN, color)]
    linear = [each_channel / c.SRGB_LINEAR_DIVISOR if each_channel <= c.SRGB_LINEAR_THRESHOLD else ((each_channel + c.SRGB_OFFSET) / c.SRGB_SCALE) ** c.SRGB_EXPONENT for each_channel in channels]
    return sum(each_channel * each_weight for each_channel, each_weight in zip(linear, c.ALL_LUMINANCE_WEIGHTS, strict=True))


def _contrast(first_color: str, second_color: str) -> float:
    darker, lighter = sorted((_luminance(first_color), _luminance(second_color)))
    return (lighter + c.CONTRAST_OFFSET) / (darker + c.CONTRAST_OFFSET)


def _verify_host_contrast(page: Page, root: Locator) -> None:
    assert page.locator("body").evaluate(c.CONTROL_STYLES_EXPRESSION)["scheme"] == "dark"
    assert page.locator(c.HOST_FIXTURE_SELECTOR).evaluate(c.CONTROL_STYLES_EXPRESSION)["color"] == c.WHITE_COLOR
    assert root.evaluate(c.CONTROL_STYLES_EXPRESSION)["scheme"] == c.WIDGET_COLOR_SCHEME
    all_controls = root.locator("button")
    for each_index in range(all_controls.count()):
        control = all_controls.nth(each_index)
        styles = control.evaluate(c.CONTROL_STYLES_EXPRESSION)
        assert styles["opacity"] == "1" and styles["shadow"] == "none"
        assert _contrast(styles["color"], styles["background"]) >= c.MINIMUM_TEXT_CONTRAST
        children = control.locator("span")
        for each_child in range(children.count()):
            assert children.nth(each_child).evaluate(c.CONTROL_STYLES_EXPRESSION)["color"] == styles["color"]
    page_color = root.evaluate(c.BACKGROUND_EXPRESSION)
    page.keyboard.press("Tab")
    for each_label in (c.CLOSE_BUTTON_LABEL, "Fit"):
        control = root.get_by_role("button", name=each_label, exact=True)
        control.focus()
        styles = control.evaluate(c.CONTROL_STYLES_EXPRESSION)
        assert _contrast(styles["outline"], page_color) >= c.MINIMUM_OUTLINE_CONTRAST
        assert _contrast(styles["border"], page_color) >= c.MINIMUM_OUTLINE_CONTRAST


def verify(path: Path, proof_directory: Path, browser_path: str | None = None, should_disable_sandbox: bool = False) -> None:
    """Exercise the rendered artifact in desktop, mobile, and shared-host layouts.

    Args:
        path: Rendered HTML artifact.
        proof_directory: Directory receiving screenshots and the verification report.
        browser_path: Optional Chromium executable; otherwise detect or use Playwright.
        should_disable_sandbox: Disable Chromium sandbox only in an isolated container.
    """
    proof_directory.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as driver:
        browser_path = browser_path or shutil.which("chromium") or shutil.which("google-chrome")
        browser = driver.chromium.launch(executable_path=browser_path, headless=True, args=["--no-sandbox"] if should_disable_sandbox else [])
        page = browser.new_page(viewport=c.ALL_DESKTOP_VIEWPORT, device_scale_factor=1)
        all_errors = []
        page.on("pageerror", lambda each_error: all_errors.append(str(each_error)))
        page.set_content(path.read_text(encoding="utf-8"))
        root = page.locator(c.ROOT_SELECTOR)
        all_scenes = root.locator(c.DATA_SCENES_SELECTOR).evaluate(c.READ_SCENES_EXPRESSION)
        _dashboard(page, root, all_scenes, proof_directory)
        all_verdicts = [_verify_scene(page, root, each_scene, each_index, proof_directory) for each_index, each_scene in enumerate(all_scenes)]
        _verify_mobile(page, root, proof_directory)
        _verify_isolation(page, path.read_text(encoding="utf-8"))
        page.set_viewport_size(c.ALL_DESKTOP_VIEWPORT)
        for each_selector in [c.NODE_SELECTOR, *([c.BOARD_CARD_SELECTOR] if all_scenes[0].get("board") else [])]:
            page.evaluate(c.HOLD_FONTS_EXPRESSION)
            page.set_content(path.read_text(encoding="utf-8"))
            _late_fonts(page, root, each_selector)
        page.evaluate(c.HOLD_FONTS_EXPRESSION)
        page.set_content(path.read_text(encoding="utf-8"))
        if root.locator(c.BOARD_LINK_SELECTOR).count():
            _late_fonts_on_link(page, root)
        assert not all_errors, all_errors
        browser.close()
    report = {"input": str(path), "diagrams": all_verdicts, "browser_errors": all_errors, "mobile_stacked_panel": "pass", "multiple_widget_isolation": "pass", "dark_host_contrast": "pass"}
    (proof_directory / c.REPORT_NAME).write_text(json.dumps(report, indent=c.JSON_INDENT), encoding="utf-8")
    print(json.dumps(report, indent=c.JSON_INDENT))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("html", type=Path)
    parser.add_argument("--out", type=Path, default=Path(c.DEFAULT_PROOF_DIRECTORY))
    parser.add_argument("--browser-path", help="Chromium executable; defaults to a detected browser or Playwright Chromium.")
    parser.add_argument("--no-sandbox", action="store_true", help="Use only when the browser runs in an isolated container.")
    arguments = parser.parse_args()
    verify(arguments.html, arguments.out, arguments.browser_path, arguments.no_sandbox)
