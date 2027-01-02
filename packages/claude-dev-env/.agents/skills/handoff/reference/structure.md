# Handoff specification

This file owns the shape, language, and content rules for every handoff. Keep both the short top and the fold brief, clear, and written in plain language.

## Short top

1. **`## What this does`.** Write 1 to 3 short sentences, each 15 words or fewer, stating what the finished work achieves and who benefits. Keep file paths, backticks, code names, flags, URLs, commit hashes, and jargon out.
2. **Flowchart.** Add one ` ```mermaid ` fence starting with `flowchart TD` that shows the path from current state to done in plain labels. Use a diamond for a decision branch and the init line and colors from [the samples](sample.md).

Keep all text outside the `mermaid` fence and outside the fold at 80 words or fewer.

## The fold

Put every remaining section inside `<details><summary>Full detail</summary>`, in this exact order. Leave `open` off `<details>` and leave a blank line after `<summary>Full detail</summary>`.

1. **`## The goal`.**
   - State the broader class of problem this work solves, stepping back from a single reported symptom to the full pattern of failure it belongs to. Keep zooming out bounded to that problem class so unrelated work stays out.
   - Add a `Hard boundaries:` bullet list naming every constraint, invariant, and scope limit that holds under any solution.
   - Describe outcomes and boundaries only. Leave architecture, implementation steps, tool choices, models, and worker plans to the receiving session.
2. **`## Open route`.**
   - In 1 to 2 short sentences, give the receiving session full ownership of how to design, build, verify, and finish, including replacing or discarding prior attempts while keeping every hard boundary intact.
   - Leave out step-by-step build recipes, model or effort tables, worker schedules, benchmark links, and timing checklists.
3. **`## Where it stands`.**
   - State verified current status and exact measurements (each with its unit and sample size), plus what remains unproven.
   - For repository work, include current remote branch, commit, and pull request state.
   - For non-repository work, leave out all git, branch, commit, and pull request mentions (including disclaimers saying none exist).
4. **`## What I built and tried`.**
   - Summarize prior attempts and observed outcomes briefly. If nothing was built or changed yet, state that in one line.
   - For repository work, list pushed branches and open pull requests with base, head, and status.
   - For non-repository work, leave out all git, branch, commit, and pull request mentions (including disclaimers saying none exist).
5. **`## Done when`.**
   - List concrete, checkable finish lines covering the whole problem class, including unseen cases and everyday use where relevant.
   - **Repository work must require:**
     - Single-source-of-truth repository hygiene: one authoritative source owns each rule, check, hook, skill, script, or document, leaving zero duplicate, overlapping, or conflicting copies behind.
     - Proof in practice across every relevant surface: passing automated checks plus live end-to-end verification across every affected surface. Whenever user-facing interfaces or interactive flows are involved, require live UI flows verified with screenshots showing the working result.
     - The requested repository finish line, such as an open or merged pull request on the target branch with every check green.
   - **Non-repository work must leave out** all git, branch, commit, repository hygiene, and pull request mentions. State finish lines for the task deliverable alone.
6. **`## Working principles`.**
   - Include verbatim from `~/.claude/_shared/prompt-principles/principles.md` (injected automatically by `handoff_packet.py build` just before `## Full contents of files referred to` or `</details>`).
7. **`## Full contents of files referred to`.**
   - Written automatically by `handoff_packet.py build` just before `</details>` whenever the handoff names a local file that exists only on this machine. Leave it out when the handoff names no local file.

## Plain language and brevity

- Write every section in plain everyday language with short, direct sentences.
- Leave out jargon, `Discipline:` headers, practitioner buzzwords, filler, and repetition across sections.
- Keep exact identifiers (paths, commands, error strings, commit hashes, measurements) only inside the fold and only where needed to locate or verify the work.
- Target 150 to 350 words inside the fold, staying under 500 words (excluding the `## Working principles` block and any `Full contents of files referred to` appendix added by `handoff_packet.py build`).
- Never use fallback or hedging wording (`if possible`, `where possible`, `best effort`, `optional`, `optionally`, `fallback`, `stretch goal`, `nice to have`, `if time permits`, `or report why`).
