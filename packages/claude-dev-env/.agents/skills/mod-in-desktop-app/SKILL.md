---
name: mod-in-desktop-app
description: Shows how a mod (a Claude Code plugin with a hooks module) looks in the Claude desktop app. Runs Anthropic's own Linux releases of the app with no sign-in, loads the mod from its folder, and saves the app's window as a picture. Use before you say how a mod looks in the desktop app, after you change what a mod draws, or when asked for a screenshot of the Claude desktop app.
---

# A mod in the desktop app

The desktop app has its own renderer for what a mod draws. It can drop colors, marks and bars that the mod asked for, while every test of the mod passes. The driver in this skill runs the app itself and saves its window.

This is the one way to claim how a mod looks in the desktop app. A picture drawn from the mod's tree, a page that copies the app's styles, a terminal capture, or a test that reads the tree says nothing about the app.

It works for a mod in any repository. It needs no account and uses no plan quota. Never sign in to the app, and never capture or drive the user's own computer for this.

## Launch

You need 64-bit Ubuntu 24.04 or later, such as a cloud session, with `claude` and Node.js 22 or later on `PATH`. The network must allow `downloads.claude.ai`. Install the programs that open and save a window. Leave out `sudo` when you are root:

```bash
sudo apt-get update
sudo apt-get install -y xvfb openbox xdotool imagemagick dbus libgtk-3-0t64 libnotify4 libnss3 libxtst6 libsecret-1-0 libpipewire-0.3-0t64 fonts-noto-color-emoji
```

The driver starts the app for you on each run. The first run downloads three app releases of about 200 MB each and keeps about 2.3 GB in `~/.cache/claude-desktop-app`.

## Doctor

```bash
node "${CLAUDE_SKILL_DIR}/scripts/verify-desktop-app.mjs" doctor
```

Continue when it prints `Doctor command: ready`. It changes nothing, and it names each program that is missing. `${CLAUDE_SKILL_DIR}` is the folder that holds this file.

## Drive

Set `mod` to the folder that holds the mod's `.claude-plugin/plugin.json`, and `evidence` to a folder for the pictures:

```bash
mod=packages/session-strip
evidence=/tmp/mod-evidence
node "${CLAUDE_SKILL_DIR}/scripts/verify-desktop-app.mjs" run --mod "$mod" --out "$evidence"
```

A run takes about two minutes once the releases are downloaded. On a pass, the exit code is `0` and the output ends its count with `3/3 app releases show the words, marks and bars asked for in each color`.

- **Give the mod something to draw.** When a mod draws only after a tool call, list the calls in the mod's own `e2e/desktop-app.json`. Each entry has `tool` and that tool's inputs, such as `[{ "tool": "TaskCreate", "subject": "Read the notes", "description": "Read the notes" }]`. Claude Code runs them with its own tools, and the picture follows the last one.
- **Run one release.** Add `--app <version>`. You can repeat it.
- **Run every mod of a repository.** Leave out `--mod` and start from the repository root. Each `packages/<mod>` with an `e2e/desktop-app.json` runs.

The [feature map](features/README.md) says which places in the window the driver reads.

## Evidence

Open every picture before you say how the mod looks. [The evidence folder](reference/evidence.md) says where each picture is and gives the commands that make it small enough to read.

## What you must judge by eye

The two pink lines are the driver's own. They mark where the mod's row begins and ends. Compare what stands between them with what the mod should show.

The driver counts words, marks and bars by color. It cannot read them, so it passes each of these:

- two marks with swapped colors, or a word cut short
- a last word that the app turns into `…`
- bold or larger text drawn plain
- a wrong layout
- an emoji of two parts such as `🚬`, or two touching marks in colors that the driver does not know, in place of a lost emoji

Some correct drawings fail the count. The [gotchas](features/above-prompt-band.md#gotchas) list them.

## App releases

The app has drawn a `Button` three ways. Each run uses the last release of each earlier way, and the newest release in Anthropic's package index, because a person can still have an older one.

| Release | What it draws inside a `Button` |
| --- | --- |
| 6.28899.6 | the `label` alone, with no color, mark or bar |
| 18.35363.2 | `Text` children in color; a `Box` or a bar is dropped |
| newest | `Text` and `Box` children |

A mark or bar beside the `Button`, outside it, shows in all three.

## Cleanup

The driver stops every program that it started and removes the throwaway home, on a pass, a failure or a stop. It keeps the evidence folder and the download cache.

## Limits

- The driver reads the row above the message box and no other place.
- The mod, Claude Code and the app are the shipped ones, and no reply is made up. A state that needs a finished reply is out of reach.
- The app loads its screens from its own package here. The app that a signed-in person runs loads them from claude.ai, so it can be newer or older than its release number says. The three releases cover the older ways it drew a `Button`. A newer way shows up here once Anthropic publishes a release with it.
- Releases before the newest run on the Claude Code build that the newest one downloads. `proof.json` names it as `engine`.

## More

- [When a run fails](reference/driver.md#when-a-run-fails) says what each error means.
- [The driver](reference/driver.md) says how it starts the app with no sign-in. Read it before you change the driver or need the app for another check.
