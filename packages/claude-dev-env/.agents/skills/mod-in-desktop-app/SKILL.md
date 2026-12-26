---
name: mod-in-desktop-app
description: Shows how a mod (a Claude Code plugin with a hooks module) looks in the Claude desktop app. Runs Anthropic's own Linux releases of the app with no sign-in, loads the mod from its folder, and saves the app's window as a picture. Use before you say how a mod looks in the desktop app, after you change what a mod draws, or when asked for a screenshot of the Claude desktop app.
---

# A mod in the desktop app

The desktop app has its own renderer for what a mod draws. It can drop colors, marks and bars that the mod asked for, while every test of the mod passes. The driver in this skill runs the app itself and saves its window.

This is the one way to claim how a mod looks in the desktop app. A picture drawn from the mod's tree, a page that copies the app's styles, a terminal capture, or a test that reads the tree says nothing about the app.

It works for a mod in any repository. It needs no account and uses no plan quota. Never sign in to the app, and never capture or drive the user's own computer for this.

## Launch

You need 64-bit Ubuntu 24.04 or later, such as a cloud session, with `claude` and Node.js 22 or later on `PATH`. The network must allow `downloads.claude.ai`. The driver starts the app for you on each run.

## Doctor

`${CLAUDE_SKILL_DIR}` stands for the folder that holds this file. Claude Code fills it in. In any other agent, such as Codex, write the full path of that folder in its place, here and in the run command.

```bash
node "${CLAUDE_SKILL_DIR}/scripts/verify-desktop-app.mjs" doctor
```

Continue when it prints `Doctor command: ready`. It changes nothing, and it names each program that is missing. It does not check the app's libraries or the emoji font. The command in [Install the programs](reference/driver.md#install-the-programs) adds all of these except `claude`.

## Drive

Set `mod` to the folder that holds the mod's `.claude-plugin/plugin.json`, and `evidence` to a folder for the pictures:

```bash
mod=packages/session-strip
evidence=/tmp/mod-evidence
node "${CLAUDE_SKILL_DIR}/scripts/verify-desktop-app.mjs" run --mod "$mod" --out "$evidence"
```

By default a run covers three app releases, because a person can still have an older one. It takes about two minutes once they are downloaded. On a pass, the exit code is `0` and the output ends its count with `3/3 app releases show the words, marks and bars asked for in each color`.

- **Give the mod something to draw.** When a mod draws only after a tool call, list the calls in the mod's own `e2e/desktop-app.json`. Either pass a plain JSON array of calls (`[{ "tool": "TaskCreate", "subject": "Read the notes", "description": "Read the notes" }]`) or an object `{ "prompt": "...", "files": { ... }, "allow": [...], "press": "active-move", "dark": true, "calls": [...] }`. Claude Code runs the calls with its own tools, captures the window, optionally clicks the active move button to capture `<release>-open.png`, and optionally runs `--force-dark-mode` to capture `<release>-dark.png`.
- **Run one release.** Add `--app <version>`, once for each release you want. The run then covers those alone, and a pass on one says `1/1`. Claim nothing about the others from it.
- **Run every mod of a repository.** Leave out `--mod` and start from the repository root. Each `packages/<mod>` with an `e2e/desktop-app.json` runs.

[App releases](reference/driver.md#app-releases) says what each of the three drops. The [feature map](features/README.md) says which places in the window the driver reads.

## Evidence

Open every picture before you say how the mod looks. [The evidence folder](reference/evidence.md) says where each picture is and gives the commands that make it small enough to read.

## What you must judge by eye

The two pink lines are the driver's own. They mark where the mod's row begins and ends. Compare what stands between them with what the mod should show.

The driver counts words, marks and bars by color, and it cannot read them. [What the count misses](features/above-prompt-band.md#what-the-count-misses) lists the wrong drawings that pass, and the [gotchas](features/above-prompt-band.md#gotchas) list the correct ones that fail.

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
