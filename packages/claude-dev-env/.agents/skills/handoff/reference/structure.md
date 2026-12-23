# Handoff structure

The handoff takes the shape of my pull request bodies. I read the short top and open the fold only when I need it. The next session reads all of it.

## The short top

1. **What this does.** At most three sentences, each 15 words or fewer: what the work gets me when it is done, and who notices. No paths, code names or hashes.
2. **A flowchart.** A ` ```mermaid ` fence that draws the work as steps, from where it stands to the finish line. Its first drawing line is `flowchart TD`. Use a diamond for a branch, and the colors and init line from [the sample](sample.md).

The text above the fold, outside the code fence, stays at 80 words or fewer.

## The fold

Every other section goes inside `<details><summary>Full detail</summary>`, in this order. Leave a blank line after the summary line, and leave `open` off the tag.

1. **The goal.** One line first: `Discipline:` and the exact field the work belongs to. Then the one bar the work must reach, and the constraints that hold whatever route is taken, each stated as an invariant. Set the bar at the lasting result I want, at its full reach, such as every report the tool will export. Name samples, a test set or a trial run as a step toward that bar.
2. **Open route.** The next session can rebuild, replace or question anything I built. Include the [execution plan](execution.md) for remaining work here. Carry over binding requirements even when the route changes.
3. **Where it stands.** Current measured results, with links to the runs.
4. **What I built and tried.** Every pull request and branch, with links, bases, heads and status, and the specific steps tried and what each measured. Name each thing that broke by its failure mode.
5. **Done when.** Concrete, checkable finish lines for the whole bar. When samples stand in for wider use, include one finish line for cases the work has never seen, and one for the job that uses the work day to day.
6. **Full contents of files referred to.** Written by `handoff_packet.py build`, one `### ` entry per local file with its full contents in a fence. Leave it out when the handoff names no file on this machine.
