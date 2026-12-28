# Phone-first GitHub posts

The layout and noise rules every pull request and issue body shares.

## Phone-first and dark-mode rules

Every section, table, and diagram must stay high-contrast in Dark Mode (`#0d1117`) and Light Mode (`#ffffff`) and readable without horizontal scrolling or zooming on a `390px` phone:

- **Zero gray or microscopic text.** Never use `<blockquote>` for callouts (GitHub Dark Mode dims blockquotes to muted gray). Use a bordered single-cell `<table width="100%">` notice box with a `<kbd>` label so text stays full foreground white. Avoid `<sub>` for captions; keep labels at normal body text size.
- **2-column tables, max.** Use `<table width="100%">` with pixel column hints summing to `1000` (`500 + 500` for a 2x2 metric grid, `340 + 660` for detail cards, `400 + 600` for evidence or acceptance scorecards, `320 + 680` for scope and risk cards, `300 + 700` for rollout or rollback steps) so every table locks flush edge-to-edge on desktop and never overflows horizontally on a `390px` phone.
- **Vertical Mermaid diagrams with top toolbar clearance.** GitHub overlays a floating zoom/pan/expand toolbar in the top-right corner of every Mermaid diagram, and scales wide horizontal diagrams down into tiny text on a phone.
  - Use vertical `flowchart TD` (natural width `<= 340px`, `fontSize: "15px"`) for problem flows, roadmaps, rollout stacks, and rollbacks.
  - Add an invisible top spacer node (`SP(( ))` or `SP[" "]` styled `fill:none,stroke:none` linked with `SP ~~~ FirstNode`) so GitHub's top-right controls sit in empty breathing room and overlap zero nodes.
  - Use saturated mid-tone fills with pure `#ffffff` text (`#1d4ed8` blue, `#6d28d9` purple, `#dc2626` red, `#15803d` green, `#334155` slate), never pale light-only pastel stickers.
- **Portrait transparent `xychart-beta` charts (when numbers compare cleanly).** Place the chart title in bold Markdown above the fence, set `xyChart: {width: 360, height: 260}` with vertical bars and open top-right headroom (`0 -->` above the tallest bar), set `"backgroundColor": "transparent"`, and omit `"theme"` so GitHub switches axis text cleanly between Dark and Light mode. Use strictly positive overlaid bar layers so no left-edge color stub renders.

## Zero machine noise in human sections

Noise is anything written for a machine: file paths, folder paths, function names, class names, flags, commit hashes, environment variables, package names, protocol names, internal test names, and raw command output.

Keep every one of those out of every human section, table, and diagram.
