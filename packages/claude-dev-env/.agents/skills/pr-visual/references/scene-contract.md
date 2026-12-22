# Scene contract

The scene is the agent's source-backed interpretation. The renderer checks evidence locations and edge endpoints; it does not judge whether the prose correctly explains the code. Inspect that separately.

Each scene is a JSON object with these fields.

| Field | Value |
| --- | --- |
| `snapshot` | Relative path from scene file to collector snapshot.json. |
| `tab` | Short topic name for the gallery tab. |
| `title` | Diagram headline, under 50 characters. |
| `subtitle` | One sentence describing the change. |
| `before`, `after` | Short statements beginning BEFORE and AFTER. |
| `alt` | Text description of the flow and branches. |
| `groups` | Optional array of `{x,y,w,h,label}` frames. |
| `nodes` | Positioned semantic nodes, specified below. |
| `edges` | Routed connectors, specified below. |
| `notes` | Three objects with `label` and two short `text` lines. |
| `comparison` | Paragraph strings comparing the captured summary with the code. |
| `review` | Paragraph strings stating review scope, supported concerns, and evidence limitations. |

Each node contains `id`, `x`, `y`, `label` as an array of short lines, `icon`, `kind`, `detail` as paragraph strings, and nonempty `sources`. Optional `sub` is an array of short secondary lines. Available icons are the symbol IDs in `assets/icons.symbols`. Kinds are `blue`, `green`, `lime`, `orange`, the empty string, or `decision`.

Each source contains `path`, one-based `line`, optional inclusive `end`, and optional `side`, either `head` or `base`. Source lines come from captured files. Store additional unchanged caller source in the snapshot's matching side directory. Record its retrieval and hash when adding it. The renderer derives immutable GitHub links and embeds the excerpt. Never put raw HTML in a label or detail.

Every node also needs a `drilldown` object with a `title` and two to six `steps`. Each step has `label` as an array of short lines, `icon` from the icon symbols, and optional `kind`. The labels explain the mechanism supported by that node's sources. The renderer stacks the steps in one column, and draws every branch as a line down the right side. By default it connects consecutive steps. Optional `edges` can replace that sequence with explicit zero-based `from` and `to` indices, optional `kind`, and an optional short `label`. Do not connect alternative outcomes as if both execute in sequence. Related-step buttons come from neighboring nodes in the main graph.

The panel shows the drilldown first. Its `detail` paragraphs and `sources` remain in a collapsed disclosure. Changing nodes resets that disclosure. Mini-diagram wording is authored interpretation and needs the same source review as the main diagram.

Each edge contains `from`, `to`, `path`, and `kind`. Use SVG path coordinates for `path`. Kinds are `green`, `orange`, `dotted`, or the empty string. Optional `label` needs `x` and `y` for its position. Draw connections to the edge of each node shape. A dotted connector can show a supporting measurement or a repeat schedule. Label that relationship so it cannot imply execution ordering.

See `fixtures/*.scene.json` for synthetic flow and chart instances. Write a fresh scene when the PR changes.

## Charts

Add `chart: {"kind": "bar", "x_label": "Sample", "y_label": "Duration (ms)"}`. Supported kinds are `bar`, `line`, and `scatter`. Keep `edges` empty unless a separate code relationship needs related-node navigation. Chart nodes use the same evidence and drilldowns; their layout coordinates are ignored.

Each chart node has `metrics.y: {"source": 0, "pointer": "/samples/0/duration_ms"}`. The source index refers to that node's `sources` array. The pointer resolves a number from the captured JSON file. Line and scatter nodes also require `metrics.x`. Author-entered coordinates, booleans, missing values, NaN, and infinity are rejected. Missing values must be disclosed and omitted, never filled with zero. Bar charts include zero; line points sort by numeric x. Do not connect across a known missing interval: use scatter or separate scenes. Units belong in axis labels. Keep a chart to a readable number of points; use separate scenes for different series.

## Charts inside step cards

Flow nodes with `chart` render a small chart inside their step card. Opening the step shows a fuller chart in its expansion, followed by the mechanism diagram and evidence. Other nodes keep the visual contract's circles and decisions.

Embedded charts contain `kind`, `title`, `basis`, `caption`, `x_label`, `y_label`, and nonempty `points`. Optional `unit` supplies the short unit label on the flow card. Each point has `label` and `metrics.y`. A bar chart holds at most 8 points, so split a longer series across steps. When labels do not fit under the bars on the card, each bar shows the part that differs, or its number, there and in the panel. The panel then lists the whole labels. Values too wide for the bars move to that list too. When points stand too close for their numbers, the panel lists each point's x and y. Numeric x is optional and defaults to the one-based point order. Use explicit numeric x references for scatter. Metric source indices refer to the owning node's sources.

Set `basis` to `captured` for observed data or `source-example` for configured values and test fixtures. Keep that distinction in the caption. Numbers can use JSON pointers or passive Python literal references: `{"source": 1, "python_line": 75}` reads an assertion's literal expected number; `argument` selects a call's literal argument; `element` selects a tuple's literal element. The Python line must fall inside its cited source range. The extractor parses syntax without running PR code.

See `fixtures/integrated.scene.json` for a flow with a chart-bearing step and its expansion.
