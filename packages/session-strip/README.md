# session-strip

A strip above the message box in Claude Code. It shows the steps of the session you are in and says whether the agent needs you, is working, stopped early, or is done. A question from the agent stays on screen until you answer it.

## Install

```
claude plugin marketplace add jl-cmd-projects/claude-dev-env
claude plugin install session-strip@claude-dev-env
```

A session that is already open picks it up after `/reload-plugins`.

## Test

```
claude plugin validate packages/session-strip
claude plugin test packages/session-strip
cd packages/session-strip
npm install
npm test
```
