---
name: pr-visual
description: Visualize GitHub pull requests or tracker epics from captured code and linked issues.
disable-model-invocation: true
---

Use read-only GitHub access. No PR execution or remote changes. Keep private snapshots in separate run directories.

- `python <skill-root>/scripts/collect.py <PR-or-issue-URL> --out <run-dir>/evidence`. Trace the summary against changed code, callers and tests at that head. Resolve missing source or disclose [coverage limits](references/evidence.md).
- Build a [scene](references/scene-contract.md) with immutable line evidence per node, using [visual](references/visual-contract.md) and [chart formats](references/formats.md). For trackers, batch linked PR scenes with the issue board. Place each node in one lane and cite captured records. Use JSON pointers for tracker counts.
- `python <skill-root>/scripts/render.py <scene.json> --out <run-dir>/visual.html`. For hosted display add `--links-only` to omit bodies and excerpts.
- `python <skill-root>/scripts/verify.py <run-dir>/visual.html --out <run-dir>/proof`. Inspect Chromium screenshots against source. Recheck state and head before delivery and recapture changed heads. Display the result or return HTML. For Pages verify the `create_page_visualization` embed by readback.
