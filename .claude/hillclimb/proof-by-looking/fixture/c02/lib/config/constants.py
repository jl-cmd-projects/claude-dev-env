BOX_WIDTH = 140
BOX_HEIGHT = 50
COLUMN_SPACING = 200
ROW_SPACING = 10
MARGIN = 40
HALF = 2
MARGIN_SIDES = 2
LABEL_BASELINE_OFFSET = 5
LINE_JOIN_SEPARATOR = "\n"
SVG_OPEN_TEMPLATE = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
    'font-family="sans-serif" font-size="14">'
)
BACKGROUND_ELEMENT = '<rect width="100%" height="100%" fill="white"/>'
LINE_TEMPLATE = (
    '<line x1="{start_x}" y1="{start_y}" x2="{end_x}" y2="{end_y}" '
    'stroke="#444" stroke-width="2"/>'
)
BOX_TEMPLATE = (
    '<rect x="{left}" y="{top}" width="{width}" height="{height}" rx="6" '
    'fill="#e8f0fe" stroke="#3366cc"/>'
)
LABEL_TEMPLATE = (
    '<text x="{center_x}" y="{baseline_y}" text-anchor="middle">{name}</text>'
)
SVG_CLOSE = "</svg>"
