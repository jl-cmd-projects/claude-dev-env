# Proof by looking

**When this applies:** You are about to report a build as done.

## In brief

Run what you built and observe the result. When a person will look at the output, capture it as an image where it will be shown, open the image, state what it shows, and show the captured screenshots and proofs to the user in your reply or a linked artifact. Never use a drawing or visual mock of the product as proof.

## Rule

Before you report a build as done, run it and observe the result. When a person will look at the output, such as a page, a chart, a scene, a diagram, or a rendered message, capture it as an image where it will be shown, open the image, state what it shows against what it must show, and surface the captured screenshots and proof outputs directly to the user in your reply or a linked screenshot artifact. Always show the user the screenshots and proofs alongside any completion report.

Reading the code is not a look at the output. A page can draw a blank canvas, and a diagram can overlap two labels, while the code that makes them reads as correct.

For visual output, test the product itself in the app its user opens. Never draw a picture of it, rebuild its screen from a UI tree, or use a visual mock (a simulated picture of the product) to look at. A picture built from a UI tree once showed colors that the desktop app did not show. When you cannot capture the running app for a visual output, report the look as unchecked and name what blocked it. Automated test doubles and stand-ins for outside services, such as a model, remain allowed.

A build with no picture output needs the run and its observed output only.

## Evidence

The eval for this rule lives in `.claude/hillclimb/proof-by-looking/`. `cases.json` holds the cases, `proof_eval_support/grading.py` holds the grader, and `run.py` is the command. Its module docstring shows the invocation for each arm.
