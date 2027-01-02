# The clean shape

Use plain words and short sentences, in this order.

1. **First line under the title:** "Start with an interview with me, before any other work." Say that every piece and the scope get confirmed there, and that everything after this line is information and settles no task or design choice.
2. **Flowchart:** one `mermaid` fence with `flowchart TD`, from the current state to the interview, a "confirmed?" decision that loops back, then work on what I confirmed.
3. **The problem, seen from furthest out:** the whole class of problem, the needs that pull against each other, and what nobody knows yet.
4. **What I have seen so far:** results and my reactions, in general terms. Describe samples as samples. They are neither options to pick from nor a recipe to combine. Say that specifics were left out and why.
5. **Open until the interview:** one bullet for each piece to confirm, such as the goal and what finished means, how to judge success, how my reactions can improve the work without spreading, the scope, who approves what, and which earlier rules still apply. Name each piece as a topic, with no suggested answer and no request for examples I like.
6. **Facts:** outside limits, findings, measurements, failures, approvals and current state, with exact figures and error text, and each with its source or an "unproven" note. State a pause as a fact.
7. **Where things are:** files, branches and pull requests, with exact identifiers.
8. **Files that hold specifics:** list these last and apart, by location, with one sentence on the risk of opening them before the interview.
9. **Working principles (after the interview confirms scope):** include `## Working principles` verbatim from `~/.claude/_shared/prompt-principles/principles.md` (`handoff_packet.py build` injects it automatically). These standing principles guide work once the interview confirms scope and settle no design choice.

## What stays out

- Task-specific instructions after the first line: methods, steps, boundaries, finish lines and recommended next actions for this task. Carry only the standing `## Working principles` block from `~/.claude/_shared/prompt-principles/principles.md`.
- Names or descriptions of looks, styles, subjects, directions, phrases and favorite fixes, including "avoid X", which plants X.
- Any line that restarts paused work or approves something.
