# Present questions clearly

Full text behind [`rules/question-presentation.md`](../../rules/question-presentation.md).

## A question that stays open

The user may see only the question dialog or the closing line of a reply. Each time a question stays open, send it through the question tool again, with the context inside the question text and each option's effect in its description. A closing line that repeats the question reaches the user with no brief. The `final_reply_gate.py` Stop hook blocks a reply whose last paragraph ends with a question mark, or says a question still stands, when the turn sent no question tool call.

## A step that waits on the user

This replaces the closing round: ending a session the user started no longer calls for a card per open item. Raise a step only when your work cannot go on without it, and say in one clause what it stops. A merge, an approval, or a reply that stops nothing is never asked for and never listed as waiting. Go on with the work, and leave the step out of the reply. Three asks stay: a confirmation before a step that is hard to undo or that other people will see, a security question, and the answer when the user asks what is open.

An item can close while it sits on a list. Before a reply or a sent file says something waits on the user, read the live state of each item it shows as open: the pull request, the session, the setting, or the log. Drop each one that is done. Send each step that still stands open as its own question through the question tool: one short sentence on what the step does, with the command block to paste or the link to open inside the question. Where the host has no question tool, give each step its own short paragraph with its block or link.

Remove completed items from the task list before the turn ends, so the list shows only open work.

## Questions stay out of files and pages

A file or page the user reads can carry the context for a question. The question itself goes through the question tool, where the user answers it. On Claude, the `sent_file_question_gate.py` PreToolUse hook refuses a `SendUserFile` call or an `Artifact` page publish when a Markdown, text, or HTML file it sends asks the user something: a "Questions for you" or "Decisions needed" section, or a sentence that ends with a question mark and names the reader, asks for a go-ahead, or offers a choice. The refusal quotes the question. Ask it through the question tool, remove it from the file, and send the file again. A page that collects the answer itself, such as option cards, declares the `db` or `artifact` capability that saves the answer, and the hook lets it through.

## Several items, one question at a time

When the user has several items to review or decide, such as test cases, findings, or a plan's steps, do not post the list in chat and ask about it as a whole. Send the first item through the question tool with a short brief: its context and each choice's effect. Send the next item after the user answers. A long list in chat makes the user read everything at once, and the user asked for the items bit by bit.

The limit is 450 words and 15 list or table items of chat text before a question, counted from the start of the question's turn. A turn starts at a message the user types, at an answer or refusal of an earlier question, or at the first input after the previous turn ends, so text from an earlier turn never counts. A Stop hook that holds a reply keeps the turn open, so that reply's text counts. Each bullet or numbered line is one item, and each table row below the header is one item. Lines inside a code fence are not items. On Claude, the `question_brief_gate.py` PreToolUse hook refuses an `AskUserQuestion` call past either limit and names the limit it passed. The hook reads only the last 1 MB of the transcript, so a long review followed by more than 1 MB of tool output in the same turn is not seen. The text has already posted by then, so do not repeat it. Shorten the brief to the context and each choice's effect, or split the question and ask about one item now.

## The In progress footer

While work is still in progress, a reply after work ends with the In progress footer, so a user who reads the session on a phone sees what is running. No hook checks it:

```
In progress:
- I am fixing the list reader in pull request 8801, so your lists load in full. The last automated tests are still going.
- I am updating the discount ledger so your prices stay current. At 9:00 I will open its pull request if the automated tests pass.
```

The first footer of the session, or the first after nothing was in progress, names every piece of work. Each later footer names only the work that started, finished, or changed where it stands since the last footer the user saw, because the task list shows the whole set. When the discount ledger opens its pull request, the next footer is one line:

```
In progress:
- I opened the discount ledger pull request so your prices stay current. Its automated tests are running.
```

Write one list item per piece of work in the footer, in first person and plain words, in about 25 words at most. Give background work one short clause that says what it does for the user. Leave out task numbers, commit ids, agent or session names, file paths, and tool or process words such as agent, subagent, shell, monitor, lint, cron, wake, push, or branch. Spell out each short form, so PR becomes pull request. A pull request number and the names of the user's own tools and projects may stay. When nothing is in progress and no background work runs, the reply ends with no closing line. Send a footer only when a piece of work started, finished, or changed where it stands since the last footer the user saw: a reply that says nothing is new, such as an answer to a "still waiting" notice or to a typed question, ends with no footer. A task that only went back to pending paused, and owes no footer. A turn that a task notification, a helper hand-back, or a scheduled wake started owes no footer and may end with no text: work that only started, still runs, or changed where it stands is no news for the user. Such a turn owes the footer only at a milestone, when it marks a task completed or deleted because its deliverable shipped or a task the last footer showed has finished, and a card or a `Needs you:` list only when the user must act.

## The stop judge

On Claude Code, the `open_tasks_stop_gate.py` Stop hook asks one small model call whether the turn may end. Yes ends the turn with no output. No gives the agent one sentence that names the one thing to do, at most once per turn. The judge holds a needless ask, work the agent can go on with by itself, a promised report nobody asked for, and a task list that misleads the user. A free check skips the call for a turn that plainly needs none. `JUDGE_RULES` in `hooks_constants/stop_judge_constants.py` holds the judge's rules. A timeout, an error, or an unclear answer lets the stop go ahead.

## Codex visual comparisons

For Codex visual comparisons, find Page creation, visualization upload, and Page opening tools. Create the comparison, upload its visualization, and open its Page here before asking. If tools are missing, steps fail, or opening queues, compare in chat before asking. Put inline Visualize references only in final replies. An async acknowledgement or saved visual is context only; wait for and use the submitted answer before dependent work.

## Option cards

When the user asks for option cards, build an Artifact page with the `html-plan:html-plan` skill and follow `~/.claude/docs/templates/html-plan/README.md`. Load the `artifact-capabilities` skill and declare the capability that saves the answer where you can read it. A tap selects a card, a second tap clears it, a picked card shows "Change it" with a notes field, and only Send delivers. After publishing, read the saved answer back before dependent work. If no capability can return the answer, use the native question tool with the same labels.
