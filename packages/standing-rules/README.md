# standing-rules

- Checks each message a project thread or coordinator sends its user, and refuses a needless ask, an offer to waive a fixable check, or an apology in place of a fix. Claude Code prints the prompt of a check that refuses, so it names no terminal tool.
- Prints [principles.md](principles.md) at the start of a session whose installed `CLAUDE.md` and correction rule lack any line of it.

The `claude-dev-env` installer adds it, unless `--no-standing-rules` or `CDE_INSTALL_STANDING_RULES=0` turns it off. A project coordinator does not run that installer, so add the `jl-cmd-projects/claude-dev-env` marketplace and this plugin to the claude.ai account.
