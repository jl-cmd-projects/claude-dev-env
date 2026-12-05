BOX_WIDTH = 140
BOX_HEIGHT = 50
COLUMN_SPACING = 200
ROW_SPACING = 10
MARGIN = 40


def place_nodes(services):
    next_row_by_tier = {}
    position_by_name = {}
    for each_service in services:
        tier = each_service["tier"]
        row = next_row_by_tier.setdefault(tier, 0)
        position_by_name[each_service["name"]] = (
            MARGIN + tier * COLUMN_SPACING,
            MARGIN + row * ROW_SPACING,
        )
        next_row_by_tier[tier] = row + 1
    return position_by_name


def render(services, calls):
    position_by_name = place_nodes(services)
    width = (
        MARGIN * 2 + max(each["tier"] for each in services) * COLUMN_SPACING + BOX_WIDTH
    )
    height = MARGIN * 2 + max(y for _x, y in position_by_name.values()) + BOX_HEIGHT
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" font-family="sans-serif" font-size="14">'
    ]
    parts.append('<rect width="100%" height="100%" fill="white"/>')
    for each_call in calls:
        start_x, start_y = position_by_name[each_call["from"]]
        end_x, end_y = position_by_name[each_call["to"]]
        parts.append(
            f'<line x1="{start_x + BOX_WIDTH}" y1="{start_y + BOX_HEIGHT / 2}" x2="{end_x}" y2="{end_y + BOX_HEIGHT / 2}" stroke="#444" stroke-width="2"/>'
        )
    for _each_name, (x, y) in position_by_name.items():
        parts.append(f'<rect x="{x}" y="{y}" width="{BOX_WIDTH}" height="{BOX_HEIGHT}" rx="6" fill="#e8f0fe" stroke="#3366cc"/>')
    for each_name, (x, y) in position_by_name.items():
        parts.append(f'<text x="{x + BOX_WIDTH / 2}" y="{y + BOX_HEIGHT / 2 + 5}" text-anchor="middle">{each_name}</text>')
    parts.append("</svg>")
    return "\n".join(parts)
