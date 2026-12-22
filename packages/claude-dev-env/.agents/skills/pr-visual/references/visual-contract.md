# Visual contract

Give the viewer the changed behavior within a glance. `assets/viewer.html` owns the look; the scene chooses the composition for each PR.

## The page

- The band states the PR number, its observed state and changed file count, the headline (under 50 characters) and one sentence of purpose. Before and after sit under it, then the map, then three short notes.
- A batch of scenes gets one selector button each. A single scene shows no selector. Keep charts out of the selectors, and avoid chart galleries, large preview tiles and a summary plot above the flow.
- Every node opens a docked, nonmodal detail panel beside the map, which stays usable. Below 700 pixels the panel sits above the map. Map and panel scroll on their own inside a bounded workspace.

## The map

- Place nodes on a 1440 wide canvas, centers between x=60 and x=1380 and y=200 and y=760. The viewer crops the map to what is drawn. Keep labels and arrows apart. Main labels fit two lines of 22 characters.
- Colors follow the node kind: `blue` for an entry, `green` for a processing step, `lime` (solid green) for an outcome, `orange` or a `decision` diamond for a conditional branch. A color always comes with a label or shape. A green route means implemented behavior. It says nothing about CI results.
- Follow the code's own structure. A linear dependency fix can have two lanes. A running sampler needs the next-pass loop and its finish transition. A compatibility change needs old and new input branches. A capture command needs repeated angles and a blocked outcome. Include only branches supported by source.
- A flow step can hold a small chart. Its panel shows the fuller chart.

## The detail panel

- A node's panel starts with its chart, if any, and a mini-diagram of that step's mechanism. Author its two to six labels from the reviewed code. Do not infer steps from the node title or force alternative branches into a sequence.
- Exact explanation and sources sit in a fold that closes again on every new view. Buttons lead to neighboring nodes in the main graph.
- Summary vs code and Review notes show their paragraphs at once. Put missing source and incomplete coverage in the review notes.
- Local output holds source excerpts and the original summary. Hosted output (`--links-only`) drops both and keeps the source links.
- Closing returns focus to what opened the panel, and Escape closes it.

## Inside a host page

The viewer is a widget that other pages mount, so its style lives under its own root and repeats the Docket kit's color values there. Scope every selector and DOM query to the widget root, and give SVG symbols and control ids a prefix per instance. A second widget on the page must not change the first widget or the host. The widget follows the page's `data-theme` or the reader's system for light and dark, and takes no text color, opacity or shadow from the host.

## Check

`scripts/verify.py` drives every node, its mini-diagram, its first neighbor jump, every fold, panel, zoom and keyboard step, both color schemes under a hostile host theme, two widgets on one page, and the phone layout. Then open its screenshots at 1440 pixels with the panel open and closed, and read every title, label and connection.
