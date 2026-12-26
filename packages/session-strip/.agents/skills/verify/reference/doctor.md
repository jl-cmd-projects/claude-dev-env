# Doctor checks

`node packages/session-strip/.agents/skills/verify/scripts/verify-session-strip.mjs doctor` is read-only and writes zero files. It verifies:

- Node.js version is 22 or newer.
- `claude` CLI is on `PATH` and prints its version.
- `packages/session-strip/.claude-plugin/plugin.json` exists and has a version string.
- `packages/session-strip/e2e/desktop-app.json` exists and parses cleanly.
- `fast-check` availability in `packages/session-strip/node_modules` for property tests.
- Host capability for `mod-in-desktop-app` (64-bit Linux with `claude`, `convert`, `curl`, `dbus-run-session`, `dpkg-deb`, `import`, `openbox`, `Xvfb`, `xdotool`), or reports that visual desktop-app proof is delegated to Ubuntu CI (`Mods in the desktop app (ubuntu)`).
