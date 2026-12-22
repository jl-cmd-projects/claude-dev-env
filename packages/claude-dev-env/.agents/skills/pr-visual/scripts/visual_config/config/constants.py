"""Capture limits, artifact names, and diagram boundaries."""
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[3]
PAGE_SIZE = 100
SOURCE_WORKERS = 4
JSON_INDENT = 2
NEWLINE = "\n"
PARAGRAPH_BREAK = "\n\n"
ALL_SOURCE_SIDES = ("base", "head")
HEAD_SIDE = "head"
BASE_SIDE = "base"
PR_URL_PATTERN = r"https://github\.com/([\w.-]+/[\w.-]+)/pull/([1-9]\d*)/?"
PR_ENDPOINT = "repos/{repo}/pulls/{number}"
ISSUE_URL_PATTERN = r"https://github\.com/([\w.-]+/[\w.-]+)/issues/([1-9]\d*)/?"
ISSUE_ENDPOINT = "repos/{repo}/issues/{number}"
SUB_ISSUES_ENDPOINT = "repos/{repo}/issues/{number}/sub_issues?per_page={size}&page={page}"
LINKED_PULL_PATTERN = r"https://github\.com/{repo}/pull/([1-9]\d*)"
ISSUE_KIND = "issue"
SUB_ISSUE_DEPTH = 2
ISSUE_RECORD_PATH = "issues/{number}.json"
ISSUE_BODY_PATH = "issues/{number}.md"
SECTION_HEADING = "## {heading}"
WHOLE_PHRASE_PATTERN = r"(?<!\w){phrase}(?!\w)"
PULL_RECORD_PATH = "pulls/{number}.json"
TRACKER_PATH = "tracker.json"
ISSUE_LINK = "https://github.com/{repo}/issues/{number}"
PULL_LINK = "https://github.com/{repo}/pull/{number}"
REPOSITORY_LINK = "https://github.com/{repo}/"
CAPTURED_ISSUE_PATTERN = r"issues/([1-9]\d*)\.(?:json|md)"
CAPTURED_ISSUE_RECORD_PATTERN = r"issues/([1-9]\d*)\.json"
CAPTURED_PULL_PATTERN = r"pulls/([1-9]\d*)\.json"
ALL_ISSUE_FIELDS = ("number", "title", "state", "state_reason", "html_url", "created_at", "updated_at", "closed_at")
ALL_PULL_PROGRESS = ("merged_pull", "open_pull", "no_pull")
ALL_CARD_NOTES = {"no_pull": "", "open_pull": "Open in pull request {pulls}", "merged_pull": "Merged in pull request {pulls}"}
PULL_REFERENCE = "{number}"
PULL_REFERENCE_SEPARATOR = ", "
EMPTY_CARD_MESSAGE = "{count} of {total} board cards carry no content of their own. Give each card a step whose text is not its title or note and no other card repeats: {titles}"
EMPTY_CARD_TITLE_LIMIT = 5
CARD_TITLE_SEPARATOR = ", "
ALL_PULL_FIELDS =("number", "title", "state", "draft", "merged_at", "closed_at", "updated_at", "html_url")
COMPARE_ENDPOINT = "repos/{repo}/compare/{base}...{head}"
FILES_ENDPOINT = "repos/{repo}/pulls/{number}/files?per_page={size}&page={page}"
CONTENTS_ENDPOINT = "repos/{repo}/contents/{path}?ref={revision}"
SOURCE_LINK = "https://github.com/{repo}/blob/{revision}/{path}#L{first}-L{last}"
DIFF_SECTION = "--- {filename}\n{patch}"
SOURCE_LINE = "{number:4}  {line}"
SNAPSHOT_NAME = "snapshot.json"
DIFF_NAME = "changes.diff"
DEFAULT_EVIDENCE_DIRECTORY = "evidence"
SVG_PATH_PATTERN = r"[MmLlHhVvQqCcSsTtAaZz0-9.,\s-]+"
MINIMUM_NODE_X = 60
MAXIMUM_NODE_X = 1380
MINIMUM_NODE_Y = 200
MAXIMUM_NODE_Y = 760
MINIMUM_DRILLDOWN_STEPS = 2
MAXIMUM_DRILLDOWN_STEPS = 6
MAXIMUM_HTML_BYTES = 256 * 1024
VIEWER_PATH = SKILL_ROOT / "assets" / "viewer.html"
ICONS_PATH = SKILL_ROOT / "assets" / "icons.symbols"
ALL_DESKTOP_VIEWPORT = {"width": 1440, "height": 1200}
ALL_MOBILE_VIEWPORT = {"width": 390, "height": 844}
ALL_WIDE_VIEWPORT = {"width": 2560, "height": 1200}
ROOT_SELECTOR = "[data-pr-visual]"
DRAWER_SELECTOR = ".drawer"
STAGE_SELECTOR = ".stage"
CANVAS_SELECTOR = ".canvas"
WORKSPACE_SELECTOR = ".workspace"
UNCLIP_WORKSPACE_EXPRESSION = "(n)=>{n.style.height='auto';n.style.maxHeight='none';n.firstElementChild.style.overflow='visible'}"
RECLIP_WORKSPACE_EXPRESSION = "(n)=>{n.style.height='';n.style.maxHeight='';n.firstElementChild.style.overflow=''}"
EXACT_SELECTOR = ".exact-source"
DISCLOSURE_SELECTOR = ".exact-source summary"
DESCRIPTION_TEXT_SELECTOR = ".drawer .exact-source pre"
DETAIL_TITLE_SELECTOR = "[data-detail-title]"
NODE_SELECTOR = "[data-node]"
NODE_OUTLINE_EXPRESSION = "(n)=>[n,...n.querySelectorAll('*')].map(e=>{const s=getComputedStyle(e);return [s.stroke,s.strokeWidth,s.outlineStyle].join()}).join(';')"
BLANK_SPACE_EXPRESSION = "(n)=>n.clientHeight-n.firstElementChild.offsetHeight"
MAXIMUM_PRINT_BLANK_SPACE = 2
JUMP_SELECTOR = "[data-detail-target]"
BOARD_CARD_SELECTOR = "[data-card]"
CANVAS_TEXT_SELECTOR = ".canvas svg text"
CARD_FLOW_TEXT_SELECTOR = ".drawer .card-flow text"
CARD_STEP_SELECTOR = ".drawer .card-flow rect"
MINIMUM_BOARD_FONT_SIZE = 16
MINIMUM_BOARD_CONTRAST = 7
BOARD_TEXT_EXPRESSION = "(nodes)=>nodes.map(n=>({size:parseFloat(getComputedStyle(n).fontSize),color:getComputedStyle(n).fill}))"
CARD_FIT_EXPRESSION = "(cards)=>cards.filter(a=>{const r=a.querySelector('rect').getBBox();return [...a.querySelectorAll('text')].some(t=>{const b=t.getBBox();return b.x<r.x||b.x+b.width>r.x+r.width||b.y<r.y||b.y+b.height>r.y+r.height})}).map(a=>a.textContent)"
DATA_SCENES_SELECTOR = "[data-scenes]"
CANVAS_WIDTH_EXPRESSION = "(n)=>n.style.width"
DISCLOSURE_OPEN_EXPRESSION = "(n)=>n.open"
SOURCE_HAS_EXCERPTS_EXPRESSION = "s=>s.nodes.some(n=>n.sources.some(r=>r.excerpt))"
BACKGROUND_EXPRESSION = "(n)=>getComputedStyle(n).backgroundColor"
REACHES_RIGHT_EDGE_EXPRESSION = "(n)=>{n.scrollLeft=n.scrollWidth;const can_scroll=['auto','scroll'].includes(getComputedStyle(n).overflowX);return (can_scroll||n.scrollWidth<=n.clientWidth)&&n.firstElementChild.getBoundingClientRect().right<=n.getBoundingClientRect().right+1}"
READ_SCENES_EXPRESSION = "(n)=>JSON.parse(n.textContent)"
READ_IDS_EXPRESSION = "(nodes)=>nodes.map(n=>n.id)"
NODE_TARGET_SELECTOR = '[data-node="{target}"]'
SELECTED_NODE_SELECTOR = '[data-node][aria-expanded=true]'
PR_SCREENSHOT_NAME = "scene-{index}-pr-{number}.png"
DETAIL_SCREENSHOT_NAME = "scene-{index}-pr-{number}-detail.png"
BOARD_SCREENSHOT_NAME = "scene-{index}-pr-{number}-board.png"
MOBILE_SCREENSHOT_NAME = "mobile-detail.png"
REPORT_NAME = "verification.json"
DEFAULT_PROOF_DIRECTORY = "proof"
SPACE_SEPARATOR = " "
ZOOM_BUTTON_LABEL = "Zoom in"
CLOSE_BUTTON_LABEL = "Close details"
ALL_PANEL_FIELDS_BY_LABEL = {"Summary vs code": "comparison", "Review notes": "review"}
OVERFLOW_EXPRESSION = "(nodes)=>nodes.filter(n=>{const b=n.getBBox(),v=n.ownerSVGElement.viewBox.baseVal; return b.x<v.x||b.x+b.width>v.x+v.width||b.y<v.y||b.y+b.height>v.y+v.height}).map(n=>n.textContent)"
MAIN_FRAGMENT_PATTERN = r"<main data-pr-visual>.*?</main>"
STYLE_FRAGMENT_PATTERN = r"<style>.*?</style>"
HOST_FIXTURE_HTML = '<div class="toolbar" id="host-toolbar">Host toolbar</div>'
HOST_FIXTURE_SELECTOR = "#host-toolbar"
HOST_THEME_STYLES = 'body{color-scheme:dark;color:white;background:#121212}button{color:white;opacity:.45;text-shadow:0 0 2px white}span{color:#cccccc}'
CONTROL_STYLES_EXPRESSION = '(n)=>{const s=getComputedStyle(n);return {color:s.color,background:s.backgroundColor,opacity:s.opacity,shadow:s.textShadow,scheme:s.colorScheme,border:s.borderTopColor,outline:s.outlineColor}}'
WHITE_COLOR = "rgb(255, 255, 255)"
ALL_COLOR_SCHEMES = ("light", "dark")
WIDGET_COLOR_SCHEME = "light dark"
MINIMUM_OUTLINE_CONTRAST = 3
TAB_SELECTOR = "[role=tab]"
PANEL_WORDS_SELECTOR = ".drawer .content > p"
STEP_MAP_SELECTOR = ".drawer svg.detail-map"
STEP_MAP_TEXT_SELECTOR = ".drawer svg.detail-map text"
HOLD_FONTS_EXPRESSION = (
    "() => { const ready = new Promise(resolve => { window.finishFonts = resolve; }); "
    "Object.defineProperty(Document.prototype, 'fonts', { configurable: true, get: () => ({ ready }) }); }"
)
FINISH_FONTS_EXPRESSION = (
    "async () => { const own = CanvasRenderingContext2D.prototype.measureText; "
    "CanvasRenderingContext2D.prototype.measureText = function (words) { return { width: own.call(this, words).width * 1.4 }; }; "
    "window.finishFonts(); await new Promise(requestAnimationFrame); }"
)
PANEL_CONTENT_SELECTOR = ".drawer .content"
ALL_DRAWN_TEXT_SELECTOR = ".canvas svg text, .drawer:not([hidden]) svg text"
SHRUNK_TEXT_EXPRESSION = "(nodes)=>nodes.filter(n=>parseFloat(getComputedStyle(n).fontSize)*n.getScreenCTM().a<15.9).map(n=>n.textContent)"
BOARD_LINK_SELECTOR = ".canvas a"
SHOWS_VALUES_EXPRESSION = "(panel, points) => points.every(point => panel.textContent.includes(String(point.values.y)))"
EXPLAINS_BARS_EXPRESSION = (
    "(panel, [points, labels]) => points.every((point, index) => panel.textContent.includes("
    "labels[index] === point.label ? point.label : `${labels[index]}: ${point.label}`))"
)
CARD_CHART_TEXT_SELECTOR = ".node:has([data-step-chart]) text"
CHART_CARD_SELECTOR = ".node:has([data-step-chart])"
ALL_BAR_CHARTS_SELECTOR = '[data-step-chart="bar"], .drawer [data-embedded-chart="bar"]'
VALUES_ON_BARS_EXPRESSION = (
    "charts => charts.some(chart => [...chart.querySelectorAll('.step-value')].some(value => { "
    "const words = value.getBBox(); return [...chart.querySelectorAll('rect.datum')].some(bar => { const box = bar.getBBox(); "
    "return Math.min(words.x + words.width, box.x + box.width) - Math.max(words.x, box.x) > 1 "
    "&& Math.min(words.y + words.height, box.y + box.height) - Math.max(words.y, box.y) > 4; }); }))"
)
ALL_CARD_LABELS_EXPRESSION = "n=>[...n.querySelectorAll('[data-step-chart] .tick')].map(t=>t.textContent)"
PANEL_CHART_TEXT_SELECTOR = ".drawer .embedded-chart svg text"
INLINE_BARS_SELECTOR = '[data-step-chart="bar"]'
UNNAMED_BARS_EXPRESSION = "(charts)=>charts.some(n=>n.querySelectorAll('.tick').length!==n.querySelectorAll('rect.datum').length)"
PANEL_PARTS_SELECTOR = ".drawer .content > *"
STACKED_PARTS_EXPRESSION = (
    "parts => parts.some((part, index) => index > 0 && part.getBoundingClientRect().top "
    "< parts[index - 1].getBoundingClientRect().bottom - 1)"
)
SHARED_ROUTE_EXPRESSION = (
    "maps => maps.some(map => { const all_parts = [...map.querySelectorAll('path.wire')].flatMap((wire, index) => { "
    "let [x, y] = wire.getAttribute('d').match(/-?[\\d.]+/g).map(Number); "
    "return [...wire.getAttribute('d').matchAll(/([HV])(-?[\\d.]+)/g)].map(([, way, end]) => { "
    "const is_level = way === 'H', first = is_level ? x : y, at = is_level ? y : x; "
    "if (is_level) x = Number(end); else y = Number(end); "
    "return { index, way, at, low: Math.min(first, Number(end)), high: Math.max(first, Number(end)) }; }); }); "
    "return all_parts.some(one => all_parts.some(two => one.index < two.index && one.way === two.way "
    "&& Math.abs(one.at - two.at) < 4 && Math.min(one.high, two.high) - Math.max(one.low, two.low) > 1)); })"
)
STACKED_TEXT_EXPRESSION = (
    "nodes => nodes.some((node, index) => { const first = node.getBoundingClientRect(); "
    "return nodes.slice(index + 1).some(other => { const next = other.getBoundingClientRect(); "
    "return Math.min(first.right, next.right) - Math.max(first.left, next.left) > 1 "
    "&& Math.min(first.bottom, next.bottom) - Math.max(first.top, next.top) > 4; }); })"
)
CROSSED_LABELS_EXPRESSION = "(maps)=>maps.flatMap(m=>{const boxes=[...m.querySelectorAll('.mini-label, .mini-edge')].map(t=>[t.textContent,t.getBBox()]);return [...m.querySelectorAll('path.wire')].flatMap(w=>Array.from({length:101},(_,i)=>w.getPointAtLength(w.getTotalLength()*i/100)).flatMap(p=>boxes.filter(([,b])=>p.x>b.x&&p.x<b.x+b.width&&p.y>b.y&&p.y<b.y+b.height).map(([t])=>t)))})"
MINIMUM_TEXT_CONTRAST = 4.5
RGB_COMPONENT_PATTERN = r"\d+"
RGB_CHANNEL_MAXIMUM = 255
SRGB_LINEAR_THRESHOLD = 0.04045
SRGB_LINEAR_DIVISOR = 12.92
SRGB_OFFSET = 0.055
SRGB_SCALE = 1.055
SRGB_EXPONENT = 2.4
ALL_LUMINANCE_WEIGHTS = (0.2126, 0.7152, 0.0722)
CONTRAST_OFFSET = 0.05
MOUNT_WIDGET_EXPRESSION = 'html=>{const t=document.createElement("template");t.innerHTML=html;const scripts=[...t.content.querySelectorAll("script:not([type])")];scripts.forEach(n=>n.remove());document.body.append(t.content);scripts.forEach(old=>{const script=document.createElement("script");script.textContent=old.textContent;document.querySelectorAll("[data-pr-visual]").item(document.querySelectorAll("[data-pr-visual]").length-1).append(script)})}'

ALL_CHART_KINDS = ("bar", "line", "scatter")
ALL_CHART_AXES = ("x", "y")
CHART_Y_AXIS = "y"
METRIC_SOURCE_INDEX = "source"

PYTHON_LINE_FIELD = "python_line"
PYTHON_ARGUMENT_FIELD = "argument"
PYTHON_ELEMENT_FIELD = "element"
CHART_X_AXIS = "x"
ALL_CHART_BASES = ("captured", "source-example")
MAXIMUM_EMBEDDED_BARS = 8
ALL_CHANGE_SIDES = ("before", "after")
SIDE_HEADING_PATTERN = r"^{side}\s*:\s*"
SIDE_SELECTOR = "[data-{side}]"
ALL_EMBEDDED_CHART_FIELDS = ("title", "caption", "x_label", "y_label", "points")

DASHBOARD_SCREENSHOT_NAME = "dashboard.png"
MAXIMUM_DASHBOARD_HEIGHT = 120

DASHBOARD_SELECTOR = ".tabs"
