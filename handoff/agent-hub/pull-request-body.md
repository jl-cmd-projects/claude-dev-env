## What this does

The agent hub now lists sessions from every account on the computer. Before, it read only the main account and the current one.

## Big picture

```mermaid
%%{init: {"themeVariables": {"fontSize": "15px"}, "flowchart": {"nodeSpacing": 8, "rankSpacing": 22, "padding": 8, "diagramPadding": 6}}}%%
flowchart TD
  SP(( )) ~~~ S1
  S1("All accounts") --> H("<b>THIS CHANGE</b><br/>Find sessions")
  H --> S2("Hub page")
  S1 ~~~ R
  R("<b>Started by</b><br/>Hub start") -.-> H
  style SP fill:none,stroke:none,color:transparent
  classDef stage fill:#1e293b,stroke:#64748b,color:#e2e8f0
  classDef here fill:#b45309,stroke:#fbbf24,stroke-width:3px,color:#ffffff
  classDef start fill:#1e3a8a,stroke:#93c5fd,color:#ffffff
  class S1,S2 stage
  class H here
  class R start
```

<table width="100%">
<tr><td width="300" align="center">🧭 <b>Path</b></td><td width="700">All accounts → find sessions → hub page. Started when the hub starts.</td></tr>
<tr><td width="300" align="center">🚩 <b>Today</b></td><td width="700">The hub showed 42 of 83 recent sessions.</td></tr>
<tr><td width="300" align="center">✅ <b>After</b></td><td width="700">The hub shows all 83 with no extra settings.</td></tr>
</table>

<details><summary>Full detail</summary>

## Why

Jon uses several accounts, and the hub must work whichever one an agent runs under.

## Proof in practice

- Live on Jon's Windows computer, with no options: the released hub listed 42 sessions and this version listed 83. A separate count of the session files for all accounts gave 83.
- A live Claude session in a hidden terminal asked permission to run a command. The hub showed it as needs you, then as working within a second of the approval. Its next permission prompt showed as needs you again. The page, captured in headless Chrome at desktop and phone width, showed the red banner.
- All 24 hub tests pass. The new test fails against the released server. It also adds an account while the hub runs and sees its session appear.

## Risk

Low. The hub opens more session files on each scan. Naming folders by hand still reads only those folders.

## How to revert

Revert this pull request.

</details>

## Request

- The hub must work regardless of the account used, starting on the desktop.
- Prove it with a live test.

<details><summary>Jon's words, cleaned</summary>

It should be session independent: I may use different accounts in here. It needs to work regardless of the account used.

The live test to prove that it works as it should work is 100 times more important to me.

</details>

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_0179NMmPdV9a4BBiVZHfN5Js
