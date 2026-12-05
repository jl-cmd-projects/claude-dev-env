# Proof by looking

**When this applies:** You are about to report a build as done.

## In brief

Run what you built and observe the result. When a person will look at the output, capture it as an image where it will be shown, open the image, and say what it shows.

## Rule

Before you report a build as done, run it and observe the result. When a person will look at the output, such as a page, a chart, a scene, a diagram, or a rendered message, capture it as an image where it will be shown, open the image, and state what it shows against what it must show.

Reading the code is not a look at the output. A page can draw a blank canvas, and a diagram can overlap two labels, while the code that makes them reads as correct.

A build with no picture output needs the run and its observed output only.

## Evidence

The eval for this rule lives in `.claude/hillclimb/proof-by-looking/`. `cases.json` holds the cases, `proof_eval_support/grading.py` holds the grader, and `run.py` is the command. Its module docstring shows the invocation for each arm.
