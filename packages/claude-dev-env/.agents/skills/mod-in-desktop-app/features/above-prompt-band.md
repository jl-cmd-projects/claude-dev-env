# Above the prompt

A mod that hooks `AbovePrompt` draws a row above the message box.

## Sub-features

- `app-releases` runs the [three default releases](../reference/driver.md#app-releases).
- `app-words` counts the words, marks and filled bars that the mod asks for in each color, and the ones on screen. Each pair of counts must match, and a color nobody asked for fails.
- `app-steps` makes tool calls, such as `TaskCreate`, through Claude Code's own tools, so a mod that draws steps has steps to draw.

## How to get to it (user POV)

- Install the mod, open the Code tab in the desktop app, and send a prompt.

## Driving it with verify-desktop-app

Preconditions: the doctor prints `Doctor command: ready`.

- **Run the mod.** Use the [run command](../SKILL.md#drive).
- **Read the counts.** `text` holds the uncolored words and `inactive` the dim ones, so a lost color shows there too, as words the mod did not ask for. A line that starts with `bar` counts filled bars.
- **Read a mod with a running clock with care.** The output says that the mod kept changing. The counts still match the picture, and a word in the tree can be a moment older or newer than the one on screen.
- **Proof.** Keep the [evidence folder](../reference/evidence.md). When one release cannot run, `proof.json` holds its error, and the others still run. When the package index cannot be read, the run stops with that error and writes no `proof.json`.

## What the count misses

Look for each of these in the picture, because the driver passes them:

- two marks with swapped colors, or a word cut short
- a last word that the app turns into `…`
- bold or larger text drawn plain
- a wrong layout
- an emoji of two parts such as `🚬`, or two touching marks in colors that the driver does not know, in place of a lost emoji

## Gotchas

- For a color that is not measured yet, draw a `Box` with that `backgroundColor`, read its color from the picture, and add it to `THEME` in `scripts/desktop-app/colors.mjs`. A prop such as `underline` or a border has no count.
- Words in `promptBorder` fail with `too pale to count`. A bar in that color counts.
- A word that the app splits over two lines fails the count. Keep the steps in `e2e/desktop-app.json` short.
- Some correct drawings fail the count: a bar at 0% or 100% of its track, two bars of one color that touch, a bar under 0.3 high, `█` or `■` as text, a pale, black or blue emoji such as `❔`, `⬛` or `🔵`, and two `Text` neighbors with no gap between them. Give the test mod steps that avoid them.
- When a `Button` has children, give them every word of its `label`. An older app draws the label in their place, and the counts could then match by chance.
