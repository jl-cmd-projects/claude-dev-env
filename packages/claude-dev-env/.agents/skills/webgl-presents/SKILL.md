---
name: webgl-presents
description: Build a self-contained WebGL2 HTML presentation with deterministic frame checks.
disable-model-invocation: true
---

Use the [engine contracts](references/engine-architecture.md) for scenes, beats, keyboard controls, GPU text, transitions and optional audio. Load embedded fonts before measuring. Blend in linear light and encode once. Park inactive render targets at 2x2 to avoid GPU context loss. Refresh glyph atlases after DPI changes. Return true on consumed pointer-down events to prevent accidental slide changes.

Bundle JavaScript as an inline-safe IIFE. Run `python3 /path/to/webgl-presents/scripts/bundle_single_html.py --js deck.js --output deck.html` with optional `--css`, `--fonts-dir` and `--assets-dir`.

Run the same script with `--validate-only deck.html` and verify offline playback in the network log. Open `?headless&quick`, await `window.ready` and use `window.__deck.test` to seek each scene and beat, check transitions and measure GPU time with `perf`. Inspect frames, console and shader logs.
