# html-plan page template

Build a multi-part plan or evidence from the html-plan skill. Every other page picks its template from the [page chooser](../artifact-page/README.md). Load [`house.css`](house.css) from this folder after the plugin's `htmlplan.css`.

## Get the skill

The html-plan plugin is the upstream source, and it stays read-only. Keep every local change in this folder.

1. When the plugin is installed, run `/html-plan` or load the `html-plan` skill.
2. When it is not installed, clone the source read-only and read the skill from it:

   ```
   git clone --depth 1 https://github.com/anthropics/claude-plugins-community <scratch folder>
   git -C <scratch folder> checkout f60f0454df3045f724c43c6346ec80bdcc3472b2
   ```

   Read `html-plan/skills/html-plan/SKILL.md`, then `references/blocks.md` and `examples/scheduled-send.html` beside it. Link `runtime/htmlplan.css` and `runtime/htmlplan.js` from the page, and run `runtime/pack.mjs` to inline them.
3. To install the plugin, run `claude plugin install html-plan@claude-community`. The person who owns the environment approves this step.

Codex reads the same `SKILL.md` from the clone in step 2.

## House layer

`house.css` loads after `htmlplan.css` and gives the page the [kit's](../../../.agents/skills/_shared/board/kit.css) look (`~/.agents/skills/_shared/board/kit.css` after a default install, or the same place inside a named profile's own `.agents` folder): its colors, type and top band in light and dark, text at 16px or larger, and 7:1 contrast. The labels inside a `doc-machine` diagram keep the plugin's size, because it draws the boxes and arrows to fit them.

Add this font link before it, then paste it into a `<style>` block after the plugin stylesheet, or link it beside the page:

```html
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@500&family=IBM+Plex+Sans:wght@400;600&family=Newsreader:opsz,wght@6..72,500&display=swap">
```

## Republish a page

A page a person reads more than once follows [Republish a page](../artifact-page/README.md#republish-a-page): rebuild it from the current state, show each item once, and publish to the same link. The publish gate refuses a repeated image or a second link.

## Check before publishing

Render the page at 390px in light and dark. Every text node holds 7:1 contrast against its painted background, and is 16px or larger outside a `doc-machine` diagram. The page has no console errors and no horizontal scroll.
