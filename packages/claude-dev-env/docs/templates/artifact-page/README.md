# Artifact page template

Three templates live here. Pick the one that fits the ask before you write a line.

| Ask | Template |
|---|---|
| A status or progress report on one piece of work: what is done, where it is stuck, and what comes next. Prefer it for every such report unless the person asks for another shape | `status-flowchart.html` |
| A tracker, board, review page or dashboard that lists many items for people to read and click | [`template.html`](template.html) |
| A picture of how things connect: a map, a flow, who calls what, old next to new. Also any ask for "only visuals" or "no words" | [`diagram.html`](diagram.html) |

`diagram.html` draws the content in inline SVG: boxes for things, arrows for links, and color for state. Labels are a few words. Text in bordered cards is a tracker, so it never answers a visual-only ask.

Show a diagram whole when the page opens, scaled to the page width. Never put a diagram in a box with a fixed or maximum height, because the reader then sees only part of it. A wide diagram may add a full-size button that lets the page scroll.

`status-flowchart.html` reads left to right. Done steps are green boxes, each yes-or-no check is a diamond, a stuck step is an amber box under its check with a dashed recheck loop back to it, and the next step is a dashed box. A click on any shape opens its detail from the `detail-data` block below the chart. Replace the `<title>`, the `h1`, the svg `aria-label`, the shapes, the arrows and the `detail-data` entries with the work being reported. Keep each label to three words or fewer, in plain words with no abbreviations or item numbers.

## The kit

[`kit.css`](kit.css) is the shared look for these pages: colors, type, buttons, cards and the five states. Each color holds a light and a dark value as `var(--light, #fff) var(--dark, #000)`, and the page's theme picks one. To give a page this look, write `<style data-kit="docket">`, paste the file on the next line, close it with `</style>`, and put the page's own styles in a second `<style>`. A template with no such block still has its older look. `scripts/repository_policy.py` compares text and never parses the page: `data-kit` may appear in an `.html` file only as part of that exact block, comments included.

The five states keep one name, class and shape on every page: `you` (Needs you), `stuck` (Stuck), `moving` (Moving), `done` (Done), `idle` (Not started).

## Before you publish

Render the page and look at the screenshot before you publish. Headless Chromium renders at least 500 pixels wide, so take the screenshot at 800 wide.

`template.html` is the reference page for any artifact an agent builds: a tracker, a board, a review page, a dashboard. Start from it, keep its structure and house style, and replace the sample data and the parts the new page does not need.

## What it demonstrates

| Part | How the template does it |
|---|---|
| One file | The page, its styles, its script and its data live in one HTML file. It opens with no build step and no companion files. |
| Data block | The sample data sits in `<script type="application/json" id="tracker-data">`. Swap that block for new data. Escape every `</` inside it as `<\/`. |
| One entry per item | `items` is an object keyed by item id, so each item has one entry. When two entries share a key, the page keeps the last one and drops the first with no error, so update an item's one entry in place. Each card carries its key as `data-item`. An item's status, warnings and links all sit on its one entry. |
| Board first | A board of colored lanes shows where every item stands. Each lane chip jumps to its card. |
| Picture cards | Each item is a card with a status band, a four-step progress track, a next-step line, a folded summary, links and a copy button. |
| Filters | Two tabs, a project filter row and a search box narrow the list. The tab and the filter persist per viewer through `localStorage`, wrapped in `try`. |
| Themes | Every color is a token on `:root`. Dark values apply under `prefers-color-scheme: dark` and under `data-theme="dark"`. |
| Phone width | One column, at most 640px wide, with a 16px side gutter and no horizontal scroll at 400px. |
| Readable text | Text is 16px or larger and uses the full text color. Gray stays on lines and borders only. Text holds a 7:1 contrast ratio against its background. |
| Touch targets | Buttons and chips are 40px or taller, with a visible focus ring. |
| Copy fallback | The copy button uses the clipboard API and falls back to a hidden text area, then says when the copy is blocked. |
| Review rounds | Only the parts changed since the viewer's last look carry a thin bar and a "Changed" label. [review-rounds.md](review-rounds.md) holds the data fields and behavior. |

## House rules for a page built from it

- A control that sends anything selects first, and a separate Send button confirms. A second tap on a picked answer clears it.
- A page that needs extra files publishes them beside the page through the Artifact `files` field, and links them by relative path.
- A page that needs live data or saved answers declares the matching runtime capability. `localStorage` holds only per-viewer conveniences.
- Render the page at 400px in light and dark, and exercise every control, before publishing.

## Convert an existing page

Ask an agent: "convert <artifact link> to our format."

1. Read the published page with the Artifact tool's `read` action, and keep its data and every working control.
2. Map each part to its piece in `template.html`: status groups to board lanes, records to picture cards, filters to tabs and chips, and the data to the JSON data block.
3. Apply the house rules above and the template's color tokens.
4. Check that text is 16px or larger, text contrast is 7:1 or better, and the page has no horizontal scroll at 390px, in light and dark.
5. Publish as [Republish a page](#republish-a-page) says.

## Republish a page

A page a person reads more than once shows one current state at one link. This holds for every page built from any template here, and for a page built by hand.

- **Rebuild on each publish.** Make the page again from the current state on each publish. A new result takes the place of the entry it updates. A section added for one round of feedback, such as a second list of the same screens under a warnings heading, leaves the reader with two entries and no way to tell which is current.
- **Each item once.** One entry per item, with its status and every warning that names it on that entry. To show several draws of one screen, give each draw its own image and its own entry. Show a baseline once, at the head of the row of its variants. Give a thumbnail's full view a closed `<details>` or `<dialog>`, or zoom the one image with CSS.
- **Replaced content leaves the page.** Remove a count, a note or a section that a newer result replaced. The page holds no history of what it said before.
- **State what it shows and when.** A line at the top names the run or source the page shows and the time it was updated.
- **One link.** Pass the page's link as `url` on every publish after the first. Write the link into the page as `<meta name="artifact-link" content="<link>">`, so it travels with a copy of the file. `session/artifact_link_record.py` also writes it to `<page file>.artifact-link.json` beside the page after each publish.

`blocking/artifact_current_page_gate.py` renders each page publish and refuses one that draws an image twice, draws two elements with one `data-item` key, or passes no `url` for a page with a recorded link. The refusal names the item or the link. An image up to 64 pixels on a side is an icon and may repeat. The gate cannot see a repeated item that has no image and no `data-item` key, so give each card of a hand-built page a `data-item` key.
