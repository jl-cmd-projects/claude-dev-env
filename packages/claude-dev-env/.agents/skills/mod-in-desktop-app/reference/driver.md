# The driver

## Install the programs

These open and save a window. Leave out `sudo` when you are root:

```bash
sudo apt-get update
sudo apt-get install -y curl xvfb openbox xdotool imagemagick dbus libgtk-3-0t64 libnotify4 libnss3 libxtst6 libsecret-1-0 libpipewire-0.3-0t64 fonts-noto-color-emoji
```

The first default run downloads three app releases of about 200 MB each and keeps about 2.3 GB in `~/.cache/claude-desktop-app`.

## When a run fails

| Output | What to do |
| --- | --- |
| `FAIL success: the mod asks for 13, the app shows 1` | The app lost that color. Open the picture, then change the mod. [Reading the counts](../features/above-prompt-band.md#driving-it-with-verify-desktop-app) names each kind of line. |
| `the app drew no band above the message box, or cut it off so that it scrolls` | Check that the mod draws there. A band taller than its limit scrolls, so use fewer or shorter steps in `e2e/desktop-app.json`. |
| `the mod asked for nothing this check can count` | Add the tool calls that give the mod something to draw. |
| `is not counted yet`, `is not measured yet` or `too pale to count` | The driver does not know that color, element or prop. The [gotchas](../features/above-prompt-band.md#gotchas) say how to add a color. |
| `the app opened no window` | Run the [install command](#install-the-programs) again, then look for a missing library with `ldd ~/.cache/claude-desktop-app/<release>/usr/lib/claude-desktop/claude-desktop`. |
| `no session started` or `the tool calls did not end` | Open the picture that the line names. It shows where the app stopped. Tool calls get two minutes in all. |
| `a tool call failed` | Correct that entry in `e2e/desktop-app.json`. |
| `the mod kept changing what it asks for` | The picture must fall between two trees with the same counts. Leave more than two seconds between the mod's changes. |
| Another error, the same for every release | The first run could not download the app or Claude Code. Check that the network allows `downloads.claude.ai`. |

## App releases

The app has drawn a `Button` three ways. By default a run uses the last release of each earlier way, and the newest release in Anthropic's package index, because a person can still have an older one.

| Release | What it draws inside a `Button` |
| --- | --- |
| 6.28899.6 | the `label` alone, with no color, mark or bar |
| 18.35363.2 | `Text` children in color; a `Box` or a bar is dropped |
| newest | `Text` and `Box` children |

A mark or bar beside the `Button`, outside it, shows in all three.

## How the app starts with no sign-in

[app.mjs](../scripts/desktop-app/app.mjs) holds each step.

1. `releases` reads Anthropic's package index at `downloads.claude.ai`. `unpack` downloads a release, checks its SHA-256 and unpacks it with no install.
2. `makeHome` makes a throwaway home. Its settings name a model gateway at an address where nothing answers, so the app opens with no account and a prompt stays in progress.
3. `makeHome` copies the mod into a local plugin marketplace in that home and installs it with `claude plugin install`. A second plugin, the observer, draws the pink lines, makes the tool calls and saves the tree.
4. `startDisplay` starts `Xvfb`, a virtual display of 1400 by 1000 points at double scale. `openbox` manages the window.
5. `capture` starts the app with a `claude://code/new` link that opens a session and fills in the prompt. `sendPrompt` presses the keys.
6. `savePicture` saves the window with `import` once the tree holds still.

## Scenario file

When a mod draws only after a tool call, define `e2e/desktop-app.json` inside the mod folder. Two forms are accepted:

- **Plain call array:** `[{ "tool": "TaskCreate", "subject": "Read the notes", "description": "Read the notes" }]`. Uses the default prompt `"hello"` and captures `<release>.png`.
- **Scenario object:**

```json
{
  "prompt": "Ship the checkout page",
  "files": { "notes.txt": "Notes\n" },
  "allow": ["Read", "Bash(true)"],
  "press": "active-move",
  "dark": true,
  "calls": [
    { "tool": "TaskCreate", "subject": "Read the notes", "description": "Read the notes" }
  ]
}
```

`files` seeds files in the throwaway workspace (`$WORK` expands to that path inside `calls`), `allow` merges permission rules into the throwaway `.claude/settings.json`, `press: "active-move"` clicks the active move button and captures `<release>-open.png`, and `dark: true` relaunches with `--force-dark-mode` to capture `<release>-dark.png`.

## Helpers

- `scripts/verify-desktop-app.mjs` is the command. `doctor` and `run` are its two actions.
- `scripts/desktop-app/app.mjs` gets, starts and captures the app.
- `scripts/desktop-app/colors.mjs` counts what the mod asks for and what the picture shows.
- `scripts/desktop-app/observer/` is the plugin that runs beside the mod.
