# Helper commands

Local verification helper (`packages/session-strip/.agents/skills/verify/scripts/verify-session-strip.mjs`):

```powershell
node packages/session-strip/.agents/skills/verify/scripts/verify-session-strip.mjs doctor
node packages/session-strip/.agents/skills/verify/scripts/verify-session-strip.mjs run --feature status
node packages/session-strip/.agents/skills/verify/scripts/verify-session-strip.mjs run --feature moves
node packages/session-strip/.agents/skills/verify/scripts/verify-session-strip.mjs run --feature press
node packages/session-strip/.agents/skills/verify/scripts/verify-session-strip.mjs run --feature secrets
node packages/session-strip/.agents/skills/verify/scripts/verify-session-strip.mjs run --feature plugin
node packages/session-strip/.agents/skills/verify/scripts/verify-session-strip.mjs run --feature all
```

Desktop-app visual helper (`packages/claude-dev-env/.agents/skills/mod-in-desktop-app/scripts/verify-desktop-app.mjs`, 64-bit Ubuntu 24.04+ or Ubuntu CI):

```bash
node packages/claude-dev-env/.agents/skills/mod-in-desktop-app/scripts/verify-desktop-app.mjs doctor
node packages/claude-dev-env/.agents/skills/mod-in-desktop-app/scripts/verify-desktop-app.mjs run --mod packages/session-strip --out /tmp/session-strip-desktop
```
