---
name: mod-playbooks
description: Drive Claude Code mod screens and verify captures.
disable-model-invocation: true
---

| Goal | Route | Reference |
| --- | --- | --- |
| Say how a mod looks in the desktop app | Run the app itself. This is the one way to make that claim | [mod-in-desktop-app](../mod-in-desktop-app/SKILL.md) |
| Test a mod, or check a fix, with no person | Drive it in a pseudo-terminal and read the captures | [cloud-drive.md](references/cloud-drive.md) |
| Let the operator watch the mod on their own screen | Open a desktop window from a Remote Control session | [desktop-window.md](references/desktop-window.md) |
| Prove what the operator's window shows | Capture that window to a PNG | [desktop-capture.md](references/desktop-capture.md) |

When the mod's repository ships a driver and playbooks, use them first. Look for a `drive.mjs` beside
a `playbooks/` folder and a playbook guide in its docs. Read the guide, run the matching playbook, and
add a playbook for any new screen you test.

Inspect text and PNG captures, including failure.png on errors. Terminal routes use a mock model. Desktop windows are for observation only. Screens needing the operator's account, files or network stay on the desktop.
