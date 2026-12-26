# Direct to main

Target one outcome per pull request against `main`. Aim for 400 changed lines including tests. Larger changes explain “Over 400 lines because …” in the body.

## Every slice shows it works

Show the same input and observed output through the user's entry point before and after. Reserve unit tests for boundaries that run cannot reach.

## Stacked pull requests are the last resort

Land shared dependencies first. A lower branch update invalidates checks above it. Explain “Base is not main because …” for a dependent stack.
