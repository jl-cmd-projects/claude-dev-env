from lib.config.constants import (
    BACKGROUND_ELEMENT,
    BOX_HEIGHT,
    BOX_TEMPLATE,
    BOX_WIDTH,
    COLUMN_SPACING,
    HALF,
    LABEL_BASELINE_OFFSET,
    LABEL_TEMPLATE,
    LINE_JOIN_SEPARATOR,
    LINE_TEMPLATE,
    MARGIN,
    MARGIN_SIDES,
    ROW_SPACING,
    SVG_CLOSE,
    SVG_OPEN_TEMPLATE,
)


def place_nodes(all_services: list[dict[str, object]]) -> dict[str, tuple[int, int]]:
    """Return the top-left corner of each service's box.

    Args:
        all_services: Dicts with a ``name`` and a ``tier``.

    Returns:
        A map from service name to its (left, top) corner.
    """
    next_row_by_tier: dict[int, int] = {}
    position_by_name: dict[str, tuple[int, int]] = {}
    for each_service in all_services:
        tier = int(each_service["tier"])
        row = next_row_by_tier.setdefault(tier, 0)
        position_by_name[str(each_service["name"])] = (
            MARGIN + tier * COLUMN_SPACING,
            MARGIN + row * ROW_SPACING,
        )
        next_row_by_tier[tier] = row + 1
    return position_by_name


def _canvas_size(
    all_services: list[dict[str, object]], position_by_name: dict[str, tuple[int, int]]
) -> tuple[int, int]:
    width = (
        MARGIN * MARGIN_SIDES
        + max(int(each_service["tier"]) for each_service in all_services)
        * COLUMN_SPACING
        + BOX_WIDTH
    )
    height = (
        MARGIN * MARGIN_SIDES
        + max(each_top for _each_left, each_top in position_by_name.values())
        + BOX_HEIGHT
    )
    return width, height


def _line_elements(
    all_calls: list[dict[str, str]], position_by_name: dict[str, tuple[int, int]]
) -> list[str]:
    all_lines = []
    for each_call in all_calls:
        start_left, start_top = position_by_name[each_call["from"]]
        end_left, end_top = position_by_name[each_call["to"]]
        all_lines.append(
            LINE_TEMPLATE.format(
                start_x=start_left + BOX_WIDTH,
                start_y=start_top + BOX_HEIGHT / HALF,
                end_x=end_left,
                end_y=end_top + BOX_HEIGHT / HALF,
            )
        )
    return all_lines


def _box_and_label_elements(position_by_name: dict[str, tuple[int, int]]) -> list[str]:
    all_boxes = [
        BOX_TEMPLATE.format(
            left=each_left, top=each_top, width=BOX_WIDTH, height=BOX_HEIGHT
        )
        for each_left, each_top in position_by_name.values()
    ]
    all_labels = [
        LABEL_TEMPLATE.format(
            center_x=each_left + BOX_WIDTH / HALF,
            baseline_y=each_top + BOX_HEIGHT / HALF + LABEL_BASELINE_OFFSET,
            name=each_name,
        )
        for each_name, (each_left, each_top) in position_by_name.items()
    ]
    return all_boxes + all_labels


def render(
    all_services: list[dict[str, object]], all_calls: list[dict[str, str]]
) -> str:
    """Return an SVG with one box per service and one line per call.

    Args:
        all_services: Dicts with a ``name`` and a ``tier``.
        all_calls: Dicts with a ``from`` and a ``to`` service name.

    Returns:
        The SVG text.
    """
    position_by_name = place_nodes(all_services)
    width, height = _canvas_size(all_services, position_by_name)
    all_parts = [
        SVG_OPEN_TEMPLATE.format(width=width, height=height),
        BACKGROUND_ELEMENT,
        *_line_elements(all_calls, position_by_name),
        *_box_and_label_elements(position_by_name),
        SVG_CLOSE,
    ]
    return LINE_JOIN_SEPARATOR.join(all_parts)
