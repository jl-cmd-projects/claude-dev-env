# Desktop app band

The desktop app has its own renderer for what a mod draws above the message box. It can drop colors, marks and bars that the mod asked for, while every test of the mod passes. This driver runs the app itself and saves its window.

It is the one way to claim what a mod looks like in the desktop app. A picture drawn from the mod's tree, a page that copies the app's styles, or a test that reads the tree says nothing about the app.

## Sub-features

- `app-releases` runs three of Anthropic's own Linux releases of the app, because the app has drawn a Button three ways.
- `app-words` counts the words, marks and filled bars that the mod asks for in each color, and the ones on screen. Each pair of counts must match, and a color nobody asked for fails.
- `app-steps` makes tool calls, such as `TaskCreate`, through Claude Code's own tools, so a mod that draws steps has steps to draw.

| Release | What it draws inside a `Button` |
| --- | --- |
| 6.28899.6 | the `label` alone, with no color, mark or bar |
| 18.35363.2 | `Text` children in color; a `Box` or a bar is dropped |
| newest | `Text` and `Box` children |

A mark or bar beside the Button, outside it, shows in all three.

## How to get to it (user POV)

- Install a mod that draws above the message box, open the Code tab in the desktop app, and send a prompt.

## Driving it with verify-desktop-app

Preconditions:

- 64-bit Linux, with `claude` on `PATH`. No sign-in is needed, and a run uses no plan quota.
- `sudo apt-get install -y xvfb openbox xdotool imagemagick dbus libgtk-3-0t64 libnotify4 libnss3 libxtst6 libsecret-1-0 libpipewire-0.3-0t64 fonts-noto-color-emoji`
- `node .agents/skills/verify/scripts/verify-desktop-app.mjs doctor` prints `Doctor command: ready`.

- **Run the mod.** Run `node .agents/skills/verify/scripts/verify-desktop-app.mjs run --mod packages/<mod>` from the repository root. It takes about two minutes. The first run downloads three app releases of about 200 MB each and keeps about 3 GB in `~/.cache/claude-desktop-app`. On a pass, the exit code is `0` and the output holds `<mod>: 3/3 app releases show the words, marks and bars asked for in each color`, then the evidence folder. Without `--mod`, it runs every package that has an `e2e/desktop-app.json`.
- **Give the mod its steps.** Write them in the mod's own `e2e/desktop-app.json`. The file holds a list of tool calls, each with `tool` and the tool's own inputs: `[{ "tool": "TaskCreate", "subject": "Read the notes", "description": "Read the notes" }]`. The picture is taken after the last call ends. Calls that take over two minutes in all fail the run.
- **Read `app-words`.** A line such as `FAIL success: the mod asks for 13, the app shows 1` names the color the app lost. `text` holds the uncolored words and `inactive` the dim ones, so a lost color shows there too, as words the mod did not ask for. A line that starts with `bar` counts filled bars.
- **Look at each picture.** Open every `<mod>/<release>.png` in the evidence folder and compare it with what the mod should show. The driver counts words. It cannot read them, and it passes two marks with swapped colors, a word cut short, an emoji of two parts such as `🚬` or two touching marks in colors the driver does not know, either one in place of a lost emoji, a last word the app turns into `…`, bold or larger text drawn plain, and a wrong layout.
- **Proof.** Keep the printed evidence folder. It holds the pictures and `proof.json`, with the tree Claude Code sent to each release. When one release cannot run, its error is in there too, and the others still run. When the first run cannot download the app or Claude Code, every release holds that error. When the package index itself cannot be read, the run stops with that error and writes no `proof.json`.
- **Compare words with care when the mod has a running clock.** The output then says that the mod kept changing. The counts still match the picture, and a word in the tree can be a moment older or newer than the one on screen.

## Gotchas

- The two pink lines are the driver's own. They mark where the mod's row begins and ends.
- The newest app asks a new user what work they do. The throwaway home holds a settings file like the one an earlier run leaves, so the app opens a session at once.
- The driver reads only the row above the message box. For a pane, a status line or a message row, teach the driver to read that place first.
- The prompt goes to an address where nothing answers, so the turn stays in progress. The mod, Claude Code and the app are the shipped ones, and no reply is made up. A state that needs a finished reply is out of reach.
- Releases before the newest run on the Claude Code build that the newest one downloads. The proof names it.
- A band taller than its limit scrolls, and the run fails. A word the app splits over two lines fails the count as well. Keep the steps in `e2e/desktop-app.json` short enough to fit.
- The app loads its screens from its own package here. The app that a signed-in person runs loads them from claude.ai, so it can be newer or older than the release number says. The three releases cover the older ways it drew a Button. A newer way shows up here once Anthropic publishes a release with it.
- A color name, element or color-changing prop the driver cannot count, such as `underline` or a border, fails with `is not counted yet` or `is not measured yet`. For a color, draw a `Box` with that `backgroundColor`, read its color from the picture, and add it to `THEME` in `desktop-app/colors.mjs`.
- Words in `promptBorder` fail with `too pale to count`. A bar in that color counts.
- A mod that changes how many words, marks or bars it asks for more often than every two seconds can fail, because the picture must fall between two trees that ask for the same counts.
- Some correct drawings fail the count: a bar at 0% or 100% of its track, two bars of one color that touch, a bar under 0.3 high, `█` or `■` as text, a pale, black or blue emoji such as `❔`, `⬛` or `🔵`, and two `Text` neighbors with no gap between them. Give the test mod steps that avoid them.
- When a Button has children, give them every word of its `label`. An older app draws the label in their place, and the counts could then match by chance.
