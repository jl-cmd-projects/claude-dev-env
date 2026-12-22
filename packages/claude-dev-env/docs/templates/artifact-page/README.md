# Artifact page template

Two templates live here, and the work tracker is built from the shared board. Pick the one that fits the ask before you write a line.

| Ask | Template |
|---|---|
| A status or progress report on one piece of work: what is done, where it is stuck, and what comes next. Prefer it for every such report unless the person asks for another shape | `status-flowchart.html` |
| A tracker, board, review page or dashboard that lists many items for people to read and click | The work tracker, built from a JSON file: see [Fill in the tracker](#fill-in-the-tracker) |
| A picture of how things connect: a map, a flow, who calls what, old next to new. Also any ask for "only visuals" or "no words" | [`diagram.html`](diagram.html) |

`diagram.html` draws the content in inline SVG: boxes for things, arrows for links, and color for state. Labels are a few words. Text in bordered cards is a tracker, so it never answers a visual-only ask.

Show a diagram whole when the page opens, scaled to the page width. Never put a diagram in a box with a fixed or maximum height, because the reader then sees only part of it. A wide diagram may add a full-size button that lets the page scroll.

`status-flowchart.html` reads left to right. Done steps are green boxes, each yes-or-no check is a diamond, a stuck step is an amber box under its check with a dashed recheck loop back to it, and the next step is a dashed box. A click on any shape opens its detail from the `detail-data` block below the chart. Replace the `<title>`, the `h1`, the svg `aria-label`, the shapes, the arrows and the `detail-data` entries with the work being reported. Keep each label to three words or fewer, in plain words with no abbreviations or item numbers.

## The kit

[`kit.css`](../../../.agents/skills/_shared/board/kit.css) is the shared look for these pages: colors, type, buttons, cards and the five states. Each color holds a light and a dark value as `var(--light, #fff) var(--dark, #000)`, and the page's theme picks one. To give a page this look, write `<style data-kit="docket">`, paste the file on the next line, close it with `</style>`, and put the page's own styles in a second `<style>`. A template with no such block still has its older look. `scripts/repository_policy.py` compares text and never parses the page: `data-kit` may appear in an `.html` file only as part of that exact block, comments included.

The five states keep one name, class and shape on every page: `you` (Needs you), `stuck` (Stuck), `moving` (Moving), `done` (Done), `idle` (Not started).

## Before you publish

Render the page and look at the screenshot before you publish. Headless Chromium renders at least 500 pixels wide, so take the screenshot at 800 wide.

## Fill in the tracker

Write the tracker's data as JSON, starting from [`tracker.example.json`](../../../.agents/skills/_shared/board/tracker.example.json), then build the page:

```bash
node ~/.claude/skills/_shared/board/build_tracker.mjs --out page.html --state tracker.json
```

The builder writes one HTML file that holds the page, its styles, its script and the data.

- `items` is an object keyed by item id, so each item has one entry. When two entries share a key, the page keeps the last one and drops the first with no error.
- An item's state comes from `status` (`open`, `doing`, `blocked`, `done`) and `needs_you`. `card` says a card exists for it, which sets its step.
- `round`, `changed_round` and `changed_parts` mark what changed since the reader's last look, as [review-rounds.md](review-rounds.md) says.

## House rules for a page built from it

- Build a tracker with `build_tracker.mjs`. For another page, keep the kit's structure and house style.
- Keep the page, its styles, its script and its data in one HTML file that opens with no build step.
- Inside any JSON data block, write every `<` as `\u003c`. A label that holds `</script>` or `<!--` then stays text and cannot end or swallow the block.
- Text is 16px or larger at 7:1 contrast. Gray stays on lines and borders.
- Every button is 44px or taller, with a visible focus ring.
- A control that sends anything selects first, and a separate Send button confirms. A second tap on a picked answer clears it.
- A page that needs extra files publishes them beside the page through the Artifact `files` field, and links them by relative path.
- A page that needs live data or saved answers declares the matching runtime capability. `localStorage` holds only per-viewer conveniences.
- Render the page at 400px in light and dark, and exercise every control, before publishing.

## Convert an existing page

Ask an agent: "convert <artifact link> to our format."

1. Read the published page with the Artifact tool's `read` action, and keep its data and every working control.
2. Map each part to its piece in the tracker data: the records to `items`, and their groups to `owners`.
3. Apply the house rules above and the kit's color tokens.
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
